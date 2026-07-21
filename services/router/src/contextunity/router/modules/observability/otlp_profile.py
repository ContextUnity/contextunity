"""Isolated bounded OTLP/HTTP pipelines for C0 exporter profiles."""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Callable
from contextlib import suppress
from hashlib import sha256
from ipaddress import ip_address
from socket import SOCK_STREAM, getaddrinfo
from typing import Literal, Protocol
from urllib.parse import urlsplit, urlunsplit

from contextunity.core import get_contextunit_logger
from contextunity.core.config import get_env
from contextunity.core.parsing import json_dumps
from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, Span, SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import SpanExportResult
from opentelemetry.trace import Status, StatusCode
from pydantic import BaseModel, ConfigDict, SecretStr
from requests import Session
from requests.adapters import HTTPAdapter
from urllib3 import PoolManager

from contextunity.router.core.config.observability import ExporterProfile
from contextunity.router.modules.observability.external_telemetry import (
    SafeExportSpan,
    SafeTraceExport,
    TelemetryTransportSelection,
)

logger = get_contextunit_logger(__name__)
type ExportOfferResult = Literal["accepted", "queue_full", "circuit_open", "disabled", "duplicate"]


class TraceExporterClient(Protocol):
    """Synchronous profile-local client executed outside the event loop."""

    def export(self, record: SafeTraceExport) -> None:
        """Export one already-sanitized terminal trace."""

    def shutdown(self) -> None:
        """Flush and release profile-local credentials/client state."""


class _CollectingSpanProcessor(SpanProcessor):
    """Collect ended safe spans so OTLP failures remain observable to the circuit."""

    def __init__(self) -> None:
        self._spans: list[ReadableSpan] = []

    def on_start(self, span: Span, parent_context: Context | None = None) -> None:
        _ = span, parent_context

    def on_end(self, span: ReadableSpan) -> None:
        self._spans.append(span)

    def shutdown(self) -> None:
        self._spans.clear()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        _ = timeout_millis
        return True

    def drain(self) -> tuple[ReadableSpan, ...]:
        spans = tuple(self._spans)
        self._spans.clear()
        return spans


class _ResolvedDestination(BaseModel):
    """One checked endpoint whose transport cannot resolve the hostname again."""

    model_config = ConfigDict(frozen=True)

    endpoint: str
    server_hostname: str | None = None
    host_header: str | None = None


def _resolve_destination(profile: ExporterProfile) -> _ResolvedDestination:
    """Resolve once, reject every non-public answer, and pin the chosen address."""
    if profile.allow_private_network:
        return _ResolvedDestination(endpoint=profile.endpoint)
    parsed = urlsplit(profile.endpoint)
    hostname = parsed.hostname
    if hostname is None:
        raise ValueError("exporter endpoint hostname is unavailable")
    if hostname in {"localhost", "127.0.0.1", "::1"} and profile.allow_insecure_localhost:
        return _ResolvedDestination(endpoint=profile.endpoint)
    try:
        answers = getaddrinfo(hostname, parsed.port or 443, type=SOCK_STREAM)
    except OSError as exc:
        raise ValueError("exporter endpoint DNS resolution failed") from exc
    if not answers:
        raise ValueError("exporter endpoint DNS resolution returned no addresses")
    resolved_addresses = tuple(ip_address(answer[4][0]) for answer in answers)
    if any(not address.is_global for address in resolved_addresses):
        raise ValueError("exporter endpoint resolved outside the egress policy")
    selected = resolved_addresses[0]
    selected_host = f"[{selected}]" if selected.version == 6 else str(selected)
    port = parsed.port
    netloc = selected_host if port is None else f"{selected_host}:{port}"
    pinned = urlunsplit((parsed.scheme, netloc, parsed.path, "", ""))
    host_header = hostname if port in (None, 443) else f"{hostname}:{port}"
    return _ResolvedDestination(
        endpoint=pinned,
        server_hostname=hostname,
        host_header=host_header,
    )


def _pinned_session(destination: _ResolvedDestination) -> Session | None:
    server_hostname = destination.server_hostname
    if server_hostname is None:
        return None
    session = Session()
    session.trust_env = False
    session.max_redirects = 0
    session.headers["Host"] = destination.host_header or server_hostname
    adapter = HTTPAdapter()
    adapter.poolmanager = PoolManager(
        assert_hostname=server_hostname,
        server_hostname=server_hostname,
    )
    session.mount("https://", adapter)
    return session


class OtlpHttpTraceExporterClient:
    """One immutable OTel SDK provider and OTLP/HTTP exporter per profile."""

    def __init__(
        self,
        profile: ExporterProfile,
        credential: str | None,
        *,
        destination: _ResolvedDestination | None = None,
    ) -> None:
        resolved = destination or _resolve_destination(profile)
        headers = {"Authorization": credential} if credential else None
        exporter = OTLPSpanExporter(
            endpoint=resolved.endpoint,
            headers=headers,
            timeout=profile.timeout_seconds,
            session=_pinned_session(resolved),
        )
        provider = TracerProvider(
            resource=Resource.create(
                {
                    "service.name": "contextunity.router",
                    "contextunity.exporter.profile_id": profile.profile_id,
                }
            )
        )
        collector = _CollectingSpanProcessor()
        provider.add_span_processor(collector)
        self._provider: TracerProvider | None = provider
        self._exporter: OTLPSpanExporter | None = exporter
        self._collector = collector
        self._tracer = provider.get_tracer("contextunity.router.external", "1.0")
        self._batch_size = profile.batch_size

    @staticmethod
    def _attributes(record: SafeTraceExport) -> dict[str, str | int | float]:
        attributes: dict[str, str | int | float] = {
            "contextunity.trace_id": record.trace_id,
            "contextunity.run_id": record.run_id,
            "contextunity.tenant_id": record.tenant_id,
            "contextunity.project_id": record.project_id,
            "contextunity.agent_id": record.agent_id,
            "contextunity.graph_name": record.graph_name,
            "contextunity.terminal_status": record.terminal_status,
            "contextunity.terminal_reason": record.terminal_reason,
            "gen_ai.usage.input_tokens": record.input_tokens,
            "gen_ai.usage.output_tokens": record.output_tokens,
            "gen_ai.usage.total_tokens": record.input_tokens + record.output_tokens,
            "contextunity.gen_ai.cost_micros": record.cost_micros,
            "contextunity.gen_ai.cost_usd": record.cost_micros / 1_000_000,
        }
        if record.session_id is not None:
            attributes["contextunity.session_id"] = record.session_id
        if record.registration_hash is not None:
            attributes["contextunity.registration_hash"] = record.registration_hash
        return attributes

    @staticmethod
    def _step_attributes(step: SafeExportSpan) -> dict[str, str | int | float]:
        attributes: dict[str, str | int | float] = {
            "contextunity.attempt_id": step.attempt_id,
            "contextunity.step.kind": step.kind,
            "contextunity.step.status": step.status,
            "gen_ai.usage.input_tokens": step.input_tokens,
            "gen_ai.usage.output_tokens": step.output_tokens,
            "gen_ai.usage.total_tokens": step.input_tokens + step.output_tokens,
            "contextunity.gen_ai.cost_micros": step.cost_micros,
            "contextunity.gen_ai.cost_usd": step.cost_micros / 1_000_000,
        }
        if step.error_code is not None:
            attributes["contextunity.error_code"] = step.error_code
        if step.model_io is not None:
            attributes["gen_ai.input.messages"] = json_dumps(
                [message.model_dump(mode="json") for message in step.model_io.request],
                ensure_ascii=False,
            )
            attributes["gen_ai.output.messages"] = json_dumps(
                [message.model_dump(mode="json") for message in step.model_io.response],
                ensure_ascii=False,
            )
            attributes["contextunity.model_io.redaction_policy_version"] = (
                step.model_io.redaction_policy_version
            )
        details = step.provider_details
        if details is not None:
            attributes["contextunity.gen_ai.usage.provider_schema_id"] = details.schema_id
            for key, value in details.values.items():
                attributes[f"contextunity.gen_ai.usage.provider.{key}"] = value
        return attributes

    def export(self, record: SafeTraceExport) -> None:
        provider = self._provider
        if provider is None:
            raise RuntimeError("OTLP exporter client is closed")
        end_ns = time.time_ns()
        root_start_ns = max(0, end_ns - record.duration_ms * 1_000_000)
        root = self._tracer.start_span(
            f"graph/{record.graph_name}",
            start_time=root_start_ns,
            attributes=self._attributes(record),
        )
        contexts: dict[str, trace.Span] = {}
        root_context = trace.set_span_in_context(root)
        try:
            for step in record.spans:
                parent_span = contexts.get(step.parent_attempt_id or "")
                parent_context = (
                    trace.set_span_in_context(parent_span)
                    if parent_span is not None
                    else root_context
                )
                step_end_ns = end_ns
                step_start_ns = max(root_start_ns, step_end_ns - step.duration_ms * 1_000_000)
                span = self._tracer.start_span(
                    f"{step.kind}/{step.name}",
                    context=parent_context,
                    start_time=step_start_ns,
                    attributes=self._step_attributes(step),
                )
                contexts[step.attempt_id] = span
                if step.status == "succeeded":
                    span.set_status(Status(StatusCode.OK))
                else:
                    span.set_status(Status(StatusCode.ERROR, step.status))
                span.end(end_time=step_end_ns)
            if record.terminal_status == "succeeded":
                root.set_status(Status(StatusCode.OK))
            else:
                root.set_status(Status(StatusCode.ERROR, record.terminal_reason))
        finally:
            root.end(end_time=end_ns)
        exporter = self._exporter
        if exporter is None:
            raise RuntimeError("OTLP exporter client is closed")
        spans = self._collector.drain()
        for offset in range(0, len(spans), self._batch_size):
            result = exporter.export(spans[offset : offset + self._batch_size])
            if result is not SpanExportResult.SUCCESS:
                raise RuntimeError("OTLP exporter rejected a safe span batch")

    def shutdown(self) -> None:
        provider = self._provider
        exporter = self._exporter
        self._provider = None
        self._exporter = None
        if provider is not None:
            provider.shutdown()
        if exporter is not None:
            exporter.shutdown()


class ExporterProfilePipeline:
    """Bounded async queue and circuit breaker isolated to one profile."""

    def __init__(
        self,
        profile: ExporterProfile,
        *,
        client_factory: Callable[[ExporterProfile, str | None], TraceExporterClient] = (
            OtlpHttpTraceExporterClient
        ),
        credential_override: SecretStr | None = None,
    ) -> None:
        self.profile = profile
        self._client_factory = client_factory
        self._credential_override = credential_override
        self._queue: asyncio.Queue[SafeTraceExport | None] = asyncio.Queue(
            maxsize=profile.queue_size
        )
        self._worker: asyncio.Task[None] | None = None
        self._client: TraceExporterClient | None = None
        self._credential_fingerprint: str | None = None
        self._failures = 0
        self._circuit_opened_at: float | None = None
        self._closed = False

    def _circuit_open(self) -> bool:
        opened = self._circuit_opened_at
        if opened is None:
            return False
        if time.monotonic() - opened >= self.profile.circuit_reset_seconds:
            self._circuit_opened_at = None
            self._failures = 0
            return False
        return True

    def _ensure_worker(self) -> None:
        if self._worker is None:
            self._worker = asyncio.create_task(
                self._run(),
                name=f"otel-export-{self.profile.profile_id}",
            )

    def offer(self, record: SafeTraceExport) -> ExportOfferResult:
        """Admit without blocking the graph or leaking another profile's state."""
        if self._closed:
            return "disabled"
        if record.project_id not in self.profile.allowed_projects:
            raise ValueError("trace project is not allowed for exporter profile")
        if self._circuit_open():
            return "circuit_open"
        self._ensure_worker()
        try:
            self._queue.put_nowait(record)
        except asyncio.QueueFull:
            return "queue_full"
        return "accepted"

    def _credential(self) -> str | None:
        if self._credential_override is not None:
            return self._credential_override.get_secret_value()
        ref = self.profile.credential_env
        if ref is None:
            return None
        value = get_env(ref)
        if not value:
            raise ValueError("exporter credential is unavailable")
        return value

    async def _close_client(self) -> None:
        client = self._client
        self._client = None
        self._credential_fingerprint = None
        if client is not None:
            await asyncio.wait_for(
                asyncio.to_thread(client.shutdown),
                self.profile.flush_timeout_seconds,
            )

    async def _create_client(self, credential: str | None) -> TraceExporterClient:
        if self._client_factory is OtlpHttpTraceExporterClient:
            destination = await asyncio.wait_for(
                asyncio.to_thread(_resolve_destination, self.profile),
                self.profile.timeout_seconds,
            )
            return OtlpHttpTraceExporterClient(
                self.profile,
                credential,
                destination=destination,
            )
        return self._client_factory(self.profile, credential)

    async def _ensure_current_client(self) -> TraceExporterClient:
        try:
            credential = self._credential()
        except Exception:
            await self._close_client()
            raise
        fingerprint = sha256(credential.encode()).hexdigest() if credential is not None else ""
        if self._client is not None and self._credential_fingerprint != fingerprint:
            await self._close_client()
        if self._client is None:
            self._client = await self._create_client(credential)
            self._credential_fingerprint = fingerprint
        return self._client

    async def _export_with_retry(self, record: SafeTraceExport) -> None:
        last_error: Exception | None = None
        for attempt in range(self.profile.max_export_attempts):
            try:
                client = await self._ensure_current_client()
                await asyncio.wait_for(
                    asyncio.to_thread(client.export, record),
                    timeout=self.profile.timeout_seconds + self.profile.flush_timeout_seconds,
                )
                return
            except Exception as error:
                last_error = error
                if attempt + 1 < self.profile.max_export_attempts:
                    await asyncio.sleep(min(0.05 * (2**attempt), 0.5))
        if last_error is not None:
            raise last_error
        raise RuntimeError("OTLP export retry loop did not execute")

    async def _run(self) -> None:
        while True:
            record = await self._queue.get()
            try:
                if record is None:
                    return
                if self._circuit_open():
                    continue
                await self._export_with_retry(record)
                self._failures = 0
            except Exception:
                self._failures += 1
                logger.warning(
                    "Optional OTLP export failed (profile=%s, failure_count=%d)",
                    self.profile.profile_id,
                    self._failures,
                )
                if self._failures >= self.profile.circuit_failure_threshold:
                    self._circuit_opened_at = time.monotonic()
            finally:
                self._queue.task_done()

    async def shutdown(self) -> None:
        """Bound shutdown, discard remaining records, and release secrets."""
        if self._closed:
            return
        self._closed = True
        worker = self._worker
        try:
            if worker is not None:
                try:
                    await asyncio.wait_for(
                        self._queue.join(),
                        self.profile.flush_timeout_seconds,
                    )
                except TimeoutError:
                    while not self._queue.empty():
                        _ = self._queue.get_nowait()
                        self._queue.task_done()
                if not worker.done():
                    self._queue.put_nowait(None)
                    with suppress(TimeoutError, asyncio.CancelledError):
                        await asyncio.wait_for(
                            worker,
                            self.profile.flush_timeout_seconds,
                        )
        finally:
            if worker is not None and not worker.done():
                worker.cancel()
                with suppress(asyncio.CancelledError):
                    await worker
            self._worker = None
            while not self._queue.empty():
                _ = self._queue.get_nowait()
                self._queue.task_done()
            self._credential_override = None
            try:
                await self._close_client()
            except TimeoutError:
                logger.warning(
                    "OTLP exporter client cleanup timed out (profile=%s)",
                    self.profile.profile_id,
                )


class ExporterPipelineRegistry:
    """Own exactly one isolated pipeline per immutable C0 profile."""

    def __init__(
        self,
        *,
        client_factory: Callable[[ExporterProfile, str | None], TraceExporterClient] = (
            OtlpHttpTraceExporterClient
        ),
    ) -> None:
        self._client_factory = client_factory
        self._pipelines: dict[tuple[str, str | None], ExporterProfilePipeline] = {}
        self._accepted: OrderedDict[tuple[str, str, str], None] = OrderedDict()

    def emit(
        self,
        selection: TelemetryTransportSelection,
        record: SafeTraceExport,
    ) -> ExportOfferResult:
        if selection.transport not in ("exporter_profile", "oss_direct"):
            return "disabled"
        profile = selection.profile
        if profile is None:
            raise ValueError("resolved exporter profile is missing")
        if record.project_id != selection.project_id:
            raise ValueError("trace project does not match resolved exporter selection")
        dedup_key = (profile.profile_id, record.trace_id, record.run_id)
        if dedup_key in self._accepted:
            return "duplicate"
        credential = selection.ephemeral_credential
        credential_fingerprint = (
            sha256(credential.get_secret_value().encode()).hexdigest()
            if credential is not None
            else None
        )
        pipeline_key = (profile.profile_id, credential_fingerprint)
        pipeline = self._pipelines.get(pipeline_key)
        if pipeline is None:
            pipeline = ExporterProfilePipeline(
                profile,
                client_factory=self._client_factory,
                credential_override=credential,
            )
            self._pipelines[pipeline_key] = pipeline
        elif pipeline.profile != profile:
            raise ValueError("exporter profile mutation is forbidden")
        outcome = pipeline.offer(record)
        if outcome == "accepted":
            self._accepted[dedup_key] = None
            self._accepted.move_to_end(dedup_key)
            while len(self._accepted) > 4096:
                self._accepted.popitem(last=False)
        return outcome

    async def shutdown(self) -> None:
        pipelines = tuple(self._pipelines.values())
        self._pipelines.clear()
        self._accepted.clear()
        for pipeline in pipelines:
            await pipeline.shutdown()


__all__ = [
    "ExportOfferResult",
    "ExporterPipelineRegistry",
    "ExporterProfilePipeline",
    "OtlpHttpTraceExporterClient",
    "TraceExporterClient",
]
