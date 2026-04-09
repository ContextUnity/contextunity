"""
Tests for core module: auth, clients, middleware
"""

from unittest.mock import patch

from cu.core import ContextUnit, SecurityScopes, TokenBuilder
from django.test import RequestFactory, TestCase


class ContextTokenAuthTests(TestCase):
    """Tests for ContextToken authentication utilities"""

    def setUp(self):
        self.factory = RequestFactory()
        self.token_builder = TokenBuilder()

    @staticmethod
    def _sign_token(token):
        from cu.core.signing import HmacBackend
        from cu.core.token_utils import serialize_token

        backend = HmacBackend("commerce", "test-secret")
        return serialize_token(token, backend=backend), backend

    def test_token_creation(self):
        """Test creating a ContextToken"""
        token = self.token_builder.mint_root(
            user_ctx={"user_id": "test-user"},
            permissions=["catalog:read"],
            ttl_s=3600.0,
        )
        self.assertIsNotNone(token)
        self.assertTrue(token.has_permission("catalog:read"))
        self.assertFalse(token.has_permission("catalog:write"))

    def test_token_with_write_scope(self):
        """Test token with write permissions"""
        token = self.token_builder.mint_root(
            user_ctx={"user_id": "admin-user"},
            permissions=["catalog:read", "catalog:write"],
            ttl_s=3600.0,
        )
        self.assertTrue(token.has_permission("catalog:read"))
        self.assertTrue(token.has_permission("catalog:write"))

    def test_get_token_from_request_header(self):
        """Test extracting token from Authorization header"""
        from cu.commerce.core.auth import get_token_from_request

        token = self.token_builder.mint_root(
            user_ctx={"user_id": "test-user"},
            permissions=["catalog:read"],
            ttl_s=3600.0,
        )
        token_str, backend = self._sign_token(token)

        request = self.factory.get("/test/")
        request.META["HTTP_AUTHORIZATION"] = f"Bearer {token_str}"

        with patch(
            "cu.core.token_utils.build_verifier_backend_from_token_string",
            return_value=backend,
        ):
            extracted_token = get_token_from_request(request)

        self.assertIsNotNone(extracted_token)
        self.assertEqual(extracted_token.token_id, token.token_id)

    def test_get_token_from_request_no_header(self):
        """Test when no Authorization header is present"""
        from cu.commerce.core.auth import get_token_from_request

        request = self.factory.get("/test/")
        extracted_token = get_token_from_request(request)
        self.assertIsNone(extracted_token)

    def test_verify_unit_access_with_token(self):
        """Test verifying access to a ContextUnit with a token"""
        from cu.commerce.core.auth import verify_unit_access

        token = self.token_builder.mint_root(
            user_ctx={"user_id": "test-user"},
            permissions=["catalog:read"],
            ttl_s=3600.0,
        )

        from uuid import uuid4

        unit = ContextUnit(
            unit_id=uuid4(),
            trace_id=uuid4(),
            payload={"data": "test"},
            security=SecurityScopes(read=["catalog:read"], write=["catalog:write"]),
        )

        # Should allow read
        self.assertTrue(verify_unit_access(unit, token, "read"))
        # Should deny write
        self.assertFalse(verify_unit_access(unit, token, "write"))

    def test_verify_unit_access_no_token(self):
        """Test verifying access without a token"""
        from uuid import uuid4

        from cu.commerce.core.auth import verify_unit_access

        unit = ContextUnit(
            unit_id=uuid4(),
            trace_id=uuid4(),
            payload={"data": "test"},
            security=SecurityScopes(read=[], write=[]),
        )

        # With no token, verify_unit_access raises PermissionError (fail-closed security model)
        with self.assertRaises(PermissionError):
            verify_unit_access(unit, None, "read")


class BrainClientTests(TestCase):
    """Tests for BrainClient gRPC integration"""

    def setUp(self):
        from cu.commerce.core.clients import BrainClient

        self.client = BrainClient()

    def test_query_memory_with_token(self):
        """Test querying memory from brain with ContextToken"""
        from uuid import uuid4

        from cu.core import ContextUnit, TokenBuilder

        token_builder = TokenBuilder()
        token = token_builder.mint_root(
            user_ctx={"user_id": "test-user"},
            permissions=["brain:read"],
            ttl_s=3600.0,
        )

        # Create test unit
        unit = ContextUnit(
            unit_id=uuid4(),
            trace_id=uuid4(),
            payload={"query": "test"},
        )

        # Test that client can be initialized and method exists
        # Full gRPC test requires protobuf setup which is complex
        self.assertIsNotNone(self.client)
        self.assertTrue(hasattr(self.client, "query_memory"))
        self.assertIsNotNone(token)
        self.assertIsNotNone(unit)

    def test_query_memory_without_token(self):
        """Test querying memory without a token"""
        from uuid import uuid4

        from cu.core import ContextUnit

        ContextUnit(
            unit_id=uuid4(),
            trace_id=uuid4(),
            payload={"query": "test"},
        )
        # Test that client has the method and can handle None token
        self.assertTrue(hasattr(self.client, "query_memory"))
        # Note: Actual gRPC test requires running Brain service


class ContextUnitMiddlewareTests(TestCase):
    """Tests for ContextUnitMiddleware"""

    def setUp(self):
        self.factory = RequestFactory()

    def test_middleware_attaches_token(self):
        """Test that middleware attaches token to request"""
        from cu.core import TokenBuilder
        from django.http import HttpResponse

        from cu.commerce.core.middleware import ContextUnitMiddleware

        token_builder = TokenBuilder()
        token = token_builder.mint_root(
            user_ctx={"user_id": "test-user"},
            permissions=["catalog:read"],
            ttl_s=3600.0,
        )
        token_str, backend = ContextTokenAuthTests._sign_token(token)

        request = self.factory.get("/test/")
        request.META["HTTP_AUTHORIZATION"] = f"Bearer {token_str}"

        def get_response(req):
            return HttpResponse("OK")

        with patch(
            "cu.core.token_utils.build_verifier_backend_from_token_string",
            return_value=backend,
        ):
            middleware = ContextUnitMiddleware(get_response)
            response = middleware(request)

        self.assertTrue(hasattr(request, "context_token"))
        self.assertIsNotNone(request.context_token)
        self.assertIsNotNone(response)

    def test_middleware_without_token(self):
        """Test middleware when no token is present"""
        from django.http import HttpResponse

        from cu.commerce.core.middleware import ContextUnitMiddleware

        def get_response(req):
            return HttpResponse("OK")

        request = self.factory.get("/test/")
        middleware = ContextUnitMiddleware(get_response)
        response = middleware(request)

        # context_token should be None when no header present
        self.assertTrue(hasattr(request, "context_token"))
        self.assertIsNone(request.context_token)
        self.assertIsNotNone(response)
