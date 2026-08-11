#!/usr/bin/env bash
# Runs once on an empty Postgres data volume (docker-entrypoint-initdb.d only).
#
# One Postgres server, multiple databases:
#   ${POSTGRES_DB}        — Brain app (created by POSTGRES_DB)
#   temporal              — Temporal core persistence (required)
#   temporal_visibility   — Temporal visibility store (required by Temporal server,
#                           not only Temporal UI)
#
# Existing volume without Temporal DBs — create once:
#   docker compose exec postgres psql -U "$POSTGRES_USER" -d postgres \
#     -c 'CREATE DATABASE temporal' -c 'CREATE DATABASE temporal_visibility'
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER}" --dbname "postgres" <<-EOSQL
	SELECT 'CREATE DATABASE temporal'
	WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'temporal')\gexec
	SELECT 'CREATE DATABASE temporal_visibility'
	WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'temporal_visibility')\gexec
EOSQL

psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER}" --dbname "${POSTGRES_DB:-contextunity}" <<-EOSQL
	CREATE EXTENSION IF NOT EXISTS vector;
	CREATE EXTENSION IF NOT EXISTS ltree;
	CREATE EXTENSION IF NOT EXISTS pgcrypto;
EOSQL

echo "Postgres multi-DB ready: app=${POSTGRES_DB:-contextunity}, temporal, temporal_visibility"
