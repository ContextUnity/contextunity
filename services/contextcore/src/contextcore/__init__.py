from .logging import (
    setup_logging,
    get_context_unit_logger,
    safe_preview,
    redact_secrets,
    safe_log_value,
    ContextUnitFormatter,
    ContextUnitLoggerAdapter,
)
from .config import load_shared_config_from_env, SharedConfig, LogLevel
from .sdk import (
    ContextUnit,
    BrainClient,
    WorkerClient,
    SecurityScopes,
    CotStep,
    UnitMetrics,
    SearchResult,
)
from .tokens import ContextToken, TokenBuilder
from .token_utils import (
    extract_token_from_grpc_metadata,
    create_grpc_metadata_with_token,
    extract_token_from_http_request,
    create_http_headers_with_token,
    TokenMetadataInterceptor,
    serialize_token,
    parse_token_string,
)
from .discovery import (
    ServiceInfo,
    register_service,
    deregister_service,
    discover_services,
    discover_endpoints,
)

# Proto modules (gRPC)
from . import context_unit_pb2
from . import brain_pb2, brain_pb2_grpc
from . import commerce_pb2, commerce_pb2_grpc
from . import worker_pb2, worker_pb2_grpc
from . import router_pb2, router_pb2_grpc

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
    # Service discovery
    "ServiceInfo",
    "register_service",
    "deregister_service",
    "discover_services",
    "discover_endpoints",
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
]
