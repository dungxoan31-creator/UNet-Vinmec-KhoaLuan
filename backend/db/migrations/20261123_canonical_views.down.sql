-- SQLite only. Run FIRST in rollback, before 20261122_image_dataset_columns_retirement.down.sql.
-- Restores the four pre-migration snake_case views (hinh_anh in its post-column-retirement form).
BEGIN IMMEDIATE;
DROP VIEW benh_nhan;
DROP VIEW ca_khao_sat;
DROP VIEW hinh_anh;
DROP VIEW ket_qua_ai;
DROP VIEW ban_danh_gia;
DROP VIEW nhat_ky_kiem_toan;
CREATE VIEW ca_khao_sat AS
SELECT
    id AS ma_ca,
    patient_id AS ma_benh_nhan,
    visit_no AS so_luot_kham,
    study_date AS ngay_khao_sat,
    report_status AS trang_thai,
    device_vendor AS hang_thiet_bi,
    probe_type AS loai_dau_do,
    ovary_side AS ben_buong_trung,
    clinical_indication AS chi_dinh_lam_sang,
    created_at AS thoi_diem_tao
FROM studies;
CREATE VIEW ban_danh_gia AS
SELECT
    id AS ma_danh_gia,
    image_id AS ma_anh,
    doctor_id AS ma_bac_si,
    doctor_action AS hanh_dong_bac_si,
    lesion_type AS loai_ton_thuong,
    clinical_notes AS ghi_chu_lam_sang,
    max_diameter_mm AS duong_kinh_lon_nhat_mm,
    total_area_cm2 AS dien_tich_cm2,
    time_spent_seconds AS thoi_gian_thuc_hien_giay,
    is_official_ground_truth AS la_ground_truth_chinh_thuc,
    created_at AS thoi_diem_tao
FROM reviews;
CREATE VIEW nhat_ky_kiem_toan AS
SELECT
    id AS ma_nhat_ky,
    entity_name AS ten_thuc_the,
    entity_id AS ma_thuc_the,
    action_type AS loai_hanh_dong,
    actor_id AS ma_nguoi_thao_tac,
    details AS chi_tiet_json,
    timestamp AS thoi_gian_ghi_nhan
FROM audit_logs;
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
