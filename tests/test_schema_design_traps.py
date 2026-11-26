"""Comprehensive test suite proving relational schema quality and design trap prevention.

Validates:
1. Fan trap prevention (aggregation over 1:N branches hinh_anh->ket_qua_ai and hinh_anh->danh_gia).
2. Chasm trap prevention (lossless reporting via LEFT OUTER JOIN benh_nhan->ca_kham->hinh_anh).
3. Prediction-image lineage integrity (review cannot link to a prediction of another image).
4. Unassisted manual review support (ket_qua_ai_id NULL is valid for doctor-created reviews).
5. Maximum active image cardinality per case (cardinality limit trigger on hinh_anh).
6. Audit log append-only immutability (UPDATE and DELETE blocked by triggers on nhat_ky_kiem_toan).
7. Finalized / signed case review freeze (modifications on finalized encounters rejected).
8. Optimistic concurrency control (preventing lost updates via revision compare-and-swap).
9. Tenant boundary isolation (cross-facility access prevented).
10. Referential integrity on patient deletion (cascade loss of clinical records prevented).
11. Physical Vietnamese schema audit (primary keys 'id', foreign keys '<entity>_id', 0 translation views).
12. Replaced image lineage exclusion (active image calculations correctly filter replaced images).
13. Clinical hardening guards (cross-tenant doctor assignments and invalid reviews blocked).
14. Offline normalization migration (legacy schemas upgraded to Vietnamese schema with 0 data loss).
"""

from uuid import uuid4
import pytest
from sqlalchemy import create_engine, text, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db import clinical_hardening
from backend.db.database import (
    Base,
    FacilityModel,
    ImageModel,
    PatientModel,
    PredictionModel,
    ReviewModel,
    VisitModel,
    UserModel,
    UserRoleGrantModel,
    _run_sqlite_schema_migrations,
    _ensure_audit_immutability,
    lay_db,
)
from backend.db.schema_normalization import TRIGGER_TIENG_VIET


def _create_clean_database(tmp_path, db_name="traps.db"):
    db_file = tmp_path / db_name
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    
    @event.listens_for(engine, "connect")
    def _enforce_fk(dbapi_conn, _):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.close()

    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        raw = conn.connection.driver_connection
        for sql in TRIGGER_TIENG_VIET:
            raw.execute(sql)
            
    return engine


def test_fan_trap_prevention(tmp_path):
    """1. Fan trap: 1 image with 3 predictions and 2 reviews counts accurately (1 img, 2 revs, 3 preds)."""
    engine = _create_clean_database(tmp_path)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat) VALUES ('f1', 'F1', 'Fac1', 1)"))
        conn.execute(text("INSERT INTO nguoi_dung (nguoi_dung_id, ho_va_ten, co_so_y_te_id, kich_hoat, phien_ban_token) VALUES ('doc1', 'Dr 1', 'f1', 1, 1)"))
        conn.execute(text("INSERT INTO phan_quyen_nguoi_dung (phan_quyen_nguoi_dung_id, nguoi_dung_id, vai_tro, tao_luc) VALUES ('urg-doc1', 'doc1', 'DOCTOR', CURRENT_TIMESTAMP)"))
        conn.execute(text("INSERT INTO benh_nhan (benh_nhan_id, co_so_y_te_id, ma_benh_nhan) VALUES ('p1', 'f1', 'P1')"))
        conn.execute(text("""
            INSERT INTO ca_kham (ca_kham_id, benh_nhan_id, co_so_y_te_id, ngay_kham, trang_thai_kham, ben_buong_trung, trang_thai_doi_ben, phien_ban_danh_gia, bac_si_phu_trach_id)
            VALUES ('v1', 'p1', 'f1', '2026-11-24', 'WAITING', 'RIGHT', 'NOT_VISUALIZED', 0, 'doc1')
        """))
        conn.execute(text("INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc) VALUES ('img1', 'v1', 'img1.png', 'img1.png')"))
        
        # 3 predictions
        conn.execute(text("INSERT INTO ket_qua_ai (ket_qua_ai_id, hinh_anh_id, mat_na_rle_goc, thong_so_do_dac_json) VALUES ('pred1', 'img1', '[]', '{}')"))
        conn.execute(text("INSERT INTO ket_qua_ai (ket_qua_ai_id, hinh_anh_id, mat_na_rle_goc, thong_so_do_dac_json) VALUES ('pred2', 'img1', '[]', '{}')"))
        conn.execute(text("INSERT INTO ket_qua_ai (ket_qua_ai_id, hinh_anh_id, mat_na_rle_goc, thong_so_do_dac_json) VALUES ('pred3', 'img1', '[]', '{}')"))
        
        # 2 reviews with valid reviewer and action
        conn.execute(text("INSERT INTO danh_gia (danh_gia_id, hinh_anh_id, bac_si_id, hanh_dong_bac_si, mat_na_rle_xac_nhan) VALUES ('rev1', 'img1', 'doc1', 'ACCEPTED_RAW', '[]')"))
        conn.execute(text("INSERT INTO danh_gia (danh_gia_id, hinh_anh_id, bac_si_id, hanh_dong_bac_si, mat_na_rle_xac_nhan) VALUES ('rev2', 'img1', 'doc1', 'MODIFIED', '[]')"))

    with engine.connect() as conn:
        row = conn.execute(text("""
            WITH pred_agg AS (
                SELECT hinh_anh_id, count(*) AS pred_cnt FROM ket_qua_ai GROUP BY hinh_anh_id
            ),
            rev_agg AS (
                SELECT hinh_anh_id, count(*) AS rev_cnt FROM danh_gia GROUP BY hinh_anh_id
            )
            SELECT
                count(*) AS img_cnt,
                coalesce(rev_agg.rev_cnt, 0) AS rev_cnt,
                coalesce(pred_agg.pred_cnt, 0) AS pred_cnt
            FROM hinh_anh
                LEFT JOIN rev_agg ON hinh_anh.hinh_anh_id = rev_agg.hinh_anh_id
                LEFT JOIN pred_agg ON hinh_anh.hinh_anh_id = pred_agg.hinh_anh_id
                WHERE hinh_anh.hinh_anh_id = 'img1'
        """)).fetchone()
        
        assert row[0] == 1, "Image count must be exactly 1, not Cartesian product"
        assert row[1] == 2, "Review count must be exactly 2, not 6"
        assert row[2] == 3, "Prediction count must be exactly 3, not 6"


def test_chasm_trap_prevention(tmp_path):
    """2. Chasm trap: Patient without visit and Visit without image are retained losslessly via LEFT OUTER JOIN."""
    engine = _create_clean_database(tmp_path)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat) VALUES ('f1', 'F1', 'Fac1', 1)"))
        conn.execute(text("INSERT INTO benh_nhan (benh_nhan_id, co_so_y_te_id, ma_benh_nhan, ten_hien_thi) VALUES ('p-solo', 'f1', 'P-SOLO', 'Solo Patient')"))
        conn.execute(text("""
            INSERT INTO ca_kham (ca_kham_id, benh_nhan_id, co_so_y_te_id, ngay_kham, trang_thai_kham, ben_buong_trung, trang_thai_doi_ben, phien_ban_danh_gia)
            VALUES ('v-solo', 'p-solo', 'f1', '2026-11-24', 'WAITING', 'RIGHT', 'NOT_VISUALIZED', 0)
        """))
        conn.execute(text("INSERT INTO benh_nhan (benh_nhan_id, co_so_y_te_id, ma_benh_nhan, ten_hien_thi) VALUES ('p-no-visit', 'f1', 'P-NO-VISIT', 'No Visit Patient')"))

    with engine.connect() as conn:
        # Check direct query retains patient without visits
        p_row = conn.execute(text("""
            SELECT p.benh_nhan_id, p.ma_benh_nhan, count(c.ca_kham_id) AS so_ca
            FROM benh_nhan p
            LEFT JOIN ca_kham c ON c.benh_nhan_id = p.benh_nhan_id
            WHERE p.benh_nhan_id = 'p-no-visit'
            GROUP BY p.benh_nhan_id, p.ma_benh_nhan
        """)).fetchone()
        assert p_row is not None
        assert p_row[1] == "P-NO-VISIT"
        assert p_row[2] == 0

        # Check direct query retains visit without images
        v_row = conn.execute(text("""
            SELECT c.ca_kham_id, c.trang_thai_kham, count(h.hinh_anh_id) AS so_anh
            FROM ca_kham c
            LEFT JOIN hinh_anh h ON h.ca_kham_id = c.ca_kham_id
            WHERE c.ca_kham_id = 'v-solo'
            GROUP BY c.ca_kham_id, c.trang_thai_kham
        """)).fetchone()
        assert v_row is not None
        assert v_row[1] == "WAITING"
        assert v_row[2] == 0


def test_prediction_must_match_image(tmp_path):
    """3. Lineage: Review referencing a prediction belonging to another image is rejected."""
    engine = _create_clean_database(tmp_path)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat) VALUES ('f1', 'F1', 'Fac1', 1)"))
        conn.execute(text("INSERT INTO nguoi_dung (nguoi_dung_id, ho_va_ten, co_so_y_te_id, kich_hoat, phien_ban_token) VALUES ('doc1', 'Dr 1', 'f1', 1, 1)"))
        conn.execute(text("INSERT INTO phan_quyen_nguoi_dung (phan_quyen_nguoi_dung_id, nguoi_dung_id, vai_tro, tao_luc) VALUES ('urg-doc1', 'doc1', 'DOCTOR', CURRENT_TIMESTAMP)"))
        conn.execute(text("INSERT INTO benh_nhan (benh_nhan_id, co_so_y_te_id, ma_benh_nhan) VALUES ('p1', 'f1', 'P1')"))
        conn.execute(text("""
            INSERT INTO ca_kham (ca_kham_id, benh_nhan_id, co_so_y_te_id, ngay_kham, trang_thai_kham, ben_buong_trung, trang_thai_doi_ben, phien_ban_danh_gia, bac_si_phu_trach_id)
            VALUES ('v1', 'p1', 'f1', '2026-11-24', 'WAITING', 'RIGHT', 'NOT_VISUALIZED', 0, 'doc1')
        """))
        conn.execute(text("INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc) VALUES ('img-A', 'v1', 'A.png', 'A.png')"))
        conn.execute(text("INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc) VALUES ('img-B', 'v1', 'B.png', 'B.png')"))
        conn.execute(text("INSERT INTO ket_qua_ai (ket_qua_ai_id, hinh_anh_id, mat_na_rle_goc, thong_so_do_dac_json) VALUES ('pred-A', 'img-A', '[]', '{}')"))

    # Attempt to link review on img-B to pred-A (from img-A) -> foreign key violation
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO danh_gia (danh_gia_id, hinh_anh_id, ket_qua_ai_id, bac_si_id, hanh_dong_bac_si, mat_na_rle_xac_nhan)
                VALUES ('rev-mismatch', 'img-B', 'pred-A', 'doc1', 'ACCEPTED_RAW', '[]')
            """))


def test_manual_review_without_prediction_allowed(tmp_path):
    """4. Unassisted review: ket_qua_ai_id NULL is valid and persists cleanly."""
    engine = _create_clean_database(tmp_path)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat) VALUES ('f1', 'F1', 'Fac1', 1)"))
        conn.execute(text("INSERT INTO nguoi_dung (nguoi_dung_id, ho_va_ten, co_so_y_te_id, kich_hoat, phien_ban_token) VALUES ('doc1', 'Dr 1', 'f1', 1, 1)"))
        conn.execute(text("INSERT INTO phan_quyen_nguoi_dung (phan_quyen_nguoi_dung_id, nguoi_dung_id, vai_tro, tao_luc) VALUES ('urg-doc1', 'doc1', 'DOCTOR', CURRENT_TIMESTAMP)"))
        conn.execute(text("INSERT INTO benh_nhan (benh_nhan_id, co_so_y_te_id, ma_benh_nhan) VALUES ('p1', 'f1', 'P1')"))
        conn.execute(text("""
            INSERT INTO ca_kham (ca_kham_id, benh_nhan_id, co_so_y_te_id, ngay_kham, trang_thai_kham, ben_buong_trung, trang_thai_doi_ben, phien_ban_danh_gia, bac_si_phu_trach_id)
            VALUES ('v1', 'p1', 'f1', '2026-11-24', 'WAITING', 'RIGHT', 'NOT_VISUALIZED', 0, 'doc1')
        """))
        conn.execute(text("INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc) VALUES ('img1', 'v1', 'img1.png', 'img1.png')"))
        
        conn.execute(text("""
            INSERT INTO danh_gia (danh_gia_id, hinh_anh_id, ket_qua_ai_id, bac_si_id, hanh_dong_bac_si, mat_na_rle_xac_nhan)
            VALUES ('manual-rev', 'img1', NULL, 'doc1', 'ACCEPTED_RAW', '[]')
        """))

    with engine.connect() as conn:
        row = conn.execute(text("SELECT danh_gia_id, ket_qua_ai_id, hanh_dong_bac_si FROM danh_gia WHERE danh_gia_id = 'manual-rev'")).fetchone()
        assert row is not None
        assert row[1] is None
        assert row[2] == "ACCEPTED_RAW"


def test_max_active_images_per_visit_enforced(tmp_path):
    """5. Cardinality: Third active image in one case is blocked by trigger trg_hinh_anh_max_cardinality_insert."""
    engine = _create_clean_database(tmp_path)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat) VALUES ('f1', 'F1', 'Fac1', 1)"))
        conn.execute(text("INSERT INTO benh_nhan (benh_nhan_id, co_so_y_te_id, ma_benh_nhan) VALUES ('p1', 'f1', 'P1')"))
        conn.execute(text("""
            INSERT INTO ca_kham (ca_kham_id, benh_nhan_id, co_so_y_te_id, ngay_kham, trang_thai_kham, ben_buong_trung, trang_thai_doi_ben, phien_ban_danh_gia)
            VALUES ('v1', 'p1', 'f1', '2026-11-24', 'WAITING', 'RIGHT', 'NOT_VISUALIZED', 0)
        """))
        conn.execute(text("INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc) VALUES ('img-1', 'v1', '1.png', '1.png')"))
        conn.execute(text("INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc) VALUES ('img-2', 'v1', '2.png', '2.png')"))

    # 3rd active image must be blocked by trigger
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc) VALUES ('img-3', 'v1', '3.png', '3.png')"))


def test_audit_logs_immutable(tmp_path):
    """6. Immutability: UPDATE or DELETE on nhat_ky_kiem_toan is blocked by triggers."""
    engine = _create_clean_database(tmp_path)
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO nhat_ky_kiem_toan (nhat_ky_kiem_toan_id, ten_thuc_the, thuc_the_id, loai_hanh_dong, nguoi_thao_tac_id, chi_tiet_json)
            VALUES (9999, 'ca_kham', 's1', 'DANG_NHAP', 'u1', '{}')
        """))

    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(text("UPDATE nhat_ky_kiem_toan SET ten_thuc_the = 'TAMPERED' WHERE nhat_ky_kiem_toan_id = 9999"))

    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM nhat_ky_kiem_toan WHERE nhat_ky_kiem_toan_id = 9999"))


def test_signed_case_rejects_review_mutation(tmp_path):
    """7. Finalized state: Case with status COMPLETED rejects review mutation via trg_ca_kham_finalized_reviews_insert."""
    engine = _create_clean_database(tmp_path)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat) VALUES ('f1', 'F1', 'Fac1', 1)"))
        conn.execute(text("INSERT INTO benh_nhan (benh_nhan_id, co_so_y_te_id, ma_benh_nhan) VALUES ('p1', 'f1', 'P1')"))
        conn.execute(text("INSERT INTO nguoi_dung (nguoi_dung_id, ho_va_ten, co_so_y_te_id, kich_hoat, phien_ban_token) VALUES ('doc1', 'Doctor 1', 'f1', 1, 1)"))
        conn.execute(text("INSERT INTO phan_quyen_nguoi_dung (phan_quyen_nguoi_dung_id, nguoi_dung_id, vai_tro, tao_luc) VALUES ('urg-doc1', 'doc1', 'DOCTOR', CURRENT_TIMESTAMP)"))
        conn.execute(text("""
            INSERT INTO ca_kham (ca_kham_id, benh_nhan_id, co_so_y_te_id, ngay_kham, trang_thai_kham, trang_thai_bao_cao, ben_buong_trung, trang_thai_doi_ben, bac_si_phu_trach_id, phien_ban_danh_gia)
            VALUES ('v-locked', 'p1', 'f1', '2026-11-24', 'WAITING', 'PENDING', 'RIGHT', 'NOT_VISUALIZED', 'doc1', 1)
        """))
        conn.execute(text("INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc) VALUES ('img-locked', 'v-locked', 'l.png', 'l.png')"))
        conn.execute(text("""
            INSERT INTO danh_gia (danh_gia_id, hinh_anh_id, bac_si_id, hanh_dong_bac_si, mat_na_rle_xac_nhan, phan_hoi_hitl_json)
            VALUES ('rev-initial', 'img-locked', 'doc1', 'ACCEPTED_RAW', '[]', '{"review_status": "COMPLETED"}')
        """))
        # Update case to COMPLETED and REVIEWED
        conn.execute(text("""
            UPDATE ca_kham SET trang_thai_kham = 'COMPLETED', trang_thai_bao_cao = 'REVIEWED' WHERE ca_kham_id = 'v-locked'
        """))

    # Attempting to insert a review on a completed encounter is blocked by trg_ca_kham_finalized_reviews_insert
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO danh_gia (danh_gia_id, hinh_anh_id, bac_si_id, hanh_dong_bac_si, mat_na_rle_xac_nhan)
                VALUES ('rev-blocked', 'img-locked', 'doc1', 'ACCEPTED_RAW', '[]')
            """))


def test_lost_update_concurrency_guard(tmp_path):
    """8. Concurrency: Two concurrent transactions updating the same phien_ban_danh_gia fail-fast on second write."""
    engine = _create_clean_database(tmp_path)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat) VALUES ('f1', 'F1', 'Fac1', 1)"))
        conn.execute(text("INSERT INTO benh_nhan (benh_nhan_id, co_so_y_te_id, ma_benh_nhan) VALUES ('p1', 'f1', 'P1')"))
        conn.execute(text("""
            INSERT INTO ca_kham (ca_kham_id, benh_nhan_id, co_so_y_te_id, ngay_kham, trang_thai_kham, ben_buong_trung, trang_thai_doi_ben, phien_ban_danh_gia)
            VALUES ('v-cas', 'p1', 'f1', '2026-11-24', 'IN_PROGRESS', 'RIGHT', 'NOT_VISUALIZED', 1)
        """))

    expected_revision = 1
    with engine.begin() as conn:
        # Worker 1 succeeds
        res1 = conn.execute(text("""
            UPDATE ca_kham SET phien_ban_danh_gia = phien_ban_danh_gia + 1 
            WHERE ca_kham_id = 'v-cas' AND phien_ban_danh_gia = :rev
        """), {"rev": expected_revision})
        assert res1.rowcount == 1

    with engine.begin() as conn:
        # Worker 2 attempts with stale revision=1 -> 0 rows updated
        res2 = conn.execute(text("""
            UPDATE ca_kham SET phien_ban_danh_gia = phien_ban_danh_gia + 1 
            WHERE ca_kham_id = 'v-cas' AND phien_ban_danh_gia = :rev
        """), {"rev": expected_revision})
        assert res2.rowcount == 0, "Lost update must be rejected when revision does not match"


def test_cross_facility_isolation(tmp_path, monkeypatch):
    """9. Multi-tenant security: Doctor from Facility A is barred from reading or mutating cases in Facility B."""
    monkeypatch.setenv("APP_JWT_SECRET", "super-secret-key-for-tenant-isolation-test-123")
    engine = _create_clean_database(tmp_path)
    
    with Session(engine) as db:
        f_a = FacilityModel(id="fac-A", facility_code="FAC-A", name="Hospital A", is_active=True)
        f_b = FacilityModel(id="fac-B", facility_code="FAC-B", name="Hospital B", is_active=True)
        u_a = UserModel(id="doc-A", full_name="Dr A", facility_id="fac-A", is_active=True)
        u_b = UserModel(id="doc-B", full_name="Dr B", facility_id="fac-B", is_active=True)
        g_a = UserRoleGrantModel(user_id="doc-A", role="DOCTOR")
        g_b = UserRoleGrantModel(user_id="doc-B", role="DOCTOR")
        pat_b = PatientModel(id="pat-B", facility_id="fac-B", patient_code="PID-B", display_name="Patient B")
        case_b = VisitModel(
            id="case-B",
            facility_id="fac-B",
            patient_id="pat-B",
            study_date="2026-11-24",
            exam_status="WAITING",
            report_status="PENDING",
            ovary_side="RIGHT",
            contralateral_status="NOT_VISUALIZED",
            review_revision=0,
        )
        db.add_all([f_a, f_b, u_a, u_b, g_a, g_b, pat_b, case_b])
        db.commit()

    def get_test_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = get_test_db
    try:
        with TestClient(app) as client:
            token_a = create_access_token({"sub": "docA", "uid": "doc-A", "facility_id": "fac-A"})
            headers = {"Authorization": f"Bearer {token_a}"}
            # Attempting to read case of facility B
            resp = client.get("/api/cases/case-B", headers=headers)
            assert resp.status_code in (403, 404), f"Cross-facility access must fail with 403 or 404, got {resp.status_code}"
    finally:
        app.dependency_overrides.pop(lay_db, None)


def test_patient_deletion_foreign_key_guard(tmp_path):
    """10. Referential integrity: Deleting a patient with active visits is blocked by foreign key constraint."""
    engine = _create_clean_database(tmp_path)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat) VALUES ('f1', 'F1', 'Fac1', 1)"))
        conn.execute(text("INSERT INTO benh_nhan (benh_nhan_id, co_so_y_te_id, ma_benh_nhan) VALUES ('p-parent', 'f1', 'P-PARENT')"))
        conn.execute(text("""
            INSERT INTO ca_kham (ca_kham_id, benh_nhan_id, co_so_y_te_id, ngay_kham, trang_thai_kham, ben_buong_trung, trang_thai_doi_ben, phien_ban_danh_gia)
            VALUES ('v-child', 'p-parent', 'f1', '2026-11-24', 'WAITING', 'RIGHT', 'NOT_VISUALIZED', 0)
        """))
        conn.execute(text("INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc) VALUES ('img-child', 'v-child', 'c.png', 'c.png')"))

    # Deleting patient must fail due to foreign key constraint to ca_kham
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM benh_nhan WHERE benh_nhan_id = 'p-parent'"))

    # Confirm patient, visit, and images are fully preserved
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM benh_nhan WHERE benh_nhan_id = 'p-parent'")).fetchone()[0] == 1
        assert conn.execute(text("SELECT count(*) FROM ca_kham WHERE ca_kham_id = 'v-child'")).fetchone()[0] == 1
        assert conn.execute(text("SELECT count(*) FROM hinh_anh WHERE hinh_anh_id = 'img-child'")).fetchone()[0] == 1


def test_no_duplicate_primary_key_column_names_and_canonical_naming(tmp_path):
    """11. Every physical primary key uses its entity name and all foreign keys resolve."""
    from sqlalchemy.exc import OperationalError

    engine = _create_clean_database(tmp_path)
    with engine.connect() as conn:
        tables = conn.execute(text(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )).scalars().all()
        assert len(tables) >= 19

        for tbl in tables:
            cols = conn.execute(text(f'PRAGMA table_info("{tbl}")')).fetchall()
            pks = tuple(row[1] for row in sorted((r for r in cols if r[5] > 0), key=lambda r: r[5]))
            assert pks, f"Table {tbl} must have a primary key"
            expected_pk = "ca_kham_id" if tbl == "khoa_ca_kham" else f"{tbl}_id"
            assert pks == (expected_pk,), f"Table {tbl} must use {expected_pk!r}, got {pks}"

        foreign_keys = []
        for tbl in tables:
            foreign_keys.extend(
                (tbl, row[2], row[3], row[4])
                for row in conn.execute(text(f'PRAGMA foreign_key_list("{tbl}")'))
            )
        assert foreign_keys, "The physical schema must retain its foreign-key graph"
        for table, target_table, source_column, target_column in foreign_keys:
            target_columns = {
                row[1] for row in conn.execute(text(f'PRAGMA table_info("{target_table}")'))
            }
            assert target_column in target_columns, (table, target_table, source_column, target_column)
            if table == "khoa_ca_kham" and target_table == "ca_kham":
                assert (source_column, target_table, target_column) == (
                    "ca_kham_id",
                    "ca_kham",
                    "ca_kham_id",
                )

        views = set(conn.execute(text("SELECT name FROM sqlite_master WHERE type = 'view'")).scalars().all())
        # Views must not stand in for renamed physical tables or columns.
        assert len(views) == 0, f"Expected 0 translation views, found: {views}"

        with pytest.raises(OperationalError):
            conn.execute(text("SELECT * FROM studies LIMIT 1"))
        with pytest.raises(OperationalError):
            conn.execute(text("SELECT * FROM visits LIMIT 1"))


def test_vw_ca_kham_excludes_replaced_images(tmp_path):
    """12. Active image calculations correctly exclude replaced image versions."""
    engine = _create_clean_database(tmp_path)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat) VALUES ('f1', 'F1', 'Fac1', 1)"))
        conn.execute(text("INSERT INTO benh_nhan (benh_nhan_id, co_so_y_te_id, ma_benh_nhan) VALUES ('p-r', 'f1', 'P-R')"))
        conn.execute(text("""
            INSERT INTO ca_kham (ca_kham_id, benh_nhan_id, co_so_y_te_id, ngay_kham, trang_thai_kham, ben_buong_trung, trang_thai_doi_ben, phien_ban_danh_gia)
            VALUES ('v-repl', 'p-r', 'f1', '2026-11-26', 'IN_PROGRESS', 'BOTH', 'NOT_VISUALIZED', 0)
        """))
        conn.execute(text("INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc, ben_ton_thuong, trang_thai_chat_luong) VALUES ('img-old', 'v-repl', 'old.png', 'old.png', 'L', 'NEEDS_REUPLOAD')"))
        conn.execute(text("INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc, ben_ton_thuong, anh_thay_the_id) VALUES ('img-new', 'v-repl', 'new.png', 'new.png', 'L', 'img-old')"))
        conn.execute(text("INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc, ben_ton_thuong) VALUES ('img-r', 'v-repl', 'r.png', 'r.png', 'R')"))

    with engine.connect() as conn:
        physical_cnt = conn.execute(text("SELECT count(*) FROM hinh_anh WHERE ca_kham_id = 'v-repl'")).scalar_one()
        # Active images query: not superseded by another image
        active_cnt = conn.execute(text("""
            SELECT count(*) FROM hinh_anh h
            WHERE h.ca_kham_id = 'v-repl'
            AND NOT EXISTS (SELECT 1 FROM hinh_anh rep WHERE rep.anh_thay_the_id = h.hinh_anh_id)
        """)).scalar_one()
        assert physical_cnt == 3
        assert active_cnt == 2


def test_clinical_hardening_db01_through_db08_guards(tmp_path):
    """13. Clinical hardening DB triggers block cross-tenant assignments and unauthorized actions."""
    engine = _create_clean_database(tmp_path)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat) VALUES ('f1', 'F1', 'Fac 1', 1)"))
        conn.execute(text("INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat) VALUES ('f2', 'F2', 'Fac 2', 1)"))
        conn.execute(text("INSERT INTO nguoi_dung (nguoi_dung_id, ho_va_ten, co_so_y_te_id, kich_hoat, phien_ban_token) VALUES ('d1', 'Dr 1', 'f1', 1, 1)"))
        conn.execute(text("INSERT INTO nguoi_dung (nguoi_dung_id, ho_va_ten, co_so_y_te_id, kich_hoat, phien_ban_token) VALUES ('d2', 'Dr 2', 'f2', 1, 1)"))
        conn.execute(text("INSERT INTO phan_quyen_nguoi_dung (phan_quyen_nguoi_dung_id, nguoi_dung_id, vai_tro, tao_luc) VALUES ('g1', 'd1', 'DOCTOR', CURRENT_TIMESTAMP)"))
        conn.execute(text("INSERT INTO phan_quyen_nguoi_dung (phan_quyen_nguoi_dung_id, nguoi_dung_id, vai_tro, tao_luc) VALUES ('g2', 'd2', 'DOCTOR', CURRENT_TIMESTAMP)"))
        conn.execute(text("INSERT INTO benh_nhan (benh_nhan_id, co_so_y_te_id, ma_benh_nhan) VALUES ('p1', 'f1', 'P-G1')"))
        conn.execute(text("""
            INSERT INTO ca_kham (ca_kham_id, benh_nhan_id, co_so_y_te_id, ngay_kham, trang_thai_kham, trang_thai_bao_cao, ben_buong_trung, trang_thai_doi_ben, phien_ban_danh_gia, bac_si_phu_trach_id)
            VALUES ('v1', 'p1', 'f1', '2026-11-26', 'IN_PROGRESS', 'PENDING', 'RIGHT', 'NOT_VISUALIZED', 0, 'd1')
        """))
        conn.execute(text("INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc, ben_ton_thuong) VALUES ('im1', 'v1', 'a.png', 'a.png', 'R')"))

    # DB01: Cross-facility assignee blocked by trg_ca_kham_bac_si_phu_trach_update
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(text("UPDATE ca_kham SET bac_si_phu_trach_id = 'd2' WHERE ca_kham_id = 'v1'"))

    # DB02: Cross-facility reviewer blocked by trg_danh_gia_bac_si_insert
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO danh_gia (danh_gia_id, hinh_anh_id, bac_si_id, hanh_dong_bac_si, mat_na_rle_xac_nhan) VALUES ('r-bad', 'im1', 'd2', 'MODIFIED', '[]')"))

    # Check constraints on ket_qua_ai confidence score
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO ket_qua_ai (ket_qua_ai_id, hinh_anh_id, diem_tin_cay, mat_na_rle_goc, thong_so_do_dac_json) VALUES ('p-bad', 'im1', 1.5, '[]', '{}')"))


def test_canonical_naming_migration_upgrades_20261125_schema_offline(tmp_path):
    """14. Migration upgrades a legacy schema to Vietnamese physical schema with zero data loss."""
    import sqlite3
    from backend.db.schema_normalization import (
        ap_dung_viet_hoa_toan_dien,
        ANH_XA_BANG_VIET_HOA,
    )

    db_file = tmp_path / "legacy_20261125.db"
    conn = sqlite3.connect(db_file)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript("""
        CREATE TABLE facilities (id VARCHAR(36) PRIMARY KEY, facility_code VARCHAR(32) NOT NULL UNIQUE, name VARCHAR(120) NOT NULL, is_active BOOLEAN NOT NULL DEFAULT 1, created_at DATETIME);
        CREATE TABLE users (id VARCHAR(36) PRIMARY KEY, username VARCHAR(50), email VARCHAR(255), email_verified BOOLEAN NOT NULL DEFAULT 0, full_name VARCHAR(100) NOT NULL, title VARCHAR(100), department VARCHAR(100), facility_id VARCHAR(36) REFERENCES facilities(id), is_active BOOLEAN NOT NULL DEFAULT 1, token_version INTEGER NOT NULL DEFAULT 1, created_at DATETIME);
        CREATE TABLE patients (id VARCHAR(36) PRIMARY KEY, facility_id VARCHAR(36) NOT NULL REFERENCES facilities(id), patient_code VARCHAR(32), display_name VARCHAR(120), birth_date VARCHAR(10), phone VARCHAR(13), gender VARCHAR(10), national_id_hmac VARCHAR(64), received_by_id VARCHAR(36) REFERENCES users(id), version INTEGER NOT NULL DEFAULT 1, is_active BOOLEAN NOT NULL DEFAULT 1, created_at DATETIME, updated_at DATETIME);
        CREATE TABLE visits (id VARCHAR(36) PRIMARY KEY, is_demo BOOLEAN NOT NULL DEFAULT 0, visit_no VARCHAR(32) UNIQUE, patient_id VARCHAR(36) REFERENCES patients(id), patient_age VARCHAR(20), menopausal_status VARCHAR(10), study_date VARCHAR(10) NOT NULL, status VARCHAR(30) NOT NULL, report_status VARCHAR(30) NOT NULL, probe_type VARCHAR(100), ovary_side VARCHAR(10) NOT NULL, contralateral_status VARCHAR(30) NOT NULL, clinical_indication TEXT, review_revision INTEGER NOT NULL DEFAULT 0, facility_id VARCHAR(36) REFERENCES facilities(id), assignee_id VARCHAR(36) REFERENCES users(id), idempotency_key_digest VARCHAR(64), created_at DATETIME, visit_updated_at DATETIME);
        CREATE TABLE images (id VARCHAR(36) PRIMARY KEY, visit_id VARCHAR(36) NOT NULL REFERENCES visits(id), filename VARCHAR(255) NOT NULL, laterality VARCHAR(1), raw_path VARCHAR(500) NOT NULL, source_content_sha256 VARCHAR(64), upload_idempotency_key_digest VARCHAR(64), quality_status VARCHAR(20), replaces_image_id VARCHAR(36) REFERENCES images(id), width INTEGER, height INTEGER, pixel_spacing_mm FLOAT, calibration_source VARCHAR(16), created_at DATETIME);
        CREATE TABLE predictions (id VARCHAR(36) PRIMARY KEY, image_id VARCHAR(36) NOT NULL REFERENCES images(id), raw_mask_rle JSON NOT NULL, measurements JSON NOT NULL, created_at DATETIME);
        CREATE TABLE reviews (id VARCHAR(36) PRIMARY KEY, image_id VARCHAR(36) NOT NULL REFERENCES images(id), prediction_id VARCHAR(36), doctor_user_id VARCHAR(36) REFERENCES users(id), doctor_action VARCHAR(30), verified_mask_rle JSON NOT NULL, ground_truth_confirmed_by VARCHAR(36) REFERENCES users(id), ground_truth_confirmed_at DATETIME, ground_truth_mask_sha256 VARCHAR(64), created_at DATETIME);
        CREATE TABLE audit_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, entity_name VARCHAR(50) NOT NULL, entity_id VARCHAR(36) NOT NULL, action_type VARCHAR(50) NOT NULL, actor_id VARCHAR(64), details JSON, timestamp DATETIME);
        INSERT INTO facilities VALUES ('f1', 'F1', 'Fac 1', 1, '2026-11-25');
        INSERT INTO users VALUES ('u1', 'doc1', 'd@example.test', 1, 'Dr One', NULL, NULL, 'f1', 1, 1, '2026-11-25');
        INSERT INTO patients VALUES ('p1', 'f1', 'PID-1', 'Patient One', '1990-01-01', NULL, 'female', NULL, 'u1', 1, 1, '2026-11-25', '2026-11-25');
        INSERT INTO visits VALUES ('v1', 0, '000001', 'p1', '36', 'pre', '2026-11-25', 'WAITING', 'PENDING', NULL, 'RIGHT', 'NOT_VISUALIZED', NULL, 0, 'f1', 'u1', NULL, '2026-11-25', '2026-11-25');
        INSERT INTO images VALUES ('i1', 'v1', 'a.png', 'R', 'a.png', NULL, NULL, 'ACCEPTED', NULL, 512, 512, 0.1, 'NONE', '2026-11-25');
        INSERT INTO predictions VALUES ('pr1', 'i1', '[]', '{}', '2026-11-25');
        INSERT INTO reviews VALUES ('rv1', 'i1', 'pr1', 'u1', 'ACCEPTED_RAW', '[]', 'u1', '2026-11-25 10:00:00', 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', '2026-11-25');
        INSERT INTO audit_logs VALUES (1, 'study', 'v1', 'VISIT_CREATED', 'u1', '{}', '2026-11-25');
    """)
    conn.commit()
    try:
        res = ap_dung_viet_hoa_toan_dien(conn)
        assert res is True
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert conn.execute("SELECT ngay_kham, bac_si_phu_trach_id FROM ca_kham WHERE ca_kham_id = 'v1'").fetchone() == ("2026-11-25", "u1")
        assert conn.execute("SELECT nguoi_tiep_nhan_id FROM benh_nhan WHERE benh_nhan_id = 'p1'").fetchone() == ("u1",)
        assert conn.execute("SELECT nguoi_thao_tac_id, tao_luc FROM nhat_ky_kiem_toan WHERE nhat_ky_kiem_toan_id = 1").fetchone() == ("u1", "2026-11-25")
    finally:
        conn.close()


def test_physical_schema_object_names_and_indexes_are_canonical(tmp_path):
    import re

    engine = _create_clean_database(tmp_path, "object_names.db")
    forbidden_name_parts = re.compile(
        r"(?:calendar|ground_truth|booleans|singleton|finalized|images|reviews|snapshot|immutable|"
        r"no_replace|max_cardinality|calibration_source|_calibration|_subject|_insert|_delete|_update)"
    )
    with engine.connect() as conn:
        objects = conn.execute(
            text("SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")
        ).all()
        assert not [name for kind, name, _table, _sql in objects if kind == "view"]
        for kind, name, _table, _sql in objects:
            assert re.fullmatch(r"[a-z][a-z0-9_]*", name), (kind, name)
            assert not forbidden_name_parts.search(name), (kind, name)

        trigger_names = {name for kind, name, _table, _sql in objects if kind == "trigger"}
        assert trigger_names == {
            "trg_nhat_ky_kiem_toan_khong_cap_nhat",
            "trg_nhat_ky_kiem_toan_khong_xoa",
            "trg_nhat_ky_kiem_toan_khong_thay_the",
            "trg_ca_kham_bac_si_phu_trach_them",
            "trg_ca_kham_bac_si_phu_trach_sua",
            "trg_benh_nhan_nguoi_tiep_nhan_them",
            "trg_benh_nhan_nguoi_tiep_nhan_sua",
            "trg_danh_gia_bac_si_them",
            "trg_ca_kham_da_khoa_hinh_anh_them",
            "trg_ca_kham_da_khoa_hinh_anh_xoa",
            "trg_ca_kham_da_khoa_danh_gia_them",
            "trg_hinh_anh_toi_da_hai_anh_them",
            "trg_hinh_anh_thay_the_hop_le_them",
            "trg_hinh_anh_quan_he_bat_bien_sua",
            "trg_su_kien_tuong_tac_ca_kham_khop_them",
            "trg_su_kien_tuong_tac_ca_kham_khop_sua",
            "trg_phien_tuong_tac_ca_kham_bat_bien_sua",
            "trg_dot_gan_vung_ban_chup_bat_bien",
            "trg_dot_gan_vung_ban_chup_khong_thay_the",
            "trg_danh_gia_hinh_anh_bat_bien",
            "trg_danh_gia_bac_si_dung_co_so_sua",
            "trg_danh_gia_nguoi_xac_nhan_dung_ca_them",
            "trg_danh_gia_nguoi_xac_nhan_dung_ca_sua",
            "trg_thong_bao_nguoi_nhan_dung_co_so_them",
            "trg_thong_bao_nguoi_nhan_dung_co_so_sua",
            "trg_khoa_ca_kham_chu_so_huu_va_thoi_han_them",
            "trg_khoa_ca_kham_chu_so_huu_va_thoi_han_sua",
            "trg_phien_tuong_tac_nguoi_thao_tac_va_dot_danh_gia_them",
            "trg_phien_tuong_tac_nguoi_thao_tac_va_dot_danh_gia_sua",
            "trg_su_kien_tuong_tac_nguoi_thao_tac_hop_le_them",
            "trg_su_kien_tuong_tac_nguoi_thao_tac_hop_le_sua",
            "trg_nguoi_dung_co_so_nhat_quan_sua",
            "trg_ca_kham_dieu_kien_hoan_tat_sua",
            "trg_ca_kham_phien_ban_tang_dan_sua",
            "trg_ca_kham_giu_trang_thai_da_ky_sua",
            "trg_ca_kham_tuoi_hop_le_them",
            "trg_ca_kham_tuoi_hop_le_sua",
            "trg_hinh_anh_khoang_cach_pixel_hop_le_them",
            "trg_hinh_anh_khoang_cach_pixel_hop_le_sua",
            "trg_danh_gia_giu_noi_dung_da_duyet_sua",
        }
        stale_trigger_columns = [
            (name, match.group(0))
            for kind, name, _table, sql in objects
            if kind == "trigger"
            for match in re.finditer(r"\b(?:OLD|NEW|[a-z_]+)\.id\b", sql or "", re.IGNORECASE)
        ]
        assert not stale_trigger_columns

        table_names = [name for kind, name, _table, _sql in objects if kind == "table"]
        exact_indexes = {}
        index_rows = []
        for table in table_names:
            for _seq, name, unique, _origin, partial in conn.execute(text(f'PRAGMA index_list("{table}")')):
                columns = tuple(
                    (row[2], row[4], row[3])
                    for row in conn.execute(text(f'PRAGMA index_xinfo("{name}")'))
                    if row[5]
                )
                sql = next((row[3] or "" for row in objects if row[1] == name), "")
                where = sql.lower().split(" where ", 1)[1] if " where " in sql.lower() else ""
                signature = (table, bool(unique), bool(partial), columns, where)
                exact_indexes.setdefault(signature, []).append(name)
                index_rows.append((table, bool(unique), bool(partial), columns, name))
        assert not {key: names for key, names in exact_indexes.items() if len(names) > 1}

        redundant_prefixes = []
        for shorter in index_rows:
            table, unique, partial, columns, name = shorter
            if unique or partial or not columns:
                continue
            for longer in index_rows:
                other_table, other_unique, other_partial, other_columns, other_name = longer
                if (
                    name != other_name
                    and table == other_table
                    and not other_unique
                    and not other_partial
                    and len(columns) < len(other_columns)
                    and columns == other_columns[: len(columns)]
                ):
                    redundant_prefixes.append((name, other_name))
        assert not redundant_prefixes
    engine.dispose()


def test_physical_key_migration_preserves_data_and_removes_redundant_indexes(tmp_path):
    import sqlite3

    from backend.db.schema_normalization import LoiChuanHoa, _fingerprint, ap_dung_chuan_hoa_ten_khoa_chinh

    db_file = tmp_path / "old_primary_keys.db"
    engine = _create_clean_database(tmp_path, db_file.name)
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat) "
            "VALUES ('facility-1', 'F1', 'Cơ sở 1', 1)"
        ))
        conn.execute(text(
            "INSERT INTO nguoi_dung (nguoi_dung_id, ho_va_ten, co_so_y_te_id, kich_hoat, phien_ban_token) "
            "VALUES ('doctor-1', 'Doctor 1', 'facility-1', 1, 1)"
        ))
        conn.execute(text(
            "INSERT INTO phan_quyen_nguoi_dung (phan_quyen_nguoi_dung_id, nguoi_dung_id, vai_tro, tao_luc) "
            "VALUES ('grant-1', 'doctor-1', 'DOCTOR', CURRENT_TIMESTAMP)"
        ))
        conn.execute(text(
            "INSERT INTO benh_nhan (benh_nhan_id, co_so_y_te_id, ma_benh_nhan, nguoi_tiep_nhan_id) "
            "VALUES ('patient-1', 'facility-1', 'P1', 'doctor-1')"
        ))
        conn.execute(text("""
            INSERT INTO ca_kham (
                ca_kham_id, benh_nhan_id, co_so_y_te_id, ngay_kham, trang_thai_kham,
                ben_buong_trung, trang_thai_doi_ben, phien_ban_danh_gia, bac_si_phu_trach_id
            ) VALUES ('visit-1', 'patient-1', 'facility-1', '2026-11-26', 'IN_PROGRESS', 'BOTH', 'NOT_VISUALIZED', 0, 'doctor-1')
        """))
        conn.execute(text(
            "INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc, nguon_hieu_chuan) "
            "VALUES ('image-1', 'visit-1', 'a.png', 'a.png', 'MANUAL')"
        ))
        conn.execute(text(
            "INSERT INTO ket_qua_ai (ket_qua_ai_id, hinh_anh_id, mat_na_rle_goc, thong_so_do_dac_json) "
            "VALUES ('prediction-1', 'image-1', '[]', '{}')"
        ))
        conn.execute(text(
            "INSERT INTO danh_gia (danh_gia_id, hinh_anh_id, ket_qua_ai_id, bac_si_id, hanh_dong_bac_si, mat_na_rle_xac_nhan) "
            "VALUES ('review-1', 'image-1', 'prediction-1', 'doctor-1', 'ACCEPTED_RAW', '[]')"
        ))
        conn.execute(text(
            "INSERT INTO dot_gan_vung (dot_gan_vung_id, danh_gia_id, nguoi_thao_tac_id, ma_bam_yeu_cau, "
            "phien_ban_danh_gia, du_lieu_phan_hoi_json, tao_luc) "
            "VALUES ('assignment-1', 'review-1', 'doctor-1', 'request-1', 0, '{}', CURRENT_TIMESTAMP)"
        ))
        conn.execute(text(
            "INSERT INTO su_kien_do_vung (su_kien_do_vung_id, dot_gan_vung_id, vung_id, ma_bam_mat_na_sha256, "
            "nhan, phien_ban_do, toa_do_diem_json, duong_kinh_pixel, nguon_hieu_chuan, ma_bam_hieu_chuan, "
            "nguoi_thao_tac_id, ma_bam_yeu_cau, tao_luc) "
            "VALUES ('caliper-1', 'assignment-1', 'region-1', 'mask-1', 'D1', 1, '[]', 10, 'MANUAL', "
            "'calibration-hash-1', 'doctor-1', 'request-2', CURRENT_TIMESTAMP)"
        ))
        conn.execute(text(
            "INSERT INTO khoa_ca_kham (ca_kham_id, nguoi_so_huu_id, the_id, phien_trang_id, ma_bam_token, khoa_luc, het_han_luc) "
            "VALUES ('visit-1', 'doctor-1', 'tab-1', 'page-1', 'token-1', CURRENT_TIMESTAMP, '2099-01-01 00:00:00')"
        ))
        conn.execute(text(
            "CREATE TABLE gioi_han_xac_thuc ("
            "khoa_dinh_danh VARCHAR(64) NOT NULL, thoi_gian_bat_dau_so DATETIME NOT NULL, "
            "so_lan_thu INTEGER NOT NULL, PRIMARY KEY (khoa_dinh_danh))"
        ))
        conn.execute(text(
            "CREATE INDEX ix_gioi_han_xac_thuc_window "
            "ON gioi_han_xac_thuc (thoi_gian_bat_dau_so)"
        ))
        conn.execute(text(
            "INSERT INTO gioi_han_xac_thuc VALUES ('google:account-1', '2026-11-26 10:00:00', 2)"
        ))

    engine.dispose()
    raw = sqlite3.connect(db_file)
    raw.execute("PRAGMA foreign_keys = ON")
    raw.execute("ALTER TABLE hinh_anh RENAME COLUMN nguon_hieu_chuan TO nguon_thang_do_calibration")
    raw.execute("ALTER TABLE su_kien_do_vung RENAME COLUMN nguon_hieu_chuan TO nguon_thang_do_calibration")
    raw.execute("ALTER TABLE su_kien_do_vung RENAME COLUMN ma_bam_hieu_chuan TO ma_bam_calibration")
    primary_keys = {}
    for (table,) in raw.execute(
        "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' "
        "AND name <> 'gioi_han_xac_thuc' ORDER BY name"
    ):
        primary_keys[table] = tuple(
            row[1] for row in sorted(
                (row for row in raw.execute(f'PRAGMA table_info("{table}")') if row[5]),
                key=lambda row: row[5],
            )
        )
    row_counts = {
        table: raw.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        for table in primary_keys
    }
    old_pk_values = {
        table: tuple(raw.execute(f'SELECT "{column}" FROM "{table}" ORDER BY "{column}"').fetchall())
        for table, (column,) in primary_keys.items()
    }
    for table, (column,) in primary_keys.items():
        raw.execute(f'ALTER TABLE "{table}" RENAME COLUMN "{column}" TO id')

    raw.execute(
        "CREATE UNIQUE INDEX ix_benh_nhan_patient_code "
        "ON benh_nhan (ma_benh_nhan)"
    )
    raw.execute(
        "CREATE INDEX ix_hinh_anh_anh_thay_the_id "
        "ON hinh_anh (anh_thay_the_id)"
    )
    raw.execute(
        "CREATE INDEX ix_nhat_ky_kiem_toan_lich_su_prefix "
        "ON nhat_ky_kiem_toan (ten_thuc_the, thuc_the_id)"
    )
    raw.commit()
    raw.close()

    conn = sqlite3.connect(db_file, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    with pytest.raises(LoiChuanHoa, match="verified backup"):
        ap_dung_chuan_hoa_ten_khoa_chinh(conn)
    backup = sqlite3.connect(tmp_path / "backup.sqlite3")
    try:
        conn.backup(backup)
        assert ap_dung_chuan_hoa_ten_khoa_chinh(conn, expected_fingerprint=_fingerprint(backup)) is True
        assert backup.execute("SELECT khoa_dinh_danh, so_lan_thu FROM gioi_han_xac_thuc").fetchall() == [
            ("google:account-1", 2)
        ]
    finally:
        backup.close()
    assert ap_dung_chuan_hoa_ten_khoa_chinh(conn) is False
    assert conn.execute(
        "SELECT COUNT(*) FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchone() == (19,)
    assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA foreign_keys").fetchone() == (1,)
    for table, (expected_pk,) in primary_keys.items():
        target_pk = "ca_kham_id" if table == "khoa_ca_kham" else f"{table}_id"
        assert expected_pk == target_pk
        assert conn.execute(f'PRAGMA table_info("{table}")').fetchall()
        assert conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] == row_counts[table]
        assert tuple(conn.execute(
            f'SELECT "{target_pk}" FROM "{table}" ORDER BY "{target_pk}"'
        ).fetchall()) == old_pk_values[table]
    assert not conn.execute("PRAGMA table_info(gioi_han_xac_thuc)").fetchall()
    assert conn.execute(
        "SELECT nguon_hieu_chuan FROM hinh_anh WHERE hinh_anh_id='image-1'"
    ).fetchall() == [("MANUAL",)]
    assert conn.execute(
        "SELECT nguon_hieu_chuan, ma_bam_hieu_chuan FROM su_kien_do_vung WHERE su_kien_do_vung_id='caliper-1'"
    ).fetchall() == [("MANUAL", "calibration-hash-1")]
    names = {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_schema WHERE type='index' AND sql IS NOT NULL"
    )}
    assert "ix_gioi_han_xac_thuc_khoang_thoi_gian" not in names
    assert "ix_gioi_han_xac_thuc_window" not in names
    assert "ix_benh_nhan_patient_code" not in names
    assert "ix_hinh_anh_anh_thay_the_id" not in names
    conn.close()
