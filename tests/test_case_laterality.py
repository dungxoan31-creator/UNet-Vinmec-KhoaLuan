from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.db.database import PatientModel, SessionLocal

pytestmark = pytest.mark.usefixtures("doctor_access")

client = TestClient(app)


def test_create_case_with_ovary_laterality():
    record_id = str(uuid4())
    with SessionLocal() as db:
        db.add(
            PatientModel(
                id=record_id,
                facility_id="FAC-DEFAULT-TEST",
                display_name="PID-TEST-LATERALITY",
                patient_code="PID-TEST-LATERALITY",
            )
        )
        db.commit()
    payload = {
        "patient_directory_id": record_id,
        "study_date": "2026-10-03",
        "patient_age": "35",
        "clinical_notes": "Khám u nang bì buồng trứng phải",
        "active_ovary_side": "RIGHT",
        "contralateral_status": "NOT_VISUALIZED",
    }
    phan_hoi = client.post("/api/cases", json=payload, headers={"Idempotency-Key": str(uuid4())})
    assert phan_hoi.status_code == 200
    data = phan_hoi.json()
    assert data["patient_id"] == "PID-TEST-LATERALITY"
    assert data["patient_directory_id"] == record_id
    assert data.get("ovary_side") == "RIGHT"
    assert data.get("contralateral_status") == "NOT_VISUALIZED"


def test_missing_study_context_defaults_to_unknown():
    payload = {
        "study_date": "2026-10-03",
    }
    phan_hoi = client.post("/api/cases", json=payload, headers={"Idempotency-Key": str(uuid4())})
    assert phan_hoi.status_code == 200
    data = phan_hoi.json()
    assert data.get("ovary_side") == "UNKNOWN"
    assert data.get("contralateral_status") == "UNKNOWN"


def test_create_case_rejects_missing_study_date():
    phan_hoi = client.post(
        "/api/cases",
        json={"patient_id": "BN-TEST-LATERALITY-NO-DATE"},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert phan_hoi.status_code == 422
