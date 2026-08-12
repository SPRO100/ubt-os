-- Migration 36: explicit, owner-approved Fleet Account ↔ Account Edition identity.
-- Additive only; no legacy backfill and no provider/runtime side effects.
BEGIN;
DO $preflight$
BEGIN
  IF to_regclass('public.workspaces') IS NULL OR to_regclass('public.projects') IS NULL
     OR to_regclass('public.fleet_accounts') IS NULL OR to_regclass('public.account_editions') IS NULL
     OR to_regclass('public.security_audit_events') IS NULL THEN
    RAISE EXCEPTION 'migration 36 requires workspace, project, fleet, edition and audit foundations';
  END IF;
END $preflight$;

CREATE TABLE IF NOT EXISTS account_edition_bindings (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  project_id UUID NOT NULL,
  account_id UUID NOT NULL,
  account_edition_id UUID NOT NULL,
  state TEXT NOT NULL DEFAULT 'active',
  version INTEGER NOT NULL DEFAULT 1,
  created_by_auth_user_id UUID NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (id, workspace_id),
  FOREIGN KEY (project_id, workspace_id) REFERENCES projects(id, workspace_id) ON DELETE RESTRICT,
  FOREIGN KEY (account_id, workspace_id) REFERENCES fleet_accounts(id, workspace_id) ON DELETE RESTRICT,
  FOREIGN KEY (account_edition_id, workspace_id) REFERENCES account_editions(id, workspace_id) ON DELETE RESTRICT,
  CHECK (state IN ('active', 'unbound')),
  CHECK (version > 0)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_account_edition_binding_active
  ON account_edition_bindings(workspace_id, project_id, account_id, account_edition_id)
  WHERE state = 'active';
CREATE INDEX IF NOT EXISTS idx_account_edition_bindings_scope
  ON account_edition_bindings(workspace_id, project_id, account_id);
ALTER TABLE account_edition_bindings ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS account_edition_bindings_member_read ON account_edition_bindings;
CREATE POLICY account_edition_bindings_member_read ON account_edition_bindings
  FOR SELECT TO authenticated USING (is_active_workspace_member(workspace_id));

CREATE OR REPLACE FUNCTION bind_account_edition_v1(
  p_binding_id UUID, p_workspace_id UUID, p_project_id UUID, p_account_id UUID,
  p_account_edition_id UUID, p_expected_version INTEGER, p_auth_user_id UUID,
  p_idempotency_key TEXT
) RETURNS SETOF account_edition_bindings
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $function$
DECLARE current_row account_edition_bindings%ROWTYPE; inserted account_edition_bindings%ROWTYPE;
BEGIN
  PERFORM 1 FROM fleet_accounts WHERE id=p_account_id AND workspace_id=p_workspace_id AND project_id=p_project_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'account_scope_not_found' USING ERRCODE='P0001'; END IF;
  PERFORM 1 FROM account_editions WHERE id=p_account_edition_id AND workspace_id=p_workspace_id AND project_id=p_project_id;
  IF NOT FOUND THEN RAISE EXCEPTION 'account_edition_scope_not_found' USING ERRCODE='P0001'; END IF;
  SELECT * INTO current_row FROM account_edition_bindings
    WHERE workspace_id=p_workspace_id AND project_id=p_project_id AND account_id=p_account_id
      AND account_edition_id=p_account_edition_id AND state='active' FOR UPDATE;
  IF FOUND THEN
    IF p_expected_version IS NOT NULL AND current_row.version <> p_expected_version THEN
      RAISE EXCEPTION 'account_edition_binding_version_stale' USING ERRCODE='P0001';
    END IF;
    RETURN NEXT current_row; RETURN;
  END IF;
  INSERT INTO account_edition_bindings(id,workspace_id,project_id,account_id,account_edition_id,created_by_auth_user_id)
    VALUES (p_binding_id,p_workspace_id,p_project_id,p_account_id,p_account_edition_id,p_auth_user_id)
    RETURNING * INTO inserted;
  RETURN NEXT inserted;
END $function$;

CREATE OR REPLACE FUNCTION unbind_account_edition_v1(
  p_workspace_id UUID, p_project_id UUID, p_account_id UUID, p_account_edition_id UUID,
  p_expected_version INTEGER, p_auth_user_id UUID, p_idempotency_key TEXT
) RETURNS SETOF account_edition_bindings
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $function$
DECLARE current_row account_edition_bindings%ROWTYPE; updated_row account_edition_bindings%ROWTYPE;
BEGIN
  SELECT * INTO current_row FROM account_edition_bindings
    WHERE workspace_id=p_workspace_id AND project_id=p_project_id AND account_id=p_account_id
      AND account_edition_id=p_account_edition_id AND state='active' FOR UPDATE;
  IF NOT FOUND THEN RETURN; END IF;
  IF p_expected_version IS NOT NULL AND current_row.version <> p_expected_version THEN
    RAISE EXCEPTION 'account_edition_binding_version_stale' USING ERRCODE='P0001';
  END IF;
  UPDATE account_edition_bindings SET state='unbound', version=version+1, updated_at=NOW()
    WHERE id=current_row.id RETURNING * INTO updated_row;
  RETURN NEXT updated_row;
END $function$;

REVOKE ALL ON TABLE account_edition_bindings FROM PUBLIC, anon, authenticated;
GRANT SELECT ON account_edition_bindings TO authenticated;
GRANT EXECUTE ON FUNCTION bind_account_edition_v1(UUID,UUID,UUID,UUID,UUID,INTEGER,UUID,TEXT) TO service_role;
GRANT EXECUTE ON FUNCTION unbind_account_edition_v1(UUID,UUID,UUID,UUID,INTEGER,UUID,TEXT) TO service_role;
COMMIT;
