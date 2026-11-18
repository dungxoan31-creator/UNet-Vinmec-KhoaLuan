"""Real API/SQLite regression tests: no inference or persistence mocks."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

pytest_plugins = ["tests.test_review_batch"]


@pytest.mark.parametrize("mode", ["manual", "mixed"])
def test_manual_draft_complete_roundtrip(mode, auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app
    from backend.db import database as d

    c = bilateral_case
    with Session(d.engine) as db:
        for image_id in [c["img_l_id"], c["img_r_id"]] if mode == "manual" else [c["img_l_id"]]:
            db.query(d.PredictionModel).filter_by(image_id=image_id).delete()
        db.commit()
        prediction_count = db.query(d.PredictionModel).count()
    with TestClient(app) as client:
        lease = active_case_lease(client, c["study_id"], auth_tokens["doctor"])
        rows = [
            {
                "image_id": c[f"img_{side}_id"],
                "prediction_id": c[f"pred_{side}_id"] if mode == "mixed" and side == "r" else None,
                "doctor_action": "ACCEPTED_RAW" if mode == "mixed" and side == "r" else "MODIFIED",
                "verified_mask_rle": c["ai_mask"],
                "clinical_notes": "Bác sĩ ghi nhận",
                "lesion_type": "Chưa đánh giá",
            }
            for side in ["l", "r"]
        ]
        payload = dict(
            study_id=c["study_id"],
            expected_revision=0,
            request_id=str(uuid.uuid4()),
            review_status="DRAFT",
            reviews=rows[:1],
            **lease,
        )
        response = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
        assert response.status_code == 200, response.text
        fresh = client.get(f"/api/cases/{c['study_id']}", headers=auth_tokens["doctor"]).json()
        assert fresh["status"] != "REVIEWED"
        saved = next(i for i in fresh["images"] if i["image_id"] == rows[0]["image_id"])["review"]
        assert saved["review_status"] == "DRAFT"
        assert saved["result_source"] == "MANUAL"
        assert saved["verified_mask_rle"] == rows[0]["verified_mask_rle"]
        assert saved["clinical_notes"] == rows[0]["clinical_notes"]
        payload.update(expected_revision=1, request_id=str(uuid.uuid4()), review_status="COMPLETED", reviews=rows)
        response = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
        assert response.status_code == 200, response.text
        assert client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"]).json() == response.json()
        fresh = client.get(f"/api/cases/{c['study_id']}", headers=auth_tokens["doctor"]).json()
        assert fresh["status"] == "REVIEWED"
        assert fresh["review_revision"] == 2
        assert all(i["review"]["review_status"] == "COMPLETED" for i in fresh["images"])
        stale = {**payload, "request_id": str(uuid.uuid4())}
        assert client.post("/api/reviews/batch", json=stale, headers=auth_tokens["doctor"]).status_code == 409
        assert client.post("/api/reviews/batch", json=stale, headers=auth_tokens["admin"]).status_code == 403
        assert client.post("/api/generate-report", headers=auth_tokens["doctor"]).status_code == 501
    with Session(d.engine) as db:
        assert db.query(d.PredictionModel).count() == prediction_count
        assert db.query(d.ReviewModel).filter(d.ReviewModel.image_id.in_([c["img_l_id"], c["img_r_id"]])).count() == 3
        assert db.query(d.AuditLogModel).filter_by(entity_id=saved["review_id"]).count() == 1


def test_manual_invalid_completion_is_atomic(auth_tokens, bilateral_case, active_case_lease):
    from backend.app.main import app
    from backend.db import database as d

    c = bilateral_case
    with TestClient(app) as client:
        lease = active_case_lease(client, c["study_id"], auth_tokens["doctor"])
        row = dict(
            image_id=c["img_l_id"],
            prediction_id=None,
            doctor_action="MODIFIED",
            verified_mask_rle=c["ai_mask"],
            disposition="EXCLUDED",
        )
        payload = dict(
            study_id=c["study_id"], expected_revision=0, request_id=str(uuid.uuid4()), reviews=[row], **lease
        )
        # Missing image cannot be silently treated as completed.
        assert client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"]).status_code == 422
        payload["reviews"].append({**row, "image_id": c["img_r_id"], "disposition": "INCLUDED"})
        # Exclusion requires an explicit reason.
        assert client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"]).status_code == 422
        row["exclusion_reason"] = "Mặt cắt không dùng cho kết luận"
        row["review_status"] = "DRAFT"
        # An inner draft must never be silently promoted by the batch default.
        assert client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"]).status_code == 422
        row["review_status"] = "COMPLETED"
        saved = client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"])
        assert saved.status_code == 200, saved.text
        payload.update(expected_revision=1, request_id=str(uuid.uuid4()))
        payload["reviews"][1]["verified_mask_rle"] = {"shape": [512, 512], "counts": [1], "first_val": 0}
        assert client.post("/api/reviews/batch", json=payload, headers=auth_tokens["doctor"]).status_code == 422
        payload["reviews"][1]["verified_mask_rle"] = c["ai_mask"]
        assert client.post("/api/reviews/batch", json=payload, headers=auth_tokens["other_doctor"]).status_code == 403
    with Session(d.engine) as db:
        assert db.get(d.StudyModel, c["study_id"]).review_revision == 1
        assert db.query(d.ReviewModel).filter(d.ReviewModel.image_id.in_([c["img_l_id"], c["img_r_id"]])).count() == 2
