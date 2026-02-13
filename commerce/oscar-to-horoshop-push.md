# Oscar → Horoshop Push (Reverse Sync)

> Статус: ❌ Не реалізовано
> Останнє оновлення: 2026-02-09
> Пов'язані плани: `site-sync-strategy.md`, `IMPLEMENTATION-ORDER.md`

## Мета

Зробити **Oscar Product** єдиним джерелом правди (SSoT), реалізувавши push-синхронізацію змін назад у Horoshop через `/api/catalog/import/`.

## Архітектура

```
Oscar Product (SSoT)
    │
    ├── Зміна в PIM/Admin
    │       ↓
    ├── SyncConfig (Django Admin)  ← Конфігурація ЩО і ЯК пушити
    │       ↓
    ├── push_to_horoshop()        ← Побудова payload
    │       ↓
    ├── HoroshopClient.push()     ← POST /api/catalog/import/
    │       ↓
    └── SyncLog                   ← Журнал результатів
```

---

## Horoshop API: Можливості Import

Ендпоінт: `POST https://<DOMAIN>/api/catalog/import/`

### Мовний маппінг (Traverse інстанс)

Horoshop Traverse використовує **`ua` + `en`** (не `ru`!):

| Oscar | Horoshop | Приклад |
|-------|----------|----------|
| canonical field (primary_lang = `uk`) | `.ua` | `title.ua`, `characteristics.{key}.ua` |
| `translations["en"]` | `.en` | `title.en`, `characteristics.{key}.en` |

> **Визначено емпірично:** Horoshop API повертає `{"en": "...", "ua": "..."}` для всіх
> мультимовних полів, включаючи characteristics. Мовні коди налаштовуються
> в адмін-панелі Horoshop і можуть відрізнятися для інших інстансів.

### Поля для Push (Oscar → Horoshop)

| # | Horoshop Field | Oscar Source | Тип | Примітки |
|---|---------------|-------------|-----|----------|
| 1 | `article` | `Product.upc` | **KEY** | Обов'язковий, ідентифікатор |
| 2 | `parent_article` | `Product.parent.upc` | str | Для модифікацій (CHILD) |
| 3 | `title.ua` | `Product.title` | i18n | Українська (canonical) |
| 4 | `title.en` | `Product.translations["en"]["title"]` | i18n | Англійська |
| 5 | `mod_title.ua` | `Product.translations["uk"]["mod_title"]` | i18n | Назва модифікації |
| 6 | `description.ua` | `Product.description` | i18n | HTML дозволено |
| 7 | `description.en` | `Product.translations["en"]["description"]` | i18n | Англійський опис |
| 8 | `short_description.ua` | `Product.meta_description` або окреме поле | i18n | Короткий опис |
| 9 | `price` | `StockRecord.price` | decimal | Роздрібна ціна |
| 10 | `price_old` | `Product.sale_price > 0 ? StockRecord.price : 0` | decimal | Стара ціна (коли є знижка) |
| 11 | `discount` | Обчислюється | int | Відносна знижка % |
| 12 | `display_in_showcase` | `Product.is_public` | bool | Відображення на сайті |
| 13 | `presence` | З `StockRecord.num_in_stock` | str | "В наявності" / "Немає в наявності" |
| 14 | `brand` | `Product.brand.name` | str | Назва бренду |
| 15 | `parent` / `parent.id` | `Category.external_id` | str/int | Категорія (через external_id) |
| 16 | `alt_parent[].id` | `Product.secondary_categories` → `Category.external_id` | array | Додаткові розділи (Oscar M2M minus primary) |
| 17 | `color` | `extra_attrs.horoshop_color.uk` | str | Колір |
| 18 | `gtin` | `Product.upc` (якщо EAN) | str | Штрихкод |
| 19 | `mpn` | `Product.manufacturer_sku` | str | Код виробника |
| 20 | `slug` | `Product.slug` | str | Тільки для нових |
| 21 | `forceAliasUpdate` | Опція | bool | Перегенерувати URL |
| 22 | `seo_title` | `Product.meta_title` | i18n | `{ua: ..., en: ...}` |
| 23 | `seo_description` | `extra_attrs.meta_description` | i18n | `{ua: ..., en: ...}` |
| 24 | `seo_keywords` | `extra_attrs.meta_keywords` | i18n | `{ua: ..., en: ...}` |
| 25 | `characteristics` | `ProductAttributeValue` → Horoshop keys | dict | `{key: {ua: ..., en: ...}}` |
| 26 | `icons` | `extra_attrs.horoshop_icons` | array | "Розпродаж", "Новинка" |
| 27 | `images` | `ProductImage` URLs | object | Зображення модифікації |
| 28 | `gallery_common` | `ProductImage` (parent) URLs | object | Загальна галерея |
| 29 | `residues` | `StockRecord` → warehouse mapping | array | Залишки по складах |
| 30 | `guarantee_shop` | `extra_attrs.warranty_type` | str | Гарантія тип |
| 31 | `guarantee_length` | `extra_attrs.warranty_term` | int | Гарантія міс. |
| 32 | `currency` | `"UAH"` | str | Валюта |
| 33 | `popularity` | Немає в Oscar | int | Популярність |
| 34 | `countdown_end_time` | Немає (поки) | str | Дата кінця акції |
| 35 | `wholesale_prices` | Немає (поки) | array | Оптові ціни |
| 36 | `marketplace_description` | Немає (поки) | i18n | Опис для маркетплейсів |
| 37 | `export_to_marketplace` | Немає (поки) | str | Вивантаження на маркетплейси |

### Зображення (images / gallery_common)

```json
{
  "images": {
    "links": ["https://cdn.example.com/img1.jpg"],
    "override": true,    // Перезаписати існуючі?
    "removeAll": false   // Видалити всі перед завантаженням?
  },
  "gallery_common": {
    "links": ["https://cdn.example.com/common.jpg"],
    "override": false
  }
}
```

**Важливо:**
- `override: true` (default) — видаляє попередні, потім завантажує нові
- `override: false` — додає до існуючих
- `removeAll: true` — видаляє ВСЕ, ігнорує `links` та `override`
- Максимальний розмір зображення: **5 МБ**
- MIME types: `image/jpeg`, `image/gif`, `image/png`

### Цінова логіка (Oscar → Horoshop)

```
Oscar:                               Horoshop:
  StockRecord.price = 1500 (retail)    price = 1200 (поточна)
  Product.sale_price = 1200 (sale)     price_old = 1500 (закреслена)
                                       discount = 20 (%)
```

**Правила:**
- Якщо `sale_price` встановлена → `price = sale_price`, `price_old = StockRecord.price`
- Якщо `sale_price` не встановлена → `price = StockRecord.price`, `price_old = 0`
- `discount = round((1 - sale_price / retail_price) * 100)` (якщо є sale)

### Наявність (presence)

```python
if num_in_stock > 0:
    presence = "В наявності"  # або localized variant
elif Product.is_public:
    presence = "Очікується"
else:
    presence = "Немає в наявності"
```

### Категорії (parent + alt_parent)

Horoshop має **одну основну** категорію (`parent`) і **масив додаткових** (`alt_parent`).
Oscar має M2M `Product.categories` + `category_meta.primary_id`.

**Маппінг:**
```python
# Oscar → Horoshop
primary_cat = product.primary_category  # via category_meta.primary_id
secondary_cats = product.secondary_categories  # all except primary

payload = {
    "parent": {"id": int(primary_cat.external_id)},  # Основна категорія
    "alt_parent": [
        {"id": int(cat.external_id)}
        for cat in secondary_cats
        if cat.external_id  # тільки з external_id (мають пару в Horoshop)
    ],
}
```

**Формати `alt_parent` (Horoshop приймає обидва):**
```json
"alt_parent": [
    {"id": 98},                           // за ID (рекомендовано)
    "Категорія / Підкатегорія"             // за шляхом (менш надійно)
]
```

**Важливо:**
- `alt_parent` **перезаписує** всі додаткові категорії на Horoshop
- Якщо надіслати порожній `alt_parent: []` — видалить всі додаткові категорії
- Для sync потрібно **завжди** надсилати повний список `alt_parent`
- Категорії без `external_id` пропускаються (створені тільки в Oscar)

---

## Опції адміністрування (Django Admin)

### Модель `HoroshopSyncConfig` (Singleton)

```python
class HoroshopSyncConfig(models.Model):
    """Конфігурація push-синхронізації Oscar → Horoshop.
    
    Singleton — одна конфігурація на проект.
    Живе в projects/traverse/ (project-specific).
    """
    
    class Meta:
        verbose_name = "Horoshop Sync Config"
        verbose_name_plural = "Horoshop Sync Config"
    
    # === Загальні налаштування ===
    
    enabled = BooleanField(
        "Увімкнути Push-синхронізацію",
        default=False,
        help_text="Глобальний перемикач. Якщо вимкнено — жодний push не відбувається."
    )
    
    dry_run = BooleanField(
        "Dry Run режим",
        default=True,
        help_text="Будувати payload, логувати, але НЕ відправляти в Horoshop API."
    )
    
    batch_size = IntegerField(
        "Розмір батчу",
        default=50,
        help_text="К-сть товарів за один API запит (max 100 рекомендовано)."
    )
    
    # === Які продукти пушити ===
    
    push_children_only = BooleanField(
        "Push тільки CHILD (модифікації)",
        default=True,
        help_text=(
            "True = пускати тільки CHILD та STANDALONE. "
            "PARENT (абстрактні) не пушаться, бо Horoshop не має родбатьківського товару без ціни."
        )
    )
    
    push_only_public = BooleanField(
        "Push тільки публічні товари",
        default=True,
        help_text="Якщо True — товари з is_public=False пропускаються."
    )
    
    # === Що саме пушити (гранулярний контроль) ===
    
    sync_title = BooleanField(
        "Синхронізувати назву (title)",
        default=True,
        help_text="Оновлювати title.ua / title.en в Horoshop зі значення Oscar."
    )
    
    sync_description = BooleanField(
        "Синхронізувати опис (description)",
        default=True,
        help_text="Оновлювати description та short_description."
    )
    
    sync_price = BooleanField(
        "Синхронізувати ціни",
        default=True,
        help_text="Оновлювати price, price_old, discount."
    )
    
    sync_stock = BooleanField(
        "Синхронізувати наявність",
        default=True,
        help_text="Оновлювати presence та residues (якщо є склади)."
    )
    
    sync_visibility = BooleanField(
        "Синхронізувати видимість",
        default=True,
        help_text="Оновлювати display_in_showcase."
    )
    
    sync_seo = BooleanField(
        "Синхронізувати SEO поля",
        default=False,
        help_text="Оновлювати seo_title, seo_description, seo_keywords."
    )
    
    sync_characteristics = BooleanField(
        "Синхронізувати характеристики",
        default=False,
        help_text=(
            "Оновлювати characteristics з ProductAttributeValue. "
            "Зворотній маппінг Oscar code → Horoshop key."
        )
    )
    
    sync_brand = BooleanField(
        "Синхронізувати бренд",
        default=False,
        help_text="Оновлювати brand поле."
    )
    
    sync_primary_category = BooleanField(
        "Синхронізувати основну категорію",
        default=False,
        help_text=(
            "Оновлювати parent (primary category за category_meta.primary_id). "
            "Обережно — може зламати структуру каталогу на Horoshop!"
        )
    )
    
    sync_alt_categories = BooleanField(
        "Синхронізувати додаткові категорії",
        default=False,
        help_text=(
            "Оновлювати alt_parent (всі категорії M2M крім primary). "
            "УВАГА: alt_parent ПЕРЕЗАПИСУЄ всі додаткові категорії на Horoshop. "
            "Якщо в Oscar менше категорій — зайві на Horoshop будуть видалені."
        )
    )
    
    sync_icons = BooleanField(
        "Синхронізувати іконки",
        default=False,
        help_text='Оновлювати icons ("Розпродаж", "Новинка", "Хіт").'
    )
    
    sync_slug = BooleanField(
        "Синхронізувати slug/URL",
        default=False,
        help_text="Оновлювати slug + forceAliasUpdate. УВАГА: зламає існуючі посилання!"
    )
    
    # === Зображення ===
    
    sync_images = BooleanField(
        "Синхронізувати зображення",
        default=False,
        help_text="Пушити зображення з ProductImage в Horoshop."
    )
    
    images_override = BooleanField(
        "Перезаписати зображення модифікації",
        default=False,
        help_text=(
            "True = видалити існуючі на Horoshop і завантажити нові з Oscar. "
            "False = додати нові зображення до існуючих."
        )
    )
    
    gallery_common_override = BooleanField(
        "Перезаписати загальну галерею",
        default=False,
        help_text=(
            "True = видалити існуючі загальні зображення і завантажити нові. "
            "False = додати до існуючих."
        )
    )
    
    images_source = CharField(
        "Джерело зображень для push",
        max_length=20,
        choices=[
            ("oscar", "Oscar ProductImage (локальні/CDN)"),
            ("horoshop_url", "Оригінальні Horoshop URLs (extra_attrs.images)"),
            ("cdn", "Cloudflare R2 CDN URLs"),
        ],
        default="oscar",
        help_text="Звідки брати URL зображень для push в Horoshop."
    )
    
    # === Incremental Sync ===
    
    last_sync_at = DateTimeField(
        "Останній час синхронізації",
        null=True, blank=True,
        help_text="Автоматично оновлюється після успішного sync."
    )
    
    incremental_mode = BooleanField(
        "Інкрементальна синхронізація",
        default=True,
        help_text=(
            "True = пушити тільки зміни після last_sync_at "
            "(перевіряється Product.date_updated). "
            "False = full sync."
        )
    )
    
    # === Ліміти та безпека ===
    
    max_products_per_run = IntegerField(
        "Максимум товарів за запуск",
        default=500,
        help_text="Ліміт на кількість товарів в одному запуску sync. 0 = без ліміту."
    )
    
    error_threshold = IntegerField(
        "Поріг помилок для зупинки",
        default=50,
        help_text="Зупинити sync після N помилок підряд."
    )
```

### Модель `HoroshopSyncLog`

```python
class HoroshopSyncLog(models.Model):
    """Журнал push-синхронізації."""
    
    STATUS_CHOICES = [
        ("pending", "Очікує"),
        ("running", "Виконується"),
        ("success", "Успіх"),
        ("partial", "Частковий успіх"),
        ("error", "Помилка"),
    ]
    
    started_at = DateTimeField(auto_now_add=True)
    finished_at = DateTimeField(null=True, blank=True)
    status = CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    
    # Counts
    products_pushed = IntegerField(default=0)
    products_created = IntegerField(default=0)
    products_updated = IntegerField(default=0)
    products_skipped = IntegerField(default=0)
    products_errored = IntegerField(default=0)
    images_uploaded = IntegerField(default=0)
    
    # Config snapshot
    sync_config_snapshot = JSONField(default=dict)
    
    # Errors
    errors = JSONField(default=list)
    
    # Horoshop API response
    api_responses = JSONField(default=list, help_text="Raw API response logs")
    
    # Trigger
    triggered_by = CharField(max_length=50, default="manual")
    
    class Meta:
        ordering = ["-started_at"]
```

### Модель `HoroshopProductSyncStatus` (Per-Product)

```python
class HoroshopProductSyncStatus(models.Model):
    """Статус синхронізації конкретного товару."""
    
    product = OneToOneField(Product, related_name="horoshop_sync")
    
    last_pushed_at = DateTimeField(null=True, blank=True)
    last_push_status = CharField(max_length=20, default="never")
    last_push_error = TextField(blank=True)
    
    # Хеш payload для виявлення змін
    last_pushed_hash = CharField(max_length=64, blank=True)
    
    # Per-product override
    exclude_from_sync = BooleanField(
        "Виключити з синхронізації",
        default=False,
        help_text="Якщо True — цей товар ніколи не пушиться."
    )
```

---

## Структура коду

```
projects/traverse/connectors/
├── push_products.py        # Побудова payload, push логіка
├── push_config.py          # Django models (SyncConfig, SyncLog)
└── push_admin.py           # Django Admin реєстрація
```

**Або** (якщо хочемо в contextcommerce):

```
contextcommerce/src/connectors/
├── models.py               # SyncConfig, SyncLog, ProductSyncStatus
├── admin.py                # Admin forms
├── push.py                 # Push engine (project-agnostic)
└── horoshop/
    └── push.py             # Horoshop-specific push implementation
```

---

## Фази реалізації

### Phase 1: Price & Stock Push (MVP) 🎯

Найменший ризик, найбільша цінність.

**Що пушимо:**
- `price`, `price_old`, `discount`
- `presence` / `display_in_showcase`

**Що потрібно:**
1. `HoroshopSyncConfig` модель (мінімальна — без зображень)
2. `push_product_prices()` — побудова payload
3. Маппінг ціни: `sale_price` → `price` + `price_old`
4. CLI команда `python manage.py horoshop_push --dry-run`
5. Базове логування `HoroshopSyncLog`
6. Тести з mock API

**Payload приклад (Phase 1):**
```json
{
  "token": "xxx",
  "products": [
    {
      "article": "SKU-001",
      "price": 1200,
      "price_old": 1500,
      "display_in_showcase": true,
      "presence": "В наявності"
    }
  ]
}
```

### Phase 2: Content Push

**Що пушимо:** 
- `title` `{ua: ..., en: ...}`, `description` `{ua: ..., en: ...}`
- `short_description` `{ua: ..., en: ...}`
- `seo_title`, `seo_description`, `seo_keywords` — all `{ua, en}`
- `brand`

**Що потрібно:**
1. Розширити `HoroshopSyncConfig` полями `sync_title`, `sync_description`, `sync_seo`
2. Маппінг i18n: Oscar canonical (uk) → Horoshop `ua`, Oscar translations.en → Horoshop `en`
3. Використовувати `source_keys["horoshop"]` для зворотнього маппінгу атрибутів
4. Тести SEO push

### Phase 3: Images Push

**Що пушимо:** 
- `images.links[]` — зображення модифікації
- `gallery_common.links[]` — загальна галерея

**Що потрібно:**
1. Image Pipeline → CDN URLs (Cloudflare R2)
2. Опція `images_override` / `gallery_common_override`
3. Опція `images_source` (oscar / horoshop_url / cdn)
4. Логіка: push тільки якщо є CDN URL
5. Rate limiting (зображення завантажуються Horoshop з URL)

### Phase 4: Full Sync

**Що пушимо:** 
- `characteristics` `{key: {ua: ..., en: ...}}` (зворотній маппінг з обома мовами)
- `icons`
- `parent` (основна категорія) + `alt_parent` (додаткові категорії)
- `slug` + `forceAliasUpdate`
- `residues` (залишки по складах)

**Що потрібно:**
1. Зворотній маппінг характеристик: Oscar `ProductAttribute.source_keys["horoshop"]` → Horoshop key
   - Canonical value → `{key}.ua`
   - `ProductAttributeValue.translations["en"]` → `{key}.en`
2. Primary category mapping: `Product.primary_category.external_id` → `parent.id`
3. Alt categories mapping: `Product.secondary_categories` → `alt_parent[].id`
   - Фільтрувати тільки категорії з `external_id` (мають пару в Horoshop)
   - Завжди надсилати ПОВНИЙ список (Horoshop перезаписує)
4. Warehouse mapping для residues
5. `HoroshopProductSyncStatus` per-product tracking

---

## Ризики та обмеження

| Ризик | Мітігація |
|-------|-----------|
| Перезапис ручних змін на Horoshop | `dry_run` за замовчуванням, гранулярні sync flags |
| Зламані URL при зміні slug | `sync_slug = False` за замовчуванням |
| Зламана структура при зміні категорії | `sync_primary_category = False` за замовчуванням |
| Видалення додаткових категорій | `sync_alt_categories = False`, завжди повний список |
| Видалення зображень при override | `images_override = False` за замовчуванням |
| Token expiry (600s) | Автоматичний refresh в HoroshopClient |
| Rate limiting | `batch_size`, `time.sleep()` між батчами |
| Часткові помилки (WARNING) | Парсинг `response.log[].info[].code` |
| Розсинхрон при помилках | Per-product status tracking |

---

## Відкриті питання

1. ~~**RU мова**: Дублювати UA → RU чи залишати порожнім?~~ **ВИРІШЕНО:** Traverse Horoshop інстанс використовує `ua` + `en` (не `ru`). Маппінг: Oscar canonical → `ua`, Oscar translations.en → `en`. Підтверджено з реальних API response.
2. **Нові товари**: Чи Oscar може СТВОРЮВАТИ товари на Horoshop? (article + title + parent обов'язкові)
3. **Видалення товарів**: Horoshop API не має DELETE. Використовувати `display_in_showcase: false`?
4. **Webhook → Oscar**: Підписатися на замовлення Horoshop для синхронізації з Oscar?
5. **Temporal workflow**: Чи обгорнути push в Temporal для retry/observability?
