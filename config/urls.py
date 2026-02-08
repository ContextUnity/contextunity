from django.contrib import admin
from django.urls import path, include
from django.apps import apps
from django.conf import settings
from django.conf.urls.static import static
from wagtail.admin import urls as wagtailadmin_urls
from wagtail import urls as wagtail_urls
from wagtail.documents import urls as wagtaildocs_urls

urlpatterns = [
    path("django-admin/", admin.site.urls),
    # Core API
    path("api/", include("src.core.urls")),
    # AI & GraphQL API
    path("api/", include("src.api.urls")),
    # Search Autocomplete API
    path("search/autocomplete/", include("src.search.urls")),
    # Wagtail Admin & CMS
    path("admin/", include(wagtailadmin_urls)),
    path("documents/", include(wagtaildocs_urls)),
    # Oscar Shop
    path("i18n/", include("django.conf.urls.i18n")),
    path("", include(apps.get_app_config("oscar").urls[0])),
    # Wagtail pages (Catch-all)
    path("pages/", include(wagtail_urls)),
    # PIM Frontend
    path("pim/", include("src.pim.urls")),
    # CKEditor 5 file uploads
    path("ckeditor5/", include("django_ckeditor_5.urls")),
]

# Serve media files in development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
