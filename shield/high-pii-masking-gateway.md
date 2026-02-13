# PII Masking Gateway (Business-Agnostic)

**Status:** PHASE 1 DONE
**Complexity:** HIGH
**Пакет:** `contextshield`
**Оновлено:** 2026-02-10

## Проблема

Проекти ContextUnity (medical_analyst, contextcommerce, та ін.) потребують безпечно передавати дані в хмарні LLM, не розкриваючи PII (Personally Identifiable Information). Потрібен **агностичний** модуль маскування, який:

1. Не знає про бізнес-логіку конкретного проекту (не знає що таке "лікар" чи "товар")
2. Приймає **конфігурацію** колонок/полів від споживача
3. Забезпечує **консистентне** маскування (однакове значення → однаковий токен)
4. Забезпечує **безпечне** зберігання mapping table
5. Забезпечує **аудит** кожної операції маскування/де-маскування

## Поточний стан

ContextShield вже має:
- Presidio PII detection (planned) — `plans/shield/README.md`
- RAG security hardening — `plans/shield/high-rag-chatbot-security-hardening.md`
- Enterprise compliance suite — `plans/shield/high-enterprise-compliance-suite.md`

**PII Masking Gateway** — це новий компонент, який доповнює Presidio detection **активним маскуванням** з mapping table.

## Принцип "Sandwich Architecture"

```
┌────────────────────────────┐
│      Consumer Project      │  ← medical_analyst, contextcommerce, etc.
│  (knows column semantics)  │
└────────────┬───────────────┘
             │ column_rules = {"ПІБ лікаря": "doctor", "Код пацієнта": "patient"}
             ▼
┌────────────────────────────┐
│     contextshield          │  ← агностичний пакет
│  ┌──────────────────────┐  │
│  │ PIIMasker.mask()      │  │  Input:  DataFrame + rules
│  │                       │  │  Output: Masked DataFrame (tokens)
│  └──────────┬───────────┘  │
│             │               │
│  ┌──────────▼───────────┐  │
│  │ MappingStore          │  │  SQLite / PostgreSQL
│  │ (encrypted values)    │  │  session-isolated
│  └──────────┬───────────┘  │
│             │               │
│  ┌──────────▼───────────┐  │
│  │ PIIUnmasker.unmask()  │  │  Input:  Text with tokens
│  │                       │  │  Output: Text with real values
│  └──────────────────────┘  │
│                             │
│  ┌──────────────────────┐  │
│  │ PostMaskScanner       │  │  Validates no PII leaked through
│  │ (optional, Presidio)  │  │
│  └──────────────────────┘  │
└────────────────────────────┘
             │
             ▼
┌────────────────────────────┐
│        LLM Cloud           │  ← Бачить тільки токени
│  (OpenAI / Anthropic)      │
└────────────────────────────┘
```

---

## Публічний API

### Core Classes

```python
from contextshield.masking import PIIMasker, PIIUnmasker, MappingStore
from contextshield.masking import MaskingConfig, EntityRule

# --- Configuration (provided by consumer) ---

config = MaskingConfig(
    column_rules={
        "Медичний працівник": EntityRule(entity_type="doctor", prefix="DOC"),
        "Код пацієнта": EntityRule(entity_type="patient", prefix="PAT"),
        "ID епізоду": EntityRule(entity_type="episode", prefix="EPI"),
    },
    drop_columns=["РНОКПП", "Дата народження"],
    transform_columns={
        "Вік": "age_bucket",  # 23 → "20-29"
    },
    token_style="random_hex",  # "random_hex" | "sequential" | "uuid"
)

# --- Masking ---

store = MappingStore(
    backend="sqlite:///mappings.db",
    session_id="nszu-2025-q4",
    encryption_key=KEY,  # Fernet key, loaded from env/file
)

masker = PIIMasker(store=store, config=config)
masked_df = masker.mask_dataframe(df)

# --- Optional: Post-mask validation ---
from contextshield.masking import PostMaskScanner

scanner = PostMaskScanner(known_values=store.get_all_real_values_hashed())
leaks = scanner.scan_dataframe(masked_df)
if leaks:
    raise PIILeakageError(f"PII found in masked data: {leaks}")

# --- Unmasking ---

unmasker = PIIUnmasker(store=store)
clean_text = unmasker.unmask_text(llm_response_text)
clean_dict = unmasker.unmask_dict(llm_response_dict)  # recursive
```

### MappingStore Interface

```python
class MappingStore(Protocol):
    """Agnostic storage for PII ↔ token mappings."""

    def get_or_create_token(
        self, real_value: str, entity_type: str, prefix: str
    ) -> str:
        """Return existing token or create new one. Consistent within session."""

    def resolve_token(self, token: str) -> str | None:
        """Return real value for token, or None."""

    def resolve_all_tokens(self, text: str) -> str:
        """Find and replace all tokens in text with real values."""

    def get_session_stats(self) -> dict:
        """Return counts per entity_type."""

    def destroy_session(self) -> None:
        """Permanently delete all mappings for this session."""
```

---

## Модель даних (MappingStore)

### SQLite Schema (Phase 1)

```sql
CREATE TABLE IF NOT EXISTS shield_identity_map (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    real_value_hash TEXT NOT NULL,    -- SHA256(real_value), for lookup
    real_value_enc BLOB NOT NULL,     -- Fernet.encrypt(real_value)
    token TEXT NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(session_id, token),
    UNIQUE(session_id, entity_type, real_value_hash)
);

CREATE INDEX idx_shield_map_lookup
    ON shield_identity_map(session_id, entity_type, real_value_hash);

CREATE INDEX idx_shield_map_token
    ON shield_identity_map(session_id, token);

CREATE TABLE IF NOT EXISTS shield_masking_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    operation TEXT NOT NULL CHECK (operation IN ('mask', 'unmask', 'scan', 'destroy')),
    entity_counts TEXT,              -- JSON: {"doctor": 5, "patient": 120}
    rows_processed INTEGER,
    leaks_detected INTEGER DEFAULT 0,
    performed_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    performed_by TEXT,
    metadata TEXT                     -- JSON: extra context
);
```

### PostgreSQL Schema (Phase 2)

```sql
-- Same structure, but with:
-- - UUID primary keys
-- - JSONB instead of TEXT for entity_counts/metadata
-- - Row-Level Security for multi-tenant isolation
-- - pg_crypto for encryption at DB level (optional, in addition to app-level Fernet)

CREATE TABLE shield_identity_map (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    real_value_hash TEXT NOT NULL,
    real_value_enc BYTEA NOT NULL,     -- Fernet encrypted
    token TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now(),
    UNIQUE(session_id, token),
    UNIQUE(session_id, entity_type, real_value_hash)
);

-- RLS for multi-tenant
ALTER TABLE shield_identity_map ENABLE ROW LEVEL SECURITY;
CREATE POLICY shield_session_isolation ON shield_identity_map
    USING (session_id = current_setting('shield.current_session'));
```

---

## Стратегія генерації токенів

### Вимоги

1. **Консистентність:** те саме значення у тій самій сесії → той самий токен
2. **Унікальність:** різні значення → різні токени
3. **Мінімальне metadata leakage:** LLM не повинен визначити кількість або порядок сутностей
4. **Читабельність для LLM:** токен повинен вказувати на тип сутності (DOC vs PAT)

### Реалізація

```python
import secrets

class TokenGenerator:
    """Generate tokens with configurable style."""

    def generate(self, prefix: str, style: str = "random_hex") -> str:
        match style:
            case "random_hex":
                suffix = secrets.token_hex(2)  # 4 chars, 65536 combinations
                return f"{prefix}_{suffix}"
            case "uuid":
                return f"{prefix}_{secrets.token_hex(6)}"  # 12 chars
            case "sequential":
                # NOT RECOMMENDED for production
                self._counters[prefix] = self._counters.get(prefix, 0) + 1
                return f"{prefix}_{self._counters[prefix]:03d}"
```

**Рекомендація:** `random_hex` як default. `sequential` — лише для debug/dev.

---

## Шифрування real_value

### Вимоги

- Навіть якщо БД вкрадена, реальні значення не можна прочитати
- Ключ шифрування зберігається ОКРЕМО від БД
- Підтримка key rotation

### Реалізація

```python
from cryptography.fernet import Fernet

class EncryptionBackend(Protocol):
    def encrypt(self, plaintext: str) -> bytes: ...
    def decrypt(self, ciphertext: bytes) -> str: ...

class FernetBackend:
    def __init__(self, key: bytes):
        self._fernet = Fernet(key)

    def encrypt(self, plaintext: str) -> bytes:
        return self._fernet.encrypt(plaintext.encode("utf-8"))

    def decrypt(self, ciphertext: bytes) -> str:
        return self._fernet.decrypt(ciphertext).decode("utf-8")

class PlaintextBackend:
    """For development/testing only. NOT for production."""
    def encrypt(self, plaintext: str) -> bytes:
        return plaintext.encode("utf-8")
    def decrypt(self, ciphertext: bytes) -> str:
        return ciphertext.decode("utf-8")
```

**Key management:**
- Dev: `SHIELD_ENCRYPTION_KEY` env var
- Production: Secret Manager / KMS (see `high-enterprise-security-controls.md`)

---

## Post-Mask Scanner (Presidio Integration)

**Мета:** Перевірити, що після маскування DataFrame не містить PII у вільному тексті.

Наприклад, ім'я лікаря "Петренко І.В." може з'явитися в колонці `Деталі виявлених помилок`, яка не була класифікована як PII-колонка.

```python
class PostMaskScanner:
    """Scan masked data for residual PII."""

    def __init__(self, known_values_hashes: set[str] | None = None):
        self.known_hashes = known_values_hashes or set()
        # Optional: Presidio analyzer for unknown PII
        self._presidio = None

    def scan_dataframe(self, df: pd.DataFrame) -> list[PIILeak]:
        leaks = []
        for col in df.select_dtypes(include=["object"]).columns:
            for idx, value in df[col].items():
                if not isinstance(value, str):
                    continue
                # Check 1: known values that leaked
                if self._hash(value) in self.known_hashes:
                    leaks.append(PIILeak(column=col, row=idx, type="known_value"))
                # Check 2: Presidio detection (if available)
                if self._presidio:
                    entities = self._presidio.analyze(value, language="uk")
                    if entities:
                        leaks.append(PIILeak(column=col, row=idx, type="presidio", entities=entities))
        return leaks
```

---

## Файлова структура в contextshield

```
contextshield/
├── src/
│   └── contextshield/
│       ├── __init__.py           # Public exports
│       ├── masking/
│       │   ├── __init__.py       # PIIMasker, PIIUnmasker, MappingStore exports
│       │   ├── masker.py         # PIIMasker class
│       │   ├── unmasker.py       # PIIUnmasker class
│       │   ├── store.py          # MappingStore (SQLite + PostgreSQL)
│       │   ├── tokens.py         # TokenGenerator
│       │   ├── encryption.py     # FernetBackend, PlaintextBackend
│       │   ├── scanner.py        # PostMaskScanner
│       │   ├── config.py         # MaskingConfig, EntityRule
│       │   └── audit.py          # Audit logging
│       ├── validators/           # Existing: prompt injection, jailbreak
│       └── telemetry/            # Existing: OTEL integration
├── tests/
│   └── masking/
│       ├── test_masker.py
│       ├── test_unmasker.py
│       ├── test_store.py
│       ├── test_scanner.py
│       └── test_encryption.py
└── pyproject.toml
```

---

## Фази імплементації

### Phase 1: Core Masking Engine (Week 1) ✅ DONE

- [x] `TokenGenerator` з `random_hex` стратегією
- [x] `MappingStore` з SQLite backend
- [x] `FernetBackend` для шифрування
- [x] `PIIMasker.mask_dataframe()` — column-based masking
- [x] `PIIMasker.mask_text()` — regex-based text masking
- [x] `PIIUnmasker.unmask_text()` — regex-based token replacement
- [x] `PIIUnmasker.unmask_dict()` — recursive dict/list traversal
- [x] `masking_audit` table writing
- [x] Unit tests (72 passed)

### Phase 2: Safety & Validation (Week 2)

- [ ] `PostMaskScanner` — hash-based known value detection
- [ ] `MaskingConfig` — YAML/JSON-driven configuration
- [ ] Column transforms (age bucketing, date rounding)
- [ ] Drop columns functionality
- [ ] `session.destroy()` — secure session cleanup

### Phase 3: PostgreSQL & Enterprise (Week 3-4)

- [ ] PostgreSQL backend for `MappingStore`
- [ ] Row-Level Security for multi-tenant
- [ ] Presidio integration in `PostMaskScanner`
- [ ] Key rotation support
- [ ] Integration with ContextShield audit trail (ClickHouse)

---

## Безпека (Invariants)

1. **Real values NEVER appear in logs** — use `safe_log_value()` from `contextcore`
2. **Encryption is mandatory in production** — `PlaintextBackend` raises warning
3. **Session isolation is enforced** — different sessions cannot see each other's mappings
4. **Audit trail is append-only** — no DELETE on `masking_audit`
5. **Token regex is strict** — `^[A-Z]{2,5}_[a-f0-9]{4,12}$` to prevent false positives in unmask

---

## Тестування

### Unit Tests
```python
def test_mask_consistency():
    """Same input → same token within a session."""

def test_mask_uniqueness():
    """Different inputs → different tokens."""

def test_unmask_roundtrip():
    """mask(x) → unmask(mask(x)) == x."""

def test_session_isolation():
    """Session A's tokens are not visible in Session B."""

def test_encrypted_storage():
    """real_value_enc is not readable without key."""

def test_post_mask_scanner_detects_leak():
    """Scanner catches PII that leaked into non-PII column."""

def test_drop_columns():
    """Specified columns are removed from output."""

def test_age_bucketing():
    """Age 23 → '20-29'."""
```

### Integration Tests
- Full pipeline: mask → serialize → (mock LLM) → unmask → verify
- PostgreSQL backend with RLS

---

## Споживачі (Consumers)

| Проект | Використання |
|--------|-------------|
| `medical_analyst` | Маскування звітів НСЗУ перед LLM аналізом |
| `contextcommerce` | Маскування клієнтських даних в AI Copilot |
| `pinkpony` | Маскування джерел новин (якщо потрібно) |
| Будь-який новий проект | Імпортує `contextshield.masking` як залежність |

---

## Залежності

### Обов'язкові
- `cryptography` — Fernet encryption
- `pandas` — DataFrame operations (optional, for masker)

### Опціональні
- `presidio-analyzer` — PII detection у вільному тексті
- `asyncpg` / `psycopg` — PostgreSQL backend

---

## Зв'язки з іншими планами

| План | Зв'язок |
|------|---------|
| `plans/shield/README.md` | Загальний огляд ContextShield |
| `plans/shield/high-enterprise-compliance-suite.md` | HIPAA/GDPR compliance, audit trail |
| `plans/shield/high-enterprise-security-controls.md` | KMS key management для encryption |
| `plans/shield/high-secrets-encryption-posture.md` | Secrets management для encryption keys |
| `plans/commerce/mid-security-shield-integration.md` | Приклад інтеграції Shield у Django проект |
| `projects/medical_analyst/medical_analyst.md` | Перший споживач PII Masking Gateway |
