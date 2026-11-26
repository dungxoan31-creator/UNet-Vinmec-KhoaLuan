BEGIN IMMEDIATE;
DROP TRIGGER IF EXISTS trg_images_lineage_immutable;
DROP TRIGGER IF EXISTS trg_images_replacement_insert;
DROP TRIGGER IF EXISTS trg_images_active_limit_insert;
DROP INDEX IF EXISTS uq_images_replacement_target;
COMMIT;
