"""Named types and fixed grammar for Forge documentation normalization."""

from __future__ import annotations

import re

from contextunity.core.cell_source import CellSourceRecord, DocumentationPresentation

from .models import (
    DOCUMENTATION_NORMALIZATION_PROFILE_ID,
    DOCUMENTATION_NORMALIZATION_PROFILE_VERSION,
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

DOC_COMMENT = re.compile(r"^\s*#\s*\[DOC:([^\]]+)\]\s*(.+?)\s*$")
MARKDOWN_HEADING = re.compile(r"^(#{1,6})\s+", re.MULTILINE)
PROTO_SERVICE = re.compile(r"^\s*service\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{", re.MULTILINE)
PROTO_RPC = re.compile(
    r"^\s*rpc\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*(?:stream\s+)?"
    r"([A-Za-z_][A-Za-z0-9_.]*)\s*\)\s+returns\s*\(\s*(?:stream\s+)?"
    r"([A-Za-z_][A-Za-z0-9_.]*)\s*\)\s*(?=;|\{)",
    re.MULTILINE,
)
PROTO_RPC_START = re.compile(r"^\s*rpc\b", re.MULTILINE)
YAML_KEY = re.compile(r"^(\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*)$")

__all__ = [
    "ApiDocumentDetail",
    "ApiDocumentRecord",
    "CellSourceRecord",
    "ConfigDocumentDetail",
    "ConfigDocumentRecord",
    "DOC_COMMENT",
    "DOCUMENTATION_NORMALIZATION_PROFILE_ID",
    "DOCUMENTATION_NORMALIZATION_PROFILE_VERSION",
    "DocumentationPresentation",
    "FORGE_DOCUMENT_RECORD_SCHEMA",
    "MARKDOWN_HEADING",
    "MarkdownDocumentDetail",
    "MarkdownDocumentRecord",
    "PROTO_RPC",
    "PROTO_RPC_START",
    "PROTO_SERVICE",
    "ProtoDocumentDetail",
    "ProtoDocumentRecord",
    "RunbookDocumentDetail",
    "RunbookDocumentRecord",
    "YAML_KEY",
]
