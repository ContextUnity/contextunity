"""Compatibility facade for transport-independent Forge workspace services."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from contextunity.forge.config import get_config

from . import code_map_aliases as _code_map_aliases
from .ast_alias import ast_grep_search
from .checkpoint_service import session_checkpoint
from .code_map_aliases import (
    code_map_analyze,
    code_map_explain,
    code_map_impact,
    code_map_inspect,
    code_map_overview,
)
from .code_map_service import code_map_build, code_map_query
from .contracts import (
    AstGrepResult,
    CodeMapDoctorUncheckedResult,
    CodeMapIndexState,
    CodeMapPendingResult,
    CodeMapQueryResponse,
    CodeMapQueryResult,
    CodeMapRefreshRequest,
    CodeMapStaleResult,
    RemovalProofRequest,
    RemovalProofResponse,
    SessionCheckpointReceipt,
    WorkspaceJobEvents,
    WorkspaceJobStatus,
    WorkspaceJobSubscription,
    WorktreeDiffResponse,
    WorktreeEntry,
    WorktreeInitResponse,
    WorktreeListResponse,
    WorktreePurgeResponse,
    WorktreeRequest,
    WorktreeResponse,
)
from .identity import LocalWorkspace, resolve_workspace, run_git
from .jobs_api import (
    acknowledge_workspace_job_events,
    get_workspace_job_status,
    subscribe_workspace_job,
)
from .jobs_api import (
    read_workspace_job_events as _read_workspace_job_events,
)
from .removal_proof import prove_removal
from .worktree_service import worktree

_IDENTIFIER_PATTERN = r"[A-Za-z_][A-Za-z0-9_]*"
_DOTTED_IDENTIFIER_PATTERN = rf"{_IDENTIFIER_PATTERN}(?:\.{_IDENTIFIER_PATTERN})*"
_NAME_PATTERN = r"[A-Za-z_][A-Za-z0-9_.-]*"
_MODULE_PATH_PATTERN = _DOTTED_IDENTIFIER_PATTERN


def _internal_replacement_selector(kind: str, replacement: str) -> str:
    selector_kind = "module" if kind == "module_path" else kind
    return f"{selector_kind}:{replacement}"


class _RemovalForbiddenInput(BaseModel):
    """Prefix-free public identity/replacement row for removal proof requests."""

    model_config = ConfigDict(extra="forbid")


class RemovalModulePathInput(_RemovalForbiddenInput):
    """A suffix-free dotted Python module identity."""

    kind: Annotated[
        Literal["module_path"],
        Field(description="Prove removal of a Python module identity."),
    ]
    value: Annotated[
        str,
        Field(
            pattern=rf"^{_MODULE_PATH_PATTERN}$",
            max_length=512,
            json_schema_extra={"not": {"pattern": r"\.py$"}},
            description=(
                "Legacy suffix-free dotted module identity; use `pkg.module`, not "
                "`pkg.module.py` or a repository-relative path."
            ),
            examples=["contextunity.forge.legacy.module"],
        ),
    ]
    replacement: Annotated[
        str,
        Field(
            pattern=rf"^{_DOTTED_IDENTIFIER_PATTERN}$",
            max_length=512,
            json_schema_extra={"not": {"pattern": r"\.py$"}},
            description=(
                "Replacement suffix-free dotted module identity; the server derives the "
                "internal `module:` selector."
            ),
            examples=["contextunity.forge.workspace.removal_proof"],
        ),
    ]

    @field_validator("value", "replacement", mode="before")
    @classmethod
    def reject_python_file_suffix(cls, value: object) -> object:
        if isinstance(value, str) and value.endswith(".py"):
            raise ValueError(
                "module_path identities must omit the `.py` suffix; "
                "use a dotted module such as `pkg.module`."
            )
        return value


class RemovalSymbolInput(_RemovalForbiddenInput):
    """A dotted Python symbol identity."""

    kind: Annotated[
        Literal["symbol"],
        Field(description="Prove removal of a Python symbol identity."),
    ]
    value: Annotated[
        str,
        Field(
            pattern=rf"^{_DOTTED_IDENTIFIER_PATTERN}\.{_IDENTIFIER_PATTERN}$",
            max_length=512,
            description="Legacy dotted symbol identity, including its module.",
            examples=["contextunity.forge.legacy.module.Owner"],
        ),
    ]
    replacement: Annotated[
        str,
        Field(
            pattern=rf"^{_DOTTED_IDENTIFIER_PATTERN}\.{_IDENTIFIER_PATTERN}$",
            max_length=512,
            description=(
                "Replacement dotted symbol identity; the server derives the internal "
                "`symbol:` selector."
            ),
            examples=["contextunity.forge.workspace.removal_proof.prove_removal"],
        ),
    ]


class RemovalImportInput(_RemovalForbiddenInput):
    """A dotted Python import identity."""

    kind: Annotated[
        Literal["import"],
        Field(description="Prove removal of a Python import identity."),
    ]
    value: Annotated[
        str,
        Field(
            pattern=rf"^{_DOTTED_IDENTIFIER_PATTERN}$",
            max_length=512,
            description="Legacy dotted import identity.",
            examples=["contextunity.forge.legacy.module"],
        ),
    ]
    replacement: Annotated[
        str,
        Field(
            pattern=rf"^{_DOTTED_IDENTIFIER_PATTERN}$",
            max_length=512,
            description=(
                "Replacement dotted import identity; the server derives the internal "
                "`import:` selector."
            ),
            examples=["contextunity.forge.workspace.removal_proof"],
        ),
    ]


class RemovalEntrypointInput(_RemovalForbiddenInput):
    """A console-script entrypoint identity."""

    kind: Annotated[
        Literal["entrypoint"],
        Field(description="Prove removal of a console-script entrypoint."),
    ]
    value: Annotated[
        str,
        Field(
            pattern=rf"^{_NAME_PATTERN}$",
            max_length=512,
            description="Legacy entrypoint name.",
            examples=["forge-legacy"],
        ),
    ]
    replacement: Annotated[
        str,
        Field(
            pattern=rf"^{_NAME_PATTERN}$",
            max_length=512,
            description=(
                "Replacement entrypoint name; the server derives the internal "
                "`entrypoint:` selector."
            ),
            examples=["contextunity-forge"],
        ),
    ]


class RemovalConfigInput(_RemovalForbiddenInput):
    """A dotted configuration-key identity."""

    kind: Annotated[
        Literal["config"],
        Field(description="Prove removal of a YAML or TOML configuration key."),
    ]
    value: Annotated[
        str,
        Field(
            pattern=rf"^{_NAME_PATTERN}$",
            max_length=512,
            description="Legacy configuration key.",
            examples=["forge.legacy_enabled"],
        ),
    ]
    replacement: Annotated[
        str,
        Field(
            pattern=rf"^{_NAME_PATTERN}$",
            max_length=512,
            description=(
                "Replacement configuration key; the server derives the internal `config:` selector."
            ),
            examples=["forge.removal_proof_enabled"],
        ),
    ]


RemovalForbiddenInput = Annotated[
    RemovalModulePathInput
    | RemovalSymbolInput
    | RemovalImportInput
    | RemovalEntrypointInput
    | RemovalConfigInput,
    Field(discriminator="kind"),
]


def current_workspace() -> LocalWorkspace:
    """Return the exact trusted checkout identity for local-only MCP adapters."""
    config = get_config()
    cache_root = Path(getattr(config, "workspace_cache_root", config.local_evidence_cache_root))
    return resolve_workspace(config, cache_root=cache_root)


_code_map_aliases.configure(query=code_map_query)


def code_map_prove_removal(
    baseline_revision: Annotated[
        str, Field(pattern=r"^[0-9a-f]{40}$", description="Exact baseline Git commit SHA.")
    ],
    corpus_paths: Annotated[
        list[str],
        Field(min_length=1, max_length=32, description="Repository-relative proof corpus paths."),
    ],
    forbidden: Annotated[
        list[RemovalForbiddenInput],
        Field(
            min_length=1,
            max_length=64,
            description=(
                "Prefix-free forbidden identity/replacement rows. Each row is "
                "`{kind, value, replacement}`; "
                "the server derives the matching internal selector prefix."
            ),
            examples=[
                {
                    "kind": "module_path",
                    "value": "contextunity.forge.legacy.module",
                    "replacement": "contextunity.forge.workspace.removal_proof",
                }
            ],
        ),
    ],
) -> RemovalProofResponse:
    """Return `{kind,value,replacement}` union: module_path|symbol|import|entrypoint|config."""
    request = RemovalProofRequest.model_validate(
        {
            "baseline_revision": baseline_revision,
            "corpus_paths": corpus_paths,
            "forbidden": [
                {
                    "kind": item.kind,
                    "value": item.value,
                    "replacement_selector": _internal_replacement_selector(
                        item.kind, item.replacement
                    ),
                }
                for item in forbidden
            ],
        }
    )
    return prove_removal(current_workspace().root, request)


async def read_workspace_job_events(
    subscription_id: Annotated[str, Field(description="Exact workspace job subscription UUID.")],
    limit: Annotated[int, Field(ge=1, le=100, description="Maximum returned events.")] = 20,
    wait_ms: Annotated[
        int,
        Field(
            ge=0,
            le=30_000,
            description="Bounded local long-poll duration in milliseconds, up to 30 seconds.",
        ),
    ] = 0,
) -> WorkspaceJobEvents:
    return await _read_workspace_job_events(subscription_id, limit, wait_ms)


__all__ = [
    "AstGrepResult",
    "CodeMapDoctorUncheckedResult",
    "CodeMapIndexState",
    "CodeMapPendingResult",
    "CodeMapQueryResponse",
    "CodeMapQueryResult",
    "CodeMapRefreshRequest",
    "CodeMapStaleResult",
    "RemovalConfigInput",
    "RemovalEntrypointInput",
    "RemovalForbiddenInput",
    "RemovalImportInput",
    "RemovalModulePathInput",
    "RemovalSymbolInput",
    "SessionCheckpointReceipt",
    "WorkspaceJobEvents",
    "WorkspaceJobStatus",
    "WorkspaceJobSubscription",
    "WorktreeDiffResponse",
    "WorktreeEntry",
    "WorktreeInitResponse",
    "WorktreeListResponse",
    "WorktreePurgeResponse",
    "WorktreeRequest",
    "WorktreeResponse",
    "acknowledge_workspace_job_events",
    "ast_grep_search",
    "code_map_analyze",
    "code_map_build",
    "code_map_explain",
    "code_map_impact",
    "code_map_inspect",
    "code_map_overview",
    "code_map_prove_removal",
    "code_map_query",
    "current_workspace",
    "get_workspace_job_status",
    "read_workspace_job_events",
    "run_git",
    "session_checkpoint",
    "subscribe_workspace_job",
    "worktree",
]
