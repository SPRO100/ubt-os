BEGIN;
DO $guard$
BEGIN
  IF EXISTS (SELECT 1 FROM account_edition_bindings) THEN
    RAISE EXCEPTION 'rollback blocked: account edition bindings contain data';
  END IF;
END $guard$;
DROP FUNCTION IF EXISTS unbind_account_edition_v1(UUID,UUID,UUID,UUID,INTEGER,UUID,TEXT);
DROP FUNCTION IF EXISTS bind_account_edition_v1(UUID,UUID,UUID,UUID,UUID,INTEGER,UUID,TEXT);
DROP TABLE IF EXISTS account_edition_bindings;
COMMIT;
