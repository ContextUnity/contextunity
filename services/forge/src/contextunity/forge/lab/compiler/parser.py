"""
Parse Workshop Blueprint YAML into structured Pipeline model.
"""

from __future__ import annotations

from io import StringIO
from typing import ClassVar

from contextunity.core.parsing import yaml_load
from contextunity.core.types import JsonDict, is_json_dict
from pydantic import BaseModel, ConfigDict, Field


class Stage(BaseModel):
    name: str
    type: str  # source, transform, agent, sink, condition, parallel
    service: str | None = None
    provider: str | None = None
    method: str | None = None
    graph: str | None = None
    config: JsonDict = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)


class Infrastructure(BaseModel):
    target: str = "docker-compose"
    resources: dict[str, JsonDict] = Field(default_factory=dict)


class Schedule(BaseModel):
    type: str = "cron"
    expression: str = ""
    timezone: str = "UTC"


class Pipeline(BaseModel):
    """Workshop Blueprint — the compiled schema of a pipeline."""

    model_config: ClassVar[ConfigDict] = ConfigDict(populate_by_name=True)

    api_version: str = Field(alias="apiVersion", default="workshop/v1")
    kind: str = "Pipeline"
    metadata: JsonDict = Field(default_factory=dict)
    stages: list[Stage]
    infrastructure: Infrastructure = Field(default_factory=Infrastructure)
    schedule: Schedule | None = None


def parse_blueprint(yaml_content: str) -> Pipeline:
    """Parse YAML blueprint into Pipeline model."""
    data = yaml_load(StringIO(yaml_content))
    if not data:
        raise ValueError("Empty YAML content")
    if not is_json_dict(data):
        raise ValueError("Blueprint YAML must be a mapping at the top level")

    return Pipeline.model_validate(data)
