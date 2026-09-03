"""Atomic compiler-to-registry bridge for project graph registration."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError, SecurityError

from contextunity.router.core.exceptions import RouterGraphBuilderError
from contextunity.router.cortex.compiler.metadata import (
    CompiledNodeMetadataCollector,
    GraphRegistrationMetadata,
    applied_override_metadata,
)
from contextunity.router.cortex.compiler.types import (
    CompilerEdgeSpec,
    CompilerNodeSpec,
    ProjectManifest,
    TemplateBuildOverrides,
)
from contextunity.router.cortex.types import GraphFactoryProduct

logger = get_contextunit_logger(__name__)


class _CompilableWorkflow(Protocol):
    """Minimal typed boundary for compiling a LangGraph workflow."""

    def compile(self) -> GraphFactoryProduct:
        """Compile the workflow into a registry-ready product."""
        ...


def _compile_workflow(workflow: _CompilableWorkflow) -> GraphFactoryProduct:
    """Compile through a narrow protocol instead of exposing vendor type details."""
    return workflow.compile()


@dataclass(frozen=True, slots=True)
class RegisteredGraphFactory:
    """Registry factory with immutable inspection metadata and no public graph reference."""

    _product: GraphFactoryProduct = field(repr=False)
    metadata: GraphRegistrationMetadata

    def build(self) -> GraphFactoryProduct:
        """Return the precompiled graph product through the normal factory contract."""
        return self._product


def _register_compiled_graph(
    registry_name: str,
    product: GraphFactoryProduct,
    metadata: GraphRegistrationMetadata,
) -> str:
    """Publish a successful compilation atomically with its immutable metadata."""
    from contextunity.router.core.registry import graph_registry

    graph_registry.register(
        registry_name,
        RegisteredGraphFactory(_product=product, metadata=metadata),
        overwrite=True,
    )
    return registry_name


def compile_template_graph(
    *,
    project_id: str,
    registry_name: str,
    template_name: str,
    template_label: str,
    config: ProjectManifest | None,
    overrides: TemplateBuildOverrides,
) -> str:
    """Compile a template and publish only after its compiler metadata is complete."""
    collector = CompiledNodeMetadataCollector()
    try:
        from contextunity.router.cortex.compiler.builder import build_from_template

        workflow = build_from_template(
            template_name=template_name,
            overrides=overrides,
            config=config,
            metadata_collector=collector,
        )
        product = _compile_workflow(workflow)
    except (ConfigurationError, RouterGraphBuilderError, SecurityError):
        logger.exception(
            "Failed to compile yaml template '%s' for project '%s'.", template_label, project_id
        )
        raise
    return _register_compiled_graph(
        registry_name,
        product,
        GraphRegistrationMetadata(
            source="template",
            template_name=template_name,
            compiled_nodes=collector.freeze(),
            overrides=applied_override_metadata(overrides),
        ),
    )


def compile_local_graph(
    *,
    project_id: str,
    registry_name: str,
    nodes: list[CompilerNodeSpec],
    edges: list[CompilerEdgeSpec],
    config: ProjectManifest,
) -> str:
    """Compile an inline graph and expose the exact nodes that reached its compiler."""
    collector = CompiledNodeMetadataCollector()
    try:
        from contextunity.router.cortex.compiler.builder import build_local_graph

        workflow = build_local_graph(
            nodes,
            edges,
            config,
            metadata_collector=collector,
        )
        product = _compile_workflow(workflow)
    except (RouterGraphBuilderError, SecurityError):
        logger.exception(
            "Failed to compile local graph '%s' for project '%s'.", registry_name, project_id
        )
        raise
    return _register_compiled_graph(
        registry_name,
        product,
        GraphRegistrationMetadata(
            source="inline",
            template_name=None,
            compiled_nodes=collector.freeze(),
            overrides=(),
        ),
    )


__all__ = ["RegisteredGraphFactory", "compile_local_graph", "compile_template_graph"]
