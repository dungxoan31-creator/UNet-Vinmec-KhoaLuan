-- Enforce the active-image limit and replacement lineage at the SQLite boundary.
-- A replacement is a new immutable image row; the original row remains in history.
-- Apply offline with writers stopped; BEGIN IMMEDIATE makes the DDL batch atomic.
BEGIN IMMEDIATE;
CREATE UNIQUE INDEX IF NOT EXISTS uq_images_replacement_target
    ON images (replaces_image_id)
    WHERE replaces_image_id IS NOT NULL;

CREATE TRIGGER IF NOT EXISTS trg_images_active_limit_insert
BEFORE INSERT ON images
WHEN NEW.replaces_image_id IS NULL
 AND (
    SELECT COUNT(*)
    FROM images AS current_image
    WHERE current_image.study_id = NEW.study_id
      AND NOT EXISTS (
          SELECT 1
          FROM images AS replacement
          WHERE replacement.replaces_image_id = current_image.id
      )
 ) >= 2
BEGIN
    SELECT RAISE(ABORT, 'A study may contain at most two active images.');
END;

CREATE TRIGGER IF NOT EXISTS trg_images_replacement_insert
BEFORE INSERT ON images
WHEN NEW.replaces_image_id IS NOT NULL
 AND NOT EXISTS (
    SELECT 1
    FROM images AS replaced
    WHERE replaced.id = NEW.replaces_image_id
      AND replaced.study_id = NEW.study_id
      AND replaced.quality_status = 'NEEDS_REUPLOAD'
      AND NOT EXISTS (
          SELECT 1
          FROM images AS prior_replacement
          WHERE prior_replacement.replaces_image_id = replaced.id
      )
 )
BEGIN
    SELECT RAISE(ABORT, 'Replacement must target an unreplaced NEEDS_REUPLOAD image in the same study.');
END;

CREATE TRIGGER IF NOT EXISTS trg_images_lineage_immutable
BEFORE UPDATE OF study_id, replaces_image_id ON images
WHEN NEW.study_id IS NOT OLD.study_id
  OR NEW.replaces_image_id IS NOT OLD.replaces_image_id
BEGIN
    SELECT RAISE(ABORT, 'Image study and replacement lineage are immutable.');
END;
COMMIT;
