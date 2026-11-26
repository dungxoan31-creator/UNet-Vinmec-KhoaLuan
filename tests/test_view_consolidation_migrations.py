"""Offline view consolidation: retire mirror views, then rebuild six canonical Vietnamese views."""

import re
import sqlite3
from pathlib import Path

import pytest

MIGRATIONS = Path(__file__).resolve().parents[1] / "backend" / "db" / "migrations"
CANONICAL = ["ban_danh_gia", "benh_nhan", "ca_khao_sat", "hinh_anh", "ket_qua_ai", "nhat_ky_kiem_toan"]
SENSITIVE = re.compile(r"national_id|phone|password|email|hmac|sha256|idempotency|rle|token", re.I)


def _sql(name: str) -> str:
    return (MIGRATIONS / f"20261123_{name}").read_text(encoding="utf-8")


def _views(connection):
    return sorted(row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'view'"))


def test_mirror_view_retirement_round_trips_and_aborts_on_unexpected_schema():
    connection = sqlite3.connect(":memory:")
    connection.executescript(_sql("mirror_views_retirement.down.sql"))
    restored = _views(connection)
    assert len(restored) == 26 and "nguoi_dung" in restored
    connection.executescript(_sql("mirror_views_retirement.up.sql"))
    assert _views(connection) == []

    # A database that differs from the captured one makes the strict DROP VIEW fail inside the transaction.
    connection.executescript(_sql("mirror_views_retirement.down.sql"))
    connection.execute('DROP VIEW "Ca khám"')
    with pytest.raises(sqlite3.OperationalError):
        connection.executescript(_sql("mirror_views_retirement.up.sql"))
    connection.rollback()
    assert len(_views(connection)) == 25


def _clinical_db():
    connection = sqlite3.connect(":memory:")
    down = _sql("canonical_views.down.sql")
    connection.executescript(
        """
        CREATE TABLE facilities (id TEXT PRIMARY KEY, name TEXT);
        CREATE TABLE users (id TEXT PRIMARY KEY, username TEXT, full_name TEXT, facility_id TEXT, email TEXT);
        CREATE TABLE patient_directory (id TEXT PRIMARY KEY, facility_id TEXT, display_name TEXT, birth_year INT,
            gender TEXT, is_active BOOLEAN, patient_code TEXT, phone TEXT, national_id_hmac TEXT, created_at DATETIME);
        CREATE TABLE studies (id TEXT PRIMARY KEY, patient_id TEXT, patient_directory_id TEXT, visit_no INT,
            study_date DATETIME, status TEXT, report_status TEXT, device_vendor TEXT, probe_type TEXT,
            ovary_side TEXT, clinical_indication TEXT, assignee_id TEXT, facility_id TEXT, is_demo BOOLEAN,
            created_at DATETIME);
        CREATE TABLE images (id TEXT PRIMARY KEY, study_id TEXT, filename TEXT, raw_path TEXT, laterality TEXT,
            quality_status TEXT, width INT, height INT, pixel_spacing_mm FLOAT, calibration_source TEXT,
            source_content_sha256 TEXT, created_at DATETIME);
        CREATE TABLE predictions (id TEXT PRIMARY KEY, image_id TEXT, model_version TEXT, confidence_score FLOAT,
            iqa_score FLOAT, inference_time_ms INT, raw_mask_rle TEXT, created_at DATETIME);
        CREATE TABLE reviews (id TEXT PRIMARY KEY, image_id TEXT, prediction_id TEXT, doctor_id TEXT,
            doctor_action TEXT, lesion_type TEXT, clinical_notes TEXT, max_diameter_mm FLOAT,
            ortho_diameter_mm FLOAT, total_area_cm2 FLOAT, time_spent_seconds INT,
            is_official_ground_truth BOOLEAN, verified_mask_rle TEXT, created_at DATETIME);
        CREATE TABLE audit_logs (id INTEGER PRIMARY KEY, entity_name TEXT, entity_id TEXT, action_type TEXT,
            actor_id TEXT, details JSON, timestamp DATETIME);
        INSERT INTO facilities VALUES ('F1', 'Vinmec A'), ('F2', 'Vinmec B');
        INSERT INTO users VALUES ('u1', 'bs.a', 'Bác sĩ A', 'F1', 'a@x'), ('u2', 'bs.b', 'Bác sĩ B', 'F2', 'b@x');
        INSERT INTO patient_directory VALUES ('d1', 'F1', 'Nguyễn A', 1990, 'female', 1, 'BN1', '090', 'h', NULL);
        INSERT INTO studies VALUES ('s1', 'p1', 'd1', 1, NULL, 'COMPLETED', 'APPROVED', NULL, NULL, 'L', NULL,
            'u1', 'F1', 0, NULL), ('s2', 'p1', 'd1', 2, NULL, 'WAITING', 'PENDING', NULL, NULL, 'R', NULL,
            NULL, 'F1', 0, NULL);
        INSERT INTO images VALUES ('i1', 's1', 'a.png', 'p', 'L', 'ACCEPTED', 1, 1, 0.1, 'DICOM', 'x', NULL);
        INSERT INTO predictions VALUES ('p1', 'i1', 'm1', 0.9, 0.8, 12, 'rle', NULL);
        INSERT INTO reviews VALUES ('r1', 'i1', 'p1', 'bs.a', 'MODIFIED', 'cyst', NULL, 20.0, 15.0, 3.1, 40, 0,
            'rle', NULL);
        INSERT INTO audit_logs VALUES (1, 'studies', 's1', 'SIGNOFF', 'bs.a', NULL, NULL),
            (2, 'studies', 's1', 'READ', 'u2', NULL, NULL), (3, 'system', '-', 'BOOT', 'system', NULL, NULL);
        """
    )
    # Pre-migration snake_case views, exactly as the rollback restores them.
    connection.executescript(down.split("DROP VIEW nhat_ky_kiem_toan;", 1)[1].replace("COMMIT;", ""))
    return connection


def test_canonical_views_follow_the_clinical_chain_with_facility_scope():
    with _clinical_db() as connection:
        before = _views(connection)
        connection.executescript(_sql("canonical_views.up.sql"))
        assert _views(connection) == CANONICAL

        for view in CANONICAL:
            columns = [row[1] for row in connection.execute(f"PRAGMA table_info({view})")]
            assert "ma_co_so" in columns, view
            assert not [c for c in columns if SENSITIVE.search(c)], view

        assert connection.execute("SELECT so_lan_kham, co_so FROM benh_nhan").fetchone() == (2, "Vinmec A")
        assert connection.execute(
            "SELECT ho_ten, bac_si_phu_trach, so_anh FROM ca_khao_sat WHERE ma_ca = 's1'"
        ).fetchone() == ("Nguyễn A", "Bác sĩ A", 1)
        assert connection.execute("SELECT ma_ca, ma_co_so FROM ket_qua_ai").fetchone() == ("s1", "F1")
        assert connection.execute("SELECT ma_ca, ma_du_doan FROM ban_danh_gia").fetchone() == ("s1", "p1")
        # Audit actors are stored as username or user id; unknown actors keep a NULL facility.
        assert connection.execute(
            "SELECT ma_nhat_ky, ma_co_so FROM nhat_ky_kiem_toan ORDER BY ma_nhat_ky"
        ).fetchall() == [(1, "F1"), (2, "F2"), (3, None)]

        connection.executescript(_sql("canonical_views.down.sql"))
        assert _views(connection) == before
