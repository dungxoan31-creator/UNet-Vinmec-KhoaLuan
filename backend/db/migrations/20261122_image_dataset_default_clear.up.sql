-- SQLite only. Requires explicit approval, stopped workers and a verified backup. Run BEFORE
-- 20261122_image_dataset_columns_retirement.up.sql.
-- The only non-NULL values are defaults: is_empty_mask = 0 on all rows (seed SQL and ORM) and
-- dataset_split = 'TRAIN' on app-uploaded rows (ORM default). Nothing reads them.
-- Aborts if any value other than ('TRAIN', 0 or NULL) exists, so curated research metadata is never cleared.
BEGIN IMMEDIATE;
CREATE TEMP TABLE image_default_clear_guard (only_orm_defaults INTEGER CHECK (only_orm_defaults = 1));
INSERT INTO image_default_clear_guard
SELECT NOT EXISTS (
    SELECT 1 FROM images
    WHERE (dataset_split IS NOT NULL AND dataset_split <> 'TRAIN')
       OR (is_empty_mask IS NOT NULL AND is_empty_mask <> 0)
);
DROP TABLE image_default_clear_guard;
UPDATE images SET dataset_split = NULL, is_empty_mask = NULL
WHERE dataset_split IS NOT NULL OR is_empty_mask IS NOT NULL;
COMMIT;
