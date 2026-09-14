from __future__ import annotations

import re
from logging.config import fileConfig
from pathlib import Path

from alembic import context

# Load .env file
from dotenv import load_dotenv
from sqlalchemy import Connection, engine_from_config, pool, text

env_file = Path(__file__).parent.parent / ".env"
if env_file.exists():
    load_dotenv(env_file)

from contextunity.core.config.env import read_credential  # noqa: E402

from contextunity.brain.core.config import get_env  # noqa: E402

config = context.config
BASELINE_REVISION = "0001_brain_v1_baseline"
RUN_LEDGER_REVISION = "0002_consolidation_run_ledger"
SNAPSHOT_REVISION = "0003_consolidation_evidence_snapshots"
CURRENT_REVISION = "0004_consolidation_dispatch_claims"

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def _get_url() -> str:
    # systemd-creds is the production authority; POSTGRES_DSN is its local fallback.
    url = read_credential("postgres_dsn")
    if not url:
        raise ValueError("PostgreSQL DSN is not configured")
    # Ensure proper driver prefix for SQLAlchemy with psycopg (v3)
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url.startswith("postgresql://") and "+psycopg" not in url:
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def _brain_schema() -> str:
    """Return the configured PostgreSQL schema after identifier validation."""
    schema = get_env("BRAIN_SCHEMA") or "brain"
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema) is None:
        raise ValueError("BRAIN_SCHEMA must be a PostgreSQL identifier")
    return schema


def _prepare_schema(connection: Connection, schema: str) -> None:
    """Set the schema before *any* revision emits unqualified Brain DDL."""
    quoted_schema = f'"{schema}"'
    connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {quoted_schema}"))
    connection.execute(text(f"SET search_path TO {quoted_schema}, public"))


def _ledger_has_canonical_shape(connection: Connection) -> bool:
    """Return whether the public ledger is exactly the supported Alembic shape."""
    result = connection.execute(
        text(
            "WITH ledger AS ("
            "SELECT c.oid FROM pg_class AS c "
            "JOIN pg_namespace AS n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relname = 'alembic_version'"
            ") "
            "SELECT EXISTS ("
            "SELECT 1 FROM ledger AS l "
            "JOIN pg_class AS c ON c.oid = l.oid "
            "WHERE c.relkind = 'r' AND c.relpersistence = 'p' "
            "AND NOT c.relispartition AND NOT c.relrowsecurity "
            "AND NOT c.relforcerowsecurity AND NOT c.relhassubclass "
            "AND c.relowner = (SELECT oid FROM pg_roles WHERE rolname = current_user) "
            "AND c.relacl IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM pg_trigger AS t WHERE t.tgrelid = l.oid) "
            "AND NOT EXISTS (SELECT 1 FROM pg_rewrite AS r WHERE r.ev_class = l.oid) "
            "AND (SELECT count(*) FROM pg_attribute AS a "
            "WHERE a.attrelid = l.oid AND a.attnum > 0) = 1 "
            "AND EXISTS (SELECT 1 FROM pg_attribute AS a "
            "WHERE a.attrelid = l.oid AND a.attnum > 0 AND NOT a.attisdropped "
            "AND a.attname = 'version_num' AND a.atttypid = 'varchar'::regtype "
            "AND a.atttypmod = 132 AND a.attnotnull AND NOT a.atthasdef "
            "AND a.attidentity = '' AND a.attgenerated = '' "
            "AND a.attcollation = 'default'::regcollation) "
            "AND (SELECT count(*) FROM pg_constraint AS con "
            "WHERE con.conrelid = l.oid) = 1 "
            "AND EXISTS (SELECT 1 FROM pg_constraint AS con "
            "JOIN pg_attribute AS a ON a.attrelid = l.oid "
            "AND a.attnum > 0 AND NOT a.attisdropped "
            "WHERE con.conrelid = l.oid AND con.contype = 'p' "
            "AND con.conkey = ARRAY[a.attnum]::smallint[] "
            "AND NOT con.condeferrable AND NOT con.condeferred) "
            "AND (SELECT count(*) FROM pg_index AS idx WHERE idx.indrelid = l.oid) = 1 "
            "AND EXISTS (SELECT 1 FROM pg_index AS idx "
            "JOIN pg_constraint AS con ON con.conindid = idx.indexrelid "
            "JOIN pg_attribute AS a ON a.attrelid = l.oid "
            "AND a.attnum > 0 AND NOT a.attisdropped "
            "JOIN pg_class AS index_class ON index_class.oid = idx.indexrelid "
            "JOIN pg_am AS access_method ON access_method.oid = index_class.relam "
            "JOIN pg_opclass AS opclass ON opclass.oid = idx.indclass[0] "
            "WHERE idx.indrelid = l.oid AND idx.indisprimary AND idx.indisunique "
            "AND idx.indisvalid AND idx.indisready AND idx.indislive AND idx.indimmediate "
            "AND NOT idx.indisclustered AND NOT idx.indisreplident AND NOT idx.indcheckxmin "
            "AND idx.indnkeyatts = 1 AND idx.indnatts = 1 AND idx.indkey[0] = a.attnum "
            "AND access_method.amname = 'btree' AND idx.indcollation[0] = 'default'::regcollation "
            "AND opclass.opcdefault AND opclass.opcname = 'text_ops' "
            "AND opclass.opcnamespace = 'pg_catalog'::regnamespace "
            "AND opclass.opcintype = 'text'::regtype AND opclass.opcmethod = index_class.relam "
            "AND idx.indoption[0] = 0 "
            "AND idx.indexprs IS NULL AND idx.indpred IS NULL "
            "AND con.conrelid = l.oid AND con.contype = 'p' "
            "AND con.conkey = ARRAY[a.attnum]::smallint[] "
            "AND NOT con.condeferrable AND NOT con.condeferred)"
            ")"
        )
    ).scalar_one()
    return result is True


def _prepare_version_table(connection: Connection) -> None:
    """Create only an absent ledger; reject every noncanonical existing layout."""
    ledger = connection.execute(text("SELECT to_regclass('public.alembic_version')")).scalar_one()
    if ledger is None:
        connection.execute(
            text(
                "CREATE TABLE public.alembic_version (version_num VARCHAR(128) NOT NULL PRIMARY KEY)"
            )
        )
    elif not _ledger_has_canonical_shape(connection):
        raise RuntimeError("public Alembic ledger must have the exact canonical shape")


def _reject_unsupported_ledger(connection: Connection) -> None:
    """Allow an empty ledger or exactly one revision in the current migration chain."""
    revisions = tuple(
        str(value)
        for value in connection.execute(text("SELECT version_num FROM public.alembic_version"))
        .scalars()
        .all()
    )
    if revisions and revisions not in {
        (BASELINE_REVISION,),
        (RUN_LEDGER_REVISION,),
        (SNAPSHOT_REVISION,),
        (CURRENT_REVISION,),
    }:
        raise RuntimeError(
            "Brain migrations require an empty ledger or one supported Brain revision"
        )


def run_migrations_offline() -> None:
    raise RuntimeError(
        "Brain offline migrations are unsupported: online migration is required for ledger validation"
    )


def run_migrations_online() -> None:
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = _get_url()
    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        future=True,
    )
    schema = _brain_schema()

    with connectable.connect() as connection:
        with connection.begin():
            _prepare_version_table(connection)
            _reject_unsupported_ledger(connection)
            _prepare_schema(connection, schema)
        context.configure(connection=connection, version_table_schema="public")

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
