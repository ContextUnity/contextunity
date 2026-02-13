import uuid
import time
from dataclasses import dataclass
from typing import Tuple
from django.utils.deprecation import MiddlewareMixin
from contextcore import get_context_unit_logger


@dataclass
class ContextToken:
    """Simple placeholder for context token until contextcore implements it."""

    token_id: str
    permissions: Tuple[str, ...] = ()


logger = get_context_unit_logger("contextcommerce.core.middleware")


class ContextUnitMiddleware(MiddlewareMixin):
    """
    Middleware to handle ContextUnit tracing and ContextToken authorization.
    Extracts trace_id from headers, logs request metrics, and extracts ContextToken.
    """

    def process_request(self, request):
        # Extract trace_id from header or generate new one
        trace_id = request.headers.get("X-Trace-Id", str(uuid.uuid4()))
        request.trace_id = trace_id
        request.start_time = time.time()

        # Extract ContextToken from Authorization header if available
        if ContextToken is not None:
            auth_header = request.META.get("HTTP_AUTHORIZATION", "")
            if auth_header.startswith("Bearer "):
                token_str = auth_header[7:]
                # In production, parse token string properly
                # For now, create a basic token
                request.context_token = ContextToken(token_id=token_str, permissions=())

        logger.info(
            f"ContextUnit Request: {request.method} {request.path}",
            extra={"trace_id": trace_id, "modality": "text"},
        )

    def process_response(self, request, response):
        if not hasattr(request, "start_time"):
            return response

        latency_ms = int((time.time() - request.start_time) * 1000)

        # Inject trace_id into response headers
        response["X-Trace-Id"] = getattr(request, "trace_id", "unknown")

        logger.info(
            f"ContextUnit Response: {response.status_code} ({latency_ms}ms)",
            extra={
                "trace_id": getattr(request, "trace_id", "unknown"),
                "latency_ms": latency_ms,
                "modality": "text",
            },
        )
        return response


class AdminLanguageMiddleware(MiddlewareMixin):
    """Middleware to set admin interface language from LanguageSettings.
    
    For admin paths (/admin/, /django-admin/), uses the primary language
    from LanguageSettings instead of browser Accept-Language.
    """
    
    ADMIN_PREFIXES = ('/admin/', '/django-admin/')
    
    def process_request(self, request):
        # Only apply to admin paths
        if any(request.path.startswith(prefix) for prefix in self.ADMIN_PREFIXES):
            try:
                from django.utils import translation
                from src.core.models import LanguageSettings
                
                primary_lang = LanguageSettings.get_primary_language()
                
                # Activate the language for this request
                translation.activate(primary_lang)
                request.LANGUAGE_CODE = primary_lang
                
            except Exception:
                # Fallback to default
                pass

