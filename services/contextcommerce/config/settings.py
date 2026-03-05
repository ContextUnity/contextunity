import os
from pathlib import Path

import environ
from oscar.defaults import *  # noqa: F403

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, []),
)

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Read .env file
# Use static method to ensure variables are loaded into os.environ
env_file = BASE_DIR / ".env"
if env_file.exists():
    environ.Env.read_env(str(env_file))
else:
    import warnings

    warnings.warn(f".env file not found at {env_file}. Using environment variables or defaults.")

SECRET_KEY = env("SECRET_KEY")
DEBUG = env.bool("DEBUG", default=False)
# SECURITY: Never use ["*"] in production - vulnerable to Host Header Injection
# Set ALLOWED_HOSTS env var with comma-separated list of valid hosts
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

# Application definition
INSTALLED_APPS = [
    # Core (must be before jazzmin to override template for hotfixes)
    "src.core.apps.CoreConfig",
    # Jazzmin - Modern admin UI with tabs (MUST be before django.contrib.admin)
    "jazzmin",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sites",
    "django.contrib.flatpages",
    # Rich text editor (CKEditor 5 - secure version)
    "django_ckeditor_5",
    # Wagtail
    "wagtail.contrib.forms",
    "wagtail.contrib.redirects",
    "wagtail.contrib.settings",  # For LanguageSettings
    "wagtail.embeds",
    "wagtail.sites",
    "wagtail.users",
    "wagtail.snippets",
    "wagtail.documents",
    "wagtail.images",
    "wagtail.search",
    "wagtail.admin",
    "wagtail_localize",  # Advanced translation with machine translation
    "wagtail_localize.locales",  # Locale management (replaces wagtail.locales)
    "wagtail",
    "modelcluster",
    "taggit",
    # Oscar Core
    "oscar.config.Shop",
    "oscar.apps.analytics.apps.AnalyticsConfig",
    "oscar.apps.checkout.apps.CheckoutConfig",
    "oscar.apps.address.apps.AddressConfig",
    "oscar.apps.shipping.apps.ShippingConfig",
    "src.catalogue.apps.CatalogueConfig",  # Forked
    "oscar.apps.catalogue.reviews.apps.CatalogueReviewsConfig",
    "oscar.apps.communication.apps.CommunicationConfig",
    "oscar.apps.partner.apps.PartnerConfig",
    "oscar.apps.basket.apps.BasketConfig",
    "oscar.apps.payment.apps.PaymentConfig",
    "oscar.apps.offer.apps.OfferConfig",
    "oscar.apps.order.apps.OrderConfig",
    "oscar.apps.customer.apps.CustomerConfig",
    # "oscar.apps.search.apps.SearchConfig",  # Replaced with PostgreSQL FTS
    "src.search.apps.SearchConfig",
    "oscar.apps.voucher.apps.VoucherConfig",
    "oscar.apps.wishlists.apps.WishlistsConfig",
    "oscar.apps.dashboard.apps.DashboardConfig",
    "oscar.apps.dashboard.reports.apps.ReportsDashboardConfig",
    "oscar.apps.dashboard.users.apps.UsersDashboardConfig",
    "oscar.apps.dashboard.orders.apps.OrdersDashboardConfig",
    "oscar.apps.dashboard.catalogue.apps.CatalogueDashboardConfig",
    "oscar.apps.dashboard.offers.apps.OffersDashboardConfig",
    "oscar.apps.dashboard.partners.apps.PartnersDashboardConfig",
    "oscar.apps.dashboard.pages.apps.PagesDashboardConfig",
    "oscar.apps.dashboard.ranges.apps.RangesDashboardConfig",
    "oscar.apps.dashboard.reviews.apps.ReviewsDashboardConfig",
    "oscar.apps.dashboard.vouchers.apps.VouchersDashboardConfig",
    "oscar.apps.dashboard.communications.apps.CommunicationsDashboardConfig",
    "oscar.apps.dashboard.shipping.apps.ShippingDashboardConfig",
    # Oscar Dependencies
    "widget_tweaks",
    "haystack",
    "treebeard",
    "django_tables2",
    "sorl.thumbnail",  # Oscar image thumbnails
    # Third-party
    "django_htmx",
    "django_ai_core",  # AI Core for wagtail-ai
    "wagtail_ai",  # AI content generation for Wagtail
    "huey.contrib.djhuey",  # Background task queue (Redis)
    "src.tasks.TasksConfig",  # Background tasks (image sync, brain sync, matcher)
    "src.harvester",  # Staging app
    "src.pim.apps.PimConfig",  # PIM — Product Information Management
    "src.wiki",  # Wiki: Brands, Technologies, Content
    "src.api",  # API endpoints (AI Enrich, GraphQL)
]

SITE_ID = 1

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",  # i18n support
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "oscar.apps.basket.middleware.BasketMiddleware",
    "django.contrib.flatpages.middleware.FlatpageFallbackMiddleware",
    "wagtail.contrib.redirects.middleware.RedirectMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "src.core.middleware.ContextUnitMiddleware",
    "src.core.middleware.AdminLanguageMiddleware",  # Admin language from settings
    "src.catalogue.middleware.ProductURLRedirectMiddleware",  # 301 for old product URLs
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [os.path.join(BASE_DIR, "templates")],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "oscar.apps.search.context_processors.search_form",
                "oscar.apps.checkout.context_processors.checkout",
                # 'oscar.apps.communication.context_processors.communication',  # Модуль не існує в цій версії oscar
                "oscar.core.context_processors.metadata",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": env.db("DATABASE_URL", default="postgres://user:pass@localhost:5432/context_commerce"),
}

# Note: Tests require PostgreSQL since migrations use PG-specific SQL
# Set DATABASE_URL to point to a test database

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Default language - Ukrainian (primary market)
LANGUAGE_CODE = "uk"
TIME_ZONE = "Europe/Kyiv"
USE_I18N = True
USE_L10N = True
USE_TZ = True

# Available languages (European, without Russian)
# Ukrainian MUST be first as primary language
LANGUAGES = [
    ("uk", "Українська"),
    ("en", "English"),
    ("de", "Deutsch"),
    ("fr", "Français"),
    ("es", "Español"),
    ("pl", "Polski"),
    ("it", "Italiano"),
    ("pt", "Português"),
    ("nl", "Nederlands"),
    ("cs", "Čeština"),
    ("sk", "Slovenčina"),
    ("hu", "Magyar"),
    ("ro", "Română"),
    ("bg", "Български"),
    ("el", "Ελληνικά"),
    ("sv", "Svenska"),
    ("da", "Dansk"),
    ("fi", "Suomi"),
    ("no", "Norsk"),
]

# Locale paths for translation files
LOCALE_PATHS = [
    BASE_DIR / "locale",
]

STATIC_URL = "static/"
STATICFILES_DIRS = [
    BASE_DIR / "src" / "core" / "static",  # Core static files (translations widget)
]

# Media files (user uploads, product images)
# Override MEDIA_ROOT in project .env to store media in project directory
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(os.environ.get("MEDIA_ROOT", BASE_DIR / "media"))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Wagtail Configuration
WAGTAIL_SITE_NAME = "ContextCommerce"
WAGTAILADMIN_BASE_URL = "http://localhost:8000"

# Wagtail i18n - native translation support
WAGTAIL_I18N_ENABLED = True
WAGTAIL_CONTENT_LANGUAGES = LANGUAGES  # Use same as Django LANGUAGES

# Oscar Configuration - Search (PostgreSQL Full-Text Search)
# Replaced Haystack/Whoosh with native PostgreSQL FTS
# See src/search/ for implementation
# Haystack is no longer used but kept for Oscar compatibility
HAYSTACK_CONNECTIONS = {"default": {}}

# Oscar Configuration - Image Uploads
OSCAR_IMAGE_FOLDER = "images/products/"

# ContextCore Logging Configuration
# Setup logging at Django startup (see manage.py and config/__init__.py)

# =====================================================
# Cloudflare R2 Configuration (Image CDN)
# =====================================================
CLOUDFLARE_R2_ACCOUNT_ID = env("CLOUDFLARE_R2_ACCOUNT_ID", default="")
CLOUDFLARE_R2_ACCESS_KEY_ID = env("CLOUDFLARE_R2_ACCESS_KEY_ID", default="")
CLOUDFLARE_R2_SECRET_ACCESS_KEY = env("CLOUDFLARE_R2_SECRET_ACCESS_KEY", default="")
CLOUDFLARE_R2_BUCKET_NAME = env("CLOUDFLARE_R2_BUCKET_NAME", default="product-images")
CLOUDFLARE_R2_PUBLIC_URL = env("CLOUDFLARE_R2_PUBLIC_URL", default="https://cdn.example.com")
S3_API_URL = env("S3_API_URL", default=None)  # Optional custom endpoint
AWS_S3_ENDPOINT_URL = env("AWS_S3_ENDPOINT_URL", default=S3_API_URL)
AWS_STORAGE_BUCKET_NAME = env("AWS_STORAGE_BUCKET_NAME", default="contextunity")
AWS_S3_ACCESS_KEY_ID = env("AWS_S3_ACCESS_KEY_ID", default="")
AWS_S3_SECRET_ACCESS_KEY = env("AWS_S3_SECRET_ACCESS_KEY", default="")
AWS_S3_REGION_NAME = env("AWS_S3_REGION_NAME", default="auto")

USE_S3 = env.bool("USE_S3", default=False)
if USE_S3:
    AWS_S3_OBJECT_PARAMETERS = {"CacheControl": "max-age=86400"}
    AWS_DEFAULT_ACL = "public-read"

    # Auto-detect Cloudflare R2 vs Local Minio
    is_minio = bool(S3_API_URL)

    # Use signed URLs for local Minio to avoid 403 Forbidden,
    # but use unsigned URLs for R2 custom domains
    AWS_QUERYSTRING_AUTH = is_minio
    AWS_S3_SIGNATURE_VERSION = "s3v4"

    s3_options = {
        "access_key": AWS_S3_ACCESS_KEY_ID if is_minio else CLOUDFLARE_R2_ACCESS_KEY_ID,
        "secret_key": AWS_S3_SECRET_ACCESS_KEY if is_minio else CLOUDFLARE_R2_SECRET_ACCESS_KEY,
        "bucket_name": AWS_STORAGE_BUCKET_NAME if is_minio else CLOUDFLARE_R2_BUCKET_NAME,
        "endpoint_url": S3_API_URL if is_minio else f"https://{CLOUDFLARE_R2_ACCOUNT_ID}.r2.cloudflarestorage.com",
        "region_name": AWS_S3_REGION_NAME if is_minio else "auto",
    }

    # Set custom domain only for public R2 endpoints
    if not S3_API_URL and CLOUDFLARE_R2_PUBLIC_URL:
        # Avoid scheme in custom_domain, just hostname
        s3_options["custom_domain"] = CLOUDFLARE_R2_PUBLIC_URL.replace("https://", "").replace("http://", "")

    STORAGES = {
        "default": {
            "BACKEND": "storages.backends.s3boto3.S3Boto3Storage",
            "OPTIONS": s3_options,
        },
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    }

# =====================================================
# ContextRouter Configuration (LLM)
# =====================================================
CONTEXT_ROUTER_URL = env("CONTEXT_ROUTER_URL", default="http://contextfactory-router:8000")
CONTEXT_ROUTER_API_KEY = env("CONTEXT_ROUTER_API_KEY", default="")
CONTEXT_ROUTER_MODEL = env("CONTEXT_ROUTER_MODEL", default="google/gemini-2.0-flash-lite-preview-02-05")

# =====================================================
# Langfuse Observability Configuration
# =====================================================
# Controls whether this project's Router calls produce Langfuse traces.
# None = not set (Router uses its own default/global setting).
# false = disable tracing for this project entirely.
# true = enable, optionally with a specific project_id and/or credentials.
_lf_enabled_raw = env("LANGFUSE_ENABLED", default="")
LANGFUSE_ENABLED: bool | None = (
    None if not _lf_enabled_raw else _lf_enabled_raw.lower() not in ("0", "false", "no", "off")
)
LANGFUSE_PROJECT_ID = env("LANGFUSE_PROJECT_ID", default="")
# Optional: project-specific credentials (falls back to Router-global if empty).
# In future these will be fetched from ContextShield instead.
LANGFUSE_SECRET_KEY = env("LANGFUSE_SECRET_KEY", default="")
LANGFUSE_PUBLIC_KEY = env("LANGFUSE_PUBLIC_KEY", default="")


# =====================================================
# ContextBrain Configuration (Taxonomy & Knowledge)
# =====================================================
CONTEXT_BRAIN_URL = env("CONTEXT_BRAIN_URL", default="localhost:50051")
BRAIN_DATABASE_URL = env("BRAIN_DATABASE_URL", default="")
BRAIN_CLIENT_MODE = env("BRAIN_CLIENT_MODE", default="grpc")  # 'grpc' or 'db'
# =====================================================
# AI Models — Per-Task Configuration (via Shield)
# =====================================================
# Each task uses a dedicated model. API keys are auto-synced to
# ContextShield at startup. Router resolves keys at runtime.
#
# Per-task models:
CONTEXTROUTER_MATCHER_MODEL = env("CONTEXTROUTER_MATCHER_MODEL", default="mercury-2")
CONTEXTROUTER_MATCHER_MODEL_KEY = env("CONTEXTROUTER_MATCHER_MODEL_KEY", default="")

CONTEXTROUTER_GARDENER_MODEL = env("CONTEXTROUTER_GARDENER_MODEL", default="openai/gpt-5-mini")
CONTEXTROUTER_GARDENER_MODEL_KEY = env("CONTEXTROUTER_GARDENER_MODEL_KEY", default="")

CONTEXTROUTER_ENRICHMENT_MODEL = env("CONTEXTROUTER_ENRICHMENT_MODEL", default="openai/gpt-5-mini")
CONTEXTROUTER_ENRICHMENT_MODEL_KEY = env("CONTEXTROUTER_ENRICHMENT_MODEL_KEY", default="")

CONTEXTROUTER_WIKI_MODEL = env("CONTEXTROUTER_WIKI_MODEL", default="openai/gpt-5-mini")
CONTEXTROUTER_WIKI_MODEL_KEY = env("CONTEXTROUTER_WIKI_MODEL_KEY", default="")

# Fallback models (comma-separated, matched with keys positionally):
CONTEXTROUTER_FALLBACK_MODELS = env("CONTEXTROUTER_FALLBACK_MODELS", default="")
CONTEXTROUTER_FALLBACK_MODELS_KEYS = env("CONTEXTROUTER_FALLBACK_MODELS_KEYS", default="")

# =====================================================
# Wagtail Localize - Machine Translation
# =====================================================
# Using wagtail-localize for Wagtail page translations
# DeepL API for automatic translations
#
WAGTAIL_LOCALIZE_MACHINE_TRANSLATOR = {
    "CLASS": "wagtail_localize.machine_translators.deepl.DeepLTranslator",
    "OPTIONS": {
        "AUTH_KEY": env("DEEPL_API_KEY", default=""),
        # "IS_FREE_API": False,  # Set to True for DeepL Free API
    },
}

# Language mapping for DeepL (if needed)
# WAGTAIL_LOCALIZE_DEEPL_LANGUAGE_MAPPING = {
#     "uk": "UK",  # Ukrainian
#     "en": "EN-GB",  # British English
# }

# =====================================================
# Multilingual Support (JSONField translations)
# =====================================================
# Translation strategy:
# - Primary field (name, description) = English (canonical)
# - translations JSONField = {"uk": {...}, "de": {...}}
#
# Usage: obj.get_name('uk'), obj.get_description('uk')
# No migrations needed to add new languages.
#
# To add a language: just set obj.translations = {"uk": "...", "de": "..."}

# =====================================================
# CKEditor 5 Configuration
# =====================================================
# django-ckeditor-5 configuration for Django admin
# Used in catalogue admin forms for rich text editing

CKEDITOR_5_CONFIGS = {
    "default": {
        "toolbar": [
            "heading",
            "|",
            "bold",
            "italic",
            "underline",
            "|",
            "bulletedList",
            "numberedList",
            "|",
            "blockQuote",
            "link",
            "|",
            "undo",
            "redo",
        ],
        "heading": {
            "options": [
                {
                    "model": "paragraph",
                    "title": "Paragraph",
                    "class": "ck-heading_paragraph",
                },
                {
                    "model": "heading2",
                    "view": "h2",
                    "title": "Heading 2",
                    "class": "ck-heading_heading2",
                },
                {
                    "model": "heading3",
                    "view": "h3",
                    "title": "Heading 3",
                    "class": "ck-heading_heading3",
                },
            ]
        },
    },
}

# =====================================================
# Jazzmin Configuration
# =====================================================
# Modern admin UI with AdminLTE 3 + Bootstrap 4
# https://github.com/farridav/django-jazzmin

JAZZMIN_SETTINGS = {
    # Title
    "site_title": "ContextCommerce",
    "site_header": "ContextCommerce PIM",
    "site_brand": "ContextCommerce",
    "site_logo": None,
    "site_icon": None,
    # Welcome text
    "welcome_sign": "Welcome to ContextCommerce PIM",
    # Copyright
    "copyright": "ContextUnity",
    # Search
    "search_model": ["catalogue.Product", "catalogue.Category"],
    # User menu links — cross-admin navigation
    "usermenu_links": [
        {
            "name": "Wagtail Admin",
            "url": "/admin/",
            "new_window": False,
            "icon": "fas fa-feather",
        },
        {
            "name": "Oscar Dashboard",
            "url": "/dashboard/",
            "new_window": False,
            "icon": "fas fa-chart-line",
        },
    ],
    # Top menu — PIM Hub navigation
    "topmenu_links": [
        {"name": "Home", "url": "admin:index", "permissions": ["auth.view_user"]},
        {"app": "catalogue"},
        {"app": "src_wiki"},
        {
            "name": "Matching",
            "url": "/django-admin/harvester/dealerproduct/matching/",
            "icon": "fas fa-link",
        },
        {
            "name": "Wiki",
            "url": "/admin/snippets/",
            "icon": "fas fa-book",
            "new_window": True,
        },
        {
            "name": "Shop",
            "url": "/dashboard/",
            "icon": "fas fa-shopping-cart",
            "new_window": True,
        },
    ],
    # Show navigation expandable
    "show_sidebar": True,
    "navigation_expanded": True,
    # Hide these apps in menu
    "hide_apps": [],
    "hide_models": [],
    # Custom sidebar links — cross-admin quick access
    "custom_links": {
        "catalogue": [
            {
                "name": "Wiki (Brands/Tech)",
                "url": "/admin/snippets/",
                "icon": "fas fa-book",
                "new_window": True,
            },
            {
                "name": "Oscar Dashboard",
                "url": "/dashboard/",
                "icon": "fas fa-chart-line",
                "new_window": True,
            },
            {
                "name": "Product Matching",
                "url": "/django-admin/harvester/dealerproduct/matching/",
                "icon": "fas fa-link",
            },
        ],
    },
    # Order apps alphabetically
    "order_with_respect_to": ["catalogue", "src_wiki", "harvester", "src_core", "auth"],
    # Custom icons (FontAwesome 5 Free solid icons)
    "icons": {
        "auth": "fas fa-users-cog",
        "auth.user": "fas fa-user",
        "auth.Group": "fas fa-users",
        "catalogue.Product": "fas fa-box",
        "catalogue.Category": "fas fa-folder-tree",
        "catalogue.ProductClass": "fas fa-shapes",
        "catalogue.ProductAttribute": "fas fa-tags",
        "src_wiki.Brand": "fas fa-copyright",
        "src_wiki.Technology": "fas fa-microchip",
        "harvester.DealerProduct": "fas fa-warehouse",
        "harvester.Dealer": "fas fa-truck",
        "src_core.LanguageSettings": "fas fa-globe",
    },
    # Default icon
    "default_icon_parents": "fas fa-chevron-circle-right",
    "default_icon_children": "fas fa-circle",
    # Related modal
    "related_modal_active": True,
    # Use tabbed fieldsets for change forms (KEY FEATURE!)
    "changeform_format": "horizontal_tabs",
    # Options: "horizontal_tabs", "vertical_tabs", "collapsible", "carousel", "single"
    # Override change templates
    "changeform_format_overrides": {
        "catalogue.product": "horizontal_tabs",
        "catalogue.category": "collapsible",
    },
    # Custom CSS/JS
    "custom_css": "admin/css/pim_admin.css",
    "custom_js": "admin/js/inline_translation.js",
    # Show UI builder
    "show_ui_builder": False,
}

# Jazzmin UI Customizer (colors, fonts)
JAZZMIN_UI_TWEAKS = {
    "navbar_small_text": False,
    "footer_small_text": False,
    "body_small_text": False,
    "brand_small_text": False,
    "brand_colour": False,
    "accent": "accent-primary",
    "navbar": "navbar-dark",
    "no_navbar_border": False,
    "navbar_fixed": True,
    "layout_boxed": False,
    "footer_fixed": False,
    "sidebar_fixed": True,
    "sidebar": "sidebar-dark-primary",
    "sidebar_nav_small_text": False,
    "sidebar_disable_expand": False,
    "sidebar_nav_child_indent": False,
    "sidebar_nav_compact_style": False,
    "sidebar_nav_legacy_style": False,
    "sidebar_nav_flat_style": False,
    "theme": "default",  # Options: default, darkly, flatly, pulse, etc.
    "dark_mode_theme": "darkly",
    "button_classes": {
        "primary": "btn-primary",
        "secondary": "btn-secondary",
        "info": "btn-info",
        "warning": "btn-warning",
        "danger": "btn-danger",
        "success": "btn-success",
    },
}


# =====================================================
# Wagtail AI Configuration
# =====================================================
# AI-powered content generation for Wagtail pages
# Uses any-llm-sdk for provider-agnostic LLM access
# https://github.com/wagtail/wagtail-ai

WAGTAIL_AI = {
    "BACKENDS": {
        "default": {
            "CLASS": "wagtail_ai.ai.llm.LLMBackend",
            "CONFIG": {
                "MODEL_ID": env("WAGTAIL_AI_MODEL", default="gpt-4o-mini"),
            },
        },
    },
}

# =============================================================================
# Huey — Background Task Queue
# =============================================================================
HUEY = {
    "huey_class": "huey.RedisHuey",
    "name": "contextcommerce",
    "url": env("REDIS_URL", default="redis://localhost:6379/2"),
    "immediate": env.bool("HUEY_IMMEDIATE", default=False),  # True = sync mode (no Redis)
    "results": True,
    "store_none": False,
}

# =============================================================================
# Brain Sync
# =============================================================================
COMMERCE_BRAIN_SYNC_ENABLED = env.bool("COMMERCE_BRAIN_SYNC_ENABLED", default=False)

# =============================================================================
# Harvester
# =============================================================================
CONTEXTCOMMERCE_SYNC_PRODUCTS_PATH = env("CONTEXTCOMMERCE_SYNC_PRODUCTS_PATH", default="")
HARVESTER_MODULES = env("HARVESTER_MODULES", default="")
