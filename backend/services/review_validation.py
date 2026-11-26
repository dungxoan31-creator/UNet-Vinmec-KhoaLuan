"""Validate that a review decision matches its submitted segmentation mask."""

import numpy as np
from fastapi import HTTPException

from backend.core.study_domains import REPORT_REVIEWED_STATUSES, has_completed_review
from backend.db.database import UserModel
from backend.services.user_roles import co_vai_tro


def validate_review_mask(action: str, mat_na_cuoi_cung: np.ndarray, predicted_mask: np.ndarray) -> None:
    unchanged = np.array_equal(mat_na_cuoi_cung, predicted_mask)
    if action == "ACCEPTED_RAW" and not unchanged:
        raise HTTPException(status_code=422, detail="ACCEPTED_RAW requires the original prediction mask")
    if action == "MODIFIED" and unchanged:
        raise HTTPException(status_code=422, detail="MODIFIED requires an edited mask")
    if action == "MODIFIED" and not np.any(mat_na_cuoi_cung):
        raise HTTPException(status_code=422, detail="MODIFIED requires a nonempty mask; use REJECTED_ALL")
    if action == "REJECTED_ALL" and np.any(mat_na_cuoi_cung):
        raise HTTPException(status_code=422, detail="REJECTED_ALL requires an empty mask")


def validate_exam_completion(study, db, *, require_notes: bool = False) -> None:
    superseded = {image.replaces_image_id for image in study.images if image.replaces_image_id}
    images = [image for image in study.images if image.id not in superseded]
    missing = []
    if not study.patient:
        missing.append("liên kết hồ sơ bệnh nhân")
    assignee = db.get(UserModel, study.assignee_id) if study.assignee_id else None
    if not assignee or assignee.facility_id != study.facility_id or not assignee.is_active or not co_vai_tro(assignee, "DOCTOR"):
        missing.append("phân công bác sĩ phụ trách")
    if not images:
        missing.append("tải ít nhất một ảnh siêu âm")
    elif len(images) > 2:
        missing.append("giữ tối đa hai ảnh siêu âm trong ca")
    if study.ovary_side == "BOTH" and not {"L", "R"}.issubset(image.laterality for image in images):
        missing.append("bổ sung ảnh cho đủ hai bên trái và phải")
    for index, image in enumerate(images, 1):
        side = {"L": "bên trái", "R": "bên phải"}.get(image.laterality, f"số {index}")
        if image.quality_status in {"NEEDS_REUPLOAD", "REJECTED"}:
            missing.append(f"tải lại ảnh {side}")
        review = max(
            image.reviews,
            key=lambda row: (
                row.created_at is not None,
                row.created_at.replace(tzinfo=None) if hasattr(row.created_at, "replace") else row.created_at,
                row.id,
            ),
            default=None,
        )
        reviewer = db.get(UserModel, review.doctor_user_id) if review and review.doctor_user_id else None
        if (
            not reviewer or reviewer.facility_id != study.facility_id
            or not has_completed_review(review.doctor_user_id, review.hitl_feedback)
            or not isinstance(review.verified_mask_rle, (dict, list))
        ):
            missing.append(f"lưu rà soát hoàn chỉnh cho ảnh {side}")
        elif require_notes and not (review.clinical_notes or "").strip():
            missing.append(f"bổ sung nhận định lâm sàng cho ảnh {side}")
    if images and not missing and study.report_status not in REPORT_REVIEWED_STATUSES:
        missing.append("lưu xác nhận rà soát toàn bộ ca khám")
    if missing:
        raise HTTPException(status_code=422, detail="Cần " + " · ".join(missing) + ".")
