"""Router config environment contract regressions."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from pydantic import ValidationError

from contextunity.router.core.config import get_core_config, reset_core_config
from contextunity.router.core.config.main import RouterConfig
from contextunity.router.core.config.models import ModelsConfig


@pytest.fixture(autouse=True)
def reset_router_config_registry() -> Iterator[None]:
    """Keep each env parse isolated from Router's cached registry.

    The suite-level shared-config fixture owns the Core registry reset.
    """
    reset_core_config()
    yield
    reset_core_config()


def test_router_nested_env_overrides_do_not_wipe_siblings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scalar env overrides must preserve sibling model keys.

    fallback_llms is now YAML-only (compound env var parsing removed).
    """
    monkeypatch.setenv("CU_ROUTER_DEFAULT_LLM", "openai/my-model")

    cfg = get_core_config()

    assert cfg.models.default_llm == "openai/my-model"
    # fallback_llms is YAML-only; env var no longer parsed
    assert cfg.models.fallback_llms == []


def test_typesafe_credential_uses_only_typesafe_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """The TypeSafe provider reads its own vendor credential variable."""
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    monkeypatch.setenv("JEV_API_KEY", "old-key")
    assert get_core_config().typesafe.api_key == ""

    reset_core_config()
    monkeypatch.setenv("TYPESAFE_API_KEY", "new-key")
    assert get_core_config().typesafe.api_key == "new-key"


def test_router_default_llm_is_luna_without_an_explicit_override() -> None:
    """The C0 baseline resolves to Luna while explicit env remains authoritative."""
    assert ModelsConfig().default_llm == "openai/gpt-5.6-luna"


def test_engram_model_inherits_router_default_unless_overridden() -> None:
    """The selected Engram model follows the same C0 default as Router."""
    config = RouterConfig.model_validate(
        {
            "models": {"default_llm": "openai/default-model"},
            "memory": {"engram_consolidation": {"enabled": True}},
        }
    )
    settings = config.memory.engram_consolidation
    assert settings.model_id is None
    assert settings.effective_model_id(config.models.default_llm) == "openai/default-model"

    overridden = RouterConfig.model_validate(
        {
            "models": {"default_llm": "openai/default-model"},
            "memory": {
                "engram_consolidation": {"enabled": True, "model_id": "openai/engram-model"}
            },
        }
    )
    assert (
        overridden.memory.engram_consolidation.effective_model_id(overridden.models.default_llm)
        == "openai/engram-model"
    )


def test_router_brain_grpc_url_is_canonical(monkeypatch: pytest.MonkeyPatch) -> None:
    """CU_BRAIN_GRPC_URL sets Router's inherited shared brain endpoint."""

    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "cu-url")

    assert get_core_config().brain_url == "cu-url"


def test_router_synapse_lookup_rollout_flag_defaults_off_and_env_enables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert get_core_config().memory.synapse_lookup.enabled is False

    reset_core_config()
    monkeypatch.setenv("CU_ROUTER_MEMORY_SYNAPSE_LOOKUP_ENABLED", "true")

    assert get_core_config().memory.synapse_lookup.enabled is True


def test_graph_first_retrieval_c0_gate_has_closed_defaults_and_one_env_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    defaults = get_core_config().memory.graph_first_retrieval
    assert defaults.enabled is False
    assert defaults.max_cells == 50
    assert defaults.max_engrams == 5
    assert defaults.max_graph_hops == 3
    assert defaults.vector_fallback_limit == 20
    assert defaults.rrf_enabled is False
    assert defaults.rrf_k == 60

    reset_core_config()
    monkeypatch.setenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED", "true")
    monkeypatch.setenv("CU_ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED", "false")
    monkeypatch.setenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_MAX_CELLS", "1")
    enabled = get_core_config().memory.graph_first_retrieval
    assert enabled.enabled is True
    assert enabled.max_cells == 50

    with pytest.raises(ValidationError, match="unexpected"):
        _ = RouterConfig.model_validate({"memory": {"graph_first_retrieval": {"unexpected": True}}})
    with pytest.raises(ValidationError):
        _ = RouterConfig.model_validate(
            {"memory": {"graph_first_retrieval": {"max_graph_hops": 6}}}
        )


def test_brain_read_controls_default_off_and_env_resolve(monkeypatch: pytest.MonkeyPatch) -> None:
    controls = get_core_config().memory.brain_reads
    assert controls.bulkhead.enabled is False
    assert controls.coalescing.enabled is False
    assert controls.degradation.enabled is False

    reset_core_config()
    monkeypatch.setenv("CU_ROUTER_UDB_ENABLED", "true")
    monkeypatch.setenv("CU_ROUTER_UDB_FAULT_SPOOL_ENABLED", "true")
    monkeypatch.setenv("CU_ROUTER_BRAIN_READS_BULKHEAD_ENABLED", "true")
    monkeypatch.setenv("CU_ROUTER_BRAIN_READS_PER_TENANT_QUEUE_LIMIT", "7")
    monkeypatch.setenv("CU_ROUTER_BRAIN_READS_COALESCING_ENABLED", "true")
    monkeypatch.setenv("CU_ROUTER_BRAIN_READS_PER_TENANT_MAX_INFLIGHT", "11")
    monkeypatch.setenv("CU_ROUTER_BRAIN_READS_DEGRADATION_ENABLED", "true")
    controls = get_core_config().memory.brain_reads
    assert controls.bulkhead.enabled is True
    assert controls.bulkhead.per_tenant_queue_limit == 7
    assert controls.coalescing.enabled is True
    assert controls.coalescing.per_tenant_max_inflight == 11
    assert controls.degradation.enabled is True


def test_brain_read_bulkhead_config_accepts_immediate_only_queue() -> None:
    config = RouterConfig.model_validate(
        {
            "memory": {
                "brain_reads": {
                    "bulkhead": {
                        "max_queue": 0,
                        "per_tenant_queue_limit": 0,
                    }
                }
            }
        }
    )
    assert config.memory.brain_reads.bulkhead.max_queue == 0
    assert config.memory.brain_reads.bulkhead.per_tenant_queue_limit == 0

    with pytest.raises(ValidationError, match="cannot exceed global queue"):
        _ = RouterConfig.model_validate(
            {
                "memory": {
                    "brain_reads": {
                        "bulkhead": {
                            "max_queue": 0,
                            "per_tenant_queue_limit": 1,
                        }
                    }
                }
            }
        )


def test_brain_read_coalescer_narrows_omitted_tenant_limit_to_global_limit() -> None:
    config = RouterConfig.model_validate(
        {"memory": {"brain_reads": {"coalescing": {"max_inflight": 7}}}}
    )
    assert config.memory.brain_reads.coalescing.per_tenant_max_inflight == 7


def test_brain_read_coalescer_rejects_tenant_limit_above_global_limit() -> None:
    with pytest.raises(ValidationError, match="per-tenant inflight limit"):
        _ = RouterConfig.model_validate(
            {
                "memory": {
                    "brain_reads": {
                        "coalescing": {
                            "max_inflight": 2,
                            "per_tenant_max_inflight": 3,
                        }
                    }
                }
            }
        )


def test_brain_read_controls_require_durable_udb() -> None:
    with pytest.raises(ValidationError, match="require Router UDB"):
        _ = RouterConfig.model_validate(
            {"memory": {"brain_reads": {"bulkhead": {"enabled": True}}}}
        )


def test_router_config_rejects_unknown_security_field() -> None:
    with pytest.raises(ValidationError, match="tls_require_client_authx"):
        _ = RouterConfig.model_validate({"tls_require_client_authx": False})


def test_auto_extract_coordination_lease_resolves_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CU_ROUTER_MEMORY_AUTO_EXTRACT_COORDINATION_LEASE_SECONDS", "180")
    assert get_core_config().memory.auto_extract.coordination_lease_seconds == 180


def test_deployed_auto_extract_requires_redis() -> None:
    with pytest.raises(ValidationError, match="requires Redis"):
        _ = RouterConfig.model_validate(
            {
                "local_mode": False,
                "redis": {"enabled": False},
                "memory": {"auto_extract": {"enabled": True}},
            }
        )

    config = RouterConfig.model_validate(
        {
            "local_mode": True,
            "redis": {"enabled": False},
            "memory": {"auto_extract": {"enabled": True}},
        }
    )
    assert config.local_mode is True


pytestmark = pytest.mark.contract
