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
        assert connection.execute("SELECT next_value FROM visit_number_sequences WHERE id = 1").fetchone() == (3,)

        connection.execute("DELETE FROM studies WHERE id = 'legacy-study-b'")
        _migrate_visit_numbers_on_connection(connection.cursor())
        assert dict(connection.execute("SELECT id, visit_no FROM studies")) == {"legacy-study-a": "000001"}
        assert connection.execute("SELECT next_value FROM visit_number_sequences WHERE id = 1").fetchone() == (3,)

        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO studies (id, visit_no) VALUES ('duplicate', '000001')")


def test_init_db_stops_before_migration_when_metadata_creation_fails(tmp_path, monkeypatch):
    from backend.db import database

    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "startup-failure.db"))
    calls = []

    def fail_create_all(**_kwargs):
        raise OSError("schema storage unavailable")

    monkeypatch.setattr(database.Base.metadata, "create_all", fail_create_all)
    monkeypatch.setattr(
        database,
        "_migrate_auth_email_schema_on_connection",
        lambda *_: calls.append("migration"),
    )

    with pytest.raises(RuntimeError, match="Database schema creation failed"):
        database.init_db()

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
            assert {"patients", "studies", "images", "reviews", "predictions"} <= set(tables)
            laterality_triggers = (
                connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'images'")
                )
                .scalars()
                .all()
            )
            assert {"trg_images_laterality_insert", "trg_images_laterality_update"} <= set(laterality_triggers)
            review_triggers = (
                connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'reviews'")
                )
                .scalars()
                .all()
            )
            assert {
                "trg_reviews_doctor_action_insert",
                "trg_reviews_doctor_action_update",
            } <= set(review_triggers)
            hitl_event_triggers = (
                connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'hitl_events'")
                )
                .scalars()
                .all()
            )
            assert {
                "trg_hitl_events_event_type_insert",
                "trg_hitl_events_event_type_update",
            } <= set(hitl_event_triggers)
            hitl_session_triggers = (
                connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'hitl_sessions'")
                )
                .scalars()
                .all()
            )
            assert {
                "trg_hitl_sessions_domain_insert",
                "trg_hitl_sessions_domain_update",
            } <= set(hitl_session_triggers)
            study_triggers = (
                connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'studies'")
                )
                .scalars()
                .all()
            )
            assert {"trg_studies_domain_insert", "trg_studies_domain_update"} <= set(study_triggers)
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
            assert db.query(database.UserModel).filter_by(username="doctor").count() == 0
            quan_tri_vien = db.query(database.UserModel).filter_by(email="configured-admin@example.test").one()
            assert quan_tri_vien.roles == ["ADMIN", "DOCTOR"]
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
        with pytest.raises(RuntimeError, match="SQLite schema migration failed"):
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

    from backend.db import database

    db_path = tmp_path / "atomic-startup.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    monkeypatch.setattr(database, "engine", engine)

    def fail_migration(_connection):
        raise OSError("migration storage failure")

    monkeypatch.setattr(database, "_migrate_auth_email_schema_on_connection", fail_migration)
    try:
        with pytest.raises(RuntimeError, match="SQLite schema migration failed"):
            database.init_db()

        with engine.connect() as connection:
            tables = connection.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'")).scalars().all()
            assert tables == []
    finally:
        engine.dispose()


def test_init_db_preserves_legacy_patient_identity_values_without_rewriting(tmp_path, monkeypatch):
    import sqlite3

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session, sessionmaker

    from backend.db import database

    db_path = tmp_path / "legacy-patient-identities.sqlite3"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setenv("APP_PATIENT_PID_HMAC_SECRET", "migration-test-hmac-secret-at-least-32-bytes")
    monkeypatch.delenv("APP_DOCTOR_PASSWORD", raising=False)
    monkeypatch.delenv("APP_ADMIN_PASSWORD", raising=False)

    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "CREATE TABLE patients ("
            "id VARCHAR(36) PRIMARY KEY, anonymized_pid VARCHAR(64) UNIQUE NOT NULL, "
            "age_bucket VARCHAR(20), menopausal_status VARCHAR(20), created_at DATETIME)"
        )
    try:
        database.Base.metadata.create_all(engine, checkfirst=True)
        with sqlite3.connect(db_path) as connection:
            connection.execute(
                "INSERT INTO patients (id, anonymized_pid, age_bucket) VALUES (?, ?, ?)",
                ("legacy-patient", "SOURCE-PID-DO-NOT-RETAIN", "40-49"),
            )
            connection.execute(
                "INSERT INTO patients (id, anonymized_pid) VALUES (?, ?)",
                ("patient-without-source-id", ""),
            )
            connection.execute(
                "INSERT INTO patients (id, anonymized_pid) VALUES (?, ?)",
                ("legacy-synthetic-patient", "SYN-" + "A" * 32),
            )
            connection.execute(
                "INSERT INTO studies "
                "(id, patient_id, study_date, status, ovary_side, contralateral_status, review_revision) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("legacy-study", "legacy-patient", "2026-10-21", "WAITING", "RIGHT", "NOT_VISUALIZED", 0),
            )

        database.init_db()
        database.init_db()
        with Session(engine) as db:
            benh_nhan = db.get(database.PatientModel, "legacy-patient")
            study = db.get(database.StudyModel, "legacy-study")
            assert benh_nhan is not None
            assert benh_nhan.anonymized_pid == "SOURCE-PID-DO-NOT-RETAIN"
            assert benh_nhan.source_pid_hmac is None
            assert benh_nhan.legacy_source_pid_hmac is None
            assert benh_nhan.pid_hmac_key_id is None
            assert study is not None and study.patient_id == benh_nhan.id

            patient_without_id = db.get(database.PatientModel, "patient-without-source-id")
            legacy_synthetic = db.get(database.PatientModel, "legacy-synthetic-patient")
            assert patient_without_id is not None
            assert patient_without_id.anonymized_pid == ""
            assert patient_without_id.source_pid_hmac is None
            assert patient_without_id.legacy_source_pid_hmac is None
            assert patient_without_id.pid_hmac_key_id is None
            assert legacy_synthetic is not None
            assert legacy_synthetic.anonymized_pid == "SYN-" + "A" * 32
            assert legacy_synthetic.source_pid_hmac is None
            assert legacy_synthetic.legacy_source_pid_hmac is None

        with sqlite3.connect(db_path) as connection:
            persisted = connection.execute(
                "SELECT anonymized_pid, source_pid_hmac, legacy_source_pid_hmac, pid_hmac_key_id FROM patients"
            ).fetchall()
            assert ("SOURCE-PID-DO-NOT-RETAIN", None, None, None) in persisted

        monkeypatch.setenv("APP_PATIENT_PID_HMAC_SECRET", "rotated-migration-hmac-secret-at-least-32-bytes")
        database.init_db()
        with Session(engine) as db:
            benh_nhan = db.get(database.PatientModel, "legacy-patient")
            assert benh_nhan is not None
            assert benh_nhan.anonymized_pid == "SOURCE-PID-DO-NOT-RETAIN"
            assert benh_nhan.source_pid_hmac is None
            assert benh_nhan.legacy_source_pid_hmac is None
            assert benh_nhan.pid_hmac_key_id is None
    finally:
        engine.dispose()


def test_init_db_stops_when_legacy_patient_is_linked_across_facilities(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session, sessionmaker

    from backend.core.patient_identity import ma_bam_ma_benh_nhan, ma_khoa_pid_benh_nhan
    from backend.db import database

    db_path = tmp_path / "ambiguous-patient-identity.sqlite3"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setenv("APP_PATIENT_PID_HMAC_SECRET", "migration-test-hmac-secret-at-least-32-bytes")
    monkeypatch.delenv("APP_DOCTOR_PASSWORD", raising=False)
    monkeypatch.delenv("APP_ADMIN_PASSWORD", raising=False)

    try:
        database.Base.metadata.create_all(engine)
        source_pid = "LOCAL-LEGACY-AMBIGUOUS"
        with Session(engine) as db:
            facility_a = database.FacilityModel(id="FAC-LEGACY-A", facility_code="LEG-A", name="Legacy A")
            facility_b = database.FacilityModel(id="FAC-LEGACY-B", facility_code="LEG-B", name="Legacy B")
            db.add_all([facility_a, facility_b])
            db.add(
                database.PatientModel(
                    id="legacy-shared-patient",
                    anonymized_pid="SYN-" + "A" * 32,
                    source_pid_hmac=ma_bam_ma_benh_nhan(source_pid),
                    pid_hmac_key_id=ma_khoa_pid_benh_nhan(),
                    pid_hmac_scope_version=0,
                )
            )
            db.add_all(
                [
                    database.StudyModel(
                        id="legacy-study-a",
                        patient_id="legacy-shared-patient",
                        facility_id=facility_a.id,
                        study_date="2026-11-04",
                        status="PENDING",
                        ovary_side="LEFT",
                        contralateral_status="NOT_VISUALIZED",
                    ),
                    database.StudyModel(
                        id="legacy-study-b",
                        patient_id="legacy-shared-patient",
                        facility_id=facility_b.id,
                        study_date="2026-11-04",
                        status="PENDING",
                        ovary_side="LEFT",
                        contralateral_status="NOT_VISUALIZED",
                    ),
                ]
            )
            db.commit()

        with pytest.raises(RuntimeError, match="multiple facilities; reviewed reconciliation"):
            database.init_db()

        with Session(engine) as db:
            benh_nhan = db.get(database.PatientModel, "legacy-shared-patient")
            assert benh_nhan.source_pid_hmac == ma_bam_ma_benh_nhan(source_pid)
            assert benh_nhan.legacy_source_pid_hmac is None
            assert benh_nhan.facility_id is None
            assert db.get(database.StudyModel, "legacy-study-a").patient_id == benh_nhan.id
            assert db.get(database.StudyModel, "legacy-study-b").patient_id == benh_nhan.id
    finally:
        engine.dispose()


def test_init_db_does_not_infer_legacy_patient_facility_from_linked_study(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session, sessionmaker

    from backend.core.patient_identity import ma_bam_ma_benh_nhan, ma_khoa_pid_benh_nhan
    from backend.db import database

    db_path = tmp_path / "legacy-patient-facility-not-inferred.sqlite3"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setenv("APP_PATIENT_PID_HMAC_SECRET", "migration-test-hmac-secret-at-least-32-bytes")
    monkeypatch.delenv("APP_DOCTOR_PASSWORD", raising=False)
    monkeypatch.delenv("APP_ADMIN_PASSWORD", raising=False)

    try:
        database.Base.metadata.create_all(engine)
        source_pid = "LOCAL-LEGACY-SINGLE-FACILITY"
        with Session(engine) as db:
            co_so = database.FacilityModel(
                id="FAC-LEGACY-SINGLE",
                facility_code="LEG-SINGLE",
                name="Legacy single facility",
            )
            benh_nhan = database.PatientModel(
                id="legacy-single-patient",
                anonymized_pid="SYN-" + "A" * 32,
                source_pid_hmac=ma_bam_ma_benh_nhan(source_pid),
                pid_hmac_key_id=ma_khoa_pid_benh_nhan(),
                pid_hmac_scope_version=0,
            )
            study = database.StudyModel(
                id="legacy-single-study",
                patient_id=benh_nhan.id,
                facility_id=co_so.id,
                study_date="2026-11-04",
                status="PENDING",
                ovary_side="LEFT",
                contralateral_status="NOT_VISUALIZED",
            )
            db.add_all([co_so, benh_nhan, study])
            db.commit()

        database.init_db()

        with Session(engine) as db:
            benh_nhan = db.get(database.PatientModel, "legacy-single-patient")
            study = db.get(database.StudyModel, "legacy-single-study")
            assert benh_nhan is not None and benh_nhan.facility_id is None
            assert study is not None and study.facility_id == "FAC-LEGACY-SINGLE"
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
        db.add(database.PatientModel(id="patient", anonymized_pid="PID-FILENAME-PRIVACY"))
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
        db.execute(
            "INSERT INTO audit_logs (entity_name, entity_id, action_type, actor_id, details) VALUES (?, ?, ?, ?, ?)",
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
                for row in db.execute("SELECT filename FROM images UNION ALL SELECT details FROM audit_logs")
                for value in row
            )
            assert "PRIVATE_IDENTIFIER_SENTINEL" not in persisted
            assert json.loads(
                db.execute(
                    "SELECT details FROM audit_logs WHERE action_type='UPLOAD_IMAGE' ORDER BY id LIMIT 1"
                ).fetchone()[0]
            ) == {"dimensions": [512, 512], "study_id": "study"}
    finally:
        engine.dispose()
