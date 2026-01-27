# ContextCommerce Harvester

Модуль для збору та обробки даних від постачальників (suppliers/dealers).

## 🏗️ Архітектура

```
contextcommerce/src/harvester/
├── models.py           # Django ORM моделі
├── config.py           # Завантаження TOML конфігів
├── registry.py         # Реєстр fetchers/transformers
├── fetchers/           # Стандартні fetchers
│   ├── __init__.py
│   └── http_fetcher.py # HTTP/HTTPS завантаження
├── transformers/       # Стандартні transformers  
│   ├── __init__.py
│   └── xlsx_transformer.py # Excel обробка
└── management/commands/
    ├── harvester_init.py   # Ініціалізація dealers
    └── harvester_run.py    # Запуск fetch/transform
```

## 📊 Моделі даних

### Core Models

```python
from src.harvester.models import Dealer, Product, Brand, Country

# Dealer - постачальник
dealer = Dealer.objects.create(code="vysota", name="Vysota Outdoor")

# Product - товар
product = Product.objects.create(
    dealer=dealer,
    sku="ABC123",
    name="Рюкзак Deuter Futura",
    brand=brand,
)
```

### Stock & Prices

```python
from src.harvester.models import DealerStockCurrent, ProductPriceCurrent

# Залишки
DealerStockCurrent.objects.update_or_create(
    dealer=dealer,
    product=product,
    defaults={"quantity": 5}
)

# Ціни
ProductPriceCurrent.objects.update_or_create(
    product=product,
    dealer=dealer,
    column_name="РРЦ",
    defaults={"amount": Decimal("2500.00"), "currency": "UAH"}
)
```

### Credentials (для Shambala та інших)

```python
from src.harvester.models import DealerCredential

# Зберегти cookie
DealerCredential.objects.update_or_create(
    dealer=dealer,
    key="session_cookie",
    defaults={
        "value": "abc123xyz",
        "expires_at": datetime(2025, 12, 25, tzinfo=timezone.utc),
    }
)

# Перевірити чи не протухло
cred = dealer.credentials.get(key="session_cookie")
if cred.is_expired():
    print("Cookie expired!")
```

## 🔧 Fetchers

### HTTP Fetcher (стандартний)

Використовується для більшості постачальників:

```python
from src.harvester.fetchers import fetch_http
from pathlib import Path

# Простий download
fetch_http(
    url="https://supplier.com/stock.xlsx",
    dest_path=Path("import/supplier/stock.xlsx"),
)

# З custom headers
fetch_http(
    url="https://api.supplier.com/export",
    dest_path=Path("import/supplier/data.json"),
    headers={"Authorization": "Bearer token123"},
)
```

### Створення custom fetcher

```python
from src.harvester.registry import register_fetcher

@register_fetcher("my_custom")
def my_custom_fetcher(url: str, dest_path: Path, **kwargs) -> str | None:
    """Custom fetcher logic."""
    # Your implementation
    return "filename.xlsx"
```

## 🔄 Transformers

### XLSX Transformer (стандартний)

```python
from src.harvester.transformers import XlsxTransformer, create_transformer
from pathlib import Path

# Спосіб 1: Явна конфігурація
transformer = XlsxTransformer(
    sku_column="Артикул",
    name_column="Назва товару",
    price_column="РРЦ",
    quantity_column="Залишок",
    brand_column="Бренд",
    currency="UAH",
)

result = transformer.transform(Path("import/data.xlsx"))
# result = {
#     "items": [{"sku": "ABC", "name": "Товар", "price_retail": Decimal("100"), ...}],
#     "errors": [],
#     "stats": {"total": 100, "processed": 98, "errors": 2}
# }

# Спосіб 2: Через factory
transformer = create_transformer({
    "sku": "Артикул",
    "name": "Назва",
    "price": "Ціна",
    "quantity": "Кількість",
})
```

### Створення custom transformer

```python
from src.harvester.registry import register_transformer

@register_transformer("vysota", "bike_and_outdoor")
def vysota_transformer(payload: dict, **kwargs) -> dict:
    """Transform Vysota-specific format."""
    items = []
    for row in payload.get("rows", []):
        items.append({
            "sku": row["article"],
            "name": row["title"],
            # ... custom logic
        })
    return {"items": items, "errors": [], "stats": {...}}
```

## 📝 Management Commands

### Ініціалізація

```bash
# Створити dealers з конфігів
python manage.py harvester_init

# Тільки dealers (без brands)
python manage.py harvester_init --dealers-only
```

### Запуск імпорту

```bash
# Конкретний постачальник
python manage.py harvester_run vysota

# Тільки fetch
python manage.py harvester_run vysota --fetch

# Тільки transform
python manage.py harvester_run vysota --transform

# Всі постачальники
python manage.py harvester_run --all
```

## 🔐 Credential Management

Для постачальників що потребують автентифікації (Shambala cookie, API tokens):

```bash
# Оновити credential
python manage.py update_dealer_cookie shambala session_cookie "value123" --expires 2025-12-25
```

Або через Django Admin:
1. Harvester → Dealers → знайти потрібного
2. Inline "Credentials" → додати/редагувати

## 📁 Конфігурація

Конфіги постачальників зберігаються в TOML:

```toml
# config/suppliers/vysota.toml
[supplier]
name = "Vysota"
dealer_code = "vysota"

[[supplier.sources]]
id = "bike_and_outdoor"
type = "http"
url = "https://vysota.com.ua/files/stock.xlsx"
format = "xlsx"
brands = ["DEUTER", "PETZL"]
currency = "USD"
```

Шлях до конфігів визначається:
1. `HARVESTER_CONFIG_DIR` environment variable
2. `projects/traverse/harvester/config/` (для Traverse)
3. `config/harvester/` (для generic installs)
