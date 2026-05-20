"""Brain trace callback handler — collects LLM step spans for Brain storage."""

from langchain_core.callbacks import AsyncCallbackHandler


class BrainTraceCallbackHandler(AsyncCallbackHandler):
    """Langchain callback that collects LLM step spans for Brain trace storage."""

    def __init__(self):
        """Initialize empty step and span accumulators."""
        super().__init__()
        self.steps = []
        self._spans = {}

    # Implement callbacks...
