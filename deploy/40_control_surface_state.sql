-- Durable persistence for the repository control-surface engine
-- (ubt_os/core/control_surfaces_core.py, ubt_os/core/control_surface_persistence.py).
--
-- The engine's ControlSurfaceStateStore protocol is a generic
-- partition + entity_key document store; the engine itself decides what
-- goes in each document and never inspects this schema directly. Two
-- tables mirror the protocol's two operations exactly:
--   - control_surface_state:        read()/write() -- one JSON document per
--                                    (partition, entity_key).
--   - control_surface_reservations: reserve()       -- an idempotency claim,
--                                    keyed the same way; a plain unique-key
--                                    insert is already atomic, so no
--                                    SELECT-then-INSERT race is possible.
-- Both are additive and independent of every other table -- the engine's own
-- entity_key already encodes whatever scope (workspace/project/thread) a
-- partition needs, so neither table carries a foreign key.
BEGIN;

CREATE TABLE IF NOT EXISTS control_surface_state (
    partition   TEXT NOT NULL,
    entity_key  TEXT NOT NULL,
    document    JSONB NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (partition, entity_key)
);

CREATE TABLE IF NOT EXISTS control_surface_reservations (
    partition    TEXT NOT NULL,
    entity_key   TEXT NOT NULL,
    reserved_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (partition, entity_key)
);

-- 13_enable_rls.sql's own migration is dynamic (it walks pg_class), but
-- only at the moment it runs -- it already ran once on this database before
-- this migration existed, so it will not retroactively cover these two new
-- tables. Every migration after 13 enables RLS on its own new tables
-- directly (see 36_account_edition_identity.sql); this one follows suit.
ALTER TABLE control_surface_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE control_surface_state FORCE ROW LEVEL SECURITY;
ALTER TABLE control_surface_reservations ENABLE ROW LEVEL SECURITY;
ALTER TABLE control_surface_reservations FORCE ROW LEVEL SECURITY;

REVOKE ALL ON control_surface_state FROM PUBLIC, anon, authenticated;
REVOKE ALL ON control_surface_reservations FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON control_surface_state TO service_role;
GRANT SELECT, INSERT ON control_surface_reservations TO service_role;

COMMIT;
