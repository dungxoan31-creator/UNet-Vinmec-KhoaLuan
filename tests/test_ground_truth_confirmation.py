"""Official ground truth requires explicit confirmation of the latest finalized mask by the assigned doctor."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import AuditLogModel, ImageModel, ReviewModel, SessionLocal
from backend.services.inference_engine import InferenceEngine
from tests.helpers.fixture_factory import create_test_facility, create_test_image, create_test_study, create_test_user

MASK = {"shape": [512, 512], "first_val": 0, "counts": [1000, 500, 262144 - 1500]}


def _token(user, role="DOCTOR"):
    return {
        "Authorization": f"Bearer {create_access_token({'sub': user.id, 'uid': user.id, 'role': role, 'facility_id': user.facility_id})}"
    }


def _review(db, image_id, *, minutes=0, status="COMPLETED", official=False, confirmed_by=None):
    review = ReviewModel(
        id=f"rev-{uuid.uuid4().hex[:10]}",
        image_id=image_id,
        doctor_user_id=db.get(ImageModel, image_id).visit.assignee_id,
        doctor_action="MODIFIED",
        verified_mask_rle=MASK,
        hitl_feedback={"review_status": status, "disposition": "INCLUDED"},
        ground_truth_confirmed_by=db.get(ImageModel, image_id).visit.assignee_id if (official and confirmed_by is None) else None,
        created_at=datetime.now(UTC) + timedelta(minutes=minutes),
    )
    db.add(review)
    db.commit()
    if official and confirmed_by:
        review.ground_truth_confirmed_by = confirmed_by
        review.ground_truth_confirmed_at = datetime.now(UTC)
        review.ground_truth_mask_sha256 = hashlib.sha256(
            InferenceEngine.rle_to_mask(MASK).astype("uint8").tobytes()
        ).hexdigest()
        db.commit()
    return review


@pytest.fixture
def gt_env():
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        fac = create_test_facility(db, f"fac-gt-{suffix}", f"GT {suffix}", f"GT-{suffix}")
        doc = create_test_user(db, ma_co_so=fac.id, role="DOCTOR")
        other = create_test_user(db, ma_co_so=fac.id, role="DOCTOR")
        admin = create_test_user(db, ma_co_so=fac.id, role="ADMIN")
        study = create_test_study(db, ma_co_so=fac.id, ma_nguoi_duoc_giao=doc.id, status="REVIEWED")
        image = create_test_image(db, ma_ca_chup=study.id)
        yield {"db": db, "fac": fac, "doc": doc, "other": other, "admin": admin, "study": study, "image": image}


def _confirm(client, env, review_id, user=None, role="DOCTOR"):
    url = f"/api/cases/{env['study'].id}/images/{env['image'].id}/reviews/{review_id}/ground-truth-confirmation"
    return client.post(url, headers=_token(user or env["doc"], role), json={"overlay_qc_confirmed": True})


def test_new_review_defaults_to_not_official(gt_env):
    review = _review(gt_env["db"], gt_env["image"].id)
    assert review.is_official_ground_truth is False
    assert review.ground_truth_confirmed_by is None


def test_assigned_doctor_confirms_latest_finalized_mask_once(gt_env):
    db = gt_env["db"]
    review = _review(db, gt_env["image"].id)
    expected_sha = hashlib.sha256(InferenceEngine.rle_to_mask(MASK).astype("uint8").tobytes()).hexdigest()
    with TestClient(app) as client:
        first = _confirm(client, gt_env, review.id)
        second = _confirm(client, gt_env, review.id)
    assert first.status_code == 200, first.text
    assert second.status_code == 200 and second.json()["confirmed_at"] == first.json()["confirmed_at"]
    db.refresh(review)
    assert review.is_official_ground_truth is True
    assert review.ground_truth_confirmed_by == gt_env["doc"].id
    assert review.ground_truth_confirmed_at is not None
    assert review.ground_truth_mask_sha256 == expected_sha
    assert review.hitl_feedback["overlay_qc"]["mask_sha256"] == expected_sha
    assert review.hitl_feedback["overlay_qc"]["alpha"] == 0.4
    audits = db.query(AuditLogModel).filter_by(action_type="GROUND_TRUTH_CONFIRMED", entity_id=review.id).count()
    assert audits == 1


@pytest.mark.parametrize("payload", [None, {}, {"overlay_qc_confirmed": False}, {"overlay_qc_confirmed": 1}])
def test_official_confirmation_requires_explicit_visual_overlay_qc(gt_env, payload):
    review = _review(gt_env["db"], gt_env["image"].id)
    url = f"/api/cases/{gt_env['study'].id}/images/{gt_env['image'].id}/reviews/{review.id}/ground-truth-confirmation"
    with TestClient(app) as client:
        response = client.post(url, headers=_token(gt_env["doc"]), json=payload)
    assert response.status_code == 422, response.text
    gt_env["db"].refresh(review)
    assert review.is_official_ground_truth is False


def test_superseded_or_draft_versions_cannot_be_confirmed(gt_env):
    db = gt_env["db"]
    older = _review(db, gt_env["image"].id, minutes=-5)
    draft = _review(db, gt_env["image"].id, status="DRAFT")
    with TestClient(app) as client:
        assert _confirm(client, gt_env, older.id).status_code == 409
        assert _confirm(client, gt_env, draft.id).status_code == 409
    db.refresh(older)
    db.refresh(draft)
    assert older.is_official_ground_truth is False and draft.is_official_ground_truth is False


def test_only_assigned_doctor_may_confirm(gt_env):
    review = _review(gt_env["db"], gt_env["image"].id)
    with TestClient(app) as client:
        assert _confirm(client, gt_env, review.id, gt_env["other"]).status_code in (403, 404)
        assert _confirm(client, gt_env, review.id, gt_env["admin"], role="ADMIN").status_code == 403
    gt_env["db"].refresh(review)
    assert review.is_official_ground_truth is False


def test_dashboard_counts_only_confirmed_latest_real_ground_truth(gt_env):
    db = gt_env["db"]
    doc = gt_env["doc"]
    seeded_study = create_test_study(db, ma_co_so=gt_env["fac"].id, ma_nguoi_duoc_giao=doc.id, status="REVIEWED")
    seeded_image = create_test_image(db, ma_ca_chup=seeded_study.id)
    with pytest.raises(IntegrityError):
        _review(db, seeded_image.id, official=True)
    db.rollback()
    seeded = _review(db, seeded_image.id, official=True, confirmed_by=doc.id)
    db.add(AuditLogModel(entity_name="doctor_reviews", entity_id=seeded.id,
                         actor_id=doc.id, action_type="DEMO_CLINICAL_REVIEW"))
    db.commit()
    # Demo/seed study confirmed through the flag still stays out of official statistics.
    demo_study = create_test_study(
        db, ma_co_so=gt_env["fac"].id, ma_nguoi_duoc_giao=doc.id, status="REVIEWED", is_demo=True
    )
    _review(db, create_test_image(db, ma_ca_chup=demo_study.id).id, official=True, confirmed_by=doc.id)
    # Confirmed, then superseded by an edited mask: not counted until reconfirmed.
    edited_study = create_test_study(db, ma_co_so=gt_env["fac"].id, ma_nguoi_duoc_giao=doc.id, status="REVIEWED")
    edited_image = create_test_image(db, ma_ca_chup=edited_study.id)
    _review(db, edited_image.id, minutes=-5, official=True, confirmed_by=doc.id)
    _review(db, edited_image.id)
    # The one real, confirmed, current ground truth.
    real = _review(db, gt_env["image"].id)
    with TestClient(app) as client:
        assert _confirm(client, gt_env, real.id).status_code == 200
        stats = client.get("/api/stats", headers=_token(doc))
    assert stats.status_code == 200, stats.text
    assert stats.json()["ground_truth_confirmed"] == 1
    assert stats.json()["doctor_approved_cases"] == 1
