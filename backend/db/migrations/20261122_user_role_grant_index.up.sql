-- SQLite only. The UNIQUE(user_id, role) constraint already serves user_id-prefix lookups.
-- Abort unless both the redundant index and its replacement constraint are present.
-- This offline migration is not run by application startup.
BEGIN IMMEDIATE;
CREATE TEMP TABLE role_grant_index_guard (safe_to_drop INTEGER CHECK (safe_to_drop = 1));
INSERT INTO role_grant_index_guard
SELECT
    EXISTS (
        SELECT 1
        FROM pragma_index_list('user_role_grants') AS idx
        WHERE idx.name = 'ix_user_role_grants_user_id'
          AND idx.origin = 'c'
          AND idx."unique" = 0
          AND idx.partial = 0
    )
    AND EXISTS (
        SELECT 1
        FROM pragma_index_list('user_role_grants') AS idx
        WHERE idx.origin = 'u'
          AND idx."unique" = 1
          AND idx.partial = 0
          AND (SELECT count(*) FROM pragma_index_xinfo(idx.name) WHERE key = 1) = 2
          AND EXISTS (
              SELECT 1 FROM pragma_index_xinfo(idx.name)
              WHERE key = 1 AND seqno = 0 AND name = 'user_id'
          )
          AND EXISTS (
              SELECT 1 FROM pragma_index_xinfo(idx.name)
              WHERE key = 1 AND seqno = 1 AND name = 'role'
          )
    );
DROP INDEX ix_user_role_grants_user_id;
DROP TABLE role_grant_index_guard;
COMMIT;
