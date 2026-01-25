import os
import tomli
from ....src.harvester.adapters.horoshop import HoroshopClient

PLUGIN_DIR = os.path.dirname(__file__)
CONFIG_PATH = os.path.join(PLUGIN_DIR, "config.toml")

def load_config():
    """Load TOML configuration."""
    if not os.path.exists(CONFIG_PATH):
        return {}
    with open(CONFIG_PATH, "rb") as f:
        return tomli.load(f)

def get_adapter():
    """Factory to create configured Harvester Adapter."""
    config = load_config()
    horoshop_conf = config.get("horoshop", {})
    
    domain = horoshop_conf.get("domain")
    login = os.getenv(horoshop_conf.get("login_env", "HOROSHOP_LOGIN"))
    password = os.getenv(horoshop_conf.get("password_env", "HOROSHOP_PASSWORD"))
    
    if domain and login:
        return HoroshopClient(domain=domain, login=login, password=password)
    return None
