"""Test new exception types for Graph Compiler Phase 1.

RED phase: These tests define the contract for new exception types
needed by the compiler's node executors.
"""

from contextunity.core.exceptions import (
    ContextUnityError,
    FederatedToolTimeout,
    LLMExecutionError,
    PlatformServiceError,
    error_registry,
)
from contextunity.core.grpc_errors import get_grpc_status_code


class TestLLMExecutionError:
    def test_inherits_context_unity_error(self):
        err = LLMExecutionError(message="model unavailable")
        assert isinstance(err, ContextUnityError)

    def test_has_correct_code(self):
        err = LLMExecutionError(message="rate limited")
        assert err.code == "LLM_EXECUTION_ERROR"

    def test_preserves_details(self):
        err = LLMExecutionError(message="timeout", model="gpt-5-mini", node_name="classifier")
        assert err.details["model"] == "gpt-5-mini"
        assert err.details["node_name"] == "classifier"

    def test_registered_in_error_registry(self):
        assert error_registry.get("LLM_EXECUTION_ERROR") is LLMExecutionError

    def test_maps_to_grpc_internal(self):
        err = LLMExecutionError(message="fail")
        status = get_grpc_status_code(err)
        import grpc

        assert status == grpc.StatusCode.INTERNAL


class TestFederatedToolTimeout:
    def test_inherits_context_unity_error(self):
        err = FederatedToolTimeout(message="deadline exceeded")
        assert isinstance(err, ContextUnityError)

    def test_has_correct_code(self):
        err = FederatedToolTimeout(message="timeout")
        assert err.code == "FEDERATED_TIMEOUT"

    def test_preserves_details(self):
        err = FederatedToolTimeout(message="tool timeout", tool_binding="export_products", timeout_seconds=60)
        assert err.details["tool_binding"] == "export_products"
        assert err.details["timeout_seconds"] == 60

    def test_registered_in_error_registry(self):
        assert error_registry.get("FEDERATED_TIMEOUT") is FederatedToolTimeout

    def test_maps_to_grpc_deadline_exceeded(self):
        err = FederatedToolTimeout(message="fail")
        status = get_grpc_status_code(err)
        import grpc

        assert status == grpc.StatusCode.DEADLINE_EXCEEDED


class TestPlatformServiceError:
    def test_inherits_context_unity_error(self):
        err = PlatformServiceError(message="brain unavailable")
        assert isinstance(err, ContextUnityError)

    def test_has_correct_code(self):
        err = PlatformServiceError(message="unavailable")
        assert err.code == "PLATFORM_SERVICE_ERROR"

    def test_preserves_details(self):
        err = PlatformServiceError(message="brain down", service="brain", tool_binding="brain_search")
        assert err.details["service"] == "brain"
        assert err.details["tool_binding"] == "brain_search"

    def test_registered_in_error_registry(self):
        assert error_registry.get("PLATFORM_SERVICE_ERROR") is PlatformServiceError

    def test_maps_to_grpc_unavailable(self):
        err = PlatformServiceError(message="fail")
        status = get_grpc_status_code(err)
        import grpc

        assert status == grpc.StatusCode.UNAVAILABLE
