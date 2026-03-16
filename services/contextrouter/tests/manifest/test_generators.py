import json

import pytest
from contextcore.manifest import ContextUnityProject

from contextrouter.manifest.generators import ArtifactGenerator


@pytest.fixture
def minimal_nszu_payload() -> dict:
    return {
        "apiVersion": "contextunity/v1alpha1",
        "kind": "ContextUnityProject",
        "project": {
            "id": "nszu",
            "name": "NSZU",
            "tenant": "nszu",
            "archetype": "remote-router",
            "runtime_mode": "service-integrated",
        },
        "services": {
            "router": {"enabled": True},
            "brain": {"enabled": True},
            "worker": {"enabled": False},
            "commerce": {"enabled": False},
            "shield": {"enabled": True},
            "zero": {"enabled": True},
        },
        "router": {
            "graph": {
                "id": "nszu",
                "mode": "template",
                "template": "sql_analytics",
                "config_ref": "router/sql_analytics.yaml",
            },
            "tools": [
                {
                    "name": "execute_medical_sql",
                    "type": "sql",
                    "permission": "tool:execute_medical_sql",
                    "execution": "federated",
                    "config_ref": "router/tools/execute_medical_sql.yaml",
                }
            ],
            "federated_execution": {
                "enabled": True,
                "stream": {
                    "required": True,
                    "bootstrap": "generated",
                    "auth_mode": "context_token",
                },
                "executors": [
                    {
                        "executor_id": "nszu-sql",
                        "tool_names": ["execute_medical_sql"],
                        "runtime": "python",
                        "location": "project",
                        "entrypoint": "src/chat/stream_executor.py",
                    }
                ],
            },
            "policy": {
                "allowed_tools": ["execute_medical_sql"],
                "ai_model_policy_ref": "router/ai_models.yaml",
                "prompts_ref": "router/prompts/",
                "tracing_enabled": True,
            },
        },
        "brain": {
            "tenant_scope": "single",
            "capabilities": ["search", "memory_write", "trace_write"],
            "knowledge_domains": ["medical_reports"],
        },
        "shield": {"secret_resolution": True, "compliance_mode": "strict"},
        "zero": {"pii_pipeline": True},
        "integration": {
            "registration": {
                "mode": "generated_bundle",
                "output": "build/router-registration.json",
            },
            "env": {"output": "build/.env.example"},
        },
        "secrets": {"refs": [{"name": "openai_api_key", "owner": "project", "resolver": "shield"}]},
    }


def test_artifact_generator_router_bundle(minimal_nszu_payload):
    project = ContextUnityProject(**minimal_nszu_payload)
    gen = ArtifactGenerator(project)

    bundle = gen.generate_router_registration_bundle()

    assert bundle["project_id"] == "nszu"
    assert bundle["tenant_id"] == "nszu"
    assert bundle["graph"]["template"] == "sql_analytics"
    assert len(bundle["tools"]) == 1
    assert bundle["tools"][0]["name"] == "execute_medical_sql"


def test_artifact_generator_bidi_bootstrap(minimal_nszu_payload):
    project = ContextUnityProject(**minimal_nszu_payload)
    gen = ArtifactGenerator(project)

    bootstrap = gen.generate_bidi_executor_bootstrap()

    assert bootstrap["project_id"] == "nszu"
    assert bootstrap["auth_mode"] == "context_token"
    assert len(bootstrap["executors"]) == 1
    assert bootstrap["executors"][0]["executor_id"] == "nszu-sql"
    assert bootstrap["executors"][0]["tool_names"] == ["execute_medical_sql"]


def test_artifact_generator_worker_bindings_disabled(minimal_nszu_payload):
    project = ContextUnityProject(**minimal_nszu_payload)
    gen = ArtifactGenerator(project)

    bindings = gen.generate_worker_bindings()
    assert bindings == {}  # Empty when disabled or missing


def test_artifact_generator_dump_all(minimal_nszu_payload, tmp_path):
    project = ContextUnityProject(**minimal_nszu_payload)
    gen = ArtifactGenerator(project)

    files = gen.dump_all(tmp_path)

    assert "router_registration" in files
    assert "bidi_bootstrap" in files
    assert "worker_bindings" not in files

    # Verify file contents are valid JSON
    with open(files["router_registration"]) as f:
        data = json.load(f)
        assert data["project_id"] == "nszu"

    with open(files["bidi_bootstrap"]) as f:
        data = json.load(f)
        assert data["auth_mode"] == "context_token"


def test_tool_groups_are_flattened(minimal_nszu_payload):
    minimal_nszu_payload["router"]["tools"] = [
        {
            "group": "commerce-matcher",
            "source": "commerce",
            "execution": "federated",
            "tools": [{"name": "bulk_link_products", "execution": "federated"}],
        }
    ]
    minimal_nszu_payload["router"]["federated_execution"]["executors"][0]["tool_names"] = [
        "bulk_link_products"
    ]

    project = ContextUnityProject(**minimal_nszu_payload)
    gen = ArtifactGenerator(project)

    bundle = gen.generate_router_registration_bundle()

    assert len(bundle["tools"]) == 1
    assert bundle["tools"][0]["name"] == "bulk_link_products"
    assert bundle["tools"][0]["group"] == "commerce-matcher"
    assert bundle["tools"][0]["source"] == "commerce"
