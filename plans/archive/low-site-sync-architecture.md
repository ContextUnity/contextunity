# Site Synchronization Architecture

## Overview

Описуємо схему БД та потік імпорту XML, щоб зберегти сирі дані, нормалізувати каталог сайту, і створити шар зіставлення товарів з harvester.

## Context (що вже є)

- Harvester зберігає довідники dealer/brand/product та цінові/стокові таблиці з історією (див. ARCHITECTURE.md)
- Product identity: `(dealer_id, sku)` або `(dealer_id, UPPER(name))`
- XML містить `categories` та `offers` з `vendorCode`, `vendor`, `price`, `oldprice`, `picture`, `param` тощо

## Варіанти архітектури

**Рішення:** лишаємо каталог у поточній БД (варіант 1), окрема група таблиць / schema `site_catalog`.

### 1) Єдина БД (рекомендовано для швидкого матчінгу)
   - Додаємо окрему групу таблиць (або schema `site_catalog`) для даних сайту.
   - Плюси: прості JOIN-и для співставлення, єдина точка аналітики.
   - Мінуси: збільшення схеми harvester.

### 2) Окрема БД + сервіс
   - Сервіс імпортує XML та зберігає каталог окремо.
   - Матчінг через реплікацію/ETL (зрізає оперативність).
   - Плюси: ізоляція, масштабування.
   - Мінуси: складніший синхронний матчінг.

## Пропозиція структури (варіант 1)

### A. Raw layer (незмінний XML)
- `site_import_file` (hash, size, stored_at, file_path або raw_xml TEXT/BYTEA)
- `site_import_run` (id, file_id, received_at, status, stats)

### B. Staging layer (1:1 з XML)
- `site_category_raw` (category_id, parent_id, name, import_run_id)
- `site_offer_raw` (offer_id, available, category_id, url, vendor, vendor_code, price, oldprice, currency, description, warranty, import_run_id)
- `site_offer_image_raw` (offer_id, url)
- `site_offer_param_raw` (offer_id, name, value)

### C. Normalized catalog layer
- `site_category` (id, parent_id, name, path, depth)
- `site_product` (id, offer_id, vendor_code, vendor_name, name, description, category_id, is_available, price, oldprice, currency)
- `site_product_image` (product_id, url, position)
- `site_product_attribute` (product_id, attr_key, attr_value)

### D. Matching layer (harvester ↔ site)
- `product_match` (product_id, site_product_id, match_method, score, status, matched_at)
- `product_match_rule` (rule_code, weight, normalization)

## Потік імпорту/експорту

1. Імпорт XML як файл (raw layer) + запис метаданих.
2. Парсинг XML у staging-таблиці (повторно відтворює структуру).
3. Нормалізація в `site_*` таблиці.
4. Матчінг (SKU → normalized SKU → name → regex search) з записом у `product_match`.
   - Нерозпізнані позиції: проганяємо через LLM-пошук/семантичний матч.
5. Двосторонній експорт/синхронізація назад на сайт: формування YML/CSV з маплених продуктів.

## Рішення (підтверджено)

- Каталог сайту зберігаємо в цій же БД (варіант 1), окрема група таблиць / schema `site_catalog`.
- Політика матчінгу: SKU → normalized SKU → name → regex search; решта — LLM.
- Двосторонній експорт потрібен вже на цьому етапі.

## Політика матчінгу

### Priority Order:

1. **SKU exact match** - найпріоритетніший
2. **Normalized SKU match** - після нормалізації (remove spaces, lowercase)
3. **Name exact match** - повна назва
4. **Regex search** - для pattern-based матчінгу
5. **Semantic search** - LLM-assisted для решти

## План робіт

1. Узгодити варіант архітектури та мапу полів із XML
2. Спроєктувати SQL-міграцію для `site_*` таблиць + оновити ARCHITECTURE.md
3. Додати loader/transformer для XML, імпорт у raw/staging
4. Реалізувати match-процес (SQL + Python) та базові звіти якості

## Definition of Done

- [ ] Окрема схема `site_catalog` з таблицями raw/staging/normalized/matching
- [ ] XML importer у Staging layer
- [ ] Normalization pipeline
- [ ] Match process з 5-level priority
- [ ] LLM fallback для unbeaten products
- [ ] Двосторонній export (back to site)
- [ ] Базові звіти якості та мониторинг