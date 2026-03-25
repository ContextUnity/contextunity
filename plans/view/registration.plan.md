# План реалізації gRPC реєстрації проєктів через ContextView (Варіант 3)

## Мета
Перевести процес реєстрації проєктів і валідації безпекових політик із розрізнених Ansible-скриптів (push-модель) на централізовану pull/push-модель через UI **ContextView**. Це забирає з інфраструктурного коду необхідність знати про внутрішні gRPC-ендпоінти Shield та Router, і робить ContextView "єдиним вікном" для управління довірою (Control Plane).

---

## 🏗️ 1. Архітектурне Розділення (Control Plane vs Data Plane)

### Нинішній стан
Ansible -> SSH на `cu-shield` -> прямий парсинг в базі або gRPC `SyncProjectPolicy`.

### Цільовий стан (ContextView Hub)
```mermaid
graph TD
    A[Admin via UI] -->|Upload Manifest| B[ContextView API]
    B -->|Parse & Validates| C(ContextView Service)
    C -->|gRPC: SyncProjectPolicy| D[ContextShield]
    C -->|gRPC: RegisterTemplate| E[ContextRouter]
    E -.->|Fetches permissions| D
    F[Project SDK] -->|gRPC: RegisterManifest| E
    F -->|gRPC: IssueSessionToken| D
```
- **ContextView** стає єдиним інфраструктурним клієнтом, що має `shield:policy:write` (Адмінський токен).
- Окремий сервер/скрипт (Ansible) більше не потребує доступу до Shield або його ключів.

---

## ⚙️ 2. Зміни в ContextView (Dashboard)

1. **Додати сторінку "Projects & Policies"**:
   - Інтерфейс для перегляду списку проєктів (через новий gRPC метод `ListProjects` у Shield).
   - Кнопка "Upload `contextunity.project.yaml`".
2. **Backend (FastAPI/Django у ContextView)**:
   - Ендпоінт, що приймає YAML-файл маніфесту.
   - Сервіс імпортує функцію `extract_permissions_from_manifest` з пакета `contextshield.manifest`.
   - ContextView роздруковує `diff` змін повноважень (які тули додаються, які забираються) й запитує підтвердження в адміністратора.
3. **Control Plane Orchestration**:
   - Після підтвердження ContextView використовує Service Account Token (з правом `shield:policy:write` та `router:template:write`).
   - Робить виклик у ContextShield: `SyncProjectPolicy(project_id, manifest_yaml)`.
   - Робить виклик у ContextRouter (у майбутньому розширенні): `RegisterGraphTemplate(template_definition)`.

---

## 🔒 3. Зміни в Системі Безпеки (Ізоляція)

Оскільки ContextView тепер центральний адміністративний хаб:
1. Його запуск вимагатиме ініціалізації унікального **Service Identity Токена**, підписаного `SHIELD_MASTER_KEY` або спеціальним `INFRA_KEY`. Модель: *Machine-to-Machine* автентифікація.
2. Проєкти (клієнти Python SDK) *повністю позбавляться* можливості впливати на свою власну реєстрацію повноважень. Вони можуть тільки *вживати* їх (request) під час виклику Router.
3. Ansible плейбуки буде спрощено. Замість таски `shield_sync` з магією ключів, плейбук викликатиме HTTP/REST API ContextView з передачею Bearer токена адміністратора: 
   `curl -X POST https://view.contextunity.com/api/v1/projects/sync -H "Authorization: Bearer <DEPLOY_TOKEN>" -F "manifest=@contextunity.project.yaml"`

---

## 🔄 4. План переходу (Rollout)

- **Крок 1**: Впровадження інфраструктурного `AdminClient` для CLI на боці поточних інстансів (вже зроблено: `Варіант 1`). Це переводить систему на gRPC протокол, але управління залишається у скриптах.
- **Крок 2**: Імплементація UI складової у репозиторії ContextView (відмальовка JSON/YAML дерева маніфесту).
- **Крок 3**: Створення Service Account Key для ContextView і надання йому ролі "Infrastructure Manager" (нові константи пермішенів).
- **Крок 4**: Заміна кроку "shield_sync.yml" в Ansible на єдиний cURL виклик REST API `ContextView` для реєстрації політик під час деплою цільового проєкту.
- **Крок 5**: Вимкнення та видалення скриптів `contextcore admin sync-policy` та прямого доступу ShieldDB з серверних оточень.

## 🛡️ Аналіз Ризиків
- **Єдина точка відмови**: Якщо ContextView впаде або втратить з'єднання, реєстрація нових проєктів зупиниться. (Рішення: висока доступність View сервера).
- **Ланцюг вразливостей**: Якщо зловмисник отримає доступ до ContextView, він отримає можливість генерувати Shield-політики. (Рішення: ContextView має бути захований за суворим Cloudflare Access з 2FA та IP Allow-list).
