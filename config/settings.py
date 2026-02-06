import os

import environ
from pathlib import Path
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

    warnings.warn(
        f".env file not found at {env_file}. Using environment variables or defaults."
    )

SECRET_KEY = env("SECRET_KEY")
DEBUG = env.bool("DEBUG", default=False)
# SECURITY: Never use ["*"] in production - vulnerable to Host Header Injection
# Set ALLOWED_HOSTS env var with comma-separated list of valid hosts
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

# Application definition
INSTALLED_APPS = [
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
    "oscar.apps.search.apps.SearchConfig",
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
    "src.harvester",  # Staging app
    "src.editor_ui.apps.EditorUiConfig",  # Admin UI
    "src.core.apps.CoreConfig",  # Core utilities and translations
    "src.wiki",  # Wiki: Brands, Technologies, Content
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
    "default": env.db(
        "DATABASE_URL", default="postgres://user:pass@localhost:5432/context_commerce"
    ),
}

# Note: Tests require PostgreSQL since migrations use PG-specific SQL
# Set DATABASE_URL to point to a test database

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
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
    ('uk', 'Українська'),
    ('en', 'English'),
    ('de', 'Deutsch'),
    ('fr', 'Français'),
    ('es', 'Español'),
    ('pl', 'Polski'),
    ('it', 'Italiano'),
    ('pt', 'Português'),
    ('nl', 'Nederlands'),
    ('cs', 'Čeština'),
    ('sk', 'Slovenčina'),
    ('hu', 'Magyar'),
    ('ro', 'Română'),
    ('bg', 'Български'),
    ('el', 'Ελληνικά'),
    ('sv', 'Svenska'),
    ('da', 'Dansk'),
    ('fi', 'Suomi'),
    ('no', 'Norsk'),
]

# Locale paths for translation files
LOCALE_PATHS = [
    BASE_DIR / 'locale',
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

# Oscar Configuration - Search
HAYSTACK_CONNECTIONS = {
    "default": {
        "ENGINE": "haystack.backends.whoosh_backend.WhooshEngine",
        "PATH": BASE_DIR / "whoosh_index",
    },
}

# ContextCore Logging Configuration
# Setup logging at Django startup (see manage.py and config/__init__.py)

# =====================================================
# Cloudflare R2 Configuration (Image CDN)
# =====================================================
CLOUDFLARE_R2_ACCOUNT_ID = env("CLOUDFLARE_R2_ACCOUNT_ID", default="")
CLOUDFLARE_R2_ACCESS_KEY_ID = env("CLOUDFLARE_R2_ACCESS_KEY_ID", default="")
CLOUDFLARE_R2_SECRET_ACCESS_KEY = env("CLOUDFLARE_R2_SECRET_ACCESS_KEY", default="")
CLOUDFLARE_R2_BUCKET_NAME = env("CLOUDFLARE_R2_BUCKET_NAME", default="product-images")
CLOUDFLARE_R2_PUBLIC_URL = env(
    "CLOUDFLARE_R2_PUBLIC_URL", default="https://cdn.example.com"
)
S3_API_URL = env("S3_API_URL", default=None)  # Optional custom endpoint

# =====================================================
# Image Sync Worker Configuration
# =====================================================
IMAGE_SYNC_BATCH_SIZE = env.int("IMAGE_SYNC_BATCH_SIZE", default=100)
IMAGE_SYNC_RATE_LIMIT = env.float("IMAGE_SYNC_RATE_LIMIT", default=10.0)

# =====================================================
# ContextRouter Configuration (LLM)
# =====================================================
CONTEXT_ROUTER_URL = env(
    "CONTEXT_ROUTER_URL", default="http://contextfactory-router:8000"
)
CONTEXT_ROUTER_API_KEY = env("CONTEXT_ROUTER_API_KEY", default="")
CONTEXT_ROUTER_MODEL = env(
    "CONTEXT_ROUTER_MODEL", default="google/gemini-2.0-flash-lite-preview-02-05"
)

# =====================================================
# ContextBrain Configuration (Taxonomy & Knowledge)
# =====================================================
CONTEXT_BRAIN_URL = env("CONTEXT_BRAIN_URL", default="localhost:50051")
BRAIN_DATABASE_URL = env("BRAIN_DATABASE_URL", default="")
BRAIN_CLIENT_MODE = env("BRAIN_CLIENT_MODE", default="grpc")  # 'grpc' or 'db'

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
    'default': {
        'toolbar': [
            'heading', '|',
            'bold', 'italic', 'underline', '|',
            'bulletedList', 'numberedList', '|',
            'blockQuote', 'link', '|',
            'undo', 'redo'
        ],
        'heading': {
            'options': [
                {'model': 'paragraph', 'title': 'Paragraph', 'class': 'ck-heading_paragraph'},
                {'model': 'heading2', 'view': 'h2', 'title': 'Heading 2', 'class': 'ck-heading_heading2'},
                {'model': 'heading3', 'view': 'h3', 'title': 'Heading 3', 'class': 'ck-heading_heading3'},
            ]
        },
    },
}
