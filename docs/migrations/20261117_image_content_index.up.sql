-- SQLite only. Stop all application workers before applying to an operational DB.
-- Take a sqlite3.Connection.backup() first; do not copy a live DB without its WAL.
-- Intentionally NOT run by application startup: existing live schemas stay intact.
BEGIN IMMEDIATE;
CREATE TEMP TABLE image_content_index_guard (equivalent_constraint INTEGER CHECK (equivalent_constraint = 1));
INSERT INTO image_content_index_guard
SELECT EXISTS (
    SELECT 1
    FROM pragma_index_list('images') AS idx
    WHERE idx.origin = 'u' AND idx."unique" = 1 AND idx.partial = 0
      AND (SELECT count(*) FROM pragma_index_xinfo(idx.name) WHERE key = 1) = 2
      AND EXISTS (
          SELECT 1 FROM pragma_index_xinfo(idx.name)
          WHERE key = 1 AND seqno = 0 AND name = 'study_id' AND coll = 'BINARY'
      )
      AND EXISTS (
          SELECT 1 FROM pragma_index_xinfo(idx.name)
          WHERE key = 1 AND seqno = 1 AND name = 'source_content_sha256' AND coll = 'BINARY'
      )
);
DROP INDEX IF EXISTS uq_study_source_content_sha256;
DROP TABLE image_content_index_guard;
COMMIT;
