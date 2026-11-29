"""Prompt templates for platform tools.

Preferred imports:
- `contextunity.router.cortex.compiler.platform_tools.prompts.intent`
- `contextunity.router.cortex.compiler.platform_tools.prompts.no_results`
- `contextunity.router.cortex.compiler.platform_tools.prompts.identity`
"""

from __future__ import annotations

from .identity import IDENTITY_PROMPT, IDENTITY_RESPONSE
from .intent import INTENT_DETECTION_PROMPT
from .no_results import NO_RESULTS_PROMPT, NO_RESULTS_RESPONSE

__all__ = [
    "INTENT_DETECTION_PROMPT",
    "IDENTITY_RESPONSE",
    "IDENTITY_PROMPT",
    "NO_RESULTS_PROMPT",
    "NO_RESULTS_RESPONSE",
]
