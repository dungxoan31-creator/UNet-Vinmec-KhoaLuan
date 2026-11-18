-- Offline rollback: restores only the redundant index, without changing rows.
BEGIN IMMEDIATE;
CREATE UNIQUE INDEX IF NOT EXISTS uq_study_source_content_sha256
ON images(study_id, source_content_sha256);
COMMIT;
