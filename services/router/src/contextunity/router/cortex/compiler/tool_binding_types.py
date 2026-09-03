"""Typed configuration surface for compiler tool bindings."""

from typing import Literal, TypedDict


class ToolBindingConfig(TypedDict, total=False):
    collection: str
    top_k: int
    rerank: bool
    rerank_model: str | None
    similarity_threshold: float
    filter_metadata: dict[str, str]
    memory_scope: str
    last_n: int
    user_id: str | None
    scope_path: str
    created_by: str | None
    ids: list[str]
    entity: str | None
    direction: str
    depth: int
    search_depth: str
    metadata_schema: dict[str, str]
    include_facts: bool
    include_conversation_history: bool
    include_synapses: bool
    facts_limit: int
    conversation_records_limit: int
    synapses_limit: int
    multi_query_expansion: bool
    pii_scan: bool
    input_key: str
    output_key: str
    taxonomy_key: str
    criteria_key: str
    response_format: Literal["text", "json"]
    confidence_threshold: float
    pass_threshold: float
    threshold: float
    max_candidates: int
    max_items: int
    strict_mode: bool
    language: str
    provider: str
    max_results: int
    search_kwargs: dict[str, str]
    max_tokens: int
    max_output_tokens: int
    reasoning_effort: str
    system_prompt: str
    custom_tools_key: str
    default_format: str
    max_table_rows: int
    include_citations: bool
    include_metadata: bool
    url_key: str
    auth_mode: str
    username_key: str
    password_key: str
    api_key_key: str
    api_key_param: str
    max_size_mb: int
    retries: int
    categories: list[str]
    max_suggestions: int
    max_chart_points: int
    workflow_type: str
    workflow_id: str
    task_queue: str
    timeout_seconds: int
    schedule_name: str
    cron_expression: str
    sandbox: bool
    args: dict[str, str]
    entity_types: list[str]
    strategy: str
    session_id: str
    mode: str
    preserve_format: bool
    sensitivity_threshold: float
