"""
ContextUnity — Django settings.

Long-running Django service for monitoring and managing the ContextUnity ecosystem.
"""

# ── Paths ─────────────────────────────────────────────────────────
import os
import sys
from pathlib import Path

import environ
from contextunity.core.config import get_core_config

BASE_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BASE_DIR / "src"

# Add src/ to Python path so Django can find apps (dashboard, contextunity)
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

env = environ.Env(
    DEBUG=(bool, True),
    SECRET_KEY=(str, "dev-insecure-key-change-in-production"),
    ALLOWED_HOSTS=(list, ["*"]),
    DATABASE_URL=(str, f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
    CU_BRAIN_GRPC_URL=(str, "localhost:50051"),
    CU_ROUTER_GRPC_URL=(str, "localhost:50050"),
    CU_WORKER_GRPC_URL=(str, "localhost:50052"),
    REDIS_URL=(str, ""),
    ADMIN_PORT=(int, 50056),
)
# .env is optional — defaults above work for local development.
# In local mode the CLI supervisor controls the environment — skip
# the service-level .env to prevent production config leaking.
if not os.environ.get("CU_LOCAL_MODE"):
    environ.Env.read_env(BASE_DIR / ".env", overwrite=True)

# ── Systemd-creds: inject secrets if available (production hardening) ──
from contextunity.core.config import _read_credential  # noqa: E402

_cred_secret = _read_credential("django_secret_key")
if _cred_secret:
    os.environ["SECRET_KEY"] = _cred_secret

# ── Core ──────────────────────────────────────────────────────────

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")

# ── Reverse proxy (Cloudflare Tunnel) ────────────────────────────

CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in env("CSRF_TRUSTED_ORIGINS", default="").split(",") if o.strip()
]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True

# ── Apps ──────────────────────────────────────────────────────────

INSTALLED_APPS = [
    # Jazzmin - Modern admin UI
    "jazzmin",
    # Django
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sites",
    # Third-party
    "django_htmx",
    "django_tables2",
    "django_filters",
    # Project apps
    "contextunity.view",
    "contextunity.view.dashboard",
]

SITE_ID = 1

# ── Middleware ────────────────────────────────────────────────────

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
]

ROOT_URLCONF = "config.urls"

# ── Templates ────────────────────────────────────────────────────

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "src" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# ── Database ──────────────────────────────────────────────────────
# contextunity.view shares Brain's PostgreSQL database (read-only for observability).
# Priority: BRAIN_DATABASE_URL → DATABASE_URL → SQLite fallback.
# In local mode: 'default' = View's own SQLite, 'brain' = Brain's SQLite.
# In production:  'default' = shared PG, 'brain' aliases to the same PG.

_core_config = get_core_config()
_local_mode = _core_config.local_mode
if _local_mode:
    _view_db_path = Path("~/.contextunity/view_local.sqlite3").expanduser()
    _view_db_path.parent.mkdir(parents=True, exist_ok=True)
    _brain_db_path = Path("~/.contextunity/brain_local.sqlite3").expanduser()
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": _view_db_path,
        },
        "brain": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": _brain_db_path,
        },
    }
else:
    _db_url = env("BRAIN_DATABASE_URL", default="") or env("DATABASE_URL")
    _db_config = env.db_url_config(_db_url)
    _brain_options = {
        **_db_config.get("OPTIONS", {}),
        "options": "-c search_path=brain,public",
    }
    DATABASES = {
        "default": _db_config,
        "brain": {**_db_config, "OPTIONS": _brain_options},
    }

# ── Sessions ─────────────────────────────────────────────────────
# View shares Brain's PostgreSQL (read-only for observability).
# django_session table may not exist → use signed-cookie sessions.
SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
SESSION_COOKIE_AGE = 604800  # 7 days

# ── Internationalization ─────────────────────────────────────────

LANGUAGE_CODE = "uk"
TIME_ZONE = "Europe/Kyiv"
USE_I18N = True
USE_TZ = True
LOCALE_PATHS = [
    BASE_DIR.parent.parent / "extensions" / "commerce" / "locale",
    BASE_DIR.parent.parent / "extensions" / "django-grid" / "locale",
]

# ── Static files ─────────────────────────────────────────────────

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
_static_src = BASE_DIR / "src" / "static"
STATICFILES_DIRS = [_static_src] if _static_src.is_dir() else []

# ── Media files ──────────────────────────────────────────────────

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# ── Jazzmin Admin Theme ───────────────────────────────────────────

JAZZMIN_SETTINGS = {
    "site_title": "ContextUnity Admin",
    "site_header": "ContextUnity",
    "site_brand": "ContextUnity",
    "site_logo": None,
    "login_logo": None,
    "login_logo_dark": None,
    "site_logo_classes": "img-circle",
    "site_icon": None,
    "welcome_sign": "Welcome to ContextUnity Admin",
    "copyright": "ContextUnity",
    "search_model": ["contextview.Agent"],
    "user_avatar": None,
    "topmenu_links": [
        {"name": "Dashboard", "url": "dashboard:index", "permissions": ["auth.view_user"]},
    ],
    "usermenu_links": [
        {"name": "Dashboard", "url": "dashboard:index"},
    ],
    "show_sidebar": True,
    "navigation_expanded": True,
    "hide_apps": [],
    "hide_models": [],
    "order_with_respect_to": ["contextview"],
    "custom_links": {
        "contextview": [
            {
                "name": "Dashboard",
                "url": "dashboard:index",
                "icon": "fas fa-chart-line",
                "permissions": ["auth.view_user"],
            }
        ]
    },
    "icons": {
        "contextview.Agent": "fas fa-robot",
    },
    "default_icon_parents": "fas fa-circle",
    "default_icon_children": "fas fa-circle",
    "related_modal_active": False,
    "custom_css": None,
    "custom_js": None,
    "use_google_fonts_cdn": True,
    "show_ui_builder": False,
    "changeform_format": "horizontal_tabs",
    "changeform_format_overrides": {
        "contextview.agent": "collapsible",
    },
}

JAZZMIN_UI_TWEAKS = {
    "navbar_small_text": False,
    "footer_small_text": False,
    "body_small_text": False,
    "brand_small_text": False,
    "brand_colour": "navbar-primary",
    "accent": "accent-primary",
    "navbar": "navbar-dark",
    "no_navbar_border": False,
    "navbar_fixed": False,
    "layout_boxed": False,
    "footer_fixed": False,
    "sidebar_fixed": False,
    "sidebar": "sidebar-dark-primary",
    "sidebar_nav_small_text": False,
    "sidebar_disable_expand": False,
    "sidebar_nav_child_indent": False,
    "sidebar_nav_compact_style": False,
    "sidebar_nav_legacy_style": False,
    "sidebar_nav_flat_style": False,
    "theme": "default",
    "dark_mode_theme": None,
    "button_classes": {
        "primary": "btn-primary",
        "secondary": "btn-secondary",
        "info": "btn-info",
        "warning": "btn-warning",
        "danger": "btn-danger",
        "success": "btn-success",
    },
}

# ── ContextUnity Service URLs (single source; do not use os.getenv elsewhere) ──

CU_BRAIN_GRPC_URL = env("CU_BRAIN_GRPC_URL", default="localhost:50051")
CU_ROUTER_GRPC_URL = env("CU_ROUTER_GRPC_URL", default="localhost:50050")
CU_WORKER_GRPC_URL = env("CU_WORKER_GRPC_URL", default="localhost:50052")

_core_config = get_core_config()
REDIS_URL = _core_config.redis.url  # Empty when redis.enabled=False (enforced by model)
ADMIN_PORT = env("ADMIN_PORT")

# ── Service Discovery Settings ────────────────────────────────────

SERVICE_DISCOVERY_PREFIX = env("SERVICE_DISCOVERY_PREFIX", default="contextunity:services")
SERVICE_DISCOVERY_TTL = env.int("SERVICE_DISCOVERY_TTL", default=30)


def _parse_static_configs(raw: str) -> dict[str, str]:
    """Parse 'name=endpoint,name2=endpoint2' format from env."""
    configs: dict[str, str] = {}
    for pair in raw.split(","):
        pair = pair.strip()
        if "=" in pair:
            name, endpoint = pair.split("=", 1)
            configs[name.strip()] = endpoint.strip()
    return configs


def _discover_or_fallback(
    service_type: str,
    static_env_key: str,
    fallback_url: str,
) -> dict[str, str]:
    """Discover service instances: static config → Redis discovery → single fallback."""
    # 1. Static config from env (highest priority)
    raw = env(static_env_key, default="")
    if raw:
        return _parse_static_configs(raw)

    # 2. Redis auto-discovery via contextunity.core
    try:
        from contextunity.core import discover_endpoints

        discovered = discover_endpoints(service_type, redis_url=REDIS_URL)
        if discovered:
            return discovered
    except Exception:
        pass

    # 3. Fallback to single URL
    return {"default": fallback_url}


# ── Multi-Service Configuration ───────────────────────────────────
# Static: BRAIN_CONFIGS="shared=localhost:50051,project_a=localhost:50053"
# Auto-discovery: services register in Redis, View discovers them.
# Fallback: single CONTEXT_*_URL from env.

BRAIN_CONFIGS = _discover_or_fallback("brain", "BRAIN_CONFIGS", CU_BRAIN_GRPC_URL)
ROUTER_CONFIGS = _discover_or_fallback("router", "ROUTER_CONFIGS", CU_ROUTER_GRPC_URL)
WORKER_CONFIGS = _discover_or_fallback("worker", "WORKER_CONFIGS", CU_WORKER_GRPC_URL)
