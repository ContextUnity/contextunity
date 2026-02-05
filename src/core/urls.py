"""Core URL patterns for ContextCommerce."""

from django.http import JsonResponse
from django.urls import path

from .models import LanguageSettings


def get_languages(request):
    """API endpoint for available languages."""
    languages = LanguageSettings.get_available_languages()
    return JsonResponse({
        'languages': languages,
        'default': languages[0] if languages else 'en'
    })


urlpatterns = [
    path('languages/', get_languages, name='languages'),
]

app_name = 'core'
