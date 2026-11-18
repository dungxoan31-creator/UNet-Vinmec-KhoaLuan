"""Execute the manual SQL examples on synthetic, facility-separated records."""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.db.database import (
    Base,
    FacilityModel,
    ImageModel,
    PatientDirectoryModel,
    PredictionModel,
    ReviewModel,
    StudyModel,
)


def test_manual_queries_preserve_scope_latest_record_and_unknown_measurements():
    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add_all([FacilityModel(id=f, facility_code=f, name=f) for f in ("SQL-A", "SQL-B")])
            db.flush()
            db.add(PatientDirectoryModel(id="directory", facility_id="SQL-A", display_name="Synthetic"))
            db.flush()
            db.add_all(
                [
                    StudyModel(
                        id="study", facility_id="SQL-A", patient_directory_id="directory", study_date="2026-11-17"
                    ),
                    StudyModel(id="empty", facility_id="SQL-A", study_date="2026-11-17"),
                    StudyModel(id="foreign", facility_id="SQL-B", study_date="2026-11-17"),
                ]
            )
            db.flush()
            db.add_all(
                [
                    ImageModel(id=i, study_id="study", filename=i, raw_path="synthetic-only", laterality=side)
                    for i, side in (("left", "L"), ("right", "R"))
                ]
            )
            db.flush()
            now = datetime.now(UTC)
            db.add_all(
                [
                    PredictionModel(id=p, image_id="left", raw_mask_rle={}, measurements={}, created_at=at)
                    for p, at in (("reviewed-prediction", now), ("latest-prediction", now + timedelta(seconds=1)))
                ]
            )
            db.flush()
            db.add(
                ReviewModel(
                    id="review",
                    image_id="left",
                    prediction_id="reviewed-prediction",
                    doctor_action="MODIFIED",
                    verified_mask_rle={},
                    max_diameter_mm=None,
                    hitl_feedback={"orads": "O-RADS 0", "measurement_context": {"calibration_source": "NONE"}},
                )
            )
            db.commit()

        sql = (Path(__file__).resolve().parents[1] / "database_queries.sql").read_text(encoding="utf-8")
        results, statement = [], ""
        with engine.connect() as connection:
            for line in sql.splitlines(keepends=True):
                statement += line
                if sqlite3.complete_statement(statement):
                    results.append(connection.exec_driver_sql(statement, {"facility_id": "SQL-A"}).mappings().all())
                    statement = ""
        assert len(results) == 13
        assert {row["visit_no"] for row in results[1]} == {"000001", "000002"}
        assert {row["laterality"] for row in results[2]} == {"L", "R"}
        left = next(row for row in results[3] if row["image_id"] == "left")
        assert left["latest_prediction_id"] == "latest-prediction"
        assert left["reviewed_prediction_id"] == "reviewed-prediction"
        measurement = next(row for row in results[4] if row["image_id"] == "left")
        assert measurement["max_diameter_mm"] is None
        assert measurement["orads"] == "O-RADS 0"
        assert measurement["review_calibration_source"] == "NONE"
        assert [row["id"] for row in results[5]] == ["empty"]
        assert [row["image_id"] for row in results[6]] == ["right"]
        assert results[11] == []  # foreign_key_check
        assert results[12] == []  # duplicate business identifiers
    finally:
        engine.dispose()
