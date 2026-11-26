import json
from hashlib import sha256
from uuid import uuid4

import cv2
import numpy as np
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.db.database import AuditLogModel, ImageModel, PatientModel, SessionLocal, StudyModel
from tests.helpers.fixture_factory import create_test_image


def reserve(client):
    phan_hoi = client.post(
        "/api/cases", json={"study_date": "2026-11-03T10:15"}, headers={"Idempotency-Key": str(uuid4())}
    )
    assert phan_hoi.status_code == 200, phan_hoi.text
    return phan_hoi.json()


def headers_quyen_giu(client, study_id, active_case_lease):
    lease = active_case_lease(client, study_id)
    return {"X-Case-Lease-Token": lease["lease_token"], "X-Case-Page-Instance-Id": lease["page_instance_id"]}


def test_reserved_visit_is_reused_when_completing_sides(doctor_access, active_case_lease):
    with TestClient(app) as client:
        luot_kham = reserve(client)
        duong_dan = f"/api/cases/{luot_kham['study_id']}/intake-sides"
        payload = {"active_ovary_side": "LEFT", "contralateral_status": "NOT_VISUALIZED"}
        assert client.put(duong_dan, json=payload).status_code == 422
        headers = headers_quyen_giu(client, luot_kham["study_id"], active_case_lease)
        expected_revision = luot_kham["review_revision"]
        for _ in range(2):
            phan_hoi = client.put(
                duong_dan,
                json={**payload, "expected_revision": expected_revision},
                headers=headers,
            )
            assert phan_hoi.status_code == 200, phan_hoi.text
            assert phan_hoi.json()["study_id"] == luot_kham["study_id"]
            assert phan_hoi.json()["visit_no"] == luot_kham["visit_no"]
            assert phan_hoi.json()["ovary_side"] == "LEFT"
            expected_revision = phan_hoi.json()["review_revision"]
        assert client.put(duong_dan, json={"active_ovary_side": "RIGHT"}, headers=headers).status_code == 422
        assert client.put(duong_dan, json={**payload, "patient_id": "123456789"}, headers=headers).status_code == 422


def test_reserved_visit_cannot_change_finalized_context(doctor_access, active_case_lease):
    with TestClient(app) as client:
        luot_kham = reserve(client)
        headers = headers_quyen_giu(client, luot_kham["study_id"], active_case_lease)
        with SessionLocal() as db:
            study = db.get(StudyModel, luot_kham["study_id"])
            study.status = "REVIEWED"
            db.commit()
        phan_hoi = client.put(
            f"/api/cases/{luot_kham['study_id']}/intake-sides",
            json={"active_ovary_side": "BOTH", "expected_revision": luot_kham["review_revision"]},
            headers=headers,
        )
        assert phan_hoi.status_code == 409, phan_hoi.text


def test_reserved_visit_cannot_reassign_sides_after_images(doctor_access, active_case_lease):
    with TestClient(app) as client:
        luot_kham = reserve(client)
        headers = headers_quyen_giu(client, luot_kham["study_id"], active_case_lease)
        with SessionLocal() as db:
            create_test_image(db, luot_kham["study_id"])
        phan_hoi = client.put(
            f"/api/cases/{luot_kham['study_id']}/intake-sides",
            json={"active_ovary_side": "BOTH", "expected_revision": luot_kham["review_revision"]},
            headers=headers,
        )
        assert phan_hoi.status_code == 409, phan_hoi.text


def test_menopausal_status_is_stored_per_visit(doctor_access, active_case_lease):
    with TestClient(app) as client:
        tao_moi = client.post(
            "/api/cases",
            json={"study_date": "2026-11-03T10:15", "menopausal_status": "POST"},
            headers={"Idempotency-Key": str(uuid4())},
        )
        assert tao_moi.status_code == 200, tao_moi.text
        assert tao_moi.json()["menopausal_status"] == "POST"
        assert (
            client.post(
                "/api/cases",
                json={"study_date": "2026-11-03T10:15", "menopausal_status": "MAYBE"},
                headers={"Idempotency-Key": str(uuid4())},
            ).status_code
            == 422
        )

        luot_kham = reserve(client)
        assert luot_kham["menopausal_status"] is None
        headers = headers_quyen_giu(client, luot_kham["study_id"], active_case_lease)
        phan_hoi = client.put(
            f"/api/cases/{luot_kham['study_id']}/intake-sides",
            json={
                "active_ovary_side": "BOTH",
                "menopausal_status": "PRE",
                "expected_revision": luot_kham["review_revision"],
            },
            headers=headers,
        )
        assert phan_hoi.status_code == 200, phan_hoi.text
        assert phan_hoi.json()["menopausal_status"] == "PRE"
        with SessionLocal() as db:
            assert db.get(StudyModel, luot_kham["study_id"]).menopausal_status == "PRE"


def test_registration_and_first_upload_reuse_the_confirmed_study(doctor_access, active_case_lease):
    with TestClient(app) as client:
        payload = {
            "display_name": "Hồ sơ tiếp nhận thử nghiệm",
            "birth_date": "1991-07-08",
            "phone": "0900200123",
            "gender": "female",
            "national_id": "000002001234",
        }
        url = "/api/patient-directory?start_exam=true"
        headers = {"Idempotency-Key": str(uuid4())}
        response = client.post(url, json=payload, headers=headers)
        assert response.status_code == 201, response.text
        patient = response.json()
        study_id = patient["study_id"]
        assert client.post(url, json=payload, headers=headers).json()["study_id"] == study_id
        assert client.post(url, json=payload, headers={"Idempotency-Key": str(uuid4())}).status_code == 409
        assert (
            client.post(
                url, json={**payload, "national_id": "000002001235"}, headers={"Idempotency-Key": str(uuid4())}
            ).status_code
            == 409
        )

        case = {
            "patient_directory_id": patient["id"],
            "study_date": "2026-11-21T10:25",
            "active_ovary_side": "LEFT",
            "contralateral_status": "NOT_VISUALIZED",
        }
        data = {
            "case": json.dumps(case), "study_id": study_id,
            "expected_revision": 0, "lateralities": "L", "start_exam": "true",
        }
        headers = {"Idempotency-Key": str(uuid4())}
        pixels = np.arange(192 * 192, dtype=np.uint8).reshape((192, 192))
        image = cv2.imencode(".png", pixels)[1].tobytes()
        data["laterality_confirmations"] = f"L:{sha256(image).hexdigest()}"
        bad_image = b"not a PNG" * 20
        files = [("files", ("synthetic.png", image, "image/png"))]
        stale = client.post("/api/intake/cases", data={**data, "expected_revision": 1}, files=files, headers=headers)
        assert stale.status_code == 409, stale.text
        assert (
            client.post(
                "/api/intake/cases",
                data={**data, "laterality_confirmations": f"L:{sha256(bad_image).hexdigest()}"},
                headers=headers,
                files=[("files", ("invalid.png", bad_image, "image/png"))],
            ).status_code
            == 400
        )
        with SessionLocal() as db:
            assert db.get(StudyModel, study_id).ovary_side == "UNKNOWN"
            assert db.get(StudyModel, study_id).exam_status == "WAITING"
            assert db.query(ImageModel).filter_by(study_id=study_id).count() == 0
        lease = active_case_lease(client, study_id)
        locked = client.post("/api/intake/cases", data=data, files=files, headers=headers)
        assert locked.status_code == 423, locked.text
        released = client.request("DELETE", f"/api/workspace/cases/{study_id}/lease", json=lease)
        assert released.status_code == 200, released.text
        saved = client.post("/api/intake/cases", data=data, files=files, headers=headers)
        assert saved.status_code == 200, saved.text
        assert saved.json()["study_id"] == study_id
        assert saved.json()["visit_no"] == patient["visit_no"]
        assert saved.json()["review_revision"] == 1
        assert saved.json()["exam_status"] == "IN_PROGRESS"
        replay = client.post("/api/intake/cases", data=data, files=files, headers=headers)
        assert replay.status_code == 200, replay.text
        assert replay.json()["images"] == saved.json()["images"]
        assert replay.json()["review_revision"] == 1
        with SessionLocal() as db:
            assert db.get(PatientModel, patient["id"]).display_name == payload["display_name"]
            assert db.query(StudyModel).filter_by(patient_id=patient["id"]).count() == 1
            assert db.query(ImageModel).filter_by(study_id=study_id).count() == 1
            event = db.query(AuditLogModel).filter_by(entity_id=study_id, action_type="EXAM_STARTED").one()
            assert event.details["review_revision"] == 1
