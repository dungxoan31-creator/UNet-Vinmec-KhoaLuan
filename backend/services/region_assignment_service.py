"""Persist explicit geometric region confirmations, scoped to an image and review."""

import hashlib
import json
import uuid

import cv2
from fastapi import HTTPException
from pydantic import BaseModel, Field, StrictBool, StrictInt
from sqlalchemy.exc import IntegrityError

from backend.db.database import AuditLogModel, ImageModel, RegionAssignmentBatchModel, ReviewModel, StudyModel
from backend.services.case_lease_service import yeu_cau_quyen_giu_ca_benh_dang_hoat_dong
from backend.services.inference_engine import InferenceEngine
from backend.services.lesion_reconciliation import (
    MAX_TRACKS,
    danh_sach_ung_vien_thanh_phan_ban_xem_xet,
    propose_component_links,
)
from backend.services.user_roles import co_vai_tro


class RegionAssignment(BaseModel):
    component_index: StrictInt = Field(ge=1, le=MAX_TRACKS)
    previous_region_id: uuid.UUID | None = None


class RegionAssignmentRequest(BaseModel):
    request_id: uuid.UUID
    expected_revision: StrictInt = Field(ge=0)
    mask_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirmed: StrictBool
    assignments: list[RegionAssignment] = Field(max_length=MAX_TRACKS)
    retired_region_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_TRACKS)
    lease_token: str | None = None
    page_instance_id: str | None = None


def xac_minh_cac_vung_truoc_do(db, batch, ma_anh):
    previous_review = db.query(ReviewModel).filter_by(id=batch.review_id, image_id=ma_anh).first()
    snapshot = batch.response_json
    try:
        if previous_review is None or not isinstance(snapshot, dict):
            raise ValueError("Missing source review or snapshot")
        if (
            batch.image_id != ma_anh
            or snapshot.get("study_id") != batch.study_id
            or snapshot.get("image_id") != ma_anh
            or snapshot.get("review_id") != batch.review_id
            or type(snapshot.get("review_revision")) is not int
            or snapshot["review_revision"] != batch.review_revision
        ):
            raise ValueError("Snapshot scope mismatch")
        previous_mask = InferenceEngine.rle_to_mask(previous_review.verified_mask_rle)
        previous = danh_sach_ung_vien_thanh_phan_ban_xem_xet(previous_mask)
        if (
            snapshot.get("algorithm") != previous["algorithm"]
            or snapshot.get("mask_sha256") != previous["mask_sha256"]
            or snapshot.get("components") != previous["components"]
        ):
            raise ValueError("Unverifiable snapshot")
        assignments = snapshot["assignments"]
        if not isinstance(assignments, list) or len(assignments) != len(previous["components"]):
            raise ValueError("Incomplete snapshot")
        _count, danh_sach_nhan, _stats, _centroids = cv2.connectedComponentsWithStats(previous_mask, connectivity=8)
        danh_sach_vung_cu, indices = {}, set()
        for row in assignments:
            index = row["component_index"]
            ma_vung = str(uuid.UUID(row["region_id"]))
            if type(index) is not int or index in indices or ma_vung in danh_sach_vung_cu:
                raise ValueError("Duplicate component or region")
            indices.add(index)
            danh_sach_vung_cu[ma_vung] = (danh_sach_nhan == index).astype("uint8")
        if indices != {item["component_index"] for item in previous["components"]}:
            raise ValueError("Component mismatch")
        return danh_sach_vung_cu
    except (ValueError, TypeError, KeyError, OverflowError, AttributeError) as exc:
        raise HTTPException(409, "Không thể xác minh snapshot vùng trước đó; cần rà soát lại.") from exc


def xac_nhan_danh_sach_vung(db, ma_ca_chup, ma_anh, ma_ban_xem_xet, request, user):
    if not co_vai_tro(user, "DOCTOR"):
        raise HTTPException(403, "Chỉ bác sĩ được xác nhận vùng.")
    content = request.model_dump(mode="json", exclude={"lease_token", "page_instance_id"})
    if not content["retired_region_ids"]:
        content.pop("retired_region_ids")  # Preserve idempotent retries created before this field existed.
    content.update(study_id=ma_ca_chup, image_id=ma_anh, review_id=ma_ban_xem_xet)
    digest = hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    def replay(batch):
        if batch.actor_id != user.id or batch.request_hash != digest:
            raise HTTPException(409, "Request ID đã được sử dụng với nội dung hoặc người dùng khác.")
        return batch.response_json

    def revision_conflict():
        db.rollback()
        committed = db.get(RegionAssignmentBatchModel, str(request.request_id))
        if committed:
            return replay(committed)
        raise HTTPException(409, "Phiên bản rà soát đã thay đổi.")

    existing = db.get(RegionAssignmentBatchModel, str(request.request_id))
    if existing:
        return replay(existing)
    if not request.confirmed:
        raise HTTPException(422, "Cần xác nhận của bác sĩ.")
    anh = db.query(ImageModel).filter_by(id=ma_anh, study_id=ma_ca_chup).first()
    ban_xem_xet = db.query(ReviewModel).filter_by(id=ma_ban_xem_xet, image_id=ma_anh).first() if anh else None
    if ban_xem_xet is None:
        raise HTTPException(404, "Không tìm thấy bản rà soát của ảnh trong ca.")
    yeu_cau_quyen_giu_ca_benh_dang_hoat_dong(
        db, ma_ca_chup, user, request.lease_token, request.page_instance_id, allow_reviewed=True
    )
    study = db.get(StudyModel, ma_ca_chup)
    if study.review_revision != request.expected_revision:
        return revision_conflict()
    ban_xem_xet_moi_nhat = (
        db.query(ReviewModel)
        .filter_by(image_id=ma_anh)
        .order_by(ReviewModel.created_at.desc(), ReviewModel.id.desc())
        .first()
    )
    if ban_xem_xet_moi_nhat.id != ma_ban_xem_xet:
        raise HTTPException(409, "Bản rà soát của ảnh đã thay đổi.")
    try:
        candidates = danh_sach_ung_vien_thanh_phan_ban_xem_xet(
            InferenceEngine.rle_to_mask(ban_xem_xet.verified_mask_rle)
        )
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        raise HTTPException(422, "Không thể phân tích mask của bản rà soát.") from exc
    if candidates["mask_sha256"] != request.mask_sha256:
        raise HTTPException(409, "Mask đã thay đổi.")
    indices = [row.component_index for row in request.assignments]
    if len(indices) != len(set(indices)) or set(indices) != {
        row["component_index"] for row in candidates["components"]
    }:
        raise HTTPException(422, "Phải xác nhận mỗi vùng đúng một lần.")
    previous = (
        db.query(RegionAssignmentBatchModel)
        .join(ReviewModel, ReviewModel.id == RegionAssignmentBatchModel.review_id)
        .join(ImageModel, ImageModel.id == ReviewModel.image_id)
        .filter(ReviewModel.image_id == ma_anh, ImageModel.study_id == ma_ca_chup)
        .order_by(RegionAssignmentBatchModel.review_revision.desc())
        .first()
    )
    selected = [str(row.previous_region_id) for row in request.assignments if row.previous_region_id]
    previous_ids = set(verified_previous_regions(db, previous, ma_anh)) if previous else set()
    if len(selected) != len(set(selected)) or not set(selected).issubset(previous_ids):
        raise HTTPException(422, "ID vùng trước đó không hợp lệ hoặc bị lặp.")
    retired = [str(region_id) for region_id in request.retired_region_ids]
    if len(retired) != len(set(retired)) or set(retired) != previous_ids - set(selected):
        raise HTTPException(422, "Cần xác nhận rõ từng vùng cũ không còn được liên kết.")
    rows = [
        {"component_index": row.component_index, "region_id": str(row.previous_region_id or uuid.uuid4())}
        for row in sorted(request.assignments, key=lambda item: item.component_index)
    ]
    updated = (
        db.query(StudyModel)
        .filter_by(id=ma_ca_chup, review_revision=request.expected_revision)
        .update({StudyModel.review_revision: request.expected_revision + 1}, synchronize_session=False)
    )
    if updated != 1:
        return revision_conflict()
    result = {
        "study_id": ma_ca_chup,
        "image_id": ma_anh,
        "review_id": ma_ban_xem_xet,
        "mask_sha256": candidates["mask_sha256"],
        "review_revision": request.expected_revision + 1,
        "algorithm": candidates["algorithm"],
        "components": candidates["components"],
        "assignments": rows,
        "retired_region_ids": sorted(retired),
        "assignment_request_id": str(request.request_id),
    }
    db.add(
        RegionAssignmentBatchModel(
            request_id=str(request.request_id),
            review_id=ma_ban_xem_xet,
            actor_id=user.id,
            request_hash=digest,
            review_revision=result["review_revision"],
            response_json=result,
        )
    )
    db.add(
        AuditLogModel(
            entity_name="region_assignment",
            entity_id=ma_anh,
            action_type="CONFIRM",
            actor_id=user.id,
            details={"review_id": ma_ban_xem_xet, "request_id": str(request.request_id)},
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.get(RegionAssignmentBatchModel, str(request.request_id))
        if existing:
            return replay(existing)
        raise
    return result


def region_proposals(db, ma_ca_chup, ma_anh, ma_ban_xem_xet):
    """Compare the latest confirmed snapshot to the latest review; never persist links."""
    anh = db.query(ImageModel).filter_by(id=ma_anh, study_id=ma_ca_chup).first()
    ban_xem_xet = db.query(ReviewModel).filter_by(id=ma_ban_xem_xet, image_id=ma_anh).first() if anh else None
    if ban_xem_xet is None:
        raise HTTPException(404, "Không tìm thấy bản rà soát của ảnh trong ca.")
    latest = (
        db.query(ReviewModel)
        .filter_by(image_id=ma_anh)
        .order_by(ReviewModel.created_at.desc(), ReviewModel.id.desc())
        .first()
    )
    if latest.id != ma_ban_xem_xet:
        raise HTTPException(409, "Bản rà soát của ảnh đã thay đổi.")
    try:
        current_mask = InferenceEngine.rle_to_mask(ban_xem_xet.verified_mask_rle)
        current = danh_sach_ung_vien_thanh_phan_ban_xem_xet(current_mask)
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        raise HTTPException(422, "Không thể phân tích mask của bản rà soát.") from exc
    batch = (
        db.query(RegionAssignmentBatchModel)
        .join(ReviewModel, ReviewModel.id == RegionAssignmentBatchModel.review_id)
        .join(ImageModel, ImageModel.id == ReviewModel.image_id)
        .filter(ReviewModel.image_id == ma_anh, ImageModel.study_id == ma_ca_chup)
        .order_by(RegionAssignmentBatchModel.review_revision.desc())
        .first()
    )
    danh_sach_vung_cu = xac_minh_cac_vung_truoc_do(db, batch, ma_anh) if batch else {}
    result = propose_component_links(danh_sach_vung_cu, current_mask)
    return {
        "study_id": ma_ca_chup,
        "image_id": ma_anh,
        "review_id": ma_ban_xem_xet,
        "mask_sha256": current["mask_sha256"],
        "algorithm": current["algorithm"],
        "previous_review_id": batch.review_id if batch else None,
        "previous_revision": batch.review_revision if batch else None,
        "review_revision": db.get(StudyModel, ma_ca_chup).review_revision,
        **result,
    }


# Backward compatibility aliases
verified_previous_regions = xac_minh_cac_vung_truoc_do
de_xuat_vung = region_proposals
