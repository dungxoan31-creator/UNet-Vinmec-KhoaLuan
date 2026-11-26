"""Offline SQLite pruning migration tests for 20261125_schema_pruning."""

from __future__ import annotations

import json
import re
import sqlite3

import pytest
from backend.db.schema_normalization import (
    ANH_XA_BANG_VIET_HOA,
    BANG_PRUNING,
    COT_PRUNING_20261125,
    LoiChuanHoa,
    _ddl_orm,
    ap_dung_pruning,
    can_pruning,
)


def _create_pre_pruning_sqlite(db_path) -> None:
    primary_keys = {
        "facilities": "facility_id", "users": "user_id", "user_role_grants": "user_role_grant_id",
        "pending_google_identity_links": "pending_google_identity_link_id", "patients": "patient_id",
        "visits": "visit_id", "visit_number_sequences": "visit_number_sequence_id", "images": "image_id",
        "pending_file_deletions": "pending_file_deletion_id", "predictions": "prediction_id",
        "reviews": "review_id", "audit_logs": "audit_log_id", "review_batches": "review_batch_id",
        "hitl_sessions": "hitl_session_id", "hitl_events": "hitl_event_id", "notifications": "notification_id",
        "case_leases": "visit_id", "region_assignment_batches": "request_id", "region_caliper_events": "request_id",
    }
    with sqlite3.connect(db_path, isolation_level=None) as conn:
        conn.execute("PRAGMA foreign_keys = OFF")
        indexes = []
        for table in ANH_XA_BANG_VIET_HOA:
            if table == "auth_rate_limits":
                continue
            temporary = f"{table}__legacy_fixture"
            ddl, table_indexes = _ddl_orm(table, temporary)
            ddl = re.sub(rf"(?i)(CREATE TABLE\s+){re.escape(temporary)}\b", rf"\g<1>{table}", ddl, count=1)
            ddl = re.sub(r"\bstudies\b", "visits", ddl)
            if table == "case_leases":
                ddl = re.sub(r"\bstudy_id\b", "visit_id", ddl)
            for parent, primary_key in primary_keys.items():
                ddl = re.sub(
                    rf"(?i)(REFERENCES\s+{re.escape(parent)}\s*\()\s*id\b",
                    rf"\g<1>{primary_key}",
                    ddl,
                )
            if table in primary_keys:
                ddl = re.sub(r"\bid\b", primary_keys[table], ddl)
            conn.execute(ddl)
            indexes.extend(re.sub(r"\bstudies\b", "visits", statement) for statement in table_indexes)
        for statement in indexes:
            conn.execute(statement)
        for table, columns in {
            "visits": {"study_date": "visit_date", "assignee_id": "assignee_user_id", "visit_updated_at": "updated_at"},
            "images": {"study_id": "visit_id"},
            "notifications": {"study_id": "visit_id", "recipient_id": "recipient_user_id"},
            "hitl_sessions": {"study_id": "visit_id"},
            "hitl_events": {"session_id": "hitl_session_id"},
            "reviews": {"ground_truth_confirmed_by": "ground_truth_confirmed_by_user_id"},
            "review_batches": {"study_id": "visit_id"},
            "audit_logs": {"timestamp": "created_at"},
            "region_assignment_batches": {"request_id": "assignment_request_id", "actor_id": "actor_user_id"},
            "region_caliper_events": {"request_id": "caliper_request_id", "actor_id": "actor_user_id"},
        }.items():
            for old, new in columns.items():
                conn.execute(f'ALTER TABLE "{table}" RENAME COLUMN "{old}" TO "{new}"')

    legacy_alters = (
        "ALTER TABLE users ADD COLUMN username VARCHAR(100)",
        "ALTER TABLE users ADD COLUMN password_hash VARCHAR(255)",
        "ALTER TABLE users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE users ADD COLUMN avatar VARCHAR(500)",
        "ALTER TABLE users ADD COLUMN tokens_revoked_at DATETIME",
        "ALTER TABLE patients ADD COLUMN birth_year INTEGER",
        "ALTER TABLE patients ADD COLUMN nationality VARCHAR(64)",
        "ALTER TABLE patients ADD COLUMN legacy_patient_id VARCHAR(64)",
        "ALTER TABLE patients ADD COLUMN anonymized_pid VARCHAR(64)",
        "ALTER TABLE patients ADD COLUMN source_pid_hmac VARCHAR(64)",
        "ALTER TABLE patients ADD COLUMN pid_hmac_key_id VARCHAR(32)",
        "ALTER TABLE patients ADD COLUMN pseudonym_created_at DATETIME",
        "ALTER TABLE visits ADD COLUMN legacy_visit_code VARCHAR(64)",
        "ALTER TABLE visits ADD COLUMN device_vendor VARCHAR(64)",
        "ALTER TABLE predictions ADD COLUMN uncertainty_map_png TEXT",
        "ALTER TABLE reviews ADD COLUMN is_official_ground_truth INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE notifications ADD COLUMN facility_id VARCHAR(36)",
        "ALTER TABLE notifications ADD COLUMN dedup_key VARCHAR(128)",
        "ALTER TABLE hitl_sessions ADD COLUMN participant_code VARCHAR(64)",
        "ALTER TABLE hitl_events ADD COLUMN event_id VARCHAR(64)",
        "ALTER TABLE region_caliper_events ADD COLUMN coordinate_space VARCHAR(32)",
        "ALTER TABLE region_caliper_events ADD COLUMN source_width INTEGER",
        "ALTER TABLE region_caliper_events ADD COLUMN source_height INTEGER",
        "CREATE TABLE active_learning_queue (id TEXT PRIMARY KEY, visit_id TEXT, image_id TEXT, sample TEXT)",
    )
    with sqlite3.connect(db_path, isolation_level=None) as conn:
        conn.execute("PRAGMA foreign_keys = OFF")
        for stmt in legacy_alters:
            conn.execute(stmt)
        conn.execute("PRAGMA foreign_keys = ON")


def test_pruning_migration_drops_legacy_schema_and_preserves_integrity(tmp_path):
    db_path = tmp_path / "pre-prune.sqlite3"
    _create_pre_pruning_sqlite(db_path)

    with sqlite3.connect(db_path, isolation_level=None) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(
        "INSERT INTO facilities (facility_id, facility_code, name, is_active, created_at) "
        "VALUES ('fac-1', 'FAC-1', 'Hospital 1', 1, CURRENT_TIMESTAMP)"
    )
    conn.execute(
        "INSERT INTO users (user_id, username, email, email_verified, full_name, facility_id, is_active, token_version, created_at) "
        "VALUES ('uid-doc-1', 'dr_prune', 'doc1@example.test', 1, 'BS. Prune', 'fac-1', 1, 1, CURRENT_TIMESTAMP)"
    )
    conn.execute(
        "INSERT INTO user_role_grants (user_role_grant_id, user_id, role, created_at) "
        "VALUES ('urg-1', 'uid-doc-1', 'DOCTOR', CURRENT_TIMESTAMP)"
    )
    conn.execute(
        "INSERT INTO patients (patient_id, facility_id, patient_code, display_name, birth_date, birth_year, nationality, "
        "anonymized_pid, version, is_active, created_at, updated_at) "
        "VALUES ('pat-1', 'fac-1', 'PID-001', 'Patient One', '1992-05-01', 1992, 'VN', 'ANON-1', 1, 1, "
        "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
    )
    conn.execute(
        "INSERT INTO visits (visit_id, patient_id, visit_no, is_demo, visit_date, status, report_status, "
        "ovary_side, contralateral_status, review_revision, facility_id, assignee_user_id, device_vendor, created_at) "
        "VALUES ('visit-1', 'pat-1', '000001', 0, '2026-11-20', 'WAITING', 'PENDING', 'LEFT', "
        "'NOT_VISUALIZED', 0, 'fac-1', 'uid-doc-1', 'GE', CURRENT_TIMESTAMP)"
    )
    conn.execute(
        "INSERT INTO images (image_id, visit_id, filename, laterality, raw_path, quality_status, width, height, created_at) "
        "VALUES ('img-1', 'visit-1', 'scan.png', 'L', 'scan.png', 'ACCEPTED', 512, 512, CURRENT_TIMESTAMP)"
    )
    conn.execute(
        "INSERT INTO predictions (prediction_id, image_id, raw_mask_rle, measurements, uncertainty_map_png, created_at) "
        "VALUES ('pred-1', 'img-1', '{}', '{}', 'base64-unused', CURRENT_TIMESTAMP)"
    )
    feedback = {
        "orads_score": "O-RADS 2",
        "morphologyDesc": "Nang đơn thùy",
        "review_source": "manual",
        "doctor_action": "ACCEPTED_RAW",
        "lesion_type": "CYST",
        "clinical_notes": "dup",
        "solid_component": False,
    }
    conn.execute(
        "INSERT INTO reviews (review_id, image_id, prediction_id, doctor_user_id, doctor_action, verified_mask_rle, "
        "lesion_type, clinical_notes, hitl_feedback, is_official_ground_truth, created_at) "
        "VALUES ('rev-1', 'img-1', 'pred-1', 'uid-doc-1', 'ACCEPTED_RAW', '{}', 'CYST', 'real note', ?, 0, CURRENT_TIMESTAMP)",
        (json.dumps(feedback),),
    )
    conn.execute(
        "INSERT INTO notifications (notification_id, recipient_user_id, visit_id, facility_id, event_type, title, message, dedup_key, created_at) "
        "VALUES ('notif-1', 'uid-doc-1', 'visit-1', 'fac-1', 'CASE_ASSIGNED', 'Assigned', 'Msg', 'dup-1', CURRENT_TIMESTAMP)"
    )
    conn.execute(
        "INSERT INTO hitl_sessions (hitl_session_id, visit_id, actor_id, participant_code, participant_role, data_origin, status, created_at) "
        "VALUES ('sess-1', 'visit-1', 'dr_prune', 'dr_prune', 'clinician', 'live', 'IN_PROGRESS', CURRENT_TIMESTAMP)"
    )
    conn.execute(
        "INSERT INTO hitl_events (hitl_event_id, event_id, hitl_session_id, task_id, image_id, actor_id, seq, event_type, "
        "client_utc, elapsed_ms, session_elapsed_ms, payload_hash, received_at) "
        "VALUES ('row-1', 'evt-canonical-1', 'sess-1', 'task-1', 'img-1', 'dr_prune', 1, 'EDIT_COMMITTED', "
        "'2026-11-25T00:00:00Z', 100, 100, ?, CURRENT_TIMESTAMP)",
        ("b" * 64,),
    )
    conn.execute(
        "INSERT INTO region_assignment_batches (assignment_request_id, review_id, actor_user_id, request_hash, review_revision, response_json, created_at) "
        "VALUES ('assign-1', 'rev-1', 'uid-doc-1', ?, 1, '{}', CURRENT_TIMESTAMP)",
        ("d" * 64,),
    )
    conn.execute(
        "INSERT INTO region_caliper_events (caliper_request_id, assignment_request_id, region_id, mask_sha256, label, "
        "measurement_revision, points_json, diameter_px, calibration_source, calibration_hash, "
        "coordinate_space, source_width, source_height, actor_user_id, request_hash, created_at) "
        "VALUES ('req-1', 'assign-1', 'reg-1', ?, 'D1', 1, '[[0,0],[10,0]]', 10.0, 'NONE', ?, "
        "'source', 512, 512, 'uid-doc-1', ?, CURRENT_TIMESTAMP)",
        ("0" * 64, "e" * 64, "a" * 64),
    )
    conn.execute(
        "INSERT INTO audit_logs (entity_name, entity_id, action_type, actor_id, details, created_at) "
        "VALUES ('study', 'visit-1', 'CLINICAL_CASE_READ', 'dr_prune', '{}', CURRENT_TIMESTAMP)"
    )
    conn.execute(
        "INSERT INTO audit_logs (entity_name, entity_id, action_type, actor_id, details, created_at) "
        "VALUES ('study', 'visit-1', 'CLINICAL_CASE_SIGNOFF', 'dr_prune', '{\"doctor_id\": \"uid-doc-1\"}', CURRENT_TIMESTAMP)"
    )
    conn.execute(
        "INSERT INTO active_learning_queue (id, visit_id, image_id, sample) VALUES ('alq-1', 'visit-1', 'img-1', '{}')"
    )

    assert can_pruning(conn) is True
    assert ap_dung_pruning(conn) is True
    assert can_pruning(conn) is False
    assert ap_dung_pruning(conn) is False

    assert conn.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='active_learning_queue'"
    ).fetchone() is None

    for table in BANG_PRUNING:
        cols = {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}
        assert not (cols & set(COT_PRUNING_20261125[table])), f"Pruned columns still present on {table}: {cols}"

    assert conn.execute("SELECT hitl_event_id FROM hitl_events").fetchall() == [("evt-canonical-1",)]
    assert conn.execute("SELECT actor_id FROM hitl_sessions WHERE hitl_session_id='sess-1'").fetchone() == ("uid-doc-1",)
    assert conn.execute(
        "SELECT actor_id FROM audit_logs WHERE action_type='CLINICAL_CASE_READ'"
    ).fetchone() == ("uid-doc-1",)
    assert conn.execute(
        "SELECT actor_id FROM audit_logs WHERE action_type='CLINICAL_CASE_SIGNOFF'"
    ).fetchone() == ("dr_prune",)

    raw_fb = conn.execute("SELECT hitl_feedback FROM reviews WHERE review_id='rev-1'").fetchone()[0]
    cleaned_fb = json.loads(raw_fb)
    assert cleaned_fb == {
        "orads": "O-RADS 2",
        "morphology_description": "Nang đơn thùy",
        "solid_component": False,
    }

    assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_pruning_aborts_on_duplicate_hitl_event_id(tmp_path):
    db_path = tmp_path / "dup-events.sqlite3"
    _create_pre_pruning_sqlite(db_path)

    with sqlite3.connect(db_path, isolation_level=None) as conn:
        conn.execute(
            "INSERT INTO facilities (facility_id, facility_code, name, is_active, created_at) "
            "VALUES ('fac-1', 'FAC-1', 'Hospital 1', 1, CURRENT_TIMESTAMP)"
        )
        conn.execute(
            "INSERT INTO visits (visit_id, visit_no, is_demo, visit_date, status, report_status, "
            "ovary_side, contralateral_status, review_revision, facility_id, created_at) "
            "VALUES ('visit-1', '000001', 0, '2026-11-20', 'WAITING', 'PENDING', 'LEFT', "
            "'NOT_VISUALIZED', 0, 'fac-1', CURRENT_TIMESTAMP)"
        )
        conn.execute(
            "INSERT INTO hitl_sessions (hitl_session_id, visit_id, actor_id, participant_role, data_origin, status, created_at) "
            "VALUES ('sess-1', 'visit-1', 'uid-doc-1', 'clinician', 'live', 'IN_PROGRESS', CURRENT_TIMESTAMP)"
        )
        for row_id, seq in (("r1", 1), ("r2", 2)):
            conn.execute(
                "INSERT INTO hitl_events (hitl_event_id, event_id, hitl_session_id, task_id, image_id, actor_id, seq, event_type, "
                "client_utc, elapsed_ms, session_elapsed_ms, payload_hash, received_at) "
                "VALUES (?, 'dup-evt', 'sess-1', 'task-1', 'img-1', 'uid-doc-1', ?, 'EDIT_COMMITTED', "
                "'2026-11-25T00:00:00Z', 10, 10, ?, CURRENT_TIMESTAMP)",
                (row_id, seq, "c" * 64),
            )

        with pytest.raises(LoiChuanHoa, match="Duplicate hitl_events.event_id"):
            ap_dung_pruning(conn)

        assert can_pruning(conn) is True
        assert conn.execute("SELECT COUNT(*) FROM hitl_events").fetchone() == (2,)
