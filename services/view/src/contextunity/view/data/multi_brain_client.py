"""MultiBrainClient — Client for reading data from multiple Brain instances."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.types import JsonDict

from .brain_client import BrainDataClient

logger = get_contextunit_logger(__name__)


def _record_sort_key(record: JsonDict) -> str | int | float:
    value = record.get("timestamp", record.get("created_at", 0))
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return value
    return 0


class MultiBrainClient:
    """Client for working with multiple Brain instances."""

    def __init__(
        self,
        brain_configs: dict[str, str],
        redis_url: str,
        cache_ttl: int = 60,
        key_prefix: str = "contextunity.view:cache:",
    ):
        self.brain_clients = {
            name: BrainDataClient(
                brain_endpoint=endpoint,
                redis_url=redis_url,
                cache_ttl=cache_ttl,
                key_prefix=f"{key_prefix}{name}:",
            )
            for name, endpoint in brain_configs.items()
        }
        self.brain_configs = brain_configs

    async def get_episodic_events(
        self,
        brain_instance: str | None = None,
        tenant_id: str | None = None,
        user_id: str | None = None,
        limit: int = 100,
    ) -> list[JsonDict]:
        if brain_instance:
            if brain_instance not in self.brain_clients:
                logger.warning(f"Brain instance '{brain_instance}' not found")
                return []

            client = self.brain_clients[brain_instance]
            events = await client.get_episodic_events(
                tenant_id=tenant_id,
                user_id=user_id,
                limit=limit,
            )
            for event in events:
                event["brain_instance"] = brain_instance
            return events

        all_events: list[JsonDict] = []
        for name, client in self.brain_clients.items():
            try:
                events = await client.get_episodic_events(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    limit=limit,
                )
                for event in events:
                    event["brain_instance"] = name
                all_events.extend(events)
            except Exception as e:
                logger.error(f"Failed to get events from brain '{name}': {e}")

        all_events.sort(key=_record_sort_key, reverse=True)
        return all_events[:limit]

    async def get_agent_executions(
        self,
        brain_instance: str | None = None,
        agent_id: str | None = None,
        hours: int = 24,
        limit: int = 100,
    ) -> list[JsonDict]:
        if brain_instance:
            if brain_instance not in self.brain_clients:
                return []
            client = self.brain_clients[brain_instance]
            executions = await client.get_agent_executions(
                agent_id=agent_id,
                hours=hours,
                limit=limit,
            )
            for execution in executions:
                execution["brain_instance"] = brain_instance
            return executions

        all_executions: list[JsonDict] = []
        for name, client in self.brain_clients.items():
            try:
                executions = await client.get_agent_executions(
                    agent_id=agent_id,
                    hours=hours,
                    limit=limit,
                )
                for execution in executions:
                    execution["brain_instance"] = name
                all_executions.extend(executions)
            except Exception as e:
                logger.error(f"Failed to get executions from brain '{name}': {e}")

        all_executions.sort(key=_record_sort_key, reverse=True)
        return all_executions[:limit]

    async def get_traces(
        self,
        brain_instance: str | None = None,
        trace_id: str | None = None,
        hours: int = 24,
        limit: int = 100,
    ) -> list[JsonDict]:
        if brain_instance:
            if brain_instance not in self.brain_clients:
                return []
            client = self.brain_clients[brain_instance]
            traces = await client.get_traces(
                trace_id=trace_id,
                hours=hours,
                limit=limit,
            )
            for trace in traces:
                trace["brain_instance"] = brain_instance
            return traces

        all_traces: list[JsonDict] = []
        for name, client in self.brain_clients.items():
            try:
                traces = await client.get_traces(
                    trace_id=trace_id,
                    hours=hours,
                    limit=limit,
                )
                for trace in traces:
                    trace["brain_instance"] = name
                all_traces.extend(traces)
            except Exception as e:
                logger.error(f"Failed to get traces from brain '{name}': {e}")

        all_traces.sort(key=_record_sort_key, reverse=True)
        return all_traces[:limit]

    def list_brain_instances(self) -> list[str]:
        return list(self.brain_clients.keys())

    def get_brain_endpoint(self, brain_instance: str) -> str | None:
        return self.brain_configs.get(brain_instance)
