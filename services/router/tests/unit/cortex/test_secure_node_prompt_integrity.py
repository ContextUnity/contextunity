"""Prompt-integrity behavior for secure nodes."""

from types import SimpleNamespace

import pytest
from contextunity.core.exceptions import TamperDetectedError
from contextunity.core.tokens import ContextToken

from contextunity.router.cortex.secure_node import make_secure_node

from .secure_node_test_support import _set_token, _sync_node, _tenant_scope_default, root_token

__all__ = ["_set_token", "_tenant_scope_default", "root_token"]

# ── 13. Prompt Integrity Key Material ─────────────────────────────────────


@pytest.mark.asyncio
async def test_prompt_integrity_without_platform_secret_fails_closed(_set_token, monkeypatch):
    """Signed prompt must fail closed when CU_PLATFORM_SECRET is unavailable."""
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: SimpleNamespace(
            local_mode=False,
            security=SimpleNamespace(platform_secret="", project_secret=""),
        ),
    )
    # Open-source mode: no Shield → HMAC verification path.
    monkeypatch.setattr("contextunity.router.service.shield_client.get_shield_url", lambda: "")

    secure = make_secure_node("planner", _sync_node, requires_llm=False)
    state = {
        "state": "init",
        "metadata": {
            "project_config": {
                "project_id": "test-project",
                "allowed_tenants": ["default"],
                "nodes": [
                    {
                        "name": "planner",
                        "prompt_signature": "test-project:hmac-001.payload.signature",
                    }
                ],
                "graph": {
                    "default": {
                        "config": {"planner_prompt": "Use verified prompt only."},
                        "nodes": [],
                    }
                },
            }
        },
    }

    with pytest.raises(TamperDetectedError, match="CU_PLATFORM_SECRET"):
        await secure(state, {})


@pytest.mark.asyncio
async def test_prompt_integrity_uses_cu_platform_secret(_set_token, monkeypatch):
    """Runtime prompt verification uses the same CU_PLATFORM_SECRET as SDK signing."""
    from contextunity.core.sdk.prompt_integrity import sign_prompt
    from contextunity.core.signing import HmacBackend

    prompt = "Use verified prompt only."
    signature = sign_prompt(prompt, HmacBackend("test-project", "s3cr3t"))
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: SimpleNamespace(
            local_mode=False,
            security=SimpleNamespace(platform_secret="s3cr3t", project_secret=""),
        ),
    )
    # Open-source mode: no Shield → HMAC verification path.
    monkeypatch.setattr("contextunity.router.service.shield_client.get_shield_url", lambda: "")

    secure = make_secure_node("planner", _sync_node, requires_llm=False)
    state = {
        "state": "init",
        "metadata": {
            "project_config": {
                "project_id": "test-project",
                "allowed_tenants": ["default"],
                "nodes": [{"name": "planner", "prompt_signature": signature}],
                "graph": {"default": {"config": {"planner_prompt": prompt}, "nodes": []}},
            }
        },
    }

    await secure(state, {})


@pytest.mark.asyncio
async def test_prompt_integrity_stripped_signature_fails_closed(_set_token, monkeypatch):
    """A node that ships an LLM prompt but no signature is treated as tampering.

    Regression for WS-9: an attacker must not be able to bypass prompt-integrity
    verification simply by removing ``prompt_signature`` from the manifest while
    keeping (or injecting) the prompt text.
    """
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: SimpleNamespace(
            local_mode=False,
            security=SimpleNamespace(platform_secret="s3cr3t", project_secret=""),
        ),
    )
    # Open-source mode: no Shield → HMAC verification path.
    monkeypatch.setattr("contextunity.router.service.shield_client.get_shield_url", lambda: "")

    secure = make_secure_node("planner", _sync_node, requires_llm=False)
    state = {
        "state": "init",
        "metadata": {
            "project_config": {
                "project_id": "test-project",
                "allowed_tenants": ["default"],
                # Node carries NO prompt_signature …
                "nodes": [{"name": "planner"}],
                "graph": {
                    "default": {
                        # … but a prompt is present (possibly injected).
                        "config": {"planner_prompt": "Injected unsigned prompt."},
                        "nodes": [],
                    }
                },
            }
        },
    }

    with pytest.raises(TamperDetectedError, match="no integrity signature"):
        await secure(state, {})


@pytest.mark.asyncio
async def test_prompt_integrity_shield_enabled_skips_local_hmac(_set_token, monkeypatch):
    """Shield-enabled projects do not need router-local prompt signatures."""
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: SimpleNamespace(
            local_mode=False,
            security=SimpleNamespace(platform_secret="", project_secret=""),
        ),
    )
    monkeypatch.setattr(
        "contextunity.router.service.shield_client.shield_verify_secret",
        lambda *a, **k: pytest.fail("secure_node must not compare prompts via Shield"),
    )

    secure = make_secure_node("planner", _sync_node, requires_llm=False)
    state = {
        "state": "init",
        "metadata": {
            "project_config": {
                "project_id": "test-project",
                "allowed_tenants": ["default"],
                "services": {"shield": {"enabled": True}},
                "nodes": [{"name": "planner"}],
                "graph": {
                    "default": {"config": {"planner_prompt": "Use Shield prompt."}, "nodes": []}
                },
            }
        },
    }

    await secure(state, {})


@pytest.mark.asyncio
async def test_shield_prompt_ref_gets_project_node_identity(_set_token, monkeypatch):
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: SimpleNamespace(
            local_mode=False,
            security=SimpleNamespace(platform_secret="", project_secret=""),
        ),
    )

    secure = make_secure_node(
        "planner",
        _sync_node,
        {"name": "planner", "type": "llm", "prompt_ref": "src/prompts.py::PLANNER"},
        requires_llm=True,
    )
    state = {
        "state": "init",
        "metadata": {
            "project_config": {
                "project_id": "test-project",
                "allowed_tenants": ["default"],
                "services": {"shield": {"enabled": True}},
                "policy": {"models": {"llm": {"default": "openai/gpt-5-mini"}}},
                "nodes": [
                    {
                        "name": "planner",
                        "type": "llm",
                        "prompt_ref": "src/prompts.py::PLANNER",
                    }
                ],
                "graph": {"default": {"config": {}, "nodes": []}},
            }
        },
    }

    result = await secure(state, {})

    captured: ContextToken = result["__captured_token__"]
    assert captured.has_permission("shield:secrets:read")
    assert captured.agent_id == "node:test-project:planner"


@pytest.mark.asyncio
async def test_prompt_integrity_shield_url_does_not_select_shield_mode(_set_token, monkeypatch):
    """A global Shield URL must not bypass OSS HMAC checks for this project."""
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: SimpleNamespace(
            local_mode=False,
            security=SimpleNamespace(platform_secret="", project_secret=""),
        ),
    )
    monkeypatch.setattr(
        "contextunity.router.service.shield_client.get_shield_url", lambda: "shield:50054"
    )

    secure = make_secure_node("planner", _sync_node, requires_llm=False)
    state = {
        "state": "init",
        "metadata": {
            "project_config": {
                "project_id": "test-project",
                "allowed_tenants": ["default"],
                "services": {"shield": {"enabled": False}},
                "nodes": [{"name": "planner"}],
                "graph": {
                    "default": {"config": {"planner_prompt": "Unsigned prompt."}, "nodes": []}
                },
            }
        },
    }

    with pytest.raises(TamperDetectedError, match="no integrity signature|CU_PLATFORM_SECRET"):
        await secure(state, {})


@pytest.mark.asyncio
async def test_prompt_integrity_no_prompt_is_skipped(_set_token, monkeypatch):
    """A node without any LLM prompt has nothing to verify and must not raise."""
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: SimpleNamespace(
            local_mode=False,
            security=SimpleNamespace(platform_secret="", project_secret=""),
        ),
    )

    secure = make_secure_node("planner", _sync_node, requires_llm=False)
    state = {
        "state": "init",
        "metadata": {
            "project_config": {
                "project_id": "test-project",
                "allowed_tenants": ["default"],
                "nodes": [{"name": "planner"}],
                "graph": {"default": {"config": {}, "nodes": []}},
            }
        },
    }

    # No prompt → no signature required → no TamperDetectedError.
    await secure(state, {})
