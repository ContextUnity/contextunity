# Pydantic AI Patterns Adoption Plan

## Problem

ContextRouter використовує **ручний парсинг JSON** з LLM відповідей, що призводить до:
- Нестабільного парсингу (regex, markdown блоки)
- Відсутності автоматичної валідації структури
- Немає retry з feedback при помилках
- Немає type safety для LLM outputs
- Немає централізованого tool registry

Pydantic AI (https://ai.pydantic.dev/) пропонує зрілі патерни, які можна адаптувати для ContextUnity **без повного переписування** на їхній framework.

## Current State (Repo Reality)

### Gardener Nodes (Commerce)
```python
# contextrouter/cortex/graphs/commerce/gardener/nodes.py
def _parse_json_response(content: str):
    """Extract JSON array from LLM response."""
    # Ручний парсинг JSON з markdown блоків
    if "```json" in content:
        start = content.find("```json") + 7
        end = content.find("```", start)
        content = content[start:end]
    return json.loads(content)  # Може впасти
```

### Model Registry (Router)
- Вже має `model_registry.get_llm_with_fallback()` — це добре
- Reasoning model handling (gpt-5, o1, o3) — підтримується
- Quota-aware fallback — є

### Tools
- Немає централізованого registry
- Немає автоматичної schema extraction з docstrings
- Tools створюються вручну в кожному графі

### Evaluation
- `cortex/evals/` існує але базовий
- Немає standardized evaluator framework
- Немає Dataset/Case abstractions

## Goals

1. **Structured Output** — генерація з Pydantic validation + auto-retry
2. **ModelRetry** — self-correction exception для tools/validators  
3. **Tool Registry** — centralized з docstring schema extraction
4. **Output Validators** — async validation з retry підтримкою
5. **Evals Framework** — Dataset + Case + Evaluator pattern (як Pydantic Evals)
6. **Streaming Structured** — partial TypedDict streaming (optional)
7. **Logfire Integration** — OpenTelemetry-native observability as Langfuse alternative (optional)

## Non-Goals

- Повне переписування на Pydantic AI framework
- Заміна LangGraph на Pydantic AI Graph
- Заміна Temporal на Pydantic AI Durable Execution
- MCP Server support (відкладено, low priority)
- Повна заміна Langfuse на Logfire (обидва можуть працювати)

## Logfire vs Langfuse Comparison

### Feature Matrix

| Feature | Langfuse | Logfire | Winner |
|---------|----------|---------|--------|
| **Protocol** | Custom SDK | OpenTelemetry | 🏆 Logfire |
| **Full Stack** | LLM-focused | Full app traces | 🏆 Logfire |
| **LangChain/LangGraph** | Native callbacks | Via OTel | 🏆 Langfuse |
| **Self-hosting** | Docker | Enterprise | 🏆 Langfuse |
| **Free tier** | 50k traces/mo | 50M spans/mo | 🏆 Logfire |
| **SQL queries** | No | Yes | 🏆 Logfire |
| **MCP Server** | No | Yes | 🏆 Logfire |
| **Pydantic AI** | Manual | Native | 🏆 Logfire |
| **Cost tracking** | LLM only | Full stack | 🏆 Logfire |
| **Evals integration** | Separate | Native | 🏆 Logfire |
| **Prompt Management** | Built-in versioning | No | 🏆 Langfuse |
| **Human Feedback (Scores)** | Native UI | Via API | 🏆 Langfuse |
| **Generations UI** | Specialized LLM view | Generic spans | 🏆 Langfuse |

### When to Use Which

| Use Case | Recommendation |
|----------|----------------|
| **Pure RAG only** | Langfuse (specialized for LLM) |
| **RAG + microservices** | Hybrid (both) |
| **Pydantic AI (not LangChain)** | Logfire only |
| **Full-stack debugging** | Logfire |
| **Prompt versioning needed** | Langfuse |
| **Human feedback collection** | Langfuse |

### Recommended Hybrid Architecture for ContextUnity

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                      HYBRID OBSERVABILITY ARCHITECTURE                       │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  Logfire (Full Stack - OpenTelemetry)                                       │
│  ├── gRPC calls (Router ↔ Brain ↔ Worker)                                   │
│  ├── PostgreSQL queries (pgvector searches)                                 │
│  ├── HTTP calls (external APIs, suppliers)                                  │
│  ├── Temporal workflows (harvester, gardener)                               │
│  ├── FastAPI/gRPC endpoints                                                 │
│  └── Application errors & structured logs                                   │
│                                                                             │
│  Langfuse (AI-Specific)                                                     │
│  ├── LangGraph agent traces (Gardener, Matcher)                             │
│  ├── LLM generations (prompts, completions, tokens, costs)                  │
│  ├── RAG retrieval spans (search results, relevance)                        │
│  ├── Prompt versions (for A/B testing prompts)                              │
│  └── Human feedback scores (thumbs up/down)                                 │
│                                                                             │
│  Correlation Layer                                                          │
│  └── Shared trace_id passed to both systems                                 │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Correlation Strategy

Both systems receive the same `trace_id` for cross-referencing:

```python
# contextrouter/modules/observability/combined.py
"""Hybrid observability: Logfire + Langfuse with trace correlation."""

from uuid import uuid4
from contextlib import contextmanager
from typing import Generator

import logfire
from langfuse.callback import CallbackHandler


@contextmanager
def hybrid_trace(
    name: str,
    *,
    session_id: str,
    user_id: str | None = None,
    metadata: dict | None = None,
) -> Generator[tuple[list, str], None, None]:
    """Create correlated traces in both Logfire and Langfuse.
    
    Usage:
        with hybrid_trace("rag_query", session_id="sess123") as (callbacks, trace_id):
            result = await graph.ainvoke(input, config={"callbacks": callbacks})
            # trace_id available for logging
    
    Both dashboards will show the same trace_id for correlation.
    """
    trace_id = str(uuid4())
    
    # Logfire span (full-stack context)
    with logfire.span(
        name,
        trace_id=trace_id,
        session_id=session_id,
        user_id=user_id,
        **(metadata or {}),
    ):
        # Langfuse callback (LLM-specific)
        callbacks = [
            CallbackHandler(
                session_id=session_id,
                user_id=user_id,
                trace_id=trace_id,  # Same ID for correlation!
                metadata={"logfire_trace_id": trace_id},
            )
        ]
        yield callbacks, trace_id


def get_hybrid_callbacks(
    *,
    session_id: str,
    user_id: str | None = None,
    trace_id: str | None = None,
) -> list:
    """Get Langfuse callbacks with Logfire context.
    
    For use when Logfire span is managed separately.
    """
    trace_id = trace_id or str(uuid4())
    
    return [
        CallbackHandler(
            session_id=session_id,
            user_id=user_id,
            trace_id=trace_id,
        )
    ]
```

### Decision Tree

```
┌────────────────────────────────────────────────────────────────────────────┐
│                           WHEN TO USE WHAT?                                │
├────────────────────────────────────────────────────────────────────────────┤
│                                                                            │
│  Q: Is it ONLY LLM/RAG without infrastructure complexity?                  │
│  └── YES → Use Langfuse only (simpler, specialized)                        │
│  └── NO ↓                                                                  │
│                                                                            │
│  Q: Do you need to debug gRPC/DB/HTTP alongside LLM?                       │
│  └── YES → Add Logfire for full-stack visibility                           │
│  └── NO ↓                                                                  │
│                                                                            │
│  Q: Are you using Pydantic AI instead of LangChain?                        │
│  └── YES → Use Logfire only (native integration)                           │
│  └── NO → Use hybrid (Langfuse for AI + Logfire for infra)                 │
│                                                                            │
└────────────────────────────────────────────────────────────────────────────┘
```

### ContextUnity Recommendation

**For current architecture (LangGraph + gRPC + Temporal):**

1. **Keep Langfuse** for LangGraph agents (Gardener, Matcher)
2. **Add Logfire** for:
   - gRPC calls (Router ↔ Brain ↔ Worker)
   - PostgreSQL/pgvector queries
   - Temporal workflow traces
   - Full-stack error correlation
3. **Use shared trace_id** for cross-referencing between dashboards
4. **Gradual migration**: As we adopt Pydantic AI patterns, Logfire becomes primary

## Security-by-Design Invariants (MANDATORY)

- **ModelRetry feedback** не повинен містити sensitive data
- **Output validators** мають timeout для I/O operations
- **Tool registry** не експонує internal functions як tools
- **Eval datasets** не містять production secrets

## Target Architecture

### Ecosystem-Wide Changes

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                          PYDANTIC AI PATTERNS                               │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ContextCore (shared primitives)                                            │
│  ├── ModelRetry exception                                                   │
│  ├── StructuredOutput wrapper                                               │
│  └── Type hints for structured generation                                   │
│                                                                             │
│  ContextRouter (AI Gateway)                                                 │
│  ├── structured_generate() function                                         │
│  ├── ToolRegistry with docstring extraction                                 │
│  ├── Evals framework (Dataset/Case/Evaluator)                               │
│  └── Streaming structured output (future)                                   │
│                                                                             │
│  ContextWorker (Background Jobs)                                            │
│  ├── MCP Server for external tool access (future)                           │
│  └── Uses Router for LLM calls (no direct LLM access)                       │
│                                                                             │
│  ContextBrain (Memory)                                                      │
│  ├── Streaming structured search results                                    │
│  └── Uses Router for embeddings/generation                                  │
│                                                                             │
│  ContextCommerce (PIM)                                                      │
│  ├── Gardener refactor to structured output                                 │
│  ├── Matcher refactor to structured output                                  │
│  └── Taxonomy validation with ModelRetry                                    │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### New Modules Per Service

```
contextcore/
└── src/contextcore/
    ├── structured.py          # ModelRetry, StructuredOutput (SHARED)
    └── __init__.py            # Export new primitives

contextrouter/
└── src/contextrouter/
    ├── modules/
    │   ├── models/
    │   │   └── structured.py  # structured_generate()
    │   └── tools/
    │       └── registry.py    # ToolRegistry with docstring extraction
    └── cortex/
        └── evals/
            ├── __init__.py
            ├── dataset.py     # Dataset, Case
            ├── evaluators.py  # Evaluator, ExactMatch, LLMJudge
            └── runner.py      # run_experiment()

contextworker/
└── src/contextworker/
    └── mcp/                   # FUTURE: MCP Server
        ├── __init__.py
        └── server.py          # FastMCP server exposing Worker tools

contextbrain/
└── src/contextbrain/
    └── (no new modules - uses Router for LLM operations)

contextcommerce/
└── commerce/
    └── catalog/
        └── enrichment/
            └── (refactor existing code to use structured_generate)
```

### Service Responsibilities

| Service | What Changes | What Stays Same |
|---------|--------------|-----------------|
| **Core** | Add `ModelRetry`, `StructuredOutput` | Everything else |
| **Router** | Add `structured_generate()`, `ToolRegistry`, `Evals` | LangGraph, Model Registry |
| **Worker** | (Future) Add MCP Server | Temporal, Agent Registry |
| **Brain** | (Future) Streaming structured | gRPC, Storage |
| **Commerce** | Refactor Gardener/Matcher to structured output | Django models, Harvester |

### Data Flow

```
┌─────────────┐     ┌──────────────────┐     ┌─────────────────┐
│   Prompt    │────►│ structured_gen() │────►│ Pydantic Model  │
└─────────────┘     └──────────────────┘     └─────────────────┘
                           │                        │
                           │ ValidationError        │
                           ▼                        │
                    ┌──────────────┐               │
                    │ Retry with   │◄──────────────┘
                    │ feedback     │
                    └──────────────┘
                           │
                           │ max_retries exceeded
                           ▼
                    ┌──────────────┐
                    │    Raise     │
                    └──────────────┘
```

## Implementation Steps

### Phase 1 — Core Primitives (ContextCore)

**Duration**: 0.5 day

Add shared primitives to `contextcore`:

```python
# contextcore/src/contextcore/structured.py

from typing import TypeVar, Generic
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class ModelRetry(Exception):
    """Raise to request LLM retry with specific feedback.
    
    Inspired by Pydantic AI's ModelRetry pattern.
    
    Example:
        if not category_exists(result.category_path):
            raise ModelRetry(
                f"Category '{result.category_path}' not found. "
                f"Valid categories: {valid_categories[:5]}"
            )
    """
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class StructuredOutput(Generic[T]):
    """Wrapper for structured LLM output with metadata."""
    
    def __init__(
        self,
        output: T,
        retries: int = 0,
        validation_errors: list[str] | None = None,
    ):
        self.output = output
        self.retries = retries
        self.validation_errors = validation_errors or []
```

**Dependencies**: None (pure Python + Pydantic)

**Tests**:
- `test_model_retry_exception.py`
- `test_structured_output_wrapper.py`

**Done when**: `from contextcore import ModelRetry, StructuredOutput` works.

---

### Phase 2 — Structured Generate (ContextRouter)

**Duration**: 1 day

Add `structured_generate()` function:

```python
# contextrouter/modules/models/structured.py

from typing import TypeVar, Callable, Awaitable
from pydantic import BaseModel, ValidationError

from contextcore import ModelRetry, StructuredOutput
from contextrouter.core.config import Config
from .registry import model_registry
from .types import ModelRequest

T = TypeVar("T", bound=BaseModel)


async def structured_generate(
    prompt: str,
    output_type: type[T],
    *,
    system_prompt: str | None = None,
    config: Config | None = None,
    max_retries: int = 2,
    output_validator: Callable[[T], Awaitable[T]] | None = None,
) -> T:
    """Generate structured output with Pydantic validation and auto-retry.
    
    Features (inspired by Pydantic AI):
    - Auto-retry on ValidationError with feedback to LLM
    - Optional async output_validator for complex validation
    - ModelRetry exception for manual retry requests
    
    Args:
        prompt: User prompt
        output_type: Pydantic model for output schema
        system_prompt: Optional system instructions
        config: Router configuration (defaults to get_core_config())
        max_retries: Max retry attempts on validation failure
        output_validator: Optional async validator function
    
    Returns:
        Validated instance of output_type
    
    Raises:
        ValidationError: If validation fails after all retries
        
    Example:
        class TaxonomyResult(BaseModel):
            category_path: str
            confidence: float
            
        result = await structured_generate(
            prompt="Classify: Winter Jacket",
            output_type=TaxonomyResult,
            max_retries=2,
        )
    """
    from contextrouter.core import get_core_config
    
    config = config or get_core_config()
    model = model_registry.get_llm_with_fallback(config=config)
    
    # Build initial messages
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    
    # Add JSON schema instruction
    schema_json = output_type.model_json_schema()
    schema_instruction = (
        f"Respond with valid JSON matching this schema:\n"
        f"```json\n{json.dumps(schema_json, indent=2)}\n```\n"
        f"Return ONLY the JSON object, no additional text."
    )
    messages.append({"role": "user", "content": f"{prompt}\n\n{schema_instruction}"})
    
    last_error: Exception | None = None
    retries_used = 0
    
    for attempt in range(max_retries + 1):
        try:
            # Generate response
            response = await model.generate(
                ModelRequest(
                    messages=messages,
                    response_format={"type": "json_object"},
                )
            )
            
            # Parse JSON
            content = response.content.strip()
            # Handle markdown code blocks
            if "```json" in content:
                start = content.find("```json") + 7
                end = content.find("```", start)
                content = content[start:end].strip()
            elif "```" in content:
                start = content.find("```") + 3
                end = content.find("```", start)
                content = content[start:end].strip()
            
            data = json.loads(content)
            result = output_type.model_validate(data)
            
            # Run optional validator
            if output_validator:
                try:
                    result = await output_validator(result)
                except ModelRetry as e:
                    # Validator requested retry
                    messages.append({"role": "assistant", "content": response.content})
                    messages.append({
                        "role": "user",
                        "content": f"Validation failed: {e.message}. Please correct and try again."
                    })
                    last_error = e
                    retries_used += 1
                    continue
            
            return result
            
        except (ValidationError, json.JSONDecodeError) as e:
            logger.warning(f"Structured generation attempt {attempt + 1} failed: {e}")
            last_error = e
            retries_used += 1
            
            if attempt < max_retries:
                # Add error feedback for retry
                error_msg = str(e)
                if isinstance(e, ValidationError):
                    error_msg = "; ".join(
                        f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}"
                        for err in e.errors()
                    )
                
                messages.append({"role": "assistant", "content": response.content})
                messages.append({
                    "role": "user",
                    "content": (
                        f"The response was invalid: {error_msg}. "
                        f"Please fix the errors and try again. "
                        f"Respond with ONLY valid JSON matching the schema."
                    )
                })
    
    # All retries exhausted
    if isinstance(last_error, ValidationError):
        raise last_error
    raise ValidationError.from_exception_data(
        title=output_type.__name__,
        line_errors=[],
        input_type="json",
    ) from last_error
```

**Dependencies**: 
- `contextcore>=0.2.x` (for ModelRetry)

**Tests**:
- `test_structured_generate_success.py`
- `test_structured_generate_retry_on_validation_error.py`
- `test_structured_generate_with_output_validator.py`
- `test_structured_generate_model_retry.py`

**Done when**: Gardener can use `structured_generate()` instead of `_parse_json_response()`.

---

### Phase 3 — Tool Registry (ContextRouter)

**Duration**: 1 day

Create centralized tool registry with docstring extraction:

```python
# contextrouter/modules/tools/registry.py

import inspect
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable, get_type_hints

import griffe

logger = logging.getLogger(__name__)


@dataclass
class ToolDefinition:
    """Tool definition with schema extracted from function."""
    name: str
    description: str
    function: Callable[..., Awaitable[Any]]
    parameters_schema: dict[str, Any]
    retries: int = 1


class ToolRegistry:
    """Registry for LLM-callable tools with automatic schema extraction.
    
    Features (inspired by Pydantic AI):
    - Auto-extract description from docstring
    - Auto-extract parameter descriptions from docstring (Google/NumPy/Sphinx)
    - Auto-generate JSON schema from type hints
    - Export schemas in OpenAI function calling format
    
    Example:
        @tool_registry.register()
        async def search_products(query: str, limit: int = 10) -> list[dict]:
            '''Search products in catalog.
            
            Args:
                query: Search query string
                limit: Maximum results to return
            '''
            ...
        
        # Get schemas for LLM
        schemas = tool_registry.get_schemas_for_llm()
    """
    
    def __init__(self):
        self._tools: dict[str, ToolDefinition] = {}
    
    def register(
        self,
        name: str | None = None,
        *,
        retries: int = 1,
        require_descriptions: bool = False,
    ) -> Callable[[Callable], Callable]:
        """Register a function as an LLM tool."""
        def decorator(func: Callable) -> Callable:
            tool_name = name or func.__name__
            description, param_descriptions = self._parse_docstring(func)
            parameters_schema = self._build_parameters_schema(
                func, param_descriptions, require_descriptions
            )
            
            self._tools[tool_name] = ToolDefinition(
                name=tool_name,
                description=description,
                function=func,
                parameters_schema=parameters_schema,
                retries=retries,
            )
            
            logger.debug(f"Registered tool: {tool_name}")
            return func
        
        return decorator
    
    def get(self, name: str) -> ToolDefinition | None:
        return self._tools.get(name)
    
    def list_tools(self) -> list[ToolDefinition]:
        return list(self._tools.values())
    
    def get_schemas_for_llm(self) -> list[dict]:
        """Get tool schemas in OpenAI function calling format."""
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters_schema,
                }
            }
            for tool in self._tools.values()
        ]
    
    def _parse_docstring(self, func: Callable) -> tuple[str, dict[str, str]]:
        """Parse docstring using griffe (same as Pydantic AI)."""
        docstring_text = inspect.getdoc(func) or ""
        
        try:
            # Try Google style first (most common)
            parsed = griffe.Docstring(docstring_text, parser="google")
            
            # Extract description (first section)
            description = ""
            param_descriptions = {}
            
            for section in parsed.parsed:
                if hasattr(section, "kind"):
                    if section.kind.name == "text":
                        description = section.value
                    elif section.kind.name == "parameters":
                        for param in section.value:
                            param_descriptions[param.name] = param.description or ""
                elif isinstance(section, str):
                    description = section
            
            return description or docstring_text.split("\n")[0], param_descriptions
            
        except Exception:
            # Fallback to simple first-line
            return docstring_text.split("\n")[0] if docstring_text else "", {}
    
    def _build_parameters_schema(
        self,
        func: Callable,
        param_descriptions: dict[str, str],
        require_descriptions: bool,
    ) -> dict:
        """Build JSON schema from type hints."""
        hints = get_type_hints(func)
        sig = inspect.signature(func)
        
        properties = {}
        required = []
        
        skip_params = {"self", "ctx", "context", "return"}
        
        for param_name, param in sig.parameters.items():
            if param_name in skip_params:
                continue
            
            param_type = hints.get(param_name, str)
            json_type = self._python_type_to_json(param_type)
            
            prop: dict[str, Any] = {"type": json_type}
            
            if param_name in param_descriptions:
                prop["description"] = param_descriptions[param_name]
            elif require_descriptions:
                raise ValueError(f"Missing description for parameter: {param_name}")
            
            # Handle defaults
            if param.default is not inspect.Parameter.empty:
                prop["default"] = param.default
            else:
                required.append(param_name)
            
            properties[param_name] = prop
        
        return {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }
    
    def _python_type_to_json(self, py_type: type) -> str:
        """Convert Python type to JSON schema type."""
        # Handle Optional/Union types
        origin = getattr(py_type, "__origin__", None)
        if origin is type(None):
            return "null"
        
        type_map = {
            str: "string",
            int: "integer",
            float: "number",
            bool: "boolean",
            list: "array",
            dict: "object",
            type(None): "null",
        }
        
        return type_map.get(py_type, "string")


# Global registry instance
tool_registry = ToolRegistry()
```

**Dependencies**:
- `griffe>=1.0.0` (for docstring parsing)

**Tests**:
- `test_tool_registry_register.py`
- `test_tool_registry_docstring_parsing.py`
- `test_tool_registry_schema_generation.py`

**Done when**: `tool_registry.get_schemas_for_llm()` returns valid OpenAI format.

---

### Phase 4 — Evals Framework (ContextRouter)

**Duration**: 1 day

Create evaluation framework inspired by Pydantic Evals:

```python
# contextrouter/cortex/evals/dataset.py

from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar

Input = TypeVar("Input")
Output = TypeVar("Output")


@dataclass
class Case(Generic[Input, Output]):
    """Single evaluation case."""
    name: str
    input: Input
    expected_output: Output | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Dataset(Generic[Input, Output]):
    """Collection of evaluation cases."""
    name: str
    cases: list[Case[Input, Output]] = field(default_factory=list)
    evaluators: list["Evaluator"] = field(default_factory=list)
    
    def add_case(self, case: Case[Input, Output]) -> None:
        self.cases.append(case)
    
    def add_evaluator(self, evaluator: "Evaluator") -> None:
        self.evaluators.append(evaluator)
    
    @classmethod
    def from_jsonl(cls, path: str, name: str | None = None) -> "Dataset":
        """Load dataset from JSONL file."""
        import json
        from pathlib import Path
        
        file_path = Path(path)
        dataset = cls(name=name or file_path.stem)
        
        with open(file_path) as f:
            for line in f:
                data = json.loads(line)
                dataset.add_case(Case(
                    name=data.get("name", data.get("id", "")),
                    input=data["input"],
                    expected_output=data.get("expected_output"),
                    metadata=data.get("metadata", {}),
                ))
        
        return dataset
```

```python
# contextrouter/cortex/evals/evaluators.py

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass
class EvaluatorContext:
    """Context passed to evaluators."""
    input: Any
    output: Any
    expected_output: Any | None
    case_name: str
    metadata: dict[str, Any] = None


class Evaluator(ABC):
    """Base evaluator interface."""
    
    @abstractmethod
    async def evaluate(self, ctx: EvaluatorContext) -> float:
        """Return score between 0.0 and 1.0."""
        raise NotImplementedError
    
    @property
    def name(self) -> str:
        return self.__class__.__name__


@dataclass
class ExactMatch(Evaluator):
    """Check for exact match with expected output."""
    
    async def evaluate(self, ctx: EvaluatorContext) -> float:
        if ctx.expected_output is None:
            return 1.0
        return 1.0 if ctx.output == ctx.expected_output else 0.0


@dataclass
class ContainsExpected(Evaluator):
    """Check if output contains expected value."""
    case_sensitive: bool = False
    
    async def evaluate(self, ctx: EvaluatorContext) -> float:
        if ctx.expected_output is None:
            return 1.0
        
        output = str(ctx.output)
        expected = str(ctx.expected_output)
        
        if not self.case_sensitive:
            output = output.lower()
            expected = expected.lower()
        
        return 1.0 if expected in output else 0.0


@dataclass
class IsInstance(Evaluator):
    """Check if output is instance of expected type."""
    type_name: str
    
    async def evaluate(self, ctx: EvaluatorContext) -> float:
        type_map = {
            "str": str,
            "int": int,
            "float": float,
            "bool": bool,
            "list": list,
            "dict": dict,
        }
        expected_type = type_map.get(self.type_name, str)
        return 1.0 if isinstance(ctx.output, expected_type) else 0.0


@dataclass
class LLMJudge(Evaluator):
    """Use LLM to evaluate output quality.
    
    Warning: This is expensive. Use sparingly.
    """
    criteria: str = "accuracy, relevance, and completeness"
    model_key: str | None = None
    
    async def evaluate(self, ctx: EvaluatorContext) -> float:
        from pydantic import BaseModel
        from contextrouter.modules.models.structured import structured_generate
        
        class JudgeResult(BaseModel):
            score: float  # 0.0 to 1.0
            reasoning: str
        
        prompt = f"""
Evaluate the following output against the criteria: {self.criteria}

Input: {ctx.input}
Expected: {ctx.expected_output}
Actual Output: {ctx.output}

Provide a score from 0.0 (completely wrong) to 1.0 (perfect).
Be strict but fair.
"""
        
        result = await structured_generate(
            prompt=prompt,
            output_type=JudgeResult,
            system_prompt="You are an impartial judge evaluating LLM outputs.",
        )
        
        return max(0.0, min(1.0, result.score))
```

```python
# contextrouter/cortex/evals/runner.py

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Generic, TypeVar

from .dataset import Case, Dataset
from .evaluators import Evaluator, EvaluatorContext

logger = logging.getLogger(__name__)

Input = TypeVar("Input")
Output = TypeVar("Output")


@dataclass
class CaseResult(Generic[Input, Output]):
    """Result for a single case."""
    case: Case[Input, Output]
    output: Output
    scores: dict[str, float] = field(default_factory=dict)
    error: str | None = None


@dataclass
class ExperimentResult(Generic[Input, Output]):
    """Aggregated experiment results."""
    dataset_name: str
    case_results: list[CaseResult[Input, Output]]
    
    @property
    def average_score(self) -> float:
        if not self.case_results:
            return 0.0
        all_scores = []
        for cr in self.case_results:
            if cr.scores:
                all_scores.extend(cr.scores.values())
        return sum(all_scores) / len(all_scores) if all_scores else 0.0
    
    @property
    def pass_rate(self) -> float:
        if not self.case_results:
            return 0.0
        passed = sum(1 for cr in self.case_results if not cr.error)
        return passed / len(self.case_results)
    
    @property
    def failed_cases(self) -> list[str]:
        return [cr.case.name for cr in self.case_results if cr.error]
    
    def to_report(self) -> str:
        """Generate markdown report."""
        lines = [
            f"# Evaluation Report: {self.dataset_name}",
            "",
            f"**Average Score**: {self.average_score:.2%}",
            f"**Pass Rate**: {self.pass_rate:.2%}",
            f"**Total Cases**: {len(self.case_results)}",
            "",
        ]
        
        if self.failed_cases:
            lines.append("## Failed Cases")
            for name in self.failed_cases:
                lines.append(f"- {name}")
            lines.append("")
        
        lines.append("## Detailed Results")
        lines.append("")
        lines.append("| Case | Score | Status |")
        lines.append("|------|-------|--------|")
        
        for cr in self.case_results:
            avg = sum(cr.scores.values()) / len(cr.scores) if cr.scores else 0
            status = "❌ Error" if cr.error else "✅ Pass"
            lines.append(f"| {cr.case.name} | {avg:.2%} | {status} |")
        
        return "\n".join(lines)


async def run_experiment(
    dataset: Dataset[Input, Output],
    task: Callable[[Input], Awaitable[Output]],
    *,
    concurrency: int = 5,
) -> ExperimentResult[Input, Output]:
    """Run evaluation experiment.
    
    Args:
        dataset: Dataset with cases and evaluators
        task: Async function that processes input and returns output
        concurrency: Max concurrent case evaluations
    
    Returns:
        Aggregated experiment results
    """
    semaphore = asyncio.Semaphore(concurrency)
    
    async def run_case(case: Case) -> CaseResult:
        async with semaphore:
            try:
                output = await task(case.input)
                
                # Run evaluators
                scores = {}
                ctx = EvaluatorContext(
                    input=case.input,
                    output=output,
                    expected_output=case.expected_output,
                    case_name=case.name,
                    metadata=case.metadata,
                )
                
                for evaluator in dataset.evaluators:
                    try:
                        score = await evaluator.evaluate(ctx)
                        scores[evaluator.name] = score
                    except Exception as e:
                        logger.warning(f"Evaluator {evaluator.name} failed: {e}")
                        scores[evaluator.name] = 0.0
                
                return CaseResult(case=case, output=output, scores=scores)
                
            except Exception as e:
                logger.error(f"Case {case.name} failed: {e}")
                return CaseResult(case=case, output=None, error=str(e))
    
    results = await asyncio.gather(*[run_case(c) for c in dataset.cases])
    
    return ExperimentResult(
        dataset_name=dataset.name,
        case_results=list(results),
    )
```

**Tests**:
- `test_dataset_from_jsonl.py`
- `test_evaluators_exact_match.py`
- `test_evaluators_llm_judge.py`
- `test_runner_experiment.py`

**Done when**: Can run `run_experiment()` on a test dataset.

---

### Phase 5 — Gardener Refactor (Commerce)

**Duration**: 1-2 days

Refactor Gardener nodes to use structured generation:

```python
# Before
def _parse_json_response(content: str):
    """Manual JSON parsing..."""
    ...

async def classify_taxonomy_node(state: GardenerState) -> dict:
    response = await llm.generate(prompt)
    results = _parse_json_response(response.content)  # May fail
    ...
```

```python
# After
from pydantic import BaseModel
from contextrouter.modules.models.structured import structured_generate
from contextcore import ModelRetry

class TaxonomyClassification(BaseModel):
    product_id: int
    category_path: str
    confidence: float
    reasoning: str | None = None

async def validate_taxonomy(result: TaxonomyClassification) -> TaxonomyClassification:
    """Validate that category exists in taxonomy tree."""
    if not await taxonomy_path_exists(result.category_path):
        similar = await find_similar_categories(result.category_path)
        raise ModelRetry(
            f"Category '{result.category_path}' not found. "
            f"Did you mean: {similar[:3]}?"
        )
    return result

async def classify_taxonomy_node(state: GardenerState) -> dict:
    results = []
    
    for batch in batched(state.products, size=10):
        batch_results = await structured_generate(
            prompt=build_taxonomy_prompt(batch),
            output_type=list[TaxonomyClassification],
            max_retries=2,
            output_validator=validate_taxonomy_batch,
        )
        results.extend(batch_results)
    
    return {"taxonomy_results": results}
```

**Done when**: Gardener nodes use `structured_generate()` without `_parse_json_response()`.

---

### Phase 6 — Documentation & Tests

**Duration**: 1 day

1. Add docstrings and examples to all new modules
2. Update `CONTRIBUTING.md` with patterns
3. Add section to Router docs site
4. Integration tests with real LLM (skipped in CI)

---

### Phase 7 — Worker MCP Server (FUTURE)

**Duration**: 2 days
**Priority**: Low (optional)

Expose Worker operations as MCP tools for external agents (Cursor, Claude Desktop):

```python
# contextworker/mcp/server.py
"""MCP Server exposing Worker tools to external agents.

Allows Cursor/Claude to trigger workflows, check status, etc.
"""

from fastmcp import FastMCP

mcp = FastMCP("ContextWorker")


@mcp.tool
async def trigger_harvest(supplier_code: str) -> dict:
    """Trigger harvester workflow for a supplier.
    
    Args:
        supplier_code: Supplier identifier (e.g., "vysota", "camping_trade")
    
    Returns:
        Workflow execution status with workflow_id
    """
    from contextworker.harvester.workflow import HarvestWorkflow
    from contextworker.core.temporal import get_temporal_client
    
    client = await get_temporal_client()
    handle = await client.start_workflow(
        HarvestWorkflow.run,
        supplier_code,
        id=f"harvest-{supplier_code}-{uuid4().hex[:8]}",
        task_queue="harvester",
    )
    return {"status": "started", "workflow_id": handle.id}


@mcp.tool
async def get_pending_enrichment_count() -> int:
    """Get count of products pending enrichment."""
    from contextcommerce.catalog.models import Product
    return await Product.objects.filter(taxonomy_status="pending").acount()


@mcp.tool
async def list_suppliers() -> list[str]:
    """List all configured supplier codes."""
    from contextworker.config import WorkerConfig
    config = WorkerConfig()
    return list(config.suppliers.keys())


# CLI entry point
if __name__ == "__main__":
    mcp.run()
```

**Dependencies**:
- `fastmcp>=2.0.0`

**Done when**: Cursor can trigger `harvest` via MCP.

---

### Phase 8 — Brain Streaming Structured (FUTURE)

**Duration**: 1-2 days
**Priority**: Medium

Add streaming structured output for RAG responses:

```python
# contextbrain/streaming.py
"""Streaming structured output for RAG pipeline.

Returns partial results as search/generation progresses.
"""

from typing import AsyncIterator
from typing_extensions import TypedDict, NotRequired


class StreamingRAGResponse(TypedDict):
    """Partial RAG response - fields appear as they become available."""
    query: str
    sources: NotRequired[list[dict]]      # Appears after retrieval
    summary: NotRequired[str]              # Streams token-by-token
    confidence: NotRequired[float]         # Appears at end


async def stream_rag_response(
    query: str,
    *,
    max_sources: int = 5,
) -> AsyncIterator[StreamingRAGResponse]:
    """Stream RAG response with partial updates.
    
    Sequence:
    1. Yield query immediately
    2. Yield sources after retrieval
    3. Stream summary tokens
    4. Yield final confidence
    """
    # Initial response
    yield {"query": query}
    
    # Retrieve sources
    sources = await retrieve_documents(query, limit=max_sources)
    yield {"query": query, "sources": sources}
    
    # Stream generation
    summary_parts = []
    async for token in generate_streaming(query, sources):
        summary_parts.append(token)
        yield {
            "query": query,
            "sources": sources,
            "summary": "".join(summary_parts),
        }
    
    # Final with confidence
    yield {
        "query": query,
        "sources": sources,
        "summary": "".join(summary_parts),
        "confidence": calculate_confidence(sources),
    }
```

**Done when**: Brain can stream TypedDict responses via gRPC.

---

### Phase 9 — Matcher Structured Output (Commerce)

**Duration**: 1-2 days
**Priority**: High (after Gardener)

Apply same patterns to Matcher (product matching):

```python
from pydantic import BaseModel
from contextrouter.modules.models.structured import structured_generate
from contextcore import ModelRetry


class MatchResult(BaseModel):
    """Result of matching supplier product to catalog."""
    supplier_product_id: int
    matched_product_id: int | None
    confidence: float
    match_reason: str


async def validate_match(result: MatchResult) -> MatchResult:
    """Validate match exists in database."""
    if result.matched_product_id:
        exists = await product_exists(result.matched_product_id)
        if not exists:
            raise ModelRetry(
                f"Product ID {result.matched_product_id} not found in catalog. "
                f"Please verify the match or return null for no match."
            )
    return result


async def match_products_node(state: MatcherState) -> dict:
    """Match supplier products to catalog using structured output."""
    results = []
    
    for batch in batched(state.supplier_products, size=5):
        batch_results = await structured_generate(
            prompt=build_matching_prompt(batch, state.catalog_candidates),
            output_type=list[MatchResult],
            max_retries=2,
            output_validator=validate_match_batch,
        )
        results.extend(batch_results)
    
    return {"match_results": results}
```

**Done when**: Matcher uses `structured_generate()` with validation.

---

### Phase 10 — Hybrid Observability (Logfire + Langfuse)

**Duration**: 1-2 days
**Priority**: Medium (after core patterns established)

Add Logfire for full-stack tracing while keeping Langfuse for AI-specific traces:

**Goals:**
- Logfire for infrastructure (gRPC, DB, HTTP, Temporal)
- Langfuse for AI (LLM generations, prompts, scores)
- Shared `trace_id` for correlation between dashboards

```python
# contextrouter/modules/observability/logfire_provider.py
"""Logfire observability provider (OpenTelemetry-native).

Used ALONGSIDE Langfuse in hybrid architecture:
- Logfire: Full application tracing (gRPC, DB, HTTP)
- Langfuse: LLM-specific tracing (generations, prompts)
- Shared trace_id for correlation
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Generator

logger = logging.getLogger(__name__)

_initialized = False


def _ensure_initialized() -> bool:
    """Initialize Logfire if configured."""
    global _initialized
    
    if _initialized:
        return True
    
    try:
        import logfire
        from contextrouter.core import get_core_config
        
        config = get_core_config()
        
        # Check if Logfire is configured
        if not config.observability.logfire_token:
            return False
        
        logfire.configure(
            send_to_logfire=True,
            service_name=config.observability.service_name or "contextrouter",
        )
        
        # Auto-instrument common libraries
        logfire.instrument_pydantic()
        logfire.instrument_openai()
        logfire.instrument_httpx()
        
        _initialized = True
        logger.info("Logfire initialized")
        return True
        
    except ImportError:
        logger.debug("Logfire not installed")
        return False
    except Exception as e:
        logger.warning(f"Logfire init failed: {e}")
        return False


@contextmanager
def logfire_span(
    name: str,
    *,
    input_data: dict[str, Any] | None = None,
    tags: dict[str, str] | None = None,
) -> Generator[dict[str, Any], None, None]:
    """Create a Logfire span for an operation.
    
    Usage:
        with logfire_span("taxonomy_classify", input_data={"product": "..."}) as ctx:
            result = await classify(...)
            ctx["output"] = result
    """
    if not _ensure_initialized():
        yield {}
        return
    
    import logfire
    
    ctx: dict[str, Any] = {}
    
    with logfire.span(name, **input_data or {}) as span:
        if tags:
            for key, value in tags.items():
                span.set_attribute(f"tag.{key}", value)
        
        try:
            yield ctx
        finally:
            if "output" in ctx:
                span.set_attribute("output", str(ctx["output"])[:1000])


def logfire_log(
    message: str,
    *,
    level: str = "info",
    **kwargs: Any,
) -> None:
    """Log a message to Logfire."""
    if not _ensure_initialized():
        return
    
    import logfire
    
    log_func = getattr(logfire, level, logfire.info)
    log_func(message, **kwargs)


# Compatibility wrapper for gradual migration from Langfuse
def get_observability_callbacks(
    *,
    session_id: str | None = None,
    user_id: str | None = None,
    **kwargs,
) -> list:
    """Get callbacks for current observability provider.
    
    Checks Logfire first, falls back to Langfuse.
    Enables gradual migration by configuration.
    """
    from contextrouter.core import get_core_config
    config = get_core_config()
    
    # Check which provider is active
    if config.observability.logfire_token:
        _ensure_initialized()
        # Logfire uses OTel, no callbacks needed
        return []
    
    # Fall back to Langfuse
    from .langfuse import get_langfuse_callbacks
    return get_langfuse_callbacks(
        session_id=session_id,
        user_id=user_id,
        **kwargs,
    )
```

**Configuration**:

```toml
# settings.toml

[observability]
# Use EITHER logfire OR langfuse (or both for comparison)
logfire_token = "${LOGFIRE_TOKEN}"  # Optional
langfuse_public_key = "..."         # Optional
langfuse_secret_key = "..."         # Optional
service_name = "contextrouter"
```

**Dependencies**:
```toml
# contextrouter/pyproject.toml

[project.optional-dependencies]
observability = [
    "langfuse>=2.0.0",  # Existing
    "logfire>=2.0.0",   # New
]
```

**Migration Path**:

1. **Week 1**: Install Logfire alongside Langfuse
   - Both work simultaneously
   - Compare traces in both dashboards

2. **Week 2**: Switch to `get_observability_callbacks()`
   - Abstraction allows switching by config
   - No code changes in graphs

3. **Week 3+**: Evaluate and decide
   - If Logfire better: migrate fully
   - If Langfuse better for LangGraph: keep hybrid

**Done when**: Can see full traces in Logfire dashboard.

---

## Dependencies

### New Dependencies

```toml
# contextrouter/pyproject.toml

[project.optional-dependencies]
structured = [
    "griffe>=1.0.0",  # Docstring parsing (same as Pydantic AI)
]

# Note: instructor is NOT needed - we implement structured generation ourselves
# using native response_format and Pydantic validation
```

### Version Requirements

- `contextcore>=0.2.x` — for ModelRetry primitive
- `pydantic>=2.0.0` — already a dependency
- `griffe>=1.0.0` — new, for docstring parsing

---

## Testing Strategy

### Unit Tests
- ModelRetry exception handling
- structured_generate() with mock LLM
- ToolRegistry schema generation
- Evaluator scoring logic

### Integration Tests
- structured_generate() with real LLM (skipped in CI)
- Gardener node refactored version

### Regression Tests
- Compare old vs new Gardener output quality
- Eval framework on taxonomy classification dataset

---

## Rollback Plan

1. **structured_generate()** is additive — old code still works
2. **Gardener refactor** can be reverted per-node
3. **ToolRegistry** is optional - graphs can ignore it
4. **Evals** are development-only, no production impact

---

## Migration Order

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           IMPLEMENTATION PHASES                             │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  Week 1 (Core + Router Foundation)                                          │
│  ├── Day 1: Phase 1 (Core: ModelRetry) + Phase 2 (Router: structured_gen)  │
│  ├── Day 2: Phase 3 (Router: Tool Registry)                                 │
│  └── Day 3: Phase 4 (Router: Evals Framework)                               │
│                                                                             │
│  Week 2 (Commerce Integration)                                              │
│  ├── Day 1-2: Phase 5 (Commerce: Gardener Refactor)                         │
│  └── Day 3: Phase 6 (Documentation)                                         │
│                                                                             │
│  Week 3 (Commerce + Future)                                                 │
│  ├── Day 1-2: Phase 9 (Commerce: Matcher Refactor)                          │
│  └── Day 3: Review & polish                                                 │
│                                                                             │
│  Future (as needed)                                                         │
│  ├── Phase 7 (Worker: MCP Server)                                           │
│  └── Phase 8 (Brain: Streaming Structured)                                  │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Per-Service Timeline

| Service | Phase | Week | Priority |
|---------|-------|------|----------|
| **Core** | 1: ModelRetry | Week 1 | ✅ Required |
| **Router** | 2: structured_generate | Week 1 | ✅ Required |
| **Router** | 3: Tool Registry | Week 1 | ✅ Required |
| **Router** | 4: Evals Framework | Week 1 | ✅ Required |
| **Commerce** | 5: Gardener Refactor | Week 2 | ✅ Required |
| **All** | 6: Documentation | Week 2 | ✅ Required |
| **Commerce** | 9: Matcher Refactor | Week 3 | 🟡 High |
| **Router** | 10: Logfire Integration | Week 3+ | 🟡 Medium |
| **Worker** | 7: MCP Server | Future | ⚪ Optional |
| **Brain** | 8: Streaming Structured | Future | ⚪ Optional |

---

## Definition of Done

### Core (contextcore)
- [ ] `ModelRetry` exception added
- [ ] `StructuredOutput` wrapper added
- [ ] Exported in `__init__.py`
- [ ] Unit tests passing
- [ ] Version bumped to 0.3.0

### Router (contextrouter)
- [ ] `structured_generate()` function with retry + validation
- [ ] `ToolRegistry` with docstring schema extraction
- [ ] Evals framework with Dataset/Case/Evaluator
- [ ] Unit tests for all new modules
- [ ] CONTRIBUTING.md updated with patterns
- [ ] Docs site section added

### Commerce (contextcommerce)
- [ ] Gardener nodes refactored to structured output
- [ ] `_parse_json_response()` removed from Gardener
- [ ] ModelRetry used for taxonomy validation
- [ ] No regression in classification quality (A/B eval)

### Worker (contextworker) — FUTURE
- [ ] MCP Server implemented
- [ ] Cursor can trigger harvest workflow
- [ ] Integration tests passing

### Brain (contextbrain) — FUTURE
- [ ] Streaming structured output for RAG
- [ ] gRPC streaming supports TypedDict
- [ ] Integration tests passing

### Observability (Logfire) — OPTIONAL
- [ ] `logfire_provider.py` implemented
- [ ] `get_observability_callbacks()` abstraction
- [ ] Config support for both Langfuse and Logfire
- [ ] Migration path documented
- [ ] Traces visible in Logfire dashboard

---

## Service-Specific Impact Summary

| Service | Files Changed | New Files | Effort |
|---------|---------------|-----------|--------|
| **Core** | `__init__.py` | `structured.py` | 0.5 day |
| **Router** | `cortex/evals/`, `modules/tools/`, `modules/models/` | 5+ files | 3 days |
| **Router** | `modules/observability/` | `logfire_provider.py` | 1-2 days |
| **Commerce** | `gardener/nodes.py`, `matcher/nodes.py` | 0 | 2-3 days |
| **Worker** | None | `mcp/server.py` | 2 days (future) |
| **Brain** | `streaming.py` | 1 file | 1-2 days (future) |

---

## Future Enhancements (Out of Scope for MVP)

| Enhancement | Service | Why Deferred |
|-------------|---------|--------------|
| **Streaming Structured Output** | Brain | Need gRPC streaming TypedDict support |
| **MCP Server** | Worker | Low priority, Cursor integration nice-to-have |
| **Type-safe RunContext** | Router | Big refactor, existing ContextToken works |
| **Graph State Persistence** | Router | Current LangGraph checkpointing sufficient |
| **Output Modes** | Router | Native JSON schema may not work with all providers |
| **Pydantic AI Native Integration** | All | Would require full rewrite, not incremental |

---

## References

### Pydantic AI
- [Pydantic AI Documentation](https://ai.pydantic.dev/)
- [Pydantic AI - Structured Output](https://ai.pydantic.dev/output/)
- [Pydantic AI - Tools](https://ai.pydantic.dev/tools/)
- [Pydantic AI - Evals](https://ai.pydantic.dev/evals/)
- [Pydantic AI - MCP](https://ai.pydantic.dev/mcp/overview/)
- [Pydantic AI - Durable Execution](https://ai.pydantic.dev/durable_execution/overview/)

### Observability
- [Pydantic Logfire](https://pydantic.dev/logfire) — OpenTelemetry-native observability
- [Logfire Documentation](https://logfire.pydantic.dev/docs/)
- [Logfire AI Observability](https://logfire.pydantic.dev/docs/ai-observability/)
- [Langfuse Documentation](https://langfuse.com/docs)
- [Langfuse LangChain Integration](https://langfuse.com/docs/integrations/langchain)

### Supporting Tools
- [Instructor Library](https://python.useinstructor.com/) (alternative structured output)
- [Griffe - Docstring Parsing](https://mkdocstrings.github.io/griffe/)
- [FastMCP](https://gofastmcp.com/) (for MCP Server)
- [OpenTelemetry Python](https://opentelemetry.io/docs/languages/python/)
