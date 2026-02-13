#!/bin/bash
# ContextCommerce Development Script
#
# Runs Commerce in local mode without requiring a separate Brain gRPC server.
# Brain operations are handled locally via direct library import.
#
# Usage: ./dev.sh [command]
#   ./dev.sh          - Start Django runserver
#   ./dev.sh shell    - Start Django shell
#   ./dev.sh migrate  - Run migrations
#   ./dev.sh test     - Run tests

set -e

# Local mode - no separate Brain server needed
export CONTEXT_BRAIN_MODE=local

# Single database for development (schema isolation)
export DATABASE_URL="${DATABASE_URL:-postgresql://commerce:commerce_dev@localhost:5432/contextunity}"
export BRAIN_DATABASE_URL="${BRAIN_DATABASE_URL:-postgresql://brain:brain_dev@localhost:5432/contextunity}"

# Temporal (optional for development)
export TEMPORAL_URL="${TEMPORAL_URL:-localhost:7233}"

# Disable brain sync in signals for pure local dev
# Enable when testing full integration
export COMMERCE_BRAIN_SYNC_ENABLED="${COMMERCE_BRAIN_SYNC_ENABLED:-false}"

# Django settings
export DJANGO_SETTINGS_MODULE="${DJANGO_SETTINGS_MODULE:-config.settings}"

# Start database if not running
if ! docker ps | grep -q "contextunity-postgres"; then
    echo "Starting PostgreSQL..."
    docker compose up -d postgres
    sleep 3
fi

# Command handling
case "${1:-runserver}" in
    shell)
        uv run python manage.py shell
        ;;
    migrate)
        uv run python manage.py migrate
        ;;
    test)
        uv run pytest tests/ -v
        ;;
    worker)
        echo "Starting Temporal worker..."
        uv run python -m temporal.worker
        ;;
    *)
        uv run python manage.py runserver
        ;;
esac
