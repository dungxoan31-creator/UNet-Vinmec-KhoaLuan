-- SQLite only. Restores the two retired nullable columns (all values were defaults) and the original view.
BEGIN IMMEDIATE;
DROP VIEW IF EXISTS hinh_anh;
ALTER TABLE images ADD COLUMN is_empty_mask BOOLEAN;
ALTER TABLE images ADD COLUMN dataset_split VARCHAR(20);
CREATE VIEW hinh_anh AS
SELECT
    id AS ma_anh,
    study_id AS ma_ca,
    raw_path AS duong_dan_tep,
    laterality AS ben_buong_trung,
    width AS chieu_rong,
    height AS chieu_cao,
    pixel_spacing_mm AS ty_le_diem_anh_mm,
    dataset_split AS tap_du_lieu,
    created_at AS thoi_diem_tao
FROM images;
COMMIT;
