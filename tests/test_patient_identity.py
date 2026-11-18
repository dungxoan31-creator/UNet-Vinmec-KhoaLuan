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
from backend.core.patient_identity import ma_bam_ma_benh_nhan, ma_khoa_pid_benh_nhan
from backend.db.database import PatientModel, SessionLocal, StudyModel
from backend.services.patient_identity import get_or_create_patient
from tests.helpers.fixture_factory import create_test_facility


def test_same_source_id_in_two_facilities_has_distinct_patient_records():
    source_pid = f"LOCAL-{uuid4().hex}"
    with SessionLocal() as db:
        facility_a = create_test_facility(db, f"fac-a-{uuid4().hex[:8]}")
        facility_b = create_test_facility(db, f"fac-b-{uuid4().hex[:8]}")

        patient_a = get_or_create_patient(db, source_pid, ma_co_so=facility_a.id)
        patient_b = get_or_create_patient(db, source_pid, ma_co_so=facility_b.id)
        same_facility_patient = get_or_create_patient(db, source_pid, ma_co_so=facility_a.id)

        assert patient_a.id != patient_b.id
        assert patient_a.id == same_facility_patient.id
        assert patient_a.facility_id == facility_a.id
        assert patient_b.facility_id == facility_b.id
        assert patient_a.source_pid_hmac == ma_bam_ma_benh_nhan(source_pid, ma_co_so=facility_a.id)
        assert patient_b.source_pid_hmac == ma_bam_ma_benh_nhan(source_pid, ma_co_so=facility_b.id)


def test_hmac_key_rotation_fails_closed_before_creating_duplicate_patient(monkeypatch, tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from backend.db.database import Base

    old_secret = "old-identity-key-" + "a" * 48
    new_secret = "new-identity-key-" + "b" * 48
    ma_co_so = f"FAC-ROTATION-{uuid4().hex[:8]}"
    source_pid = f"SOURCE-ROTATION-{uuid4().hex}"
    engine = create_engine(f"sqlite:///{tmp_path / 'identity-key-rotation.db'}")
    Base.metadata.create_all(engine)
    monkeypatch.setenv("APP_PATIENT_PID_HMAC_SECRET", old_secret)

    try:
        with Session(engine) as db:
            co_so = create_test_facility(db, ma_co_so)
            original = get_or_create_patient(db, source_pid, ma_co_so=co_so.id)
            original_id = original.id
            db.commit()

        monkeypatch.setenv("APP_PATIENT_PID_HMAC_SECRET", new_secret)
        with Session(engine) as db:
            with pytest.raises(RuntimeError, match="existing patient identity"):
                get_or_create_patient(db, source_pid, ma_co_so=ma_co_so)
            db.rollback()
            danh_sach_benh_nhan = db.query(PatientModel).filter_by(facility_id=ma_co_so).all()
            assert len(danh_sach_benh_nhan) == 1
            assert danh_sach_benh_nhan[0].id == original_id
    finally:
        engine.dispose()


def test_missing_source_patient_id_does_not_create_patient_row():
    with SessionLocal() as db:
        co_so = create_test_facility(db, f"fac-no-pid-{uuid4().hex[:8]}")
        danh_sach_benh_nhan_truoc = db.query(PatientModel).count()

        benh_nhan = get_or_create_patient(db, None, ma_co_so=co_so.id)

        assert benh_nhan is None
        assert db.query(PatientModel).count() == danh_sach_benh_nhan_truoc


def test_synthetic_source_id_only_resolves_an_existing_legacy_patient():
    with SessionLocal() as db:
        co_so = create_test_facility(db, f"fac-legacy-syn-{uuid4().hex[:8]}")
        legacy = PatientModel(
            id=str(uuid4()),
            anonymized_pid="SYN-LEGACY-001",
            facility_id=co_so.id,
        )
        db.add(legacy)
        db.commit()
        danh_sach_benh_nhan_truoc = db.query(PatientModel).count()

        assert get_or_create_patient(db, legacy.anonymized_pid, ma_co_so=co_so.id).id == legacy.id
        with pytest.raises(ValueError, match="synthetic patient ID"):
            get_or_create_patient(db, "SYN-NOT-STORED", ma_co_so=co_so.id)
        assert db.query(PatientModel).count() == danh_sach_benh_nhan_truoc


def test_source_id_resolution_does_not_rekey_existing_legacy_patient():
    source_pid = f"LEGACY-{uuid4().hex}"
    with SessionLocal() as db:
        co_so = create_test_facility(db, f"fac-legacy-map-{uuid4().hex[:8]}")
        legacy = PatientModel(
            id=str(uuid4()),
            anonymized_pid="LEGACY-ANONYMIZED-VALUE",
            legacy_source_pid_hmac=ma_bam_ma_benh_nhan(source_pid),
            pid_hmac_key_id=ma_khoa_pid_benh_nhan(),
            pid_hmac_scope_version=0,
            facility_id=co_so.id,
            age_bucket="40-49",
        )
        db.add(legacy)
        db.commit()
        legacy_id = legacy.id

        resolved = get_or_create_patient(
            db,
            source_pid,
            age_bucket="50-59",
            ma_co_so=co_so.id,
        )

        assert resolved is not None and resolved.id == legacy_id
        assert legacy.anonymized_pid == "LEGACY-ANONYMIZED-VALUE"
        assert legacy.source_pid_hmac is None
        assert legacy.legacy_source_pid_hmac == ma_bam_ma_benh_nhan(source_pid)
        assert legacy.pid_hmac_scope_version == 0
        assert legacy.age_bucket == "40-49"


def test_patient_display_id_requires_current_hmac_and_matching_facility():
    from backend.services.patient_identity import ma_hien_thi_benh_nhan

    digest = "a" * 64
    valid = SimpleNamespace(
        anonymized_pid=digest,
        source_pid_hmac=digest,
        pid_hmac_key_id=ma_khoa_pid_benh_nhan(),
        pid_hmac_scope_version=1,
        facility_id="FAC-001",
    )
    assert ma_hien_thi_benh_nhan(valid, ma_co_so="FAC-001") == digest
    assert ma_hien_thi_benh_nhan(valid, ma_co_so="FAC-002") is None

    invalid_records = [
        SimpleNamespace(**{**vars(valid), "pid_hmac_scope_version": 0}),
        SimpleNamespace(**{**vars(valid), "source_pid_hmac": None}),
        SimpleNamespace(**{**vars(valid), "pid_hmac_key_id": None}),
        SimpleNamespace(**{**vars(valid), "anonymized_pid": "SYN-LEGACY-001"}),
        SimpleNamespace(**{**vars(valid), "source_pid_hmac": "not-a-digest"}),
    ]
    assert all(ma_hien_thi_benh_nhan(record, ma_co_so="FAC-001") is None for record in invalid_records)


def test_patient_display_id_does_not_create_hmac_secret_on_read(monkeypatch, tmp_path):
    from backend.app import config
    from backend.services.patient_identity import ma_hien_thi_benh_nhan

    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setenv("APP_ENVIRONMENT", "LOCAL")
    monkeypatch.delenv("APP_PATIENT_PID_HMAC_SECRET", raising=False)
    benh_nhan = SimpleNamespace(
        anonymized_pid="a" * 64,
        source_pid_hmac="a" * 64,
        pid_hmac_key_id="b" * 64,
        pid_hmac_scope_version=1,
        facility_id="FAC-001",
    )

    assert ma_hien_thi_benh_nhan(benh_nhan, ma_co_so="FAC-001") is None
    assert not (tmp_path / ".patient_pid_hmac_secret").exists()


def test_case_intake_pseudonymizes_and_reuses_source_patient_id(doctor_access, caplog):
    source_pid = "937142809"

    with TestClient(app) as client:
        first = client.post(
            "/api/cases",
            json={"patient_id": source_pid, "study_date": "2026-10-21"},
            headers={"Idempotency-Key": str(uuid4())},
        )
    with caplog.at_level(logging.INFO), TestClient(app) as client:
        second = client.post(
            "/api/cases",
            json={"patient_id": source_pid, "study_date": "2026-10-21"},
            headers={"Idempotency-Key": str(uuid4())},
        )
        persisted = client.get(f"/api/cases/{first.json()['study_id']}")
        source_search = client.post("/api/cases/search", json={"search": source_pid})
        url_search = client.get("/api/cases", params={"search": first.json()["visit_no"]})

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert source_search.status_code == 200, source_search.text
    assert url_search.status_code == 200, url_search.text
    first_data = first.json()
    second_data = second.json()
    assert first_data["patient_id"] != source_pid
    assert second_data["patient_id"] == first_data["patient_id"]
    assert first_data["visit_no"].isascii() and first_data["visit_no"].isdigit()
    assert len(first_data["visit_no"]) == 6
    assert second_data["visit_no"] != first_data["visit_no"]
    assert persisted.status_code == 200
    assert persisted.json()["patient_id"] == first_data["patient_id"]
    assert persisted.json()["visit_no"] == first_data["visit_no"]
    assert len(source_search.json()) >= 2
    assert source_pid not in str(first.request.url)
    assert source_pid not in str(source_search.request.url)
    assert source_pid not in caplog.text
    assert source_pid not in {row["patient_id"] for row in url_search.json()}
    assert first_data["visit_no"] in {row["visit_no"] for row in url_search.json()}

    with SessionLocal() as db:
        patient = db.query(PatientModel).filter_by(anonymized_pid=first_data["patient_id"]).one()
        assert patient.anonymized_pid == ma_bam_ma_benh_nhan(source_pid, ma_co_so="FAC-DEFAULT-TEST")
        assert patient.source_pid_hmac == ma_bam_ma_benh_nhan(source_pid, ma_co_so="FAC-DEFAULT-TEST")
        assert patient.pid_hmac_key_id
        persisted_values = " ".join(str(value) for value in vars(patient).values())
        assert source_pid not in persisted_values


def test_legacy_upload_path_pseudonymizes_source_patient_id(doctor_access):
    source_pid = "LEGACY-UPLOAD-PID-SENTINEL-5f92"
    buffer = BytesIO()
    Image.fromarray(np.random.default_rng(42).integers(30, 200, (256, 256), dtype=np.uint8)).save(buffer, format="PNG")

    with TestClient(app) as client:
        response = client.post(
            "/api/upload",
            data={"anonymized_pid": source_pid},
            files={"file": ("patient-image.png", buffer.getvalue(), "image/png")},
        )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert source_pid not in response.text
    with SessionLocal() as db:
        study = db.get(StudyModel, payload["study_id"])
        assert study is not None
        patient = db.get(PatientModel, study.patient_id)
        assert patient is not None
        assert patient.anonymized_pid == ma_bam_ma_benh_nhan(source_pid, ma_co_so="FAC-DEFAULT-TEST")
        assert patient.source_pid_hmac == ma_bam_ma_benh_nhan(source_pid, ma_co_so="FAC-DEFAULT-TEST")
        assert source_pid not in " ".join(str(value) for value in vars(patient).values())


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
                "patient_id": f"{uuid.uuid4().int % 1_000_000_000:09d}",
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
