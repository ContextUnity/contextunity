"""Versioned ``models.yml`` catalog loader for RouterConductor (Phase 3 M05).

Schema validation + deterministic mtime cache invalidation.

Security:
- File size hard cap (``MAX_CATALOG_BYTES``) before read.
- Resolved path must sit under an operator-configured catalog root allowlist.
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from io import StringIO
from os import pathsep
from pathlib import Path

from contextunity.core.config import get_env
from contextunity.core.exceptions import ContextUnityError, register_error
from contextunity.core.model_reference import validate_model_reference
from contextunity.core.narrowing import as_float, as_int, as_str
from contextunity.core.parsing import yaml_load
from contextunity.core.types import is_json_dict, is_object_list

_SUPPORTED_CATALOG_VERSIONS = frozenset({1})
MAX_CATALOG_BYTES: int = 1_048_576  # 1 MiB — reject larger files (OOM guard)
# Operator default roots: CWD and common monorepo fixture locations.
# Override with CU_ROUTER_CONDUCTOR_CATALOG_ROOTS (os.pathsep-separated absolute paths).
_ENV_CATALOG_ROOTS = "CU_ROUTER_CONDUCTOR_CATALOG_ROOTS"

# path -> (mtime_ns, version, entries)
_catalog_cache: dict[str, tuple[int, int, tuple[ModelCatalogEntry, ...]]] = {}
_catalog_cache_lock = threading.RLock()

# Shared defaults for token estimates (must match ConductorSettings defaults).
DEFAULT_INPUT_TOKENS_ESTIMATE: int = 500
DEFAULT_OUTPUT_TOKENS_ESTIMATE: int = 200


@dataclass(frozen=True)
class ModelCatalogEntry:
    """One row from the bounded ``models.yml`` catalog."""

    model_id: str
    provider: str
    input_cost_per_1k: float
    output_cost_per_1k: float
    latency_class: str
    context_limit: int
    quality_floor: float
    allowed_tenants: frozenset[str]
    allowed_features: frozenset[str]
    capabilities: frozenset[str]
    policy_class: str


@register_error("ROUTER_CATALOG_ERROR")
class ModelCatalogError(ContextUnityError):
    """Invalid or unreadable models.yml catalog (operator config / allowlist)."""

    code: str = "ROUTER_CATALOG_ERROR"
    message: str = "Models catalog invalid"


def clear_model_catalog_cache() -> None:
    """Drop in-process catalog cache (tests / catalog reloads)."""
    with _catalog_cache_lock:
        _catalog_cache.clear()


def catalog_allowed_roots() -> tuple[Path, ...]:
    """Operator catalog roots from ``CU_ROUTER_CONDUCTOR_CATALOG_ROOTS`` only.

    Value is ``os.pathsep``-separated absolute (or ``~``-expanded) paths.
    When unset or empty, **no** path is allowed — fail closed. There is no
    cwd or package-relative heuristic.
    """
    raw = (get_env(_ENV_CATALOG_ROOTS) or "").strip()
    if not raw:
        return ()
    roots: list[Path] = []
    seen: set[str] = set()
    for part in raw.split(pathsep):
        part = part.strip()
        if not part:
            continue
        root = Path(part).expanduser().resolve()
        key = str(root)
        if key in seen:
            continue
        seen.add(key)
        roots.append(root)
    return tuple(roots)


def assert_catalog_path_allowed(path: Path) -> Path:
    """Resolve ``path`` and reject files outside the catalog root allowlist.

    Also rejects non-files and enforces ``MAX_CATALOG_BYTES`` via ``stat``.
    """
    resolved = path.expanduser().resolve()
    if not resolved.is_file():
        raise ModelCatalogError(f"models catalog not found: {resolved}")

    roots = catalog_allowed_roots()
    if not any(_is_relative_to(resolved, root) for root in roots):
        raise ModelCatalogError(
            f"models catalog path {resolved} is outside allowed catalog roots "
            f"{[str(r) for r in roots]}; set {_ENV_CATALOG_ROOTS} for operator roots"
        )

    size = resolved.stat().st_size
    if size > MAX_CATALOG_BYTES:
        raise ModelCatalogError(
            f"models catalog {resolved} exceeds max size {MAX_CATALOG_BYTES} bytes (got {size})"
        )
    return resolved


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _required_str(raw: object, field: str, *, model_id: str) -> str:
    val = as_str(raw).strip()
    if not val:
        raise ModelCatalogError(f"model {model_id!r} missing non-empty {field}")
    return val


def _required_float(raw: object, field: str, *, model_id: str) -> float:
    val = as_float(raw, default=float("nan"))
    if not math.isfinite(val):
        raise ModelCatalogError(f"model {model_id!r} has invalid {field}")
    if val < 0.0:
        raise ModelCatalogError(f"model {model_id!r} has negative {field}")
    return val


def _required_int(raw: object, field: str, *, model_id: str) -> int:
    val = as_int(raw, default=0)
    if val < 1:
        raise ModelCatalogError(f"model {model_id!r} has invalid {field}")
    return val


def _string_set(raw: object, field: str, *, model_id: str) -> frozenset[str]:
    if not is_object_list(raw):
        raise ModelCatalogError(f"model {model_id!r} field {field} must be a list")
    out = frozenset(item.strip() for item in raw if isinstance(item, str) and item.strip())
    if not out:
        raise ModelCatalogError(f"model {model_id!r} field {field} must not be empty")
    return out


def _parse_entry(raw: object) -> ModelCatalogEntry:
    if not is_json_dict(raw):
        raise ModelCatalogError("model row must be a JSON object")
    model_id = as_str(raw.get("id")).strip()
    if not model_id:
        raise ModelCatalogError("model row missing non-empty id")
    latency = as_str(raw.get("latency_class"), default="medium").strip() or "medium"
    if latency not in ("low", "medium", "high"):
        raise ModelCatalogError(f"model {model_id!r} has invalid latency_class")
    quality_floor = _required_float(raw.get("quality_floor"), "quality_floor", model_id=model_id)
    if quality_floor > 1.0:
        raise ModelCatalogError(f"model {model_id!r} quality_floor must be <= 1")
    provider = _required_str(raw.get("provider"), "provider", model_id=model_id)
    try:
        model_id = validate_model_reference(model_id, field_name=f"model {model_id!r} id")
    except ValueError as exc:
        raise ModelCatalogError(str(exc)) from exc
    model_provider, model_name = model_id.split("/", 1)
    if not model_name or model_provider != provider:
        raise ModelCatalogError(
            f"model {model_id!r} provider must match its id prefix {model_provider!r}"
        )
    return ModelCatalogEntry(
        model_id=model_id,
        provider=provider,
        input_cost_per_1k=_required_float(
            raw.get("input_cost_per_1k"), "input_cost_per_1k", model_id=model_id
        ),
        output_cost_per_1k=_required_float(
            raw.get("output_cost_per_1k"), "output_cost_per_1k", model_id=model_id
        ),
        latency_class=latency,
        context_limit=_required_int(raw.get("context_limit"), "context_limit", model_id=model_id),
        quality_floor=quality_floor,
        allowed_tenants=_string_set(
            raw.get("allowed_tenants"), "allowed_tenants", model_id=model_id
        ),
        allowed_features=_string_set(
            raw.get("allowed_features"), "allowed_features", model_id=model_id
        ),
        capabilities=_string_set(raw.get("capabilities"), "capabilities", model_id=model_id),
        policy_class=_required_str(raw.get("policy_class"), "policy_class", model_id=model_id),
    )


def load_model_catalog(path: str | Path, *, use_cache: bool = True) -> list[ModelCatalogEntry]:
    """Load and schema-validate a versioned ``models.yml`` catalog.

    Cache key is the resolved path; invalidates when file ``st_mtime_ns`` changes.
    Path must be under the catalog root allowlist and within size limits.
    """
    resolved = assert_catalog_path_allowed(Path(path))
    key = str(resolved)
    mtime_ns = resolved.stat().st_mtime_ns

    if use_cache:
        with _catalog_cache_lock:
            cached = _catalog_cache.get(key)
            if cached is not None and cached[0] == mtime_ns:
                return list(cached[2])

    # Re-check size after open (TOCTOU-light); still bounded by MAX_CATALOG_BYTES.
    size = resolved.stat().st_size
    if size > MAX_CATALOG_BYTES:
        raise ModelCatalogError(
            f"models catalog {resolved} exceeds max size {MAX_CATALOG_BYTES} bytes (got {size})"
        )
    text = resolved.read_text(encoding="utf-8")
    if len(text.encode("utf-8")) > MAX_CATALOG_BYTES:
        raise ModelCatalogError(f"models catalog {resolved} exceeds max size after decode")

    try:
        data = yaml_load(StringIO(text))
    except Exception as exc:
        # Wire boundary: yaml/pydantic parse failures → typed catalog error (fail closed).
        raise ModelCatalogError(f"models catalog YAML invalid at {resolved}: {exc}") from exc
    if not is_json_dict(data):
        raise ModelCatalogError(f"models catalog root must be a mapping: {resolved}")

    version = as_int(data.get("version"), default=0)
    if version not in _SUPPORTED_CATALOG_VERSIONS:
        raise ModelCatalogError(
            f"unsupported models.yml schema version {version!r} at {resolved}; "
            f"supported={sorted(_SUPPORTED_CATALOG_VERSIONS)}"
        )

    models_raw = data.get("models")
    if not isinstance(models_raw, list):
        raise ModelCatalogError(f"models.yml 'models' must be a list: {resolved}")

    out: list[ModelCatalogEntry] = []
    seen: set[str] = set()
    for item in models_raw:
        entry = _parse_entry(item)
        if entry.model_id in seen:
            raise ModelCatalogError(f"duplicate model id {entry.model_id!r} in {resolved}")
        seen.add(entry.model_id)
        out.append(entry)

    if not out:
        raise ModelCatalogError(f"models.yml has no valid model rows: {resolved}")

    frozen = tuple(out)
    if use_cache:
        with _catalog_cache_lock:
            _catalog_cache[key] = (mtime_ns, version, frozen)
    return list(frozen)


def estimate_cost_usd(
    entry: ModelCatalogEntry,
    *,
    input_tokens: int,
    output_tokens: int,
) -> float:
    """Estimate USD cost for a token budget against catalog unit prices.

    ``input_tokens`` / ``output_tokens`` are required — use
    :data:`DEFAULT_INPUT_TOKENS_ESTIMATE` / :data:`DEFAULT_OUTPUT_TOKENS_ESTIMATE`
    (or ``ConductorSettings`` / request estimates) explicitly. No silent defaults.
    """
    if input_tokens < 0 or output_tokens < 0:
        raise ValueError("token estimates must be non-negative")
    return (input_tokens / 1000.0) * entry.input_cost_per_1k + (
        output_tokens / 1000.0
    ) * entry.output_cost_per_1k


def tenant_allowed(entry: ModelCatalogEntry, tenant_id: object) -> bool:
    """Whether catalog policy allows this tenant (``*`` = all).

    Empty / non-string tenant is never allowed (fail closed — no silent ``*`` match).
    """
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        return False
    if "*" in entry.allowed_tenants:
        return True
    return tenant_id in entry.allowed_tenants


def find_model(catalog: list[ModelCatalogEntry], model_id: str) -> ModelCatalogEntry | None:
    """Lookup by model id."""
    for entry in catalog:
        if entry.model_id == model_id:
            return entry
    return None


__all__ = [
    "DEFAULT_INPUT_TOKENS_ESTIMATE",
    "DEFAULT_OUTPUT_TOKENS_ESTIMATE",
    "MAX_CATALOG_BYTES",
    "ModelCatalogEntry",
    "ModelCatalogError",
    "assert_catalog_path_allowed",
    "catalog_allowed_roots",
    "clear_model_catalog_cache",
    "estimate_cost_usd",
    "find_model",
    "load_model_catalog",
    "tenant_allowed",
]
