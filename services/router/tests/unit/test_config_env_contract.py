"""Router config environment contract regressions."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from contextunity.router.core.config import get_core_config, reset_core_config
from contextunity.router.core.config.main import RouterConfig


def test_router_nested_env_overrides_do_not_wipe_siblings(monkeypatch):
    """Scalar env overrides must preserve sibling model keys.

    fallback_llms is now YAML-only (compound env var parsing removed).
    """
    reset_core_config()
    monkeypatch.setenv("CU_ROUTER_DEFAULT_LLM", "openai/my-model")

    cfg = get_core_config()

    assert cfg.models.default_llm == "openai/my-model"
    # fallback_llms is YAML-only; env var no longer parsed
    assert cfg.models.fallback_llms == []
    reset_core_config()


def test_router_brain_grpc_url_is_canonical(monkeypatch):
    """CU_BRAIN_GRPC_URL sets brain_url in SharedConfig (core factory)."""
    from contextunity.core.config import get_core_config as get_shared_config
    from contextunity.core.config import reset_core_config as reset_shared_config

    reset_core_config()
    reset_shared_config()
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "cu-url")

    shared = get_shared_config()
    assert shared.brain_url == "cu-url"

    reset_core_config()
    reset_shared_config()


def test_router_synapse_lookup_rollout_flag_defaults_off_and_env_enables(monkeypatch):
    reset_core_config()
    assert get_core_config().memory.synapse_lookup.enabled is False

    reset_core_config()
    monkeypatch.setenv("CU_ROUTER_MEMORY_SYNAPSE_LOOKUP_ENABLED", "true")

    assert get_core_config().memory.synapse_lookup.enabled is True
    reset_core_config()


def test_brain_read_controls_default_off_and_env_resolve(monkeypatch) -> None:
    reset_core_config()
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
    reset_core_config()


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
        RouterConfig.model_validate(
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
        RouterConfig.model_validate(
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
        RouterConfig.model_validate({"memory": {"brain_reads": {"bulkhead": {"enabled": True}}}})


def test_router_config_rejects_unknown_security_field() -> None:
    with pytest.raises(ValidationError, match="tls_require_client_authx"):
        RouterConfig.model_validate({"tls_require_client_authx": False})


def test_auto_extract_coordination_lease_resolves_from_env(monkeypatch) -> None:
    reset_core_config()
    monkeypatch.setenv("CU_ROUTER_MEMORY_AUTO_EXTRACT_COORDINATION_LEASE_SECONDS", "180")
    assert get_core_config().memory.auto_extract.coordination_lease_seconds == 180
    reset_core_config()


def test_deployed_auto_extract_requires_redis() -> None:
    with pytest.raises(ValidationError, match="requires Redis"):
        RouterConfig.model_validate(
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
