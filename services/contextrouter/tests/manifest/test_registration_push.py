from unittest.mock import MagicMock, patch

import pytest

from contextrouter.service.mixins.registration import RegistrationMixin


class DummyService(RegistrationMixin):
    def __init__(self):
        self._project_tools = {}
        self._project_graphs = {}
        self._project_configs = {}
        self._stream_secrets = {}
        from threading import Lock

        self._stream_secrets_lock = Lock()

    async def _persist_registration(self, pid, bundle):
        pass

    async def _check_manifest_hash(self, pid, h):
        return getattr(self, "mock_hash_match", False)

    async def _save_manifest_hash(self, pid, h):
        pass

    def _register_graph(self, pid, config):
        self._project_graphs[pid] = config.name
        return config.name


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


@pytest.mark.asyncio
async def test_register_manifest_success(minimal_nszu_payload):
    service = DummyService()

    mock_unit = MagicMock()
    mock_unit.payload = {"manifest": minimal_nszu_payload, "hash": "abcd123"}
    mock_unit.trace_id = __import__("uuid").uuid4()
    mock_unit.provenance = []
    mock_unit.security = None

    with (
        patch("contextrouter.service.mixins.registration.parse_unit", return_value=mock_unit),
        patch("contextrouter.service.mixins.registration.get_core_config") as mock_conf,
    ):
        mock_conf.return_value.security.enabled = False

        response = await service.RegisterManifest(request=MagicMock(), context=MagicMock())

        assert response.payload["status"] == "ok"
        assert response.payload["hash_matched"] is False
        assert response.payload["graph"] == "nszu"

        # Tools are not strictly instantiated if federated according to load_generated_registrations / Generator
        # Wait, the artifact generator outputs tools with execution: federated? Let's check.
        assert "execute_medical_sql" in response.payload["registered_tools"]
        assert "execute_medical_sql" in service._project_tools["nszu"]


@pytest.mark.asyncio
async def test_register_manifest_hash_match(minimal_nszu_payload):
    service = DummyService()
    service.mock_hash_match = True

    mock_unit = MagicMock()
    mock_unit.payload = {"manifest": minimal_nszu_payload, "hash": "abcd123"}
    mock_unit.trace_id = __import__("uuid").uuid4()
    mock_unit.provenance = []
    mock_unit.security = None

    with (
        patch("contextrouter.service.mixins.registration.parse_unit", return_value=mock_unit),
        patch("contextrouter.service.mixins.registration.get_core_config") as mock_conf,
    ):
        mock_conf.return_value.security.enabled = False

        # Hash matches so it should skip registration
        response = await service.RegisterManifest(request=MagicMock(), context=MagicMock())

        assert response.payload["hash_matched"] is True
        assert len(service._project_tools) == 0  # didn't instantiate new tools
