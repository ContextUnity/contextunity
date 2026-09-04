"""Typed grpc.aio Shield boundary for Router security-tool tests."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from threading import Event, Thread

import grpc
from contextunity.core import ContextUnit, contextunit_pb2, shield_pb2_grpc
from contextunity.core.types import ContextUnitPayload


@dataclass
class ScanEvidence:
    texts: list[str] = field(default_factory=list)
    authorizations: list[tuple[str, ...]] = field(default_factory=list)


class ScanService(shield_pb2_grpc.ShieldServiceServicer):
    """Fake only the typed Shield boundary; Router uses its production client."""

    def __init__(self, evidence: ScanEvidence) -> None:
        self.evidence = evidence

    async def Scan(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        payload = ContextUnit.from_protobuf(request).payload or {}
        raw_text = payload.get("text")
        text = raw_text if isinstance(raw_text, str) else ""
        self.evidence.texts.append(text)
        self.evidence.authorizations.append(
            tuple(value for key, value in (context.invocation_metadata() or ()) if key == "authorization")
        )
        if text == "denied":
            await context.abort(grpc.StatusCode.PERMISSION_DENIED, "never-expose-denial")
        if text == "timeout":
            await context.abort(grpc.StatusCode.DEADLINE_EXCEEDED, "never-expose-timeout")
        if text == "transport":
            await context.abort(grpc.StatusCode.UNAVAILABLE, "never-expose-transport")
        return ContextUnit(payload=self.response(text)).to_protobuf(contextunit_pb2)

    def response(self, text: str) -> ContextUnitPayload:
        if text == "missing blocked":
            return {
                "allowed": True,
                "threats": [],
                "risk_score": 0.0,
                "severity": "LOW",
                "latency_ms": 1.5,
            }
        if text == "invalid allowed":
            return {
                "allowed": "yes",
                "blocked": False,
                "threats": [],
                "risk_score": 0.0,
                "severity": "LOW",
                "latency_ms": 1.5,
            }
        if text == "invalid blocked":
            return {
                "allowed": True,
                "blocked": "no",
                "threats": [],
                "risk_score": 0.0,
                "severity": "LOW",
                "latency_ms": 1.5,
            }
        if text == "missing risk":
            return {
                "allowed": True,
                "blocked": False,
                "threats": [],
                "severity": "LOW",
                "latency_ms": 1.5,
            }
        if text == "missing severity":
            return {
                "allowed": True,
                "blocked": False,
                "threats": [],
                "risk_score": 0.0,
                "latency_ms": 1.5,
            }
        if text == "missing allowed":
            return {
                "blocked": False,
                "threats": [],
                "risk_score": 0.0,
                "severity": "LOW",
                "latency_ms": 1.5,
            }
        if text == "contradictory decision":
            return {
                "allowed": True,
                "blocked": True,
                "threats": [],
                "risk_score": 0.0,
                "severity": "LOW",
                "latency_ms": 1.5,
            }
        if text == "malformed threats":
            return {
                "allowed": False,
                "blocked": True,
                "threats": ["not-a-threat"],
                "risk_score": 0.9,
                "severity": "CRITICAL",
                "latency_ms": 1.5,
            }
        if text == "risk nan":
            return self.valid_response(risk_score=float("nan"))
        if text == "risk positive infinity":
            return self.valid_response(risk_score=float("inf"))
        if text == "risk negative infinity":
            return self.valid_response(risk_score=float("-inf"))
        if text == "risk out of range":
            return self.valid_response(risk_score=1.1)
        if text == "negative risk":
            return self.valid_response(risk_score=-0.1)
        if text == "negative latency":
            return self.valid_response(latency_ms=-0.1)
        if text == "latency nan":
            return self.valid_response(latency_ms=float("nan"))
        if text == "latency positive infinity":
            return self.valid_response(latency_ms=float("inf"))
        if text == "latency negative infinity":
            return self.valid_response(latency_ms=float("-inf"))
        if text == "invalid severity":
            return self.valid_response(severity="NONE")
        if text == "invalid threat severity":
            return self.valid_response(
                allowed=False,
                blocked=True,
                threats=[{"validator": "injection", "reason": "blocked", "severity": "NONE"}],
            )
        if text == "threat missing severity":
            return self.valid_response(
                allowed=False,
                blocked=True,
                threats=[{"validator": "injection", "reason": "blocked"}],
            )
        if text == "threat unknown field":
            return self.valid_response(
                allowed=False,
                blocked=True,
                threats=[
                    {
                        "validator": "injection",
                        "reason": "blocked",
                        "severity": "CRITICAL",
                        "unexpected": "field",
                    }
                ],
            )
        if text == "unknown top level":
            response = self.valid_response()
            response["unexpected"] = "field"
            return response
        if text == "wrong allowed type":
            response = self.valid_response()
            response["allowed"] = "true"
            return response
        if text == "wrong blocked type":
            response = self.valid_response()
            response["blocked"] = "false"
            return response
        if text == "wrong risk type":
            response = self.valid_response()
            response["risk_score"] = "0.0"
            return response
        if text == "wrong severity type":
            response = self.valid_response()
            response["severity"] = 1
            return response
        if text == "wrong latency type":
            response = self.valid_response()
            response["latency_ms"] = "1.5"
            return response
        threat = text == "threat"
        return self.valid_response(
            allowed=not threat,
            blocked=threat,
            threats=[{"validator": "injection", "reason": "blocked", "severity": "CRITICAL"}] if threat else [],
            risk_score=0.9 if threat else 0.0,
            severity="CRITICAL" if threat else "LOW",
        )

    def valid_response(
        self,
        *,
        allowed: bool = True,
        blocked: bool = False,
        threats: list[dict[str, str]] | None = None,
        risk_score: float = 0.0,
        severity: str = "LOW",
        latency_ms: float = 1.5,
    ) -> ContextUnitPayload:
        """Build a structurally valid Scan payload with explicit mutation overrides."""
        return {
            "allowed": allowed,
            "blocked": blocked,
            "threats": threats or [],
            "risk_score": risk_score,
            "severity": severity,
            "latency_ms": latency_ms,
        }

    async def GetStats(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        await context.abort(grpc.StatusCode.UNIMPLEMENTED, "Scan-only test boundary")

    async def GetSecret(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        await context.abort(grpc.StatusCode.UNIMPLEMENTED, "Scan-only test boundary")

    async def PutSecret(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        await context.abort(grpc.StatusCode.UNIMPLEMENTED, "Scan-only test boundary")

    async def ListSecrets(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        await context.abort(grpc.StatusCode.UNIMPLEMENTED, "Scan-only test boundary")

    async def RotateSecret(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        await context.abort(grpc.StatusCode.UNIMPLEMENTED, "Scan-only test boundary")

    async def Encrypt(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        await context.abort(grpc.StatusCode.UNIMPLEMENTED, "Scan-only test boundary")

    async def Decrypt(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        await context.abort(grpc.StatusCode.UNIMPLEMENTED, "Scan-only test boundary")

    async def SyncProjectPolicy(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        await context.abort(grpc.StatusCode.UNIMPLEMENTED, "Scan-only test boundary")

    async def IssueSessionToken(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        await context.abort(grpc.StatusCode.UNIMPLEMENTED, "Scan-only test boundary")

    async def GetProjectPublicKey(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        await context.abort(grpc.StatusCode.UNIMPLEMENTED, "Scan-only test boundary")

    async def RotateProjectKey(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        await context.abort(grpc.StatusCode.UNIMPLEMENTED, "Scan-only test boundary")


class ScanHarness:
    def __init__(self) -> None:
        self.evidence = ScanEvidence()
        self.endpoint = ""
        self.loop: asyncio.AbstractEventLoop | None = None
        self.shutdown: asyncio.Event | None = None
        self.ready = Event()
        self.stopped = Event()
        self.thread = Thread(target=self.run, daemon=True)

    def start(self) -> None:
        self.thread.start()
        if not self.ready.wait(timeout=1):
            raise RuntimeError("typed Shield server did not start within one second")

    def close(self) -> None:
        if self.stopped.is_set() or self.loop is None or self.shutdown is None:
            return
        self.loop.call_soon_threadsafe(self.shutdown.set)
        self.thread.join(timeout=1)
        assert not self.thread.is_alive()
        assert self.stopped.is_set()

    def run(self) -> None:
        asyncio.run(self.serve())

    async def serve(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.shutdown = asyncio.Event()
        server = grpc.aio.server()
        shield_pb2_grpc.add_ShieldServiceServicer_to_server(ScanService(self.evidence), server)
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()
        self.endpoint = f"127.0.0.1:{port}"
        self.ready.set()
        await self.shutdown.wait()
        await server.stop(0)
        self.stopped.set()
