from typing import Dict, Any


class A2UIRenderer:
    """
    Agent-to-UI Renderer.
    Converts structured agent events (Observation, Thought, Proposal) into HTML components.
    """

    @staticmethod
    def render_thought(agent_name: str, content: str) -> str:
        """Render a thought bubble."""
        # Ideally uses a template, but inline for now to avoid dependency hell
        return f"""
        <div class="bg-gray-800 p-3 rounded-lg text-sm border-l-2 border-yellow-500 mb-2 fade-in">
            <p class="text-xs text-yellow-500 font-bold mb-1">{agent_name} (Thinking)</p>
            <p class="text-gray-300">{content}</p>
        </div>
        """

    @staticmethod
    def render_proposal(patch_data: Dict[str, Any]) -> str:
        """Render a product patch proposal card."""
        sku = patch_data.get("sku", "Unknown")
        changes = patch_data.get("changes", {})

        change_list = "".join([f"<li>{k}: {v}</li>" for k, v in changes.items()])

        return f"""
        <div class="bg-blue-900/40 p-4 rounded-lg border border-blue-500/50 mb-3 shadow-lg">
            <div class="flex justify-between items-start mb-2">
                <h3 class="text-blue-400 font-bold">Proposed Patch for {sku}</h3>
                <span class="bg-blue-600 text-xs px-2 py-1 rounded text-white">Review</span>
            </div>
            <ul class="text-sm text-gray-300 mb-3 list-disc pl-4">
                {change_list}
            </ul>
            <div class="flex gap-2">
                <button class="bg-green-600 hover:bg-green-500 text-white px-3 py-1 rounded text-xs transition">
                    Approve
                </button>
                <button class="bg-red-600 hover:bg-red-500 text-white px-3 py-1 rounded text-xs transition">
                    Reject
                </button>
            </div>
        </div>
        """

    @staticmethod
    def render_error(agent_name: str, error_msg: str) -> str:
        return f"""
        <div class="bg-red-900/30 p-2 rounded border border-red-600/50 text-red-200 text-sm">
            <strong>{agent_name} Error:</strong> {error_msg}
        </div>
        """
