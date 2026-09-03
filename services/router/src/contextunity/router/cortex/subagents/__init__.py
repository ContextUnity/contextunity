"""Sub-agent orchestration -- spawn, manage, and aggregate results from child agent instances."""

from .orchestrator import SubAgentOrchestrator
from .prompt_generator import SubAgentPromptGenerator
from .spawner import (
    DefaultWorkerClientFactory,
    SubAgentManifestGenerator,
    SubAgentSpawner,
    WorkerClientFactory,
    WorkerWorkflowClient,
)

__all__ = [
    "DefaultWorkerClientFactory",
    "SubAgentManifestGenerator",
    "SubAgentOrchestrator",
    "SubAgentPromptGenerator",
    "SubAgentSpawner",
    "WorkerClientFactory",
    "WorkerWorkflowClient",
]
