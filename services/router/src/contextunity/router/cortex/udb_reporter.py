"""Stable public Router UDB evidence API."""

from contextunity.router.cortex.udb_client import (
    TenantUdbFaultReporterFactory,
    UdbBrainClient,
    UdbFaultOccurrenceReporter,
)
from contextunity.router.cortex.udb_failure_reporting import (
    report_model_invocation_failure,
    report_model_invocation_failure_evidence,
    report_tool_invocation_failure,
    report_tool_invocation_failure_evidence,
)
from contextunity.router.cortex.udb_recovery import (
    brain_search_with_udb_recovery,
    report_brain_read_fault,
    report_brain_read_fault_evidence,
)

__all__ = [
    "TenantUdbFaultReporterFactory",
    "UdbBrainClient",
    "UdbFaultOccurrenceReporter",
    "brain_search_with_udb_recovery",
    "report_brain_read_fault",
    "report_brain_read_fault_evidence",
    "report_model_invocation_failure",
    "report_model_invocation_failure_evidence",
    "report_tool_invocation_failure",
    "report_tool_invocation_failure_evidence",
]
