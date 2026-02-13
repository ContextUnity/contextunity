#!/usr/bin/env bash
# MCP Server launcher for Antigravity / external MCP clients.
#
# WHY this wrapper exists:
#   Antigravity's mcp_config.json does not support "cwd", so we must
#   cd into contextcommerce/ ourselves. Django needs this because:
#     1. config/settings.py is resolved relative to BASE_DIR
#     2. .env can point to a project-specific env file in projects/<project>/
#        which contains DATABASE_URL for that project's PostgreSQL database
#
# This ensures the MCP server connects to the same database as
# `python manage.py runserver` does.

cd /home/oleksii/Projects/cu/contextcommerce
exec uv run python -m src.mcp.server "$@"
