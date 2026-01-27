# **ContextUnity Ecosystem: Full Design Document v8.0**

## **1\. Візія та Філософія (The Soul of Unity)**

**ContextUnity** — це не просто фреймворк, а модульна екосистема для побудови автономних AI-систем (building autonomous AI systems). Ми переходимо від концепції "чат-бота" до концепції цифрової сутності, що володіє пам'яттю, волею та інтегрована у фізичний і цифровий простір користувача.

### **Ключові принципи:**

* **Unity (Єдність):** Гармонія між компонентами. "Джин" стає продовженням вашого інтелекту.  
* **The Single-File Mandate:** Можливість реалізувати "Другий мозок" або "Асистента" локально в одному Python/JS файлі, імпортуючи відповідні SDK.  
* **Observability by Design:** Повна прозорість через протокол **ContextUnit**. Кожен крок, кожен токен і кожна мілісекунда затримки фіксуються.  
* **Hybrid Business Logic:** Поєднання гнучкості мікросервісів з надійністю Django-центричного ядра для торгівлі.  
* **Spatial & Voice Native:** Орієнтація на природні інтерфейси (голос) та просторову візуалізацію даних (3D/VR-середовища) через AG-UI.

## 

## **2\. Деталізація Сервісів та Технічний Стек**

### **⚛️ ContextCore (The Kernel)**

* **URL:** contextcore.dev | **Repo:** contextunity/contextcore  
* **Роль:** Спільна бібліотека типів, контрактів gRPC та **Telemetry SDK**.  
* **Технічні деталі:**  
  * **ContextUnit SDK:** Головний клас даних для обміну інформацією (атом системи).  
  * **Common Config:** Pydantic-валідатори для уніфікації налаштувань (LOG\_LEVEL, REDIS\_URL, API Keys) у всіх продуктах.  
  * **Crypto Primitives:** Стандартизовані алгоритми (AES-256-GCM) для сумісності між Go (Zero) та Python (Router) модулями.  
  * **gRPC Protos:** Визначення "залізних" контрактів для прямого зв'язку між сервісами (Mesh).

### **🔌 ContextRouter (The Gateway & Negotiator)**

* **URL:** contextrouter.dev | **Repo:** contextunity/contextrouter  
* **Роль:** Публічний AI Gateway, балансувальник навантаження, платіжний вузол, **MCP Client** та **Graph Builder**.  
* **Технічні деталі:**  
  * **Stack:** FastAPI / Litestar \+ Redis (Semantic Cache).  
  * **Storage:** PostgreSQL + pgvector для knowledge store (міграція з Vertex AI).  
  * **Knowledge Graph:** Інтеграція з **Cognee** для GraphRAG та extraction.  
  * **Voice I/O:** Google Voice Personal Assistant з STT/TTS для персонального RAG асистента.  
  * **Memory Architecture:** 5-layer memory system (Semantic, Episodic, Entity, Procedural, Working).  
  * **Plugin System:** Розширювана архітектура для графів, агентів та інструментів.  
  * **API Connectors:** Уніфіковані конектори до різних Model & Data провайдерів.  
  * **A2A (Agent-to-Agent):** Протокол переговорів. Перевіряє підписи та виставляє рахунок через Lightning Network (LNURL) або Stripe.  
  * **Unit Converters:** Адаптація OpenAI, Anthropic, Gemini та локальних LLM під стандарт ContextUnit.  
  * **WebSocket Architecture:** Real-time communication для AG-UI та live updates.

### **🏗️ ContextWorker (The Heavy Lifter)**

* **URL:** contextworker.dev | **Repo:** contextunity/contextworker  
* **Роль:** Виконавець фонових задач, оркестратор довгих процесів, пісочниця коду та **Agents Runtime**.  
* **Технічні деталі:**  
  * **Stack:** Python \+ **Temporal.io** (Durable Workflows).  
  * **Heavy Tasks:** Обробка великих даних, скрапінг, тривалі обчислення.  
  * **Cron:** Планувальник періодичних задач (щотижневі звіти, нічний скрапінг).  
  * **Code Interpreter:** Ізольоване середовище (Temporal.io) для виконання коду.

### **🛒 ContextCommerce (The Platform & Agent Host)**

* **URL:** contextcommerce.dev | **Repo:** contextunity/contextcommerce  
* **Роль:** Центральна платформа торгівлі (Django \+ Oscar \+ Wagtail). База бізнес-логіки.  
* **Агенти (The Squad):**  
  * **Overlord:** Диспетчер та стратег. Вирішує, яких агентів залучити.  
  * **Matcher:** Майстер ідентифікації товарів (використовує Brain).  
  * **Lexicon:** Дослідник (Perplexity-style) та копірайтер.  
  * **Mutator:** Архітектор патчів даних. Виконує безпечне оновлення атрибутів.  
  * **Gardener:** Куратор графа знань. Слідкує за зв'язками в пам'яті.  
  * **Harvester:** Модуль ETL. Завантажує стоки, прайси постачальників (напр. Хорошоп API).  
* **Інтерфейс:** AG-UI для візуального підтвердження патчів та агентного оновлення товарів у графі.

### **🧠 ContextBrain (SmartMemory & Intelligence)**

* **URL:** contextbrain.dev | **Repo:** contextunity/contextbrain  
* **Роль:** Векторна пам'ять, **Knowledge Graph RAG** та MCP Server.  
* **Технічні деталі:**  
  * **Stack:** LanceDB (Embedded) / Qdrant / PostgreSQL + pgvector.  
  * **GraphRAG:** Гібридний підхід (Vector search + Graph знань) з NetworkX для графових операцій.  
  * **Data Ingest Pipeline:** ETL-пайплайни на базі **Unstructured.io** для автоматизованого завантаження та індексації знань (PDF, MD, Notion, тощо).  
  * **Knowledge Graph Extraction:** Автоматизована екстракція знань з документів (NER, relation extraction).  
  * **Agent Memory:** Використання Redis для швидкої короткострокової пам'яті та векторних БД для довгострокової.  
  * **Analytical Worker:** Інтегрований **DuckDB** для SQL-аналітики над гігабайтами XML/Parquet даних (звіти НСЗУ).  
  * **Reflection:** "Journal of Reflection" — шар самонавчання агента на основі історії помилок.  
  * **Spatial Indexer:** Розрахунок 3D-координат (x,y,z) для візуалізації в AG-UI (Force-Directed Graph).

### **🛡️ ContextShield (Security & Audit)**

* **URL:** contextshield.dev | **Repo:** contextunity/contextshield  
* **Роль:** Firewall, **Prompt Protection** та довгостроковий **Audit Trail**.  
* **Технічні деталі:**  
  * **Core:** Rust (через PyO3) для миттєвої фільтрації трафіку (\<1ms).  
  * **Validators:** Prompt Injection (ML-based), PII Detection (Microsoft Presidio), Jailbreak Prevention (heuristic).  
  * **Telemetry:** Export traces via **OpenTelemetry (OTEL)** для інтеграції з observability stack.  
  * **PII Removal:** Автоматичне видалення персональних даних за патернами.  
  * **Audit Logs Autosave:** Автоматичне збереження трейсів у **ClickHouse** (аналітика) або **S3/R2** (архів).

### **🎭 ContextZero (Privacy & Personas)**

* **URL:** contextzero.dev | **Repo:** contextunity/contextzero  
* **Роль:** Проксі анонімізації та **Persona/System Prompt Injection**.  
* **Технічні деталі:**  
  * **Stack:** Go (high-performance proxy) або Python Middleware.  
  * **Crypto:** Ефемерні ключі шифрування **AES-256** в RAM (no disk save).  
  * **Voice Morphing:** DSP-фільтри за допомогою **ffmpeg/sox** pipe для захисту біометрії.  
  * **Persona Engine:** Система визначення та ін'єкції персон для різних контекстів.

### **🔨 ContextWorkshop (The Control Plane)**

* **URL:** contextworkshop.dev | **Repo:** contextunity/contextworkshop  
* **Роль:** IDE, візуальний конструктор пайплайнів та моніторинг.  
* **Технічні деталі:**  
  * **Frontend:** React + **React Flow** для графового редагування.  
  * **Backend:** Python + **Pulumi Automation API** для розгортання інфраструктури.  
  * **Craft Pipelines:** Візуальне створення ланцюжків дій агентів (drag-and-drop).  
  * **Evaluation:** Інтеграція з **Ragas** або **DeepEval** для автоматичного тестування RAG якості.  
  * **QA Testing Environment:** Стенд для тестування логіки агентів перед деплоєм.  
  * **Real-time Debugger:** Live Tail логів та моніторинг.

### **🌐 ContextSpatial (The Immersion Layer)**

* **URL:** contextspatial.dev | **Repo:** contextunity/contextspatial  
* **Роль:** Сутність, що відповідає за **Audio (TTS/STT), VR та AR**.  
* **Технічні деталі:**  
  * **Audio Pipeline:** Real-time voice processing pipeline (STT/TTS) через WebSockets.  
  * **Spatial Anchors:** Розрахунок 3D-координат для Knowledge Graph вузлів (інтеграція з Brain).  
  * **Vision Recognition:** Модуль розпізнавання об'єктів та навколишнього середовища.  
  * **Immersion API:** Рендеринг 3D-активів та просторового звуку (інтеграція з View/TresJS).

### **🖥️ ContextView (Interface SDK)**

* **URL:** contextview.dev | **Repo:** contextunity/contextview  
* **Роль:** Фронтенд-конструктор (Nuxt 3) для створення Chatbot та Audio/VR інтерфейсів.  
* **Технічні деталі:**  
  * **Stack:** Nuxt 3 (Vue.js), Pinia (State), TailwindCSS.  
  * **Spatial:** **TresJS** (Three.js для Vue) для 3D-сцен у браузері/WebXR.  
  * **Audio:** **VAD (Voice Activity Detection)** onnxruntime-web (Silero VAD) для голосового вводу.  
  * **Protocols:** **AG-UI** (WebSocket events for graph updates) для real-time оновлень графа.  
  * **Component Library:** Переиспользувані UI компоненти для швидкої розробки інтерфейсів.

## 

## **3\. Протокол "ContextUnit" (v3.5)**

Універсальна одиниця обміну інформацією та спостереження.  
{  
  "unit\_id": "uuid-v4",  
  "parent\_unit\_id": "uuid-v4 (optional)",  
  "modality": "text | audio | spatial",  
  "payload": {  
    "text": "Знайди ціну на iPhone 15",  
    "spatial\_anchor": { "x": 1.2, "y": 0.5, "z": \-1.0 }  
  },  
  "chain\_of\_thought": \[  
    {"step": "matcher", "action": "vector\_search", "status": "success"}  
  \],  
  "metrics": {  
    "latency\_ms": 450,  
    "cost\_usd": 0.004  
  },  
  "security": { "shield\_verdict": "pass", "pii\_redacted": true }  
}

## **4\. Технічні пайплайни проектів**

1. **SaaS ContextZero:** Request \-\> Zero (Redact) \-\> Router \-\> LLM \-\> Zero (De-redact) \-\> Output.  
2. **Медичний аналітик (НСЗУ):** Reports (XML) \-\> Worker (DuckDB Analysis) \-\> Brain (Store Result) \-\> Router (LLM Summary) \-\> View.  
3. **Ethical Stylist:** Photo \-\> Brain (Vision Description) \-\> Router (Ethical Check) \-\> View (A2UI Style Card).  
4. **Траверс (E-commerce Wiki):** Harvester (завантаження прайсів Хорошоп) \-\> Matcher (ідентифікація) \-\> Lexicon (копірайтинг) \-\> Gardener (оновлення графа в Brain).  
5. **ValuesInAction.ai:** Cron Job \-\> Worker (Fetch Slack Logs) \-\> Brain (Value Comparison) \-\> PDF Report.  
6. **Другий мозок (Second Brain):** Telegram (Voice) \-\> Router (STT) \-\> Worker (Graph Linker) \-\> Brain (Store in Obsidian) \-\> View (Spatial Map).

## **5\. CLI та Інструментарій**

* contextrouter serve — запуск шлюзу.  
* contextbrain index ./docs — векторизація знань.  
* contextworkshop deploy — деплой інфраструктури через Pulumi.  
* contextview dev — запуск UI-середовища.

## **6\. Репозиторії (The Polyrepo Matrix)**

Детальний опис репозиторіїв та їх ліцензій дивіться у файлі **[repositories.md](../unity/repositories.md)**.

| Репозиторій | Тип | Роль | Ліцензія |
| :---- | :---- | :---- | :---- |
| contextcore | Lib | Kernel, Protos, Telemetry | MIT |
| contextrouter | Service | AI Gateway, A2A, Payments | Apache 2.0 |
| contextworker | Service | Compute, Temporal Workflows | MIT |
| contextcommerce | Platform | Django, Agents, Oscar/Wagtail | MIT |
| contextbrain | Service | RAG, SmartMemory, DuckDB | Open Core |
| contextshield | Service | Security (Rust), Audit Trail | Source Avail. |
| contextzero | Service | Privacy, Voice Morphing | MIT |
| contextworkshop | App | IDE, Debugger, Pulumi | Proprietary |
| contextview | Lib | Nuxt SDK, AG-UI, A2UI | MIT |
| contextspatial | Service | Audio, VR, AR | MIT |

## **7\. Організація Планів Розробки**

Всі плани розробки компонентів ContextUnity організовані в директорії `plans/` з розподілом по компонентах:

```
plans/
├── commerce/       # ContextCommerce e-commerce platform
├── router/         # ContextRouter AI gateway
│   ├── core/       # Core functionality (Postgres migration, Voice, etc.)
│   ├── pro/        # Enterprise/Pro features (Memory, Plugins, etc.)
│   └── security/   # Security hardening (moved to shield/)
├── brain/          # ContextBrain RAG engine
├── studio/         # ContextStudio IDE
├── shield/         # ContextShield security layer (centralized security)
├── zero/           # ContextZero privacy/persona services
├── view/           # ContextView frontend SDK
└── net/            # ContextNet networking layer (deferred)
```

### **Конвенція Назв Планів**

Плани мають префікси складності:
- **`low-*`** — Низька складність, швидка реалізація, низький ризик
- **`mid-*`** — Середня складність, потребує планування, помірний ризик
- **`high-*`** — Висока складність, значні зміни, високий ризик/вплив

### **Статуси Планів**- **ACTIVE** — Зараз в роботі
- **READY** — Готовий до реалізації
- **DONE** — Завершено (переміщено в `done/` піддиректорії)
- **DEFERRED** — Відкладено на майбутнє
- **OBSOLETE** — Більше не актуальний (можна видалити)

### **Ключові Рішення по Організації**

1. **ContextShield як Центральний Компонент Безпеки:** Всі плани безпеки з `contextrouter-plan/security/` переміщені в `plans/shield/`, що робить ContextShield центральним компонентом безпеки для всієї екосистеми.

2. **ContextRouter: Core та Pro:** Плани розділені на `core/` (базова функціональність) та `pro/` (enterprise features), що відображає еволюцію від базового gateway до повноцінної enterprise платформи.

3. **ContextCommerce Консолідація:** Всі плани ContextCommerce об'єднані з `IMPLEMENTATION-ORDER.md`, що визначає фази та залежності реалізації.

4. **Майбутні Компоненти:** Компоненти без існуючих планів мають README файли зі структурою майбутніх планів (ContextBrain, ContextStudio, ContextZero, ContextView). ContextNet відкладено до фіналізації core архітектури.
