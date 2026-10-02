"""Typed System One classification platform tool."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, ClassVar, Literal

from contextunity.core.classification import (
    JevClassificationRequest,
    JevClassificationResult,
    validate_jev_classification_result,
)
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.sdk.types import coerce_struct_data
from contextunity.core.types import is_json_dict
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from contextunity.router.core.config import get_core_config
from contextunity.router.cortex.compiler.platform_tools.helpers.base import (
    resolve_tenant_and_token,
)
from contextunity.router.cortex.compiler.platform_tools.helpers.contracts import (
    PlatformResult,
    PlatformState,
)
from contextunity.router.cortex.compiler.platform_tools.helpers.registration import (
    ToolRegistrationSpec,
    register_tool_specs,
)
from contextunity.router.cortex.compiler.state_routing import read_state_input
from contextunity.router.modules.models import model_registry
from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext
from contextunity.router.modules.models.types import ModelError, ModelRequest, TextPart

if TYPE_CHECKING:
    from contextunity.router.cortex.compiler.platform_registry import PlatformToolRegistry


class JevClassifyConfig(BaseModel, frozen=True):
    """Provide bounded node-local instructions and typed graph input/output keys."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    instructions: str = Field(min_length=1, max_length=2048)
    input_key: str = Field(default="classification_request", pattern=r"^[a-z][a-z0-9_]{0,63}$")
    output_key: str = Field(default="classification_result", pattern=r"^[a-z][a-z0-9_]{0,63}$")


def _result(
    *,
    status: Literal["no_match", "uncertain"],
) -> JevClassificationResult:
    return JevClassificationResult(
        status=status,
        selected_option_id=None,
        reason_code=status,
    )


async def _execute_jev_classify(
    state: PlatformState,
    config: JevClassifyConfig,
) -> PlatformResult:
    """Classify a bounded request using the instructions owned by this node."""
    raw_request = read_state_input(state, config.input_key, default=None)
    try:
        request = JevClassificationRequest.model_validate(raw_request)
    except ValidationError as exc:
        raise PlatformServiceError(
            message="Jev classification input failed validation",
            tool_binding="jev_classify",
        ) from exc
    if not request.options:
        result = _result(status="no_match")
    else:
        try:
            result = await _invoke_jev(request, config.instructions, state)
        except ModelError:
            result = _result(status="uncertain")
        try:
            validate_jev_classification_result(result, request)
        except ValueError as exc:
            raise PlatformServiceError(
                message="Jev classification result escaped the submitted option space",
                tool_binding="jev_classify",
            ) from exc

    wire_result = coerce_struct_data(result.model_dump(mode="json"))
    if not is_json_dict(wire_result):
        raise PlatformServiceError(
            message="Jev classification result is not a JSON object",
            tool_binding="jev_classify",
        )
    return {config.output_key: wire_result}


async def _invoke_jev(
    request: JevClassificationRequest,
    instructions: str,
    state: PlatformState,
) -> JevClassificationResult:
    tenant_id, _token = resolve_tenant_and_token(state, binding="jev_classify")
    router_config = get_core_config()
    model = model_registry.create_llm(
        f"jevai/{router_config.jevai.model_name}",
        config=router_config,
        tenant_id=tenant_id,
    )
    envelope = {
        "instructions": instructions,
        "request": request.model_dump(mode="json"),
    }
    model_request = ModelRequest(
        parts=[TextPart(text=json.dumps(envelope, ensure_ascii=False, separators=(",", ":")))],
        response_format="json_object",
        timeout_sec=router_config.jevai.timeout_sec,
    )
    from contextunity.router.modules.models.llm.jev_admission import admit_jev_paid_call
    from contextunity.router.modules.models.runtime_gateway import (
        create_runtime_model_invocation_gateway,
    )

    async with admit_jev_paid_call(router_config.jevai):
        invocation = await create_runtime_model_invocation_gateway().generate(
            model,
            model_request,
            context=ModelInvocationContext.platform_classify(),
            retry_policy=RetryPolicy(max_attempts=1),
        )
    try:
        result = JevClassificationResult.model_validate_json(invocation.response.text)
    except ValidationError as exc:
        raise PlatformServiceError(
            message="Jev provider returned an invalid typed result",
            tool_binding="jev_classify",
        ) from exc
    return result


def register_jev_classify_tool(registry: PlatformToolRegistry) -> None:
    """Register the bounded Jev decision tool with Router execution scope."""
    register_tool_specs(
        registry,
        [
            ToolRegistrationSpec(
                binding="jev_classify",
                executor=_execute_jev_classify,
                config_schema=JevClassifyConfig,
                required_scopes=["router:execute"],
            )
        ],
    )


__all__ = ["JevClassifyConfig", "register_jev_classify_tool"]
