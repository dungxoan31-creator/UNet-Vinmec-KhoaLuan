"""Authorization, atomic case creation, and bounded case-list queries."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.routers import cases
from backend.app.security import create_access_token
from backend.db.database import (
    AuditLogModel,
    Base,
    FacilityModel,
    ImageModel,
    PatientModel,
    PredictionModel,
    ReviewModel,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
    lay_db,
)
from backend.schemas.schemas import CreateCaseRequest


def test_retired_case_delete_preserves_existing_data(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-only-case-delete-signing-key-1234567890")
    engine = create_engine(f"sqlite:///{tmp_path / 'roles.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all(
            [
                UserModel(id="doctor", full_name="Doctor", role="DOCTOR"),
                UserModel(id="admin", full_name="Admin", role="ADMIN"),
                UserRoleGrantModel(user_id="doctor", role="DOCTOR"),
                UserRoleGrantModel(user_id="admin", role="ADMIN"),
                PatientModel(id="patient", display_name="PID-DELETE", patient_code="PID-DELETE"),
                StudyModel(id="study", patient_id="patient", study_date="2026-10-11"),
            ]
        )
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    try:
        with TestClient(app) as client:
            assert client.delete("/api/cases/study").status_code == 405
            doctor_headers = {"Authorization": f"Bearer {create_access_token({'sub': 'doctor', 'uid': 'doctor'})}"}
            assert client.delete("/api/cases/study", headers=doctor_headers).status_code == 405
            with Session(engine) as db:
                assert db.get(StudyModel, "study") is not None
            admin_headers = {"Authorization": f"Bearer {create_access_token({'sub': 'admin', 'uid': 'admin'})}"}
            assert client.delete("/api/cases/study", headers=admin_headers).status_code == 405
            with Session(engine) as db:
                assert db.get(StudyModel, "study") is not None
                assert db.query(AuditLogModel).filter_by(action_type="CLINICAL_CASE_DELETE").count() == 0
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_failed_study_insert_rolls_back_new_patient(tmp_path):
    from fastapi import HTTPException

    from backend.app.routers import patient_directory
    from backend.schemas.schemas import PatientDirectoryCreateRequest

    engine = create_engine(f"sqlite:///{tmp_path / 'atomic.db'}")
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        db.add(FacilityModel(id="FAC-ATOMIC", facility_code="FAC-ATOMIC", name="Atomic Facility", is_active=True))
        doctor = UserModel(
            id="test-doctor", full_name="Test Doctor", role="DOCTOR", facility_id="FAC-ATOMIC", is_active=True
        )
        db.add(doctor)
        db.commit()

    def fail_study_insert(_mapper, _connection, _target):
        raise RuntimeError("simulated study insert failure")

    event.listen(StudyModel, "before_insert", fail_study_insert)
    try:
        with Session(engine) as db:
            doctor = db.get(UserModel, "test-doctor")
            with pytest.raises(HTTPException) as exc_info:
                patient_directory.create_patient_directory_entry(
                    PatientDirectoryCreateRequest(
                        display_name="Rollback Test Patient",
                        birth_date="1990-01-01",
                        phone="0900000114",
                        gender="female",
                        national_id="000900000114",
                        patient_code="900000114",
                    ),
                    start_exam=True,
                    resolve_duplicates=False,
                    confirm_distinct=False,
                    idempotency_key=uuid4(),
                    current_user=doctor,
                    db=db,
                )
            assert exc_info.value.status_code == 500
            assert db.is_active, "The failed transaction must be rolled back explicitly"
            assert (
                db.query(PatientModel).filter_by(patient_code="900000114").first() is None
            )
            assert db.query(StudyModel).count() == 0
    finally:
        event.remove(StudyModel, "before_insert", fail_study_insert)
        engine.dispose()


def test_case_list_uses_bounded_queries_for_related_rows(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'list.db'}")
    Base.metadata.create_all(engine)
    facility_id = "case-list-facility"
    with Session(engine) as db:
        db.add(FacilityModel(id=facility_id, facility_code="CASE-LIST-TEST", name="Synthetic Case List Facility"))
        db.add(
            UserModel(
                id="case-list-doctor",
                full_name="Synthetic Case List Doctor",
                role="DOCTOR",
                facility_id=facility_id,
            )
        )
        db.flush()
        for number in range(5):
            ma_benh_nhan, study_id, ma_anh = f"patient-{number}", f"study-{number}", f"image-{number}"
            db.add(PatientModel(id=ma_benh_nhan, display_name=f"PID-{number}", patient_code=f"PID-{number}", facility_id=facility_id))
            db.add(
                StudyModel(
                    id=study_id,
                    patient_id=ma_benh_nhan,
                    study_date="2026-10-11",
                    facility_id=facility_id,
                    assignee_id="case-list-doctor",
                )
            )
            db.add(ImageModel(id=ma_anh, study_id=study_id, filename="image.png", raw_path="image.png"))
            db.add(PredictionModel(id=f"prediction-{number}", image_id=ma_anh, raw_mask_rle={}, measurements={}))
            db.add(ReviewModel(id=f"review-{number}", image_id=ma_anh, verified_mask_rle={}))
        db.commit()
    selects = []

    def count_selects(_conn, _cursor, statement, _params, _context, _executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            selects.append(statement)

    event.listen(engine, "before_cursor_execute", count_selects)
    try:
        with Session(engine) as db:
            rows = cases.list_cases(
                db=db,
                current_user=UserModel(
                    id="case-list-doctor",
                    full_name="Synthetic Case List Doctor",
                    role="DOCTOR",
                    facility_id=facility_id,
                ),
            )
        assert len(rows) == 5
        assert all(row["doctor_action"] == "ACCEPTED_RAW" for row in rows)
        assert len(selects) <= 4, f"Expected bounded eager loads, got {len(selects)} SELECTs"
    finally:
        event.remove(engine, "before_cursor_execute", count_selects)
        engine.dispose()
