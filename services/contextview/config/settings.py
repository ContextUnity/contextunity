"""
ContextUnity — Django settings.

Postiйно запущений Django проект для моніторингу та управління ContextUnity екосистемою.
"""

import os
from pathlib import Path

import environ

# ── Paths ─────────────────────────────────────────────────────────

BASE_DIR = Path(__file__).resolve().parent.parent
# SRC_DIR = BASE_DIR / "src"  # Using src/ subdirectory

env = environ.Env(
    DEBUG=(bool, True),
    SECRET_KEY=(str, "dev-insecure-key-change-in-production"),
    ALLOWED_HOSTS=(list, ["*"]),
    DATABASE_URL=(str, "postgres://contextunity:contextunity@localhost:5432/contextunity"),
    CONTEXT_BRAIN_URL=(str, "localhost:50051"),
    CONTEXT_ROUTER_URL=(str, "localhost:50051"),
    CONTEXT_WORKER_URL=(str, "localhost:50051"),
)
environ.Env.read_env(BASE_DIR / ".env")

# ── Core ──────────────────────────────────────────────────────────

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")

# ── Reverse proxy (Cloudflare Tunnel) ────────────────────────────

CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in env("CSRF_TRUSTED_ORIGINS", default="").split(",")
    if o.strip()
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
    "src.contextunity",
    "src.dashboard",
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

DATABASES = {
    "default": env.db(),
}

# ── Internationalization ─────────────────────────────────────────

LANGUAGE_CODE = "uk"
TIME_ZONE = "Europe/Kyiv"
USE_I18N = True
USE_TZ = True

# ── Static files ─────────────────────────────────────────────────

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "src" / "static"]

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
    "search_model": ["src.contextunity.Agent", "src.contextunity.AgentExecution"],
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
    "order_with_respect_to": ["src.contextunity", "src.dashboard"],
    "custom_links": {
        "src.contextunity": [
            {
                "name": "Dashboard",
                "url": "dashboard:index",
                "icon": "fas fa-chart-line",
                "permissions": ["auth.view_user"],
            }
        ]
    },
    "icons": {
        "src.contextunity.Agent": "fas fa-robot",
        "src.contextunity.AgentExecution": "fas fa-play-circle",
        "src.contextunity.AgentEvent": "fas fa-list",
        "src.contextunity.MemoryEvent": "fas fa-brain",
        "src.contextunity.Trace": "fas fa-project-diagram",
        "src.contextunity.ServiceHealth": "fas fa-heartbeat",
        "src.contextunity.MemoryStats": "fas fa-chart-bar",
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
        "src.contextunity.agent": "collapsible",
        "src.contextunity.agentexecution": "collapsible",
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
        "success": "btn-success"
    },
}

# ── ContextUnity Service URLs ────────────────────────────────────

CONTEXT_BRAIN_URL = env("CONTEXT_BRAIN_URL")
CONTEXT_ROUTER_URL = env("CONTEXT_ROUTER_URL")
CONTEXT_WORKER_URL = env("CONTEXT_WORKER_URL")
