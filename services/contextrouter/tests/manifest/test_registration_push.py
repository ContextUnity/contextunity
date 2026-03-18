from unittest.mock import MagicMock, patch

import grpc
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
def nszu_bundle() -> dict:
    """Pre-compiled registration bundle (as output from ArtifactGenerator)."""
    return {
        "project_id": "nszu",
        "tenant_id": "nszu",
        "graph": {
            "id": "nszu",
            "template": "sql_analytics",
            "config": {
                "system_prompt": "You are 医療 analyst",
            },
        },
        "tools": [
            {
                "name": "execute_medical_sql",
                "type": "sql",
                "description": "Execute SQL on medical DB",
                "config": {"read_only": True},
                "execution": "federated",
            }
        ],
        "policy": {
            "allowed_tools": ["execute_medical_sql"],
        },
        "federated_execution": {
            "enabled": True,
            "stream_secret": "test-secret-123",
        },
    }


def _make_mock_token():
    """Create a valid ContextToken for test security."""
    from contextcore.tokens import ContextToken

    return ContextToken(
        token_id="test-register",
        permissions=("tools:register",),
        allowed_tenants=("nszu",),
    )


@pytest.mark.asyncio
async def test_register_manifest_success(nszu_bundle):
    service = DummyService()

    mock_unit = MagicMock()
    mock_unit.payload = {"bundle": nszu_bundle, "hash": "abcd123"}
    mock_unit.trace_id = __import__("uuid").uuid4()
    mock_unit.provenance = []
    from contextcore import SecurityScopes

    mock_unit.security = SecurityScopes(write=["tools:register"])

    mock_token = _make_mock_token()

    with (
        patch("contextrouter.service.mixins.registration.parse_unit", return_value=mock_unit),
        patch("contextcore.extract_token_from_grpc_metadata", return_value=mock_token),
        patch("contextcore.permissions.has_registration_access", return_value=True),
        patch("contextcore.discovery.verify_project_owner", return_value=True),
        patch("contextcore.discovery.register_project"),
    ):
        response = await service.RegisterManifest(request=MagicMock(), context=MagicMock())

        assert response.payload["status"] == "ok"
        assert response.payload["hash_matched"] is False
        assert response.payload["graph"] == "nszu"
        assert "execute_medical_sql" in response.payload["registered_tools"]
        assert "execute_medical_sql" in service._project_tools["nszu"]


@pytest.mark.asyncio
async def test_register_manifest_hash_match(nszu_bundle):
    service = DummyService()
    service.mock_hash_match = True

    # Pre-populate with existing tools so hash-match path has something to return
    service._project_tools["nszu"] = ["execute_medical_sql"]
    service._project_graphs["nszu"] = "project:nszu:nszu"
    service._stream_secrets["nszu"] = "existing-secret"

    mock_unit = MagicMock()
    mock_unit.payload = {"bundle": nszu_bundle, "hash": "abcd123"}
    mock_unit.trace_id = __import__("uuid").uuid4()
    mock_unit.provenance = []
    from contextcore import SecurityScopes

    mock_unit.security = SecurityScopes(write=["tools:register"])

    mock_token = _make_mock_token()

    with (
        patch("contextrouter.service.mixins.registration.parse_unit", return_value=mock_unit),
        patch("contextcore.extract_token_from_grpc_metadata", return_value=mock_token),
        patch("contextcore.permissions.has_registration_access", return_value=True),
        patch("contextcore.discovery.verify_project_owner", return_value=True),
        patch("contextcore.discovery.register_project"),
    ):
        # Hash matches so it should skip registration
        response = await service.RegisterManifest(request=MagicMock(), context=MagicMock())

        assert response.payload["hash_matched"] is True


@pytest.mark.asyncio
async def test_register_manifest_no_token_rejects(nszu_bundle):
    """Security always enforced: no token → PermissionError."""
    service = DummyService()

    mock_unit = MagicMock()
    mock_unit.payload = {"bundle": nszu_bundle, "hash": "abcd123"}
    mock_unit.trace_id = __import__("uuid").uuid4()
    mock_unit.provenance = []
    from contextcore import SecurityScopes

    mock_unit.security = SecurityScopes(write=["tools:register"])

    with (
        patch("contextrouter.service.mixins.registration.parse_unit", return_value=mock_unit),
        patch("contextrouter.service.helpers.parse_unit", return_value=mock_unit),
        # Return None — no token in metadata
        patch("contextcore.extract_token_from_grpc_metadata", return_value=None),
    ):
        mock_context = MagicMock()
        await service.RegisterManifest(request=MagicMock(), context=mock_context)

        # grpc_error_handler sets PERMISSION_DENIED status
        mock_context.set_code.assert_called_once_with(grpc.StatusCode.PERMISSION_DENIED)
