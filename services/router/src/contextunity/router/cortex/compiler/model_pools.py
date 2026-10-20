"""Typed model-pool normalization and catalog admission for Router manifests."""

from __future__ import annotations

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.manifest.helpers import parse_tool_ref
from contextunity.core.manifest.router import ModelPoolConfig
from contextunity.core.types import is_json_dict
from pydantic import ValidationError

from contextunity.router.modules.models.pricing import get_model_price


def compile_model_pool(
    pool_id: str,
    raw_pool: object,
    *,
    allow_compiler_virtual_id: bool = False,
) -> ModelPoolConfig:
    """Parse a pool and admit every candidate against the canonical price catalog."""
    if pool_id.startswith("__virtual__/") and not allow_compiler_virtual_id:
        raise ConfigurationError(
            message=f"Model pool id {pool_id!r} is reserved for compiler-created model pools"
        )
    if is_json_dict(raw_pool):
        raw_models = raw_pool.get("models")
        if not isinstance(raw_models, list) or not raw_models:
            raise ConfigurationError(message=f"Model pool {pool_id!r} must declare models")
    try:
        pool = ModelPoolConfig.model_validate(raw_pool)
    except ValidationError as exc:
        raise ConfigurationError(
            message=f"Model pool {pool_id!r} has invalid configuration: {exc}"
        ) from exc

    for candidate in pool.models:
        if candidate.secret_ref is not None and not candidate.secret_ref.strip():
            raise ConfigurationError(
                message=f"Model pool {pool_id!r} candidate {candidate.name!r} has an invalid secret reference"
            )
        catalog_entry = get_model_price(candidate.name)
        if catalog_entry is None:
            raise ConfigurationError(
                message=f"Model pool {pool_id!r} candidate {candidate.name!r} is missing from the model catalog"
            )
        if catalog_entry.model_type != pool.type:
            raise ConfigurationError(
                message=(
                    f"Model pool {pool_id!r} pool type '{pool.type}' does not match catalog type "
                    f"'{catalog_entry.model_type}' for candidate {candidate.name!r}"
                )
            )
    return pool


def compile_virtual_model_pool(
    tool_id: str,
    model_name: str,
    *,
    secret_ref: str | None = None,
    settings: dict[str, object] | None = None,
) -> tuple[str, ModelPoolConfig]:
    """Compile a standalone model binding into its canonical single-candidate pool."""
    if secret_ref is not None and not secret_ref.strip():
        raise ConfigurationError(
            message=f"Standalone model {model_name!r} has an invalid secret reference"
        )
    model_name, separator, compact_secret_ref = model_name.partition(":")
    model_name = model_name.strip()
    if separator and compact_secret_ref.strip() and not secret_ref:
        secret_ref = compact_secret_ref.strip()
    catalog_entry = get_model_price(model_name)
    if catalog_entry is None:
        raise ConfigurationError(
            message=f"Standalone model {model_name!r} is missing from the model catalog"
        )
    pool_id = f"__virtual__/{tool_id}"
    candidate: dict[str, object] = {"name": model_name, "secret_ref": secret_ref}
    if settings is not None:
        candidate["settings"] = dict(settings)
    pool = compile_model_pool(
        pool_id,
        {
            "type": catalog_entry.model_type,
            "strategy": "fallback",
            "models": [candidate],
        },
        allow_compiler_virtual_id=True,
    )
    return pool_id, pool


def validate_model_pools_in_config(config: object, *, source: str) -> None:
    """Validate model pools in one Router/compiler configuration section."""
    if not is_json_dict(config):
        return

    pools_by_id: dict[str, object] = {}
    for pool_map_name, raw_model_pools in _model_pool_maps(config):
        if raw_model_pools is None:
            continue
        if not is_json_dict(raw_model_pools):
            raise ConfigurationError(message=f"{source} {pool_map_name} must be an object")
        for pool_id, raw_pool in raw_model_pools.items():
            if not pool_id.strip():
                raise ConfigurationError(message=f"{source} contains an invalid model pool id")
            _ = compile_model_pool(pool_id, raw_pool)
            pools_by_id.setdefault(pool_id, raw_pool)

    _validate_classify_bindings(config, pools_by_id, source=source)

    nested_config = config.get("config")
    if nested_config is not None:
        validate_model_pools_in_config(nested_config, source=source)

    router = config.get("router")
    if is_json_dict(router):
        validate_model_pools_in_router_manifest(router, source=source)


def _model_pool_maps(config: object) -> list[tuple[str, object]]:
    """Return model-pool maps in runtime lookup priority order."""
    if not is_json_dict(config):
        return []
    pool_maps: list[tuple[str, object]] = [("model_pools", config.get("model_pools"))]
    policy = config.get("policy")
    if is_json_dict(policy):
        pool_maps.append(("policy.model_pools", policy.get("model_pools")))
    router = config.get("router")
    if is_json_dict(router):
        router_config = router.get("config")
        if is_json_dict(router_config):
            pool_maps.append(("router.config.model_pools", router_config.get("model_pools")))
    return pool_maps


def validate_model_pools_in_router_manifest(router_manifest: object, *, source: str) -> None:
    """Validate pools stored in the typed Router manifest's ``config`` section."""
    if not is_json_dict(router_manifest):
        return
    router_config = router_manifest.get("config")
    validate_model_pools_in_config(router_config, source=source)
    pool_index = _pool_index_from_config(router_config, source=source)
    _validate_classify_bindings(router_manifest, pool_index, source=source)


def validate_registered_model_pools(bundle: object) -> None:
    """Admit registered model pools and standalone classifier bindings."""
    if not is_json_dict(bundle):
        raise ConfigurationError(message="Registration manifest must be an object")
    validate_model_pools_in_config(bundle, source="registration")
    project_pools = _pool_index_from_config(bundle, source="registration")
    _validate_classify_bindings(bundle, project_pools, source="registration")


def _pool_index_from_config(config: object, *, source: str) -> dict[str, object]:
    """Return validated pool declarations visible to a manifest tool section."""
    if not is_json_dict(config):
        return {}
    pools: dict[str, object] = {}
    for pool_map_name, raw_model_pools in _model_pool_maps(config):
        if raw_model_pools is None:
            continue
        if not is_json_dict(raw_model_pools):
            raise ConfigurationError(message=f"{source} {pool_map_name} must be an object")
        for pool_id, raw_pool in raw_model_pools.items():
            pools.setdefault(pool_id, raw_pool)
    return pools


def _validate_classify_bindings(
    config: object,
    pools_by_id: dict[str, object],
    *,
    source: str,
) -> None:
    """Require every declared platform classifier pool to contain classifiers."""
    if not is_json_dict(config):
        return
    for declarations_key in ("tools", "standalone_tools"):
        declarations = config.get(declarations_key)
        if declarations is None or not is_json_dict(declarations):
            continue
        for tool_id, declaration in declarations.items():
            if not is_json_dict(declaration):
                continue
            binding = declaration.get("tool")
            if not isinstance(binding, str):
                continue
            namespace, tool_name = parse_tool_ref(binding)
            if namespace != "platform" or tool_name != "classify":
                continue
            declared_config = declaration.get("config")
            declared_pool = declaration.get("pool")
            if declared_pool is None and is_json_dict(declared_config):
                declared_pool = declared_config.get("pool")
            if declared_pool is None:
                declared_model = declaration.get("model")
                if declared_model is None and is_json_dict(declared_config):
                    declared_model = declared_config.get("model")
                if declared_model is not None:
                    if not isinstance(declared_model, str) or not declared_model.strip():
                        raise ConfigurationError(
                            message=f"{source} platform:classify tool {tool_id!r} has an invalid model"
                        )
                    secret_ref = declaration.get("model_secret_ref")
                    if secret_ref is None and is_json_dict(declared_config):
                        secret_ref = declared_config.get("model_secret_ref")
                    if secret_ref is not None and not isinstance(secret_ref, str):
                        raise ConfigurationError(
                            message=f"{source} platform:classify tool {tool_id!r} has an invalid model secret reference"
                        )
                    compile_virtual_model_pool(str(tool_id), declared_model, secret_ref=secret_ref)
                continue
            if not isinstance(declared_pool, str) or not declared_pool.strip():
                raise ConfigurationError(
                    message=f"{source} platform:classify tool {tool_id!r} has an invalid pool id"
                )
            raw_pool = pools_by_id.get(declared_pool)
            if raw_pool is None:
                raise ConfigurationError(
                    message=(
                        f"{source} platform:classify tool {tool_id!r} references unknown "
                        f"model pool {declared_pool!r}"
                    )
                )
            pool = compile_model_pool(declared_pool, raw_pool)
            if pool.type != "classifier":
                raise ConfigurationError(
                    message=(
                        f"{source} platform:classify tool {tool_id!r} requires a classifier pool; "
                        f"pool {declared_pool!r} has type '{pool.type}'"
                    )
                )
