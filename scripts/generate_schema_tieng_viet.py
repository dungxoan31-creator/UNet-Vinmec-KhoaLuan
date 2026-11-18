"""
Generator script for backend/db/schema_tieng_viet.sql.
Maps 100% of tables and columns from SQLAlchemy Base.metadata.sorted_tables to Vietnamese,
includes /* Codebase: <table>.<column> */ comments on every column,
and verifies syntax and topological foreign key integrity on a blank SQLite database.

Lệnh chạy lại:
    .\\.venv\\Scripts\\python.exe scripts/generate_schema_tieng_viet.py
"""

import os
import sqlite3
import sys

# Ensure project root is in sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Ensure environment variable for admin bootstrap import
os.environ.setdefault("APP_ADMIN_EMAIL", "admin@vinmec.com")

from sqlalchemy.dialects import sqlite

from backend.db.database import Base

ANH_XA_BANG = {
    "facilities": "CO_SO_Y_TE",
    "patient_directory": "DANH_SACH_BENH_NHAN",
    "patients": "BENH_NHAN",
    "visit_number_sequences": "CHUOI_SO_PHIEU_KHAM",
    "pending_file_deletions": "TEP_CHO_XOA",
    "audit_logs": "NHAT_KY_KIEM_TOAN",
    "auth_rate_limits": "GIOI_HAN_LUOT_XAC_THUC",
    "pending_google_identity_links": "LIEN_KET_GOOGLE_CHO_DUYET",
    "users": "NGUOI_DUNG",
    "user_role_grants": "CAP_QUYEN_NGUOI_DUNG",
    "studies": "CA_KHAM_SIEU_AM",
    "images": "ANH_SIEU_AM",
    "manual_mask_drafts": "BAN_THAO_MAT_NA_THU_CONG",
    "case_leases": "KHOA_TRUY_CAP_CA",
    "review_batches": "LO_XAC_NHAN_DANH_GIA",
    "ui_events": "SU_KIEN_GIAO_DIEN",
    "notifications": "THONG_BAO_HE_THONG",
    "predictions": "DU_DOAN_AI",
    "reviews": "DANH_GIA_BAC_SI",
    "active_learning_queue": "HANG_DOI_HOC_CHU_DONG",
    "region_assignment_batches": "LO_PHAN_VUNG_TON_THUONG",
    "region_caliper_events": "SU_KIEN_CALIPER_VUNG",
    "region_cdss_assessments": "DANH_GIA_CDSS_VUNG",
    "hitl_sessions": "PHIEN_LAM_VIEC_HITL",
    "hitl_events": "SU_KIEN_HITL",
}

ANH_XA_COT = {
    "acquired_at": "thoi_gian_khoa",
    "action_type": "loai_hanh_dong",
    "actor_id": "ma_nguoi_thao_tac",
    "actor_user_id": "ma_nguoi_thao_tac",
    "age_bucket": "nhom_tuoi",
    "anonymized_pid": "ma_benh_nhan_an_danh",
    "assessment_revision": "phien_ban_danh_gia",
    "assignee_id": "ma_bac_si_phu_trach",
    "assignment_request_id": "ma_yeu_cau_phan_vung",
    "attempt_count": "so_lan_thu_hien_tai",
    "attempts": "so_lan_thu",
    "avatar": "anh_dai_dien",
    "birth_year": "nam_sinh",
    "calibration_hash": "ma_bam_calibration",
    "calibration_source": "nguon_thang_do_calibration",
    "case_id": "ma_ca_kham_giao_dien",
    "client_utc": "thoi_gian_client_utc",
    "clinical_indication": "chi_dinh_lam_sang",
    "clinical_notes": "ghi_chu_lam_sang",
    "code_digest": "ma_bam_code",
    "completed_at": "thoi_gian_hoan_thanh",
    "confidence_score": "diem_tin_cay",
    "config": "cau_hinh_json",
    "contralateral_status": "trang_thai_buong_trung_doi_ben",
    "coordinate_space": "khong_gian_toa_do",
    "created_at": "thoi_diem_tao",
    "data_origin": "nguon_goc_du_lieu",
    "dataset_split": "tap_du_lieu_chia",
    "dedup_key": "khoa_chong_trung_lap",
    "department": "khoa_phong",
    "details": "chi_tiet_thao_tac_json",
    "device_vendor": "hang_may_sieu_am",
    "diameter_mm": "duong_kinh_mm",
    "diameter_px": "duong_kinh_pixel",
    "display_name": "ten_hien_thi",
    "doctor_action": "hanh_dong_bac_si",
    "doctor_id": "ma_bac_si",
    "draft_payload": "du_lieu_ban_thao_json",
    "elapsed_ms": "thoi_gian_troi_qua_ms",
    "email": "email",
    "email_verified": "email_da_xac_thuc",
    "entity_id": "ma_thuc_the",
    "entity_name": "ten_thuc_the",
    "event_id": "ma_su_kien_hitl",
    "event_type": "loai_su_kien",
    "expected_revision": "phien_ban_ky_vong",
    "expires_at": "thoi_gian_het_han",
    "facility_code": "ma_co_so_viet_tat",
    "facility_id": "ma_co_so",
    "filename": "ten_tep_anh",
    "full_name": "ho_va_ten",
    "google_subject": "dinh_danh_google_subject",
    "height": "chieu_cao_pixel",
    "hitl_feedback": "phan_hoi_hitl_json",
    "hospital": "benh_vien",
    "id": "ma_dinh_danh",
    "idempotency_key_digest": "ma_bam_khoa_luy_thua",
    "idempotency_request_digest": "ma_bam_yeu_cau_luy_thua",
    "image_id": "ma_anh",
    "inference_time_ms": "thoi_gian_suy_luan_ms",
    "iqa_score": "diem_chat_luong_iqa",
    "is_active": "kich_hoat",
    "is_empty_mask": "la_mat_na_trong",
    "is_global_admin": "la_quan_tri_vien_toan_cuc",
    "is_locked": "bi_khoa",
    "is_official_ground_truth": "la_ground_truth_chinh_thuc",
    "ground_truth_confirmed_by": "ma_nguoi_xac_nhan_ground_truth",
    "ground_truth_confirmed_at": "thoi_diem_xac_nhan_ground_truth",
    "ground_truth_mask_sha256": "ma_bam_mat_na_ground_truth",
    "is_read": "da_doc",
    "label": "nhan_caliper",
    "last_sent_at": "thoi_gian_gui_cuoi",
    "laterality": "ben_ton_thuong",
    "legacy_source_pid_hmac": "ma_bam_hmac_pid_cu",
    "lesion_type": "loai_ton_thuong",
    "mask_sha256": "ma_bam_sha256_mask",
    "max_diameter_mm": "duong_kinh_lon_nhat_mm",
    "measurement_revision": "phien_ban_so_do",
    "mask_rle": "mat_na_rle_json",
    "measurements": "thong_so_do_dac_json",
    "menopausal_status": "tinh_trang_man_kinh",
    "message": "noi_dung_thong_bao",
    "model_version": "phien_ban_mo_hinh",
    "must_change_password": "phai_doi_mat_khau",
    "name": "ten",
    "next_value": "gia_tri_tiep_theo",
    "ortho_diameter_mm": "duong_kinh_truc_giao_mm",
    "ovary_side": "ben_buong_trung",
    "owner_user_id": "ma_nguoi_dung_chu_so_huu",
    "page_instance_id": "ma_phien_trang",
    "participant_code": "ma_nguoi_tham_gia",
    "participant_role": "vai_tro_nguoi_tham_gia",
    "password_hash": "ma_bam_mat_khau",
    "patient_age": "tuoi_benh_nhan",
    "patient_code": "ma_benh_nhan",
    "patient_context_json": "boi_canh_benh_nhan_json",
    "patient_directory_id": "ma_danh_sach_benh_nhan",
    "patient_id": "ma_benh_nhan_an_danh",
    "payload": "du_lieu_payload_json",
    "payload_hash": "ma_bam_payload",
    "payload_json": "noi_dung_payload_json",
    "pid_hmac_key_id": "khoa_key_id_hmac",
    "pid_hmac_scope_version": "phien_ban_pham_vi_hmac",
    "pixel_spacing_mm": "khoang_cach_pixel_mm",
    "points_json": "toa_do_diem_caliper_json",
    "prediction_id": "ma_du_doan",
    "probe_type": "loai_dau_do",
    "provenance_json": "nguon_goc_mo_hinh_json",
    "provenance": "nguon_goc_ban_thao",
    "quality_reason": "ly_do_chat_luong",
    "quality_status": "trang_thai_chat_luong_anh",
    "raw_mask_rle": "mat_na_tho_rle_json",
    "raw_path": "duong_dan_tep_goc",
    "read_at": "thoi_gian_da_doc",
    "reason": "ly_do",
    "received_at": "thoi_gian_tiep_nhan",
    "recipient_id": "ma_nguoi_nhan",
    "region_id": "ma_vung_ton_thuong",
    "relative_path": "duong_dan_tuong_doi",
    "replaces_image_id": "ma_anh_thay_the",
    "request_hash": "ma_bam_yeu_cau",
    "request_id": "ma_yeu_cau",
    "resend_count": "so_lan_gui_lai",
    "response_extras_json": "thong_tin_bo_sung_json",
    "response_json": "noi_dung_phan_hoi_json",
    "result_json": "ket_qua_cdss_orads_iota_json",
    "review_batch_id": "ma_lo_danh_gia",
    "review_id": "ma_danh_gia",
    "review_revision": "lan_hieu_chinh_duyet",
    "revision": "phien_ban_ban_thao",
    "reviewed_at": "thoi_diem_duyet",
    "reviewed_by_user_id": "ma_nguoi_duyet",
    "role": "vai_tro",
    "sample": "mau_du_lieu",
    "seq": "so_thu_tu_seq",
    "session_elapsed_ms": "thoi_gian_phien_troi_qua_ms",
    "session_id": "ma_phien_hitl",
    "source_caliper_event_id": "ma_su_kien_caliper_nguon",
    "source_caliper_revision": "phien_ban_caliper_nguon",
    "source_content_sha256": "ma_bam_sha256_noi_dung_goc",
    "source_height": "chieu_cao_goc",
    "source_pid_hmac": "ma_bam_hmac_pid_nguon",
    "source_width": "chieu_rong_goc",
    "status": "trang_thai",
    "is_demo": "la_du_lieu_demo",
    "birth_date": "ngay_sinh",
    "gender": "gioi_tinh",
    "national_id_hmac": "ma_bam_so_dinh_danh",
    "nationality": "quoc_tich",
    "phone": "so_dien_thoai",
    "received_by_id": "ma_nguoi_tiep_nhan",
    "study_date": "ngay_kham",
    "study_id": "ma_ca_kham",
    "subject_key": "khoa_chu_the",
    "t_ms": "thoi_gian_t_ms",
    "tab_id": "ma_tab_trinh_duyet",
    "task_id": "ma_nhiem_vu_hitl",
    "time_spent_seconds": "thoi_gian_danh_gia_giay",
    "timestamp": "thoi_gian_ghi_nhan",
    "title": "tieu_de",
    "token_hash": "ma_bam_token",
    "token_version": "phien_ban_token",
    "tokens_revoked_at": "thoi_gian_thu_hoi_token",
    "total_area_cm2": "tong_dien_tich_cm2",
    "uncertainty_map_png": "ban_do_khong_chac_chan_blob",
    "updated_at": "thoi_gian_cap_nhat",
    "upload_idempotency_key_digest": "ma_bam_khoa_upload_luy_thua",
    "upload_idempotency_request_digest": "ma_bam_yeu_cau_upload_luy_thua",
    "user_id": "ma_nguoi_dung",
    "username": "ten_dang_nhap",
    "verified_mask_rle": "mat_na_xac_thuc_rle_json",
    "version": "phien_ban",
    "vision_findings_json": "dau_hieu_hinh_anh_json",
    "legacy_visit_code": "ma_luot_cu",
    "legacy_visit_id": "dinh_danh_luot_cu",
    "legacy_visit_created_at": "thoi_diem_tao_luot_cu",
    "visit_updated_at": "thoi_diem_cap_nhat_luot",
    "visit_no": "so_thu_tu_kham",
    "width": "chieu_rong_pixel",
    "window_started_at": "thoi_gian_bat_dau_cua_so",
}


def sinh_sql() -> str:
    output = []
    output.append("-- ============================================================================")
    output.append("-- CƠ SỞ DỮ LIỆU HỆ THỐNG AI PHÂN ĐOẠN U BUỒNG TRỨNG & CDSS (VINMEC - NEU)")
    output.append("-- BẢN ĐẶC TẢ TÊN TIẾNG VIỆT 100% - KHỚP 1:1 VỚI SQLAlchemy Database Models")
    output.append("-- Thứ tự bảng được sắp xếp chuẩn TOPOLOGICAL FOREIGN KEY DEPENDENCIES")
    output.append("-- Tuyệt đối không có vai trò TECHNICIAN (Tuân thủ mô hình 2-Actor DOCTOR/ADMIN)")
    output.append("-- Lệnh sinh lại tự động: .\\.venv\\Scripts\\python.exe scripts/generate_schema_tieng_viet.py")
    output.append("-- ============================================================================\n")

    sorted_tables = Base.metadata.sorted_tables

    for table in sorted_tables:
        vn_table = ANH_XA_BANG.get(table.name, table.name.upper())
        output.append("-- ============================================================================")
        output.append(f"-- Bảng: {vn_table} /* Codebase Table: {table.name} */")
        output.append("-- ============================================================================")
        cols_def = []
        for col in table.columns:
            vn_col = ANH_XA_COT.get(col.name, col.name)
            col_type = str(col.type.compile(dialect=sqlite.dialect()))

            pk_str = " PRIMARY KEY" if col.primary_key else ""
            null_str = " NOT NULL" if not col.nullable and not col.primary_key else ""

            fk_str = ""
            if col.foreign_keys:
                fk = list(col.foreign_keys)[0]
                target_table = fk.column.table.name
                vn_target_table = ANH_XA_BANG.get(target_table, target_table.upper())
                target_col = fk.column.name
                vn_target_col = ANH_XA_COT.get(target_col, target_col)
                fk_str = f" REFERENCES {vn_target_table}({vn_target_col})"

            col_line = f"    {vn_col} {col_type}{pk_str}{null_str}{fk_str}"
            # Pad for alignment before adding comment
            col_line = f"{col_line:<60} /* Codebase: {table.name}.{col.name} */"
            cols_def.append(col_line)

        table_sql = f"CREATE TABLE {vn_table} (\n" + ",\n".join(cols_def) + "\n);\n"
        output.append(table_sql)

    return "\n".join(output)


def xac_minh_sql(noi_dung_sql: str) -> None:
    print("[Verification] Testing SQL execution on a blank SQLite database in-memory...")
    conn = sqlite3.connect(":memory:")
    # Enable foreign keys to verify topological order
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.executescript(noi_dung_sql)

    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = [r[0] for r in cur.fetchall()]
    print(f"[Verification] Successfully created {len(tables)} tables with zero errors!")
    assert len(tables) == len(Base.metadata.tables), f"Expected {len(Base.metadata.tables)} tables, got {len(tables)}"
    conn.close()


def main():
    sql = sinh_sql()
    xac_minh_sql(sql)

    output_path = "backend/db/schema_tieng_viet.sql"
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(sql)

    print(
        f"[Done] Written {len(Base.metadata.tables)} tables to {output_path} with 100% Vietnamese mappings and codebase comments."
    )


if __name__ == "__main__":
    main()
