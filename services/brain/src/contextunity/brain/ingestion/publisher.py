"""Fail-closed publication of admitted private-ingestion artifacts."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from pathlib import Path
from typing import Protocol
from uuid import NAMESPACE_URL, UUID, uuid5

from contextunity.core.cell_source import (
    BookPresentation,
    BookSourceRef,
    CellSourceCommand,
    CellSourcePresentation,
    CellSourceRecord,
    CellSourceResult,
    CellSourceSubject,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
    QaPresentation,
    QaSourceRef,
    VideoPresentation,
    VideoSourceRef,
    WebPresentation,
    WebSourceRef,
)
from contextunity.core.narrowing import as_str
from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.types import JsonDict, is_json_dict
from pydantic import BaseModel, ConfigDict

from .publication_receipts import PublicationReceipt

_KINDS = ("knowledge", "book", "qa", "video", "web")


class PrivateIngestionClient(Protocol):
    async def ingest_document(self, *, command: CellSourceCommand) -> CellSourceResult: ...


class _StructData(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class _KnowledgeStruct(_StructData):
    filename: str
    description: str | None = None


class _BookStruct(_StructData):
    book_title: str
    chapter: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    quote: str | None = None


class _QaStruct(_StructData):
    session_title: str
    source_title: str | None = None
    speaker: str | None = None
    question: str | None = None
    answer: str | None = None


class _VideoStruct(_StructData):
    video_id: str
    video_name: str | None = None
    video_url: str | None = None
    timestamp: str | None = None
    timestamp_seconds: float | None = None
    quote: str | None = None


class _WebStruct(_StructData):
    crawl_seed_url: str
    url: str
    title: str | None = None
    summary: str | None = None
    quote: str | None = None


type _TypedStruct = _KnowledgeStruct | _BookStruct | _QaStruct | _VideoStruct | _WebStruct
type _IngestionSourceRef = (
    KnowledgeSourceRef | BookSourceRef | QaSourceRef | VideoSourceRef | WebSourceRef
)

_STRUCT_MODELS: dict[str, type[_TypedStruct]] = {
    "knowledge": _KnowledgeStruct,
    "book": _BookStruct,
    "qa": _QaStruct,
    "video": _VideoStruct,
    "web": _WebStruct,
}


def _required_text(value: object, *, field: str) -> str:
    text = as_str(value)
    if not text:
        raise ValueError(f"private-ingestion record requires {field}")
    return text


def _struct_payload(value: JsonDict) -> JsonDict:
    payload = value.get("struct_data")
    if not is_json_dict(payload):
        raise ValueError("private-ingestion record requires struct_data")
    return payload


def _load_shadow_file(path: Path, *, root: Path, kind: str) -> tuple[JsonDict, ...]:
    if path.is_symlink() or root.resolve() not in path.resolve().parents:
        raise ValueError("private-ingestion artifact escapes the assets root")
    raw = path.read_bytes()
    records: list[JsonDict] = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            decoded = json_loads(line.decode("utf-8"))
        except (UnicodeError, ValueError) as error:
            raise ValueError("invalid private-ingestion JSONL") from error
        if not is_json_dict(decoded) or as_str(decoded.get("source_type")) != kind:
            raise ValueError("private-ingestion artifact kind mismatch")
        records.append(decoded)
    if not records:
        raise ValueError("private-ingestion artifact is empty")
    return tuple(records)


def _parse_struct(kind: str, value: JsonDict) -> _TypedStruct:
    return _STRUCT_MODELS[kind].model_validate(value)


def _identity(struct: _TypedStruct) -> str:
    if isinstance(struct, _KnowledgeStruct):
        return struct.filename
    if isinstance(struct, _BookStruct):
        return struct.book_title
    if isinstance(struct, _QaStruct):
        return struct.session_title
    if isinstance(struct, _VideoStruct):
        return struct.video_id
    return struct.crawl_seed_url


def _presentation(struct: _TypedStruct) -> CellSourcePresentation:
    if isinstance(struct, _KnowledgeStruct):
        return KnowledgePresentation(
            filename=struct.filename,
            description=struct.description,
        )
    if isinstance(struct, _BookStruct):
        return BookPresentation(
            book_title=struct.book_title,
            chapter=struct.chapter,
            page_start=struct.page_start,
            page_end=struct.page_end,
            quote=struct.quote,
        )
    if isinstance(struct, _QaStruct):
        return QaPresentation(
            session_title=struct.session_title,
            source_title=struct.source_title,
            speaker=struct.speaker,
            question=struct.question,
            answer=struct.answer,
        )
    if isinstance(struct, _VideoStruct):
        return VideoPresentation(
            video_id=struct.video_id,
            video_name=struct.video_name,
            video_url=struct.video_url,
            timestamp=struct.timestamp,
            timestamp_seconds=struct.timestamp_seconds,
            quote=struct.quote,
        )
    assert isinstance(struct, _WebStruct)
    return WebPresentation(
        title=struct.title,
        url=struct.url,
        summary=struct.summary,
        quote=struct.quote,
    )


def _source(kind: str, identity: str) -> _IngestionSourceRef:
    if kind == "knowledge":
        return KnowledgeSourceRef(source_key=identity)
    if kind == "book":
        return BookSourceRef(book_key=identity)
    if kind == "qa":
        return QaSourceRef(session_key=identity)
    if kind == "video":
        return VideoSourceRef(video_id=identity)
    return WebSourceRef(crawl_seed_url=identity)


def _receipt_path(root: Path, identity_hash: str) -> Path:
    return root / "output" / "_processing" / "publication-receipts" / f"{identity_hash}.json"


async def publish_private_ingestion(
    *,
    assets_root: Path,
    brain: PrivateIngestionClient,
    tenant_id: str,
    user_id: str | None = None,
    scope_path: str | None = None,
) -> tuple[CellSourceResult, ...]:
    """Validate every staged artifact before publishing complete source groups."""
    root = assets_root.resolve()
    groups: dict[tuple[str, str], list[JsonDict]] = defaultdict(list)
    for kind in _KINDS:
        path = root / "shadow" / f"{kind}.jsonl"
        if not path.is_file():
            continue
        for value in _load_shadow_file(path, root=root, kind=kind):
            struct = _parse_struct(kind, _struct_payload(value))
            groups[(kind, _identity(struct))].append(value)
    if not groups:
        raise ValueError("no private-ingestion artifacts found")

    prepared: list[tuple[CellSourceCommand, str, str, Path]] = []
    for (kind, identity), values in sorted(groups.items()):
        records: list[CellSourceRecord] = []
        for value in values:
            struct = _parse_struct(kind, _struct_payload(value))
            records.append(
                CellSourceRecord(
                    record_key=_required_text(value.get("id"), field="id"),
                    search_text=_required_text(value.get("input_text"), field="input_text"),
                    presentation=_presentation(struct),
                )
            )
        records.sort(key=lambda record: record.record_key)
        identity_payload = json_dumps(
            {
                "tenant_id": tenant_id,
                "user_id": user_id,
                "scope_path": scope_path,
                "kind": kind,
                "identity": identity,
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        identity_hash = hashlib.sha256(identity_payload.encode()).hexdigest()
        manifest_payload = json_dumps(
            [record.model_dump(mode="json") for record in records],
            sort_keys=True,
            ensure_ascii=False,
        )
        manifest_hash = hashlib.sha256(manifest_payload.encode()).hexdigest()
        operation_id = uuid5(
            NAMESPACE_URL, f"contextunity:private-ingestion:{identity_hash}:{manifest_hash}"
        )
        receipt_path = _receipt_path(root, identity_hash)
        receipt = PublicationReceipt.load(receipt_path, identity_hash=identity_hash)
        expected_revision_id: UUID | None = None
        if receipt is not None and receipt.manifest_hash != manifest_hash:
            expected_revision_id = receipt.revision_id
        prepared.append(
            (
                CellSourceCommand(
                    operation_id=operation_id,
                    subject=CellSourceSubject(tenant_id=tenant_id, user_id=user_id),
                    expected_revision_id=expected_revision_id,
                    source=_source(kind, identity),
                    scope_path=scope_path,
                    visibility="user" if user_id is not None else "tenant",
                    redaction_status="not_redacted",
                    normalization_profile=NormalizationProfile(
                        profile_id=kind,
                        profile_version="1.0.0",
                    ),
                    records=tuple(records),
                ),
                identity_hash,
                manifest_hash,
                receipt_path,
            )
        )

    results: list[CellSourceResult] = []
    for command, identity_hash, manifest_hash, receipt_path in prepared:
        result = await brain.ingest_document(command=command)
        PublicationReceipt.from_result(
            identity_hash=identity_hash,
            manifest_hash=manifest_hash,
            operation_id=command.operation_id,
            result=result,
        ).write(receipt_path)
        results.append(result)
    return tuple(results)


__all__ = ["PrivateIngestionClient", "publish_private_ingestion"]
