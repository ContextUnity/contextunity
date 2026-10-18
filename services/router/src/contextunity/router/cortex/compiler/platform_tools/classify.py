"""Typed classification platform tool."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Literal

from contextunity.core.exceptions import ConfigurationError, PlatformServiceError
from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.model_reference import validate_model_reference
from contextunity.core.sdk.types import (
    ClassificationRequest,
    ClassificationResult,
    coerce_struct_data,
    validate_classification_result,
)
from contextunity.core.types import is_json_dict
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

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
from contextunity.router.modules.models.types import (
    ModelBudgetExceededError,
    ModelCapabilityError,
    ModelError,
)

if TYPE_CHECKING:
    from contextunity.router.cortex.compiler.platform_registry import PlatformToolRegistry


class ClassifyConfig(BaseModel, frozen=True):
    """Provide bounded node-local instructions and typed graph input/output keys."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    instructions: str = Field(min_length=1, max_length=2048)
    model: str | None = None
    model_secret_ref: str | None = None
    input_key: str = Field(default="classification_request", pattern=r"^[a-z][a-z0-9_]{0,63}$")
    output_key: str = Field(default="classification_result", pattern=r"^[a-z][a-z0-9_]{0,63}$")
    max_choice_criteria: int | None = Field(default=None, ge=1)

    @field_validator("max_choice_criteria", mode="before")
    @classmethod
    def _coerce_max_choice_criteria(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("max_choice_criteria must be an integer, not a boolean")
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return value

    @field_validator("instructions")
    @classmethod
    def _instructions_are_nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("classification instructions must not be blank")
        return value

    @field_validator("model")
    @classmethod
    def _model_reference_is_valid(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_model_reference(value, field_name="classification model")


def _result(
    *,
    status: Literal["no_match", "uncertain"],
) -> ClassificationResult:
    return ClassificationResult(
        status=status,
        selected_option_id=None,
        reason_code=status,
    )


async def _execute_classify(
    state: PlatformState,
    config: ClassifyConfig,
) -> PlatformResult:
    """Classify a bounded request using the instructions owned by this node."""
    raw_request = read_state_input(state, config.input_key, default=None)
    try:
        request = ClassificationRequest.model_validate(raw_request)
    except ValidationError as exc:
        raise PlatformServiceError(
            message="Classification tool input failed validation",
            tool_binding="classify",
        ) from exc
    instructions = (
        request.instructions
        if request.instructions is not None and request.instructions.strip()
        else config.instructions
    )
    request_data: dict[str, object] = request.model_dump(mode="python")
    request_data["instructions"] = instructions
    try:
        request = ClassificationRequest.model_validate(request_data)
    except ValidationError as exc:
        raise PlatformServiceError(
            message="Classification tool instructions failed validation",
            tool_binding="classify",
        ) from exc
    if not request.options:
        result = _result(status="no_match")
    else:
        try:
            result = await _invoke_classification(
                request,
                state,
                model_override=config.model,
                shield_key_name=config.model_secret_ref,
                max_choice_criteria=config.max_choice_criteria,
            )
        except ModelBudgetExceededError:
            raise
        except ModelCapabilityError:
            raise
        except ModelError:
            result = _result(status="uncertain")
        try:
            validate_classification_result(result, request)
        except ValueError as exc:
            raise PlatformServiceError(
                message="Classification tool result escaped the submitted option space",
                tool_binding="classify",
            ) from exc

    wire_result = coerce_struct_data(result.model_dump(mode="json"))
    if not is_json_dict(wire_result):
        raise PlatformServiceError(
            message="Classification tool result is not a JSON object",
            tool_binding="classify",
        )
    return {config.output_key: wire_result}


async def _invoke_classification(
    request: ClassificationRequest,
    state: PlatformState,
    *,
    model_override: str | None = None,
    shield_key_name: str | None = None,
    max_choice_criteria: int | None = None,
) -> ClassificationResult:
    tenant_id, _token = resolve_tenant_and_token(state, binding="classify")
    router_config = get_core_config()
    model_key = (
        validate_model_reference(model_override, field_name="classification model")
        if model_override is not None
        else router_config.models.default_llm
    )
    if max_choice_criteria is not None and model_key != "subq/classifier":
        raise ConfigurationError(
            "classify max_choice_criteria is supported only by the SubQ classifier",
            provider=model_key.partition("/")[0],
        )
    provider_options: dict[str, object] = {"tenant_id": tenant_id}
    if shield_key_name is not None:
        provider_options["shield_key_name"] = shield_key_name
    if max_choice_criteria is not None:
        provider_options["max_choice_criteria"] = max_choice_criteria
    candidates = model_registry.create_classification_candidates(
        model_key,
        config=router_config,
        **provider_options,
    )
    from contextunity.router.modules.models.runtime_gateway import (
        create_runtime_model_invocation_gateway,
    )

    return await create_runtime_model_invocation_gateway().classify(
        request,
        candidates,
        context=ModelInvocationContext.platform_classify(),
        retry_policy=RetryPolicy(max_attempts=1),
    )


def register_classify_tool(registry: PlatformToolRegistry) -> None:
    """Register the bounded classification tool with Router execution scope."""
    register_tool_specs(
        registry,
        [
            ToolRegistrationSpec(
                binding="classify",
                executor=_execute_classify,
                config_schema=ClassifyConfig,
                required_scopes=["router:execute_tool"],
            )
        ],
    )


__all__ = ["ClassifyConfig", "register_classify_tool"]
