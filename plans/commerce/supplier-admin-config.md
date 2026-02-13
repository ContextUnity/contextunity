# Plan: Supplier Configuration in Django Admin

## 🎯 Goal

Перенести налаштування постачальників (fetchers, transformers, credentials) з TOML-файлів у Django Admin, щоб:
1. Можна було керувати постачальниками через UI
2. Зберігати credentials (cookies, tokens) в БД безпечно
3. Не потрібно було редагувати код для додавання нових постачальників
4. Traverse та інші проекти могли використовувати спільну базу

---

## 📋 Tasks

### Phase 1: Models for Supplier Configuration

- [ ] **1.1** Розширити модель `Dealer` полями конфігурації:
  ```python
  class Dealer(models.Model):
      code = models.CharField(max_length=50, unique=True)
      name = models.CharField(max_length=255)
      is_active = models.BooleanField(default=True)
      
      # Configuration
      config_json = models.JSONField(default=dict, blank=True)  # Generic config storage
      notes = models.TextField(blank=True)  # Admin notes
      
      # Scheduling
      fetch_schedule = models.CharField(max_length=50, blank=True)  # Cron expression
      last_fetch_at = models.DateTimeField(null=True)
      last_transform_at = models.DateTimeField(null=True)
  ```

- [ ] **1.2** Створити модель `DealerSource` для джерел даних:
  ```python
  class DealerSource(models.Model):
      dealer = models.ForeignKey(Dealer, on_delete=models.CASCADE, related_name="sources")
      source_id = models.CharField(max_length=50)  # e.g., "stock", "bike_and_outdoor"
      source_type = models.CharField(max_length=20)  # http, imap, api, scraper
      url = models.URLField(blank=True)
      file_format = models.CharField(max_length=10, default="xlsx")
      currency = models.CharField(max_length=3, default="UAH")
      brands_filter = ArrayField(models.CharField(max_length=100), default=list)
      category_whitelist = models.JSONField(default=dict)
      category_blacklist = models.JSONField(default=dict)
      is_active = models.BooleanField(default=True)
      
      # Column mapping for transformer
      column_mapping = models.JSONField(default=dict)  # {"sku": "Артикул", "name": "Назва", ...}
      
      class Meta:
          unique_together = ("dealer", "source_id")
  ```

- [ ] **1.3** Створити модель `DealerCredential` для зберігання секретів:
  ```python
  class DealerCredential(models.Model):
      dealer = models.ForeignKey(Dealer, on_delete=models.CASCADE, related_name="credentials")
      key = models.CharField(max_length=50)  # e.g., "cookie", "api_token", "password"
      value = models.TextField()  # Encrypted value
      expires_at = models.DateTimeField(null=True, blank=True)
      updated_at = models.DateTimeField(auto_now=True)
      
      class Meta:
          unique_together = ("dealer", "key")
      
      def is_expired(self) -> bool:
          if not self.expires_at:
              return False
          return timezone.now() > self.expires_at
  ```

### Phase 2: Django Admin Interface

- [ ] **2.1** Створити `DealerAdmin` з inline для sources та credentials:
  ```python
  class DealerSourceInline(admin.TabularInline):
      model = DealerSource
      extra = 0
  
  class DealerCredentialInline(admin.TabularInline):
      model = DealerCredential
      extra = 0
      readonly_fields = ["updated_at"]
  
  @admin.register(Dealer)
  class DealerAdmin(admin.ModelAdmin):
      list_display = ["code", "name", "is_active", "last_fetch_at", "sources_count"]
      list_filter = ["is_active"]
      search_fields = ["code", "name"]
      inlines = [DealerSourceInline, DealerCredentialInline]
  ```

- [ ] **2.2** Додати action для запуску fetch/transform з адмінки:
  ```python
  @admin.action(description="Fetch data from selected dealers")
  def fetch_data(modeladmin, request, queryset):
      for dealer in queryset:
          run_harvester_fetch.delay(dealer.id)  # Celery task
      messages.success(request, f"Started fetch for {queryset.count()} dealers")
  ```

- [ ] **2.3** Додати custom view для перегляду credentials (Shambala cookie status):
  - Показати статус expiration
  - Форма для оновлення cookie

### Phase 3: Migration from TOML

- [ ] **3.1** Створити management command `migrate_toml_configs`:
  ```python
  # python manage.py migrate_toml_configs --dir projects/traverse/harvester/config
  ```
  Читає всі TOML файли і створює відповідні записи в БД.

- [ ] **3.2** Оновити `load_supplier_config()` для fallback:
  1. Спочатку шукає в БД (DealerSource)
  2. Якщо не знайдено — шукає TOML файл
  3. Merge: БД має пріоритет над TOML

### Phase 4: Dynamic Fetcher/Transformer Selection

- [ ] **4.1** Реєстр fetchers з автодетектом:
  ```python
  FETCHER_REGISTRY = {
      "http": HttpFetcher,
      "imap": ImapFetcher,
      "shambala": ShambalaFetcher,  # Special case with cookie auth
      # etc.
  }
  ```

- [ ] **4.2** Generic transformer з column_mapping з БД:
  - Якщо `column_mapping` заповнений в `DealerSource` → використовує `XlsxTransformer`
  - Якщо потрібен custom transformer → `transformer_class` field з вибором

- [ ] **4.3** Plugin system для custom fetchers/transformers:
  ```python
  # В проекті Traverse:
  # projects/traverse/harvester/plugins/shambala_fetcher.py
  
  from src.harvester.registry import register_fetcher
  
  @register_fetcher("shambala")
  class ShambalaFetcher(BaseFetcher):
      ...
  ```

### Phase 5: Shambala Cookie Management

- [ ] **5.1** Перенести логіку cookie з файлу в `DealerCredential`:
  ```python
  def get_shambala_cookie(dealer: Dealer) -> tuple[str, datetime | None]:
      cred = dealer.credentials.filter(key="session_cookie").first()
      if not cred:
          raise ValueError("Shambala cookie not configured")
      return cred.value, cred.expires_at
  
  def update_shambala_cookie(dealer: Dealer, cookie: str, expires: datetime):
      DealerCredential.objects.update_or_create(
          dealer=dealer,
          key="session_cookie",
          defaults={"value": cookie, "expires_at": expires}
      )
  ```

- [ ] **5.2** Додати CLI/Admin action для оновлення cookie:
  ```bash
  python manage.py update_dealer_cookie shambala --key session_cookie --value "abc123" --expires "2025-12-25"
  ```

- [ ] **5.3** Додати notification при expiring cookies (signal або scheduled check)

---

## 📅 Roadmap for Advanced UI (Future Phase)

Based on "Full Dealer Management" vision:

1.  **Visual Mapping Editor**:
    *   Drag-and-drop interface for mapping source columns (Excel/CSV headers) to System Fields.
    *   Live preview of transformation results.

2.  **LLM-Assisted Config**:
    *   Upload a sample file, and LLM suggests the mapping automatically.
    *   "Auto-detect" button in Admin.

3.  **Detailed Stats**:
    *   Visual dashboard for "Product Coverage" (Raw / Normalized / Matched / Ignored).
    *   Success/Fail metrics per run.

---

## 📊 Database Schema Changes

```sql
-- New tables
CREATE TABLE harvester_dealer_source (...);
CREATE TABLE harvester_dealer_credential (...);

-- Dealer extensions
ALTER TABLE harvester_dealer ADD COLUMN config_json JSONB DEFAULT '{}';
ALTER TABLE harvester_dealer ADD COLUMN fetch_schedule VARCHAR(50);
ALTER TABLE harvester_dealer ADD COLUMN last_fetch_at TIMESTAMP;
ALTER TABLE harvester_dealer ADD COLUMN last_transform_at TIMESTAMP;
```

---

## 🔄 Migration Path

1. **Day 1-2**: Implement models (Phase 1)
2. **Day 3**: Admin interface (Phase 2)  
3. **Day 4**: TOML migration script (Phase 3)
4. **Day 5**: Dynamic fetcher/transformer (Phase 4)
5. **Day 6**: Shambala specifics (Phase 5)
6. **Day 7**: Testing & documentation

---

## 🎯 Success Criteria

- [ ] Можна додати нового постачальника через Django Admin без редагування коду
- [ ] Shambala cookie зберігається в БД з expiration tracking
- [ ] Старі TOML конфіги мігровані в БД
- [ ] Harvest працює з конфігами з БД
- [ ] Документація оновлена
