"""
Parse Workshop Blueprint YAML into structured Pipeline model.
"""

from typing import Dict, List, Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field


class Stage(BaseModel):
    name: str
    type: str  # source, transform, agent, sink, condition, parallel
    service: Optional[str] = None
    provider: Optional[str] = None
    method: Optional[str] = None
    graph: Optional[str] = None
    config: Dict = Field(default_factory=dict)
    depends_on: List[str] = Field(default_factory=list)


class Infrastructure(BaseModel):
    target: str = "docker-compose"
    resources: Dict[str, Dict] = Field(default_factory=dict)


class Schedule(BaseModel):
    type: str = "cron"
    expression: str = ""
    timezone: str = "UTC"


class Pipeline(BaseModel):
    """Workshop Blueprint — the compiled schema of a pipeline."""

    api_version: str = Field(alias="apiVersion", default="workshop/v1")
    kind: str = "Pipeline"
    metadata: Dict = Field(default_factory=dict)
    stages: List[Stage]
    infrastructure: Infrastructure = Field(default_factory=Infrastructure)
    schedule: Optional[Schedule] = None

    model_config = ConfigDict(populate_by_name=True)


def parse_blueprint(yaml_content: str) -> Pipeline:
    """Parse YAML blueprint into Pipeline model."""
    data = yaml.safe_load(yaml_content)
    if not data:
        raise ValueError("Empty YAML content")

    return Pipeline(**data)
