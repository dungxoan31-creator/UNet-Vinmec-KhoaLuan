"""
Service for atomic batch review persistence, revision validation, and idempotency tracking.
"""

import hashlib
import json
import logging
import math
import os
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from backend.core.study_domains import ExamStatus
from backend.db.database import (
    AuditLogModel,
    HITLEventModel,
    HITLSessionModel,
    ImageModel,
    PredictionModel,
    ReviewBatchModel,
    ReviewModel,
    StudyModel,
    UserModel,
)
from backend.schemas.schemas import BatchReviewRequest, DoctorReviewRequest
from backend.services.case_lease_service import thu_hoi_moi_quyen_giu_ca_benh, yeu_cau_quyen_giu_ca_benh_dang_hoat_dong
from backend.services.correction_access import require_case_edit_access, yeu_cau_truy_cap_doc_ca_benh
from backend.services.image_service import decode_ultrasound_image, lay_hieu_chuan_anh
from backend.services.measurement_safety import TRUSTED_CALIBRATION_SOURCES
from backend.services.review_validation import validate_exam_completion, validate_review_mask
from backend.services.source_measurements import measure_source_mask
from backend.services.user_roles import co_vai_tro

_DANH_SACH_TRANG_THAI_BAN_XEM_XET_CUOI_CUNG = {"SIGNED_PRELIM", "APPROVED", "LOCKED"}

logger = logging.getLogger(__name__)


def _review_diagnosis_overrides(db: Session, yeu_cau_ban_xem_xet: DoctorReviewRequest) -> dict[str, Any]:
    """Capture new or changed clinician descriptors relative to the prior saved review."""
    previous = (
        db.query(ReviewModel)
        .filter(ReviewModel.image_id == yeu_cau_ban_xem_xet.image_id)
        .order_by(ReviewModel.created_at.desc(), ReviewModel.id.desc())
        .first()
    )

    def clinical_value(value: Any, *, lesion_type: bool = False) -> str | None:
        if not isinstance(value, str):
            return None
        normalized = value.strip()
        if not normalized:
            return None
        if lesion_type and normalized.casefold() in {"chưa đánh giá", "unspecified"}:
            return None
        return normalized

    previous_feedback = previous.hitl_feedback if previous and isinstance(previous.hitl_feedback, dict) else {}
    current_values = {
        "lesion_type": clinical_value(yeu_cau_ban_xem_xet.lesion_type, lesion_type=True),
        "orads": clinical_value(yeu_cau_ban_xem_xet.orads or yeu_cau_ban_xem_xet.orads_score),
        "morphology_description": clinical_value(yeu_cau_ban_xem_xet.morphology_description),
    }
    previous_values = {
        "lesion_type": clinical_value(previous.lesion_type, lesion_type=True) if previous else None,
        "orads": clinical_value(
            previous_feedback.get("orads") or previous_feedback.get("orads_score") if previous else None
        ),
        "morphology_description": clinical_value(
            previous_feedback.get("morphologyDesc") or previous_feedback.get("morphology_description")
            if previous
            else None
        ),
    }
    changed = {
        key: value
        for key, value in current_values.items()
        if value != previous_values[key] and (value is not None or previous_values[key] is not None)
    }
    changed.update(getattr(yeu_cau_ban_xem_xet, "clinician_overrides", None) or {})
    return changed


def tinh_ma_bam_yeu_cau(request: BatchReviewRequest) -> str:
    reviews_data = []
    for r in request.reviews:
        fb = r.hitl_feedback.model_dump() if r.hitl_feedback else {}
        orads_val = getattr(r, "orads", None) or getattr(r, "orads_score", None)
        morph_desc = getattr(r, "morphology_description", None)
        if orads_val:
            fb["orads"] = orads_val
            fb["orads_score"] = orads_val
        if morph_desc:
            fb["morphology_description"] = morph_desc
            fb["morphologyDesc"] = morph_desc

        reviews_data.append(
            {
                "image_id": r.image_id,
                "prediction_id": r.prediction_id,
                "doctor_action": r.doctor_action,
                "verified_mask_rle": r.verified_mask_rle,
                "manual_calipers": [item.model_dump() for item in r.manual_calipers],
                "clinical_notes": r.clinical_notes,
                "lesion_type": r.lesion_type,
                "orads": orads_val,
                "morphology_description": morph_desc,
                "time_spent_seconds": r.time_spent_seconds,
                "clinician_overrides": getattr(r, "clinician_overrides", None),
                "hitl_feedback": fb if fb else None,
            }
        )
        # Preserve hashes for pre-existing completed AI requests across upgrades.
        if r.manual_follicles is not None:
            reviews_data[-1].update(
                manual_follicles=[item.model_dump() for item in r.manual_follicles],
                confirm_follicles=r.confirm_follicles,
            )
        if r.disposition != "INCLUDED" or r.exclusion_reason:
            reviews_data[-1].update(disposition=r.disposition, exclusion_reason=r.exclusion_reason)
    reviews_data.sort(key=lambda x: x["image_id"])
    canonical = {
        "study_id": request.study_id,
        "expected_revision": request.expected_revision,
        "hitl_session_id": getattr(request, "hitl_session_id", None),
        "reviews": reviews_data,
    }
    if request.review_status != "COMPLETED":
        canonical["review_status"] = request.review_status
    if request.complete_exam:  # only when set, so pre-existing request hashes stay valid
        canonical["complete_exam"] = True
    raw = json.dumps(canonical, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _claim_hitl_session_for_review(db: Session, sess: HITLSessionModel, ma_batch_ban_xem_xet: str) -> None:
    rows_updated = (
        db.query(HITLSessionModel)
        .filter(
            HITLSessionModel.id == sess.id,
            HITLSessionModel.status.notin_(("COMPLETED", "ABORTED")),
            HITLSessionModel.review_batch_id.is_(None),
        )
        .update(
            {
                HITLSessionModel.review_batch_id: ma_batch_ban_xem_xet,
                HITLSessionModel.status: "INCOMPLETE",
            },
            synchronize_session=False,
        )
    )
    if rows_updated == 0:
        raise HTTPException(status_code=409, detail="HITL session changed or was linked by another request.")
    db.refresh(sess, attribute_names=["trang_thai", "dot_danh_gia_id"])


def _do_dong_thuan_mat_na(mat_na_du_doan, mat_na_xac_minh) -> dict[str, Any]:
    """Dice and changed-pixel count between the AI proposal and the clinician-verified mask."""
    du_doan = mat_na_du_doan > 0
    xac_minh = mat_na_xac_minh > 0
    tong = int(du_doan.sum()) + int(xac_minh.sum())
    dice = 1.0 if tong == 0 else 2.0 * int((du_doan & xac_minh).sum()) / tong
    return {"dice": round(dice, 4), "changed_pixels": int((du_doan != xac_minh).sum())}


def luu_danh_gia_don(
    db: Session,
    review_req: DoctorReviewRequest,
    user: UserModel,
    *,
    engine_suy_luan,
    bo_tien_xu_ly_anh,
) -> dict[str, Any]:
    """Adapt the single-review contract to the same atomic persistence service."""
    if review_req.expected_revision is None:
        raise HTTPException(status_code=422, detail="Yêu cầu cung cấp expected_revision cho phiên rà soát.")
    if not review_req.request_id:
        raise HTTPException(status_code=422, detail="Yêu cầu cung cấp request_id cho phiên rà soát.")

    study_id = review_req.study_id
    if not study_id:
        anh = db.query(ImageModel).filter(ImageModel.id == review_req.image_id).first()
        if not anh:
            raise HTTPException(status_code=404, detail="Không tìm thấy ảnh y tế tương ứng.")
        study_id = anh.study_id

    batch_request = BatchReviewRequest(
        study_id=study_id,
        expected_revision=review_req.expected_revision,
        request_id=review_req.request_id,
        reviews=[review_req],
        review_status=review_req.review_status,
        lease_token=review_req.lease_token,
        page_instance_id=review_req.page_instance_id,
    )
    result = persist_review_batch(
        db,
        batch_request,
        user,
        cho_phep_mot_phan=True,
        engine_suy_luan=engine_suy_luan,
        bo_tien_xu_ly_anh=bo_tien_xu_ly_anh,
    )
    first_review = result["reviews"][0]
    return {
        "review_id": first_review["review_id"],
        "image_id": first_review["image_id"],
        "status": "SUCCESS",
        "message": "Đã lưu mask rà soát và nhật ký thao tác.",
        "is_ground_truth": False,
        "reviewed_at": first_review.get("reviewed_at"),
        "reviewer_id": user.id,
    }


# Backward compatibility alias
persist_single_review = luu_danh_gia_don


def luu_lo_danh_gia(
    db: Session,
    request: BatchReviewRequest,
    user: UserModel,
    cho_phep_mot_phan: bool = False,
    *,
    engine_suy_luan,
    bo_tien_xu_ly_anh,
) -> dict[str, Any]:
    if not co_vai_tro(user, "DOCTOR"):
        raise HTTPException(status_code=403, detail="Chỉ bác sĩ (DOCTOR) mới có quyền lưu rà soát.")

    if request.complete_exam and request.review_status != "COMPLETED":
        raise HTTPException(status_code=422, detail="Chỉ hoàn tất ca khi lưu rà soát hoàn chỉnh, không phải bản nháp.")
    current_hash = tinh_ma_bam_yeu_cau(request)
    req_id_str = str(request.request_id)

    # 1. Idempotency Check
    existing_batch = db.query(ReviewBatchModel).filter(ReviewBatchModel.request_id == req_id_str).first()
    if existing_batch:
        if existing_batch.actor_id != user.id:
            raise HTTPException(status_code=409, detail="Request ID đã được sử dụng bởi người dùng khác.")
        if existing_batch.request_hash != current_hash:
            raise HTTPException(status_code=409, detail="Request ID đã tồn tại với nội dung khác.")
        existing_study = db.get(StudyModel, existing_batch.study_id)
        if existing_study is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy ca khám.")
        require_case_edit_access(db, user, existing_study, allow_finalized=True)
        return existing_batch.response_json

    # 2. Study Existence Check
    study = db.query(StudyModel).filter(StudyModel.id == request.study_id).first()
    if not study:
        raise HTTPException(status_code=404, detail="Không tìm thấy ca khám.")
    yeu_cau_truy_cap_doc_ca_benh(db, user, study)
    if study.report_status in _DANH_SACH_TRANG_THAI_BAN_XEM_XET_CUOI_CUNG:
        raise HTTPException(status_code=409, detail="Ca đã ký hoặc khóa, không thể thay đổi rà soát.")

    yeu_cau_quyen_giu_ca_benh_dang_hoat_dong(
        db,
        request.study_id,
        user,
        request.lease_token,
        request.page_instance_id,
        allow_reviewed=True,
    )

    # 3. Optimistic Revision Guard
    if study.review_revision != request.expected_revision:
        raise HTTPException(
            status_code=409,
            detail=f"Xung đột phiên bản rà soát: máy chủ đang ở bản {study.review_revision}, yêu cầu gửi {request.expected_revision}.",
        )

    if request.complete_exam and study.exam_status != ExamStatus.IN_PROGRESS:
        raise HTTPException(status_code=409, detail="Ca khám phải đang khám.")

    # 3b. Optional HITL Session Validation
    hitl_sess = None
    if request.hitl_session_id:
        hitl_sess = db.query(HITLSessionModel).filter(HITLSessionModel.id == request.hitl_session_id).first()
        if not hitl_sess:
            raise HTTPException(status_code=404, detail="Không tìm thấy phiên HITL.")
        if hitl_sess.study_id != request.study_id:
            raise HTTPException(status_code=422, detail="Phiên HITL không thuộc ca khám.")
        if hitl_sess.actor_id != user.id and not co_vai_tro(user, "ADMIN"):
            raise HTTPException(status_code=403, detail="Chỉ người tạo phiên HITL mới có quyền liên kết rà soát.")

    if hitl_sess and hitl_sess.status in {"COMPLETED", "ABORTED"}:
        raise HTTPException(status_code=409, detail="A terminal HITL session cannot be linked to a new review batch.")
    if hitl_sess and hitl_sess.review_batch_id:
        raise HTTPException(status_code=409, detail="A HITL session can be linked to only one review batch.")

    # 4. Review Set & Image Membership Validation
    if not request.reviews:
        raise HTTPException(status_code=422, detail="Danh sách rà soát rỗng.")

    danh_sach_ma_anh = [r.image_id for r in request.reviews]
    if len(danh_sach_ma_anh) != len(set(danh_sach_ma_anh)):
        raise HTTPException(status_code=422, detail="Trùng lặp ảnh trong yêu cầu rà soát.")

    study_images = {img.id: img for img in study.images}
    for r in request.reviews:
        if r.image_id not in study_images:
            raise HTTPException(status_code=422, detail="Ảnh không thuộc ca khám.")

    # Drafts preserve incomplete observations; completion validates the whole study.
    is_draft = request.review_status == "DRAFT"
    # 5. Laterality Guard
    if not is_draft and study.ovary_side == "UNKNOWN" and len(request.reviews) > 1:
        study_lateralities = {img.laterality for img in study.images}
        if None in study_lateralities or len(study_lateralities) > 1:
            raise HTTPException(
                status_code=422, detail="Không thể xác nhận hai bên cho ca có vị trí buồng trứng không xác định."
            )

    if not is_draft and not cho_phep_mot_phan and set(danh_sach_ma_anh) != set(study_images):
        raise HTTPException(status_code=422, detail="Cần rà soát từng ảnh của ca trước khi xác nhận toàn bộ ca khám.")

    if study.ovary_side == "BOTH" and not cho_phep_mot_phan and not is_draft:
        reviewed_lateralities = {study_images[r.image_id].laterality for r in request.reviews}
        if not {"L", "R"}.issubset(reviewed_lateralities):
            raise HTTPException(status_code=422, detail="Ca hai bên yêu cầu rà soát đầy đủ cả hai ảnh (trái và phải).")

    # 6. Predictions & Mask Validation
    engine_inst = engine_suy_luan
    validated_items = []
    for r in request.reviews:
        if r.study_id is not None and r.study_id != request.study_id:
            raise HTTPException(status_code=422, detail="Ca trong rà soát không khớp yêu cầu.")
        # The batch status is authoritative; reject only an explicit per-image contradiction.
        if "review_status" in r.model_fields_set and r.review_status != request.review_status:
            raise HTTPException(status_code=422, detail="Trạng thái rà soát từng ảnh không khớp trạng thái lô.")
        if not is_draft and r.disposition == "EXCLUDED" and not (r.exclusion_reason or "").strip():
            raise HTTPException(status_code=422, detail="Ảnh bị loại cần có lý do do bác sĩ ghi nhận.")
        pred = db.get(PredictionModel, r.prediction_id) if r.prediction_id else None
        if r.prediction_id and not pred:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy bản dự đoán {r.prediction_id}.")
        if pred is not None and pred.image_id != r.image_id:
            raise HTTPException(status_code=422, detail="Dự đoán không thuộc ảnh tương ứng.")

        verified_mask = engine_inst.rle_to_mask(r.verified_mask_rle)
        mask_agreement = None
        if pred is not None:
            mat_na_du_doan = engine_inst.rle_to_mask(pred.raw_mask_rle)
            validate_review_mask(r.doctor_action, verified_mask, mat_na_du_doan)
            if verified_mask.shape == mat_na_du_doan.shape:
                mask_agreement = _do_dong_thuan_mat_na(mat_na_du_doan, verified_mask)
        elif r.doctor_action == "ACCEPTED_RAW" or (r.doctor_action == "REJECTED_ALL" and verified_mask.any()):
            raise HTTPException(
                status_code=422,
                detail="Rà soát thủ công dùng hành động MODIFIED và nguồn MANUAL; không chấp nhận AI khi chưa có dự đoán.",
            )

        img_rec = study_images[r.image_id]
        chieu_rong_nguon = img_rec.width or 512
        chieu_cao_nguon = img_rec.height or 512
        for caliper in r.manual_calipers:
            if any(x >= chieu_rong_nguon or y >= chieu_cao_nguon for x, y in caliper.points):
                raise HTTPException(status_code=422, detail="Caliper points must lie within the source image.")
        if r.manual_follicles is not None:
            if not img_rec.width or not img_rec.height:
                raise HTTPException(status_code=422, detail="Thiếu kích thước ảnh nguồn để lưu dấu nang.")
            if r.confirm_follicles and (is_draft or r.disposition != "INCLUDED"):
                raise HTTPException(status_code=422, detail="Chỉ xác nhận nang khi hoàn tất rà soát ảnh được giữ lại.")
            if any(x >= img_rec.width or y >= img_rec.height for mark in r.manual_follicles for x, y in mark.points):
                raise HTTPException(status_code=422, detail="Dấu nang phải nằm trong vùng ảnh nguồn.")
        validated_items.append((r, img_rec, pred, mask_agreement))

    # 7. Atomic Execution
    try:
        now_utc = datetime.now(UTC)
        review_summaries = []

        for r, img_rec, pred, mask_agreement in validated_items:
            hieu_chuan = lay_hieu_chuan_anh(img_rec)
            if hieu_chuan["calibration_source"] not in TRUSTED_CALIBRATION_SOURCES:
                hieu_chuan = {**hieu_chuan, "pixel_spacing_mm": None, "calibrated": False}
            decoded = (
                decode_ultrasound_image(img_rec.raw_path)
                if (img_rec.raw_path and os.path.isfile(img_rec.raw_path))
                else None
            )
            if decoded is not None:
                meas = measure_source_mask(
                    decoded,
                    r.verified_mask_rle,
                    bo_tien_xu_ly_anh,
                    engine_inst,
                    hieu_chuan,
                )
            else:
                meas = {"max_diameter_mm": None, "ortho_diameter_mm": None, "total_area_cm2": None}

            feedback = r.hitl_feedback.model_dump() if r.hitl_feedback is not None else {}
            feedback.update(
                {
                    "result_source": "AI_ASSISTED" if pred is not None else "MANUAL",
                    "review_status": request.review_status,
                    "disposition": r.disposition,
                    "exclusion_reason": r.exclusion_reason,
                    "review_revision": request.expected_revision + 1,
                }
            )
            # Snapshot only server-derived measurement context with the reviewed mask.
            # Older reviews lacking this field remain explicitly unknown.
            feedback["measurement_context"] = {
                "version": 1,
                "status": "AVAILABLE" if meas.get("measurement_method") else "UNAVAILABLE",
                "warning": meas.get("warning"),
                "exclusion_reason": meas.get("exclusion_reason"),
                "measurement_method": meas.get("measurement_method"),
                "diameter_reference": meas.get("diameter_reference"),
                "calibration_source": hieu_chuan["calibration_source"],
            }
            if r.manual_follicles is not None:
                feedback["follicle_review"] = {
                    "marks": [mark.model_dump() for mark in r.manual_follicles],
                    "confirmed": r.confirm_follicles,
                    "pixel_spacing_mm": hieu_chuan["pixel_spacing_mm"],
                    "calibration_source": hieu_chuan["calibration_source"],
                }
            manual_measurements = {}
            if r.manual_calipers:
                for caliper in r.manual_calipers:
                    (x1, y1), (x2, y2) = caliper.points
                    distance_px = math.dist((x1, y1), (x2, y2))
                    spacing = hieu_chuan["pixel_spacing_mm"]
                    distance_mm = distance_px * spacing if spacing is not None else None
                    manual_measurements[caliper.label] = {
                        "points": [list(caliper.points[0]), list(caliper.points[1])],
                        "diameter_px": round(distance_px, 2),
                        "diameter_mm": round(distance_mm, 2) if distance_mm is not None else None,
                        "calibrated": distance_mm is not None,
                        "calibration_source": hieu_chuan["calibration_source"] if distance_mm is not None else "NONE",
                    }
                if hieu_chuan["calibrated"]:
                    feedback["measurement_context"]["status"] = "AVAILABLE"
                feedback["manual_measurements"] = manual_measurements
                feedback["manual_calipers"] = [item.model_dump() for item in r.manual_calipers]
            orads_val = getattr(r, "orads", None) or getattr(r, "orads_score", None)
            morph_desc = getattr(r, "morphology_description", None)
            if orads_val:
                feedback["orads"] = orads_val
            if morph_desc:
                feedback["morphology_description"] = morph_desc
            clinician_overrides = _review_diagnosis_overrides(db, r)
            if clinician_overrides:
                feedback["clinician_overrides"] = clinician_overrides
            ma_ban_xem_xet = str(uuid.uuid4())

            ban_ghi_ban_xem_xet = ReviewModel(
                id=ma_ban_xem_xet,
                image_id=r.image_id,
                prediction_id=r.prediction_id,
                doctor_user_id=user.id,
                doctor_action=r.doctor_action,
                verified_mask_rle=r.verified_mask_rle,
                max_diameter_mm=(
                    manual_measurements.get("D1", {}).get("diameter_mm")
                    if "D1" in manual_measurements
                    else meas["max_diameter_mm"]
                ),
                ortho_diameter_mm=(
                    manual_measurements.get("D2", {}).get("diameter_mm")
                    if "D2" in manual_measurements
                    else meas["ortho_diameter_mm"]
                ),
                total_area_cm2=meas["total_area_cm2"],
                lesion_type=r.lesion_type,
                clinical_notes=r.clinical_notes,
                time_spent_seconds=r.time_spent_seconds,
                hitl_feedback=feedback if feedback else None,
                created_at=now_utc,
            )
            db.add(ban_ghi_ban_xem_xet)
            db.flush()

            audit = AuditLogModel(
                entity_name="doctor_reviews",
                entity_id=ma_ban_xem_xet,
                action_type=f"DOCTOR_{r.doctor_action}",
                actor_id=user.id,
                details={
                    "image_id": r.image_id,
                    "time_spent_s": r.time_spent_seconds,
                    "lesion_type": r.lesion_type,
                    # Log the persisted value; a manual D1 caliper overrides the automatic diameter.
                    "dmax_mm": ban_ghi_ban_xem_xet.max_diameter_mm,
                    "hitl_feedback": feedback if feedback else None,
                    "study_id": study.id,
                    "previous_revision": request.expected_revision,
                    "new_revision": request.expected_revision + 1,
                    "prediction_id": r.prediction_id,
                    "batch_request_id": req_id_str,
                },
                timestamp=now_utc,
            )
            db.add(audit)

            review_summaries.append(
                {
                    "review_id": ma_ban_xem_xet,
                    "image_id": r.image_id,
                    "prediction_id": r.prediction_id,
                    "doctor_action": r.doctor_action,
                    "reviewed_at": now_utc.isoformat(),
                    "result_source": feedback["result_source"],
                    "review_status": request.review_status,
                    "disposition": r.disposition,
                    "exclusion_reason": r.exclusion_reason,
                    "follicle_review": feedback.get("follicle_review"),
                }
            )

        new_revision = request.expected_revision + 1

        submitted_ids = {r.image_id for r in request.reviews}
        reviewed_ids = {
            img.id
            for img in study.images
            if img.reviews
            and (
                max(
                    img.reviews,
                    key=lambda item: (
                        item.created_at is not None,
                        item.created_at.replace(tzinfo=None) if hasattr(item.created_at, "replace") else item.created_at,
                        item.id,
                    ),
                ).hitl_feedback or {}
            ).get("review_status", "COMPLETED")
            == "COMPLETED"
        } | (submitted_ids if not is_draft else set())
        if is_draft:
            reviewed_ids -= submitted_ids
        all_images_reviewed = bool(study_images) and set(study_images).issubset(reviewed_ids)
        reviewed_lateralities = {img.laterality for img in study.images if img.id in reviewed_ids}
        sides_complete = study.ovary_side != "BOTH" or {"L", "R"}.issubset(reviewed_lateralities)
        new_status = "REVIEWED" if not is_draft and all_images_reviewed and sides_complete else "PARTIALLY_REVIEWED"

        # Atomic conditional update claiming the expected revision
        rows_updated = (
            db.query(StudyModel)
            .filter(
                StudyModel.id == study.id,
                StudyModel.review_revision == request.expected_revision,
                StudyModel.report_status.notin_(_DANH_SACH_TRANG_THAI_BAN_XEM_XET_CUOI_CUNG),
            )
            .update(
                {
                    StudyModel.review_revision: new_revision,
                    StudyModel.report_status: new_status,
                    StudyModel.visit_updated_at: now_utc,
                },
                synchronize_session=False,
            )
        )

        if rows_updated == 0:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail=f"Xung đột phiên bản rà soát: ca đã được chỉnh sửa bởi phiên khác (kỳ vọng bản {request.expected_revision}).",
            )

        response_data = {
            "status": "SUCCESS",
            "study_id": study.id,
            "review_revision": new_revision,
            "reviews": review_summaries,
            "message": "Đã lưu rà soát nghiên cứu thành công.",
        }
        if request.complete_exam:
            # Same checks and audit as POST /exam-status "complete", inside this transaction;
            # one revision covers both writes so clients keep the expected+1 acknowledgement.
            db.flush()
            db.refresh(study)
            if study.exam_status != ExamStatus.IN_PROGRESS:
                raise HTTPException(status_code=409, detail="Ca khám phải đang khám.")
            validate_exam_completion(study, db, require_notes=True)
            study.exam_status = ExamStatus.COMPLETED
            thu_hoi_moi_quyen_giu_ca_benh(db, study.id)
            db.add(
                AuditLogModel(
                    entity_name="study",
                    entity_id=study.id,
                    action_type="EXAM_COMPLETED",
                    actor_id=user.id,
                    details={
                        "from_status": ExamStatus.IN_PROGRESS,
                        "to_status": ExamStatus.COMPLETED,
                        "facility_id": study.facility_id,
                        "review_revision": new_revision,
                        "review_batch_request_id": req_id_str,
                    },
                    timestamp=now_utc,
                )
            )
            response_data["exam_status"] = ExamStatus.COMPLETED

        batch_record = ReviewBatchModel(
            id=str(uuid.uuid4()),
            request_id=req_id_str,
            actor_id=user.id,
            study_id=study.id,
            request_hash=current_hash,
            response_json=response_data,
            created_at=now_utc,
        )
        db.add(batch_record)
        db.flush()

        if hitl_sess:
            _claim_hitl_session_for_review(db, hitl_sess, batch_record.id)

            session_tasks = (
                db.query(HITLEventModel.task_id, HITLEventModel.image_id)
                .filter(HITLEventModel.session_id == hitl_sess.id)
                .distinct()
                .all()
            )
            for t_id, img_id in session_tasks:
                prior_confirms = (
                    db.query(func.count(HITLEventModel.id))
                    .filter(
                        HITLEventModel.session_id == hitl_sess.id,
                        HITLEventModel.task_id == t_id,
                        HITLEventModel.seq <= 0,
                    )
                    .scalar()
                    or 0
                )
                ev = HITLEventModel(
                    id=str(uuid.uuid4()),
                    session_id=hitl_sess.id,
                    task_id=t_id,
                    image_id=img_id,
                    seq=-prior_confirms,
                    event_type="CONFIRM_SUCCEEDED",
                    client_utc=now_utc.isoformat(),
                    elapsed_ms=0.0,
                    session_elapsed_ms=0.0,
                    payload_hash=hashlib.sha256(
                        json.dumps(
                            {
                                "batch_request_id": req_id_str,
                                "review_revision": new_revision,
                            },
                            sort_keys=True,
                        ).encode("utf-8")
                    ).hexdigest(),
                    payload={
                        "batch_request_id": req_id_str,
                        "review_revision": new_revision,
                    },
                    actor_id=user.id,
                    received_at=now_utc,
                )
                db.add(ev)

        db.commit()
        return response_data
    except HTTPException:
        db.rollback()
        raise
    except (IntegrityError, OperationalError) as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Xung đột phiên bản rà soát hoặc xung đột khóa dữ liệu đồng thời.",
        ) from exc
    except Exception:
        db.rollback()
        raise


# Backward compatibility alias
persist_review_batch = luu_lo_danh_gia
