"""Persist clinician-controlled RUO measurements and rule assessments per region."""

import base64
import hashlib
import json
import math
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db.database import (
    AuditLogModel,
    ImageModel,
    RegionAssignmentBatchModel,
    RegionCaliperEventModel,
    RegionCDSSAssessmentModel,
    ReviewModel,
    StudyModel,
    UserModel,
)
from backend.schemas.schemas import RegionCaliperWriteRequest, RegionCDSSAssessmentRequest
from backend.services.case_lease_service import yeu_cau_quyen_giu_ca_benh_dang_hoat_dong
from backend.services.image_service import lay_hieu_chuan_anh
from backend.services.inference_engine import InferenceEngine
from backend.services.lesion_reconciliation import danh_sach_ung_vien_thanh_phan_ban_xem_xet
from backend.services.measurement_safety import is_finite_physical_value
from backend.services.region_assignment_service import verified_previous_regions
from backend.services.user_roles import co_vai_tro


def _json_hash(value: dict) -> str:
    serialized = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _ma_hoa_cursor_lich_su(kind: str, values: dict) -> str:
    payload = {"v": 1, "kind": kind, **values}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _giai_ma_cursor_lich_su(cursor: str | None, kind: str) -> dict | None:
    if cursor is None:
        return None
    if not cursor or len(cursor) > 512:
        raise HTTPException(422, "Cursor lịch sử không hợp lệ.")
    try:
        raw = base64.b64decode(cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True)
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(422, "Cursor lịch sử không hợp lệ.") from None
    if not isinstance(payload, dict) or payload.get("v") != 1 or payload.get("kind") != kind:
        raise HTTPException(422, "Cursor lịch sử không hợp lệ.")
    return payload


def _normalize_cursor_datetime(value: datetime) -> datetime:
    if value.tzinfo is not None:
        return value.astimezone(UTC).replace(tzinfo=None)
    return value


def _parse_cursor_datetime(value: object) -> datetime:
    if not isinstance(value, str):
        raise HTTPException(422, "Cursor thời gian lịch sử không hợp lệ.")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise HTTPException(422, "Cursor thời gian lịch sử không hợp lệ.") from None
    return _normalize_cursor_datetime(parsed)


def _ban_chup_hieu_chuan(image: ImageModel) -> dict:
    hieu_chuan = lay_hieu_chuan_anh(image)
    spacing = hieu_chuan.get("pixel_spacing_mm")
    nguon = hieu_chuan.get("calibration_source") or "NONE"
    return {
        "pixel_spacing_mm": float(spacing) if spacing is not None else None,
        "calibration_source": nguon,
        "calibration_hash": _json_hash({
            "image_id": image.id,
            "width": image.width,
            "height": image.height,
            "pixel_spacing_mm": float(spacing) if spacing is not None else None,
            "calibration_source": nguon,
        }),
    }


def _ban_xem_xet_moi_nhat(db: Session, ma_anh: str):
    return (
        db.query(ReviewModel)
        .filter_by(image_id=ma_anh)
        .order_by(ReviewModel.created_at.desc(), ReviewModel.id.desc())
        .first()
    )


def _phan_cong_moi_nhat(db: Session, ma_ca_chup: str, ma_anh: str):
    return (
        db.query(RegionAssignmentBatchModel)
        .filter_by(study_id=ma_ca_chup, image_id=ma_anh)
        .order_by(RegionAssignmentBatchModel.review_revision.desc(), RegionAssignmentBatchModel.created_at.desc())
        .first()
    )


def _ngu_canh_vung(
    db: Session,
    ma_ca_chup: str,
    ma_anh: str,
    ma_yeu_cau_phan_cong: str,
    ma_ban_xem_xet: str,
    ma_vung: str,
    sha256_mat_na: str,
):
    anh = db.query(ImageModel).filter_by(id=ma_anh, study_id=ma_ca_chup).first()
    study = db.get(StudyModel, ma_ca_chup)
    assignment = db.get(RegionAssignmentBatchModel, ma_yeu_cau_phan_cong)
    if anh is None or study is None or assignment is None or assignment.study_id != ma_ca_chup or assignment.image_id != ma_anh:
        raise HTTPException(404, "Không tìm thấy ảnh hoặc snapshot vùng trong ca.")
    if assignment.review_id != ma_ban_xem_xet:
        raise HTTPException(409, "Snapshot vùng không thuộc bản review được chọn.")

    danh_sach_vung_cu = verified_previous_regions(db, assignment, ma_anh)
    if ma_vung not in danh_sach_vung_cu:
        raise HTTPException(404, "Region ID không tồn tại trong snapshot ảnh này.")
    snapshot = assignment.response_json
    if snapshot.get("mask_sha256") != sha256_mat_na:
        raise HTTPException(409, "Mask hash không khớp snapshot vùng đã xác nhận.")
    candidates = danh_sach_ung_vien_thanh_phan_ban_xem_xet(
        InferenceEngine.rle_to_mask(
            db.query(ReviewModel).filter_by(id=ma_ban_xem_xet, image_id=ma_anh).one().verified_mask_rle
        )
    )
    if candidates.get("mask_sha256") != sha256_mat_na:
        raise HTTPException(409, "Không thể xác minh mask nguồn của snapshot vùng.")

    ban_xem_xet_moi_nhat = _ban_xem_xet_moi_nhat(db, ma_anh)
    latest_assignment = _phan_cong_moi_nhat(db, ma_ca_chup, ma_anh)
    current = bool(
        ban_xem_xet_moi_nhat is not None
        and ban_xem_xet_moi_nhat.id == ma_ban_xem_xet
        and latest_assignment is not None
        and latest_assignment.request_id == assignment.request_id
    )
    return {
        "study": study,
        "image": anh,
        "assignment": assignment,
        "region_id": ma_vung,
        "review_id": ma_ban_xem_xet,
        "review_revision": assignment.review_revision,
        "study_revision": int(study.review_revision or 0),
        "mask_sha256": sha256_mat_na,
        "region_mask": danh_sach_vung_cu[ma_vung],
        "current": current,
        "stale_reason": None if current else "Review hoặc snapshot vùng mới hơn đã được lưu.",
        "calibration": _ban_chup_hieu_chuan(anh),
    }


def _yeu_cau_hien_tai(context):
    if not context["current"]:
        raise HTTPException(409, "Review hoặc snapshot vùng đã thay đổi; tải lại trước khi lưu.")


def _khoa_ngu_canh_vung_hien_tai(db, context, user, token_quyen_giu, page_instance_id):
    """Serialize a region child write against review/assignment changes on its parent case."""
    study_id = context["study"].id
    ma_anh = context["image"].id
    assignment_request_id = context["assignment"].request_id
    ma_ban_xem_xet = context["review_id"]
    ma_vung = context["region_id"]
    mask_sha256 = context["mask_sha256"]
    expected_study_revision = context["study_revision"]

    db.expire(context["study"])
    yeu_cau_quyen_giu_ca_benh_dang_hoat_dong(
        db,
        study_id,
        user,
        token_quyen_giu,
        page_instance_id,
        allow_reviewed=True,
        expected_revision=expected_study_revision,
    )
    locked = db.execute(
        update(StudyModel)
        .where(StudyModel.id == study_id, StudyModel.review_revision == expected_study_revision)
        .values(review_revision=StudyModel.review_revision)
    )
    if locked.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "Ca khám hoặc snapshot vùng đã thay đổi; tải lại trước khi lưu.")

    db.expire_all()
    try:
        latest_context = _ngu_canh_vung(
            db, study_id, ma_anh, assignment_request_id, ma_ban_xem_xet, ma_vung, mask_sha256,
        )
        _yeu_cau_hien_tai(latest_context)
    except HTTPException:
        db.rollback()
        raise
    if (
        latest_context["study_revision"] != expected_study_revision
        or latest_context["assignment"].request_id != assignment_request_id
    ):
        db.rollback()
        raise HTTPException(409, "Ca khám hoặc snapshot vùng đã thay đổi; tải lại trước khi lưu.")
    return latest_context


def _la_ban_sua_doi_caliper_moi_nhat(db: Session, event: RegionCaliperEventModel) -> bool:
    latest = (
        db.query(RegionCaliperEventModel)
        .filter_by(
            assignment_request_id=event.assignment_request_id,
            region_id=event.region_id,
            label=event.label,
        )
        .order_by(RegionCaliperEventModel.measurement_revision.desc())
        .first()
    )
    return latest is not None and latest.request_id == event.request_id


def _la_ban_sua_doi_danh_gia_moi_nhat(db: Session, assessment: RegionCDSSAssessmentModel) -> bool:
    latest = (
        db.query(RegionCDSSAssessmentModel)
        .filter_by(
            assignment_request_id=assessment.assignment_request_id,
            region_id=assessment.region_id,
        )
        .order_by(RegionCDSSAssessmentModel.assessment_revision.desc())
        .first()
    )
    return latest is not None and latest.request_id == assessment.request_id


def _json_su_kien_caliper(
    event: RegionCaliperEventModel,
    context: dict | None = None,
    *,
    ban_sua_doi_moi_nhat: bool = True,
) -> dict:
    calibration_current = None
    if context is not None:
        calibration_current = event.calibration_hash == context["calibration"]["calibration_hash"]
    current = bool(context and context["current"] and calibration_current and ban_sua_doi_moi_nhat)
    return {
        "request_id": event.request_id,
        "assignment_request_id": event.assignment_request_id,
        "region_id": event.region_id,
        "review_id": event.review_id,
        "review_revision": event.review_revision,
        "mask_sha256": event.mask_sha256,
        "label": event.label,
        "measurement_revision": event.measurement_revision,
        "coordinate_space": event.coordinate_space,
        "points": event.points_json,
        "source_dimensions": [event.source_width, event.source_height],
        "diameter_px": event.diameter_px,
        "diameter_mm": event.diameter_mm,
        "pixel_spacing_mm": event.pixel_spacing_mm,
        "calibration_source": event.calibration_source,
        "calibration_current": calibration_current,
        "usable_for_cdss": bool(current and event.diameter_mm is not None),
        "current": current,
        "stale_reason": (
            context["stale_reason"] if context and not context["current"]
            else "Hiệu chuẩn ảnh đã thay đổi; không dùng số đo vật lý này cho CDSS."
            if context and not calibration_current
            else "Đã có phép đo mới hơn cho cùng đường kính; bản này chỉ còn trong lịch sử."
            if context and not ban_sua_doi_moi_nhat
            else None
        ),
        "created_at": event.created_at.isoformat() if event.created_at else None,
    }


def _json_danh_gia(
    assessment: RegionCDSSAssessmentModel,
    context: dict,
    danh_sach_ma_caliper_moi_nhat: set[str],
    *,
    ban_sua_doi_moi_nhat: bool = True,
) -> dict:
    current = bool(
        context["current"]
        and ban_sua_doi_moi_nhat
        and assessment.assignment_request_id == context["assignment"].request_id
        and assessment.review_id == context["review_id"]
        and (
            assessment.source_caliper_event_id is None
            or assessment.source_caliper_event_id in danh_sach_ma_caliper_moi_nhat
        )
    )
    return {
        "request_id": assessment.request_id,
        "assignment_request_id": assessment.assignment_request_id,
        "region_id": assessment.region_id,
        "review_id": assessment.review_id,
        "review_revision": assessment.review_revision,
        "mask_sha256": assessment.mask_sha256,
        "assessment_revision": assessment.assessment_revision,
        "vision_findings": assessment.vision_findings_json,
        "patient_context": assessment.patient_context_json,
        "source_caliper_event_id": assessment.source_caliper_event_id,
        "source_caliper_revision": assessment.source_caliper_revision,
        "result": assessment.result_json,
        "current": current,
        "stale_reason": None if current else (
            "Đã có assessment mới hơn; bản này chỉ còn trong lịch sử."
            if not ban_sua_doi_moi_nhat
            else "Dữ liệu nguồn của assessment đã đổi; không dùng kết quả này như assessment hiện hành."
        ),
        "created_at": assessment.created_at.isoformat() if assessment.created_at else None,
    }


def _latest_usable_d1_ids(db: Session, context: dict) -> set[str]:
    events = (
        db.query(RegionCaliperEventModel)
        .filter_by(
            assignment_request_id=context["assignment"].request_id,
            region_id=context["region_id"],
            label="D1",
        )
        .order_by(RegionCaliperEventModel.measurement_revision.desc())
        .limit(100)
        .all()
    )
    if not events:
        return set()
    latest = events[0]
    return {latest.request_id} if _json_su_kien_caliper(latest, context)["usable_for_cdss"] else set()


def lay_danh_sach_caliper_vung(
    db: Session,
    ma_ca_chup: str,
    ma_anh: str,
    ma_yeu_cau_phan_cong: str,
    ma_ban_xem_xet: str,
    ma_vung: str,
    sha256_mat_na: str,
    *,
    limit: int = 100,
    cursor: str | None = None,
) -> dict:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise HTTPException(422, "Giới hạn trang lịch sử phải từ 1 đến 100.")
    context = _ngu_canh_vung(db, ma_ca_chup, ma_anh, ma_yeu_cau_phan_cong, ma_ban_xem_xet, ma_vung, sha256_mat_na)
    query = db.query(RegionCaliperEventModel).filter_by(
        assignment_request_id=ma_yeu_cau_phan_cong, region_id=ma_vung,
    )
    cursor_values = _giai_ma_cursor_lich_su(cursor, "calipers")
    if cursor_values is not None:
        label = cursor_values.get("label")
        revision = cursor_values.get("revision")
        if label not in {"D1", "D2"} or isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
            raise HTTPException(422, "Cursor lịch sử caliper không hợp lệ.")
        nhan_sau = RegionCaliperEventModel.label > label
        same_label_older_revision = and_(
            RegionCaliperEventModel.label == label,
            RegionCaliperEventModel.measurement_revision < revision,
        )
        query = query.filter(or_(nhan_sau, same_label_older_revision))
    events = (
        query.order_by(
            RegionCaliperEventModel.label.asc(),
            RegionCaliperEventModel.measurement_revision.desc(),
            RegionCaliperEventModel.request_id.desc(),
        )
        .limit(limit + 1)
        .all()
    )
    history_has_more = len(events) > limit
    events = events[:limit]
    latest_by_label = {}
    for label in ("D1", "D2"):
        latest = (
            db.query(RegionCaliperEventModel)
            .filter_by(
                assignment_request_id=ma_yeu_cau_phan_cong,
                region_id=ma_vung,
                label=label,
            )
            .order_by(RegionCaliperEventModel.measurement_revision.desc())
            .first()
        )
        if latest is not None:
            latest_by_label[label] = _json_su_kien_caliper(
                latest, context, ban_sua_doi_moi_nhat=True,
            )
    latest_request_by_label = {
        label: item["request_id"] for label, item in latest_by_label.items()
    }
    lich_su = []
    for event in events:
        item = _json_su_kien_caliper(
            event,
            context,
            ban_sua_doi_moi_nhat=latest_request_by_label.get(event.label) == event.request_id,
        )
        lich_su.append(item)
    next_cursor = None
    if history_has_more and events:
        last = events[-1]
        next_cursor = _ma_hoa_cursor_lich_su("calipers", {
            "label": last.label,
            "revision": last.measurement_revision,
        })
    return {
        "study_id": ma_ca_chup,
        "image_id": ma_anh,
        "assignment_request_id": ma_yeu_cau_phan_cong,
        "review_id": ma_ban_xem_xet,
        "review_revision": context["review_revision"],
        "mask_sha256": sha256_mat_na,
        "region_id": ma_vung,
        "current": context["current"],
        "stale_reason": context["stale_reason"],
        "calibration": context["calibration"],
        "measurements": latest_by_label,
        "history": lich_su,
        "history_truncated": history_has_more,
        "history_has_more": history_has_more,
        "history_next_cursor": next_cursor,
    }


def luu_caliper_vung(
    db: Session,
    ma_ca_chup: str,
    ma_anh: str,
    request: RegionCaliperWriteRequest,
    user: UserModel,
) -> dict:
    if not co_vai_tro(user, "DOCTOR"):
        raise HTTPException(403, "Chỉ bác sĩ được lưu caliper RUO theo vùng.")
    payload = request.model_dump(mode="json", exclude={"lease_token", "page_instance_id"})
    digest = _json_hash({"study_id": ma_ca_chup, "image_id": ma_anh, **payload})
    existing = db.get(RegionCaliperEventModel, str(request.request_id))
    if existing is not None:
        if existing.actor_id != user.id or existing.request_hash != digest:
            raise HTTPException(409, "Request ID đã được dùng với nội dung khác.")
        context = _ngu_canh_vung(
            db, ma_ca_chup, ma_anh, str(request.assignment_request_id), str(request.review_id),
            str(request.region_id), request.mask_sha256,
        )
        return _json_su_kien_caliper(
            existing, context, ban_sua_doi_moi_nhat=_la_ban_sua_doi_caliper_moi_nhat(db, existing),
        )

    context = _ngu_canh_vung(
        db, ma_ca_chup, ma_anh, str(request.assignment_request_id), str(request.review_id),
        str(request.region_id), request.mask_sha256,
    )
    context = _khoa_ngu_canh_vung_hien_tai(
        db, context, user, request.lease_token, request.page_instance_id,
    )
    anh = context["image"]
    chieu_rong, chieu_cao = int(anh.width or 0), int(anh.height or 0)
    if chieu_rong <= 0 or chieu_cao <= 0 or any(
        x >= chieu_rong or y >= chieu_cao for x, y in request.points
    ):
        raise HTTPException(422, "Hai đầu caliper phải nằm trong kích thước ảnh nguồn.")

    # Review components are stored in letterbox-512 coordinates; map the exact
    # decoded-source points back using the same integer resize/padding rule.
    scale = min(512 / chieu_rong, 512 / chieu_cao)
    resized_width = int(chieu_rong * scale)
    resized_height = int(chieu_cao * scale)
    pad_x = (512 - resized_width) // 2
    pad_y = (512 - resized_height) // 2
    model_points = [
        (pad_x + x * resized_width / chieu_rong, pad_y + y * resized_height / chieu_cao)
        for x, y in request.points
    ]
    mat_na_vung = context["region_mask"]
    line_length = math.dist(*model_points)
    sample_count = max(1, math.ceil(line_length))
    for step in range(sample_count + 1):
        fraction = step / sample_count
        x = model_points[0][0] + (model_points[1][0] - model_points[0][0]) * fraction
        y = model_points[0][1] + (model_points[1][1] - model_points[0][1]) * fraction
        pixel_x, pixel_y = math.floor(x), math.floor(y)
        if not (0 <= pixel_x < 512 and 0 <= pixel_y < 512) or not mat_na_vung[pixel_y, pixel_x]:
            raise HTTPException(422, "Caliper phải nằm trọn trong đúng vùng mask đã xác nhận.")

    distance_px = math.dist(request.points[0], request.points[1])
    if not math.isfinite(distance_px) or distance_px <= 0:
        raise HTTPException(422, "Khoảng cách caliper không hợp lệ.")
    hieu_chuan = context["calibration"]
    spacing = hieu_chuan["pixel_spacing_mm"]
    nguon = hieu_chuan["calibration_source"]
    known_calibration = nguon in {"DICOM", "MANUAL"} and spacing is not None and spacing > 0
    diameter_mm = round(distance_px * spacing, 3) if known_calibration else None

    latest = (
        db.query(RegionCaliperEventModel)
        .filter_by(
            assignment_request_id=str(request.assignment_request_id),
            region_id=str(request.region_id),
            label=request.label,
        )
        .order_by(RegionCaliperEventModel.measurement_revision.desc())
        .first()
    )
    latest_revision = latest.measurement_revision if latest else 0
    if request.expected_revision != latest_revision:
        committed = db.get(RegionCaliperEventModel, str(request.request_id))
        if committed is not None and committed.actor_id == user.id and committed.request_hash == digest:
            return _json_su_kien_caliper(
                committed, context, ban_sua_doi_moi_nhat=_la_ban_sua_doi_caliper_moi_nhat(db, committed),
            )
        raise HTTPException(409, "Phiên bản caliper đã thay đổi; tải lại phép đo trước khi sửa.")

    event = RegionCaliperEventModel(
        request_id=str(request.request_id),
        assignment_request_id=str(request.assignment_request_id),
        study_id=ma_ca_chup,
        image_id=ma_anh,
        review_id=str(request.review_id),
        region_id=str(request.region_id),
        review_revision=context["review_revision"],
        mask_sha256=request.mask_sha256,
        label=request.label,
        measurement_revision=latest_revision + 1,
        coordinate_space=request.coordinate_space,
        points_json=request.points,
        source_width=chieu_rong,
        source_height=chieu_cao,
        diameter_px=round(distance_px, 3),
        diameter_mm=diameter_mm,
        pixel_spacing_mm=spacing if known_calibration else None,
        calibration_source=nguon if known_calibration else (nguon if nguon == "UNKNOWN" else "NONE"),
        calibration_hash=hieu_chuan["calibration_hash"],
        actor_id=user.id,
        request_hash=digest,
    )
    db.add(event)
    db.add(AuditLogModel(
        entity_name="region_caliper",
        entity_id=str(request.region_id),
        action_type="SAVE",
        actor_id=user.id,
        details={"study_id": ma_ca_chup, "image_id": ma_anh, "label": request.label,
                 "revision": latest_revision + 1, "request_id": str(request.request_id)},
    ))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        replay = db.get(RegionCaliperEventModel, str(request.request_id))
        if replay is not None and replay.actor_id == user.id and replay.request_hash == digest:
            replay_context = _ngu_canh_vung(
                db, ma_ca_chup, ma_anh, str(request.assignment_request_id), str(request.review_id),
                str(request.region_id), request.mask_sha256,
            )
            return _json_su_kien_caliper(
                replay, replay_context, ban_sua_doi_moi_nhat=_la_ban_sua_doi_caliper_moi_nhat(db, replay),
            )
        raise HTTPException(409, "Phép đo đã được cập nhật đồng thời; tải lại trước khi thử lại.") from exc
    db.refresh(event)
    response_context = _ngu_canh_vung(
        db,
        ma_ca_chup,
        ma_anh,
        str(request.assignment_request_id),
        str(request.review_id),
        str(request.region_id),
        request.mask_sha256,
    )
    return _json_su_kien_caliper(
        event, response_context, ban_sua_doi_moi_nhat=_la_ban_sua_doi_caliper_moi_nhat(db, event),
    )


def get_region_assessments(
    db: Session,
    ma_ca_chup: str,
    ma_anh: str,
    ma_yeu_cau_phan_cong: str,
    ma_ban_xem_xet: str,
    ma_vung: str,
    sha256_mat_na: str,
    *,
    limit: int = 100,
    cursor: str | None = None,
) -> dict:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise HTTPException(422, "Giới hạn trang lịch sử phải từ 1 đến 100.")
    context = _ngu_canh_vung(db, ma_ca_chup, ma_anh, ma_yeu_cau_phan_cong, ma_ban_xem_xet, ma_vung, sha256_mat_na)
    # Only the selected assignment can be current. Looking up its latest D1
    # directly avoids a global history cap hiding it behind older assignments.
    danh_sach_ma_moi_nhat = _latest_usable_d1_ids(db, context)
    query = db.query(RegionCDSSAssessmentModel).filter_by(
        study_id=ma_ca_chup, image_id=ma_anh, region_id=ma_vung,
    )
    cursor_values = _giai_ma_cursor_lich_su(cursor, "assessments")
    if cursor_values is not None:
        revision = cursor_values.get("revision")
        request_id = cursor_values.get("request_id")
        if (
            isinstance(revision, bool) or not isinstance(revision, int) or revision < 1
            or not isinstance(request_id, str) or not request_id or len(request_id) > 64
        ):
            raise HTTPException(422, "Cursor lịch sử assessment không hợp lệ.")
        created_at = _parse_cursor_datetime(cursor_values.get("created_at"))
        same_revision = RegionCDSSAssessmentModel.assessment_revision == revision
        same_timestamp = RegionCDSSAssessmentModel.created_at == created_at
        query = query.filter(or_(
            RegionCDSSAssessmentModel.assessment_revision < revision,
            and_(same_revision, RegionCDSSAssessmentModel.created_at < created_at),
            and_(same_revision, same_timestamp, RegionCDSSAssessmentModel.request_id < request_id),
        ))
    assessments = (
        query.order_by(
            RegionCDSSAssessmentModel.assessment_revision.desc(),
            RegionCDSSAssessmentModel.created_at.desc(),
            RegionCDSSAssessmentModel.request_id.desc(),
        )
        .limit(limit + 1)
        .all()
    )
    history_has_more = len(assessments) > limit
    assessments = assessments[:limit]
    latest_revision_by_assignment = dict(
        db.query(
            RegionCDSSAssessmentModel.assignment_request_id,
            func.max(RegionCDSSAssessmentModel.assessment_revision),
        )
        .filter_by(study_id=ma_ca_chup, image_id=ma_anh, region_id=ma_vung)
        .group_by(RegionCDSSAssessmentModel.assignment_request_id)
        .all()
    )
    lich_su = [
        _json_danh_gia(
            row,
            context,
            danh_sach_ma_moi_nhat,
            ban_sua_doi_moi_nhat=(
                row.assessment_revision == latest_revision_by_assignment.get(row.assignment_request_id)
            ),
        )
        for row in assessments
    ]
    latest_for_assignment = (
        db.query(RegionCDSSAssessmentModel)
        .filter_by(assignment_request_id=ma_yeu_cau_phan_cong, region_id=ma_vung)
        .order_by(RegionCDSSAssessmentModel.assessment_revision.desc())
        .first()
    )
    latest_revision = latest_for_assignment.assessment_revision if latest_for_assignment else 0
    latest_candidate = (
        _json_danh_gia(latest_for_assignment, context, danh_sach_ma_moi_nhat, ban_sua_doi_moi_nhat=True)
        if latest_for_assignment is not None
        else None
    )
    latest = latest_candidate if latest_candidate and latest_candidate["current"] else None
    next_cursor = None
    if history_has_more and assessments:
        last = assessments[-1]
        next_cursor = _ma_hoa_cursor_lich_su("assessments", {
            "revision": last.assessment_revision,
            "created_at": _normalize_cursor_datetime(last.created_at).isoformat(timespec="microseconds"),
            "request_id": last.request_id,
        })
    return {
        "study_id": ma_ca_chup,
        "image_id": ma_anh,
        "assignment_request_id": ma_yeu_cau_phan_cong,
        "review_id": ma_ban_xem_xet,
        "review_revision": context["review_revision"],
        "mask_sha256": sha256_mat_na,
        "region_id": ma_vung,
        "current": context["current"],
        "stale_reason": context["stale_reason"],
        "latest_revision": latest_revision,
        "latest": latest,
        "history": lich_su,
        "history_truncated": history_has_more,
        "history_has_more": history_has_more,
        "history_next_cursor": next_cursor,
    }


def luu_danh_gia_vung(
    db: Session,
    ma_ca_chup: str,
    ma_anh: str,
    request: RegionCDSSAssessmentRequest,
    user: UserModel,
) -> dict:
    if not co_vai_tro(user, "DOCTOR"):
        raise HTTPException(403, "Chỉ bác sĩ được lưu assessment RUO theo vùng.")
    payload = request.model_dump(mode="json", exclude={"lease_token", "page_instance_id"})
    digest = _json_hash({"study_id": ma_ca_chup, "image_id": ma_anh, **payload})
    existing = db.get(RegionCDSSAssessmentModel, str(request.request_id))
    if existing is not None:
        if existing.actor_id != user.id or existing.request_hash != digest:
            raise HTTPException(409, "Request ID đã được dùng với nội dung khác.")
        context = _ngu_canh_vung(
            db, ma_ca_chup, ma_anh, str(request.assignment_request_id), str(request.review_id),
            str(request.region_id), request.mask_sha256,
        )
        return {
            **_json_danh_gia(
                existing,
                context,
                _latest_usable_d1_ids(db, context),
                ban_sua_doi_moi_nhat=_la_ban_sua_doi_danh_gia_moi_nhat(db, existing),
            ),
            "study_id": ma_ca_chup,
            "image_id": ma_anh,
            "status": "SAVED_RUO",
            "replayed": True,
        }

    context = _ngu_canh_vung(
        db, ma_ca_chup, ma_anh, str(request.assignment_request_id), str(request.review_id),
        str(request.region_id), request.mask_sha256,
    )
    context = _khoa_ngu_canh_vung_hien_tai(
        db, context, user, request.lease_token, request.page_instance_id,
    )
    source_caliper = None
    if request.source_caliper_event_id is not None:
        source_caliper = db.get(RegionCaliperEventModel, str(request.source_caliper_event_id))
        if (
            source_caliper is None
            or source_caliper.assignment_request_id != str(request.assignment_request_id)
            or source_caliper.region_id != str(request.region_id)
            or source_caliper.label != "D1"
            or source_caliper.diameter_mm is None
            or source_caliper.calibration_hash != context["calibration"]["calibration_hash"]
        ):
            raise HTTPException(409, "Caliper nguồn đã thay đổi hoặc không có hiệu chuẩn hợp lệ.")
        latest_d1 = (
            db.query(RegionCaliperEventModel)
            .filter_by(
                assignment_request_id=str(request.assignment_request_id),
                region_id=str(request.region_id),
                label="D1",
            )
            .order_by(RegionCaliperEventModel.measurement_revision.desc())
            .first()
        )
        submitted_diameter = request.vision_findings.get("max_diameter_mm")
        if latest_d1 is None or latest_d1.request_id != source_caliper.request_id:
            raise HTTPException(409, "Caliper D1 mới hơn đã được lưu; tải lại và đối chiếu lại assessment.")
        if (
            isinstance(submitted_diameter, bool)
            or not isinstance(submitted_diameter, (int, float))
            or not is_finite_physical_value(submitted_diameter)
            or not math.isclose(float(submitted_diameter), source_caliper.diameter_mm, rel_tol=0, abs_tol=0.001)
        ):
            raise HTTPException(422, "Đường kính trong descriptor phải khớp D1 đã chọn; bỏ nguồn caliper nếu nhập lại thủ công.")

    latest = (
        db.query(RegionCDSSAssessmentModel)
        .filter_by(assignment_request_id=str(request.assignment_request_id), region_id=str(request.region_id))
        .order_by(RegionCDSSAssessmentModel.assessment_revision.desc())
        .first()
    )
    latest_revision = latest.assessment_revision if latest else 0
    if request.expected_assessment_revision != latest_revision:
        committed = db.get(RegionCDSSAssessmentModel, str(request.request_id))
        if committed is not None and committed.actor_id == user.id and committed.request_hash == digest:
            danh_sach_ma_nguon = set()
            if committed.source_caliper_event_id:
                source_d1 = (
                    db.query(RegionCaliperEventModel)
                    .filter_by(assignment_request_id=str(request.assignment_request_id),
                               region_id=str(request.region_id), label="D1")
                    .order_by(RegionCaliperEventModel.measurement_revision.desc())
                    .first()
                )
                if source_d1 and source_d1.request_id == committed.source_caliper_event_id:
                    danh_sach_ma_nguon.add(source_d1.request_id)
            return {
                "request_id": committed.request_id,
                "study_id": ma_ca_chup,
                "image_id": ma_anh,
                "assignment_request_id": committed.assignment_request_id,
                "region_id": committed.region_id,
                "review_id": committed.review_id,
                "review_revision": committed.review_revision,
                "mask_sha256": committed.mask_sha256,
                "assessment_revision": committed.assessment_revision,
                "vision_findings": committed.vision_findings_json,
                "patient_context": committed.patient_context_json,
                "source_caliper_event_id": committed.source_caliper_event_id,
                "source_caliper_revision": committed.source_caliper_revision,
                "result": committed.result_json,
                "current": _json_danh_gia(
                    committed,
                    context,
                    danh_sach_ma_nguon,
                    ban_sua_doi_moi_nhat=_la_ban_sua_doi_danh_gia_moi_nhat(db, committed),
                )["current"],
                "status": "SAVED_RUO",
                "replayed": True,
            }
        raise HTTPException(409, "Assessment đã đổi; tải lịch sử mới nhất trước khi lưu.")

    from backend.services.cdss_engine import CDSSReasoningEngine

    result = CDSSReasoningEngine().danh_gia_ca_benh(
        vision_findings=request.vision_findings,
        ngu_canh_benh_nhan=request.patient_context,
        danh_sach_dau_vao_adnex=None,
    )
    danh_gia = RegionCDSSAssessmentModel(
        request_id=str(request.request_id),
        assignment_request_id=str(request.assignment_request_id),
        study_id=ma_ca_chup,
        image_id=ma_anh,
        review_id=str(request.review_id),
        region_id=str(request.region_id),
        review_revision=context["review_revision"],
        mask_sha256=request.mask_sha256,
        assessment_revision=latest_revision + 1,
        vision_findings_json=request.vision_findings,
        patient_context_json=request.patient_context,
        source_caliper_event_id=source_caliper.request_id if source_caliper else None,
        source_caliper_revision=source_caliper.measurement_revision if source_caliper else None,
        result_json=result,
        actor_id=user.id,
        request_hash=digest,
    )
    db.add(danh_gia)
    db.add(AuditLogModel(
        entity_name="region_cdss_assessment",
        entity_id=str(request.region_id),
        action_type="SAVE_RUO_ASSESSMENT",
        actor_id=user.id,
        details={"study_id": ma_ca_chup, "image_id": ma_anh, "review_id": str(request.review_id),
                 "assessment_revision": latest_revision + 1, "request_id": str(request.request_id)},
    ))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        replay = db.get(RegionCDSSAssessmentModel, str(request.request_id))
        if replay is not None and replay.actor_id == user.id and replay.request_hash == digest:
            replay_context = _ngu_canh_vung(
                db, ma_ca_chup, ma_anh, str(request.assignment_request_id), str(request.review_id),
                str(request.region_id), request.mask_sha256,
            )
            return {
                **_json_danh_gia(
                    replay,
                    replay_context,
                    _latest_usable_d1_ids(db, replay_context),
                    ban_sua_doi_moi_nhat=_la_ban_sua_doi_danh_gia_moi_nhat(db, replay),
                ),
                "study_id": ma_ca_chup,
                "image_id": ma_anh,
                "status": "SAVED_RUO",
                "replayed": True,
            }
        raise HTTPException(409, "Assessment đã được cập nhật đồng thời; tải lại trước khi thử lại.") from exc

    response_context = _ngu_canh_vung(
        db,
        ma_ca_chup,
        ma_anh,
        str(request.assignment_request_id),
        str(request.review_id),
        str(request.region_id),
        request.mask_sha256,
    )
    return {
        **_json_danh_gia(
            danh_gia,
            response_context,
            _latest_usable_d1_ids(db, response_context),
            ban_sua_doi_moi_nhat=_la_ban_sua_doi_danh_gia_moi_nhat(db, danh_gia),
        ),
        "study_id": ma_ca_chup,
        "image_id": ma_anh,
        "status": "SAVED_RUO",
        "replayed": False,
    }
