"""
Harvester configuration loader.

Loads supplier configs from TOML files, compatible with original harvester format.
"""

import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Any

from harvester.schemas import BrandsMapping
from pydantic import BaseModel, Field  # pyright: ignore[reportMissingImports]


class SourceConfig(BaseModel):
    """Configuration for a single data source within a supplier.

    Core fields are defined explicitly. Additional fields (for auth,
    scraping, IMAP filters, etc.) are passed through via extra='allow'
    and forwarded to the fetcher/transformer as config.
    """

    model_config = {"extra": "allow"}

    id: str
    type: str = "http"  # http, http_basic_auth, api_key, form_login, cookie_session, imap
    url: str = ""
    format: str = "xlsx"
    brands: list[str] = Field(default_factory=list)
    currency: str = "UAH"
    category_whitelist: dict[str, list[str]] = Field(default_factory=dict)
    category_blacklist: dict[str, list[str]] = Field(default_factory=dict)
    cleanup_files: bool = False  # If True, delete file after transform


class SupplierConfig(BaseModel):
    """Configuration for a supplier/dealer."""

    name: str
    dealer_code: str
    sources: list[SourceConfig] = Field(default_factory=list)


class HarvesterSettings(BaseModel):
    """Global harvester settings."""

    import_dir: str = "import"
    processed_dir: str = "import/processed_payload"
    max_file_size_mb: int = 50
    download_timeout_seconds: int = 30
    cleanup_files: bool = False


def find_config_dir() -> Path:
    """Find the harvester config directory.

    Looks in these locations in order:
    1. HARVESTER_CONFIG_DIR environment variable
    2. projects/<project>/harvester/config (project-specific location)
    3. cu.commerce/config/harvester (for generic installs)
    """
    from django.conf import settings

    # 1. Environment variable (from settings)
    if env_dir := getattr(settings, "HARVESTER_CONFIG_DIR", None):
        p = Path(env_dir)
        if p.exists():
            return p

    # 2. Project harvester config from env (project-agnostic)
    # Set PROJECTS_ROOT (or CU_PROJECTS_ROOT) and optionally HARVESTER_PROJECT (default: default)
    projects_root = getattr(settings, "PROJECTS_ROOT", None) or getattr(settings, "CU_PROJECTS_ROOT", None)
    harvester_project = getattr(settings, "HARVESTER_PROJECT", "default")
    if projects_root:
        project_config = Path(projects_root) / harvester_project / "harvester" / "config"
        if project_config.exists():
            return project_config

    # 3. Commerce config
    commerce_config = Path(__file__).resolve().parents[2] / "config" / "harvester"
    if commerce_config.exists():
        return commerce_config

    raise FileNotFoundError(
        "Harvester config directory not found. "
        "Set HARVESTER_CONFIG_DIR or PROJECTS_ROOT (and optionally HARVESTER_PROJECT) to point to a project with harvester/config/."
    )


@lru_cache(maxsize=1)
def load_settings(config_dir: Path | None = None) -> HarvesterSettings:
    """Load global harvester settings."""
    if config_dir is None:
        config_dir = find_config_dir()

    settings_file = config_dir / "settings.toml"
    if not settings_file.exists():
        return HarvesterSettings()

    with open(settings_file, "rb") as f:
        data = tomllib.load(f)

    return HarvesterSettings(
        import_dir=data.get("paths", {}).get("import_dir", "import"),
        processed_dir=data.get("paths", {}).get("processed_dir", "import/processed_payload"),
        max_file_size_mb=data.get("fetching", {}).get("max_file_size_mb", 50),
        download_timeout_seconds=data.get("fetching", {}).get("download_timeout_seconds", 30),
        cleanup_files=data.get("fetching", {}).get("cleanup_files", False),
    )


def load_supplier_config(supplier_code: str, config_dir: Path | None = None) -> SupplierConfig:
    """Load configuration for a specific supplier."""
    if config_dir is None:
        config_dir = find_config_dir()

    supplier_file = config_dir / "suppliers" / f"{supplier_code}.toml"
    if not supplier_file.exists():
        raise FileNotFoundError(f"Supplier config not found: {supplier_file}")

    with open(supplier_file, "rb") as f:
        data = tomllib.load(f)

    supplier_data = data.get("supplier", {})
    sources = []

    for src in supplier_data.get("sources", []):
        # Pass entire source dict to SourceConfig — extra fields (auth params,
        # IMAP filters, etc.) are preserved via model_config extra='allow'
        source_data = {
            "id": src.get("id", "default"),
            "type": src.get("type", "http"),
            "url": src.get("url", ""),
            "format": src.get("format", "xlsx"),
            "brands": src.get("brands", []),
            "currency": src.get("currency", "UAH"),
            "category_whitelist": src.get("category_whitelist", {}),
            "category_blacklist": src.get("category_blacklist", {}),
            "cleanup_files": src.get("cleanup_files", False),
        }
        # Merge any additional fields (auth, IMAP, scraper config)
        for key, val in src.items():
            if key not in source_data:
                source_data[key] = val
        sources.append(SourceConfig(**source_data))

    return SupplierConfig(
        name=supplier_data.get("name", supplier_code),
        dealer_code=supplier_data.get("dealer_code", supplier_code),
        sources=sources,
    )


def load_all_suppliers(config_dir: Path | None = None) -> dict[str, SupplierConfig]:
    """Load all supplier configurations."""
    if config_dir is None:
        config_dir = find_config_dir()

    suppliers_dir = config_dir / "suppliers"
    if not suppliers_dir.exists():
        return {}

    suppliers = {}
    for toml_file in suppliers_dir.glob("*.toml"):
        supplier_code = toml_file.stem
        try:
            suppliers[supplier_code] = load_supplier_config(supplier_code, config_dir)
        except Exception as e:
            print(f"Warning: Failed to load {supplier_code}: {e}")

    return suppliers


def load_brands_config(config_dir: Path | None = None) -> BrandsMapping | dict[str, Any]:
    """Load brand-country mappings."""
    if config_dir is None:
        config_dir = find_config_dir()

    brands_file = config_dir / "brands.toml"
    if not brands_file.exists():
        return {}

    with open(brands_file, "rb") as f:
        return tomllib.load(f)
