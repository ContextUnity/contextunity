"""Deterministic Forge-private normalization for generic Brain documents."""

from __future__ import annotations

import ast
import re
import unicodedata
from pathlib import PurePosixPath

from contextunity.core.cell_source import CellSourceRecord, DocumentationPresentation

from .models import (
    FORGE_DOCUMENT_RECORD_SCHEMA,
    ApiDocumentDetail,
    ApiDocumentRecord,
    ConfigDocumentDetail,
    ConfigDocumentRecord,
    MarkdownDocumentDetail,
    MarkdownDocumentRecord,
    ProtoDocumentDetail,
    ProtoDocumentRecord,
    RunbookDocumentDetail,
    RunbookDocumentRecord,
)
from .sources import chunk_markdown

_DOC_COMMENT = re.compile(r"^\s*#\s*\[DOC:([^\]]+)\]\s*(.+?)\s*$")
_PROTO_SERVICE = re.compile(r"^\s*service\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{", re.MULTILINE)
_PROTO_RPC = re.compile(
    r"^\s*rpc\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*(?:stream\s+)?"
    r"([A-Za-z_][A-Za-z0-9_.]*)\s*\)\s+returns\s*\(\s*(?:stream\s+)?"
    r"([A-Za-z_][A-Za-z0-9_.]*)\s*\)\s*(?=;|\{)",
    re.MULTILINE,
)
_PROTO_RPC_START = re.compile(r"^\s*rpc\b", re.MULTILINE)
_YAML_KEY = re.compile(r"^(\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*)$")


def _normalized_text(raw: bytes) -> str:
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("invalid_document_encoding") from error
    normalized = unicodedata.normalize("NFC", decoded.replace("\r\n", "\n").replace("\r", "\n"))
    if not normalized.strip():
        raise ValueError("empty_document")
    return normalized


def _cell_record(
    *,
    record_key: str,
    search_text: str,
    label: str,
    source_path: str,
    detail: object,
) -> CellSourceRecord:
    return CellSourceRecord(
        record_key=record_key,
        search_text=search_text,
        presentation=DocumentationPresentation(
            source_path=source_path,
            symbol=label,
            doc_type=type(detail).__name__.removesuffix("DocumentDetail").lower(),
        ),
    )


def _line_end(start: int, text: str) -> int:
    return start + text.rstrip("\n").count("\n")


def _proto_block_end(text: str, opening_brace: int) -> int:
    depth = 0
    offset = opening_brace
    quote: str | None = None
    line_comment = False
    block_comment = False
    while offset < len(text):
        character = text[offset]
        following = text[offset + 1] if offset + 1 < len(text) else ""
        if line_comment:
            if character == "\n":
                line_comment = False
        elif block_comment:
            if character == "*" and following == "/":
                block_comment = False
                offset += 1
        elif quote is not None:
            if character == "\\":
                offset += 1
            elif character == quote:
                quote = None
        elif character == "/" and following == "/":
            line_comment = True
            offset += 1
        elif character == "/" and following == "*":
            block_comment = True
            offset += 1
        elif character in {'"', "'"}:
            quote = character
        elif character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth == 0:
                return offset
        offset += 1
    raise ValueError("invalid_proto_service_block")


def _markdown_records(
    *, source_path: str, text: str, input_revision: str, document_key: str
) -> list[CellSourceRecord]:
    records: list[CellSourceRecord] = []
    cursor = 0
    for ordinal, chunk in enumerate(chunk_markdown(text), start=1):
        content = unicodedata.normalize("NFC", chunk["content"])
        offset = text.find(content, cursor)
        if offset < cursor:
            raise ValueError("non_deterministic_markdown_chunk")
        line_start = text.count("\n", 0, offset) + 1
        line_end = _line_end(line_start, content)
        cursor = offset + len(content)
        heading = re.search(r"^(#{1,6})\s+", content, flags=re.MULTILINE)
        heading_level = len(heading.group(1)) if heading else 0
        section_path = [part.strip() for part in chunk["section"].split(" > ") if part.strip()]
        if not section_path:
            section_path = ["Introduction"]
        record_key = f"markdown:{ordinal}"
        detail = MarkdownDocumentRecord(
            schema_version=FORGE_DOCUMENT_RECORD_SCHEMA,
            kind="markdown",
            workspace_path=source_path,
            input_revision=input_revision,
            record_key=record_key,
            line_start=line_start,
            line_end=line_end,
            detail=MarkdownDocumentDetail(
                section_path=section_path,
                heading_level=heading_level,
            ),
        )
        records.append(
            _cell_record(
                record_key=record_key,
                search_text=content,
                label=chunk["section"],
                source_path=source_path,
                detail=detail,
            )
        )
    return records


def _runbook_record(
    *, source_path: str, text: str, input_revision: str, document_key: str, test: bool
) -> CellSourceRecord:
    step_key = PurePosixPath(source_path).stem
    record_key = f"runbook:{step_key}"
    detail = RunbookDocumentRecord(
        schema_version=FORGE_DOCUMENT_RECORD_SCHEMA,
        kind="runbook",
        workspace_path=source_path,
        input_revision=input_revision,
        record_key=record_key,
        line_start=1,
        line_end=_line_end(1, text),
        detail=RunbookDocumentDetail(
            runbook_kind="test_runbook" if test else "runbook",
            step_key=step_key,
        ),
    )
    return _cell_record(
        record_key=record_key,
        search_text=text,
        label=step_key,
        source_path=source_path,
        detail=detail,
    )


def _proto_records(
    *, source_path: str, text: str, input_revision: str, document_key: str
) -> list[CellSourceRecord]:
    records: list[CellSourceRecord] = []
    for service_match in _PROTO_SERVICE.finditer(text):
        matched_service = service_match.group(1)
        service_line = text.count("\n", 0, service_match.start()) + 1
        opening_brace = service_match.end() - 1
        closing_brace = _proto_block_end(text, opening_brace)
        service_text = text[service_match.start() : closing_brace + 1]
        record_key = f"proto:{matched_service}"
        detail = ProtoDocumentRecord(
            schema_version=FORGE_DOCUMENT_RECORD_SCHEMA,
            kind="proto",
            workspace_path=source_path,
            input_revision=input_revision,
            record_key=record_key,
            line_start=service_line,
            line_end=service_line,
            detail=ProtoDocumentDetail(
                member_kind="service",
                service=matched_service,
                rpc=None,
                request_type=None,
                response_type=None,
            ),
        )
        records.append(
            _cell_record(
                record_key=record_key,
                search_text=service_match.group(0).strip(),
                label=matched_service,
                source_path=source_path,
                detail=detail,
            )
        )
        rpc_matches = tuple(_PROTO_RPC.finditer(service_text))
        if {match.start() for match in rpc_matches} != {
            match.start() for match in _PROTO_RPC_START.finditer(service_text)
        }:
            raise ValueError("invalid_proto_rpc_declaration")
        for rpc_match in rpc_matches:
            rpc_line = service_line + service_text.count("\n", 0, rpc_match.start())
            rpc_end_line = service_line + service_text.count("\n", 0, rpc_match.end())
            rpc, request_type, response_type = rpc_match.groups()
            record_key = f"proto:{matched_service}.{rpc}"
            detail = ProtoDocumentRecord(
                schema_version=FORGE_DOCUMENT_RECORD_SCHEMA,
                kind="proto",
                workspace_path=source_path,
                input_revision=input_revision,
                record_key=record_key,
                line_start=rpc_line,
                line_end=rpc_end_line,
                detail=ProtoDocumentDetail(
                    member_kind="rpc",
                    service=matched_service,
                    rpc=rpc,
                    request_type=request_type,
                    response_type=response_type,
                ),
            )
            records.append(
                _cell_record(
                    record_key=record_key,
                    search_text=rpc_match.group(0).strip(),
                    label=f"{matched_service}.{rpc}",
                    source_path=source_path,
                    detail=detail,
                )
            )
    return records


def _yaml_records(
    *, source_path: str, text: str, input_revision: str, document_key: str
) -> list[CellSourceRecord]:
    records: list[CellSourceRecord] = []
    parents: list[tuple[int, str]] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        match = _YAML_KEY.match(line)
        if match is None or line.lstrip().startswith("#"):
            continue
        indent = len(match.group(1).expandtabs(2))
        key = match.group(2)
        while parents and parents[-1][0] >= indent:
            parents.pop()
        dotted = ".".join([parent for _depth, parent in parents] + [key])
        record_key = f"config:{dotted}"
        detail = ConfigDocumentRecord(
            schema_version=FORGE_DOCUMENT_RECORD_SCHEMA,
            kind="config",
            workspace_path=source_path,
            input_revision=input_revision,
            record_key=record_key,
            line_start=line_number,
            line_end=line_number,
            detail=ConfigDocumentDetail(
                config_kind="yaml_key",
                key=dotted,
                owner=None,
                annotation=None,
            ),
        )
        records.append(
            _cell_record(
                record_key=record_key,
                search_text=line.strip(),
                label=dotted,
                source_path=source_path,
                detail=detail,
            )
        )
        if not match.group(3).strip():
            parents.append((indent, key))
    return records


def _python_records(
    *, source_path: str, text: str, input_revision: str, document_key: str
) -> list[CellSourceRecord]:
    records: list[CellSourceRecord] = []
    try:
        module = ast.parse(text, filename=source_path)
    except SyntaxError as error:
        raise ValueError("invalid_python_document") from error
    for node in module.body:
        if not isinstance(node, ast.ClassDef) or not node.name.endswith(("Config", "Settings")):
            continue
        for member in node.body:
            field_name: str | None = None
            annotation: str | None = None
            if isinstance(member, ast.AnnAssign) and isinstance(member.target, ast.Name):
                field_name = member.target.id
                annotation = ast.unparse(member.annotation)
            elif (
                isinstance(member, ast.Assign)
                and len(member.targets) == 1
                and isinstance(member.targets[0], ast.Name)
            ):
                field_name = member.targets[0].id
            if field_name is None or field_name.startswith("_") or field_name == "model_config":
                continue
            key = f"{node.name}.{field_name}"
            record_key = f"config:{key}"
            line_end = getattr(member, "end_lineno", member.lineno)
            source_segment = ast.get_source_segment(text, member) or key
            detail = ConfigDocumentRecord(
                schema_version=FORGE_DOCUMENT_RECORD_SCHEMA,
                kind="config",
                workspace_path=source_path,
                input_revision=input_revision,
                record_key=record_key,
                line_start=member.lineno,
                line_end=line_end,
                detail=ConfigDocumentDetail(
                    config_kind="pydantic_field",
                    key=key,
                    owner=node.name,
                    annotation=annotation,
                ),
            )
            records.append(
                _cell_record(
                    record_key=record_key,
                    search_text=source_segment,
                    label=key,
                    source_path=source_path,
                    detail=detail,
                )
            )
    for line_number, line in enumerate(text.splitlines(), start=1):
        match = _DOC_COMMENT.match(line)
        if match is None:
            continue
        symbol = match.group(1).strip()
        search_text = match.group(2).strip()
        record_key = f"api:line:{line_number}"
        detail = ApiDocumentRecord(
            schema_version=FORGE_DOCUMENT_RECORD_SCHEMA,
            kind="api",
            workspace_path=source_path,
            input_revision=input_revision,
            record_key=record_key,
            line_start=line_number,
            line_end=line_number,
            detail=ApiDocumentDetail(api_kind="comment", symbol=symbol, signature=None),
        )
        records.append(
            _cell_record(
                record_key=record_key,
                search_text=search_text,
                label=symbol,
                source_path=source_path,
                detail=detail,
            )
        )
    return records


def normalize_document_records(
    *, source_path: str, raw: bytes, input_revision: str, document_key: str
) -> tuple[CellSourceRecord, ...]:
    """Build the complete sorted generic manifest for one admitted source file."""
    text = _normalized_text(raw)
    suffix = PurePosixPath(source_path).suffix.lower()
    parts = PurePosixPath(source_path).parts
    if suffix == ".proto":
        records = _proto_records(
            source_path=source_path,
            text=text,
            input_revision=input_revision,
            document_key=document_key,
        )
    elif suffix in {".yaml", ".yml"}:
        records = _yaml_records(
            source_path=source_path,
            text=text,
            input_revision=input_revision,
            document_key=document_key,
        )
    elif suffix == ".py":
        records = _python_records(
            source_path=source_path,
            text=text,
            input_revision=input_revision,
            document_key=document_key,
        )
    elif suffix == ".md" and (
        parts[:2] == ("docs", "runbooks")
        or (bool(parts) and parts[0] == "tests" and "runbooks" in parts[1:-1])
    ):
        records = [
            _runbook_record(
                source_path=source_path,
                text=text,
                input_revision=input_revision,
                document_key=document_key,
                test=bool(parts and parts[0] == "tests"),
            )
        ]
    elif suffix == ".md":
        records = _markdown_records(
            source_path=source_path,
            text=text,
            input_revision=input_revision,
            document_key=document_key,
        )
    else:
        raise ValueError("unsupported_document_extension")
    ordered = sorted(records, key=lambda record: record.record_key)
    if not ordered or len({record.record_key for record in ordered}) != len(ordered):
        raise ValueError("document source produced no unique admissible records")
    return tuple(ordered)


__all__ = ["normalize_document_records"]
