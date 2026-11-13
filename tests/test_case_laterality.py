from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.core.patient_identity import ma_bam_ma_benh_nhan

pytestmark = pytest.mark.usefixtures("doctor_access")

client = TestClient(app)

def test_create_case_with_ovary_laterality():
    payload = {
        "patient_id": "900000115",
        "study_code": "US-TEST-RO-001",
        "study_date": "2026-10-03",
        "patient_age": "30-39",
        "clinical_notes": "Khảo sát u nang bì buồng trứng phải",
        "active_ovary_side": "RIGHT",
        "contralateral_status": "NOT_VISUALIZED",
    }
    phan_hoi = client.post("/api/cases", json=payload, headers={"Idempotency-Key": str(uuid4())})
    assert phan_hoi.status_code == 200
    data = phan_hoi.json()
    assert data["patient_id"] == ma_bam_ma_benh_nhan(payload["patient_id"], ma_co_so="FAC-DEFAULT-TEST")
    assert data["patient_id"] != payload["patient_id"]
    assert data.get("ovary_side") == "RIGHT"
    assert data.get("contralateral_status") == "NOT_VISUALIZED"

def test_missing_study_context_defaults_to_unknown():
    payload = {
        "patient_id": "900000116",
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
