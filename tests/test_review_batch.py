import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

GOC_DU_AN = Path(__file__).resolve().parents[1]
os.environ.setdefault("APP_JWT_SECRET", "test-secret-at-least-32-characters-long-2026")


@pytest.fixture
def auth_tokens():
    from backend.app.routers.auth import create_access_token
    from backend.db.database import SessionLocal, UserModel, UserRoleGrantModel

    doc_token = create_access_token({"sub": "test-doctor", "uid": "test-doctor"})
    admin_token = create_access_token({"sub": "test-admin", "uid": "test-admin"})
    other_doc_token = create_access_token({"sub": "test-bacsi", "uid": "test-bacsi"})
    with SessionLocal() as db:
        admin = db.query(UserModel).filter_by(id="test-admin").one()
        admin_id = admin.id
        clinical_grant = db.query(UserRoleGrantModel).filter_by(user_id=admin_id, role="DOCTOR").one_or_none()
        if clinical_grant:
            db.delete(clinical_grant)
            db.commit()
    try:
        yield {
            "doctor": {"Authorization": f"Bearer {doc_token}"},
            "admin": {"Authorization": f"Bearer {admin_token}"},
            "other_doctor": {"Authorization": f"Bearer {other_doc_token}"},
        }
    finally:
        if clinical_grant is not None:
            with SessionLocal() as db:
                db.add(UserRoleGrantModel(user_id=admin_id, role="DOCTOR"))
                db.commit()


@pytest.fixture
def bilateral_case():
    from backend.db import database

    db = next(database.lay_db())
    try:
        benh_nhan = database.PatientModel(
            id=str(uuid.uuid4()),
            display_name=f"TEST_BATCH_{uuid.uuid4().hex[:6]}",
            patient_code=f"TEST_BATCH_{uuid.uuid4().hex[:6]}",
        )
        db.add(benh_nhan)
        study = database.StudyModel(
            assignee_id="test-doctor",
            id=str(uuid.uuid4()),
            patient_id=benh_nhan.id,
            study_date="2026-10-16",
            status="ANALYZED",
            ovary_side="BOTH",
            review_revision=0,
        )
        db.add(study)

        mat_na_rong = {"shape": [512, 512], "first_val": 0, "counts": [262144]}
        ai_mask = {"shape": [512, 512], "first_val": 0, "counts": [1000, 200, 260944]}

        img_l = database.ImageModel(
            id=str(uuid.uuid4()),
            study_id=study.id,
            filename="left_ovary.png",
            laterality="L",
            raw_path="nonexistent_l.png",
            width=640,
            height=480,
        )
        img_r = database.ImageModel(
            id=str(uuid.uuid4()),
            study_id=study.id,
            filename="right_ovary.png",
            laterality="R",
            raw_path="nonexistent_r.png",
            width=640,
            height=480,
        )
        db.add_all([img_l, img_r])

        pred_l = database.PredictionModel(
            id=str(uuid.uuid4()),
            image_id=img_l.id,
            model_version="AttentionUNet-v1.2",
            raw_mask_rle=ai_mask,
            measurements={},
        )
        pred_r = database.PredictionModel(
            id=str(uuid.uuid4()),
            image_id=img_r.id,
            model_version="AttentionUNet-v1.2",
            raw_mask_rle=ai_mask,
            measurements={},
        )
        db.add_all([pred_l, pred_r])
        db.commit()

        return {
            "study_id": study.id,
            "img_l_id": img_l.id,
            "img_r_id": img_r.id,
            "pred_l_id": pred_l.id,
            "pred_r_id": pred_r.id,
            "ai_mask": ai_mask,
            "empty_mask": mat_na_rong,
        }
    finally:
        db.close()


def test_reject_non_doctor_403(auth_tokens, bilateral_case):
    from backend.app.main import app

    client = TestClient(app)
    req_id = str(uuid.uuid4())
    payload = {
        "study_id": bilateral_case["study_id"],
        "expected_revision": 0,
        "request_id": req_id,
        "reviews": [
            {
                "image_id": bilateral_case["img_l_id"],
                "prediction_id": bilateral_case["pred_l_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
            {
                "image_id": bilateral_case["img_r_id"],
                "prediction_id": bilateral_case["pred_r_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
        ],
    }
    # Admin is not DOCTOR -> 403
    resp = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["admin"])
    assert resp.status_code == 403


def test_manual_batch_roundtrip_and_guards(auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app
    from backend.db import database

    client = TestClient(app)
    payload = {
        "study_id": bilateral_case["study_id"],
        "expected_revision": 0,
        "request_id": str(uuid.uuid4()),
        "reviews": [
            {
                "image_id": bilateral_case[key],
                "prediction_id": None,
                "doctor_action": action,
                "verified_mask_rle": bilateral_case[mask],
                "clinical_notes": "Rà soát thủ công",
                "morphology_description": "Mô tả bác sĩ",
                "manual_calipers": [
                    {"label": "D1", "coordinate_space": "decoded-source-image", "points": [[10, 10], [30, 10]]}
                ],
            }
            for key, action, mask in [("img_l_id", "MODIFIED", "ai_mask"), ("img_r_id", "MODIFIED", "empty_mask")]
        ],
    }
    payload.update(active_case_lease(client, payload["study_id"], auth_tokens["doctor"]))
    response = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
    assert response.status_code == 200, response.text
    assert response.json()["review_revision"] == 1
    assert client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"]).json() == response.json()
    loaded = client.get("/api/cases/" + payload["study_id"], headers=auth_tokens["doctor"])
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["review_revision"] == 1
    for image in loaded.json()["images"]:
        review = image["review"]
        assert review["prediction_id"] is None
        assert review["clinical_notes"] == "Rà soát thủ công"
        assert review["morphology_description"] == "Mô tả bác sĩ"
        assert review["hitl_feedback"]["result_source"] == "MANUAL"
        assert review["hitl_feedback"]["manual_calipers"][0]["label"] == "D1"
    payload["request_id"] = str(uuid.uuid4())
    assert client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"]).status_code == 409
    payload["expected_revision"] = 1
    payload["reviews"][0]["doctor_action"] = "ACCEPTED_RAW"
    rejected = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
    assert rejected.status_code == 422, rejected.text
    assert "MODIFIED" in rejected.json()["detail"]
    with database.SessionLocal() as db:
        assert db.get(database.StudyModel, payload["study_id"]).review_revision == 1


def test_action_mismatch_422(auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app

    client = TestClient(app)
    req_id = str(uuid.uuid4())
    # Action ACCEPTED_RAW but mask is empty -> mismatch -> 422
    payload = {
        "study_id": bilateral_case["study_id"],
        "expected_revision": 0,
        "request_id": req_id,
        "reviews": [
            {
                "image_id": bilateral_case["img_l_id"],
                "prediction_id": bilateral_case["pred_l_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["empty_mask"],
            },
            {
                "image_id": bilateral_case["img_r_id"],
                "prediction_id": bilateral_case["pred_r_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
        ],
    }
    payload.update(active_case_lease(client, bilateral_case["study_id"], auth_tokens["doctor"]))
    resp = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
    assert resp.status_code == 422


@pytest.mark.parametrize("side", ["LEFT", "BOTH"])
def test_partial_review_never_marks_case_complete_with_unreviewed_image(
    auth_tokens, bilateral_case, active_case_lease, side
):
    from backend.app.main import app
    from backend.db import database

    with Session(database.engine) as db:
        study = db.get(database.StudyModel, bilateral_case["study_id"])
        study.ovary_side = side
        if side == "LEFT":
            db.get(database.ImageModel, bilateral_case["img_r_id"]).laterality = "L"
        # BOTH: the right image stays unreviewed (a third active image is rejected by the database).
        db.commit()
    with TestClient(app) as client:
        lease = active_case_lease(client, bilateral_case["study_id"], auth_tokens["doctor"])
        count = 1
        for index, suffix in enumerate(("l", "r")[:count]):
            payload = {
                "study_id": bilateral_case["study_id"],
                "image_id": bilateral_case[f"img_{suffix}_id"],
                "prediction_id": bilateral_case[f"pred_{suffix}_id"],
                "verified_mask_rle": bilateral_case["ai_mask"],
                "expected_revision": index,
                "request_id": str(uuid.uuid4()),
                **lease,
            }
            phan_hoi = client.post("/api/review", json=payload, headers=auth_tokens["doctor"])
            assert phan_hoi.status_code == 200, phan_hoi.text
    with Session(database.engine) as db:
        assert db.get(database.StudyModel, bilateral_case["study_id"]).status == "PARTIALLY_REVIEWED"
    if side == "LEFT":
        with TestClient(app) as client:
            final = client.post(
                "/api/review",
                headers=auth_tokens["doctor"],
                json={
                    "study_id": bilateral_case["study_id"],
                    "image_id": bilateral_case["img_r_id"],
                    "prediction_id": bilateral_case["pred_r_id"],
                    "verified_mask_rle": bilateral_case["ai_mask"],
                    "expected_revision": 1,
                    "request_id": str(uuid.uuid4()),
                    **lease,
                },
            )
            assert final.status_code == 200, final.text
        with Session(database.engine) as db:
            assert db.get(database.StudyModel, bilateral_case["study_id"]).status == "REVIEWED"


def test_unilateral_batch_requires_all_images(auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app
    from backend.db import database

    with Session(database.engine) as db:
        study = db.get(database.StudyModel, bilateral_case["study_id"])
        study.ovary_side = "LEFT"
        db.get(database.ImageModel, bilateral_case["img_r_id"]).laterality = "L"
        db.commit()
    with TestClient(app) as client:
        lease = active_case_lease(client, bilateral_case["study_id"], auth_tokens["doctor"])
        payload = {
            "study_id": bilateral_case["study_id"],
            "expected_revision": 0,
            "request_id": str(uuid.uuid4()),
            **lease,
            "reviews": [
                {
                    "image_id": bilateral_case["img_l_id"],
                    "prediction_id": bilateral_case["pred_l_id"],
                    "verified_mask_rle": bilateral_case["ai_mask"],
                }
            ],
        }
        phan_hoi = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
        assert phan_hoi.status_code == 422
    with Session(database.engine) as db:
        assert db.get(database.StudyModel, bilateral_case["study_id"]).review_revision == 0


def test_modified_empty_mask_rejected_atomically(auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app

    client = TestClient(app)
    payload = {
        "study_id": bilateral_case["study_id"],
        "expected_revision": 0,
        "request_id": str(uuid.uuid4()),
        "reviews": [
            {
                "image_id": bilateral_case["img_l_id"],
                "prediction_id": bilateral_case["pred_l_id"],
                "doctor_action": "MODIFIED",
                "verified_mask_rle": bilateral_case["empty_mask"],
            },
            {
                "image_id": bilateral_case["img_r_id"],
                "prediction_id": bilateral_case["pred_r_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
        ],
    }
    payload.update(active_case_lease(client, bilateral_case["study_id"], auth_tokens["doctor"]))
    phan_hoi = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
    assert phan_hoi.status_code == 422


def test_foreign_prediction_422(auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app

    client = TestClient(app)
    req_id = str(uuid.uuid4())
    # pred_r used for img_l -> foreign prediction -> 422
    payload = {
        "study_id": bilateral_case["study_id"],
        "expected_revision": 0,
        "request_id": req_id,
        "reviews": [
            {
                "image_id": bilateral_case["img_l_id"],
                "prediction_id": bilateral_case["pred_r_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
            {
                "image_id": bilateral_case["img_r_id"],
                "prediction_id": bilateral_case["pred_r_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
        ],
    }
    payload.update(active_case_lease(client, bilateral_case["study_id"], auth_tokens["doctor"]))
    resp = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
    assert resp.status_code == 422


def test_stale_version_409(auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app

    client = TestClient(app)
    req_id = str(uuid.uuid4())
    # study has review_revision=0, expected_revision=5 -> 409
    payload = {
        "study_id": bilateral_case["study_id"],
        "expected_revision": 5,
        "request_id": req_id,
        "reviews": [
            {
                "image_id": bilateral_case["img_l_id"],
                "prediction_id": bilateral_case["pred_l_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
            {
                "image_id": bilateral_case["img_r_id"],
                "prediction_id": bilateral_case["pred_r_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
        ],
    }
    payload.update(active_case_lease(client, bilateral_case["study_id"], auth_tokens["doctor"]))
    resp = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
    assert resp.status_code == 409


def test_rollback_on_second_image_failure(auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app
    from backend.db import database

    client = TestClient(app)
    req_id = str(uuid.uuid4())
    # Second review has foreign prediction -> second review will fail
    payload = {
        "study_id": bilateral_case["study_id"],
        "expected_revision": 0,
        "request_id": req_id,
        "reviews": [
            {
                "image_id": bilateral_case["img_l_id"],
                "prediction_id": bilateral_case["pred_l_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
            {
                "image_id": bilateral_case["img_r_id"],
                "prediction_id": "nonexistent-pred-id",
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
        ],
    }
    payload.update(active_case_lease(client, bilateral_case["study_id"], auth_tokens["doctor"]))
    resp = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
    assert resp.status_code in (404, 422)

    # Verify that image L was NOT saved to reviews (clean rollback!)
    db = next(database.lay_db())
    try:
        revs = db.query(database.ReviewModel).filter(database.ReviewModel.image_id == bilateral_case["img_l_id"]).all()
        assert len(revs) == 0, f"Expected 0 reviews due to transaction rollback, found {len(revs)}"
        study = db.query(database.StudyModel).filter(database.StudyModel.id == bilateral_case["study_id"]).one()
        assert study.review_revision == 0
    finally:
        db.close()


def test_atomic_success_and_idempotent_retry(auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app
    from backend.db import database

    client = TestClient(app)
    req_id = str(uuid.uuid4())
    payload = {
        "study_id": bilateral_case["study_id"],
        "expected_revision": 0,
        "request_id": req_id,
        "telemetry_tasks": [{"task_id": "task-left", "last_seq": 2}],
        "reviews": [
            {
                "image_id": bilateral_case["img_l_id"],
                "prediction_id": bilateral_case["pred_l_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
                "clinical_notes": "Note L",
                "clinician_overrides": {"lesion_type": "simple_cyst"},
            },
            {
                "image_id": bilateral_case["img_r_id"],
                "prediction_id": bilateral_case["pred_r_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
                "clinical_notes": "Note R",
            },
        ],
    }
    payload.update(active_case_lease(client, bilateral_case["study_id"], auth_tokens["doctor"]))

    # 1. First execution -> SUCCESS
    resp1 = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
    assert resp1.status_code == 200, resp1.text
    data1 = resp1.json()
    assert data1["status"] == "SUCCESS"
    assert data1["review_revision"] == 1
    assert len(data1["reviews"]) == 2

    # Check database state
    db = next(database.lay_db())
    try:
        study = db.query(database.StudyModel).filter(database.StudyModel.id == bilateral_case["study_id"]).one()
        assert study.review_revision == 1
        assert study.status == "REVIEWED"
        revs = (
            db.query(database.ReviewModel)
            .filter(database.ReviewModel.image_id.in_([bilateral_case["img_l_id"], bilateral_case["img_r_id"]]))
            .all()
        )
        assert len(revs) == 2
        for rev in revs:
            assert rev.is_official_ground_truth is False
        left_review = db.query(database.ReviewModel).filter_by(image_id=bilateral_case["img_l_id"]).one()
        assert left_review.hitl_feedback["clinician_overrides"] == {"lesion_type": "simple_cyst"}
    finally:
        db.close()

    # 2. Idempotent replay: exact same payload and request_id -> returns same 200 and same review IDs
    resp2 = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
    assert resp2.status_code == 200
    data2 = resp2.json()
    assert data2 == data1

    altered_override = dict(payload)
    altered_override["reviews"] = [dict(review) for review in payload["reviews"]]
    altered_override["reviews"][0]["clinician_overrides"] = {"lesion_type": "endometrioma"}
    changed_override_response = client.post(
        "/api/reviews/batch",
        json=altered_override,
        headers=auth_tokens["doctor"],
    )
    assert changed_override_response.status_code == 409

    # Client telemetry can advance between retries; it is separately persisted and
    # must not change the identity of the same clinical review mutation.
    telemetry_retry = dict(payload)
    telemetry_retry["telemetry_tasks"] = [{"task_id": "task-left", "last_seq": 5}]
    resp3 = client.post("/api/reviews/batch", json=telemetry_retry, headers=auth_tokens["doctor"])
    assert resp3.status_code == 200, resp3.text
    assert resp3.json() == data1

    phan_hoi_ca_benh = client.get(f"/api/cases/{bilateral_case['study_id']}", headers=auth_tokens["doctor"])
    assert phan_hoi_ca_benh.status_code == 200, phan_hoi_ca_benh.text
    assert phan_hoi_ca_benh.json()["latest_review_request_id"] == req_id

    # 3. Same request_id but altered payload -> 409 conflict
    altered_payload = dict(payload)
    altered_payload["reviews"] = [dict(payload["reviews"][0])]
    resp4 = client.post("/api/reviews/batch", json=altered_payload, headers=auth_tokens["doctor"])
    assert resp4.status_code == 409

    # 4. Another actor attempting to use the same request_id -> 409
    resp5 = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["other_doctor"])
    assert resp5.status_code == 409


def test_diagnosis_only_edit_is_queued_without_mask_change(auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app
    from backend.db import database

    client = TestClient(app)
    lease = active_case_lease(client, bilateral_case["study_id"], auth_tokens["doctor"])
    left = {
        "image_id": bilateral_case["img_l_id"],
        "prediction_id": bilateral_case["pred_l_id"],
        "doctor_action": "ACCEPTED_RAW",
        "verified_mask_rle": bilateral_case["ai_mask"],
        "lesion_type": "simple_cyst",
        "orads": "O-RADS 2",
        "morphology_description": "Thành trơn",
    }
    right = {
        "image_id": bilateral_case["img_r_id"],
        "prediction_id": bilateral_case["pred_r_id"],
        "doctor_action": "ACCEPTED_RAW",
        "verified_mask_rle": bilateral_case["ai_mask"],
    }
    first = {
        "study_id": bilateral_case["study_id"],
        "expected_revision": 0,
        "request_id": str(uuid.uuid4()),
        "review_status": "DRAFT",
        **lease,
        "reviews": [left, right],
    }
    saved = client.post("/api/reviews/batch", json=first, headers=auth_tokens["doctor"])
    assert saved.status_code == 200, saved.text

    changed = {
        **left,
        "lesion_type": "mucinous_cystadenoma",
        "orads": "O-RADS 3",
        "morphology_description": "Thành không đều",
    }
    second = {
        **first,
        "expected_revision": 1,
        "request_id": str(uuid.uuid4()),
        "reviews": [changed, right],
        "review_status": "COMPLETED",
    }
    updated = client.post("/api/reviews/batch", json=second, headers=auth_tokens["doctor"])
    assert updated.status_code == 200, updated.text

    db = next(database.lay_db())
    try:
        latest_review = (
            db.query(database.ReviewModel)
            .filter_by(image_id=bilateral_case["img_l_id"])
            .order_by(database.ReviewModel.created_at.desc())
            .first()
        )
        assert latest_review is not None
        assert latest_review.doctor_action == "ACCEPTED_RAW"
        assert latest_review.hitl_feedback["clinician_overrides"] == {
            "lesion_type": "mucinous_cystadenoma",
            "orads": "O-RADS 3",
            "morphology_description": "Thành không đều",
        }
    finally:
        db.close()


@pytest.mark.parametrize("source", ["MANUAL", "manual_caliper", "MANUAL_CALIPER"])
def test_manual_calipers_are_saved_as_source_image_measurements(auth_tokens, bilateral_case, active_case_lease, source):
    from backend.app.main import app
    from backend.db import database

    db = next(database.lay_db())
    try:
        db.get(database.ImageModel, bilateral_case["img_l_id"]).pixel_spacing_mm = 0.1
        db.get(database.ImageModel, bilateral_case["img_l_id"]).calibration_source = source
        db.commit()
    finally:
        db.close()

    client = TestClient(app)
    lease = active_case_lease(client, bilateral_case["study_id"], auth_tokens["doctor"])
    payload = {
        "study_id": bilateral_case["study_id"],
        "expected_revision": 0,
        "request_id": str(uuid.uuid4()),
        **lease,
        "reviews": [
            {
                "image_id": bilateral_case["img_l_id"],
                "prediction_id": bilateral_case["pred_l_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
                "manual_calipers": [
                    {"label": "D1", "points": [[10, 20], [110, 20]]},
                    {"label": "D2", "points": [[20, 10], [20, 60]]},
                ],
            },
            {
                "image_id": bilateral_case["img_r_id"],
                "prediction_id": bilateral_case["pred_r_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
        ],
    }

    saved = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
    assert saved.status_code == 200, saved.text
    with Session(database.engine) as db:
        ban_xem_xet = db.query(database.ReviewModel).filter_by(image_id=bilateral_case["img_l_id"]).one()
        assert ban_xem_xet.max_diameter_mm == 10.0
        assert ban_xem_xet.ortho_diameter_mm == 5.0
        assert ban_xem_xet.hitl_feedback["manual_measurements"]["D1"]["diameter_px"] == 100.0
        assert ban_xem_xet.hitl_feedback["manual_measurements"]["D1"]["calibration_source"] == source
        assert ban_xem_xet.hitl_feedback["manual_calipers"][0]["coordinate_space"] == "decoded-source-image"
        assert ban_xem_xet.hitl_feedback["measurement_context"]["status"] == "AVAILABLE"
        # The audit trail must record the value actually persisted (manual D1), not the automatic one.
        audit = db.query(database.AuditLogModel).filter_by(entity_name="doctor_reviews", entity_id=ban_xem_xet.id).one()
        assert audit.details["dmax_mm"] == 10.0
        assert audit.details["previous_revision"] == 0
        assert audit.details["new_revision"] == 1

    loaded = client.get(f'/api/cases/{bilateral_case["study_id"]}', headers=auth_tokens["doctor"])
    assert loaded.status_code == 200, loaded.text
    image = next(item for item in loaded.json()["images"] if item["image_id"] == bilateral_case["img_l_id"])
    review = image["review"]
    assert review["max_diameter_mm"] == 10.0
    assert review["hitl_feedback"]["manual_measurements"]["D1"]["diameter_mm"] == 10.0

    out_of_bounds = {
        **payload,
        "request_id": str(uuid.uuid4()),
        "expected_revision": 1,
        "reviews": [dict(payload["reviews"][0]), dict(payload["reviews"][1])],
    }
    out_of_bounds["reviews"][0]["manual_calipers"] = [
        {"label": "D1", "points": [[10, 20], [640, 20]]},
    ]
    rejected = client.post("/api/reviews/batch", json=out_of_bounds, headers=auth_tokens["doctor"])
    assert rejected.status_code == 422, rejected.text


def test_review_batch_rejects_boolean_manual_caliper_coordinates(auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app

    client = TestClient(app)
    lease = active_case_lease(client, bilateral_case["study_id"], auth_tokens["doctor"])
    payload = {
        "study_id": bilateral_case["study_id"],
        "expected_revision": 0,
        "request_id": str(uuid.uuid4()),
        **lease,
        "reviews": [
            {
                "image_id": bilateral_case["img_l_id"],
                "prediction_id": bilateral_case["pred_l_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
                "manual_calipers": [
                    {"label": "D1", "points": [[True, 20], [110, 20]]},
                ],
            },
            {
                "image_id": bilateral_case["img_r_id"],
                "prediction_id": bilateral_case["pred_r_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
        ],
    }

    phan_hoi = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])

    assert phan_hoi.status_code == 422, phan_hoi.text
    assert any(
        "manual_calipers" in ".".join(str(part) for part in error.get("loc", [])) for error in phan_hoi.json()["detail"]
    )


def test_review_does_not_persist_mm_from_unverified_legacy_spacing(
    auth_tokens,
    bilateral_case,
    active_case_lease,
    tmp_path,
):
    import cv2
    import numpy as np

    from backend.app.main import app
    from backend.db import database

    duong_dan_nguon = tmp_path / "legacy-unverified-spacing.png"
    nguon = np.full((480, 640), 96, dtype=np.uint8)
    assert cv2.imwrite(str(duong_dan_nguon), nguon)
    db = next(database.lay_db())
    try:
        anh = db.get(database.ImageModel, bilateral_case["img_l_id"])
        anh.raw_path = str(duong_dan_nguon)
        anh.pixel_spacing_mm = 0.1
        anh.calibration_source = None
        db.commit()
    finally:
        db.close()

    client = TestClient(app)
    lease = active_case_lease(client, bilateral_case["study_id"], auth_tokens["doctor"])
    payload = {
        "study_id": bilateral_case["study_id"],
        "expected_revision": 0,
        "request_id": str(uuid.uuid4()),
        **lease,
        "reviews": [
            {
                "image_id": bilateral_case["img_l_id"],
                "prediction_id": bilateral_case["pred_l_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
            {
                "image_id": bilateral_case["img_r_id"],
                "prediction_id": bilateral_case["pred_r_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
        ],
    }

    saved = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
    assert saved.status_code == 200, saved.text
    with Session(database.engine) as db:
        ban_xem_xet = (
            db.query(database.ReviewModel)
            .filter_by(
                image_id=bilateral_case["img_l_id"],
            )
            .one()
        )
        assert ban_xem_xet.max_diameter_mm is None
        assert ban_xem_xet.ortho_diameter_mm is None
        assert ban_xem_xet.total_area_cm2 is None
        assert ban_xem_xet.hitl_feedback["measurement_context"]["calibration_source"] == "UNKNOWN"
        feedback = dict(ban_xem_xet.hitl_feedback)
        feedback["manual_measurements"] = {
            "D1": {
                "diameter_px": 100.0,
                "diameter_mm": 10.0,
                "calibrated": True,
                "calibration_source": "UNKNOWN",
            },
        }
        ban_xem_xet.max_diameter_mm = 10.0
        ban_xem_xet.ortho_diameter_mm = 5.0
        ban_xem_xet.total_area_cm2 = 0.5
        ban_xem_xet.hitl_feedback = feedback
        du_doan = db.get(database.PredictionModel, bilateral_case["pred_l_id"])
        du_doan.measurements = {
            "calibrated": True,
            "calibration_source": "UNKNOWN",
            "pixel_spacing_mm": 0.1,
            "max_diameter_mm": 10.0,
            "ortho_diameter_mm": 5.0,
            "total_area_cm2": 0.5,
        }
        du_doan.provenance_json = {
            "calibration_source": "UNKNOWN",
            "pixel_spacing_mm": 0.1,
        }
        db.commit()

    detail = client.get(
        f"/api/cases/{bilateral_case['study_id']}",
        headers=auth_tokens["doctor"],
    )
    assert detail.status_code == 200, detail.text
    detail_review = detail.json()["images"][0]["review"]
    assert detail_review["max_diameter_mm"] is None
    assert detail_review["ortho_diameter_mm"] is None
    assert detail_review["total_area_cm2"] is None
    assert detail_review["hitl_feedback"]["manual_measurements"]["D1"]["diameter_mm"] is None
    assert detail_review["hitl_feedback"]["manual_measurements"]["D1"]["calibrated"] is False
    detail_prediction = detail.json()["images"][0]["prediction"]
    assert detail_prediction["measurements"]["max_diameter_mm"] is None
    assert detail_prediction["measurements"]["pixel_spacing_mm"] is None
    assert detail_prediction["provenance"]["pixel_spacing_mm"] is None

    worklist = client.get("/api/cases", headers=auth_tokens["doctor"])
    assert worklist.status_code == 200, worklist.text
    worklist_case = next(row for row in worklist.json() if row["study_id"] == bilateral_case["study_id"])
    assert worklist_case["max_diameter_mm"] is None


def test_concurrent_batches_with_same_revision_commit_only_once(
    auth_tokens, bilateral_case, monkeypatch, tmp_path, active_case_lease
):
    from backend.app.main import app
    from backend.db import database
    from backend.services import review_service

    client = TestClient(app)

    left_path = tmp_path / "left.png"
    right_path = tmp_path / "right.png"
    left_path.touch()
    right_path.touch()

    db = next(database.lay_db())
    try:
        db.get(database.ImageModel, bilateral_case["img_l_id"]).raw_path = str(left_path)
        db.get(database.ImageModel, bilateral_case["img_r_id"]).raw_path = str(right_path)
        db.commit()
    finally:
        db.close()

    def measure_without_source(*_args, **_kwargs):
        return {
            "max_diameter_mm": None,
            "ortho_diameter_mm": None,
            "total_area_cm2": None,
        }

    monkeypatch.setattr(review_service, "decode_ultrasound_image", lambda _path: object())
    monkeypatch.setattr(review_service, "measure_source_mask", measure_without_source)

    lease = active_case_lease(client, bilateral_case["study_id"], auth_tokens["doctor"])

    def payload(request_id):
        return {
            "study_id": bilateral_case["study_id"],
            "expected_revision": 0,
            "request_id": request_id,
            **lease,
            "reviews": [
                {
                    "image_id": bilateral_case["img_l_id"],
                    "prediction_id": bilateral_case["pred_l_id"],
                    "doctor_action": "REJECTED_ALL",
                    "verified_mask_rle": bilateral_case["empty_mask"],
                    "clinician_overrides": {"lesion_type": "simple_cyst"},
                },
                {
                    "image_id": bilateral_case["img_r_id"],
                    "prediction_id": bilateral_case["pred_r_id"],
                    "doctor_action": "ACCEPTED_RAW",
                    "verified_mask_rle": bilateral_case["ai_mask"],
                },
            ],
        }

    def submit(request_id):
        return TestClient(app).post(
            "/api/reviews/batch",
            json=payload(request_id),
            headers=auth_tokens["doctor"],
        )

    request_ids = [str(uuid.uuid4()), str(uuid.uuid4())]
    with ThreadPoolExecutor(max_workers=2) as workers:
        responses = list(workers.map(submit, request_ids))

    assert sorted(response.status_code for response in responses) == [200, 409]

    db = next(database.lay_db())
    try:
        study = db.get(database.StudyModel, bilateral_case["study_id"])
        assert study.review_revision == 1
        assert (
            db.query(database.ReviewModel)
            .filter(database.ReviewModel.image_id.in_([bilateral_case["img_l_id"], bilateral_case["img_r_id"]]))
            .count()
            == 2
        )
        assert (
            db.query(database.ReviewBatchModel).filter(database.ReviewBatchModel.request_id.in_(request_ids)).count()
            == 1
        )
    finally:
        db.close()


def test_active_learning_queue_rolls_back_with_failed_review_batch(
    auth_tokens, bilateral_case, monkeypatch, tmp_path, active_case_lease
):
    from backend.app.main import app
    from backend.db import database
    from backend.services import review_service

    left_path = tmp_path / "queue-left.png"
    right_path = tmp_path / "queue-right.png"
    left_path.touch()
    right_path.touch()
    db = next(database.lay_db())
    try:
        db.get(database.ImageModel, bilateral_case["img_l_id"]).raw_path = str(left_path)
        db.get(database.ImageModel, bilateral_case["img_r_id"]).raw_path = str(right_path)
        db.commit()
    finally:
        db.close()

    calls = []

    def fail_while_measuring_second_image(*_args, **_kwargs):
        calls.append(True)
        if len(calls) == 2:
            raise RuntimeError("simulated second-image measurement failure")
        return {
            "max_diameter_mm": None,
            "ortho_diameter_mm": None,
            "total_area_cm2": None,
        }

    monkeypatch.setattr(review_service, "decode_ultrasound_image", lambda _path: object())
    monkeypatch.setattr(review_service, "measure_source_mask", fail_while_measuring_second_image)

    client = TestClient(app, raise_server_exceptions=False)
    lease = active_case_lease(client, bilateral_case["study_id"], auth_tokens["doctor"])
    payload = {
        "study_id": bilateral_case["study_id"],
        "expected_revision": 0,
        "request_id": str(uuid.uuid4()),
        **lease,
        "reviews": [
            {
                "image_id": bilateral_case["img_l_id"],
                "prediction_id": bilateral_case["pred_l_id"],
                "doctor_action": "REJECTED_ALL",
                "verified_mask_rle": bilateral_case["empty_mask"],
                "clinician_overrides": {"lesion_type": "simple_cyst"},
            },
            {
                "image_id": bilateral_case["img_r_id"],
                "prediction_id": bilateral_case["pred_r_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
        ],
    }

    phan_hoi = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])

    assert phan_hoi.status_code == 500
    assert len(calls) == 2
    db = next(database.lay_db())
    try:
        danh_sach_ma_anh = [bilateral_case["img_l_id"], bilateral_case["img_r_id"]]
        assert db.query(database.ReviewModel).filter(database.ReviewModel.image_id.in_(danh_sach_ma_anh)).count() == 0
        assert db.get(database.StudyModel, bilateral_case["study_id"]).review_revision == 0
    finally:
        db.close()


def test_legacy_endpoints_require_expected_revision_and_request_id(auth_tokens, bilateral_case):
    from backend.app.main import app

    client = TestClient(app)
    # 1. Missing expected_revision -> 422
    payload_no_rev = {
        "image_id": bilateral_case["img_l_id"],
        "prediction_id": bilateral_case["pred_l_id"],
        "doctor_action": "ACCEPTED_RAW",
        "verified_mask_rle": bilateral_case["ai_mask"],
        "request_id": str(uuid.uuid4()),
    }
    resp1 = client.post("/api/review", json=payload_no_rev, headers=auth_tokens["doctor"])
    assert resp1.status_code == 422

    # 2. Missing request_id -> 422
    payload_no_req_id = {
        "image_id": bilateral_case["img_l_id"],
        "prediction_id": bilateral_case["pred_l_id"],
        "doctor_action": "ACCEPTED_RAW",
        "verified_mask_rle": bilateral_case["ai_mask"],
        "expected_revision": 0,
    }
    resp2 = client.post("/api/review", json=payload_no_req_id, headers=auth_tokens["doctor"])
    assert resp2.status_code == 422


def test_bilateral_study_requires_both_sides(auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app

    client = TestClient(app)
    # Batch submitting only 1 image on a bilateral study -> 422
    payload = {
        "study_id": bilateral_case["study_id"],
        "expected_revision": 0,
        "request_id": str(uuid.uuid4()),
        "reviews": [
            {
                "image_id": bilateral_case["img_l_id"],
                "prediction_id": bilateral_case["pred_l_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            }
        ],
    }
    payload.update(active_case_lease(client, bilateral_case["study_id"], auth_tokens["doctor"]))
    resp = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
    assert resp.status_code == 422


@pytest.mark.parametrize("final_status", ["SIGNED_PRELIM", "APPROVED", "LOCKED"])
def test_finalized_case_rejects_review_mutations(
    auth_tokens, bilateral_case, active_case_lease, final_status, seed_historical_prelim,
):
    from backend.app.main import app
    from backend.db import database

    client = TestClient(app)
    _set_exam_status(bilateral_case["study_id"], "IN_PROGRESS")
    setup_payload = _manual_payload(bilateral_case, complete_exam=True)
    setup_payload.update(active_case_lease(client, setup_payload["study_id"], auth_tokens["doctor"]))
    saved = client.post("/api/reviews/batch", json=setup_payload, headers=auth_tokens["doctor"])
    assert saved.status_code == 200, saved.text

    if final_status == "SIGNED_PRELIM":
        with database.SessionLocal() as db:
            seed_historical_prelim(db, db.get(database.StudyModel, bilateral_case["study_id"]))
    else:
        url = f"/api/cases/{bilateral_case['study_id']}/sign-off"
        body = {"conclusion": "Kết luận bác sĩ.", "final_status": "APPROVED"}
        signed = client.post(
            url, json={**body, "expected_revision": saved.json()["review_revision"]}, headers=auth_tokens["doctor"]
        )
        assert signed.status_code == 200, signed.text
    if final_status == "LOCKED":
        locked = client.post(f"/api/cases/{bilateral_case['study_id']}/lock", headers=auth_tokens["doctor"])
        assert locked.status_code == 200, locked.text

    payload = {
        "study_id": bilateral_case["study_id"],
        "expected_revision": 0,
        "request_id": str(uuid.uuid4()),
        "reviews": [
            {
                "image_id": bilateral_case["img_l_id"],
                "prediction_id": bilateral_case["pred_l_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
            {
                "image_id": bilateral_case["img_r_id"],
                "prediction_id": bilateral_case["pred_r_id"],
                "doctor_action": "ACCEPTED_RAW",
                "verified_mask_rle": bilateral_case["ai_mask"],
            },
        ],
    }
    phan_hoi = TestClient(app).post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])

    assert phan_hoi.status_code == 409
    db = next(database.lay_db())
    try:
        study = db.get(database.StudyModel, bilateral_case["study_id"])
        assert study.status == final_status
        assert study.review_revision >= 1
    finally:
        db.close()


def test_batch_rejects_mixed_review_status(auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app

    client = TestClient(app)
    payload = {
        "study_id": bilateral_case["study_id"],
        "expected_revision": 0,
        "request_id": str(uuid.uuid4()),
        "review_status": "COMPLETED",
        "reviews": [
            {
                "image_id": bilateral_case[key],
                "prediction_id": None,
                "doctor_action": "MODIFIED",
                "verified_mask_rle": bilateral_case["ai_mask"],
                "review_status": status,
            }
            for key, status in [("img_l_id", "DRAFT"), ("img_r_id", "COMPLETED")]
        ],
    }
    payload.update(active_case_lease(client, payload["study_id"], auth_tokens["doctor"]))
    response = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
    assert response.status_code == 422, response.text


def test_mask_agreement_reports_dice_and_changed_pixels():
    import numpy as np

    from backend.services.review_service import _do_dong_thuan_mat_na

    ai = np.zeros((10, 10), np.uint8)
    ai[0:4, 0:5] = 1  # 20 px
    clinician = np.zeros((10, 10), np.uint8)
    clinician[0:4, 0:3] = 1  # 12 px, all inside the AI proposal
    assert _do_dong_thuan_mat_na(ai, clinician) == {"dice": 0.75, "changed_pixels": 8}
    assert _do_dong_thuan_mat_na(np.zeros((4, 4)), np.zeros((4, 4))) == {"dice": 1.0, "changed_pixels": 0}


def _manual_payload(case, **extra):
    return {
        "study_id": case["study_id"],
        "expected_revision": 0,
        "request_id": str(uuid.uuid4()),
        "reviews": [
            {
                "image_id": case[key],
                "prediction_id": None,
                "doctor_action": "MODIFIED",
                "verified_mask_rle": case["ai_mask"],
                "clinical_notes": "Rà soát thủ công",
            }
            for key in ("img_l_id", "img_r_id")
        ],
        **extra,
    }


def _set_exam_status(study_id, value):
    from backend.db import database

    with database.SessionLocal() as db:
        db.get(database.StudyModel, study_id).exam_status = value
        db.commit()


def test_complete_exam_saves_review_and_completes_in_one_revision(auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app
    from backend.db import database

    client = TestClient(app)
    _set_exam_status(bilateral_case["study_id"], "IN_PROGRESS")
    payload = _manual_payload(bilateral_case, complete_exam=True)
    payload.update(active_case_lease(client, payload["study_id"], auth_tokens["doctor"]))
    response = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
    assert response.status_code == 200, response.text
    assert response.json()["review_revision"] == 1
    assert response.json()["exam_status"] == "COMPLETED"
    assert client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"]).json() == response.json()
    with database.SessionLocal() as db:
        study = db.get(database.StudyModel, payload["study_id"])
        assert (study.exam_status, study.report_status, study.review_revision) == ("COMPLETED", "REVIEWED", 1)
        actions = [
            row.action_type
            for row in db.query(database.AuditLogModel).filter_by(entity_id=payload["study_id"]).all()
        ]
        assert actions.count("EXAM_COMPLETED") == 1
        assert db.query(database.CaseLeaseModel).filter_by(study_id=payload["study_id"]).count() == 0


@pytest.mark.parametrize("exam_status", ["WAITING"])
def test_complete_exam_rolls_back_review_when_exam_not_in_progress(
    auth_tokens, bilateral_case, active_case_lease, exam_status
):
    from backend.app.main import app
    from backend.db import database

    client = TestClient(app)
    payload = _manual_payload(bilateral_case, complete_exam=True)
    payload.update(active_case_lease(client, payload["study_id"], auth_tokens["doctor"]))
    # Reproduce a stored historical mismatch, bypassing the ORM's image-state repair.
    with database.SessionLocal.begin() as db:
        db.execute(update(database.StudyModel).where(
            database.StudyModel.id == bilateral_case["study_id"]
        ).values(exam_status=exam_status))
        assert db.get(database.StudyModel, bilateral_case["study_id"]).exam_status == exam_status
    response = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
    assert response.status_code == 409, response.text
    with database.SessionLocal() as db:
        study = db.get(database.StudyModel, payload["study_id"])
        assert (study.report_status, study.review_revision) == ("ANALYZED", 0)
        assert db.query(database.ReviewModel).filter(
            database.ReviewModel.image_id.in_([bilateral_case["img_l_id"], bilateral_case["img_r_id"]])
        ).count() == 0


def test_complete_exam_rejects_draft(auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app

    client = TestClient(app)
    payload = _manual_payload(bilateral_case, complete_exam=True, review_status="DRAFT")
    payload.update(active_case_lease(client, payload["study_id"], auth_tokens["doctor"]))
    assert client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"]).status_code == 422


def test_atomic_completion_then_sign_off_binds_to_returned_revision(auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app

    client = TestClient(app)
    _set_exam_status(bilateral_case["study_id"], "IN_PROGRESS")
    payload = _manual_payload(bilateral_case, complete_exam=True)
    payload.update(active_case_lease(client, payload["study_id"], auth_tokens["doctor"]))
    saved = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
    assert saved.status_code == 200, saved.text
    url = f"/api/cases/{payload['study_id']}/sign-off"
    body = {"conclusion": "Kết luận bác sĩ.", "final_status": "APPROVED"}
    assert client.post(url, json={**body, "expected_revision": 0}, headers=auth_tokens["doctor"]).status_code == 409
    signed = client.post(
        url, json={**body, "expected_revision": saved.json()["review_revision"]}, headers=auth_tokens["doctor"]
    )
    assert signed.status_code == 200, signed.text
    assert signed.json()["status"] == "APPROVED"
    assert signed.json()["review_revision"] == saved.json()["review_revision"] + 1
