from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.core.case_idempotency import case_create_idempotency_digest
from backend.db.database import Base, FacilityModel, PatientModel, StudyModel, UserModel, lay_db


def _seed_acting_doctor_and_patient(engine, patient_code):
    # New cases are assigned to their creator, so the isolated DB needs the acting user row.
    with Session(engine) as db:
        facility_id = "FAC-DEFAULT-TEST"
        db.add(FacilityModel(id=facility_id, facility_code=facility_id, name="Synthetic facility"))
        db.flush()
        db.add(UserModel(id="test-doctor", full_name="Test Doctor",
                         role="DOCTOR", facility_id=facility_id))
        db.add(PatientModel(id="registered-patient", facility_id=facility_id, patient_code=patient_code))
        db.commit()


def test_simultaneous_case_creation_for_same_pid_creates_both_studies(
    tmp_path, doctor_access
):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'case-create-race.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)
    _seed_acting_doctor_and_patient(engine, "900000112")

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    concurrent_requests = Barrier(2)
    payload = {
        "patient_id": "900000112",
        "study_date": "2026-10-21",
        "active_ovary_side": "BOTH",
    }

    def create_case():
        concurrent_requests.wait(timeout=10)
        with TestClient(app, raise_server_exceptions=False) as client:
            return client.post("/api/cases", json=payload, headers={"Idempotency-Key": str(uuid4())})

    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            responses = list(workers.map(lambda _: create_case(), range(2)))

        assert [response.status_code for response in responses] == [200, 200], [
            (response.status_code, response.text) for response in responses
        ]
        assert len({response.json()["study_id"] for response in responses}) == 2
        visit_numbers = [response.json()["visit_no"] for response in responses]
        assert len(set(visit_numbers)) == 2
        assert all(value.isascii() and value.isdigit() and len(value) == 6 for value in visit_numbers)
        with Session(engine) as db:
            assert db.query(PatientModel).count() == 1
            assert db.query(StudyModel).filter_by(patient_id="registered-patient").count() == 2
            assert {study.visit_no for study in db.query(StudyModel).all()} == set(visit_numbers)
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_simultaneous_case_creation_with_same_idempotency_key_replays_one_study(
    tmp_path, doctor_access
):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'case-idempotency-race.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)
    _seed_acting_doctor_and_patient(engine, "900000113")

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    concurrent_requests = Barrier(2)
    key = uuid4()
    payload = {
        "patient_id": "900000113",
        "study_date": "2026-10-29",
        "active_ovary_side": "BOTH",
    }
    headers = {"Idempotency-Key": str(key)}

    def create_case():
        concurrent_requests.wait(timeout=10)
        with TestClient(app, raise_server_exceptions=False) as client:
            return client.post("/api/cases", json=payload, headers=headers)

    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            responses = list(workers.map(lambda _: create_case(), range(2)))

        assert [response.status_code for response in responses] == [200, 200], [
            (response.status_code, response.text) for response in responses
        ]
        danh_sach_ma_ca_benh = [response.json()["study_id"] for response in responses]
        assert len(set(danh_sach_ma_ca_benh)) == 1
        visit_numbers = [response.json()["visit_no"] for response in responses]
        assert len(set(visit_numbers)) == 1
        with Session(engine) as db:
            digest = case_create_idempotency_digest(key, "test-doctor")
            assert db.query(StudyModel).filter_by(idempotency_key_digest=digest).count() == 1
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()
