"""Raw PostgreSQL catalog projection used by the v1 baseline proof."""

from __future__ import annotations

import json
from collections.abc import Iterable
from hashlib import sha256
from typing import TypeGuard

from contextunity.core.types import is_object_dict, is_object_list

from ._schema_ddl import build_extension_sql, build_schema_sql
from ._schema_rls import build_rls_sql

CatalogScalar = str | bool | int
Catalog = dict[str, tuple[tuple[CatalogScalar, ...], ...]]
CATALOG_KEYS = (
    "profile",
    "schema",
    "extensions",
    "roles",
    "memberships",
    "relations",
    "columns",
    "indexes",
    "functions",
    "triggers",
    "constraints",
    "policies",
)
_ROW_WIDTHS = {
    "profile": 7,
    "schema": 2,
    "extensions": 3,
    "roles": 8,
    "memberships": 3,
    "relations": 9,
    "columns": 10,
    "indexes": 8,
    "functions": 11,
    "triggers": 8,
    "constraints": 8,
    "policies": 7,
}
POSTGRESQL_DEPARSE_PROFILE = "postgresql-16-standard-conforming-strings"
POSTGRESQL_MAJOR = 16
VECTOR_DIMENSION = 768
REQUIRED_EXTENSION_VERSIONS = (
    ("ltree", "1.2"),
    ("pgcrypto", "1.3"),
    ("vector", "0.8.1"),
)
_MIN_EXTENSION_VERSIONS: dict[str, tuple[int, ...]] = {
    "ltree": (1, 2),
    "pgcrypto": (1, 3),
    "vector": (0, 8, 1),
}
_CANONICAL_EXTENSION_SERIES: dict[str, str] = dict(REQUIRED_EXTENSION_VERSIONS)
_CANONICAL_SCHEMA_OWNER = "isolated_test"
_CANONICAL_SCHEMA_ACL = "{isolated_test=UC/isolated_test,brain_app=U/isolated_test}"


def _parse_extension_version(version: str) -> tuple[int, ...] | None:
    parts = version.split(".")
    if not parts or any(not part.isdecimal() for part in parts):
        return None
    return tuple(int(part) for part in parts)


def _canonical_extension_row(
    row: tuple[CatalogScalar, ...],
) -> tuple[tuple[CatalogScalar, ...], bool]:
    ext_name, ext_version, ext_owner = row
    if not isinstance(ext_name, str) or not isinstance(ext_version, str):
        return row, False
    minimum = _MIN_EXTENSION_VERSIONS.get(ext_name)
    if minimum is None:
        return row, False
    parsed = _parse_extension_version(ext_version)
    if parsed is None or len(parsed) != len(minimum):
        return row, False
    if parsed[0] != minimum[0]:
        return row, False
    if minimum[0] == 0 and parsed[1] != minimum[1]:
        return row, False
    if parsed < minimum:
        return row, False
    return (ext_name, _CANONICAL_EXTENSION_SERIES[ext_name], ext_owner), True


def catalog_ddl_digest(*, vector_dimension: int = VECTOR_DIMENSION) -> str:
    """Return the exact canonical DDL input digest for the v1 artifact."""
    statements: Iterable[str] = (
        *build_extension_sql(),
        *build_schema_sql(vector_dim=vector_dimension),
        *build_rls_sql(),
    )
    digest = sha256()
    for statement in statements:
        digest.update(statement.encode())
        digest.update(b"\0")
    return digest.hexdigest()


def catalog_snapshot_sql(*, vector_dimension: int = VECTOR_DIMENSION) -> str:
    """Return a read-only PostgreSQL catalog expression for the v1 schema."""
    return f"""
        jsonb_build_object(
            'profile', jsonb_build_array(jsonb_build_array(
                '{POSTGRESQL_DEPARSE_PROFILE}', current_setting('server_version_num'),
                current_setting('server_version'), current_setting('standard_conforming_strings'),
                current_setting('bytea_output'), current_schema(), {vector_dimension})),
            'schema', (SELECT jsonb_build_array(jsonb_build_array(pg_get_userbyid(n.nspowner),
                COALESCE(n.nspacl::text, ''))) FROM pg_namespace AS n
                WHERE n.oid = current_schema()::regnamespace),
            'extensions', (SELECT COALESCE(jsonb_agg(jsonb_build_array(e.extname, e.extversion,
                pg_get_userbyid(e.extowner)) ORDER BY e.extname), '[]'::jsonb)
                FROM pg_extension AS e WHERE e.extname IN ('vector', 'ltree', 'pgcrypto')),
            'roles', (SELECT COALESCE(jsonb_agg(jsonb_build_array(r.rolname, r.rolsuper,
                r.rolinherit, r.rolcreaterole, r.rolcreatedb, r.rolcanlogin, r.rolbypassrls,
                COALESCE(r.rolconfig::text, '')) ORDER BY r.rolname), '[]'::jsonb)
                FROM pg_roles AS r WHERE r.rolname IN ('brain_app', 'brain_admin')),
            'memberships', (SELECT COALESCE(jsonb_agg(jsonb_build_array(member_role.rolname,
                granted_role.rolname, membership.admin_option) ORDER BY member_role.rolname,
                granted_role.rolname), '[]'::jsonb) FROM pg_auth_members AS membership
                JOIN pg_roles AS member_role ON member_role.oid = membership.member
                JOIN pg_roles AS granted_role ON granted_role.oid = membership.roleid
                WHERE granted_role.rolname IN ('brain_app', 'brain_admin')),
            'relations', (SELECT COALESCE(jsonb_agg(jsonb_build_array(c.relname, c.relkind::text,
                pg_get_userbyid(c.relowner), c.relpersistence, c.relreplident, c.relrowsecurity,
                c.relforcerowsecurity, COALESCE(c.relacl::text, ''),
                COALESCE(c.reloptions::text, '')) ORDER BY c.relname), '[]'::jsonb)
                FROM pg_class AS c WHERE c.relnamespace = current_schema()::regnamespace
                AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S') AND NOT EXISTS (SELECT 1
                FROM pg_depend AS d WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid
                AND d.deptype = 'e')),
            'columns', (SELECT COALESCE(jsonb_agg(jsonb_build_array(c.relname, a.attname,
                a.atttypid::regtype::text, a.atttypmod, format_type(a.atttypid, a.atttypmod),
                a.attnotnull, COALESCE(pg_get_expr(ad.adbin, ad.adrelid, false), ''),
                a.attgenerated, a.attidentity, a.attcollation::regcollation::text)
                ORDER BY c.relname, a.attnum), '[]'::jsonb) FROM pg_attribute AS a
                JOIN pg_class AS c ON c.oid = a.attrelid
                LEFT JOIN pg_attrdef AS ad ON ad.adrelid = a.attrelid AND ad.adnum = a.attnum
                WHERE c.relnamespace = current_schema()::regnamespace AND c.relkind IN ('r', 'p')
                AND a.attnum > 0 AND NOT a.attisdropped),
            'indexes', (SELECT COALESCE(jsonb_agg(jsonb_build_array(table_class.relname,
                index_class.relname, pg_get_indexdef(index_row.indexrelid, 0, false),
                index_row.indisunique, index_row.indisvalid, index_row.indisready,
                COALESCE(pg_get_expr(index_row.indpred, index_row.indrelid, false), ''),
                (SELECT COALESCE(jsonb_agg(jsonb_build_array(key_position.ordinality,
                    opclass.opcname, opclass_namespace.nspname) ORDER BY key_position.ordinality),
                    '[]'::jsonb)::text FROM unnest(index_row.indclass::oid[]) WITH ORDINALITY
                    AS key_position(opclass_oid, ordinality) JOIN pg_opclass AS opclass
                    ON opclass.oid = key_position.opclass_oid JOIN pg_namespace AS opclass_namespace
                    ON opclass_namespace.oid = opclass.opcnamespace)) ORDER BY table_class.relname,
                index_class.relname), '[]'::jsonb) FROM pg_index AS index_row
                JOIN pg_class AS table_class ON table_class.oid = index_row.indrelid
                JOIN pg_class AS index_class ON index_class.oid = index_row.indexrelid
                WHERE table_class.relnamespace = current_schema()::regnamespace),
            'functions', (SELECT COALESCE(jsonb_agg(jsonb_build_array(p.proname,
                p.oid::regprocedure::text, pg_get_userbyid(p.proowner), p.prokind::text,
                p.prosecdef, p.provolatile::text, p.proparallel::text, p.prolang::regproc::text,
                pg_get_function_identity_arguments(p.oid), COALESCE(pg_get_function_result(p.oid), ''),
                pg_get_functiondef(p.oid)) ORDER BY p.proname,
                pg_get_function_identity_arguments(p.oid)), '[]'::jsonb) FROM pg_proc AS p
                WHERE p.pronamespace = current_schema()::regnamespace AND NOT EXISTS (SELECT 1
                FROM pg_depend AS d WHERE d.classid = 'pg_proc'::regclass AND d.objid = p.oid
                AND d.deptype = 'e')),
            'triggers', (SELECT COALESCE(jsonb_agg(jsonb_build_array(c.relname, t.tgname,
                t.tgtype, t.tgenabled, t.tgdeferrable, t.tginitdeferred,
                pg_get_triggerdef(t.oid, false), t.tgfoid::regprocedure::text)
                ORDER BY c.relname, t.tgname), '[]'::jsonb) FROM pg_trigger AS t
                JOIN pg_class AS c ON c.oid = t.tgrelid
                WHERE c.relnamespace = current_schema()::regnamespace AND NOT t.tgisinternal),
            'constraints', (SELECT COALESCE(jsonb_agg(jsonb_build_array(c.relname, con.conname,
                con.contype::text, pg_get_constraintdef(con.oid, false), con.condeferrable,
                con.condeferred, con.convalidated, COALESCE(index_class.relname, ''))
                ORDER BY c.relname, con.conname,
                pg_get_constraintdef(con.oid, false)), '[]'::jsonb) FROM pg_constraint AS con
                JOIN pg_class AS c ON c.oid = con.conrelid
                LEFT JOIN pg_class AS index_class ON index_class.oid = con.conindid
                WHERE c.relnamespace = current_schema()::regnamespace),
            'policies', (SELECT COALESCE(jsonb_agg(jsonb_build_array(c.relname, p.polname,
                p.polcmd::text, p.polpermissive, COALESCE(array_to_string(ARRAY(SELECT r.rolname
                FROM pg_roles AS r WHERE r.oid = ANY(p.polroles) ORDER BY r.rolname), ','), ''),
                COALESCE(pg_get_expr(p.polqual, p.polrelid, false), ''),
                COALESCE(pg_get_expr(p.polwithcheck, p.polrelid, false), ''))
                ORDER BY c.relname, p.polname), '[]'::jsonb)
                FROM pg_policy AS p JOIN pg_class AS c ON c.oid = p.polrelid
                WHERE c.relnamespace = current_schema()::regnamespace)
        )
    """


def catalog_snapshot_select_sql(*, vector_dimension: int = VECTOR_DIMENSION) -> str:
    """Return the one read-only statement used by migration and startup validation."""
    return f"SELECT ({catalog_snapshot_sql(vector_dimension=vector_dimension)})::text"


def normalize_catalog_bootstrap_owner(catalog: Catalog) -> Catalog:
    """Canonicalize only one pristine installer bootstrap principal.

    PostgreSQL records the installer session role as schema, extension, relation,
    and function owner, and as the matching ACL grantor. That deployment-local
    identity is not v1 DDL. The schema's exact bootstrap ACL is the admission
    guard: any owner, grantor, grantee, privilege, or ordering mutation leaves
    a raw catalog value and therefore fails validation.
    """
    schema_rows = catalog["schema"]
    if len(schema_rows) != 1 or len(schema_rows[0]) != 2:
        return catalog
    owner, schema_acl = schema_rows[0]
    if (
        not isinstance(owner, str)
        or not isinstance(schema_acl, str)
        or not owner.isascii()
        or not owner.isidentifier()
        or schema_acl != f"{{{owner}=UC/{owner},brain_app=U/{owner}}}"
    ):
        return catalog
    if not (
        all(len(row) == 3 and row[2] == owner for row in catalog["extensions"])
        and all(len(row) == 3 and row[0] == owner for row in catalog["memberships"])
        and all(
            len(row) == 9
            and row[2] == owner
            and isinstance(row[7], str)
            and all(
                "/" in acl_entry and acl_entry.rsplit("/", 1)[1] == owner
                for acl_entry in row[7][1:-1].split(",")
            )
            for row in catalog["relations"]
        )
        and all(len(row) == 11 and row[2] == owner for row in catalog["functions"])
    ):
        return catalog

    return {
        **catalog,
        "schema": ((_CANONICAL_SCHEMA_OWNER, _CANONICAL_SCHEMA_ACL),),
        "extensions": tuple(
            (row[0], row[1], _CANONICAL_SCHEMA_OWNER) if len(row) == 3 and row[2] == owner else row
            for row in catalog["extensions"]
        ),
        "memberships": tuple(
            (_CANONICAL_SCHEMA_OWNER, row[1], row[2]) if len(row) == 3 and row[0] == owner else row
            for row in catalog["memberships"]
        ),
        "relations": tuple(
            (
                *row[:2],
                _CANONICAL_SCHEMA_OWNER,
                *row[3:7],
                row[7].replace(owner, _CANONICAL_SCHEMA_OWNER)
                if isinstance(row[7], str)
                else row[7],
                row[8],
            )
            if len(row) == 9 and row[2] == owner
            else row
            for row in catalog["relations"]
        ),
        "functions": tuple(
            (*row[:2], _CANONICAL_SCHEMA_OWNER, *row[3:])
            if len(row) == 11 and row[2] == owner
            else row
            for row in catalog["functions"]
        ),
    }


def _reject_constant(value: str) -> None:
    raise ValueError(f"PostgreSQL catalog artifact has invalid JSON constant {value!r}")


def _reject_float(value: str) -> None:
    raise ValueError(f"PostgreSQL catalog artifact has invalid JSON number {value!r}")


def _object_without_duplicates(pairs: list[tuple[object, object]]) -> dict[str, object]:
    decoded: dict[str, object] = {}
    for key, value in pairs:
        if not isinstance(key, str) or key in decoded:
            raise ValueError("PostgreSQL catalog artifact has invalid object keys")
        decoded[key] = value
    return decoded


def _catalog_scalar(value: object) -> TypeGuard[CatalogScalar]:
    return isinstance(value, (str, bool, int))


def _object_mapping(value: object, *, message: str) -> dict[str, object]:
    if not is_object_dict(value):
        raise ValueError(message)
    mapping: dict[str, object] = {}
    for key, item in value.items():
        mapping[key] = item
    return mapping


def _object_list(value: object, *, message: str) -> list[object]:
    if not is_object_list(value):
        raise ValueError(message)
    result: list[object] = []
    for item in value:
        result.append(item)
    return result


def catalog_from_json_text(
    snapshot: str,
    *,
    require_canonical_extension_versions: bool = True,
    schema_name: str = "brain",
) -> Catalog:
    """Strictly decode a catalog snapshot without SQL-definition normalization.

    Runtime snapshots defer extension-version rejection to the exact artifact
    comparison so every catalog mutation has the same failure boundary.
    """
    decoded_object: object = json.loads(
        snapshot,
        object_pairs_hook=_object_without_duplicates,
        parse_constant=_reject_constant,
        parse_float=_reject_float,
    )
    decoded = _object_mapping(
        decoded_object, message="PostgreSQL catalog artifact has unexpected keys"
    )
    if set(decoded) != set(CATALOG_KEYS):
        raise ValueError("PostgreSQL catalog artifact has unexpected keys")
    catalog: Catalog = {}
    for key in CATALOG_KEYS:
        rows = _object_list(
            decoded[key], message=f"PostgreSQL catalog artifact {key} must be a list"
        )
        normalized: list[tuple[CatalogScalar, ...]] = []
        for raw_row in rows:
            values = _object_list(
                raw_row, message=f"PostgreSQL catalog artifact {key} has an invalid row"
            )
            if len(values) != _ROW_WIDTHS[key]:
                raise ValueError(f"PostgreSQL catalog artifact {key} has an invalid row")
            row: list[CatalogScalar] = []
            for value in values:
                if not _catalog_scalar(value):
                    raise ValueError(f"PostgreSQL catalog artifact {key} has an invalid value")
                row.append(value)
            normalized.append(tuple(row))
        catalog[key] = tuple(normalized)
    profile = catalog["profile"]
    if len(profile) != 1 or profile[0][0] != POSTGRESQL_DEPARSE_PROFILE:
        raise ValueError("PostgreSQL catalog artifact has an unsupported deparse profile")
    (
        version_num,
        server_version,
        standard_strings,
        bytea_output,
        actual_schema_name,
        vector_dimension,
    ) = profile[0][1:]
    if (
        not isinstance(version_num, str)
        or not version_num.isdecimal()
        or int(version_num) // 10000 != POSTGRESQL_MAJOR
        or not isinstance(server_version, str)
        or not server_version.startswith(f"{POSTGRESQL_MAJOR}.")
        or standard_strings != "on"
        or bytea_output != "hex"
        or actual_schema_name != schema_name
    ):
        raise ValueError("PostgreSQL catalog artifact has unsupported server or session settings")
    if vector_dimension != VECTOR_DIMENSION:
        raise ValueError("PostgreSQL catalog artifact has an unsupported vector dimension")
    canonical_extensions: list[tuple[CatalogScalar, ...]] = []
    extensions_supported = tuple(ext_row[0] for ext_row in catalog["extensions"]) == tuple(
        _MIN_EXTENSION_VERSIONS
    )
    for ext_row in catalog["extensions"]:
        canonical_row, row_supported = _canonical_extension_row(ext_row)
        canonical_extensions.append(canonical_row)
        extensions_supported = extensions_supported and row_supported
    if require_canonical_extension_versions and not extensions_supported:
        raise ValueError("PostgreSQL catalog artifact has unsupported extension versions")
    catalog["extensions"] = tuple(canonical_extensions)
    catalog["profile"] = (
        (
            POSTGRESQL_DEPARSE_PROFILE,
            str(POSTGRESQL_MAJOR * 10000),
            f"{POSTGRESQL_MAJOR}.x",
            standard_strings,
            bytea_output,
            "brain",
            vector_dimension,
        ),
    )
    return catalog


__all__ = (
    "CATALOG_KEYS",
    "Catalog",
    "CatalogScalar",
    "POSTGRESQL_DEPARSE_PROFILE",
    "POSTGRESQL_MAJOR",
    "REQUIRED_EXTENSION_VERSIONS",
    "VECTOR_DIMENSION",
    "catalog_ddl_digest",
    "catalog_from_json_text",
    "normalize_catalog_bootstrap_owner",
    "catalog_snapshot_select_sql",
    "catalog_snapshot_sql",
)
