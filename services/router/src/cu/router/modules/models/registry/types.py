"""Types and built-in mappings for the registry."""

from __future__ import annotations

from typing import Literal

# Model selection strategies:
# - fallback: sequentially try candidates in order until one succeeds.
# - parallel: run candidates concurrently and return the first success (generate-only).
# - cost-priority: sequential fallback where you order candidates cheapest → most expensive.
ModelSelectionStrategy = Literal["fallback", "parallel", "cost-priority"]

# Built-in model mappings
BUILTIN_LLMS: dict[str, str] = {
    "vertex/*": "cu.router.modules.models.llm.vertex.VertexLLM",
    "openai/*": "cu.router.modules.models.llm.openai.OpenAILLM",
    "openrouter/*": "cu.router.modules.models.llm.openrouter.OpenRouterLLM",
    "local/*": "cu.router.modules.models.llm.local_openai.LocalOllamaLLM",
    "local-vllm/*": "cu.router.modules.models.llm.local_openai.LocalVllmLLM",
    # Anthropic is provider-wildcarded like OpenAI/OpenRouter: any model name becomes `model_name`.
    "anthropic/*": "cu.router.modules.models.llm.anthropic.AnthropicLLM",
    "groq/*": "cu.router.modules.models.llm.groq.GroqLLM",
    # Inception Labs: Mercury-2 diffusion LLM (OpenAI-compatible)
    "inception/*": "cu.router.modules.models.llm.inception.InceptionLLM",
    "runpod/*": "cu.router.modules.models.llm.runpod.RunPodLLM",
    "hf-hub/*": "cu.router.modules.models.llm.hf_hub.HuggingFaceHubLLM",
    # HuggingFace transformers: allow `hf/<model_id>`.
    "hf/*": "cu.router.modules.models.llm.huggingface.HuggingFaceLLM",
    # Perplexity Sonar: built-in search LLM
    "perplexity/*": "cu.router.modules.models.llm.perplexity.PerplexityLLM",
    # Recursive Language Models: wraps any LLM with REPL-based recursive context processing
    # for handling massive contexts (50k+ items). Uses `rlm/<base_model>` format.
    # Example: "rlm/gpt-5-mini" for GPT-5-mini with recursive capabilities.
    "rlm/*": "cu.router.modules.models.llm.rlm.RLMLLM",
}

BUILTIN_EMBEDDINGS: dict[str, str] = {
    "vertex/text-embedding": ("cu.router.modules.models.embeddings.vertex.VertexEmbeddings"),
    "hf/sentence-transformers": (
        "cu.router.modules.models.embeddings.huggingface.HuggingFaceEmbeddings"
    ),
}
