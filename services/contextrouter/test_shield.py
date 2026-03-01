import os
from contextrouter.core import get_core_config
from contextrouter.service.shield_client import shield_get_secret

os.environ["CONTEXTSHIELD_GRPC_HOST"] = "localhost:50054"
# Ensure the right project path for contextrouter config
os.environ["CONTEXTROUTER_CORE_CONFIG_PATH"] = "/home/oleksii/Projects/contextunity/services/contextrouter/pyproject.toml"

val = shield_get_secret("med2lik/api_keys/inception", tenant_id="med2lik", shield_url="localhost:50054")
print(f"SECRET IS: {repr(val)}")
