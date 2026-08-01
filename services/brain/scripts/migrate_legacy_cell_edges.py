#!/usr/bin/env python3
"""Run the destructive offline SQLite CellEdge cutover with explicit artifacts."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from contextunity.brain.storage.cell_edge_migration import (
    migrate_postgres_legacy_cell_edges,
    migrate_sqlite_legacy_cell_edges,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline legacy CellEdge migration")
    backend = parser.add_mutually_exclusive_group(required=True)
    backend.add_argument("--sqlite-db", type=Path)
    backend.add_argument("--postgres-dsn")
    backend.add_argument("--postgres-dsn-file", type=Path)
    backend.add_argument(
        "--postgres-systemd-credential",
        action="store_true",
        help="read postgres_dsn from the systemd CREDENTIALS_DIRECTORY",
    )
    parser.add_argument("--schema", default="brain")
    parser.add_argument("--backup", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.sqlite_db:
        report = migrate_sqlite_legacy_cell_edges(
            db_path=args.sqlite_db,
            backup_path=args.backup,
            report_path=args.report,
        )
    else:
        report = migrate_postgres_legacy_cell_edges(
            dsn=(
                args.postgres_dsn
                if args.postgres_dsn is not None
                else (
                    args.postgres_dsn_file.read_text(encoding="utf-8").strip()
                    if args.postgres_dsn_file is not None
                    else Path(os.environ["CREDENTIALS_DIRECTORY"])
                    .joinpath("postgres_dsn")
                    .read_text(encoding="utf-8")
                    .strip()
                )
            ),
            schema=args.schema,
            backup_path=args.backup,
            report_path=args.report,
        )
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
