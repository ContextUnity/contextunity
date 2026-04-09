from django.db import models
from django.db.models import BooleanField, CharField, DateTimeField, IntegerField, JSONField, OneToOneField


class HoroshopSyncConfig(models.Model):
    """Конфігурація push-синхронізації Oscar → Horoshop."""

    class Meta:
        db_table = "harvester_horoshop_sync_config"
        verbose_name = "Horoshop Sync Config"
        verbose_name_plural = "Horoshop Sync Config"

    enabled = BooleanField("Увімкнути Push-синхронізацію", default=False)
    dry_run = BooleanField("Dry Run режим", default=True)
    batch_size = IntegerField("Розмір батчу", default=50)

    push_children_only = BooleanField("Push тільки CHILD", default=True)
    push_only_public = BooleanField("Push тільки публічні", default=True)

    sync_title = BooleanField("Синхронізувати назву", default=True)
    sync_description = BooleanField("Синхронізувати опис", default=True)
    sync_price = BooleanField("Синхронізувати ціни", default=True)
    sync_stock = BooleanField("Синхронізувати наявність", default=True)
    sync_visibility = BooleanField("Синхронізувати видимість", default=True)
    sync_seo = BooleanField("Синхронізувати SEO", default=False)
    sync_characteristics = BooleanField("Синхронізувати характеристики", default=False)
    sync_brand = BooleanField("Синхронізувати бренд", default=False)
    sync_primary_category = BooleanField("Синхронізувати основну категорію", default=False)
    sync_alt_categories = BooleanField("Синхронізувати додаткові категорії", default=False)
    sync_icons = BooleanField("Синхронізувати іконки", default=False)
    sync_slug = BooleanField("Синхронізувати slug", default=False)

    sync_images = BooleanField("Синхронізувати зображення", default=False)
    images_override = BooleanField("Перезаписати зображення", default=False)
    gallery_common_override = BooleanField("Перезаписати загальну галерею", default=False)
    images_source = CharField(max_length=20, default="oscar")

    last_sync_at = DateTimeField("Останній час синхронізації", null=True, blank=True)
    incremental_mode = BooleanField("Інкрементальна синхронізація", default=True)
    max_products_per_run = IntegerField("Максимум товарів за запуск", default=500)
    error_threshold = IntegerField("Поріг помилок для зупинки", default=50)


class HoroshopSyncLog(models.Model):
    """Журнал push-синхронізації."""

    class Meta:
        db_table = "harvester_horoshop_sync_log"
        ordering = ["-started_at"]

    started_at = DateTimeField(auto_now_add=True)
    finished_at = DateTimeField(null=True, blank=True)
    status = CharField(max_length=20, default="pending")
    products_pushed = IntegerField(default=0)
    products_created = IntegerField(default=0)
    products_updated = IntegerField(default=0)
    products_skipped = IntegerField(default=0)
    products_errored = IntegerField(default=0)
    images_uploaded = IntegerField(default=0)

    sync_config_snapshot = JSONField(default=dict)
    errors = JSONField(default=list)
    api_responses = JSONField(default=list)
    triggered_by = CharField(max_length=50, default="manual")


class HoroshopProductSyncStatus(models.Model):
    """Статус синхронізації конкретного товару."""

    class Meta:
        db_table = "harvester_horoshop_product_sync"

    product = OneToOneField("catalogue.Product", on_delete=models.CASCADE, related_name="horoshop_sync")
    last_pushed_at = DateTimeField(null=True, blank=True)
    last_push_status = CharField(max_length=20, default="never")
    last_push_error = models.TextField(blank=True)
    last_pushed_hash = CharField(max_length=64, blank=True)
    exclude_from_sync = BooleanField("Виключити", default=False)
