"""Resolve effective RouterConductor policy: C0 ``router.yml`` ∪ C1 project manifest."""

from __future__ import annotations

from dataclasses import dataclass

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_int
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.router.core.config.main import get_core_config
from contextunity.router.cortex.types import RegisteredProjectConfig

logger = get_contextunit_logger(__name__)


@dataclass(frozen=True)
class ResolvedConductorPolicy:
    """Effective cost-aware selection settings after C0 ∪ C1 merge.

    Merge rule: deeper/project (C1) overrides service (C0) when the field is set.
    ``models_catalog_path`` is C0-only (operator); single catalog SoT.
    """

    cost_aware_enabled: bool
    models_catalog_path: str | None
    quality_threshold: float
    max_cost_usd: float | None
    default_safe_model: str | None
    pinned_model: str | None
    input_tokens_estimate: int
    output_tokens_estimate: int


def _optional_str(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _optional_bool(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    return None


def _warn_invalid_c1(field: str, value: object, expected: str) -> None:
    logger.warning(
        "conductor: ignoring invalid C1 field %s=%r; expected %s",
        field,
        value,
        expected,
    )


def _c1_conductor_block(project_config: RegisteredProjectConfig | None) -> JsonDict | None:
    if project_config is None:
        return None
    raw = project_config.get("conductor")
    if is_json_dict(raw):
        return raw
    return None


def _c1_policy_pinned_model(project_config: RegisteredProjectConfig | None) -> str | None:
    """Read the canonical explicit pin from ``router.config.policy.models.llm``."""
    if project_config is None:
        return None
    policy = project_config.get("policy")
    if not is_json_dict(policy):
        return None
    models = policy.get("models")
    if not is_json_dict(models):
        return None
    llm = models.get("llm")
    if not is_json_dict(llm):
        return None
    return _optional_str(llm.get("pinned_model"))


def resolve_conductor_policy(
    *,
    project_config: RegisteredProjectConfig | None = None,
) -> ResolvedConductorPolicy:
    """Merge C0 ``ConductorSettings`` with C1 ``router.config.conductor`` (if registered)."""
    c0 = get_core_config().conductor
    c1 = _c1_conductor_block(project_config)

    cost_aware = bool(c0.cost_aware_enabled)
    catalog = _optional_str(c0.models_catalog_path)
    quality = float(c0.quality_threshold)
    max_cost = c0.max_cost_usd
    default_safe = _optional_str(c0.default_safe_model)
    pinned_model = _c1_policy_pinned_model(project_config)
    in_tok = int(c0.input_tokens_estimate)
    out_tok = int(c0.output_tokens_estimate)

    if c1 is not None:
        if "cost_aware_enabled" in c1:
            c1_cost_aware = _optional_bool(c1.get("cost_aware_enabled"))
            if c1_cost_aware is None:
                _warn_invalid_c1("cost_aware_enabled", c1.get("cost_aware_enabled"), "bool")
            else:
                cost_aware = c1_cost_aware
        # SEC: models_catalog_path is operator-only (C0). Ignore C1 path so a
        # tenant-controlled project manifest cannot open arbitrary host files.
        if "models_catalog_path" in c1 and _optional_str(c1.get("models_catalog_path")) is not None:
            logger.warning(
                "conductor: ignoring C1 models_catalog_path=%r; catalog path is C0-only",
                c1.get("models_catalog_path"),
            )
        if "quality_threshold" in c1:
            c1_quality = _optional_float(c1.get("quality_threshold"))
            if c1_quality is None or not 0.0 <= c1_quality <= 1.0:
                _warn_invalid_c1("quality_threshold", c1.get("quality_threshold"), "float 0..1")
            else:
                quality = c1_quality
        if "max_cost_usd" in c1:
            mc = _optional_float(c1.get("max_cost_usd"))
            if mc is not None and mc > 0:
                max_cost = mc
            elif c1.get("max_cost_usd") is None:
                max_cost = None
            else:
                _warn_invalid_c1("max_cost_usd", c1.get("max_cost_usd"), "positive float or null")
        c1_safe = _optional_str(c1.get("default_safe_model"))
        if c1_safe is not None:
            default_safe = c1_safe
        if "input_tokens_estimate" in c1:
            in_tok = max(1, as_int(c1.get("input_tokens_estimate"), default=in_tok))
        if "output_tokens_estimate" in c1:
            out_tok = max(1, as_int(c1.get("output_tokens_estimate"), default=out_tok))

    return ResolvedConductorPolicy(
        cost_aware_enabled=cost_aware,
        models_catalog_path=catalog,
        quality_threshold=quality,
        max_cost_usd=max_cost,
        default_safe_model=default_safe,
        pinned_model=pinned_model,
        input_tokens_estimate=in_tok,
        output_tokens_estimate=out_tok,
    )


__all__ = [
    "ResolvedConductorPolicy",
    "resolve_conductor_policy",
]
