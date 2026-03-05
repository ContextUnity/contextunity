import asyncio
from contextrouter.core.plugins import get_plugin_context

async def test():
    ctx = get_plugin_context()
    # Actually wait, `registry.create_llm` uses `_get_api_key_for_tenant`
    from contextrouter.modules.models.registry import _get_api_key_for_tenant
    from contextrouter.core.config import get_config
    key = await _get_api_key_for_tenant("traverse", "gardener_model", provider="openai", config=get_config())
    print("Shield Key:", key)

asyncio.run(test())
