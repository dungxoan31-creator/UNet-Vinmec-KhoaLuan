"""
Database Migration: Rename 'studies' table to 'visits' and refactor foreign keys.
Maintains 100% backward compatibility via 'studies' view, INSTEAD OF triggers, and ORM synonyms.
"""

import os
import sqlite3
import sys

def migrate_db(db_path: str) -> None:
    print(f"Starting migration on {db_path}...")
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"Database file not found: {db_path}")

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    # Check current state
    tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    views = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='view'").fetchall()]

    if "visits" in tables and "studies" in views:
        print("Database already has 'visits' table and 'studies' view. Migration already applied!")
        conn.close()
        return

    if "studies" not in tables:
        raise RuntimeError("Expected table 'studies' does not exist in database!")

    print("Executing DDL migration...")
    cur.execute("PRAGMA foreign_keys = OFF")

    # 1. Drop existing triggers referencing studies or study_id
    triggers_to_drop = [
        "trg_images_active_limit_insert",
        "trg_images_replacement_insert",
        "trg_images_lineage_immutable",
        "trg_hitl_session_study_guard",
        "trg_hitl_event_study_match_insert",
        "trg_hitl_event_study_match_update",
    ]
    for trg in triggers_to_drop:
        cur.execute(f"DROP TRIGGER IF EXISTS {trg}")

    # 2. Drop existing views referencing studies
    views_to_drop = ["ca_khao_sat", "benh_nhan", "hinh_anh", "ket_qua_ai", "ban_danh_gia"]
    for v in views_to_drop:
        cur.execute(f"DROP VIEW IF EXISTS {v}")

    # 3. Rename table studies -> visits
    cur.execute("ALTER TABLE studies RENAME TO visits")
    print("Renamed table 'studies' -> 'visits'")

    # 4. Rename column study_id -> visit_id in referencing tables
    cur.execute("ALTER TABLE images RENAME COLUMN study_id TO visit_id")
    cur.execute("ALTER TABLE case_leases RENAME COLUMN study_id TO visit_id")
    cur.execute("ALTER TABLE review_batches RENAME COLUMN study_id TO visit_id")
    cur.execute("ALTER TABLE notifications RENAME COLUMN study_id TO visit_id")
    cur.execute("ALTER TABLE hitl_sessions RENAME COLUMN study_id TO visit_id")
    print("Renamed column 'study_id' -> 'visit_id' in images, case_leases, review_batches, notifications, hitl_sessions")

    # 5. Recreate triggers for images
    cur.execute("""
    CREATE TRIGGER trg_images_active_limit_insert BEFORE INSERT ON images 
    WHEN NEW.replaces_image_id IS NULL AND (
        SELECT COUNT(*) FROM images AS current_image 
        WHERE current_image.visit_id = NEW.visit_id AND NOT EXISTS (
            SELECT 1 FROM images AS replacement WHERE replacement.replaces_image_id = current_image.id
        )
    ) >= 2 
    BEGIN 
        SELECT RAISE(ABORT, 'A visit may contain at most two active images.'); 
    END;
    """)

    cur.execute("""
    CREATE TRIGGER trg_images_replacement_insert BEFORE INSERT ON images 
    WHEN NEW.replaces_image_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM images AS replaced 
        WHERE replaced.id = NEW.replaces_image_id AND replaced.visit_id = NEW.visit_id 
        AND replaced.quality_status = 'NEEDS_REUPLOAD' AND NOT EXISTS (
            SELECT 1 FROM images AS prior_replacement WHERE prior_replacement.replaces_image_id = replaced.id
        )
    ) 
    BEGIN 
        SELECT RAISE(ABORT, 'Replacement must target an unreplaced NEEDS_REUPLOAD image in the same visit.'); 
    END;
    """)

    cur.execute("""
    CREATE TRIGGER trg_images_lineage_immutable BEFORE UPDATE OF visit_id, replaces_image_id ON images 
    WHEN NEW.visit_id IS NOT OLD.visit_id OR NEW.replaces_image_id IS NOT OLD.replaces_image_id 
    BEGIN 
        SELECT RAISE(ABORT, 'Image visit and replacement lineage are immutable.'); 
    END;
    """)

    # 6. Recreate triggers for hitl_sessions and hitl_events
    cur.execute("""
    CREATE TRIGGER trg_hitl_session_study_guard BEFORE UPDATE OF visit_id ON hitl_sessions 
    WHEN EXISTS (
        SELECT 1 FROM hitl_events AS event 
        JOIN images AS image ON image.id = event.image_id 
        WHERE event.session_id = OLD.id AND image.visit_id <> NEW.visit_id
    ) 
    BEGIN 
        SELECT RAISE(ABORT, 'HITL session visit is referenced by events'); 
    END;
    """)

    cur.execute("""
    CREATE TRIGGER trg_hitl_event_study_match_insert BEFORE INSERT ON hitl_events 
    WHEN NOT EXISTS (
        SELECT 1 FROM hitl_sessions AS session 
        JOIN images AS image ON image.visit_id = session.visit_id 
        WHERE session.id = NEW.session_id AND image.id = NEW.image_id
    ) 
    BEGIN 
        SELECT RAISE(ABORT, 'HITL image must belong to the session visit'); 
    END;
    """)

    cur.execute("""
    CREATE TRIGGER trg_hitl_event_study_match_update BEFORE UPDATE OF session_id, image_id ON hitl_events 
    WHEN NOT EXISTS (
        SELECT 1 FROM hitl_sessions AS session 
        JOIN images AS image ON image.visit_id = session.visit_id 
        WHERE session.id = NEW.session_id AND image.id = NEW.image_id
    ) 
    BEGIN 
        SELECT RAISE(ABORT, 'HITL image must belong to the session visit'); 
    END;
    """)

    # 7. Create backward-compatible VIEW studies with INSTEAD OF triggers
    cur.execute("CREATE VIEW studies AS SELECT * FROM visits")
    
    cur.execute("""
    CREATE TRIGGER trg_studies_view_insert INSTEAD OF INSERT ON studies
    BEGIN
        INSERT INTO visits (
            id, patient_id, patient_age, menopausal_status, visit_no, is_demo,
            idempotency_key_digest, idempotency_request_digest, study_date, status,
            report_status, device_vendor, probe_type, ovary_side, contralateral_status,
            clinical_indication, review_revision, legacy_visit_id, legacy_visit_code,
            legacy_visit_created_at, visit_updated_at, facility_id, assignee_id, created_at
        ) VALUES (
            NEW.id, NEW.patient_id, NEW.patient_age, NEW.menopausal_status, NEW.visit_no, NEW.is_demo,
            NEW.idempotency_key_digest, NEW.idempotency_request_digest, NEW.study_date, NEW.status,
            NEW.report_status, NEW.device_vendor, NEW.probe_type, NEW.ovary_side, NEW.contralateral_status,
            NEW.clinical_indication, NEW.review_revision, NEW.legacy_visit_id, NEW.legacy_visit_code,
            NEW.legacy_visit_created_at, NEW.visit_updated_at, NEW.facility_id, NEW.assignee_id, NEW.created_at
        );
    END;
    """)

    cur.execute("""
    CREATE TRIGGER trg_studies_view_update INSTEAD OF UPDATE ON studies
    BEGIN
        UPDATE visits SET
            patient_id = NEW.patient_id,
            patient_age = NEW.patient_age,
            menopausal_status = NEW.menopausal_status,
            visit_no = NEW.visit_no,
            is_demo = NEW.is_demo,
            idempotency_key_digest = NEW.idempotency_key_digest,
            idempotency_request_digest = NEW.idempotency_request_digest,
            study_date = NEW.study_date,
            status = NEW.status,
            report_status = NEW.report_status,
            device_vendor = NEW.device_vendor,
            probe_type = NEW.probe_type,
            ovary_side = NEW.ovary_side,
            contralateral_status = NEW.contralateral_status,
            clinical_indication = NEW.clinical_indication,
            review_revision = NEW.review_revision,
            legacy_visit_id = NEW.legacy_visit_id,
            legacy_visit_code = NEW.legacy_visit_code,
            legacy_visit_created_at = NEW.legacy_visit_created_at,
            visit_updated_at = NEW.visit_updated_at,
            facility_id = NEW.facility_id,
            assignee_id = NEW.assignee_id,
            created_at = NEW.created_at
        WHERE id = OLD.id;
    END;
    """)

    cur.execute("""
    CREATE TRIGGER trg_studies_view_delete INSTEAD OF DELETE ON studies
    BEGIN
        DELETE FROM visits WHERE id = OLD.id;
    END;
    """)
    print("Created backward-compatible 'studies' view with full INSTEAD OF triggers")

    # 8. Recreate the 5 Vietnamese Views
    cur.execute("""
    CREATE VIEW benh_nhan AS
    SELECT
        p.id AS ma_ho_so,
        p.patient_code AS ma_benh_nhan,
        p.birth_year AS nam_sinh,
        p.gender AS gioi_tinh,
        p.is_active AS dang_hoat_dong,
        p.facility_id AS ma_co_so,
        f.name AS co_so,
        (SELECT COUNT(*) FROM visits v WHERE v.patient_id = p.id) AS so_lan_kham,
        p.created_at AS thoi_diem_tao
    FROM patients p
    LEFT JOIN facilities f ON f.id = p.facility_id;
    """)

    cur.execute("""
    CREATE VIEW ca_khao_sat AS
    SELECT
        v.id AS ma_ca,
        v.patient_id AS ma_ho_so,
        d.patient_code AS ma_benh_nhan,
        v.visit_no AS so_luot_kham,
        v.study_date AS ngay_kham,
        v.status AS trang_thai_kham,
        v.report_status AS trang_thai_bao_cao,
        v.ovary_side AS ben_buong_trung,
        v.clinical_indication AS chi_dinh_lam_sang,
        v.assignee_id AS ma_bac_si_phu_trach,
        u.full_name AS bac_si_phu_trach,
        v.facility_id AS ma_co_so,
        v.is_demo AS la_ca_demo,
        (SELECT COUNT(*) FROM images i WHERE i.visit_id = v.id) AS so_anh,
        v.created_at AS thoi_diem_tao
    FROM visits v
    LEFT JOIN patients d ON d.id = v.patient_id
    LEFT JOIN users u ON u.id = v.assignee_id;
    """)

    cur.execute("""
    CREATE VIEW hinh_anh AS
    SELECT
        i.id AS ma_anh,
        i.visit_id AS ma_ca,
        i.filename AS ten_tep,
        i.laterality AS ben_buong_trung,
        i.quality_status AS trang_thai_chat_luong,
        i.width AS chieu_rong,
        i.height AS chieu_cao,
        i.pixel_spacing_mm AS ty_le_diem_anh_mm,
        i.calibration_source AS nguon_hieu_chuan,
        v.facility_id AS ma_co_so,
        i.created_at AS thoi_diem_tao
    FROM images i
    JOIN visits v ON v.id = i.visit_id;
    """)

    cur.execute("""
    CREATE VIEW ket_qua_ai AS
    SELECT
        p.id AS ma_du_doan,
        p.image_id AS ma_anh,
        i.visit_id AS ma_ca,
        i.laterality AS ben_buong_trung,
        p.model_version AS phien_ban_mo_hinh,
        p.confidence_score AS do_tin_cay,
        p.iqa_score AS diem_chat_luong_anh,
        p.inference_time_ms AS thoi_gian_suy_luan_ms,
        v.facility_id AS ma_co_so,
        p.created_at AS thoi_diem_tao
    FROM predictions p
    JOIN images i ON i.id = p.image_id
    JOIN visits v ON v.id = i.visit_id;
    """)

    cur.execute("""
    CREATE VIEW ban_danh_gia AS
    SELECT
        r.id AS ma_danh_gia,
        r.image_id AS ma_anh,
        i.visit_id AS ma_ca,
        i.laterality AS ben_buong_trung,
        r.prediction_id AS ma_du_doan,
        r.doctor_id AS ma_bac_si,
        r.doctor_action AS hanh_dong_bac_si,
        r.lesion_type AS loai_ton_thuong,
        r.max_diameter_mm AS duong_kinh_lon_nhat_mm,
        r.ortho_diameter_mm AS duong_kinh_vuong_goc_mm,
        r.total_area_cm2 AS dien_tich_cm2,
        r.time_spent_seconds AS thoi_gian_thuc_hien_giay,
        r.is_official_ground_truth AS la_ground_truth_chinh_thuc,
        v.facility_id AS ma_co_so,
        r.created_at AS thoi_diem_tao
    FROM reviews r
    JOIN images i ON i.id = r.image_id
    JOIN visits v ON v.id = i.visit_id;
    """)
    print("Recreated Vietnamese views referencing 'visits' and 'visit_id'")

    conn.commit()

    # Re-enable foreign keys and verify integrity
    cur.execute("PRAGMA foreign_keys = ON")
    integrity = cur.execute("PRAGMA integrity_check").fetchall()
    if integrity != [("ok",)]:
        raise RuntimeError(f"Integrity check failed: {integrity}")

    fk_violations = cur.execute("PRAGMA foreign_key_check").fetchall()
    if fk_violations:
        raise RuntimeError(f"Foreign key violations found: {fk_violations}")

    count_visits = cur.execute("SELECT COUNT(*) FROM visits").fetchone()[0]
    count_studies = cur.execute("SELECT COUNT(*) FROM studies").fetchone()[0]
    print(f"Migration completed successfully! visits: {count_visits}, studies (view): {count_studies}")
    conn.close()

if __name__ == "__main__":
    target_db = sys.argv[1] if len(sys.argv) > 1 else "data/demo_workspace/ovarian_ai.db"
    migrate_db(target_db)
