"""Prompt refs cross bootstrap out-of-band: strict validation, Shield upload, Router bundle."""

from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.config import reset_core_config
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.manifest import models as manifest_models
from contextunity.core.manifest.models import RouterRegistrationBundle
from contextunity.core.narrowing import as_json_dict, as_json_dict_list, as_str
from contextunity.core.parsing import json_dumps, yaml_load
from contextunity.core.sdk.bootstrap import api as bootstrap_api
from contextunity.core.sdk.bootstrap.manifest import (
    extract_node_prompts,
    resolve_prompt_refs,
    sanitize_router_registration_bundle,
    sign_prompt_integrity,
)
from contextunity.core.sdk.config import ProjectBootstrapConfig
from contextunity.core.sdk.identity import reset_project_identity, set_required_services
from contextunity.core.sdk.prompt_integrity import compute_prompt_version, sign_prompt
from contextunity.core.signing import HmacBackend, reset_signing_backend
from contextunity.core.types import JsonDict, is_json_dict

pytestmark = pytest.mark.unit

_SECRET = "test-platform-secret"
_UNSIGNED = "Prompt-integrity signing is mandatory"
_EXAMPLE = Path(manifest_models.__file__).parent / "examples" / "contextunity.project.yaml"
_MAIN = {
    "PLANNER_PROMPT": "plan the work",
    "AGENT_PROMPT": "research the question",
    "VERIFIER_PROMPT": "verify the answer",
    "VISUALIZER_PROMPT": "draw the result",
    "SECOND_PROMPT": "plan the second graph",
}
_VARIANTS = {"table": "draw a table", "chart": "draw a chart"}
_PROMPT_MAP: dict[str, str | JsonDict] = {
    **{f"src/app/prompts.py::{name}": text for name, text in _MAIN.items()},
    "src/app/prompts.py::VARIANTS": {**_VARIANTS, "empty": "", "number": 3},
}
# (graph, node) -> (main prompt variable, has variants)
_NODES = {
    ("my-project", "planner"): ("PLANNER_PROMPT", False),
    ("my-project", "research_agent"): ("AGENT_PROMPT", False),
    ("my-project", "verifier"): ("VERIFIER_PROMPT", False),
    ("my-project", "visualizer"): ("VISUALIZER_PROMPT", True),
    ("second", "planner"): ("SECOND_PROMPT", True),
}


@dataclass
class _Wire:
    """Payloads observed at the Router and Shield gRPC boundary."""

    registrations: list[JsonDict] = field(default_factory=list)
    secrets: dict[str, str] = field(default_factory=dict)

    def close(self) -> None:
        return None

    def RegisterManifest(self, request: contextunit_pb2.ContextUnit, **_: object) -> contextunit_pb2.ContextUnit:
        self.registrations.append(as_json_dict(ContextUnit.from_protobuf(request).payload))
        return ContextUnit(payload={"registered_tools": []}).to_protobuf(contextunit_pb2)

    def IssueSessionToken(self, request: object, **_: object) -> contextunit_pb2.ContextUnit:
        payload: dict[str, object] = {"session_token": "session", "kid": "kid", "expires_at": 4102444800.0}
        return ContextUnit(payload=payload).to_protobuf(contextunit_pb2)

    def PutSecret(self, request: contextunit_pb2.ContextUnit, **_: object) -> contextunit_pb2.ContextUnit:
        payload = as_json_dict(ContextUnit.from_protobuf(request).payload)
        path = as_str(payload.get("path"))
        if "/prompts/" in path:
            self.secrets[path] = as_str(payload.get("value"))
        return ContextUnit(payload={}).to_protobuf(contextunit_pb2)


def _fail_on_retry(delay: float) -> None:
    raise AssertionError(f"bootstrap retried after {delay}s")


@pytest.fixture
def wire(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Wire]:
    recorder = _Wire()

    def open_channel(_url: str) -> _Wire:
        return recorder

    def stub(_channel: object) -> _Wire:
        return recorder

    monkeypatch.setattr("contextunity.core.grpc_utils.create_channel_sync", open_channel)
    monkeypatch.setattr("contextunity.core.router_pb2_grpc.RouterServiceStub", stub)
    monkeypatch.setattr("contextunity.core.shield_pb2_grpc.ShieldServiceStub", stub)
    monkeypatch.setattr(time, "sleep", _fail_on_retry)
    for key in ("PLANNER_API", "AGENT_API", "VERIFIER_API", "VISUALIZER_API", "DEFAULT_MODEL"):
        monkeypatch.setenv(f"MY_{key}_KEY", "k")
    monkeypatch.setenv("CU_PLATFORM_SECRET", _SECRET)
    monkeypatch.setenv("CU_PROJECT_SECRET", _SECRET)
    _ = reset_core_config()
    reset_signing_backend()
    yield recorder
    set_required_services(None)
    reset_project_identity()
    reset_signing_backend()
    _ = reset_core_config()


def _write_project(root: Path, *, shield: bool | str, main_refs: bool = True, second_graph: str = "second") -> Path:
    """Write the packaged example plus a second graph and variant refs."""
    with _EXAMPLE.open(encoding="utf-8") as example:
        manifest = as_json_dict(yaml_load(example))
    as_json_dict(as_json_dict(manifest["services"])["shield"])["enabled"] = shield
    graphs = as_json_dict(as_json_dict(manifest["router"])["graph"])
    graphs[second_graph] = {
        "nodes": [{"name": "planner", "type": "llm", "prompt_ref": "src/app/prompts.py::SECOND_PROMPT"}],
        "edges": [{"from_node": "planner", "to_node": "__end__"}],
    }
    for (graph_key, node_name), (_, has_variants) in _NODES.items():
        key = second_graph if graph_key == "second" else graph_key
        for node in as_json_dict_list(as_json_dict(graphs[key])["nodes"]):
            if node["name"] == node_name and has_variants:
                node["prompt_variants_ref"] = "src/app/prompts.py::VARIANTS"
            if not main_refs:
                _ = node.pop("prompt_ref", None)
    path = root / "contextunity.project.yaml"
    path.write_text(json_dumps(manifest), encoding="utf-8")
    return path


def _register(manifest_path: Path, *, graceful_fallback: bool = False) -> object:
    return bootstrap_api.register_and_start(
        config=ProjectBootstrapConfig(
            manifest_path=str(manifest_path),
            router_url="dns:///router",
            brain_url="dns:///brain",
            shield_url="dns:///shield",
        ),
        prompt_map=_PROMPT_MAP,
        background=False,
        start_executor=False,
        graceful_fallback=graceful_fallback,
    )


@pytest.mark.parametrize(
    ("flag", "second_graph"),
    (
        pytest.param(True, "second", id="shield"),
        pytest.param(False, "second", id="no-shield"),
        pytest.param("true", "second", id="shield-quoted-true"),
        pytest.param(True, "nodes", id="shield-graph-named-nodes"),
        pytest.param(False, "nodes", id="no-shield-graph-named-nodes"),
    ),
)
def test_register_and_start_delivers_referenced_prompts(
    wire: _Wire, tmp_path: Path, flag: bool | str, second_graph: str
) -> None:
    shield = bool(flag)
    _ = _register(_write_project(tmp_path, shield=flag, second_graph=second_graph))

    (registration,) = wire.registrations
    graphs = as_json_dict(as_json_dict(registration["bundle"])["graph"])
    backend = HmacBackend("my-project", _SECRET)
    published: dict[str, str] = {}
    for (graph_key, node_name), (variable, has_variants) in _NODES.items():
        key = second_graph if graph_key == "second" else graph_key
        graph = as_json_dict(graphs[key])
        config = as_json_dict(graph["config"])
        (node,) = [n for n in as_json_dict_list(graph["nodes"]) if n["name"] == node_name]
        text = _MAIN[variable]
        path = f"my-project/prompts/{key}/{node_name}"
        published[path] = text
        published |= {f"{path}/{k}": v for k, v in _VARIANTS.items()} if has_variants else {}

        assert node["prompt_version"] == compute_prompt_version(text)
        assert node.get("prompt_signature") == (None if shield else sign_prompt(text, backend))
        versions = {k: compute_prompt_version(v) for k, v in _VARIANTS.items()} if has_variants else None
        assert node.get("prompt_variants_versions") == versions
        assert config.get(f"{node_name}_prompt") == (None if shield else text)
        assert config.get(f"{node_name}_sub_prompts") == (_VARIANTS if has_variants and not shield else None)

    assert wire.secrets == (published if shield else {})
    if shield:
        sent = json_dumps(registration)
        assert not [text for text in (*_MAIN.values(), *_VARIANTS.values()) if text in sent]


@pytest.mark.parametrize("graceful_fallback", (True, False), ids=("soft-degrade", "fail-closed"))
def test_register_and_start_rejects_unsigned_variant_only_prompts(
    wire: _Wire,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
    graceful_fallback: bool,
) -> None:
    manifest_path = _write_project(tmp_path, shield=False, main_refs=False)
    monkeypatch.delenv("CU_PLATFORM_SECRET")
    monkeypatch.delenv("CU_PROJECT_SECRET")
    _ = reset_core_config()

    if graceful_fallback:
        with caplog.at_level("ERROR"):
            result = _register(manifest_path, graceful_fallback=True)
        assert result is None
        (failure,) = [r for r in caplog.records if "Bootstrap failed" in r.getMessage()]
        assert failure.exc_info is not None
        assert failure.exc_info[0] is ConfigurationError
        assert _UNSIGNED in failure.getMessage()
    else:
        with pytest.raises(ConfigurationError, match=_UNSIGNED):
            _ = _register(manifest_path)

    assert not wire.registrations


@pytest.mark.parametrize(
    ("config", "prompt_map", "expected"),
    (
        pytest.param(
            {},
            {"main": "m", "variants": {"b": "2", "a": "1", "empty": "", "number": 3}},
            {"viz": "m", "viz/a": "1", "viz/b": "2"},
            id="flat-keys-ignore-unusable-variants",
        ),
        pytest.param(
            {"viz_prompt": "inline", "viz_sub_prompts": {"a": "inline-a"}},
            {},
            {"viz": "inline", "viz/a": "inline-a"},
            id="inline-config",
        ),
        pytest.param(
            {"viz_prompt": "inline", "viz_sub_prompts": {"a": "inline-a"}},
            {"main": "ref", "variants": {"a": "ref-a"}},
            {"viz": "ref", "viz/a": "ref-a"},
            id="ref-overrides-inline",
        ),
        pytest.param({}, {"main": {"a": "1"}, "variants": "text"}, {}, id="wrong-shapes"),
    ),
)
def test_legacy_graph_prompt_resolution_leaves_manifest_config_untouched(
    config: JsonDict, prompt_map: dict[str, str | JsonDict], expected: dict[str, str]
) -> None:
    node: JsonDict = {"name": "viz", "prompt_ref": "main", "prompt_variants_ref": "variants"}
    manifest: JsonDict = {
        "services": {"shield": {"enabled": True}},
        "router": {"graph": {"nodes": [node], "config": dict(config)}},
    }

    resolved = resolve_prompt_refs(manifest, prompt_map)
    sign_prompt_integrity(manifest, "p", resolved_prompts=resolved)

    assert extract_node_prompts(manifest, resolved_prompts=resolved) == expected
    assert as_json_dict(as_json_dict(manifest["router"])["graph"])["config"] == config
    assert node.get("prompt_version") == (compute_prompt_version(expected["viz"]) if expected else None)


@pytest.mark.parametrize(
    ("refs", "remaining"),
    (
        pytest.param({"prompt_ref": "m"}, {"n_sub_prompts"}, id="main-ref-only"),
        pytest.param({"prompt_variants_ref": "v"}, {"n_prompt"}, id="variants-ref-only"),
        pytest.param({"prompt_ref": " ", "prompt_variants_ref": ""}, {"n_prompt", "n_sub_prompts"}, id="blank"),
    ),
)
def test_sanitizer_strips_only_referenced_prompt_text(refs: dict[str, str], remaining: set[str]) -> None:
    bundle = RouterRegistrationBundle(
        graph={
            "broken": "not-a-graph",
            "g": {"nodes": [{"name": "n", **refs}], "config": {"n_prompt": "m", "n_sub_prompts": {"a": "1"}}},
        }
    )

    sanitize_router_registration_bundle(bundle)

    entry = bundle.graph["g"]
    assert is_json_dict(entry)
    assert set(as_json_dict(entry["config"])) == remaining
