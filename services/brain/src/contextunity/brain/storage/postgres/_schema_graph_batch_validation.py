"""Private PostgreSQL graph batch validation owner."""

from __future__ import annotations


def build_graph_enrichment_batch_schema_validation_sql() -> str:
    """Fail closed unless the v1 baseline retained the private batch RLS fence."""
    return """
        DO $$
        #variable_conflict use_variable
        DECLARE
            table_name TEXT;
            expected_columns JSONB := '{
                "graph_enrichment_batches":{"batch_id":"uuid:NO:","tenant_id":"text:NO:",\
"source_id":"text:NO:","source_revision_id":"uuid:NO:","job_id":"uuid:NO:","batch_digest":"text:NO:",\
"canonical_bytes":"bytea:NO:","extractor_id":"text:NO:","created_at":"timestamptz:NO:now()"},
                "graph_enrichment_batch_cells":{"tenant_id":"text:NO:","source_id":"text:NO:",\
"source_revision_id":"uuid:NO:","batch_id":"uuid:NO:","source_local_node_key":"text:NO:","cell_id":"text:NO:",\
"content_hash":"text:NO:"},
                "graph_enrichment_batch_edges":{"tenant_id":"text:NO:","source_id":"text:NO:",\
"source_revision_id":"uuid:NO:","batch_id":"uuid:NO:","source_local_node_key":"text:NO:",\
"target_local_node_key":"text:NO:","relation":"text:NO:","edge_id":"uuid:NO:","revision_id":"uuid:NO:",\
"content_hash":"text:NO:"},
                "graph_enrichment_heads":{"tenant_id":"text:NO:","source_id":"text:NO:",\
"source_revision_id":"uuid:NO:","batch_id":"uuid:NO:","updated_at":"timestamptz:NO:now()"}
            }'::jsonb;
            expected_tenant_fence TEXT := '((tenant_id = current_setting(''app.current_tenant''::text, true)) \
OR (current_setting(''app.current_tenant''::text, true) = ''*''::text))';
            expected_purge_guard TEXT := '(current_setting(''app.source_purge_authorized''::text, true) = \
''allow''::text)';
            expected_acl JSONB;
            expected_column_acl JSONB;
            expected_policies JSONB;
            expected_indexes JSONB;
            expected_constraint_count INTEGER;
        BEGIN
            FOREACH table_name IN ARRAY ARRAY[
                'graph_enrichment_batches', 'graph_enrichment_batch_cells',
                'graph_enrichment_batch_edges', 'graph_enrichment_heads'
            ] LOOP
                expected_policies := jsonb_build_array(
                    jsonb_build_array(table_name || '_purge_delete_guard', 'RESTRICTIVE', jsonb_build_array(\
'public'), 'DELETE', expected_purge_guard, ''),
                    jsonb_build_array(table_name || '_tenant_isolation', 'PERMISSIVE', jsonb_build_array(\
'public'), 'ALL', expected_tenant_fence, expected_tenant_fence)
                );
                expected_acl := '[]'::jsonb;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_admin') THEN
                    expected_acl := expected_acl || '[
                        ["brain_admin","DELETE",false],["brain_admin","INSERT",false],
                        ["brain_admin","REFERENCES",false],["brain_admin","SELECT",false],
                        ["brain_admin","TRIGGER",false],["brain_admin","TRUNCATE",false],
                        ["brain_admin","UPDATE",false]
                    ]'::jsonb;
                END IF;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_app') THEN
                    expected_acl := expected_acl || '[
                        ["brain_app","DELETE",false],["brain_app","INSERT",false],
                        ["brain_app","SELECT",false]
                    ]'::jsonb;
                END IF;
                expected_column_acl := '[]'::jsonb;
                IF table_name = 'graph_enrichment_heads'
                   AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_app') THEN
                    expected_column_acl := '[
                        ["batch_id","brain_app","UPDATE",false],
                        ["source_revision_id","brain_app","UPDATE",false],
                        ["updated_at","brain_app","UPDATE",false]
                    ]'::jsonb;
                END IF;
                expected_indexes := CASE table_name
                    WHEN 'graph_enrichment_batches' THEN '[
                        ["graph_enrichment_batches_batch_uq",\
 "CREATE UNIQUE INDEX graph_enrichment_batches_batch_uq ON \
graph_enrichment_batches USING btree (tenant_id, source_id, source_revision_id, batch_id)",true,true,true,true],
                        ["graph_enrichment_batches_digest_uq",\
 "CREATE UNIQUE INDEX graph_enrichment_batches_digest_uq ON \
graph_enrichment_batches USING btree (tenant_id, source_id, source_revision_id, batch_digest)",true,true,true,true],
                        ["graph_enrichment_batches_pkey","CREATE UNIQUE INDEX graph_enrichment_batches_pkey \
ON graph_enrichment_batches USING btree (batch_id)",true,true,true,true],
                        ["graph_enrichment_batches_source_idx","CREATE INDEX \
graph_enrichment_batches_source_idx ON graph_enrichment_batches USING btree (tenant_id, source_id, \
source_revision_id)",false,true,true,true]
                    ]'::jsonb
                    WHEN 'graph_enrichment_batch_cells' THEN '[
                        ["graph_enrichment_batch_cells_pkey","CREATE UNIQUE INDEX \
graph_enrichment_batch_cells_pkey ON graph_enrichment_batch_cells USING btree (tenant_id, batch_id, \
source_local_node_key)",true,true,true,true],
                        ["graph_enrichment_batch_cells_tenant_id_batch_id_cell_id_key","CREATE UNIQUE INDEX \
graph_enrichment_batch_cells_tenant_id_batch_id_cell_id_key ON graph_enrichment_batch_cells USING btree (\
tenant_id, batch_id, cell_id)",true,true,true,true]
                    ]'::jsonb
                    WHEN 'graph_enrichment_batch_edges' THEN '[
                        ["graph_enrichment_batch_edges_pkey","CREATE UNIQUE INDEX \
graph_enrichment_batch_edges_pkey ON graph_enrichment_batch_edges USING btree (tenant_id, batch_id, \
source_local_node_key, target_local_node_key, relation)",true,true,true,true],
                        ["graph_enrichment_batch_edges_tenant_id_batch_id_edge_id_revisio","CREATE \
UNIQUE INDEX graph_enrichment_batch_edges_tenant_id_batch_id_edge_id_revisio ON \
graph_enrichment_batch_edges USING btree (tenant_id, batch_id, edge_id, revision_id)",true,true,true,true]
                    ]'::jsonb
                    WHEN 'graph_enrichment_heads' THEN '[
                        ["graph_enrichment_heads_pkey","CREATE UNIQUE INDEX graph_enrichment_heads_pkey ON \
graph_enrichment_heads USING btree (tenant_id, source_id)",true,true,true,true]
                    ]'::jsonb
                END;
                expected_constraint_count := CASE table_name
                    WHEN 'graph_enrichment_batches' THEN 7
                    WHEN 'graph_enrichment_batch_cells' THEN 4
                    WHEN 'graph_enrichment_batch_edges' THEN 5
                    WHEN 'graph_enrichment_heads' THEN 2
                    ELSE 0
                END;
                IF to_regclass(format('%I.%I', current_schema(), table_name)) IS NULL
                    OR NOT EXISTS (
                       SELECT 1
                       FROM pg_class AS table_class
                       JOIN pg_roles AS owner_role ON owner_role.oid = table_class.relowner
                       WHERE table_class.oid = to_regclass(
                                 format('%I.%I', current_schema(), table_name)
                             )
                           AND owner_role.rolname = current_user
                   )
                   OR NOT EXISTS (
                       SELECT 1 FROM pg_roles
                       WHERE rolname = 'brain_app'
                         AND NOT rolcanlogin AND NOT rolbypassrls AND NOT rolsuper
                   )
                   OR NOT EXISTS (
                       SELECT 1 FROM pg_roles
                       WHERE rolname = 'brain_admin'
                         AND NOT rolcanlogin AND rolbypassrls AND NOT rolsuper
                   )
                   OR (SELECT jsonb_object_agg(column_name, udt_name || ':' || is_nullable || ':' || COALESCE(\
column_default, ''))
                       FROM information_schema.columns AS column_def
                       WHERE column_def.table_schema = current_schema()
                         AND column_def.table_name = table_name) <> expected_columns -> table_name
                   OR (SELECT COUNT(*) FROM pg_constraint AS constraint_def
                       JOIN pg_class AS owning_table ON owning_table.oid = constraint_def.conrelid
                       WHERE owning_table.relnamespace = current_schema()::regnamespace
                          AND owning_table.relname = table_name) <> expected_constraint_count
                   OR EXISTS (
                       SELECT 1
                       FROM pg_constraint AS constraint_def
                       JOIN pg_class AS owning_table ON owning_table.oid = constraint_def.conrelid
                       WHERE owning_table.relnamespace = current_schema()::regnamespace
                         AND owning_table.relname = table_name
                         AND (
                             (table_name = 'graph_enrichment_batches' AND constraint_def.conname NOT IN (
                                 'graph_enrichment_batches_batch_digest_check',
                                   'graph_enrichment_batches_extractor_id_check',
                                  'graph_enrichment_batches_pkey',
                                  'graph_enrichment_batches_digest_uq',
                                  'graph_enrichment_batches_batch_uq',
                                  'graph_enrichment_batches_source_fk',
                                  'graph_enrichment_batches_job_fk'
                             ))
                             OR (table_name = 'graph_enrichment_batch_cells' AND constraint_def.conname NOT IN (
                                 'graph_enrichment_batch_cells_pkey',
                                 'graph_enrichment_batch_cells_tenant_id_batch_id_cell_id_key',
                                   'graph_enrichment_batch_cells_batch_fk',
                                 'graph_enrichment_batch_cells_tenant_id_cell_id_fkey'
                             ))
                             OR (table_name = 'graph_enrichment_batch_edges' AND constraint_def.conname NOT IN (
                                 'graph_enrichment_batch_edges_content_hash_check',
                                 'graph_enrichment_batch_edges_pkey',
                                  'graph_enrichment_batch_edges_tenant_id_batch_id_edge_id_revisio',
                                   'graph_enrichment_batch_edges_batch_fk',
                                  'graph_enrichment_batch_edges_edge_fk'
                             ))
                             OR (table_name = 'graph_enrichment_heads' AND constraint_def.conname NOT IN (
                                  'graph_enrichment_heads_pkey',
                                   'graph_enrichment_heads_batch_fk'
                             ))
                         )
                   )
                   OR (SELECT COALESCE(jsonb_agg(jsonb_build_array(constraint_def.conname,
                           constraint_def.contype, constraint_def.convalidated,
                           pg_get_constraintdef(constraint_def.oid, FALSE)) ORDER BY constraint_def.conname),
                           '[]'::jsonb)
                       FROM pg_constraint AS constraint_def
                       JOIN pg_class AS owning_table ON owning_table.oid = constraint_def.conrelid
                       WHERE owning_table.relnamespace = current_schema()::regnamespace
                          AND owning_table.relname = table_name) <> (CASE table_name
                           WHEN 'graph_enrichment_batches' THEN '[
                               ["graph_enrichment_batches_batch_digest_check","c",true,"CHECK ((batch_digest \
~ ''^[0-9a-f]{64}$''::text))"],
                                 \
["graph_enrichment_batches_batch_uq","u",true,"UNIQUE (tenant_id, \
source_id, source_revision_id, batch_id)"],
                                 \
["graph_enrichment_batches_digest_uq","u",true,"UNIQUE (\
tenant_id, source_id, source_revision_id, batch_digest)"],
                                  ["graph_enrichment_batches_extractor_id_check","c",true,"CHECK (((length(\
extractor_id) >= 1) AND (length(extractor_id) <= 128)))"],
                                 \
["graph_enrichment_batches_job_fk","f",true,"FOREIGN KEY (\
tenant_id, source_id, source_revision_id, job_id) REFERENCES graph_enrichment_jobs(tenant_id, source_id, \
source_revision_id, job_id) ON DELETE RESTRICT"],
                                 ["graph_enrichment_batches_pkey","p",true,"PRIMARY KEY (batch_id)"],
["graph_enrichment_batches_source_fk","f",\
true,"FOREIGN KEY (tenant_id, source_id, source_revision_id) REFERENCES cell_source_revisions(tenant_id, \
source_id, revision_id) ON DELETE RESTRICT"]
                           ]'::jsonb
                           WHEN 'graph_enrichment_batch_cells' THEN '[
                                ["graph_enrichment_batch_cells_batch_fk","f",true,"FOREIGN KEY (\
tenant_id, source_id, source_revision_id, batch_id) REFERENCES graph_enrichment_batches(tenant_id, source_id, \
source_revision_id, batch_id) ON DELETE RESTRICT"],
                                ["graph_enrichment_batch_cells_pkey","p",true,"PRIMARY KEY (tenant_id, \
batch_id, source_local_node_key)"],
                                ["graph_enrichment_batch_cells_tenant_id_batch_id_cell_id_key","u",true,\
"UNIQUE (tenant_id, batch_id, cell_id)"],
                                ["graph_enrichment_batch_cells_tenant_id_cell_id_fkey","f",true,"FOREIGN KEY (\
tenant_id, cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT"]
                           ]'::jsonb
                           WHEN 'graph_enrichment_batch_edges' THEN '[
                                ["graph_enrichment_batch_edges_batch_fk","f",true,"FOREIGN KEY (\
tenant_id, source_id, source_revision_id, batch_id) REFERENCES graph_enrichment_batches(tenant_id, source_id, \
source_revision_id, batch_id) ON DELETE RESTRICT"],
                                ["graph_enrichment_batch_edges_content_hash_check","c",true,"CHECK ((\
content_hash ~ ''^[0-9a-f]{64}$''::text))"],
                                ["graph_enrichment_batch_edges_edge_fk","f",true,\
"FOREIGN KEY (tenant_id, edge_id, revision_id) REFERENCES cell_edge_revisions(tenant_id, edge_id, revision_id)\
 ON DELETE RESTRICT"],
                                ["graph_enrichment_batch_edges_pkey","p",true,"PRIMARY KEY (tenant_id, \
batch_id, source_local_node_key, target_local_node_key, relation)"],
                                 ["graph_enrichment_batch_edges_tenant_id_batch_id_edge_id_revisio",\
"u",true,"UNIQUE (tenant_id, batch_id, edge_id, revision_id)"]
                           ]'::jsonb
                           WHEN 'graph_enrichment_heads' THEN '[
                                \
["graph_enrichment_heads_batch_fk","f",true,"FOREIGN KEY (\
tenant_id, source_id, source_revision_id, batch_id) REFERENCES graph_enrichment_batches(tenant_id, source_id, \
source_revision_id, batch_id) ON DELETE RESTRICT"],
                                ["graph_enrichment_heads_pkey","p",true,"PRIMARY KEY (tenant_id, source_id)"]
                           ]'::jsonb
                        END)
                    OR (SELECT COALESCE(jsonb_agg(jsonb_build_array(
                            index_class.relname,
                             replace(pg_get_indexdef(index_def.indexrelid),
                                 format(' ON %I.', current_schema()), ' ON '),
                             index_def.indisunique,
                             index_def.indisvalid, index_def.indisready, index_def.indislive
                        ) ORDER BY index_class.relname), '[]'::jsonb)
                        FROM pg_index AS index_def
                        JOIN pg_class AS index_class ON index_class.oid = index_def.indexrelid
                        WHERE index_def.indrelid = to_regclass(
                                  format('%I.%I', current_schema(), table_name)
                              )) <> expected_indexes
                   OR NOT EXISTS (SELECT 1 FROM pg_class
                                  WHERE oid = to_regclass(format('%I.%I', current_schema(), table_name))
                                    AND relrowsecurity AND relforcerowsecurity)
                   OR (SELECT COALESCE(jsonb_agg(jsonb_build_array(policyname, permissive, to_jsonb(roles), cmd,
                           COALESCE(qual, ''), COALESCE(with_check, '')) ORDER BY policyname), '[]'::jsonb)
                       FROM pg_policies AS policy_def
                       WHERE policy_def.schemaname = current_schema()
                         AND policy_def.tablename = table_name) <> expected_policies
                   OR (SELECT COALESCE(jsonb_agg(jsonb_build_array(COALESCE(role.rolname, 'PUBLIC'),
                           privilege.privilege_type, privilege.is_grantable) ORDER BY COALESCE(role.rolname, 'PUBLIC'),
                           privilege.privilege_type, privilege.is_grantable), '[]'::jsonb)
                       FROM pg_class AS table_class
                       CROSS JOIN LATERAL aclexplode(table_class.relacl) AS privilege
                       LEFT JOIN pg_roles AS role ON role.oid = privilege.grantee
                       WHERE table_class.oid = to_regclass(format('%I.%I', current_schema(), table_name))
                         AND privilege.grantee <> table_class.relowner) <> \
expected_acl
                   OR (SELECT COALESCE(jsonb_agg(jsonb_build_array(column_def.attname,
                           COALESCE(role.rolname, 'PUBLIC'), privilege.privilege_type,
                           privilege.is_grantable) ORDER BY column_def.attname,
                           COALESCE(role.rolname, 'PUBLIC'), privilege.privilege_type,
                           privilege.is_grantable), '[]'::jsonb)
                       FROM pg_attribute AS column_def
                       JOIN pg_class AS owning_table ON owning_table.oid = column_def.attrelid
                       CROSS JOIN LATERAL aclexplode(column_def.attacl) AS privilege
                       LEFT JOIN pg_roles AS role ON role.oid = privilege.grantee
                       WHERE column_def.attrelid = to_regclass(
                                 format('%I.%I', current_schema(), table_name)
                         )
                         AND column_def.attnum > 0
                         AND NOT column_def.attisdropped
                         AND privilege.grantee <> owning_table.relowner) <> expected_column_acl THEN
                    RAISE EXCEPTION 'graph enrichment batch schema violates the v1 RLS catalog';
                END IF;
            END LOOP;
            IF EXISTS (
                SELECT 1
                FROM (VALUES
                    ('graph_enrichment_batches', 'graph_enrichment_batches_no_update'),
                    ('graph_enrichment_batch_cells', 'graph_enrichment_batch_cells_no_update'),
                    ('graph_enrichment_batch_edges', 'graph_enrichment_batch_edges_no_update')
                ) AS expected_trigger(table_name, trigger_name)
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM pg_trigger AS trigger_def
                    JOIN pg_proc AS function_def ON function_def.oid = trigger_def.tgfoid
                    WHERE trigger_def.tgrelid = to_regclass(
                              format('%I.%I', current_schema(), expected_trigger.table_name)
                          )
                      AND trigger_def.tgname = expected_trigger.trigger_name
                      AND NOT trigger_def.tgisinternal AND trigger_def.tgenabled = 'O'
                      AND trigger_def.tgtype = 19
                      AND function_def.pronamespace = current_schema()::regnamespace
                      AND function_def.proname = 'reject_graph_enrichment_immutable_update'
                      AND function_def.prorettype = 'trigger'::regtype
                      AND regexp_replace(pg_get_functiondef(function_def.oid), '\\s+', ' ', 'g') =
                          'CREATE OR REPLACE FUNCTION ' || quote_ident(current_schema()) ||
                          '.reject_graph_enrichment_immutable_update() RETURNS trigger LANGUAGE plpgsql AS \
$function$ BEGIN RAISE EXCEPTION ''graph enrichment batches and mappings are immutable''; END $function$ '
                )
            )
               OR (SELECT COUNT(*) FROM pg_trigger AS trigger_def
                   WHERE trigger_def.tgrelid IN ('graph_enrichment_batches'::regclass,
                                                  'graph_enrichment_batch_cells'::regclass,
                                                  'graph_enrichment_batch_edges'::regclass)
                     AND NOT trigger_def.tgisinternal) <> 3 THEN
                RAISE EXCEPTION 'graph enrichment batch immutability is incomplete or malformed';
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM pg_policies AS select_policy
                WHERE schemaname = current_schema() AND tablename = 'cells'
                  AND policyname = 'cells_tenant_isolation_select'
                  AND qual LIKE '%graph_enrichment_batch_cells%'
            ) OR NOT EXISTS (
                SELECT 1 FROM pg_policies AS update_policy
                WHERE schemaname = current_schema() AND tablename = 'cells'
                  AND policyname = 'cells_tenant_isolation_update'
                  AND qual LIKE '%graph_enrichment_batch_cells%'
                  AND with_check LIKE '%graph_enrichment_batch_cells%'
            ) THEN
                RAISE EXCEPTION 'graph enrichment Cells currentness policy is incomplete or malformed';
            END IF;
        END;
        $$;
    """


__all__ = ("build_graph_enrichment_batch_schema_validation_sql",)
