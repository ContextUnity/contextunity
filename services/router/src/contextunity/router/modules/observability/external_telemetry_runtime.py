"""Production caller for optional external telemetry after mandatory Brain persistence."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol
from uuid import UUID

from contextunity.core import get_contextunit_logger
from contextunity.core.types import is_object_dict

from contextunity.router.core import get_core_config
from contextunity.router.modules.observability.external_telemetry import (
    SafeModelIOProjection,
    SafeTraceExport,
    TelemetryTransportSelection,
    resolve_transport_selection,
    safe_trace_export,
)
from contextunity.router.modules.observability.run_evidence import TerminalTraceSnapshot

logger = get_contextunit_logger(__name__)


class _PipelineRegistry(Protocol):
    def emit(
        self,
        selection: TelemetryTransportSelection,
        record: SafeTraceExport,
    ) -> str: ...

    async def shutdown(self) -> None: ...


_registry: _PipelineRegistry | None = None


def _get_registry() -> _PipelineRegistry:
    global _registry
    if _registry is None:
        from contextunity.router.modules.observability.otlp_profile import (
            ExporterPipelineRegistry,
        )

        _registry = ExporterPipelineRegistry()
    return _registry


def _sampled(trace_id: UUID, ratio: float) -> bool:
    if ratio <= 0:
        return False
    if ratio >= 1:
        return True
    threshold = int(ratio * (2**64 - 1))
    return (trace_id.int & (2**64 - 1)) <= threshold


def export_terminal_trace_optional(
    snapshot: TerminalTraceSnapshot,
    *,
    agent_id: str,
    session_id: str | None,
    metadata: object,
    selection: TelemetryTransportSelection | None = None,
    model_io_projections: Mapping[str, SafeModelIOProjection] | None = None,
) -> str:
    """Export one safe terminal hierarchy without changing the Brain result."""
    project_config: object = {}
    if is_object_dict(metadata):
        candidate = metadata.get("project_config")
        if is_object_dict(candidate):
            project_config = candidate
    if selection is None:
        selection = resolve_transport_selection(
            project_id=snapshot.identity.project_id,
            project_config=project_config,
            settings=get_core_config().observability_export,
        )
    if selection.transport == "disabled":
        return "disabled"
    if not _sampled(snapshot.identity.trace_id, selection.sample_ratio):
        return "disabled"
    record = safe_trace_export(
        snapshot,
        agent_id=agent_id,
        session_id=session_id,
        model_io_projections=model_io_projections,
    )
    offer_result = _get_registry().emit(selection, record)
    if offer_result not in ("accepted", "duplicate"):
        logger.warning(
            "Optional external telemetry offer was not accepted (profile=%s, outcome=%s)",
            selection.profile.profile_id if selection.profile is not None else "missing",
            offer_result,
        )
    return offer_result


async def shutdown_external_telemetry() -> None:
    """Flush and destroy all profile-local clients and secret state."""
    global _registry
    registry = _registry
    _registry = None
    if registry is not None:
        await registry.shutdown()


__all__ = ["export_terminal_trace_optional", "shutdown_external_telemetry"]
