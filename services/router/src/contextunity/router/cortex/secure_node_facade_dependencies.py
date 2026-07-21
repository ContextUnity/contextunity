"""Typed late-bound dependencies for extracted secure-node closures."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Set
from typing import Protocol, TypeGuard


class FacadeCallable[**Params, Result]:
    """Resolve an original secure-node facade callable for every invocation."""

    def __init__(self, resolver: Callable[[], Callable[Params, Result]]) -> None:
        self._resolver = resolver

    def __call__(self, *args: Params.args, **kwargs: Params.kwargs) -> Result:
        return self._resolver()(*args, **kwargs)


def _resolve_append_provenance():
    from contextunity.router.cortex import secure_node

    return secure_node.append_provenance


append_provenance = FacadeCallable(_resolve_append_provenance)


def _resolve_get_current_access_token():
    from contextunity.router.cortex import secure_node

    return secure_node.get_current_access_token


get_current_access_token = FacadeCallable(_resolve_get_current_access_token)


def _resolve_reset_current_access_token():
    from contextunity.router.cortex import secure_node

    return secure_node.reset_current_access_token


reset_current_access_token = FacadeCallable(_resolve_reset_current_access_token)


def _resolve_set_current_access_token():
    from contextunity.router.cortex import secure_node

    return secure_node.set_current_access_token


set_current_access_token = FacadeCallable(_resolve_set_current_access_token)


def _resolve_active_graph_runtime_config():
    from contextunity.router.cortex import secure_node

    return secure_node.active_graph_runtime_config


active_graph_runtime_config = FacadeCallable(_resolve_active_graph_runtime_config)


def _resolve_get_node_attr():
    from contextunity.router.cortex import secure_node

    return secure_node.get_node_attr


get_node_attr = FacadeCallable(_resolve_get_node_attr)


def _resolve_get_node_config():
    from contextunity.router.cortex import secure_node

    return secure_node.get_node_config


get_node_config = FacadeCallable(_resolve_get_node_config)


def _resolve_metadata_graph_key():
    from contextunity.router.cortex import secure_node

    return secure_node.metadata_graph_key


metadata_graph_key = FacadeCallable(_resolve_metadata_graph_key)


def _resolve_metadata_project_config():
    from contextunity.router.cortex import secure_node

    return secure_node.metadata_project_config


metadata_project_config = FacadeCallable(_resolve_metadata_project_config)


def _resolve_is_json_dict():
    from contextunity.router.cortex import secure_node

    return secure_node.is_json_dict


is_json_dict = FacadeCallable(_resolve_is_json_dict)


def _resolve_perf_counter():
    from contextunity.router.cortex import secure_node

    return secure_node.perf_counter


perf_counter = FacadeCallable(_resolve_perf_counter)


def _resolve_securityerror():
    from contextunity.router.cortex import secure_node

    return secure_node.SecurityError


SecurityError = FacadeCallable(_resolve_securityerror)


def _resolve_tokenbuilder():
    from contextunity.router.cortex import secure_node

    return secure_node.TokenBuilder


TokenBuilder = FacadeCallable(_resolve_tokenbuilder)


def _resolve_brainevent():
    from contextunity.router.cortex import secure_node

    return secure_node.BrainEvent


BrainEvent = FacadeCallable(_resolve_brainevent)


class SecureNodeLogger(Protocol):
    def debug(self, message: str, *args: object) -> None: ...

    def warning(self, message: str, *args: object) -> None: ...


def _is_secure_node_logger(value: object) -> TypeGuard[SecureNodeLogger]:
    return callable(getattr(value, "debug", None)) and callable(getattr(value, "warning", None))


def _resolve_logger() -> SecureNodeLogger:
    from contextunity.router.cortex import secure_node

    target: object = secure_node.logger
    if not _is_secure_node_logger(target):
        raise TypeError("secure_node.logger must provide debug and warning")
    return target


class FacadeLogger:
    def debug(self, message: str, *args: object) -> None:
        _resolve_logger().debug(message, *args)

    def warning(self, message: str, *args: object) -> None:
        _resolve_logger().warning(message, *args)


logger = FacadeLogger()


class FacadeStringSet:
    def __init__(self, resolver: Callable[[], Set[str]]) -> None:
        self._resolver = resolver

    def __contains__(self, value: object) -> bool:
        return value in self._resolver()

    def __iter__(self) -> Iterator[str]:
        return iter(self._resolver())

    def __len__(self) -> int:
        return len(self._resolver())

    def __rsub__(self, values: set[str]) -> set[str]:
        return values - set(self._resolver())


def _resolve_state_top_level_keys() -> Set[str]:
    from contextunity.router.cortex import secure_node

    return secure_node.STATE_TOP_LEVEL_KEYS


def _resolve_valid_tool_binding_modes() -> Set[str]:
    from contextunity.router.cortex import secure_node

    return secure_node.valid_tool_binding_modes_facade()


STATE_TOP_LEVEL_KEYS = FacadeStringSet(_resolve_state_top_level_keys)
_VALID_TOOL_BINDING_MODES = FacadeStringSet(_resolve_valid_tool_binding_modes)


class RecordTenantAttenuation(Protocol):
    def __call__(
        self,
        *,
        node_name: str,
        parent_scope: tuple[str, ...],
        child_scope: tuple[str, ...],
        token_id: str,
    ) -> None: ...


def _resolve_record_tenant_attenuation() -> RecordTenantAttenuation:
    from contextunity.router.cortex import secure_node

    return secure_node.record_tenant_attenuation_facade


_record_tenant_attenuation = FacadeCallable(_resolve_record_tenant_attenuation)


__all__ = [
    "_record_tenant_attenuation",
    "_VALID_TOOL_BINDING_MODES",
    "STATE_TOP_LEVEL_KEYS",
    "logger",
    "append_provenance",
    "get_current_access_token",
    "reset_current_access_token",
    "set_current_access_token",
    "active_graph_runtime_config",
    "get_node_attr",
    "get_node_config",
    "metadata_graph_key",
    "metadata_project_config",
    "is_json_dict",
    "perf_counter",
    "SecurityError",
    "TokenBuilder",
    "BrainEvent",
]
