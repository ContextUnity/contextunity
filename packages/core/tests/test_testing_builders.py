"""Public contract of the registration bundle and terminal trace builders."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from contextunity.core.manifest.bundle_hash import compute_registration_bundle_hash
from contextunity.core.sdk.execution_trace import terminal_trace_digest, validate_terminal_trace_content
from contextunity.core.sdk.types import TerminalTraceWire
from contextunity.core.search_cells import terminal_project_scope_path
from contextunity.core.testing import (
    ManifestBundleBuilder,
    terminal_trace,
    terminal_trace_with_artifact_user,
)
from contextunity.core.types import JsonValue

pytestmark = pytest.mark.unit

_INPUTS: dict[str, Callable[[list[JsonValue]], ManifestBundleBuilder]] = {
    "constructor-graphs": lambda leaf: ManifestBundleBuilder(graphs={"g": {"nodes": leaf}}),
    "constructor-policy": lambda leaf: ManifestBundleBuilder(policy={"allowed_tools": leaf}),
    "constructor-services": lambda leaf: ManifestBundleBuilder(services={"brain": leaf}),
    "constructor-extra": lambda leaf: ManifestBundleBuilder(extra_fields={"extra": {"items": leaf}}),
    "constructor-default-graph": lambda leaf: ManifestBundleBuilder(default_graph={"choices": leaf}),
    "default-graph": lambda leaf: ManifestBundleBuilder().with_default_graph({"choices": leaf}),
    "graph": lambda leaf: ManifestBundleBuilder().with_graph("g", {"nodes": leaf}),
    "graphs": lambda leaf: ManifestBundleBuilder().with_graphs({"g": {"nodes": leaf}}),
    "federated-tools": lambda leaf: ManifestBundleBuilder().with_federated_tools("g", [{"tags": leaf}]),
    "services": lambda leaf: ManifestBundleBuilder().with_services({"brain": leaf}),
    "extra-field": lambda leaf: ManifestBundleBuilder().with_extra_field("extra", {"items": leaf}),
}


def _poison(value: JsonValue) -> None:
    """Change every container reachable from a built value."""
    if isinstance(value, dict):
        for item in list(value.values()):
            _poison(item)
        value["poisoned"] = True
    elif isinstance(value, list):
        for item in value:
            _poison(item)
        value.append("poisoned")


@pytest.mark.parametrize("make", _INPUTS.values(), ids=_INPUTS.keys())
def test_later_input_mutation_leaves_the_builder_unchanged(
    make: Callable[[list[JsonValue]], ManifestBundleBuilder],
) -> None:
    leaf: list[JsonValue] = ["original"]
    builder = make(leaf)
    before = builder.content_hash()

    leaf.append("mutated")

    assert builder.content_hash() == before


def test_built_outputs_are_detached_and_hash_stably() -> None:
    builder = ManifestBundleBuilder(
        default_graph={"choices": ["g"]},
        graphs={"g": {"nodes": [{"name": "n"}]}},
        policy={"allowed_tools": ["a"]},
        services={"brain": {"enabled": True}},
        extra_fields={"extra": [["x"]]},
    )
    before = builder.content_hash()
    payload: dict[str, object] = dict(builder.build())
    assert before == compute_registration_bundle_hash(payload)

    for value in builder.build().values():
        _poison(value)

    assert builder.content_hash() == before


_DERIVATIONS: dict[str, tuple[Callable[[ManifestBundleBuilder], ManifestBundleBuilder], str | None, JsonValue]] = {
    "project": (lambda base: base.with_project("other"), "project_id", "other"),
    "callbacks": (lambda base: base.with_callbacks("g", "other"), None, None),
    "graph": (lambda base: base.with_graph("h", {"builtin": "dispatcher"}), None, None),
    "federated-tools": (
        lambda base: base.with_federated_tools("g", [{"name": "t"}], allowed_tools=["t"]),
        None,
        None,
    ),
    "shield-enabled": (
        lambda base: base.with_services({"shield": {"enabled": True}}),
        "services",
        {"shield": {"enabled": True}},
    ),
    "extra-field": (lambda base: base.with_extra_field("added", 1), "added", 1),
    "no-default-graph": (lambda base: base.without_default_graph(), None, None),
}


@pytest.mark.parametrize(("derive", "key", "expected"), _DERIVATIONS.values(), ids=_DERIVATIONS.keys())
def test_derivation_changes_the_copy_and_keeps_the_source(
    derive: Callable[[ManifestBundleBuilder], ManifestBundleBuilder],
    key: str | None,
    expected: JsonValue,
) -> None:
    base = ManifestBundleBuilder(graphs={"g": {"builtin": "dispatcher"}}, default_graph="g")
    before = base.content_hash()

    derived = derive(base)

    assert derived.content_hash() != before
    assert base.content_hash() == before
    if key is not None:
        assert derived.build()[key] == expected


@pytest.mark.parametrize(
    ("trace", "terminal_reason", "user_id", "artifact_users"),
    [
        (terminal_trace(tenant_id="t", user_id="u", status="succeeded"), "verified_success", "u", []),
        (terminal_trace(tenant_id="t", user_id="u", status="failed"), "failed", "u", []),
        (terminal_trace(tenant_id="t", user_id="u", status="cancelled"), "cancelled", "u", []),
        (terminal_trace(tenant_id="t", user_id="u", status="failed", project_id="other"), "failed", "u", []),
        (
            terminal_trace_with_artifact_user(tenant_id="t", trace_user_id="u", artifact_user_id="v"),
            "verified_success",
            "u",
            ["v"],
        ),
    ],
    ids=["succeeded", "failed", "cancelled", "other-project", "artifact-user"],
)
def test_terminal_traces_satisfy_the_core_wire_contract(
    trace: TerminalTraceWire,
    terminal_reason: str,
    user_id: str,
    artifact_users: list[str],
) -> None:
    _ = validate_terminal_trace_content(trace)

    assert trace["digest"] == terminal_trace_digest(trace)
    assert trace["terminal_reason"] == terminal_reason
    assert trace["user_id"] == user_id
    assert trace["source_scope_path"] == terminal_project_scope_path(tenant_id="t", project_id=trace["project_id"])
    identities = [ref["identity"] for step in trace["steps"] if (ref := step.get("artifact_ref")) is not None]
    assert [identity["user_id"] for identity in identities] == artifact_users
    assert all(identity["trace_id"] == trace["trace_id"] for identity in identities)
