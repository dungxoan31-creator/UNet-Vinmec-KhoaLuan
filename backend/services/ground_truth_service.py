"""Official ground truth: explicit expert confirmation of one finalized mask version.

Rules (user decision 2026-11-15):
- A normal review is never official; only the doctor assigned to the case may confirm.
- Only the latest, non-draft, included review of an image can be confirmed; the confirmer,
  time and mask hash are stored. An edited mask is a new review row and must be reconfirmed.
- Official statistics count only confirmed, current ground truth from non-demo cases.
"""

import hashlib
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import and_, exists, or_, select
from sqlalchemy.orm import Session, aliased

from backend.db.database import AuditLogModel, ImageModel, ReviewModel, StudyModel, UserModel
from backend.services.inference_engine import InferenceEngine


def la_ca_demo():
    return StudyModel.is_demo.is_(True)


def _khong_co_ban_moi_hon(review=ReviewModel):
    newer = aliased(ReviewModel)
    return ~exists().where(
        newer.image_id == review.image_id,
        or_(newer.created_at > review.created_at, and_(newer.created_at == review.created_at, newer.id > review.id)),
    )


def dieu_kien_ground_truth_chinh_thuc():
    """Boolean filter on ReviewModel for official statistics (no joins required)."""
    real_images = select(ImageModel.id).join(StudyModel, ImageModel.study_id == StudyModel.id).where(~la_ca_demo())
    clinical_confirmer = exists(
        select(1).select_from(ImageModel)
        .join(StudyModel, StudyModel.id == ImageModel.visit_id)
        .join(UserModel, UserModel.id == ReviewModel.ground_truth_confirmed_by)
        .where(ImageModel.id == ReviewModel.image_id, UserModel.facility_id == StudyModel.facility_id)
        .correlate(ReviewModel)
    )
    simulated_review = exists().where(
        AuditLogModel.entity_name == "doctor_reviews",
        AuditLogModel.entity_id == ReviewModel.id,
        AuditLogModel.action_type == "DEMO_CLINICAL_REVIEW",
    )
    return and_(
        ReviewModel.is_official_ground_truth.is_(True),
        ReviewModel.ground_truth_confirmed_by.isnot(None),
        ReviewModel.ground_truth_confirmed_at.isnot(None),
        ReviewModel.ground_truth_mask_sha256.isnot(None),
        _khong_co_ban_moi_hon(),
        ReviewModel.image_id.in_(real_images),
        clinical_confirmer,
        ~simulated_review,
    )


def ma_bam_mat_na(review: ReviewModel) -> str:
    mask = InferenceEngine.rle_to_mask(review.verified_mask_rle)
    return hashlib.sha256(mask.astype("uint8").tobytes()).hexdigest()


def _ket_qua(review: ReviewModel) -> dict:
    return {
        "review_id": review.id,
        "image_id": review.image_id,
        "is_official_ground_truth": bool(review.is_official_ground_truth),
        "confirmed_by": review.ground_truth_confirmed_by,
        "confirmed_at": review.ground_truth_confirmed_at.replace(tzinfo=UTC).isoformat()
        if review.ground_truth_confirmed_at
        else None,
        "mask_sha256": review.ground_truth_mask_sha256,
    }


def xac_nhan_ground_truth(
    db: Session,
    user: UserModel,
    study: StudyModel,
    image_id: str,
    review_id: str,
    *,
    overlay_qc_confirmed: bool = False,
) -> dict:
    from backend.services.case_lease_service import khoa_ca_benh_de_ghi
    from backend.services.correction_access import require_case_edit_access

    khoa_ca_benh_de_ghi(db, study.id)
    db.refresh(study)
    require_case_edit_access(db, user, study, allow_finalized=True)
    if study.assignee_id != user.id:
        raise HTTPException(
            status_code=403, detail="Chỉ bác sĩ được phân công duyệt ca mới được xác nhận ground truth."
        )
    if overlay_qc_confirmed is not True:
        raise HTTPException(status_code=422, detail="Bác sĩ phải xác nhận đã kiểm tra lớp phủ ảnh gốc và mask.")
    review = (
        db.query(ReviewModel)
        .join(ImageModel, ReviewModel.image_id == ImageModel.id)
        .filter(ReviewModel.id == review_id, ImageModel.id == image_id, ImageModel.study_id == study.id)
        .with_for_update()
        .first()
    )
    if review is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản rà soát của ảnh trong ca.")
    if review.ground_truth_confirmed_by:
        return _ket_qua(review)
    is_latest = db.query(ReviewModel.id).filter(ReviewModel.id == review.id, _khong_co_ban_moi_hon()).first()
    if is_latest is None:
        raise HTTPException(
            status_code=409, detail="Mask đã có phiên bản mới hơn; hãy xác nhận phiên bản rà soát mới nhất."
        )
    feedback = review.hitl_feedback if isinstance(review.hitl_feedback, dict) else {}
    if feedback.get("review_status") == "DRAFT" or feedback.get("disposition") == "EXCLUDED":
        raise HTTPException(status_code=409, detail="Chỉ xác nhận được bản rà soát đã chốt và được đưa vào phân tích.")
    try:
        mask_sha256 = ma_bam_mat_na(review)
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        raise HTTPException(status_code=422, detail="Không thể đọc mask của bản rà soát.") from exc

    review.ground_truth_confirmed_by = user.id
    review.ground_truth_confirmed_at = datetime.now(UTC)
    review.ground_truth_mask_sha256 = mask_sha256
    overlay_qc = {
        "confirmed": True,
        "confirmed_by": user.id,
        "confirmed_at": review.ground_truth_confirmed_at.isoformat(),
        "mask_sha256": mask_sha256,
        "alpha": 0.4,
        "coordinate_space": "decoded-source-image",
    }
    review.hitl_feedback = {**feedback, "overlay_qc": overlay_qc}
    db.add(
        AuditLogModel(
            entity_name="review",
            entity_id=review.id,
            action_type="GROUND_TRUTH_CONFIRMED",
            actor_id=user.id,
            details={"study_id": study.id, "image_id": image_id, "mask_sha256": mask_sha256, "overlay_qc": overlay_qc},
        )
    )
    db.commit()
    db.refresh(review)
    return _ket_qua(review)
