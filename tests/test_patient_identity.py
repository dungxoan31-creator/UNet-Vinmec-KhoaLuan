import logging
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.app.config import UPLOAD_DIR
from backend.app.main import app
from backend.db.database import PatientModel, SessionLocal, StudyModel
from backend.services.patient_identity import BenhNhanChuaDangKy, ma_bam_cccd, tim_benh_nhan_theo_ma_nguon
from tests.helpers.fixture_factory import create_test_facility


def _registered(db, facility_id, citizen_id, code):
    patient = PatientModel(id=str(uuid4()), display_name="Synthetic patient", patient_code=code,
                           facility_id=facility_id, national_id_hmac=ma_bam_cccd(citizen_id, facility_id))
    db.add(patient)
    db.commit()
    return patient


def test_registered_citizen_id_resolves_only_within_its_facility():
    citizen_id = "900000009151"
    with SessionLocal() as db:
        facility_a = create_test_facility(db, f"fac-a-{uuid4().hex[:8]}")
        facility_b = create_test_facility(db, f"fac-b-{uuid4().hex[:8]}")
        patient_a = _registered(db, facility_a.id, citizen_id, f"PID-A-{uuid4().hex[:8]}")
        with pytest.raises(BenhNhanChuaDangKy):
            tim_benh_nhan_theo_ma_nguon(db, citizen_id, ma_co_so=facility_b.id)
        patient_b = _registered(db, facility_b.id, citizen_id, f"PID-B-{uuid4().hex[:8]}")
        for patient in (patient_a, patient_b):
            assert tim_benh_nhan_theo_ma_nguon(db, citizen_id, ma_co_so=patient.facility_id).id == patient.id
        assert patient_a.national_id_hmac != patient_b.national_id_hmac


def test_missing_or_unregistered_source_id_does_not_create_patient_row():
    with SessionLocal() as db:
        facility = create_test_facility(db, f"fac-no-pid-{uuid4().hex[:8]}")
        baseline = db.query(PatientModel).count()
        assert tim_benh_nhan_theo_ma_nguon(db, None, ma_co_so=facility.id) is None
        with pytest.raises(BenhNhanChuaDangKy):
            tim_benh_nhan_theo_ma_nguon(db, "UNREGISTERED", ma_co_so=facility.id)
        assert db.query(PatientModel).count() == baseline


def test_display_uses_clinical_code_and_never_displays_pseudonym():
    from backend.services.patient_identity import ma_hien_thi_benh_nhan

    patient = SimpleNamespace(patient_code="PID-TEST", anonymized_pid="SYN-PRIVATE", facility_id="FAC-001")
    assert ma_hien_thi_benh_nhan(patient, ma_co_so="FAC-001") == "PID-TEST"
    assert ma_hien_thi_benh_nhan(patient, ma_co_so="FAC-002") is None
    patient.patient_code = None
    assert ma_hien_thi_benh_nhan(patient, ma_co_so="FAC-001") is None


def test_case_intake_reuses_registered_patient_without_exposing_citizen_id(doctor_access, caplog):
    citizen_id = "900000937151"
    code = "PID-CASE-REG"
    with SessionLocal() as db:
        patient = _registered(db, "FAC-DEFAULT-TEST", citizen_id, code)
        record_id, digest = patient.id, patient.national_id_hmac

    with TestClient(app) as client, caplog.at_level(logging.INFO):
        results = [
            client.post("/api/cases", json={"patient_directory_id": record_id, "study_date": "2026-10-21"},
                        headers={"Idempotency-Key": str(uuid4())}) for _ in range(2)
        ]
        for result in results:
            assert result.status_code == 200, result.text
            detail = client.get(f"/api/cases/{result.json()['study_id']}")
            assert detail.json()["patient_id"] == code
            assert citizen_id not in detail.text and digest not in detail.text
    assert citizen_id not in caplog.text
    assert results[0].json()["visit_no"] != results[1].json()["visit_no"]
    with SessionLocal() as db:
        assert all(db.get(StudyModel, result.json()["study_id"]).patient_id == record_id for result in results)


def test_legacy_upload_resolves_the_registered_patient(doctor_access):
    citizen_id = "900000589151"
    with SessionLocal() as db:
        patient = _registered(db, "FAC-DEFAULT-TEST", citizen_id, "PID-LEGACY-UPLOAD")
        record_id, digest = patient.id, patient.national_id_hmac
    buffer = BytesIO()
    Image.fromarray(np.random.default_rng(42).integers(30, 200, (256, 256), dtype=np.uint8)).save(buffer, format="PNG")
    with TestClient(app) as client:
        result = client.post("/api/upload", data={"anonymized_pid": citizen_id},
                             files={"file": ("patient-image.png", buffer.getvalue(), "image/png")})
    assert result.status_code == 200, result.text
    assert citizen_id not in result.text and digest not in result.text
    with SessionLocal() as db:
        assert db.get(StudyModel, result.json()["study_id"]).patient_id == record_id


def test_legacy_upload_without_source_patient_id_keeps_study_patientless(doctor_access):
    buffer = BytesIO()
    Image.fromarray(np.random.default_rng(42).integers(30, 200, (256, 256), dtype=np.uint8)).save(buffer, format="PNG")
    with SessionLocal() as db:
        danh_sach_benh_nhan_truoc = db.query(PatientModel).count()

    with TestClient(app) as client:
        phan_hoi = client.post(
            "/api/upload",
            files={"file": ("patient-image.png", buffer.getvalue(), "image/png")},
        )

    assert phan_hoi.status_code == 200, phan_hoi.text
    with SessionLocal() as db:
        study = db.get(StudyModel, phan_hoi.json()["study_id"])
        assert study is not None
        assert study.patient_id is None
        assert db.query(PatientModel).count() == danh_sach_benh_nhan_truoc


def test_legacy_upload_rejects_whitespace_only_pid_without_side_effects(doctor_access):
    buffer = BytesIO()
    Image.fromarray(np.random.default_rng(42).integers(30, 200, (256, 256), dtype=np.uint8)).save(buffer, format="PNG")
    upload_dir = Path(UPLOAD_DIR)
    danh_sach_tep_truoc = {path.name for path in upload_dir.iterdir()}
    with SessionLocal() as db:
        danh_sach_benh_nhan_truoc = db.query(PatientModel).count()
        studies_before = db.query(StudyModel).count()

    with TestClient(app) as client:
        phan_hoi = client.post(
            "/api/upload",
            data={"anonymized_pid": " \t\r\n "},
            files={"file": ("patient-image.png", buffer.getvalue(), "image/png")},
        )

    assert phan_hoi.status_code == 422
    assert "PID" in phan_hoi.json()["detail"]
    assert {path.name for path in upload_dir.iterdir()} == danh_sach_tep_truoc
    with SessionLocal() as db:
        assert db.query(PatientModel).count() == danh_sach_benh_nhan_truoc
        assert db.query(StudyModel).count() == studies_before


def test_patient_pid_key_requires_a_separate_strong_secret(monkeypatch, tmp_path):
    from backend.app import config
    from backend.core.patient_identity import bi_mat_pid_benh_nhan

    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setenv("APP_ENVIRONMENT", "PRODUCTION")
    monkeypatch.delenv("APP_PATIENT_PID_HMAC_SECRET", raising=False)
    try:
        bi_mat_pid_benh_nhan()
    except RuntimeError as exc:
        assert "APP_PATIENT_PID_HMAC_SECRET" in str(exc)
    else:
        raise AssertionError("Patient identity mapping must fail closed without its dedicated key")


def test_case_search_body_is_bounded_and_rejects_unknown_fields(doctor_access):
    with TestClient(app) as client:
        too_long = client.post("/api/cases/search", json={"search": "x" * 257})
        too_many = client.post("/api/cases/search", json={"limit": 101})
        unknown = client.post("/api/cases/search", json={"search": "SYN-", "include_raw": True})

    assert too_long.status_code == 422
    assert too_many.status_code == 422
    assert unknown.status_code == 422


def test_case_search_treats_sql_injection_payload_as_plain_text(doctor_access):
    import uuid

    marker = f"SQLI-CANARY-{uuid.uuid4().hex}"
    with TestClient(app) as client:
        created = client.post(
            "/api/cases",
            headers={"Idempotency-Key": str(uuid4())},
            json={
                "clinical_notes": marker,
                "study_date": "2026-10-29",
            },
        )
        assert created.status_code == 200, created.text

        normal = client.get("/api/cases", params={"search": marker})
        attack = client.get(
            "/api/cases",
            params={"search": f"' OR 1=1 -- {uuid.uuid4().hex}"},
        )

    assert normal.status_code == 200
    assert any(row["study_id"] == created.json()["study_id"] for row in normal.json())
    assert attack.status_code == 200
    assert attack.json() == [], "SQL syntax must remain a literal search string, not broaden the query."
