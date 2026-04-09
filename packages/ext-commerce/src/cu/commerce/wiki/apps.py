from django.apps import AppConfig


class WikiConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "cu.commerce.wiki"
    label = "src_wiki"
    verbose_name = "Wiki"
