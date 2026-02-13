"""Core models for ContextCommerce."""

from django.db import models
from django.utils.translation import gettext_lazy as _
from wagtail.contrib.settings.models import BaseSiteSetting, register_setting
from wagtail.admin.panels import FieldPanel, MultiFieldPanel


# European languages (without Russian)
EUROPEAN_LANGUAGES = [
    ("uk", "🇺🇦 Українська"),
    ("en", "🇬🇧 English"),
    ("de", "🇩🇪 Deutsch"),
    ("fr", "🇫🇷 Français"),
    ("es", "🇪🇸 Español"),
    ("pl", "🇵🇱 Polski"),
    ("it", "🇮🇹 Italiano"),
    ("pt", "🇵🇹 Português"),
    ("nl", "🇳🇱 Nederlands"),
    ("cs", "🇨🇿 Čeština"),
    ("sk", "🇸🇰 Slovenčina"),
    ("hu", "🇭🇺 Magyar"),
    ("ro", "🇷🇴 Română"),
    ("bg", "🇧🇬 Български"),
    ("el", "🇬🇷 Ελληνικά"),
    ("sv", "🇸🇪 Svenska"),
    ("da", "🇩🇰 Dansk"),
    ("fi", "🇫🇮 Suomi"),
    ("no", "🇳🇴 Norsk"),
]

LANGUAGE_LABELS = {code: label for code, label in EUROPEAN_LANGUAGES}


@register_setting(icon="globe")
class LanguageSettings(BaseSiteSetting):
    """Site-wide language configuration.

    - Primary language: Controls admin interface (Wagtail, Django, Oscar)
    - Additional languages: Available for content translation (checkboxes)
    """

    primary_language = models.CharField(
        _("Primary Language"),
        max_length=10,
        choices=EUROPEAN_LANGUAGES,
        default="uk",
        help_text=_("Main language for admin interface and canonical content"),
    )

    # Individual boolean fields for each additional language
    lang_en = models.BooleanField(_("🇬🇧 English"), default=True)
    lang_de = models.BooleanField(_("🇩🇪 Deutsch"), default=False)
    lang_fr = models.BooleanField(_("🇫🇷 Français"), default=False)
    lang_pl = models.BooleanField(_("🇵🇱 Polski"), default=False)
    lang_es = models.BooleanField(_("🇪🇸 Español"), default=False)
    lang_it = models.BooleanField(_("🇮🇹 Italiano"), default=False)

    panels = [
        FieldPanel("primary_language"),
        MultiFieldPanel(
            [
                FieldPanel("lang_en"),
                FieldPanel("lang_de"),
                FieldPanel("lang_fr"),
                FieldPanel("lang_pl"),
                FieldPanel("lang_es"),
                FieldPanel("lang_it"),
            ],
            heading=_("Additional Languages"),
            classname="language-checkboxes",
        ),
    ]

    class Meta:
        verbose_name = _("Language Settings")
        verbose_name_plural = _("Language Settings")

    @property
    def additional_languages(self) -> list[str]:
        """Get list of enabled additional language codes."""
        langs = []
        if self.lang_en and self.primary_language != "en":
            langs.append("en")
        if self.lang_de and self.primary_language != "de":
            langs.append("de")
        if self.lang_fr and self.primary_language != "fr":
            langs.append("fr")
        if self.lang_pl and self.primary_language != "pl":
            langs.append("pl")
        if self.lang_es and self.primary_language != "es":
            langs.append("es")
        if self.lang_it and self.primary_language != "it":
            langs.append("it")
        return langs

    @property
    def languages(self) -> list[str]:
        """Get all enabled language codes (primary + additional)."""
        return [self.primary_language] + self.additional_languages

    def get_languages(self) -> list[dict]:
        """Get languages with labels and primary flag for API/frontend."""
        return [
            {
                "code": code,
                "label": LANGUAGE_LABELS.get(code, code),
                "is_primary": code == self.primary_language,
            }
            for code in self.languages
        ]

    @classmethod
    def get_primary_language(cls) -> str:
        """Get primary language code for current site."""
        try:
            from wagtail.models import Site

            site = Site.objects.get(is_default_site=True)
            settings = cls.for_site(site)
            return settings.primary_language or "uk"
        except Exception:
            return "uk"

    @classmethod
    def get_available_languages(cls) -> list[str]:
        """Get all language codes for current site."""
        try:
            from wagtail.models import Site

            site = Site.objects.get(is_default_site=True)
            settings = cls.for_site(site)
            return settings.languages
        except Exception:
            return ["uk", "en"]
