from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest


def test_legacy_exam_status_migration_preserves_report_status():
    from sqlalchemy import create_engine

    from backend.db.database import _migrate_exam_status

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE studies (id TEXT PRIMARY KEY, facility_id TEXT, assignee_id TEXT, status TEXT, ovary_side TEXT, created_at TEXT)"
        )
        connection.exec_driver_sql("CREATE TABLE images (id TEXT PRIMARY KEY, study_id TEXT, laterality TEXT)")
        connection.exec_driver_sql(
            "CREATE TABLE reviews (id TEXT PRIMARY KEY, image_id TEXT, doctor_id TEXT, hitl_feedback JSON, created_at TEXT)"
        )
        connection.exec_driver_sql(
            "INSERT INTO studies (id, status, ovary_side) VALUES "
            "('completed', 'REVIEWED', 'LEFT'), ('waiting', 'ANALYZED', 'LEFT'), "
            "('partial', 'PARTIALLY_REVIEWED', 'BOTH'), ('draft', 'PARTIALLY_REVIEWED', 'LEFT'), "
            "('edited', 'PARTIALLY_REVIEWED', 'LEFT')"
        )
        connection.exec_driver_sql(
            "INSERT INTO images VALUES ('image', 'completed', 'L'), ('photo', 'waiting', 'L'), "
            "('partial-image', 'partial', 'L'), ('draft-image', 'draft', 'L'), ('edited-image', 'edited', 'L')"
        )
        connection.exec_driver_sql(
            """INSERT INTO reviews (id, image_id, doctor_id, hitl_feedback) VALUES
            ('review', 'image', 'doctor', NULL), ('partial-review', 'partial-image', 'doctor', NULL),
            ('draft-review', 'draft-image', 'doctor', '{"review_status":"DRAFT"}'),
            ('edited-1', 'edited-image', 'doctor', '{"review_status":"COMPLETED"}'),
            ('edited-2', 'edited-image', 'doctor', '{"review_status":"DRAFT"}')"""
        )
        _migrate_exam_status(connection)
        _migrate_exam_status(connection)
        assert connection.exec_driver_sql("SELECT id, report_status, status FROM studies ORDER BY id").all() == [
            ("completed", "REVIEWED", "COMPLETED"),
            ("draft", "PARTIALLY_REVIEWED", "WAITING"),
            ("edited", "PARTIALLY_REVIEWED", "IN_PROGRESS"),
            ("partial", "PARTIALLY_REVIEWED", "IN_PROGRESS"),
            ("waiting", "ANALYZED", "WAITING"),
        ]
        assert connection.exec_driver_sql("SELECT count(*) FROM images").scalar() == 5
        assert connection.exec_driver_sql("SELECT count(*) FROM reviews").scalar() == 5


def test_legacy_studies_receive_stable_unique_visit_numbers(tmp_path):
    import sqlite3

    from backend.db.database import _migrate_visit_numbers_on_connection

    duong_dan = tmp_path / "legacy-visit-numbers.sqlite3"
    with sqlite3.connect(duong_dan) as connection:
        connection.execute("CREATE TABLE studies (id TEXT PRIMARY KEY)")
        connection.executemany(
            "INSERT INTO studies (id) VALUES (?)",
            [("legacy-study-a",), ("legacy-study-b",)],
        )
        _migrate_visit_numbers_on_connection(connection.cursor())
        first_numbers = dict(connection.execute("SELECT id, visit_no FROM studies"))
        assert set(first_numbers.values()) == {"000001", "000002"}
        assert connection.execute("SELECT next_value FROM visit_number_sequences WHERE visit_number_sequence_id = 1").fetchone() == (3,)

        connection.execute("DELETE FROM studies WHERE id = 'legacy-study-b'")
        _migrate_visit_numbers_on_connection(connection.cursor())
        assert dict(connection.execute("SELECT id, visit_no FROM studies")) == {"legacy-study-a": "000001"}
        assert connection.execute("SELECT next_value FROM visit_number_sequences WHERE visit_number_sequence_id = 1").fetchone() == (3,)

        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO studies (id, visit_no) VALUES ('duplicate', '000001')")


def test_init_db_stops_before_migration_when_metadata_creation_fails(tmp_path, monkeypatch):
    from sqlalchemy import create_engine

    from backend.db import clinical_hardening, database

    path = tmp_path / "startup-failure.db"
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    monkeypatch.setattr(database, "DB_PATH", str(path))
    monkeypatch.setattr(database, "engine", engine)
    calls = []

    def fail_create_all(*_args):
        raise OSError("schema storage unavailable")

    monkeypatch.setattr(clinical_hardening, "create_schema", fail_create_all)
    monkeypatch.setattr(
        database,
        "_migrate_auth_email_schema_on_connection",
        lambda *_: calls.append("migration"),
    )

    try:
        with pytest.raises(RuntimeError, match="Database schema creation failed"):
            database.init_db()
    finally:
        engine.dispose()

    assert calls == []


def test_concurrent_init_db_calls_create_one_consistent_schema(tmp_path, monkeypatch):
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker

    from backend.db import database

    db_path = tmp_path / "concurrent-startup.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False, "timeout": 30})
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.delenv("APP_DOCTOR_PASSWORD", raising=False)
    monkeypatch.delenv("APP_ADMIN_PASSWORD", raising=False)

    start_barrier = Barrier(4)

    def start_concurrent_init():
        start_barrier.wait(timeout=10)
        database.init_db()

    try:
        with ThreadPoolExecutor(max_workers=4) as workers:
            futures = [workers.submit(start_concurrent_init) for _ in range(4)]
            for future in futures:
                future.result(timeout=30)

        with engine.connect() as connection:
            assert connection.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
            tables = connection.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'")).scalars().all()
            assert {"benh_nhan", "ca_kham", "hinh_anh", "danh_gia", "ket_qua_ai"} <= set(tables)
            assert "studies" not in tables
            # Domain rules are CHECK constraints on the tables; the old duplicate triggers are gone,
            # and the two-active-image / lineage rules are enforced by their own triggers.
            triggers = set(connection.execute(text("SELECT name FROM sqlite_master WHERE type = 'trigger'")).scalars())
            from backend.db.schema_normalization import TRIGGER_NGHI_HUU

            assert not triggers & set(TRIGGER_NGHI_HUU)
            assert {
                "trg_hinh_anh_toi_da_hai_anh_them",
                "trg_hinh_anh_thay_the_hop_le_them",
                "trg_hinh_anh_quan_he_bat_bien_sua",
            } <= triggers
            for table, check in (
                ("hinh_anh", "ck_hinh_anh_ben_ton_thuong"),
                ("danh_gia", "ck_danh_gia_hanh_dong_bac_si"),
                ("su_kien_tuong_tac", "ck_su_kien_tuong_tac_loai"),
                ("phien_tuong_tac", "ck_phien_tuong_tac_trang_thai"),
                ("ca_kham", "ck_ca_kham_trang_thai_kham"),
            ):
                ddl = connection.execute(
                    text("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = :t"), {"t": table}
                ).scalar_one()
                assert check in ddl
    finally:
        engine.dispose()


def test_init_db_ignores_legacy_password_bootstrap_environment(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from backend.db import database

    db_path = tmp_path / "bootstrap-password.sqlite3"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setenv("APP_DOCTOR_PASSWORD", "BootstrapOriginalPassword123!")
    monkeypatch.setenv("APP_DOCTOR_FACILITY_ID", "FAC-DEFAULT-TEST")
    monkeypatch.setenv("APP_ADMIN_EMAIL", "configured-admin@example.test")
    monkeypatch.setenv("APP_PATIENT_PID_HMAC_SECRET", "bootstrap-password-test-hmac-secret-32-bytes")
    monkeypatch.delenv("APP_ADMIN_PASSWORD", raising=False)

    try:
        database.init_db()
        with database.SessionLocal() as db:
            assert db.query(database.UserModel).count() == 1
            quan_tri_vien = db.query(database.UserModel).filter_by(email="configured-admin@example.test").one()
            assert quan_tri_vien.roles == ["ADMIN", "DOCTOR"]
            assert "password_hash" not in database.UserModel.__table__.columns
            assert quan_tri_vien.password_hash is None
            assert quan_tri_vien.is_global_admin is True
            assert quan_tri_vien.facility_id is None
    finally:
        engine.dispose()


def test_init_db_refuses_to_guess_missing_study_context_for_legacy_rows(tmp_path, monkeypatch):
    import sqlite3

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from backend.db import database

    db_path = tmp_path / "legacy-study-context.sqlite3"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setenv(
        "APP_PATIENT_PID_HMAC_SECRET",
        "legacy-study-context-test-secret-at-least-32-bytes",
    )
    monkeypatch.delenv("APP_DOCTOR_PASSWORD", raising=False)
    monkeypatch.delenv("APP_ADMIN_PASSWORD", raising=False)

    with sqlite3.connect(db_path) as connection:
        connection.execute("CREATE TABLE patients (id TEXT PRIMARY KEY, anonymized_pid TEXT NOT NULL UNIQUE)")
        connection.execute(
            "CREATE TABLE studies (id TEXT PRIMARY KEY, patient_id TEXT NOT NULL, study_date TEXT NOT NULL)"
        )
        connection.execute("INSERT INTO patients (id, anonymized_pid) VALUES ('patient-1', 'LEGACY-PID-CONTEXT')")
        connection.execute(
            "INSERT INTO studies (id, patient_id, study_date) VALUES ('study-1', 'patient-1', '2026-10-21')"
        )

    try:
        with pytest.raises(RuntimeError, match="predates the 2026-11-24 normalization"):
            database.init_db()

        with sqlite3.connect(db_path) as connection:
            columns = {row[1] for row in connection.execute("PRAGMA table_info(studies)")}
            assert not {"status", "ovary_side", "contralateral_status"} & columns
            assert connection.execute("SELECT id, patient_id, study_date FROM studies").fetchall() == [
                ("study-1", "patient-1", "2026-10-21")
            ]
            assert connection.execute("SELECT anonymized_pid FROM patients WHERE id = 'patient-1'").fetchone() == (
                "LEGACY-PID-CONTEXT",
            )
    finally:
        engine.dispose()


def test_init_db_rolls_back_schema_creation_when_migration_fails(tmp_path, monkeypatch):
    from sqlalchemy import create_engine, text

    from backend.db import clinical_hardening, database

    db_path = tmp_path / "atomic-startup.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    monkeypatch.setattr(database, "engine", engine)

    def fail_migration(_connection):
        raise OSError("migration storage failure")

    monkeypatch.setattr(clinical_hardening, "_install_guards", fail_migration)
    try:
        with pytest.raises(RuntimeError, match="Database schema creation failed"):
            database.init_db()

        with engine.connect() as connection:
            tables = connection.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'")).scalars().all()
            assert tables == []
    finally:
        engine.dispose()


def test_init_db_removes_legacy_client_filenames_from_image_and_upload_audit_metadata(tmp_path, monkeypatch):
    import hashlib
    import json
    import sqlite3

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session, sessionmaker

    from backend.db import database

    db_path = tmp_path / "filename-privacy.sqlite3"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.delenv("APP_DOCTOR_PASSWORD", raising=False)
    monkeypatch.delenv("APP_ADMIN_PASSWORD", raising=False)
    database.Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(database.PatientModel(id="patient", display_name="PID-FILENAME-PRIVACY", patient_code="PID-FILENAME-PRIVACY"))
        db.add(database.StudyModel(id="study", patient_id="patient", study_date="2026-10-21"))
        db.add(
            database.ImageModel(
                id="image-id",
                study_id="study",
                filename="PRIVATE_IDENTIFIER_SENTINEL.png",
                raw_path="/uploads/image-id.png",
            )
        )
        db.add(
            database.AuditLogModel(
                entity_name="image",
                entity_id="image-id",
                action_type="UPLOAD_IMAGE",
                actor_id="doctor",
                details={
                    "filename": "PRIVATE_IDENTIFIER_SENTINEL.png",
                    "dimensions": [512, 512],
                    "study_id": "study",
                },
            )
        )
        db.commit()
    with sqlite3.connect(db_path) as db:
        database._ensure_audit_immutability(db)
        db.execute(
            "INSERT INTO nhat_ky_kiem_toan (ten_thuc_the, thuc_the_id, loai_hanh_dong, nguoi_thao_tac_id, chi_tiet_json) VALUES (?, ?, ?, ?, ?)",
            ("image", "image-id", "UPLOAD_IMAGE", "doctor", "{PRIVATE_IDENTIFIER_SENTINEL"),
        )

    try:
        database.init_db()
        database.init_db()
        with Session(engine) as db:
            anh = db.get(database.ImageModel, "image-id")
            audits = (
                db.query(database.AuditLogModel)
                .filter_by(action_type="UPLOAD_IMAGE")
                .order_by(database.AuditLogModel.id)
                .all()
            )
            assert anh.filename == f"{hashlib.sha256(b'image-id').hexdigest()}.png"
            assert audits[0].details == {"dimensions": [512, 512], "study_id": "study"}
            assert audits[1].details is None
        with sqlite3.connect(db_path) as db:
            persisted = " ".join(
                str(value)
                for row in db.execute("SELECT ten_tep FROM hinh_anh UNION ALL SELECT chi_tiet_json FROM nhat_ky_kiem_toan")
                for value in row
            )
            assert "PRIVATE_IDENTIFIER_SENTINEL" not in persisted
            assert json.loads(
                db.execute(
                    "SELECT chi_tiet_json FROM nhat_ky_kiem_toan WHERE loai_hanh_dong='UPLOAD_IMAGE' ORDER BY nhat_ky_kiem_toan_id LIMIT 1"
                ).fetchone()[0]
            ) == {"dimensions": [512, 512], "study_id": "study"}
            with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                db.execute("UPDATE nhat_ky_kiem_toan SET chi_tiet_json = NULL")
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                db.execute("DELETE FROM nhat_ky_kiem_toan")
    finally:
        engine.dispose()
