"""Retiring the public study code preserves Visit numbers and linked rows."""

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect, text

from backend.db import database
from backend.db.database import StudyModel
from backend.schemas.schemas import CaseSearchRequest, CreateCaseRequest


def test_migration_drops_code_and_preserves_visit_demo_flag_and_links():
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys = ON")
        conn.exec_driver_sql("BEGIN")
        conn.exec_driver_sql("CREATE TABLE studies (id TEXT PRIMARY KEY, visit_no TEXT UNIQUE, study_code TEXT)")
        conn.exec_driver_sql(
            "INSERT INTO studies VALUES ('legacy', '000008', 'STD-DEMO-9999'), ('real', '000001', 'STD-261114-1B55')"
        )
        conn.exec_driver_sql("CREATE TABLE images (study_id TEXT REFERENCES studies(id))")
        conn.exec_driver_sql("INSERT INTO images VALUES ('legacy')")
        conn.exec_driver_sql("CREATE VIEW ca_khao_sat AS SELECT id AS ma_ca, visit_no AS so_luot_kham FROM studies")
        conn.exec_driver_sql("CREATE VIEW old_image_view AS SELECT obsolete_column FROM images")

        database._retire_study_code(conn)
        database._retire_study_code(conn)
        assert "study_code" not in {c["name"] for c in inspect(conn).get_columns("studies")}
        assert conn.execute(text("SELECT id, visit_no, is_demo FROM studies ORDER BY id")).all() == [
            ("legacy", "000008", 1),
            ("real", "000001", 0),
        ]
        assert conn.exec_driver_sql("SELECT * FROM images").all() == [("legacy",)]
        assert conn.exec_driver_sql("SELECT so_luot_kham FROM ca_khao_sat WHERE ma_ca='real'").scalar_one() == "000001"
        assert conn.exec_driver_sql("SELECT count(*) FROM sqlite_schema WHERE name='old_image_view'").scalar_one() == 1
        assert conn.exec_driver_sql("PRAGMA writable_schema").scalar_one() == 0
        assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    engine.dispose()


def test_visit_number_remains_server_owned():
    assert "study_code" not in StudyModel.__table__.columns
    assert "study_code" not in CreateCaseRequest.model_fields
    assert CaseSearchRequest(sort="visit_no").sort == "visit_no"
    for field in ("study_code", "visit_no"):
        with pytest.raises(ValidationError):
            CreateCaseRequest(study_date="2026-11-15", **{field: "000001"})
