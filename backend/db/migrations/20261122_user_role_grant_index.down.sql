-- SQLite only. Restores the redundant index for rollback of the matching up migration.
BEGIN IMMEDIATE;
CREATE INDEX ix_user_role_grants_user_id ON user_role_grants (user_id);
COMMIT;
