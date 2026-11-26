-- SQLite >= 3.35 only. Stop all workers and take a consistent backup first.
-- Drops images.dataset_split and images.is_empty_mask: no backend/API/UI reader; data splits live in
-- ai_training/splits CSV manifests. Abort if any non-NULL value exists because this migration does not
-- retain per-image research metadata for rollback.
-- The Vietnamese view hinh_anh exposed dataset_split, so it is recreated without tap_du_lieu.
-- Offline-only; not run by application startup.
BEGIN IMMEDIATE;
CREATE TEMP TABLE image_dataset_columns_guard (only_defaults INTEGER CHECK (only_defaults = 1));
INSERT INTO image_dataset_columns_guard
SELECT NOT EXISTS (
    SELECT 1 FROM images
    WHERE dataset_split IS NOT NULL OR is_empty_mask IS NOT NULL
);
DROP TABLE image_dataset_columns_guard;
DROP VIEW IF EXISTS hinh_anh;
ALTER TABLE images DROP COLUMN dataset_split;
ALTER TABLE images DROP COLUMN is_empty_mask;
CREATE VIEW hinh_anh AS
SELECT
    id AS ma_anh,
    study_id AS ma_ca,
    raw_path AS duong_dan_tep,
    laterality AS ben_buong_trung,
    width AS chieu_rong,
    height AS chieu_cao,
    pixel_spacing_mm AS ty_le_diem_anh_mm,
    created_at AS thoi_diem_tao
FROM images;
COMMIT;
