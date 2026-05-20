# ContextRouter Operations & Extensibility Runbook

This guide covers operational commands for the ContextRouter service, as well as the step-by-step procedure for adding new LLM providers.

## Service Management

### Running the API Gateway Server
```bash
cd services/router
uv run contextrouter serve --host 0.0.0.0 --port 8000
```

### Running Service Tests
```bash
cd services/router
uv run --package contextunity-router pytest
```

### Running Architecture Compliance Audits
Verify that no graph node instantiates LLM models directly:
```bash
cd services/router
uv run pytest tests/ -k "architecture"
```

---

## Golden Path: Adding a New LLM Provider

To integrate a new LLM provider backend into the Router registry, perform the following steps:

### 1. Implement the Model Class
Create a new provider module: `modules/models/llm/newprovider.py`. The class must subclass `BaseModel` / `BaseLLM` and implement `_generate()` and `_stream()` methods:
```python
from ..base import BaseLLM
from ..types import ModelResponse, ModelStreamChunk

class NewProviderLLM(BaseLLM):
    def __init__(self, name: str, **kwargs):
        super().__init__(provider="newprovider", model_name=name)
        # Disable provider-level SDK retries. BaseLLM handles retries natively.
        self.client = SDKClient(max_retries=0)

    async def _generate(self, request, **kwargs) -> ModelResponse:
        try:
            res = await self.client.complete(...)
            return ModelResponse(text=res.text, usage=...)
        except Exception as e:
            # Map native SDK errors to unified Router exceptions
            self._raise_unified_error(e)

    async def _stream(self, request, **kwargs):
        async for chunk in self.client.complete_stream(...):
            yield ModelStreamChunk(text=chunk.text)
```

### 2. Map Unified Exceptions
Inside `_raise_unified_error`, catch and translate errors to standard registry faults:
* `ModelRateLimitError` — Rate limits reached (triggers retry and backoff).
* `ModelQuotaExhaustedError` — Billing or quota exceeded (triggers immediate fallback, no retry).
* `ModelBudgetExceededError` — Exceeded the maximum budget requested (triggers immediate hard-stop).
* `ModelTimeoutError` — Network timeout.

### 3. Register the Provider Pattern
Add the matching pattern key to `BUILTIN_LLMS` inside `modules/models/registry.py`:
```python
BUILTIN_LLMS: dict[str, str] = {
    # Existing providers...
    "newprovider/*": "contextrouter.modules.models.llm.newprovider.NewProviderLLM",
}
```

### 4. Wire Section Configurations
Add target configuration parameters (e.g. API keys, base URLs) to the Pydantic configurations under `core/config/sections/`.

### 5. Validate the Implementation
Write and run unit tests mimicking rate limits, quota issues, and successful completion:
```bash
uv run pytest tests/unit/test_newprovider_llm.py
```
