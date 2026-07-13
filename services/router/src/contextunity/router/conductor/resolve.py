"""Resolve effective RouterConductor policy: L0 ``router.yml`` ∪ L1 project manifest."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_int
from contextunity.core.types import is_json_dict

from contextunity.router.core.config.main import get_core_config

logger = get_contextunit_logger(__name__)


@dataclass(frozen=True)
class ResolvedConductorPolicy:
    """Effective cost-aware selection settings after L0 ∪ L1 merge.

    Merge rule: deeper/project (L1) overrides service (L0) when the field is set.
    ``models_catalog_path`` is L0-only (operator); single catalog SoT.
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


def _warn_invalid_l1(field: str, value: object, expected: str) -> None:
    logger.warning(
        "conductor: ignoring invalid L1 field %s=%r; expected %s",
        field,
        value,
        expected,
    )


def _l1_conductor_block(project_config: Mapping[str, object] | None) -> Mapping[str, object] | None:
    if project_config is None:
        return None
    raw = project_config.get("conductor")
    if is_json_dict(raw):
        return raw
    return None


def _l1_policy_pinned_model(project_config: Mapping[str, object] | None) -> str | None:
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
    project_config: Mapping[str, object] | None = None,
) -> ResolvedConductorPolicy:
    """Merge L0 ``ConductorSettings`` with L1 ``router.config.conductor`` (if registered)."""
    l0 = get_core_config().conductor
    l1 = _l1_conductor_block(project_config)

    cost_aware = bool(l0.cost_aware_enabled)
    catalog = _optional_str(l0.models_catalog_path)
    quality = float(l0.quality_threshold)
    max_cost = l0.max_cost_usd
    default_safe = _optional_str(l0.default_safe_model)
    pinned_model = _l1_policy_pinned_model(project_config)
    in_tok = int(l0.input_tokens_estimate)
    out_tok = int(l0.output_tokens_estimate)

    if l1 is not None:
        if "cost_aware_enabled" in l1:
            l1_cost_aware = _optional_bool(l1.get("cost_aware_enabled"))
            if l1_cost_aware is None:
                _warn_invalid_l1("cost_aware_enabled", l1.get("cost_aware_enabled"), "bool")
            else:
                cost_aware = l1_cost_aware
        # SEC: models_catalog_path is operator-only (L0). Ignore L1 path so a
        # tenant-controlled project manifest cannot open arbitrary host files.
        if "models_catalog_path" in l1 and _optional_str(l1.get("models_catalog_path")) is not None:
            logger.warning(
                "conductor: ignoring L1 models_catalog_path=%r; catalog path is L0-only",
                l1.get("models_catalog_path"),
            )
        if "quality_threshold" in l1:
            l1_quality = _optional_float(l1.get("quality_threshold"))
            if l1_quality is None or not 0.0 <= l1_quality <= 1.0:
                _warn_invalid_l1("quality_threshold", l1.get("quality_threshold"), "float 0..1")
            else:
                quality = l1_quality
        if "max_cost_usd" in l1:
            mc = _optional_float(l1.get("max_cost_usd"))
            if mc is not None and mc > 0:
                max_cost = mc
            elif l1.get("max_cost_usd") is None:
                max_cost = None
            else:
                _warn_invalid_l1("max_cost_usd", l1.get("max_cost_usd"), "positive float or null")
        l1_safe = _optional_str(l1.get("default_safe_model"))
        if l1_safe is not None:
            default_safe = l1_safe
        if "input_tokens_estimate" in l1:
            in_tok = max(1, as_int(l1.get("input_tokens_estimate"), default=in_tok))
        if "output_tokens_estimate" in l1:
            out_tok = max(1, as_int(l1.get("output_tokens_estimate"), default=out_tok))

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
