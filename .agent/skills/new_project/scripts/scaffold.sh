#!/usr/bin/env bash
# Scaffold a new ContextUnity project.
# Usage: ./scaffold.sh <project_name> [tenant_id]
#
# Creates a Django project under ~/Projects/cu-projects/<name>/ with:
# - pyproject.toml with contextcore dependency
# - example.env with ContextUnity service URLs
# - mise.toml with standard tasks
# - Chat app skeleton with Router registration and dispatch
# - prompts.py stub

set -euo pipefail

PROJECT_NAME="${1:?Usage: $0 <project_name> [tenant_id]}"
TENANT_ID="${2:-$PROJECT_NAME}"
PROJECT_DIR="$HOME/Projects/cu-projects/$PROJECT_NAME"

if [ -d "$PROJECT_DIR" ]; then
    echo "❌ Directory already exists: $PROJECT_DIR"
    exit 1
fi

echo "📦 Creating project: $PROJECT_NAME (tenant: $TENANT_ID)"
mkdir -p "$PROJECT_DIR/src/$PROJECT_NAME"
mkdir -p "$PROJECT_DIR/src/chat/templates/chat"

# ── pyproject.toml ──────────────────────────────────────────────
cat > "$PROJECT_DIR/pyproject.toml" <<TOML
[project]
name = "$PROJECT_NAME"
version = "0.1.0"
description = "$PROJECT_NAME — ContextUnity project"
requires-python = ">=3.13"
dependencies = [
    "django>=5.1",
    "psycopg[binary]>=3.2.0",
    "whitenoise>=6.8.0",
    "django-jazzmin>=3.0.1",
    "django-htmx>=1.21.0",
    "pydantic>=2.6.0",
    "pydantic-settings>=2.12.0",
    "django-environ>=0.12.0",
]

[project.optional-dependencies]
dev = ["ruff>=0.4.0", "pytest>=9.0.0", "pytest-django>=4.9.0"]
ai = ["contextcore"]

[build-system]
requires = ["setuptools>=61.0"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
where = ["src"]

[tool.uv.sources]
contextcore = { path = "../../contextunity/services/contextcore", editable = true }

[tool.ruff]
line-length = 100
target-version = "py313"

[tool.ruff.lint]
select = ["E", "F", "I", "UP"]

[tool.pytest.ini_options]
testpaths = ["tests"]
DJANGO_SETTINGS_MODULE = "$PROJECT_NAME.settings"
TOML

# ── example.env ─────────────────────────────────────────────────
cat > "$PROJECT_DIR/example.env" <<ENV
# ── Database ──────────────────────────────────────────────────────
DATABASE_URL=postgres://$PROJECT_NAME:password@localhost:5432/$PROJECT_NAME

# ── Django ────────────────────────────────────────────────────────
SECRET_KEY=dev-insecure-key-change-in-production
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1

# ── AI / Chat ────────────────────────────────────────────────────
OPENAI_MODEL=openai/gpt-5-mini

# ── ContextUnity Services ────────────────────────────────────────
CONTEXTROUTER_URL=localhost:50050
CONTEXT_BRAIN_URL=localhost:50051
ENV

cp "$PROJECT_DIR/example.env" "$PROJECT_DIR/.env"

# ── mise.toml ───────────────────────────────────────────────────
cat > "$PROJECT_DIR/mise.toml" <<MISE
[tools]
python = "3.13"
uv = "latest"

[env]
DJANGO_SETTINGS_MODULE = "$PROJECT_NAME.settings"

[tasks.serve]
description = "Django dev server"
run = "cd src && uv run python manage.py runserver 0.0.0.0:8000"

[tasks.migrate]
description = "Run Django migrations"
run = "cd src && uv run python manage.py migrate"

[tasks.lint]
description = "Run linter"
run = "uv run ruff check src/"

[tasks.format]
description = "Format code"
run = "uv run ruff format src/"

[tasks.test]
description = "Run tests"
run = "uv run pytest"
MISE

# ── Django project package ──────────────────────────────────────
cat > "$PROJECT_DIR/src/$PROJECT_NAME/__init__.py" <<PY
PY

cat > "$PROJECT_DIR/src/$PROJECT_NAME/settings.py" <<PY
import os
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent
env = environ.Env()
env.read_env(BASE_DIR.parent / ".env")

SECRET_KEY = env("SECRET_KEY", default="dev-insecure")
DEBUG = env.bool("DEBUG", default=True)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "jazzmin",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_htmx",
    "chat",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
]

ROOT_URLCONF = "$PROJECT_NAME.urls"
WSGI_APPLICATION = "$PROJECT_NAME.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": [
            "django.template.context_processors.debug",
            "django.template.context_processors.request",
            "django.contrib.auth.context_processors.auth",
            "django.contrib.messages.context_processors.messages",
        ]},
    },
]

DATABASES = {"default": env.db("DATABASE_URL")}

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {"staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"}}
PY

cat > "$PROJECT_DIR/src/$PROJECT_NAME/urls.py" <<PY
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("chat/", include("chat.urls")),
]
PY

cat > "$PROJECT_DIR/src/$PROJECT_NAME/wsgi.py" <<PY
import os
from django.core.wsgi import get_wsgi_application
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "$PROJECT_NAME.settings")
application = get_wsgi_application()
PY

cat > "$PROJECT_DIR/src/manage.py" <<PY
#!/usr/bin/env python
import os
import sys

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "$PROJECT_NAME.settings")
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)
PY

# ── Chat app ────────────────────────────────────────────────────
cat > "$PROJECT_DIR/src/chat/__init__.py" <<PY
PY

cat > "$PROJECT_DIR/src/chat/apps.py" <<PY
import logging
import os
import threading

from django.apps import AppConfig

logger = logging.getLogger(__name__)


class ChatConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "chat"

    def ready(self):
        if os.environ.get("RUN_MAIN") != "true":
            return
        if not os.environ.get("CONTEXTROUTER_URL"):
            logger.info("CONTEXTROUTER_URL not set — skipping registration")
            return
        threading.Thread(target=self._register, daemon=True).start()

    def _register(self):
        import uuid

        router_url = os.environ.get("CONTEXTROUTER_URL", "localhost:50050")
        database_url = os.environ.get("DATABASE_URL", "")

        try:
            import grpc
            from contextcore import context_unit_pb2, router_pb2_grpc
            from contextcore.tokens import ContextToken
            from contextcore.token_utils import create_grpc_metadata_with_token
        except ImportError:
            logger.warning("contextcore not installed — run: uv sync --extra ai")
            return

        from .prompts import DB_SCHEMA, SYSTEM_PROMPT

        token = ContextToken(
            token_id="$PROJECT_NAME-service",
            permissions=("tools:register:$TENANT_ID",),
            allowed_tenants=("$TENANT_ID",),
        )
        metadata = create_grpc_metadata_with_token(token)

        payload = {
            "project_id": "$TENANT_ID",
            "tools": [{
                "name": "execute_${TENANT_ID}_sql",
                "type": "sql",
                "description": "Execute read-only SQL against $PROJECT_NAME database.",
                "config": {
                    "database_url": database_url,
                    "schema_description": DB_SCHEMA,
                    "read_only": True,
                    "max_rows": 500,
                    "statement_timeout_ms": 5000,
                },
            }],
            "graph": {
                "name": "$TENANT_ID",
                "template": "sql_analytics",
                "config": {
                    "planner_prompt": SYSTEM_PROMPT,
                    "tool_bindings": ["execute_${TENANT_ID}_sql"],
                    "max_retries": 2,
                },
            },
        }

        try:
            channel = grpc.insecure_channel(router_url)
            grpc.channel_ready_future(channel).result(timeout=10)
            stub = router_pb2_grpc.RouterServiceStub(channel)

            unit = context_unit_pb2.ContextUnit()
            unit.unit_id = uuid.uuid4().hex
            unit.payload.update(payload)
            unit.security.write.append("tools:register")

            response = stub.RegisterTools(unit, metadata=metadata)
            logger.info("✅ Registered with Router: %s", dict(response.payload))
            channel.close()
        except Exception as e:
            logger.warning("Router registration failed: %s", e)
PY

cat > "$PROJECT_DIR/src/chat/prompts.py" <<PY
DB_SCHEMA = """
## Tables
# TODO: Add your database schema here
# Example:
# - users (id, name, email, created_at)
# - orders (id, user_id → users.id, total, status, created_at)
"""

SYSTEM_PROMPT = f"""You are a data analyst assistant for $PROJECT_NAME.
You have access to a PostgreSQL database.

{DB_SCHEMA}

Rules:
1. Use execute_${TENANT_ID}_sql tool to run queries — NEVER output SQL as text
2. Always validate queries first with execute_${TENANT_ID}_sql_validate
3. Return results in a clear, user-friendly format
"""
PY

cat > "$PROJECT_DIR/src/chat/views.py" <<PY
import json
import logging
import os
import uuid

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods

logger = logging.getLogger(__name__)


@ensure_csrf_cookie
def index(request):
    return render(request, "chat/index.html")


@require_http_methods(["POST"])
def chat_send(request):
    body = json.loads(request.body)
    message = body.get("message", "").strip()
    history = body.get("history", [])

    messages = []
    for h in history[-10:]:
        if isinstance(h, dict) and "role" in h and "content" in h:
            messages.append({"role": h["role"], "content": h["content"][:5000]})
    messages.append({"role": "user", "content": message})

    try:
        response_text = _call_router(messages)
    except Exception:
        logger.exception("Router call failed")
        response_text = "⚠️ Router connection error"

    return JsonResponse({"response": response_text, "message": message})


def _call_router(messages: list[dict]) -> str:
    import grpc
    from contextcore import context_unit_pb2, router_pb2_grpc
    from contextcore.tokens import ContextToken
    from contextcore.token_utils import create_grpc_metadata_with_token
    from google.protobuf.json_format import MessageToDict

    router_url = os.environ.get("CONTEXTROUTER_URL", "localhost:50050")
    channel = grpc.insecure_channel(router_url)
    stub = router_pb2_grpc.RouterServiceStub(channel)

    token = ContextToken(
        token_id="$PROJECT_NAME-service",
        permissions=("dispatcher:execute", "tool:execute_${TENANT_ID}_sql", "brain:read"),
        allowed_tenants=("$TENANT_ID",),
    )
    metadata = create_grpc_metadata_with_token(token)

    unit = context_unit_pb2.ContextUnit()
    unit.unit_id = uuid.uuid4().hex
    unit.payload.update({
        "tenant_id": "$TENANT_ID",
        "messages": messages,
        "allowed_tools": ["execute_${TENANT_ID}_sql", "execute_${TENANT_ID}_sql_validate"],
        "model_key": os.environ.get("OPENAI_MODEL", "openai/gpt-5-mini"),
    })
    unit.security.read.append("dispatcher:execute")

    try:
        response = stub.ExecuteDispatcher(unit, metadata=metadata, timeout=180)
        result = MessageToDict(response.payload)
        resp_messages = result.get("messages", [])
        if resp_messages:
            return resp_messages[-1].get("content", "No response")
        return "No response"
    finally:
        channel.close()
PY

cat > "$PROJECT_DIR/src/chat/urls.py" <<PY
from django.urls import path
from . import views

app_name = "chat"
urlpatterns = [
    path("", views.index, name="index"),
    path("api/send/", views.chat_send, name="send"),
]
PY

cat > "$PROJECT_DIR/src/chat/templates/chat/index.html" <<HTML
<!DOCTYPE html>
<html>
<head><title>$PROJECT_NAME Chat</title></head>
<body>
<h1>$PROJECT_NAME Chat</h1>
<p>TODO: Add chat UI</p>
</body>
</html>
HTML

# ── .gitignore ──────────────────────────────────────────────────
cat > "$PROJECT_DIR/.gitignore" <<GIT
.env
.venv/
__pycache__/
*.pyc
staticfiles/
uv.lock
pgdata/
GIT

echo ""
echo "✅ Project scaffolded at: $PROJECT_DIR"
echo ""
echo "Next steps:"
echo "  cd $PROJECT_DIR"
echo "  cp example.env .env        # Edit with your DB credentials"
echo "  uv sync --extra ai         # Install with AI features"
echo "  mise run migrate            # Run Django migrations"
echo "  mise run serve              # Start development server"
