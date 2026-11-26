import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db import clinical_hardening as migration
from backend.db.database import Base, lay_db
from scripts.export_hitl_sessions import export_hitl_sessions

NOW = "2026-11-24 01:00:00"


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "clinical.db"
    source = tmp_path / "seed.db"
    engine = create_engine(f"sqlite:///{source.as_posix()}")
    Base.metadata.create_all(bind=engine)
    engine.dispose()
    with closing(sqlite3.connect(source, isolation_level=None)) as seed:
        seed.execute("PRAGMA foreign_keys = ON")
        seed.executescript("""
            INSERT INTO co_so_y_te(co_so_y_te_id,ma_co_so_viet_tat,ten,kich_hoat)
              VALUES ('A','A','Facility A',1),('B','B','Facility B',1);
            INSERT INTO nguoi_dung(nguoi_dung_id,email,email_da_xac_thuc,ho_va_ten,co_so_y_te_id,kich_hoat,phien_ban_token)
              VALUES ('d1','doc-a@test.local',1,'Doctor A','A',1,1),
                     ('d2','doc-b@test.local',1,'Doctor B','B',1,1),
                     ('administrator','admin@test.local',1,'Administrator',NULL,1,1);
            INSERT INTO phan_quyen_nguoi_dung(phan_quyen_nguoi_dung_id,nguoi_dung_id,vai_tro,tao_luc)
              VALUES ('g1','d1','DOCTOR',CURRENT_TIMESTAMP),('g2','d2','DOCTOR',CURRENT_TIMESTAMP),
                     ('g3','administrator','ADMIN',CURRENT_TIMESTAMP);
            INSERT INTO benh_nhan(benh_nhan_id,co_so_y_te_id,nguoi_tiep_nhan_id,ma_benh_nhan)
              VALUES ('pA','A','d1','SYN-A'),('pB','B','d2','SYN-B');
            INSERT INTO ca_kham(ca_kham_id,co_so_y_te_id,benh_nhan_id,bac_si_phu_trach_id,ngay_kham,tuoi_benh_nhan,
                                trang_thai_kham,trang_thai_bao_cao,ben_buong_trung,trang_thai_doi_ben,phien_ban_danh_gia)
              VALUES ('vA','A','pA','d1','2024-02-29 08:30','31 tuổi','IN_PROGRESS','REVIEWED','LEFT','UNKNOWN',1),
                     ('vB','B','pB','d2','2024-02-29',NULL,'WAITING','PENDING','UNKNOWN','UNKNOWN',0),
                     ('draft','A',NULL,NULL,'2024-02-29',NULL,'WAITING','PENDING','UNKNOWN','UNKNOWN',0);
            INSERT INTO hinh_anh(hinh_anh_id,ca_kham_id,ten_tep,duong_dan_goc,ben_ton_thuong,chieu_rong,chieu_cao,trang_thai_chat_luong)
              VALUES ('iA','vA','a.png','synthetic/a.png','L',100,100,'ACCEPTED');
            INSERT INTO danh_gia(danh_gia_id,hinh_anh_id,bac_si_id,hanh_dong_bac_si,mat_na_rle_xac_nhan,tao_luc,ghi_chu_lam_sang)
              VALUES ('rA','iA','d1','MODIFIED','{}','2026-11-24 01:00:00','Synthetic review of the left image.');
            INSERT INTO phien_tuong_tac(phien_tuong_tac_id,ca_kham_id,nguoi_thao_tac_id,vai_tro_nguoi_tham_gia,nguon_goc_du_lieu,trang_thai)
              VALUES ('sA','vA','d1','clinician','technical_fixture','ACTIVE');
        """)
        with closing(sqlite3.connect(path, isolation_level=None)) as conn:
            seed.backup(conn)
            conn.execute("PRAGMA foreign_keys = ON")
            yield conn, path


@pytest.mark.parametrize("statement", [
    "UPDATE ca_kham SET bac_si_phu_trach_id='d2' WHERE ca_kham_id='vA'",
    "UPDATE ca_kham SET bac_si_phu_trach_id='administrator' WHERE ca_kham_id='vA'",
    "UPDATE ca_kham SET benh_nhan_id='pB' WHERE ca_kham_id='vA'",
    "UPDATE benh_nhan SET nguoi_tiep_nhan_id='d2' WHERE benh_nhan_id='pA'",
    "UPDATE nguoi_dung SET co_so_y_te_id='B' WHERE nguoi_dung_id='d1'",
    "UPDATE ca_kham SET phien_ban_danh_gia=-1 WHERE ca_kham_id='vA'",
    "UPDATE ca_kham SET phien_ban_danh_gia=0 WHERE ca_kham_id='vA'",
    "UPDATE ca_kham SET phien_ban_danh_gia=1.25 WHERE ca_kham_id='vA'",
    "UPDATE ca_kham SET ngay_kham='not-a-date' WHERE ca_kham_id='vA'",
    "UPDATE ca_kham SET ngay_kham='2025-02-29' WHERE ca_kham_id='vA'",
    "UPDATE ca_kham SET ngay_kham='2024-02-29 24:00' WHERE ca_kham_id='vA'",
    "UPDATE ca_kham SET tuoi_benh_nhan=-1 WHERE ca_kham_id='vA'",
    "UPDATE ca_kham SET trang_thai_kham='COMPLETED', trang_thai_bao_cao='APPROVED' WHERE ca_kham_id='draft'",
    "UPDATE ca_kham SET trang_thai_kham='COMPLETED', trang_thai_bao_cao='REVIEWED' WHERE ca_kham_id='vB'",
    "UPDATE ca_kham SET trang_thai_bao_cao='APPROVED' WHERE ca_kham_id='vA'",
    "UPDATE hinh_anh SET chieu_rong=-1 WHERE hinh_anh_id='iA'",
    "UPDATE hinh_anh SET chieu_cao=-1 WHERE hinh_anh_id='iA'",
    "UPDATE hinh_anh SET khoang_cach_pixel_mm=-0.1 WHERE hinh_anh_id='iA'",
    "UPDATE hinh_anh SET khoang_cach_pixel_mm=0 WHERE hinh_anh_id='iA'",
    "UPDATE danh_gia SET duong_kinh_lon_nhat_mm=-1 WHERE danh_gia_id='rA'",
    "UPDATE danh_gia SET duong_kinh_truc_giao_mm=-1 WHERE danh_gia_id='rA'",
    "UPDATE danh_gia SET tong_dien_tich_cm2=-1 WHERE danh_gia_id='rA'",
    "UPDATE danh_gia SET bac_si_id=NULL WHERE danh_gia_id='rA'",
    "UPDATE danh_gia SET bac_si_id='d2' WHERE danh_gia_id='rA'",
    "UPDATE danh_gia SET nguoi_xac_nhan_ground_truth_id='d2', "
    "xac_nhan_ground_truth_luc=CURRENT_TIMESTAMP, ma_bam_mat_na_ground_truth=printf('%064d',0) WHERE danh_gia_id='rA'",
    "UPDATE benh_nhan SET phien_ban=-1 WHERE benh_nhan_id='pA'",
    "UPDATE nguoi_dung SET kich_hoat=7 WHERE nguoi_dung_id='d1'",
    "UPDATE co_so_y_te SET kich_hoat=7 WHERE co_so_y_te_id='A'",
    "UPDATE benh_nhan SET kich_hoat=7 WHERE benh_nhan_id='pA'",
    "INSERT INTO thong_bao(thong_bao_id,nguoi_nhan_id,ca_kham_id,loai_su_kien,tieu_de,noi_dung,tao_luc) "
    "VALUES ('n','d2','vA','test','t','m',CURRENT_TIMESTAMP)",
    "INSERT INTO danh_gia(danh_gia_id,hinh_anh_id,hanh_dong_bac_si,mat_na_rle_xac_nhan) VALUES ('anonymous','iA','MODIFIED','{}')",
    "INSERT INTO khoa_ca_kham VALUES ('vA','d2','tab','page','hash','2026-11-24 01:00:00','2026-11-24 01:10:00')",
    "INSERT INTO khoa_ca_kham VALUES ('vA','d1','tab','page','hash','2026-11-24 01:00:00','2026-11-24 01:00:00')",
    "INSERT INTO phien_tuong_tac(phien_tuong_tac_id,ca_kham_id,nguoi_thao_tac_id,vai_tro_nguoi_tham_gia,nguon_goc_du_lieu,trang_thai) "
    "VALUES ('cross','vA','d2','clinician','technical_fixture','ACTIVE')",
    "INSERT INTO su_kien_tuong_tac(su_kien_tuong_tac_id,phien_tuong_tac_id,nhiem_vu_id,hinh_anh_id,so_thu_tu,loai_su_kien,thoi_gian_client_utc,thoi_gian_troi_qua_ms,"
    "thoi_gian_phien_ms,ma_bam_payload,nguoi_thao_tac_id) "
    "VALUES ('e','sA','t','iA',1,'SESSION_START',CURRENT_TIMESTAMP,0,0,'hash','d2')",
])
def test_direct_sql_rejects_invalid_writes(database, statement):
    conn, _ = database
    assert migration.apply(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(statement)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize(("column", "value"), [
    ("hitl_feedback", '{"review_status":null}'),
    ("verified_mask_rle", "null"),
])
def test_invalid_latest_review_cannot_complete_visit(database, column, value):
    conn, _ = database
    migration.apply(conn)
    column = {"hitl_feedback": "phan_hoi_hitl_json", "verified_mask_rle": "mat_na_rle_xac_nhan"}[column]
    conn.execute(f"UPDATE danh_gia SET {column}=? WHERE danh_gia_id='rA'", (value,))
    with pytest.raises(sqlite3.IntegrityError, match="visits.final_state"):
        conn.execute("UPDATE ca_kham SET trang_thai_kham='COMPLETED' WHERE ca_kham_id='vA'")
    assert conn.execute("SELECT trang_thai_kham FROM ca_kham WHERE ca_kham_id='vA'").fetchone() == ("IN_PROGRESS",)


def test_guard_install_is_idempotent_and_preserves_content(database):
    conn, _ = database
    with closing(sqlite3.connect(":memory:")) as backup:
        conn.backup(backup)
        assert migration.apply(conn)
        assert not migration.apply(conn)
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("SELECT tuoi_benh_nhan, typeof(tuoi_benh_nhan) FROM ca_kham WHERE ca_kham_id='vA'").fetchone() == ("31 tuổi", "text")
        assert conn.execute("SELECT count(*) FROM sqlite_schema WHERE type='view'").fetchone() == (0,)
        for table, pk in (("co_so_y_te", "co_so_y_te_id"), ("benh_nhan", "benh_nhan_id"),
                          ("ca_kham", "ca_kham_id"), ("danh_gia", "danh_gia_id"),
                          ("hinh_anh", "hinh_anh_id"), ("phien_tuong_tac", "phien_tuong_tac_id")):
            assert conn.execute(f"SELECT * FROM {table} ORDER BY {pk}").fetchall() == backup.execute(
                f"SELECT * FROM {table} ORDER BY {pk}"
            ).fetchall()


def test_installed_guard_rejects_cross_facility_reassignment(database):
    conn, _ = database
    assert migration.apply(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE ca_kham SET bac_si_phu_trach_id='d2' WHERE ca_kham_id='vA'")
    assert conn.execute("SELECT bac_si_phu_trach_id FROM ca_kham WHERE ca_kham_id='vA'").fetchone() == ("d1",)


def test_additive_guards_up_down_up_preserves_every_table(database):
    from backend.db.schema_normalization import TRIGGER_TIENG_VIET, _ten_triggers_bo_sung

    conn, _ = database
    supplemental = _ten_triggers_bo_sung()
    for sql in TRIGGER_TIENG_VIET:
        if sql.split()[2] not in supplemental:
            conn.execute(sql)

    def snapshot():
        tables = {}
        for (table,) in conn.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
            rows = sorted(map(repr, conn.execute(f'SELECT * FROM "{table}"').fetchall()))
            tables[table] = (len(rows), sha256(json.dumps(rows).encode()).hexdigest())
        triggers = dict(conn.execute("SELECT name, sql FROM sqlite_schema WHERE type='trigger'"))
        return tables, triggers

    baseline = snapshot()
    conn.set_authorizer(
        lambda action, *_: sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_DROP_TABLE else sqlite3.SQLITE_OK
    )
    assert migration.apply(conn)
    first_up = snapshot()
    assert first_up[0] == baseline[0]
    assert first_up[1].keys() - baseline[1].keys() == supplemental

    for trigger in sorted(supplemental):
        conn.execute(f'DROP TRIGGER "{trigger}"')
    assert snapshot() == baseline

    assert migration.apply(conn)
    assert not migration.apply(conn)
    assert snapshot() == first_up
    assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA foreign_keys").fetchone() == (1,)


def test_research_export_preserves_patient_group_and_pinned_review(database, tmp_path):
    conn, path = database
    conn.executescript("""
        INSERT INTO phien_tuong_tac(phien_tuong_tac_id,ca_kham_id,nguoi_thao_tac_id,vai_tro_nguoi_tham_gia,nguon_goc_du_lieu,trang_thai)
        VALUES ('sA2','vA','d1','clinician','technical_fixture','ACTIVE'),
               ('sB','vB','d2','clinician','technical_fixture','ACTIVE');
        INSERT INTO dot_danh_gia(dot_danh_gia_id,ma_yeu_cau,nguoi_thao_tac_id,ca_kham_id,ma_bam_yeu_cau,du_lieu_phan_hoi_json)
        VALUES ('bA','batch-request','d1','vA','hash','{"reviews":[{"image_id":"iA","review_id":"rA"}]}');
        UPDATE phien_tuong_tac SET dot_danh_gia_id='bA' WHERE phien_tuong_tac_id='sA';
        UPDATE danh_gia SET mat_na_rle_xac_nhan='{"shape":[1,1],"counts":[1],"first_val":1}' WHERE danh_gia_id='rA';
        INSERT INTO danh_gia(danh_gia_id,hinh_anh_id,bac_si_id,hanh_dong_bac_si,mat_na_rle_xac_nhan,tao_luc)
        VALUES ('r-later','iA','d1','REJECTED_ALL','{"shape":[1,1],"counts":[1],"first_val":0}','2026-11-24 10:00:00');
        INSERT INTO su_kien_tuong_tac(su_kien_tuong_tac_id,phien_tuong_tac_id,nhiem_vu_id,hinh_anh_id,so_thu_tu,loai_su_kien,
                                thoi_gian_client_utc,thoi_gian_troi_qua_ms,thoi_gian_phien_ms,ma_bam_payload,du_lieu_payload_json,nguoi_thao_tac_id)
        VALUES ('event-a','sA','t','iA',1,'EDIT_COMMITTED','2026-11-24T01:00:00Z',1,1,'hash',
                '{"notes":"synthetic-private-note"}','d1');
    """)
    assert migration.apply(conn)
    target = tmp_path / "export"
    export_hitl_sessions(str(path), str(target))
    bundle = (target / "sessions.json").read_text(encoding="utf-8")
    events = (target / "events.jsonl").read_text(encoding="utf-8")
    sessions = {item["id"]: item for item in json.loads(bundle)}
    assert sessions["sA"]["patient_group_id"] == sessions["sA2"]["patient_group_id"]
    assert sessions["sB"]["patient_group_id"] != sessions["sA"]["patient_group_id"]
    assert sessions["sA"]["tasks"][0]["post_mask"] == [[1]]
    for identifier in ("synthetic-private-note", "SYN-A", "doc-a@test.local"):
        assert identifier not in bundle + events


def test_api_signoff_uses_db_guard_and_preserves_signed_review(database):
    conn, path = database
    assert migration.apply(conn)
    engine = create_engine(f"sqlite:///{path.as_posix()}")

    def dependency():
        with Session(engine, autoflush=False) as session:
            yield session

    app.dependency_overrides[lay_db] = dependency
    try:
        examiner = {"Authorization": f"Bearer {create_access_token(data={'sub': 'd1', 'uid': 'd1', 'token_version': 1})}"}
        outsider = {"Authorization": f"Bearer {create_access_token(data={'sub': 'd2', 'uid': 'd2', 'token_version': 1})}"}
        admin = {"Authorization": f"Bearer {create_access_token(data={'sub': 'administrator', 'uid': 'administrator', 'token_version': 1})}"}
        payload = {"expected_revision": 1, "final_status": "APPROVED", "conclusion": "Synthetic signed result"}
        with TestClient(app) as client:
            denied = client.post("/api/cases/vA/assign", json={
                "expected_revision": 1, "assignee_id": "d2",
            }, headers=admin)
            assert denied.status_code == 403, denied.text
            assert client.post("/api/cases/vA/sign-off", json=payload, headers=outsider).status_code == 404
            signed = client.post("/api/cases/vA/sign-off", json=payload, headers=examiner)
            assert signed.status_code == 200, signed.text
            completion = client.post("/api/cases/vA/exam-status", json={
                "expected_revision": 2, "action": "complete",
            }, headers=examiner)
            assert completion.status_code == 200, completion.text
        details, when = conn.execute(
            "SELECT chi_tiet_json,tao_luc FROM nhat_ky_kiem_toan WHERE loai_hanh_dong='CLINICAL_CASE_SIGNOFF'"
        ).fetchone()
        snapshot = json.loads(details)
        assert snapshot["doctor_id"] == "d1"
        assert snapshot["review_revision"] == 2
        assert [item["review_id"] for item in snapshot["image_measurements"]] == ["rA"]
        assert snapshot["signed_at"] == datetime.fromisoformat(when).replace(tzinfo=UTC).strftime("%d/%m/%Y %H:%M")
        assert conn.execute("SELECT trang_thai_kham,trang_thai_bao_cao,phien_ban_danh_gia FROM ca_kham WHERE ca_kham_id='vA'").fetchone() == (
            "COMPLETED", "APPROVED", 3,
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE danh_gia SET ghi_chu_lam_sang='changed' WHERE danh_gia_id='rA'")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE ca_kham SET trang_thai_kham='IN_PROGRESS' WHERE ca_kham_id='vA'")
        conn.execute("INSERT INTO hinh_anh(hinh_anh_id,ca_kham_id,ten_tep,duong_dan_goc) VALUES ('draft-image','draft','d.png','d.png')")
        conn.execute("INSERT INTO danh_gia(danh_gia_id,hinh_anh_id,bac_si_id,hanh_dong_bac_si,mat_na_rle_xac_nhan) "
                     "VALUES ('draft-review','draft-image','d1','MODIFIED','{}')")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE danh_gia SET hinh_anh_id='iA' WHERE danh_gia_id='draft-review'")
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()
