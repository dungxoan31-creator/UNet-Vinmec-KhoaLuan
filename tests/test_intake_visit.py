from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.db.database import SessionLocal, StudyModel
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
