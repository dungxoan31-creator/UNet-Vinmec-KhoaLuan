-- SQLite only. Step 8 of 8: run LAST, after 20261122_image_dataset_columns_retirement.
-- Six canonical Vietnamese read views over the clinical chain
--   benh_nhan -> ca_khao_sat -> hinh_anh -> ket_qua_ai / ban_danh_gia, plus nhat_ky_kiem_toan.
-- Every view carries ma_co_so: filter on it for facility-scoped SQL. Views never enforce authorization.
-- No national ID, phone, credential, idempotency or hash column is exposed.
-- Requires explicit approval, stopped workers and a verified backup. Offline-only.
BEGIN IMMEDIATE;
DROP VIEW ca_khao_sat;
DROP VIEW ban_danh_gia;
DROP VIEW nhat_ky_kiem_toan;
DROP VIEW hinh_anh;
CREATE VIEW benh_nhan AS
SELECT
    d.id AS ma_ho_so,
    d.patient_code AS ma_benh_nhan,
    d.display_name AS ho_ten,
    d.birth_year AS nam_sinh,
    d.gender AS gioi_tinh,
    d.is_active AS dang_hoat_dong,
    d.facility_id AS ma_co_so,
    f.name AS co_so,
    (SELECT COUNT(*) FROM studies s WHERE s.patient_directory_id = d.id) AS so_lan_kham,
    d.created_at AS thoi_diem_tao
FROM patient_directory d
LEFT JOIN facilities f ON f.id = d.facility_id;

CREATE VIEW ca_khao_sat AS
SELECT
    s.id AS ma_ca,
    s.patient_directory_id AS ma_ho_so,
    d.display_name AS ho_ten,
    s.patient_id AS ma_benh_nhan_an_danh,
    s.visit_no AS so_luot_kham,
    s.study_date AS ngay_kham,
    s.status AS trang_thai_kham,
    s.report_status AS trang_thai_bao_cao,
    s.ovary_side AS ben_buong_trung,
    s.clinical_indication AS chi_dinh_lam_sang,
    s.assignee_id AS ma_bac_si_phu_trach,
    u.full_name AS bac_si_phu_trach,
    s.facility_id AS ma_co_so,
    s.is_demo AS la_ca_demo,
    (SELECT COUNT(*) FROM images i WHERE i.study_id = s.id) AS so_anh,
    s.created_at AS thoi_diem_tao
FROM studies s
LEFT JOIN patient_directory d ON d.id = s.patient_directory_id
LEFT JOIN users u ON u.id = s.assignee_id;

CREATE VIEW hinh_anh AS
SELECT
    i.id AS ma_anh,
    i.study_id AS ma_ca,
    i.raw_path AS duong_dan_tep,
    i.filename AS ten_tep,
    i.laterality AS ben_buong_trung,
    i.quality_status AS trang_thai_chat_luong,
    i.width AS chieu_rong,
    i.height AS chieu_cao,
    i.pixel_spacing_mm AS ty_le_diem_anh_mm,
    i.calibration_source AS nguon_hieu_chuan,
    s.facility_id AS ma_co_so,
    i.created_at AS thoi_diem_tao
FROM images i
JOIN studies s ON s.id = i.study_id;

CREATE VIEW ket_qua_ai AS
SELECT
    p.id AS ma_du_doan,
    p.image_id AS ma_anh,
    i.study_id AS ma_ca,
    i.laterality AS ben_buong_trung,
    p.model_version AS phien_ban_mo_hinh,
    p.confidence_score AS do_tin_cay,
    p.iqa_score AS diem_chat_luong_anh,
    p.inference_time_ms AS thoi_gian_suy_luan_ms,
    s.facility_id AS ma_co_so,
    p.created_at AS thoi_diem_tao
FROM predictions p
JOIN images i ON i.id = p.image_id
JOIN studies s ON s.id = i.study_id;

CREATE VIEW ban_danh_gia AS
SELECT
    r.id AS ma_danh_gia,
    r.image_id AS ma_anh,
    i.study_id AS ma_ca,
    i.laterality AS ben_buong_trung,
    r.prediction_id AS ma_du_doan,
    r.doctor_id AS ma_bac_si,
    r.doctor_action AS hanh_dong_bac_si,
    r.lesion_type AS loai_ton_thuong,
    r.max_diameter_mm AS duong_kinh_lon_nhat_mm,
    r.ortho_diameter_mm AS duong_kinh_vuong_goc_mm,
    r.total_area_cm2 AS dien_tich_cm2,
    r.clinical_notes AS ghi_chu_lam_sang,
    r.time_spent_seconds AS thoi_gian_thuc_hien_giay,
    r.is_official_ground_truth AS la_ground_truth_chinh_thuc,
    s.facility_id AS ma_co_so,
    r.created_at AS thoi_diem_tao
FROM reviews r
JOIN images i ON i.id = r.image_id
JOIN studies s ON s.id = i.study_id;

CREATE VIEW nhat_ky_kiem_toan AS
SELECT
    a.id AS ma_nhat_ky,
    a.timestamp AS thoi_gian_ghi_nhan,
    a.action_type AS loai_hanh_dong,
    a.entity_name AS ten_thuc_the,
    a.entity_id AS ma_thuc_the,
    a.actor_id AS ma_nguoi_thao_tac,
    u.full_name AS nguoi_thao_tac,
    u.facility_id AS ma_co_so,
    a.details AS chi_tiet_json
FROM audit_logs a
LEFT JOIN users u ON u.id = (
    SELECT x.id FROM users x WHERE x.username = a.actor_id OR x.id = a.actor_id LIMIT 1
);
COMMIT;
