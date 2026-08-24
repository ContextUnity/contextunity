# Commerce PIM channel I/O + Horoshop adapter

## Delivery

Окремий worktree `commerce-connector-horoshop` від гілки **forge** (у monorepo зараз немає гілки з точною назвою `forge`; перед `git worktree add` підтвердити SHA: `forge-code-map-reliability` vs `platform/forge-introduction` vs remote). **Не** робити цей зріз у `cu489-architecture-repair`.

Два репозиторії, два changed set:

1. **contextunity** (`extensions/commerce`) — PIM I/O, registry, Horoshop adapter.
2. **traverse** (`projects/traverse`) — профіль інстанса, видалення локального HTTP-клієнта.

## Що змінилось у моделі (критичне)

Раніше в плані «Transport» звучав як офіційний JSON магазину. Це **неправильно**.

| Шар | Чий контракт | Що всередині |
|---|---|---|
| **PIM I/O** | Commerce, платформо-сліпий | `capabilities()`, `pull(layers)`, `push(envelope)` — лише канонічні шари |
| **Adapter** | First-party в Commerce (`horoshop`) | HTTP каси, token, wire DTO, native map, проекції |
| **Instance** | Traverse toml + env | `adapter=horoshop`, `base_url`, `login_env`/`password_env`, locales, flags проекцій |

`base_url` і імена env — **конфіг адаптера**, не поля PIM API. PIM ніколи не бачить `/api/auth/` чи `article`.

```mermaid
flowchart TB
  subgraph sources [Canonical sources]
    Oscar[Oscar PIM]
    Wiki[Wiki Brand Technology Catalog]
    Dealer[DealerProduct harvest]
  end
  subgraph pimIo [Commerce PIM I/O]
    Assemble[assemble envelope]
    Cap["capabilities()"]
    Push["push(envelope)"]
    Pull["pull(layers)"]
  end
  subgraph adapter [Horoshop adapter internals]
    Native[native layer writers]
    Proj[named projections]
    Http[Horoshop HTTP]
  end
  Oscar --> Assemble
  Wiki --> Assemble
  Dealer --> Assemble
  Assemble --> Push
  Cap --> Push
  Push --> Native
  Push --> Proj
  Native --> Http
  Proj --> Http
  Http --> Shop["store domain /api/..."]
  Pull --> Http
```

Наступна каса (Shopify) = новий адаптер під **той самий** PIM I/O. Нового import/export API Commerce немає.

## PIM I/O (платформо-сліпий)

Публічний протокол (Pydantic L4, `frozen=True`, `extra="forbid"`, без `Any`):

```python
class Channel(Protocol):
    channel_id: str
    def capabilities(self) -> CapabilityManifest: ...
    def pull(self, *, layers: frozenset[Layer], cursor: SyncCursor | None = None) -> PullResult: ...
    def push(self, envelope: LayerEnvelope) -> PushResult: ...
```

Резолв: `registry.resolve(adapter_id, profile) -> Channel`. Викликачі (Huey, admin, CLI) залежать тільки від `Channel`.

### Layers (enum, закритий)

Вирівняні на живі моделі, не нова онтологія:

- `identity` — `Product.upc`, parent UPC, `structure`
- `characteristics` — `ProductAttributeValue` + i18n
- `description` — HTML + i18n
- `images` — `ProductImage` / gallery
- `seo` — meta, slug
- `stock_price` — `StockRecord`, sale, `is_public`
- `technologies_materials` — wiki `Technology` на товарі
- `brand` — wiki `Brand`
- `brand_catalog` — wiki `BrandCatalogPage` path
- `wiki` — тіло Brand/Technology pages (outbound optional)
- `dealer` — harvester `DealerProduct` (inbound; не об’єкт вітрини)

Oscar — SSoT зібраного SKU. Wiki і dealer **наповнюють** envelope. Оновлення = dirty-шари, не `sync_products()`.

### CapabilityManifest

Queryable **до** I/O. На кожен член `Layer`:

- `mode`: `native` | `projected` | `unsupported`
- `directions`: `pull` | `push` | `both`
- projected: `into: Layer`, `transform_id: str`, `round_trip`: `lossless` | `lossy` | `none`
- `unsupported_policy`: `omit` | `fail_closed` (профіль може лише звузити native→omit, не вигадати новий mode)

Невідомий шар або незадекларована проекція при `fail_closed` — помилка, не тихий drop.

`HoroshopSyncConfig` (вже в harvester) = **які шари/проекції в цьому прогоні**, не URL/пароль.

### Envelope

Канонічні типи Commerce (`upc`, i18n `uk`/`en`, qty, technology ids). Жодних `article`, `presence`, `title.ua` у PIM I/O.

Assemble: Oscar + wiki + dealer → `LayerEnvelope`. Apply pull: envelope → шар-власник (characteristics у catalogue, brand у wiki). Dealer **не** пишеться з вітрини в `DealerProduct` у v1 (inbound harvest only).

## Horoshop adapter (реалізація каси)

Пакет `contextunity.commerce.channels.horoshop` імплементує `Channel`. Усе нижче **приватне**.

### Connection profile (не PIM)

- `base_url` (або `url_env`)
- `login_env`, `password_env` — резолв з `os.environ`, fail-closed якщо порожньо
- `locales`: PIM `uk`→ wire `ua`, `en`→`en`
- `projections.technologies_materials: bool`, `projections.brand_catalog: bool`

Секрети тільки в env. Toml тримає імена змінних.

### HTTP (внутрішній клієнт)

Офіційний path-based API (дока Traverse):

- `POST {base}/api/auth/` `{login, password}` → `response.token`, TTL 600s, refresh ~540s **через timedelta**, не `datetime.replace(second=…)`
- `POST {base}/api/catalog/export/` / `import/` з `token` у JSON body
- `POST {base}/api/pages/export/` для дерева категорій, якщо потрібен pull `identity` категорій як окремий job — категорії лишаються PIM catalogue, не шар SKU envelope; категорійний pull — окремий метод адаптера **поза** SKU `Channel` або шар `identity` тільки для SKU. **v1 SKU Channel не експортує дерево категорій через ті самі 11 layers**; категорії — `HoroshopChannel.pull_catalog_tree()` як додатковий порт адаптера, який PIM bind мапить у `Category.external_id`. Це не частина універсального SKU envelope.

Один стиль URL. Не змішувати RPC `{base}/api/` + `"method": "auth"` з path-based.

Cookie Admin API / `PHPSESSID` — **не** v1.

### Manifest v1

| Layer | mode | direction | notes |
|---|---|---|---|
| identity, characteristics, description, images, seo, stock_price | native | both | wire: article, characteristics, HTML, images, seo_*, price/presence |
| brand | native | both | рядок назви, не wiki page |
| technologies_materials | projected | push (pull lossy) | `into=description`, `technologies_to_description_html` |
| brand_catalog | projected | both якщо ключ зарезервований | `into=characteristics`, `brand_catalog_to_characteristic`, lossless |
| wiki | unsupported | — | omit |
| dealer | unsupported | — | omit; harvest inbound only |

Проекція вимикається профілем → шар трактується як unsupported/omit для цього інстанса, маніфест інстанса = base manifest ⊕ profile flags.

### Native map (приклади)

- `identity.upc` → `article`; `parent_upc` → `parent_article`
- `stock_price` → `price` / `price_old` (sale < retail), `presence` з profile labels, `display_in_showcase` ← `is_public`
- `description` + locales → `description.ua` / `.en`
- `brand` → `brand` string

### Projections (іменовані, тестовані)

`technologies_to_description_html`: append `<section data-cu-layer="technologies">…</section>` (або profile template). Pull: не парсити технології з довільного HTML; якщо маркера немає — `round_trip=lossy`.

`brand_catalog_to_characteristic`: ключ з профілю (default `brand_catalog`), значення path `"Одяг / Куртки"`. Pull читає той самий ключ → wiki placement apply — `lossless`.

Transforms живуть у адаптері (знають Horoshop wire), реєструються за `transform_id`. PIM I/O викликає їх лише через маніфест, не імпортує Horoshop DTO.

### Push/pull internally

```text
push(envelope):
  for layer in envelope.dirty:
    spec = manifest.layer(layer) ⊕ profile
    native → writer
    projected → PROJECTIONS[transform_id]
    unsupported → omit | fail_closed
  POST /api/catalog/import/  {token, products:[wire]}

pull(layers):
  GET-equivalent export batches
  native reverse → envelope
  projected reverse only if lossless / tagged
  never invent Technology from untagged description
```

## Traverse instance

```toml
[channels.storefront]
adapter = "horoshop"
base_url = "https://traverse.com.ua"
login_env = "HOROSHOP_LOGIN"
password_env = "HOROSHOP_PASSWORD"

[channels.storefront.locales]
uk = "ua"
en = "en"

[channels.storefront.projections]
technologies_materials = true
brand_catalog = true
```

- Видалити `src/traverse/connectors/horoshop/client.py` і дубль `pim/connectors/client.py`.
- `HoroshopConnector` → `registry.resolve(...)` + опційні **хуки** (signature matching, abstract parents) на apply pull — не HTTP.
- `HOROSHOP_PUSH_HANDLER` → job, що assemble envelope + `channel.push`.
- `push_products.py` зникає або стає one-liner.
- Адаптер **не** імпортує `traverse.*`.

Реєстрація: Horoshop `AppConfig` у `COMMERCE_INSTALLED_APPS` ([`django.py`](extensions/commerce/src/contextunity/commerce/django.py)). Traverse лише вмикає профіль.

## Розклад коду (ліміт 400 рядків/файл)

```
extensions/commerce/src/contextunity/commerce/
  channels/
    __init__.py          # re-export Channel, Layer, registry.resolve
    layers.py            # Layer enum
    envelope.py          # LayerEnvelope + layer payloads
    capabilities.py      # CapabilityManifest, LayerSpec
    protocol.py          # Channel Protocol, PullResult, PushResult, SyncCursor
    registry.py          # resolve(adapter_id, profile)
    profile.py           # AdapterInstanceProfile (env names, not secrets)
    assemble.py          # Oscar+wiki+dealer → envelope
    apply.py             # envelope → Oscar/wiki
    horoshop/
      __init__.py        # register "horoshop"
      apps.py            # AppConfig.ready → registry
      channel.py         # HoroshopChannel implements Channel
      manifest.py        # HOROSHOP_MANIFEST
      http.py            # auth, catalog export/import, pages
      native.py          # layer ↔ wire writers/readers
      projections.py     # named transforms
      wire.py            # Pydantic wire DTOs (article, token, status)
  connectors/            # existing BaseConnector: thin facade or deprecate after bind
```

Прибрати production path: [`modules/sync/adapters/horoshop.py`](extensions/commerce/src/contextunity/commerce/modules/sync/adapters/horoshop.py) (`HOROSHOP_API_KEY` + Bearer `/products`). [`plugins/harvester_traverse`](extensions/commerce/plugins/harvester_traverse/) — приклад toml-профілю або delete.

Існуючий [`connectors/base.py`](extensions/commerce/src/contextunity/commerce/connectors/base.py) `sync_{operation}` — не розширювати; нові викликачі йдуть у `channels.Channel`. Facade для CLI Traverse може делегувати в Channel, щоб не ламати команди одним bang.

## Зрізи

1. **Contract** — `Layer`, envelope, manifest, `Channel` protocol, registry; тести що кожен шар enum присутній у Horoshop manifest.
2. **Horoshop HTTP** — внутрішній клієнт, mock httpx: auth OK/ERROR, token reuse, export pagination, import несе `article`+`token`; без credentials → fail-closed.
3. **Native SKU map** — identity, stock_price, description, characteristics, images, seo, brand name; round-trip тести PIM envelope ↔ wire ↔ envelope.
4. **Projections** — technologies→description, brand_catalog→characteristic; lossless vs lossy pull; profile flag off → omit.
5. **Assemble/apply** — Oscar+wiki; dealer не в import payload; `HoroshopSyncConfig` вибирає шари.
6. **Traverse retarget** — toml profile, delete local client, push handler; хуки signatures optional.
7. **Docs** — `extensions/commerce/AGENTS.md` + короткий channels README; Traverse README — лише профіль.

## Тести (вузькі)

- Manifest: усі `Layer` мають spec; projected має `into`+`transform_id`.
- PIM I/O не містить ключів `article`/`token`/`presence` у envelope types.
- Import payload не містить полів `DealerProduct`.
- Projection tests як contract-seam (незалежний автор від http.py, якщо новий тест).
- Без live Horoshop у default pytest; live — opt-in окремо.

## Не в v1

Cookie admin API, замовлення, вебхуки, Shopify adapter, парсинг технологій з опису без маркера, перенос 1200 рядків `sync_products.py` as-is, категорійне дерево як SKU layer.

## Інваріанти

- PIM I/O не імпортує `channels.horoshop.http` / wire types.
- Адаптер не імпортує `traverse.*`.
- Traverse не відкриває httpx на Horoshop.
- Секрети не в git/toml.
- Dealer feed → вітрина лише через канонічні PIM-шари.
- Файли ≤400 рядків; split по authority (protocol / assemble / http / native / projections), не `utils.py`.
