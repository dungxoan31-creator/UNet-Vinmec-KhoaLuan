"""Contract tests for the 2026-11-24 schema normalization (up, refusals, rollback, derived facts)."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.db import schema_normalization as migration
from backend.db.database import (
    Base,
    FacilityModel,
    HITLEventModel,
    HITLSessionModel,
    ImageModel,
    NotificationModel,
    PatientModel,
    PredictionModel,
    RegionAssignmentBatchModel,
    ReviewModel,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
)

LEGACY_DDL = Path(__file__).parent / "fixtures" / "schema_pre_20261124.sql"
NOW = "2026-11-20 08:00:00"


def _legacy_db(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, isolation_level=None)
    conn.executescript(LEGACY_DDL.read_text(encoding="utf-8"))
    conn.execute("PRAGMA foreign_keys = ON")
    rows = {
        "facilities": [("F1", "FAC-1", "Facility One", 1, None, NOW), ("F2", "FAC-2", "Facility Two", 1, None, NOW)],
    }
    conn.executemany("INSERT INTO facilities VALUES (?,?,?,?,?,?)", rows["facilities"])
    conn.executemany(
        "INSERT INTO users (id, username, email, email_verified, full_name, role, department, title, hospital, "
        "facility_id, is_active, must_change_password, token_version, created_at, is_global_admin) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            ("u-admin", "admin", "admin@example.test", 1, "Admin", "ADMIN", "", "", "Chưa cấu hình", None, 1, 0, 1, NOW, 1),
            ("u-doc", "doc", "doc@example.test", 1, "Doctor", "DOCTOR", "", "", None, "F1", 1, 0, None, None, 0),
            ("u-legacy", "legacy", None, 0, "Legacy Doctor", "DOCTOR", "", "", "Old Hospital", "F2", 1, 0, 1, NOW, 0),
        ],
    )
    conn.executemany(
        "INSERT INTO user_role_grants VALUES (?,?,?,?)",
        [("g1", "u-admin", "ADMIN", NOW), ("g2", "u-admin", "DOCTOR", NOW), ("g3", "u-doc", "DOCTOR", NOW)],
    )
    conn.execute(
        "INSERT INTO patients (id, anonymized_pid, source_pid_hmac, pid_hmac_key_id, age_bucket, menopausal_status, "
        "created_at, legacy_source_pid_hmac, pid_hmac_scope_version, facility_id) VALUES "
        "('p1', 'SYN-PID-1', ?, 'k1', '<=30', 'PRE', ?, NULL, 1, 'F1')",
        ("a" * 64, NOW),
    )
    conn.execute(
        "INSERT INTO studies (id, patient_id, visit_no, study_date, report_status, ovary_side, contralateral_status, "
        "review_revision, facility_id, assignee_id, created_at, patient_age, menopausal_status, status) VALUES "
        "('s1', 'p1', '000001', '2026-11-20', 'ANALYZED', 'LEFT', 'NORMAL', 1, 'F1', 'u-doc', ?, '25', 'PRE', "
        "'IN_PROGRESS')",
        (NOW,),
    )
    conn.execute(
        "INSERT INTO images (id, study_id, filename, laterality, raw_path, quality_status, created_at) "
        "VALUES ('i1', 's1', 'a.png', 'L', 'x/a.png', 'ACCEPTED', ?)",
        (NOW,),
    )
    conn.execute(
        "INSERT INTO predictions (id, image_id, raw_mask_rle, measurements, created_at) VALUES ('pr1','i1','{}','{}',?)",
        (NOW,),
    )
    conn.execute(
        "INSERT INTO reviews (id, image_id, prediction_id, doctor_id, doctor_action, verified_mask_rle, created_at) "
        "VALUES ('r1', 'i1', 'pr1', 'doc', 'ACCEPTED_RAW', '{}', ?)",
        (NOW,),
    )
    conn.executemany(
        "INSERT INTO notifications (id, recipient_id, facility_id, study_id, event_type, title, message, is_read, "
        "read_at, created_at, dedup_key) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [
            ("n1", "u-doc", "F1", "s1", "CASE_ASSIGNED", "t", "m", 1, NOW, NOW, "d1"),
            ("n2", "u-doc", "F1", "s1", "CASE_ASSIGNED", "t", "m", 0, None, NOW, "d2"),
        ],
    )
    conn.execute(
        "INSERT INTO hitl_sessions (id, study_id, actor_id, participant_code, participant_role, data_origin, status, "
        "created_at) VALUES ('hs1', 's1', 'doc', 'P1', 'clinician', 'live', 'IN_PROGRESS', ?)",
        (NOW,),
    )
    conn.execute(
        "INSERT INTO hitl_events (id, event_id, session_id, task_id, image_id, prediction_id, seq, event_type, "
        "client_utc, elapsed_ms, session_elapsed_ms, payload_hash, payload, actor_id, received_at) VALUES "
        "('he1', 'ev1', 'hs1', 't1', 'i1', 'pr1', 1, 'SESSION_START', ?, 0, 0, ?, '{}', 'doc', ?)",
        (NOW, "b" * 64, NOW),
    )
    conn.execute(
        "INSERT INTO region_assignment_batches VALUES ('ra1', 's1', 'i1', 'r1', 'u-doc', ?, 2, '{}', ?)",
        ("c" * 64, NOW),
    )
    conn.execute(
        "INSERT INTO region_caliper_events (request_id, assignment_request_id, study_id, image_id, review_id, "
        "region_id, review_revision, mask_sha256, label, measurement_revision, coordinate_space, points_json, "
        "source_width, source_height, diameter_px, diameter_mm, pixel_spacing_mm, calibration_source, "
        "calibration_hash, actor_id, request_hash, created_at) VALUES ('rc1', 'ra1', 's1', 'i1', 'r1', 'reg1', 2, "
        "?, 'D1', 1, 'source_px', '[]', 512, 512, 10.0, 1.0, 0.1, 'DICOM', ?, 'u-doc', ?, ?)",
        ("d" * 64, "e" * 64, "f" * 64, NOW),
    )
    return conn


def _schema(conn):
    return sorted(conn.execute("SELECT type, name FROM sqlite_master WHERE sql IS NOT NULL").fetchall())


def _rows(conn, table):
    cols = [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')]
    return cols, sorted(conn.execute(f'SELECT * FROM "{table}"').fetchall(), key=repr)


def _cols(conn, table):
    return {r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')}


def test_rollback_restores_view_triggers(tmp_path):
    with closing(_legacy_db(tmp_path / "before.db")) as conn, closing(sqlite3.connect(":memory:")) as backup:
        conn.execute("CREATE VIEW visit_compat AS SELECT id FROM studies")
        conn.execute(
            "CREATE TRIGGER compat_delete INSTEAD OF DELETE ON visit_compat "
            "BEGIN SELECT RAISE(ABORT, 'read only'); END"
        )
        conn.backup(backup)

        assert migration.ap_dung_chuan_hoa(conn)
        migration.ha_cap_chuan_hoa(conn, backup)
        assert _schema(conn) == _schema(backup)
        assert conn.execute("SELECT id FROM visit_compat").fetchall() == [("s1",)]
        with pytest.raises(sqlite3.IntegrityError, match="read only"):
            conn.execute("DELETE FROM visit_compat WHERE id='s1'")


def test_up_drops_redundant_facts_and_keeps_every_row(tmp_path):
    conn = _legacy_db(tmp_path / "legacy.db")
    before = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in migration.BANG_TAI_TAO}

    assert migration.ap_dung_chuan_hoa(conn) is True

    assert not _cols(conn, "users") & {"role", "is_global_admin", "hospital"}
    assert not _cols(conn, "patients") & {"legacy_source_pid_hmac", "pid_hmac_scope_version", "age_bucket",
                                          "menopausal_status"}
    assert "is_read" not in _cols(conn, "notifications")
    assert "actor_id" in _cols(conn, "hitl_events")  # not derivable: ADMIN may act in another session
    assert not _cols(conn, "region_caliper_events") & {"study_id", "image_id", "review_id", "review_revision"}
    assert conn.execute("SELECT 1 FROM sqlite_master WHERE name='manual_mask_drafts'").fetchone() is None
    names = {name for _type, name in _schema(conn)}
    assert not names & set(migration.TRIGGER_NGHI_HUU)
    assert not names & set(migration.INDEX_NGHI_HUU)
    assert {"trg_images_active_limit_insert", "trg_images_lineage_immutable", "uq_images_replacement_target"} <= names
    assert {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in migration.BANG_TAI_TAO} == before
    # The legacy-only DOCTOR role became a grant; nobody gained ADMIN.
    assert conn.execute("SELECT role FROM user_role_grants WHERE user_id='u-legacy'").fetchall() == []
    assert conn.execute("SELECT user_id FROM user_role_grants WHERE role='ADMIN'").fetchall() == [("u-admin",)]
    assert conn.execute("SELECT token_version FROM users WHERE id='u-doc'").fetchone() == (1,)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert migration.can_chuan_hoa(conn) is False
    assert migration.ap_dung_chuan_hoa(conn) is False  # idempotent


def test_rollback_restores_schema_and_every_value(tmp_path):
    with closing(_legacy_db(tmp_path / "legacy.db")) as conn, closing(sqlite3.connect(tmp_path / "original.db")) as backup:
        schema_sql = "SELECT type, name, sql FROM sqlite_schema WHERE sql IS NOT NULL ORDER BY type, name"
        table_sql = """SELECT name FROM sqlite_schema
            WHERE type='table' AND name <> 'audit_logs' AND name NOT LIKE 'sqlite_%'"""
        schema_before = conn.execute(schema_sql).fetchall()
        data_before = {table: _rows(conn, table) for (table,) in conn.execute(table_sql)}
        conn.backup(backup)
        assert migration.ap_dung_chuan_hoa(conn)
        schema_up = conn.execute(schema_sql).fetchall()
        data_up = {table: _rows(conn, table) for (table,) in conn.execute(table_sql)}
        migration.ha_cap_chuan_hoa(conn, backup)
        assert conn.execute(schema_sql).fetchall() == schema_before
        assert {table: _rows(conn, table) for (table,) in conn.execute(table_sql)} == data_before
        assert conn.execute("SELECT action_type FROM audit_logs ORDER BY id").fetchall() == [
            ("SCHEMA_MIGRATION_UP",), ("SCHEMA_MIGRATION_DOWN",),
        ]
        with pytest.raises(migration.LoiChuanHoa):
            migration.ha_cap_chuan_hoa(conn, backup)
        assert migration.ap_dung_chuan_hoa(conn)
        assert conn.execute(schema_sql).fetchall() == schema_up
        assert {table: _rows(conn, table) for (table,) in conn.execute(table_sql)} == data_up
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize(
    ("damage", "reason"),
    [
        ("UPDATE notifications SET read_at = NULL WHERE id = 'n1'", "is_read disagrees"),
        ("UPDATE users SET is_global_admin = 1 WHERE id = 'u-doc'", "is_global_admin disagrees"),
        ("UPDATE users SET role = 'BS' WHERE id = 'u-legacy'", "non-canonical"),
        ("DELETE FROM user_role_grants WHERE role = 'ADMIN'; UPDATE users SET is_global_admin = 0; "
         "UPDATE users SET role = 'ADMIN' WHERE id IN ('u-admin', 'u-legacy')", "several users carry the legacy ADMIN"),
        ("UPDATE patients SET legacy_source_pid_hmac = 'x' WHERE id = 'p1'", "legacy_source_pid_hmac"),
        ("UPDATE patients SET pid_hmac_scope_version = 0 WHERE id = 'p1'", "pre-facility HMAC"),
        ("ALTER TABLE patients ADD COLUMN unexpected TEXT", "unmapped columns"),
        ("ALTER TABLE studies ADD COLUMN unexpected TEXT", "unmapped columns"),
        ("UPDATE patients SET facility_id = NULL WHERE id = 'p1'", "missing facility"),
        ("INSERT INTO patient_directory (id, facility_id, display_name, birth_year, birth_date, created_at, "
         "updated_at) VALUES ('d1', 'F1', 'Synthetic', 1990, '1991-02-03', '2026-11-20', '2026-11-20')",
         "birth_year disagrees"),
        ("INSERT INTO manual_mask_drafts VALUES ('d1','q1','s1','i1',1,0,'u-doc','MANUAL_NO_AI','{}','2026-11-20')",
         "retired table manual_mask_drafts"),
        ("INSERT INTO images (id, study_id, filename, raw_path, created_at) VALUES "
         "('i2','s1','b.png','x/b','2026-11-20'), ('i3','s1','c.png','x/c','2026-11-20')", "more than two active"),
    ],
)
def test_up_refuses_instead_of_losing_or_inventing_data(tmp_path, damage, reason):
    conn = _legacy_db(tmp_path / "legacy.db")
    conn.executescript(damage)
    schema_before = _schema(conn)

    with pytest.raises(migration.LoiChuanHoa, match=reason):
        migration.ap_dung_chuan_hoa(conn)

    assert _schema(conn) == schema_before
    assert "role" in _cols(conn, "users")


def test_startup_requires_offline_consolidation(tmp_path, monkeypatch):
    conn = _legacy_db(tmp_path / "legacy.db")
    before = migration._fingerprint(conn)
    monkeypatch.setenv("APP_SCHEMA_AUTO_MIGRATE", migration.MA_MIGRATION)
    with pytest.raises(migration.LoiChuanHoa, match="apply_schema_normalization"):
        migration.ap_dung_chuan_hoa_khi_khoi_dong(conn)
    assert migration._fingerprint(conn) == before


def test_migration_rejects_unresolved_view_dependency(tmp_path):
    conn = _legacy_db(tmp_path / "legacy.db")
    conn.execute("CREATE VIEW custom_directory AS SELECT id FROM patient_directory")
    before = migration._fingerprint(conn)
    with pytest.raises(migration.LoiChuanHoa, match="custom_directory"):
        migration.ap_dung_chuan_hoa(conn)
    assert migration._fingerprint(conn) == before


def test_normalized_database_enforces_rules_formerly_held_by_triggers(tmp_path):
    conn = _legacy_db(tmp_path / "legacy.db")
    migration.ap_dung_chuan_hoa(conn)

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conn.execute("UPDATE images SET laterality = 'X' WHERE id = 'i1'")
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conn.execute("UPDATE studies SET report_status = 'DONE' WHERE id = 's1'")
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conn.execute("UPDATE reviews SET doctor_action = 'MAYBE' WHERE id = 'r1'")
    with pytest.raises(sqlite3.IntegrityError, match="NOT NULL"):
        conn.execute("UPDATE studies SET facility_id = NULL WHERE id = 's1'")

    conn.execute("INSERT INTO images (id, study_id, filename, raw_path, created_at) VALUES ('i2','s1','b','x',?)", (NOW,))
    with pytest.raises(sqlite3.IntegrityError, match="at most two active images"):
        conn.execute("INSERT INTO images (id, study_id, filename, raw_path, created_at) VALUES ('i3','s1','c','x',?)",
                     (NOW,))
    with pytest.raises(sqlite3.IntegrityError, match="NEEDS_REUPLOAD"):
        conn.execute("INSERT INTO images (id, study_id, filename, raw_path, replaces_image_id, created_at) "
                     "VALUES ('i3','s1','c','x','i1',?)", (NOW,))
    conn.execute("UPDATE images SET quality_status = 'NEEDS_REUPLOAD' WHERE id = 'i1'")
    conn.execute("INSERT INTO images (id, study_id, filename, raw_path, replaces_image_id, created_at) "
                 "VALUES ('i3','s1','c','x','i1',?)", (NOW,))
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        conn.execute("UPDATE images SET replaces_image_id = NULL WHERE id = 'i3'")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE|NEEDS_REUPLOAD"):
        conn.execute("INSERT INTO images (id, study_id, filename, raw_path, replaces_image_id, created_at) "
                     "VALUES ('i4','s1','d','x','i1',?)", (NOW,))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        conn.execute("UPDATE region_caliper_events SET actor_id = 'nobody' WHERE request_id = 'rc1'")


def test_derived_attributes_read_the_single_source(tmp_path):
    db_path = tmp_path / "legacy.db"
    _legacy_db(db_path)
    with sqlite3.connect(db_path, isolation_level=None) as conn:
        migration.ap_dung_chuan_hoa(conn)
        conn.execute("ALTER TABLE studies RENAME TO visits")
        for table in ("images", "notifications", "case_leases", "review_batches", "hitl_sessions"):
            conn.execute(f"ALTER TABLE {table} RENAME COLUMN study_id TO visit_id")
        migration.ap_dung_pruning(conn)
        migration.ap_dung_viet_hoa_toan_dien(conn)
        migration.ap_dung_chuan_hoa_ten_khoa_chinh(conn)
    engine = create_engine(f"sqlite:///{db_path}")
    with Session(engine) as db:
        admin, doctor, legacy = (db.get(UserModel, key) for key in ("u-admin", "u-doc", "u-legacy"))
        assert (admin.role, admin.is_global_admin) == ("ADMIN", True)
        assert (doctor.role, doctor.is_global_admin) == ("DOCTOR", False)
        assert legacy.role is None
        assert doctor.hospital == "Facility One" and admin.hospital is None
        assert {u.id for u in db.query(UserModel).filter(UserModel.is_global_admin)} == {"u-admin"}
        assert {u.id for u in db.query(UserModel).filter(UserModel.role == "DOCTOR")} == {"u-doc"}
        assert {n.id for n in db.query(NotificationModel).filter(NotificationModel.is_read)} == {"n1"}
        assert db.get(NotificationModel, "n2").is_read is False
        assert db.get(HITLEventModel, "he1").actor_id == "doc"
        batch = db.query(RegionAssignmentBatchModel).filter_by(study_id="s1", image_id="i1").one()
        assert (batch.study_id, batch.image_id) == ("s1", "i1")
        with pytest.raises(ValueError, match="Revoke the ADMIN grant"):
            admin.is_global_admin = False
    engine.dispose()


def test_role_assignment_writes_a_grant_not_a_column(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'fresh.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(FacilityModel(id="F1", facility_code="F-1", name="Facility One", is_active=True))
        user = UserModel(id="u1", full_name="User One", facility_id="F1", role="DOCTOR")
        db.add(user)
        db.commit()
        assert [(g.user_id, g.role) for g in db.query(UserRoleGrantModel)] == [("u1", "DOCTOR")]
        # An explicit grant written in the same transaction is not duplicated.
        other = UserModel(id="u2", full_name="User Two", facility_id="F1", role="DOCTOR")
        db.add(other)
        db.flush()
        db.add(UserRoleGrantModel(user_id="u2", role="DOCTOR"))
        db.commit()
        assert db.query(UserRoleGrantModel).filter_by(user_id="u2").count() == 1
        with pytest.raises(ValueError):
            user.role = "BS"
    engine.dispose()


def test_fresh_schema_has_no_retired_objects(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'fresh.db'}")
    Base.metadata.create_all(engine)
    raw = engine.raw_connection()
    try:
        assert migration.can_chuan_hoa(raw.driver_connection) is False
    finally:
        raw.close()
        engine.dispose()
    assert {"ca_kham_id", "hinh_anh_id"}.isdisjoint(RegionAssignmentBatchModel.__table__.columns.keys())
    assert "nguoi_thao_tac_id" in HITLEventModel.__table__.columns.keys()
    assert {"role", "is_global_admin", "hospital"}.isdisjoint(UserModel.__table__.columns.keys())
    assert StudyModel.__table__.c.co_so_y_te_id.nullable is False
    assert PatientModel.__table__.c.co_so_y_te_id.nullable is False
    for model in (ImageModel, PredictionModel, ReviewModel, HITLSessionModel):
        assert model.__table__ is not None


def test_startup_refuses_a_pseudonym_shared_across_facilities(tmp_path):
    conn = _legacy_db(tmp_path / "cross.db")
    conn.execute("UPDATE studies SET facility_id='F2' WHERE id='s1'")
    with pytest.raises(migration.LoiChuanHoa, match="cross-facility"):
        migration.ap_dung_chuan_hoa(conn)


def test_patient_identity_union_and_study_links(tmp_path):
    conn = _legacy_db(tmp_path / "legacy.db")
    conn.execute("INSERT INTO patients (id, anonymized_pid, facility_id) VALUES ('p2','PSEUDONYM-2','F1')")
    conn.executemany(
        "INSERT INTO patient_directory (id, facility_id, display_name, created_at, updated_at) VALUES (?,'F1','Name',?,?)",
        [("d1", NOW, NOW), ("d2", NOW, NOW)],
    )
    conn.execute("UPDATE studies SET patient_directory_id='d1' WHERE id='s1'")
    migration.ap_dung_chuan_hoa(conn)
    assert conn.execute("SELECT id, display_name FROM patients ORDER BY id").fetchall() == [
        ("d1", "Name"), ("d2", "Name"), ("p2", None),
    ]
    assert conn.execute("SELECT patient_id FROM studies WHERE id='s1'").fetchone() == ("d1",)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        conn.execute("UPDATE studies SET facility_id='F2' WHERE id='s1'")
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        conn.execute("DELETE FROM patients WHERE id='d1'")
    with pytest.raises(sqlite3.IntegrityError, match="snapshots are immutable"):
        conn.execute("UPDATE region_assignment_batches SET review_revision=3 WHERE request_id='ra1'")
    assert "SYN-PID-1" not in conn.execute("SELECT details FROM audit_logs").fetchone()[0]


@pytest.mark.parametrize("sql", [
    "INSERT INTO patients (id, facility_id) VALUES ('p-new','F1')",
    "INSERT INTO studies (id, facility_id, study_date, ovary_side, contralateral_status, review_revision) "
    "VALUES ('s-new','F1','2026-11-20','UNKNOWN','UNKNOWN',0)",
    "UPDATE patients SET display_name='Updated' WHERE id='p1'",
    "DELETE FROM user_role_grants WHERE user_id='u-admin' AND role='DOCTOR'",
    "UPDATE region_caliper_events SET diameter_mm=9 WHERE request_id='rc1'",
    "UPDATE reviews SET doctor_user_id='u-admin' WHERE id='r1'",
])
def test_rollback_refuses_after_new_clinical_or_authority_writes(tmp_path, sql):
    conn = _legacy_db(tmp_path / "legacy.db")
    with sqlite3.connect(tmp_path / "original.db") as backup:
        conn.backup(backup)
        migration.ap_dung_chuan_hoa(conn)
        conn.execute(sql)
        changed = migration._fingerprint(conn)
        with pytest.raises(migration.LoiChuanHoa, match="changed since normalization"):
            migration.ha_cap_chuan_hoa(conn, backup)
        assert migration._fingerprint(conn) == changed


def test_failure_during_patient_rebuild_is_atomic(tmp_path, monkeypatch):
    conn = _legacy_db(tmp_path / "legacy.db")
    digest = migration._fingerprint(conn)
    original = migration._merge_patients

    def interrupted(connection):
        original(connection)
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(migration, "_merge_patients", interrupted)
        with pytest.raises(KeyboardInterrupt):
            migration.ap_dung_chuan_hoa(conn)
    assert migration._fingerprint(conn) == digest
    assert conn.execute("PRAGMA foreign_keys").fetchone() == (1,)
    assert migration.ap_dung_chuan_hoa(conn)


def test_patient_link_refuses_non_bijective_evidence(tmp_path):
    conn = _legacy_db(tmp_path / "legacy.db")
    conn.executemany(
        "INSERT INTO patient_directory (id, facility_id, display_name, created_at, updated_at) "
        "VALUES (?,'F1','Synthetic',?,?)", [("d1", NOW, NOW), ("d2", NOW, NOW)],
    )
    conn.execute("UPDATE studies SET patient_directory_id='d1' WHERE id='s1'")
    conn.execute(
        "INSERT INTO studies (id, patient_id, patient_directory_id, study_date, report_status, "
        "ovary_side, contralateral_status, review_revision, facility_id, created_at, status) "
        "VALUES ('s2','p1','d2','2026-11-20','PENDING','LEFT','NORMAL',0,'F1',?,'WAITING')", (NOW,),
    )
    before = migration._fingerprint(conn)
    with pytest.raises(migration.LoiChuanHoa, match="non-bijective"):
        migration.ap_dung_chuan_hoa(conn)
    assert migration._fingerprint(conn) == before
