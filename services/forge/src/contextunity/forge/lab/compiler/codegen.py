"""Code gen orchestrator for parsing Pipeline models into code."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_str
from jinja2 import DictLoader, Environment

from .parser import Pipeline, Stage

logger = get_contextunit_logger(__name__)

# Basic Jinja templates for code gen
TEMPLATES = {
    "workflow.py": """\
import asyncio
from contextunity.core.types import JsonDict
from datetime import timedelta
from temporalio import workflow

with workflow.unsafe.imports_passed_through():
{% for stage in stages %}
    from .activities import {{ stage.name }}_activity
{% endfor %}

@workflow.defn
class {{ pipeline_name }}Workflow:
    \"\"\"{{ pipeline_description }}\"\"\"

    @workflow.run
    async def run(self, tenant_id: str, **kwargs: object) -> JsonDict:
        results: JsonDict = {}
{% for stage in stages %}
        # Stage: {{ stage.name }}
        {{ stage.name }}_result = await workflow.execute_activity(
            {{ stage.name }}_activity,
            args=[tenant_id, {% if stage.depends_on %}results.get("{{ stage.depends_on[0] }}"){% else %}kwargs{% endif %}],  # noqa: E501
            start_to_close_timeout=timedelta(minutes=5),
        )
        results["{{ stage.name }}"] = {{ stage.name }}_result
{% endfor %}
        return results
""",
    "source_postgres.py": """\
@activity.defn
async def {{ stage.name }}_activity(tenant_id: str, input_data: object) -> JsonDict:
    \"\"\"Source data from PostgreSQL.\"\"\"
    import os
    import psycopg

    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise ValueError("DATABASE_URL not set")

    query = \"\"\"{{ config.query }}\"\"\"
    # Simulating async DB fetch
    # In a real env, this should properly use run_in_executor
    return [{"status": "fetched", "stage": "{{ stage.name }}"}]
""",
    "agent_graph.py": """\
@activity.defn
async def {{ stage.name }}_activity(tenant_id: str, input_data: object) -> JsonDict:
    \"\"\"Invoke LangGraph agent '{{ graph }}'.\"\"\"
    import httpx

    router_url = os.getenv("CU_ROUTER_GRPC_URL", "http://localhost:8000")
    payload = {
        "agent_id": "{{ graph }}",
        "config": {
            "configurable": {
                "tenant_id": tenant_id,
                **{{ config }}
            }
        },
        "messages": [
            {"role": "user", "content": f"Execute stage {{ stage.name }} with input {input_data}"}
        ],
    }
    async with httpx.AsyncClient(timeout=300) as client:
        # We would make the POST req here in real compiled code
        # res = await client.post(f"{router_url}/api/v1/agent/invoke", json=payload)
        pass
    return {"status": "success", "agent": "{{ graph }}", "stage": "{{ stage.name }}"}
""",
    "sink_postgres.py": """\
@activity.defn
async def {{ stage.name }}_activity(tenant_id: str, input_data: object) -> JsonDict:
    \"\"\"Sink data to PostgreSQL table '{{ config.table }}'.\"\"\"
    import psycopg

    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise ValueError("DATABASE_URL not set")

    # Example logic to save data
    return {"status": "saved", "stage": "{{ stage.name }}"}
""",
    "activities.py": """\
import logging
from contextunity.core.types import JsonDict
from temporalio import activity

logger = get_contextunit_logger(__name__)

{% for src in activity_sources %}
{{ src }}
{% endfor %}
""",
}


def _get_template_for_stage(stage: Stage) -> str:
    """Select the right template name based on stage type and provider."""
    if stage.type == "source" and stage.provider == "postgres":
        return "source_postgres.py"
    elif stage.type == "agent":
        return "agent_graph.py"
    elif stage.type == "sink" and stage.provider == "postgres":
        return "sink_postgres.py"
    else:
        raise ValueError(
            f"No template found for stage type: {stage.type} with provider: {stage.provider}"
        )


def generate_code(pipeline: Pipeline) -> dict[str, str]:
    """Generate Python files from a Pipeline model."""
    # autoescape=False is intentional here — we're generating Python src,
    # not HTML. Templates contain Python/Jinja syntax, not user data. nosec B701
    env = Environment(loader=DictLoader(TEMPLATES), autoescape=False)  # nosec B701

    # 1. Generate workflow.py
    workflow_template = env.get_template("workflow.py")
    pipeline_name = as_str(pipeline.metadata.get("name", "Generated")).replace("-", "").title()
    workflow_code = workflow_template.render(
        pipeline_name=pipeline_name,
        pipeline_description=as_str(pipeline.metadata.get("description", "Generated pipeline")),
        stages=pipeline.stages,
    )

    # 2. Generate activities.py
    activities_sources: list[str] = []
    for stage in pipeline.stages:
        template_name = _get_template_for_stage(stage)
        stage_template = env.get_template(template_name)
        # Render the specific stage activity
        activity_code = stage_template.render(stage=stage, config=stage.config, graph=stage.graph)
        activities_sources.append(activity_code)

    activities_template = env.get_template("activities.py")
    activities_code = activities_template.render(activity_sources=activities_sources)

    return {"workflow.py": workflow_code, "activities.py": activities_code}
