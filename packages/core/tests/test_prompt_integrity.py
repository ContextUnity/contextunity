"""Prompt integrity: content-addressable version, HMAC tamper check, fail-closed bootstrap."""

from __future__ import annotations

from copy import deepcopy

import pytest
from contextunity.core.config import SharedConfig
from contextunity.core.config.models import SharedSecurityConfig
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.manifest.models import RouterRegistrationBundle
from contextunity.core.narrowing import as_json_dict, as_json_dict_list, as_str
from contextunity.core.sdk.bootstrap.manifest import (
    extract_node_prompts,
    sanitize_router_registration_bundle,
    sign_prompt_integrity,
)
from contextunity.core.sdk.prompt_integrity import compute_prompt_version, sign_prompt, verify_prompt
from contextunity.core.signing import HmacBackend
from contextunity.core.types import JsonDict, is_json_dict

pytestmark = pytest.mark.unit

_ASCII_PROMPT = "You are a helpful analyst for medical data."
_UNICODE_PROMPT = "Ти — медичний аналітик для НСЗУ.\nАналізуй дані пацієнтів."
_PROJECT_SECRET = "test-secret-key-123"


@pytest.fixture
def backend() -> HmacBackend:
    return HmacBackend(project_id="test-project", project_secret=_PROJECT_SECRET)


def _json_object(value: object) -> JsonDict:
    if not is_json_dict(value):
        raise TypeError("expected JSON object")
    return value


def _prompt_manifest(*, shield_enabled: bool = False, include_prompt: bool = True) -> JsonDict:
    config: JsonDict = {}
    if include_prompt:
        config["planner_prompt"] = "You are a planner."
    manifest: JsonDict = {
        "router": {
            "graph": {
                "nodes": [{"name": "planner"}],
                "config": config,
            }
        }
    }
    if shield_enabled:
        manifest["services"] = {"shield": {"enabled": True}}
    return manifest


def _first_graph_node(manifest: JsonDict) -> JsonDict:
    router = as_json_dict(manifest.get("router"))
    graph = as_json_dict(router.get("graph"))
    nodes = as_json_dict_list(graph.get("nodes"))
    assert nodes
    return nodes[0]


def _patch_platform_secret(monkeypatch: pytest.MonkeyPatch, secret: str) -> None:
    config = SharedConfig(
        local_mode=False,
        security=SharedSecurityConfig(platform_secret=secret, project_secret=""),
    )
    monkeypatch.setattr("contextunity.core.config.get_core_config", lambda: config)


class TestComputePromptVersion:
    @pytest.mark.parametrize("text", ["", _ASCII_PROMPT, "Ти — медичний аналітик."])
    def test_deterministic(self, text: str) -> None:
        first = compute_prompt_version(text)
        second = compute_prompt_version(text)
        assert first == second
        assert len(first) == 8
        assert all(char in "0123456789abcdef" for char in first)

    def test_different_text_different_version(self) -> None:
        v1 = compute_prompt_version("You are a helpful analyst.")
        v2 = compute_prompt_version("You are a helpful analyst!")
        assert v1 != v2


class TestSignAndVerify:
    def test_verify_valid_signature(self, backend: HmacBackend) -> None:
        signature = sign_prompt(_UNICODE_PROMPT, backend)
        assert signature.count(".") == 2
        assert verify_prompt(_UNICODE_PROMPT, signature, backend) is True

    def test_verify_tampered_text(self, backend: HmacBackend) -> None:
        signature = sign_prompt(_ASCII_PROMPT, backend)
        assert verify_prompt(_ASCII_PROMPT + " INJECTED INSTRUCTION.", signature, backend) is False

    def test_verify_wrong_backend(self, backend: HmacBackend) -> None:
        text = "You are a helpful analyst."
        signature = sign_prompt(text, backend)
        other = HmacBackend(project_id="test-project", project_secret="wrong-secret")
        assert verify_prompt(text, signature, other) is False

    @pytest.mark.parametrize("signature", ["", "invalid.signature.string"])
    def test_verify_corrupted_signature(self, backend: HmacBackend, signature: str) -> None:
        assert verify_prompt("You are a helpful analyst.", signature, backend) is False

    def test_signature_size_is_compact(self, backend: HmacBackend) -> None:
        sig_short = sign_prompt("Short.", backend)
        sig_long = sign_prompt("x" * 10_000, backend)
        assert abs(len(sig_short) - len(sig_long)) < 10
        assert len(sig_short) < 200
        assert len(sig_long) < 200


class TestSignPromptIntegrityFailClosed:
    def test_prompts_without_secret_raise(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch_platform_secret(monkeypatch, "")
        with pytest.raises(ConfigurationError, match="CU_PLATFORM_SECRET"):
            sign_prompt_integrity(_prompt_manifest(), "proj-1")

    def test_no_prompts_without_secret_is_noop(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch_platform_secret(monkeypatch, "")
        manifest = _prompt_manifest(include_prompt=False)
        before = deepcopy(manifest)
        sign_prompt_integrity(manifest, "proj-1")
        assert manifest == before

    def test_prompts_with_secret_are_signed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch_platform_secret(monkeypatch, _PROJECT_SECRET)
        manifest = _prompt_manifest()
        sign_prompt_integrity(manifest, "proj-1")
        node = _first_graph_node(manifest)
        assert as_str(node.get("prompt_signature"))
        assert as_str(node.get("prompt_version"))

    def test_shield_enabled_prompts_without_secret_are_versioned_not_signed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_platform_secret(monkeypatch, "")
        manifest = _prompt_manifest(shield_enabled=True)
        sign_prompt_integrity(manifest, "proj-1")
        node = _first_graph_node(manifest)
        assert as_str(node.get("prompt_version"))
        assert "prompt_signature" not in node


class TestExtractNodePrompts:
    def test_single_graph_collects_prompts(self) -> None:
        manifest = _json_object(
            {
                "router": {
                    "graph": {
                        "nodes": [
                            {"name": "planner"},
                            {"name": "verifier"},
                            {"name": "tool_execution"},
                        ],
                        "config": {
                            "planner_prompt": "You are a planner.",
                            "verifier_prompt": "You are a verifier.",
                        },
                    }
                }
            }
        )
        assert extract_node_prompts(manifest) == {
            "planner": "You are a planner.",
            "verifier": "You are a verifier.",
        }

    def test_named_subgraphs_collected(self) -> None:
        manifest = _json_object(
            {
                "router": {
                    "graph": {
                        "default": {
                            "nodes": [{"name": "planner"}],
                            "config": {"planner_prompt": "Plan."},
                        },
                        "review": {
                            "nodes": [{"name": "verifier"}],
                            "config": {"verifier_prompt": "Verify."},
                        },
                    }
                }
            }
        )
        assert extract_node_prompts(manifest) == {
            "default/planner": "Plan.",
            "review/verifier": "Verify.",
        }

    def test_same_node_name_in_two_graphs_does_not_collide(self) -> None:
        manifest = _json_object(
            {
                "router": {
                    "graph": {
                        "alpha": {
                            "nodes": [{"name": "planner"}],
                            "config": {"planner_prompt": "Plan A."},
                        },
                        "beta": {
                            "nodes": [{"name": "planner"}],
                            "config": {"planner_prompt": "Plan B."},
                        },
                    }
                }
            }
        )
        assert extract_node_prompts(manifest) == {
            "alpha/planner": "Plan A.",
            "beta/planner": "Plan B.",
        }

    def test_no_router_graph_is_empty(self) -> None:
        assert extract_node_prompts(_json_object({"project": {"id": "x"}})) == {}


class TestShieldPromptBundleSanitizer:
    def test_removes_shield_prompt_text_without_touching_other_entries(self) -> None:
        bundle = RouterRegistrationBundle(
            project_id="sample_project",
            graph={
                "default": {
                    "nodes": [
                        {
                            "name": "planner",
                            "prompt_ref": "src/prompts.py::PLANNER",
                            "prompt_version": "1234abcd",
                        },
                        {"name": "verifier"},
                        {"name": "draft", "prompt_ref": " "},
                    ],
                    "config": {
                        "planner_prompt": "Shield-owned prompt text",
                        "verifier_prompt": "local non-ref prompt",
                        "draft_prompt": "local blank-ref prompt",
                    },
                },
                "malformed": ["unexpected graph payload"],
            },
        )
        sanitize_router_registration_bundle(bundle)
        config = as_json_dict(as_json_dict(bundle.graph.get("default")).get("config"))
        assert "planner_prompt" not in config
        assert as_str(config.get("verifier_prompt")) == "local non-ref prompt"
        assert as_str(config.get("draft_prompt")) == "local blank-ref prompt"
