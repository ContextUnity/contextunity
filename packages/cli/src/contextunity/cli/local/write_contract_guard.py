"""Reusable lease and source-drift guard for local MCP background writers."""

from __future__ import annotations

import math
import time
from collections.abc import Callable

from contextunity.cli.local.mcp_brain_runtime import runtime_write_contract_fingerprint
from contextunity.forge.mcp.write_contract import (
    McpWriteContractMismatchError,
    McpWriteContractUnavailableError,
)

ContractCheck = Callable[[], str]
SourceFingerprint = Callable[[], str]


class LocalMcpBackgroundWriterGuard:
    """Stop a background writer when its lease or loaded source contract changes."""

    def __init__(
        self,
        expected_contract: str,
        *,
        contract_check: ContractCheck,
        source_fingerprint: SourceFingerprint = runtime_write_contract_fingerprint,
        check_interval_seconds: float = 5.0,
    ) -> None:
        if not expected_contract.startswith("sha256:"):
            raise McpWriteContractUnavailableError()
        if not math.isfinite(check_interval_seconds) or not 0 <= check_interval_seconds <= 60:
            raise ValueError("check_interval_seconds must be between 0 and 60")
        self._expected_contract = expected_contract
        self._contract_check = contract_check
        self._source_fingerprint = source_fingerprint
        self._check_interval_seconds = check_interval_seconds
        self._last_source_check = 0.0
        self._source_current = False

    def __call__(self) -> bool:
        try:
            if self._contract_check() != self._expected_contract:
                return False
        except (McpWriteContractMismatchError, McpWriteContractUnavailableError):
            return False
        now = time.monotonic()
        if now - self._last_source_check >= self._check_interval_seconds:
            self._source_current = self._source_fingerprint() == self._expected_contract
            self._last_source_check = now
        return self._source_current


__all__ = ["LocalMcpBackgroundWriterGuard"]
