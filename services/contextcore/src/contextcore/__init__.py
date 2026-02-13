# Proto modules (gRPC)
# 1. Well-known types MUST load first (protobuf 5+ requires explicit dep loading)
# 2. context_unit_pb2 next (all other protos depend on it)
# 3. Service protos last
from google.protobuf import struct_pb2 as _struct_pb2  # isort:skip  # noqa: F401
from google.protobuf import timestamp_pb2 as _timestamp_pb2  # isort:skip  # noqa: F401
from . import context_unit_pb2  # isort:skip  # noqa: F401
from . import (  # isort:skip
    brain_pb2,
    brain_pb2_grpc,
    commerce_pb2,
    commerce_pb2_grpc,
    router_pb2,
    router_pb2_grpc,
    worker_pb2,
    worker_pb2_grpc,
)
from .config import (
    LogLevel,
    SharedConfig,
    SharedSecurityConfig,
    SigningBackendType,
    load_shared_config_from_env,
)

# Proto enums re-exported for convenience
from .context_unit_pb2 import Modality
from .discovery import (
    ServiceInfo,
    deregister_service,
    discover_endpoints,
    discover_services,
    register_service,
)
from .logging import (
    ContextUnitFormatter,
    ContextUnitLoggerAdapter,
    get_context_unit_logger,
    redact_secrets,
    safe_log_value,
    safe_preview,
    setup_logging,
)
from .sdk import (
    BrainClient,
    ContextUnit,
    CotStep,
    SearchResult,
    SecurityScopes,
    UnitMetrics,
    WorkerClient,
)
from .security import (
    GuardResult,
    SecurityConfig,
    SecurityGuard,
    TokenValidationInterceptor,
    get_security_guard,
    get_security_interceptors,
    reset_security_guard,
    shield_status,
)
from .signing import (
    SignedPayload,
    SigningBackend,
    UnsignedBackend,
    get_signing_backend,
)
from .token_utils import (
    TokenMetadataInterceptor,
    create_grpc_metadata_with_token,
    create_http_headers_with_token,
    extract_token_from_grpc_metadata,
    extract_token_from_http_request,
    parse_token_string,
    reset_default_backend,
    serialize_token,
)
from .tokens import ContextToken, TokenBuilder

__all__ = [
    # Logging
    "setup_logging",
    "get_context_unit_logger",
    "safe_preview",
    "redact_secrets",
    "safe_log_value",
    "ContextUnitFormatter",
    "ContextUnitLoggerAdapter",
    # Config
    "load_shared_config_from_env",
    "SharedConfig",
    "SharedSecurityConfig",
    "SigningBackendType",
    "LogLevel",
    # SDK
    "ContextUnit",
    "BrainClient",
    "WorkerClient",
    "SecurityScopes",
    "CotStep",
    "UnitMetrics",
    "SearchResult",
    # Tokens
    "ContextToken",
    "TokenBuilder",
    # Token utilities
    "extract_token_from_grpc_metadata",
    "create_grpc_metadata_with_token",
    "extract_token_from_http_request",
    "create_http_headers_with_token",
    "TokenMetadataInterceptor",
    "serialize_token",
    "parse_token_string",
    "reset_default_backend",
    # Signing backends
    "SigningBackend",
    "SignedPayload",
    "UnsignedBackend",
    "get_signing_backend",
    # Service discovery
    "ServiceInfo",
    "register_service",
    "deregister_service",
    "discover_services",
    "discover_endpoints",
    # Security integration
    "SecurityConfig",
    "SecurityGuard",
    "GuardResult",
    "get_security_guard",
    "reset_security_guard",
    "TokenValidationInterceptor",
    "get_security_interceptors",
    "shield_status",
    # Proto modules (gRPC)
    "context_unit_pb2",
    "brain_pb2",
    "brain_pb2_grpc",
    "commerce_pb2",
    "commerce_pb2_grpc",
    "worker_pb2",
    "worker_pb2_grpc",
    "router_pb2",
    "router_pb2_grpc",
    # Proto enums
    "Modality",
]
