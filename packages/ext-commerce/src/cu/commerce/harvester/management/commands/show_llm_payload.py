from asgiref.sync import async_to_sync
from cu.router.cortex.graphs.commerce.gardener.normalizer import prepare_llm_payload
from django.core.management.base import BaseCommand

from cu.commerce.mcp.tools.gardener_helpers import get_dealer_examples, get_dealer_products
from cu.commerce.mcp.tools.products.export import register


class FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self, tags):
        def decorator(func):
            self.tools[func.__name__] = func
            return func

        return decorator


class Command(BaseCommand):
    def handle(self, *args, **options):
        mcp = FakeMCP()
        register(mcp)
        tax_func = mcp.tools["export_taxonomies"]
        taxonomy = async_to_sync(tax_func)()

        products = get_dealer_products("Tramp", True, 2)
        examples = get_dealer_examples("Tramp", 2)

        system_prompt, user_message = prepare_llm_payload(products, taxonomy, examples, [], "Operator hint test")
        print("======== SYSTEM PROMPT ========\n")
        print(system_prompt)
        print("\n\n======== USER MESSAGE ========\n")
        print(user_message)
