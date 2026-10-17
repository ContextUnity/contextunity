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
    "vertex/*": "contextunity.router.modules.models.llm.vertex.VertexLLM",
    "openai/*": "contextunity.router.modules.models.llm.openai.OpenAILLM",
    "openrouter/*": "contextunity.router.modules.models.llm.openrouter.OpenRouterLLM",
    "local/*": "contextunity.router.modules.models.llm.local_openai.LocalOllamaLLM",
    "local-vllm/*": "contextunity.router.modules.models.llm.local_openai.LocalVllmLLM",
    # Anthropic is provider-wildcarded like OpenAI/OpenRouter: any model name becomes `model_name`.
    "anthropic/*": "contextunity.router.modules.models.llm.anthropic.AnthropicLLM",
    "groq/*": "contextunity.router.modules.models.llm.groq.GroqLLM",
    # Inception Labs: Mercury-2 diffusion LLM (OpenAI-compatible)
    "inception/*": "contextunity.router.modules.models.llm.inception.InceptionLLM",
    "runpod/*": "contextunity.router.modules.models.llm.runpod.RunPodLLM",
    "hf-hub/*": "contextunity.router.modules.models.llm.hf_hub.HuggingFaceHubLLM",
    # HuggingFace transformers: allow `hf/<model_id>`.
    "hf/*": "contextunity.router.modules.models.llm.huggingface.HuggingFaceLLM",
    # Perplexity Sonar: built-in search LLM
    "perplexity/*": "contextunity.router.modules.models.llm.perplexity.PerplexityLLM",
    "typesafe/*": "contextunity.router.modules.models.llm.jevai.JevAILLM",
    # Recursive Language Models: wraps any LLM with REPL-based recursive context processing
    # for handling massive contexts (50k+ items). Uses `rlm/<base_model>` format.
    # Example: "rlm/gpt-5.6-luna" for Luna with recursive capabilities.
    "rlm/*": "contextunity.router.modules.models.llm.rlm.RLMLLM",
}

# Built-in LangChain chat factories stay lazy so ordinary BaseLLM callers do
# not import optional provider integrations. Agent nodes resolve these through
# ModelRegistry.create_chat_model().
BUILTIN_CHAT_MODELS: dict[str, str] = {
    "anthropic/*": "contextunity.router.modules.models.registry.chat_factories:create_anthropic_chat_model",
    "openai/*": "contextunity.router.modules.models.registry.chat_factories:create_openai_chat_model",
    "vertex/*": "contextunity.router.modules.models.registry.chat_factories:create_vertex_chat_model",
}

BUILTIN_EMBEDDINGS: dict[str, str] = {
    "vertex/text-embedding": (
        "contextunity.router.modules.models.embeddings.vertex.VertexEmbeddings"
    ),
    "hf/sentence-transformers": (
        "contextunity.router.modules.models.embeddings.huggingface.HuggingFaceEmbeddings"
    ),
}

# Native decision providers use classifier keys that do not collide with
# text-generation model keys such as ``typesafe/<model>`` or ``openai/<model>``.
BUILTIN_CLASSIFIERS: dict[str, str] = {
    "jev/classifier": "contextunity.router.modules.models.classifier.jev.JevClassifier",
    "openai/decisions": (
        "contextunity.router.modules.models.classifier.openai.OpenAIDecisionClassifier"
    ),
    "subq/classifier": "contextunity.router.modules.models.classifier.subq.SubQClassifier",
}
