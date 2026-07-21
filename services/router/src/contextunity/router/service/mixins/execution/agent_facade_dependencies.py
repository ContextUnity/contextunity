"""Late-bound dependencies for unary execution through the agent facade."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TypeGuard

from contextunity.core import ContextToken

from .agent_dependency_proxy import FacadeCallable
from .types import ExecutionMetadata

DestroyPiiSession = Callable[[ExecutionMetadata], Awaitable[None]]
PayloadDict = Callable[[object], dict[str, object]]
ResolveTenantId = Callable[[ContextToken | None], str]


def _is_destroy_pii_session(value: object) -> TypeGuard[DestroyPiiSession]:
    return callable(value)


def _is_payload_dict(value: object) -> TypeGuard[PayloadDict]:
    return callable(value)


def _is_resolve_tenant_id(value: object) -> TypeGuard[ResolveTenantId]:
    return callable(value)


def _resolve_private_destroy_pii_session() -> DestroyPiiSession:
    from . import agent

    target: object = vars(agent).get("_destroy_pii_session")
    if not _is_destroy_pii_session(target):
        raise TypeError("agent._destroy_pii_session must remain callable")
    return target


def _resolve_private_payload_dict() -> PayloadDict:
    from . import agent

    target: object = vars(agent).get("_payload_dict")
    if not _is_payload_dict(target):
        raise TypeError("agent._payload_dict must remain callable")
    return target


def _resolve_private_resolve_tenant_id() -> ResolveTenantId:
    from . import agent

    target: object = vars(agent).get("_resolve_tenant_id")
    if not _is_resolve_tenant_id(target):
        raise TypeError("agent._resolve_tenant_id must remain callable")
    return target


_destroy_pii_session = FacadeCallable(_resolve_private_destroy_pii_session)
_payload_dict = FacadeCallable(_resolve_private_payload_dict)
_resolve_tenant_id = FacadeCallable(_resolve_private_resolve_tenant_id)


def _resolve_get_accumulated_provenance():
    from . import agent

    return agent.get_accumulated_provenance


get_accumulated_provenance = FacadeCallable(_resolve_get_accumulated_provenance)


def _resolve_init_provenance_accumulator():
    from . import agent

    return agent.init_provenance_accumulator


init_provenance_accumulator = FacadeCallable(_resolve_init_provenance_accumulator)


def _resolve_reset_current_access_token():
    from . import agent

    return agent.reset_current_access_token


reset_current_access_token = FacadeCallable(_resolve_reset_current_access_token)


def _resolve_reset_provenance_accumulator():
    from . import agent

    return agent.reset_provenance_accumulator


reset_provenance_accumulator = FacadeCallable(_resolve_reset_provenance_accumulator)


def _resolve_set_current_access_token():
    from . import agent

    return agent.set_current_access_token


set_current_access_token = FacadeCallable(_resolve_set_current_access_token)


def _resolve_make_response():
    from . import agent

    return agent.make_response


make_response = FacadeCallable(_resolve_make_response)


def _resolve_parse_unit():
    from . import agent

    return agent.parse_unit


parse_unit = FacadeCallable(_resolve_parse_unit)


def _resolve_sanitize_for_struct():
    from . import agent

    return agent.sanitize_for_struct


sanitize_for_struct = FacadeCallable(_resolve_sanitize_for_struct)


def _resolve_validate_dispatcher_access():
    from . import agent

    return agent.validate_dispatcher_access


validate_dispatcher_access = FacadeCallable(_resolve_validate_dispatcher_access)


def _resolve_check_user_input():
    from . import agent

    return agent.check_user_input


check_user_input = FacadeCallable(_resolve_check_user_input)


def _resolve_build_execution_token():
    from . import agent

    return agent.build_execution_token


build_execution_token = FacadeCallable(_resolve_build_execution_token)


def _resolve_build_run_config():
    from . import agent

    return agent.build_run_config


build_run_config = FacadeCallable(_resolve_build_run_config)


def _resolve_extract_last_user_msg():
    from . import agent

    return agent.extract_last_user_msg


extract_last_user_msg = FacadeCallable(_resolve_extract_last_user_msg)


def _resolve_prepare_execution():
    from . import agent

    return agent.prepare_execution


prepare_execution = FacadeCallable(_resolve_prepare_execution)


def _resolve_resolve_graph():
    from . import agent

    return agent.resolve_graph


resolve_graph = FacadeCallable(_resolve_resolve_graph)


def _resolve_resolve_recursion_limit():
    from . import agent

    return agent.resolve_recursion_limit


resolve_recursion_limit = FacadeCallable(_resolve_resolve_recursion_limit)


def _resolve_serialize_messages():
    from . import agent

    return agent.serialize_messages


serialize_messages = FacadeCallable(_resolve_serialize_messages)


def _resolve_is_json_dict():
    from . import agent

    return agent.is_json_dict


is_json_dict = FacadeCallable(_resolve_is_json_dict)


__all__ = [
    "_destroy_pii_session",
    "_payload_dict",
    "_resolve_tenant_id",
    "get_accumulated_provenance",
    "init_provenance_accumulator",
    "reset_current_access_token",
    "reset_provenance_accumulator",
    "set_current_access_token",
    "make_response",
    "parse_unit",
    "sanitize_for_struct",
    "validate_dispatcher_access",
    "check_user_input",
    "build_execution_token",
    "build_run_config",
    "extract_last_user_msg",
    "prepare_execution",
    "resolve_graph",
    "resolve_recursion_limit",
    "serialize_messages",
    "is_json_dict",
]
