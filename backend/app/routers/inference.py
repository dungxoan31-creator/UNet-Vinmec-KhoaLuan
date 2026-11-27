"""
Image Upload, IQA Validation, and Medical AI Inference Endpoints:
- Strict input validation & security checks (path traversal prevention, mime-types, file size)
- Image Quality Assessment (IQA) & Modality Verification
- Pure neural network forward pass without hardcoded overrides or mock responses
- Traceable model provenance & uncertainty quantification
- Clinical audit trail logging
"""

import base64
import hashlib
import json
import logging
import math
import os
import tempfile
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from typing import Annotated, Any, Literal
from uuid import UUID
from zipfile import ZIP_DEFLATED, ZipFile

import cv2
import numpy as np
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import Response
from PIL import Image
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from backend.app.config import (
    SYNTHETIC_DEMO_ALLOWED_UPLOAD_SHA256,
    SYNTHETIC_DEMO_MODE,
    UPLOAD_DIR,
    model_registry,
    model_unavailability_reason,
    preprocessor,
)
from backend.app.security import require_case_reader, require_clinical
from backend.core.image_utils import BYTE_TAI_LEN_TOI_DA, MAX_DECODED_IMAGE_PIXELS
from backend.core.prediction_idempotency import prediction_idempotency_digests
from backend.core.study_domains import ExamStatus
from backend.core.upload_idempotency import upload_idempotency_digests
from backend.db.database import (
    AuditLogModel,
    ImageModel,
    PredictionModel,
    ReviewModel,
    StudyModel,
    UserModel,
    VisitNumberCapacityExceeded,
    lay_db,
)
from backend.schemas.schemas import (
    CreateCaseRequest,
    ImageValidationResult,
    InteractivePromptRequest,
    MaskMeasurementsRequest,
    PredictionResponse,
)
from backend.services.audit_service import record_clinical_access
from backend.services.auto_assessment_service import generate_auto_assessment
from backend.services.calibration_service import get_automatic_calibration
from backend.services.case_lease_service import (
    _DANH_SACH_TRANG_THAI_CUOI_CUNG,
    co_quyen_giu_ca_benh_dang_hoat_dong,
    khoa_ca_benh_de_ghi,
    verify_active_case_lease_readonly,
    yeu_cau_quyen_giu_ca_benh_dang_hoat_dong,
)
from backend.services.correction_access import require_case_edit_access, yeu_cau_truy_cap_doc_ca_benh
from backend.services.dicom_privacy import minimize_dicom_patient_metadata
from backend.services.facility_service import is_global_admin
from backend.services.file_deletion_service import enqueue_upload_deletions, retry_pending_file_deletions
from backend.services.follicle_shadow import FollicleShadow
from backend.services.image_classifier import image_classifier, withhold_normal_ovary_suggestion
from backend.services.non_ovarian_classifier import non_ovarian_classifier
from backend.services.ovary_anatomy_service import ovary_anatomy_shadow
from backend.services.unified_findings_service import build_unified_findings
from backend.services.workbook_multitask_classifier import workbook_multitask_classifier
from backend.services.image_service import (
    decode_ultrasound_image,
    la_dicom_sieu_am_khung_don,
    lay_hieu_chuan_anh,
    trich_xuat_khoang_cach_hieu_chuan_dicom,
)
from backend.services.image_service import (
    kiem_tra_hop_le_khoang_cach_diem_anh as _validate_pixel_spacing,
)
from backend.services.inference_engine import InferenceEngine, InvalidModelOutputError
from backend.services.measurement_safety import (
    TRUSTED_CALIBRATION_SOURCES,
    prediction_measurements_match_calibration,
    strip_unverified_physical_measurements,
)
from backend.services.metadata_extractor import extract_file_metadata
from backend.services.model_service import InferenceBusyError
from backend.services.patient_identity import BenhNhanChuaDangKy, tim_benh_nhan_theo_ma_nguon
from backend.services.pcos_classifier import withhold_pcos_suggestion
from backend.services.source_measurements import doi_chieu_hieu_chuan_dicom, measure_source_mask

router = APIRouter(tags=["Image & Inference"], dependencies=[Depends(require_case_reader)])
logger = logging.getLogger(__name__)
follicle_shadow = FollicleShadow.from_manifest(
    os.getenv("APP_FOLLICLE_SHADOW_MANIFEST"), stop_file=os.getenv("APP_FOLLICLE_SHADOW_STOP_FILE")
)
PCOS_AUTO_ROUTING_THRESHOLD = float(os.getenv("APP_PCOS_AUTO_ROUTING_THRESHOLD", "0.90"))


class ImageQualityLifecycleResult(ImageValidationResult):
    """IQA result with optional clinician-selected image lifecycle state."""

    image_id: str | None = None
    study_id: str | None = None
    quality_status: Literal["PENDING_REVIEW", "ACCEPTED", "NEEDS_REUPLOAD", "REJECTED"] | None = None
    quality_reason: str | None = None
    review_revision: int | None = None
    warning_override_required: bool = False


class ImageQualityOverrideRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=240)

    @field_validator("reason", mode="before")
    @classmethod
    def strip_reason(cls, value):
        return value.strip() if isinstance(value, str) else value


def _has_iqa_warning(validation: dict) -> bool:
    return validation["is_suitable"] and any(item.get("status") == "WARN" for item in validation.get("checklist", ()))


def _iqa_warning_override(db: Session, image: ImageModel) -> AuditLogModel | None:
    return (
        db.query(AuditLogModel)
        .filter_by(entity_name="image", entity_id=image.id, action_type="IMAGE_IQA_WARNING_OVERRIDE")
        .order_by(AuditLogModel.id.desc())
        .first()
    )


def _reject_oversized_decoded_dimensions(width, height) -> None:
    try:
        width, height = int(width), int(height)
    except (TypeError, ValueError, OverflowError):
        return
    if width > 0 and height > 0 and width * height > MAX_DECODED_IMAGE_PIXELS:
        raise HTTPException(
            status_code=413,
            detail="Kích thước ảnh giải mã vượt giới hạn (> 25 triệu pixels).",
        )


def _preflight_raster_dimensions(contents: bytes) -> None:
    """Reject oversized raster headers before file writes or full pixel decode."""
    try:
        with Image.open(BytesIO(contents)) as image_header:
            chieu_rong, chieu_cao = image_header.size
    except Image.DecompressionBombError as exc:
        raise HTTPException(
            status_code=413,
            detail="Kích thước ảnh giải mã vượt giới hạn (> 25 triệu pixels).",
        ) from exc
    except Exception:
        return
    _reject_oversized_decoded_dimensions(chieu_rong, chieu_cao)


def _preflight_dicom_dimensions(tap_du_lieu_dicom) -> None:
    _reject_oversized_decoded_dimensions(tap_du_lieu_dicom.get("Columns"), tap_du_lieu_dicom.get("Rows"))


def _xac_minh_commit_tai_len(bind, ma_anh: str, duong_dan_tep: str, source_content_sha256: str) -> bool | None:
    """Return True/False for a confirmed commit outcome, or None when it is uncertain."""
    if bind is None:
        return None
    try:
        with Session(bind=bind) as verify_db:
            ban_ghi_anh = verify_db.get(ImageModel, ma_anh)
            if ban_ghi_anh is None:
                return False
            if (
                ban_ghi_anh.raw_path != duong_dan_tep
                or ban_ghi_anh.filename != os.path.basename(duong_dan_tep)
                or ban_ghi_anh.source_content_sha256 != source_content_sha256
            ):
                return None
            audit_exists = (
                verify_db.query(AuditLogModel.id)
                .filter_by(entity_name="image", entity_id=ma_anh, action_type="UPLOAD_IMAGE")
                .first()
                is not None
            )
            if not audit_exists or not os.path.isfile(duong_dan_tep):
                return None
            return True
    except Exception:
        return None


def kiem_tra_hop_le_khoang_cach_diem_anh(spacing: float | None) -> float | None:
    """Translate service validation errors into the API's 422 response contract."""
    try:
        return _validate_pixel_spacing(spacing)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _validated_prediction_letterbox_scale(transform, image_record) -> float | None:
    """Return the saved 512x512 letterbox scale only when it matches the source image."""
    if not isinstance(transform, dict):
        return None

    chieu_rong = getattr(image_record, "width", None)
    chieu_cao = getattr(image_record, "height", None)
    if type(chieu_rong) is not int or type(chieu_cao) is not int or chieu_rong <= 0 or chieu_cao <= 0:
        return None

    for key, expected in (("orig_w", chieu_rong), ("orig_h", chieu_cao)):
        value = transform.get(key)
        if type(value) is not int or value != expected:
            return None

    scale_value = transform.get("scale")
    if isinstance(scale_value, bool) or not isinstance(scale_value, (int, float)):
        return None
    try:
        scale = float(scale_value)
    except (OverflowError, TypeError, ValueError):
        return None
    expected_scale = min(512 / chieu_rong, 512 / chieu_cao)
    if not math.isfinite(scale) or scale <= 0 or not math.isclose(scale, expected_scale, rel_tol=1e-12, abs_tol=1e-12):
        return None

    expected_new_w = int(chieu_rong * expected_scale)
    expected_new_h = int(chieu_cao * expected_scale)
    expected_pad_w = (512 - expected_new_w) // 2
    expected_pad_h = (512 - expected_new_h) // 2
    for key, expected in (
        ("new_w", expected_new_w),
        ("new_h", expected_new_h),
        ("pad_w", expected_pad_w),
        ("pad_h", expected_pad_h),
    ):
        value = transform.get(key)
        if type(value) is not int or value != expected:
            return None
    return scale


def _stored_upload_replay_response(
    db: Session,
    image_record: ImageModel,
    *,
    du_lieu_mo_ta_dicom: dict | None,
    ten_tep_tho: str | None,
) -> dict:
    """Rebuild the successful upload response from the committed image row."""
    upload_root = os.path.realpath(UPLOAD_DIR)
    stored_path = os.path.realpath(image_record.raw_path)
    try:
        path_is_owned = os.path.commonpath((upload_root, stored_path)) == upload_root
    except ValueError:
        path_is_owned = False
    if not path_is_owned or not os.path.isfile(stored_path):
        raise HTTPException(
            status_code=503,
            detail="Ảnh đã được ghi nhận nhưng tệp nguồn chưa sẵn sàng để phát lại. Cần quản trị viên đối soát.",
        )

    study = db.query(StudyModel).filter(StudyModel.id == image_record.study_id).first()
    if study is None:
        raise HTTPException(
            status_code=503,
            detail="Ảnh đã được ghi nhận nhưng ca khám không khả dụng để phát lại.",
        )
    image_np = decode_ultrasound_image(stored_path)
    if image_np is None:
        raise HTTPException(
            status_code=503,
            detail="Ảnh đã được ghi nhận nhưng không thể đọc lại tệp nguồn an toàn.",
        )

    return {
        "image_id": image_record.id,
        "exam_status": study.exam_status,
        "study_id": image_record.study_id,
        "visit_no": study.visit_no,
        "laterality": image_record.laterality,
        "filename": image_record.filename,
        "dimensions": [image_record.width, image_record.height],
        "size_kb": round(os.path.getsize(stored_path) / 1024, 1),
        "dicom_metadata": du_lieu_mo_ta_dicom,
        "autofill_metadata": extract_file_metadata(stored_path, ten_tep_tho),
        "calibration": get_automatic_calibration(stored_path, image_np),
        "quality_status": image_record.quality_status,
        "quality_reason": image_record.quality_reason,
        "replaces_image_id": image_record.replaces_image_id,
        "review_revision": study.review_revision or 0,
        "message": "Ảnh đã được tải lên trước đó; dùng lại ảnh đã ghi nhận.",
        "idempotent_replay": True,
    }


def _stored_prediction_replay_response(
    prediction: PredictionModel,
    image_record: ImageModel,
    sinh_lop_phu: bool = False,
    bao_gom_anh_goc: bool = True,
    ban_sua_doi_ban_xem_xet: int | None = None,
) -> dict:
    """Rebuild a committed inference response without running the model a second time."""
    extras = prediction.response_extras_json if isinstance(prediction.response_extras_json, dict) else {}
    if image_record.study_id:
        committed_revision = extras.get("case_review_revision")
        if (
            type(committed_revision) is not int
            or type(ban_sua_doi_ban_xem_xet) is not int
            or committed_revision != ban_sua_doi_ban_xem_xet
        ):
            raise HTTPException(
                status_code=409,
                detail="Ca đã thay đổi sau dự đoán này; hãy tải lại ca trước khi thử lại.",
            )
    if not os.path.isfile(image_record.raw_path):
        raise HTTPException(
            status_code=503,
            detail="Dự đoán đã được lưu nhưng ảnh nguồn không khả dụng để phát lại an toàn.",
        )
    img_np = decode_ultrasound_image(image_record.raw_path, grayscale=True)
    if img_np is None:
        raise HTTPException(
            status_code=503,
            detail="Dự đoán đã được lưu nhưng ảnh nguồn không thể giải mã để phát lại an toàn.",
        )
    stored_measurements = prediction.measurements if isinstance(prediction.measurements, dict) else {}
    stored_provenance = prediction.provenance_json
    trusted_measurements = prediction_measurements_match_calibration(
        stored_measurements,
        lay_hieu_chuan_anh(image_record),
        stored_provenance,
    )
    safe_measurements = (
        stored_measurements if trusted_measurements else strip_unverified_physical_measurements(stored_measurements)
    )
    safe_provenance = (
        stored_provenance if trusted_measurements else strip_unverified_physical_measurements(stored_provenance)
    )
    try:
        _, padded_gray, _, iqa_report = preprocessor.preprocess_for_inference(img_np)
        if sinh_lop_phu:
            mat_na_nhi_phan = InferenceEngine.rle_to_mask(prediction.raw_mask_rle)
            overlay = InferenceEngine.sinh_base64_lop_phu(padded_gray, mat_na_nhi_phan, safe_measurements)
        else:
            overlay = None
    except (KeyError, TypeError, ValueError, cv2.error) as exc:
        raise HTTPException(
            status_code=503,
            detail="Dự đoán đã được lưu nhưng bản ghi không thể dựng lại an toàn.",
        ) from exc

    if bao_gom_anh_goc:
        original_encoded, original_buffer = cv2.imencode(".png", padded_gray)
        if not original_encoded:
            raise HTTPException(status_code=503, detail="Không thể dựng lại ảnh nguồn đã lưu.")
        orig_b64 = "data:image/png;base64," + base64.b64encode(original_buffer).decode("ascii")
    else:
        orig_b64 = None

    return {
        "image_id": image_record.id,
        "prediction_id": prediction.id,
        "study_id": image_record.study_id,
        "review_revision": ban_sua_doi_ban_xem_xet,
        "filename": image_record.filename,
        "confidence_score": prediction.confidence_score,
        "inference_time_ms": prediction.inference_time_ms,
        "iqa": extras.get("iqa") or iqa_report,
        "measurements": safe_measurements,
        "acoustic_profile": extras.get("acoustic_profile"),
        "cdss_classification": extras.get("cdss_classification"),
        "rle_mask": prediction.raw_mask_rle,
        "overlay_base64": overlay,
        "original_image_base64": orig_b64,
        "uncertainty": extras.get("uncertainty"),
        "quality_gate": extras.get("quality_gate"),
        "provenance": safe_provenance,
        "timings": extras.get("timings"),
        "ai_diagnosis": withhold_normal_ovary_suggestion(extras.get("ai_diagnosis")),
        "pcos_classification": withhold_pcos_suggestion(extras.get("pcos_classification")),
        "auto_assessment": generate_auto_assessment(
            extras.get("ai_diagnosis"),
            safe_measurements,
            {"menopausal_status": image_record.study.menopausal_status if image_record.study else None},
        ),
        "unified_findings": extras.get("unified_findings"),
        "idempotent_replay": True,
    }


_REUSED_UPLOAD_KEY_DETAIL = "Khóa thử lại đã được dùng cho một yêu cầu tải ảnh khác."
_DUPLICATE_IMAGE_DETAIL = "Ảnh này đã tồn tại trong ca khám."


def _remove_if_exists(path: str | None) -> None:
    if path is None:
        return
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def _find_upload_replay(db: Session, upload_key_digest: str, upload_request_digest: str | None):
    """Return the image already stored under this idempotency key; 409 if the key was reused for another request."""
    previous = db.query(ImageModel).filter(ImageModel.upload_idempotency_key_digest == upload_key_digest).first()
    if previous is not None and previous.upload_idempotency_request_digest != upload_request_digest:
        raise HTTPException(status_code=409, detail=_REUSED_UPLOAD_KEY_DETAIL)
    return previous


async def _read_upload_contents(file: UploadFile) -> bytes:
    contents = await file.read(BYTE_TAI_LEN_TOI_DA + 1)
    if len(contents) > BYTE_TAI_LEN_TOI_DA:
        raise HTTPException(
            status_code=413, detail="Dung lượng file quá lớn (> 20MB). Vui lòng nén hoặc chọn file nhỏ hơn."
        )
    if len(contents) < 64:
        raise HTTPException(status_code=400, detail="File ảnh rỗng hoặc kích thước quá nhỏ (< 64 bytes).")
    return contents


async def _sanitize_dicom_upload(contents: bytes, study_id: str | None, laterality: str | None, ma_anh: str):
    """Validate a single-frame US DICOM and minimize its patient metadata.

    Returns (sanitized_bytes, sanitized_sha256, dicom_metadata).
    """
    try:
        import pydicom

        dicom_dataset = await run_in_threadpool(pydicom.dcmread, BytesIO(contents))
        supported_dicom = la_dicom_sieu_am_khung_don(dicom_dataset)
    except Exception:
        supported_dicom = False
    if not supported_dicom:
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ DICOM siêu âm 2D một frame có Modality US.")
    _preflight_dicom_dimensions(dicom_dataset)
    burned_in_annotation = str(dicom_dataset.get("BurnedInAnnotation", "UNKNOWN")).strip().upper()
    if burned_in_annotation != "NO":
        raise HTTPException(
            status_code=422,
            detail=(
                "DICOM có chữ định danh trong pixel hoặc chưa xác nhận trạng thái. "
                "Hãy rà soát và loại bỏ thông tin định danh trước khi tải lên."
            ),
        )
    dicom_study_key = study_id or ma_anh
    dicom_series_key = f"{dicom_study_key}:{laterality or ma_anh}"
    await run_in_threadpool(
        minimize_dicom_patient_metadata,
        dicom_dataset,
        study_key=dicom_study_key,
        series_key=dicom_series_key,
        instance_key=ma_anh,
    )
    sanitized = BytesIO()
    try:
        await run_in_threadpool(dicom_dataset.save_as, sanitized)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="DICOM cannot be safely normalized.") from exc
    contents = sanitized.getvalue()
    if len(contents) > BYTE_TAI_LEN_TOI_DA:
        raise HTTPException(status_code=413, detail="Processed DICOM exceeds the upload size limit.")
    dicom_metadata = {
        "modality": "US",
        "number_of_frames": 1,
        "privacy_processing": {
            "status": "partial_metadata_minimization",
            "pixel_data_reviewed": False,
            "burned_in_annotation": str(dicom_dataset.get("BurnedInAnnotation", "UNKNOWN")),
        },
    }
    return contents, hashlib.sha256(contents).hexdigest(), dicom_metadata


@dataclass
class StagedUpload:
    path: str
    pixels: np.ndarray
    spacing: float | None
    calibration_source: str | None


async def _validate_staged_upload(path: str) -> StagedUpload:
    pixels = await run_in_threadpool(decode_ultrasound_image, path)
    if pixels is None:
        raise HTTPException(status_code=400, detail="Không thể đọc nội dung file ảnh y tế. File có thể bị hỏng.")
    height, width = pixels.shape[:2]
    _reject_oversized_decoded_dimensions(width, height)
    quality = await run_in_threadpool(preprocessor.validate_ultrasound_suitability, pixels)
    if not quality.get("is_acceptable", quality.get("is_suitable", False)):
        raise HTTPException(
            status_code=422,
            detail=quality.get("error_message") or "Ảnh không phù hợp để phân tích siêu âm. Hãy chọn ảnh khác.",
        )
    spacing = await run_in_threadpool(trich_xuat_khoang_cach_hieu_chuan_dicom, path)
    source = "DICOM" if spacing is not None else None
    if spacing is None:
        automatic = await run_in_threadpool(get_automatic_calibration, path, pixels)
        if automatic.get("calibrated") and automatic.get("pixel_spacing_mm") is not None:
            spacing = automatic["pixel_spacing_mm"]
            source = str(automatic.get("source", "RULER")).upper()
    return StagedUpload(path, pixels, spacing, source)


def _reject_duplicate_in_study(db: Session, study, source_content_sha256: str, uploaded_hash: str) -> None:
    """Duplicate key is source_content_sha256 (original upload bytes); uploaded_hash is the stored bytes."""
    for existing_image in db.query(ImageModel).filter(ImageModel.study_id == study.id):
        if existing_image.source_content_sha256:
            if existing_image.source_content_sha256 == source_content_sha256:
                raise HTTPException(status_code=409, detail=_DUPLICATE_IMAGE_DETAIL)
            continue
        # Legacy rows without a stored hash: compare against the stored file on disk
        # (for sanitized DICOM the stored bytes match uploaded_hash, not the original).
        try:
            with open(existing_image.raw_path, "rb") as existing_file:
                if hashlib.file_digest(existing_file, "sha256").hexdigest() in {source_content_sha256, uploaded_hash}:
                    raise HTTPException(status_code=409, detail=_DUPLICATE_IMAGE_DETAIL)
        except FileNotFoundError:
            continue


def _enforce_case_image_limit(db: Session, study, replaces_image_id: str | None) -> None:
    if study is None:
        return
    images = db.query(ImageModel.id, ImageModel.replaces_image_id).filter_by(study_id=study.id).all()
    superseded = {image.replaces_image_id for image in images if image.replaces_image_id}
    if replaces_image_id in superseded:
        raise HTTPException(status_code=409, detail="Ảnh đã được thay thế. Vui lòng tải lại ca khám.")
    if replaces_image_id is None and sum(image.id not in superseded for image in images) >= 2:
        raise HTTPException(
            status_code=413,
            detail="Mỗi ca khám chỉ được lưu tối đa 2 ảnh.",
        )


def _create_study_for_upload(db: Session, current_user: UserModel, anonymized_pid, patient_age):
    """Create a PENDING study (and patient if a PID is given) in the uploader's facility."""
    global_admin = is_global_admin(current_user)
    if not global_admin and not current_user.facility_id:
        raise HTTPException(
            status_code=403,
            detail="Tài khoản chưa được gán cơ sở y tế. Vui lòng liên hệ quản trị viên.",
        )
    assigned_facility_id = current_user.facility_id
    if not assigned_facility_id:
        raise HTTPException(status_code=403, detail="Chọn một cơ sở trước khi tạo ca khám.")

    clean_pid = anonymized_pid.strip() if anonymized_pid else None
    try:
        benh_nhan = tim_benh_nhan_theo_ma_nguon(db, clean_pid, ma_co_so=assigned_facility_id)
    except BenhNhanChuaDangKy as exc:
        raise HTTPException(
            status_code=422, detail="Bệnh nhân chưa có trong danh sách của cơ sở. Tiếp nhận hồ sơ trước."
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Mã bệnh nhân nguồn không hợp lệ.") from exc

    study = StudyModel(
        id=str(uuid.uuid4()),
        patient=benh_nhan,
        # Age is a fact of this visit, not of the pseudonymized patient.
        patient_age=(patient_age or None),
        study_date=datetime.now().strftime("%Y-%m-%d"),
        probe_type=None,
        facility_id=assigned_facility_id,
        assignee_id=current_user.id,
    )
    db.add(study)
    db.flush()
    return study


def _start_exam_on_persisted_image(db: Session, study: StudyModel, current_user: UserModel, *, bump_revision: bool):
    """WAITING -> IN_PROGRESS in the same transaction that persists the image (S1: images start an exam)."""
    if study.exam_status == ExamStatus.IN_PROGRESS:
        return
    if study.exam_status != ExamStatus.WAITING:
        raise HTTPException(status_code=409, detail="Ca khám đã đóng. Mở lại ca để tải ảnh.")
    study.exam_status = ExamStatus.IN_PROGRESS
    if bump_revision:
        study.review_revision = (study.review_revision or 0) + 1
    study.visit_updated_at = datetime.now(UTC)
    db.add(
        AuditLogModel(
            entity_name="study",
            entity_id=study.id,
            action_type="EXAM_STARTED",
            actor_id=current_user.id,
            details={
                "from_status": ExamStatus.WAITING,
                "to_status": ExamStatus.IN_PROGRESS,
                "facility_id": study.facility_id,
                "review_revision": study.review_revision,
            },
            timestamp=study.visit_updated_at,
        )
    )


def _map_upload_integrity_error(exc: IntegrityError) -> None:
    orig_str = str(getattr(exc, "orig", exc))
    if "uq_study_source_content_sha256" in orig_str or "images.study_id, images.source_content_sha256" in orig_str:
        raise HTTPException(status_code=409, detail=_DUPLICATE_IMAGE_DETAIL) from exc
    if "FOREIGN KEY" in orig_str.upper() or "foreign key" in orig_str.lower():
        raise HTTPException(status_code=404, detail="Mã ca khám không tồn tại hoặc đã bị xóa.") from exc


def _enqueue_failed_upload_cleanup(bind, failed_cleanup_paths: list[str]) -> None:
    """Persist undeletable upload files to the deletion outbox in a fresh session."""
    cleanup_db = None
    try:
        if bind is None:
            raise RuntimeError("Could not obtain database bind for cleanup outbox")
        cleanup_db = Session(bind=bind)
        pending_ids = enqueue_upload_deletions(cleanup_db, failed_cleanup_paths, UPLOAD_DIR)
        cleanup_db.commit()
        retry_pending_file_deletions(cleanup_db, UPLOAD_DIR, pending_ids)
    except Exception as cleanup_error:
        cleanup_rollback_error_type = None
        if cleanup_db is not None:
            try:
                cleanup_db.rollback()
            except Exception as rollback_error:
                cleanup_rollback_error_type = type(rollback_error).__name__
        logger.critical(
            "Upload cleanup and cleanup-outbox persistence both failed; orphan may remain.",
            extra={
                "upload_cleanup_double_failure": True,
                "cleanup_error_type": type(cleanup_error).__name__,
                "cleanup_rollback_error_type": cleanup_rollback_error_type,
            },
        )
    finally:
        if cleanup_db is not None:
            try:
                cleanup_db.close()
            except Exception as close_error:
                logger.critical(
                    "Upload cleanup session close failed.",
                    extra={
                        "upload_cleanup_session_close_failure": True,
                        "close_error_type": type(close_error).__name__,
                    },
                )


def _reconcile_failed_upload(db: Session, ma_anh, duong_dan_tep, source_content_sha256, staged_path, response_payload):
    """After an upload error: roll back, verify durable state, and clean files.

    Returns the response payload if the commit is verified to have persisted;
    otherwise returns None and the caller must re-raise the original error.
    """
    rollback_error_type = None
    try:
        db.rollback()
    except Exception as rollback_error:
        rollback_error_type = type(rollback_error).__name__
        logger.critical(
            "Upload transaction rollback failed; reconciling durable state.",
            extra={
                "upload_rollback_failure": True,
                "rollback_error_type": rollback_error_type,
            },
        )

    try:
        bind = db.get_bind()
    except Exception:
        bind = None
    try:
        db.close()
    except Exception as close_error:
        logger.critical(
            "Upload session close failed during transaction reconciliation.",
            extra={
                "upload_session_close_failure": True,
                "close_error_type": type(close_error).__name__,
            },
        )

    commit_state = _xac_minh_commit_tai_len(bind, ma_anh, duong_dan_tep, source_content_sha256)
    if commit_state is True and response_payload is not None:
        logger.critical(
            "Upload commit raised after the image and audit record were persisted; returning verified result.",
            extra={"upload_commit_error_after_persist": True},
        )
        return response_payload
    if commit_state is None:
        if staged_path is not None:
            try:
                os.remove(staged_path)
            except OSError:
                logger.critical(
                    "Upload staging cleanup failed while the database outcome was uncertain.",
                    extra={"upload_staging_cleanup_failure": True},
                )
        logger.critical(
            "Upload commit outcome is uncertain; staged file retained for database safety.",
            extra={
                "upload_commit_state_unknown": True,
                "rollback_error_type": rollback_error_type,
            },
        )
        return None

    cleanup_paths = [duong_dan_tep] + ([staged_path] if staged_path is not None else [])
    failed_cleanup_paths = []
    for cleanup_path in cleanup_paths:
        try:
            os.remove(cleanup_path)
        except FileNotFoundError:
            continue
        except OSError:
            failed_cleanup_paths.append(cleanup_path)
    if failed_cleanup_paths:
        _enqueue_failed_upload_cleanup(bind, failed_cleanup_paths)
    return None


@router.post("/api/upload")
async def upload_image(
    file: UploadFile = File(...),
    study_id: str | None = Form(None),
    laterality: str | None = Form(None),
    anonymized_pid: str | None = Form(None, max_length=64),
    patient_age: str | None = Form(None, max_length=20),
    pixel_spacing_mm: float | None = Form(None),
    idempotency_key: UUID | None = Header(None, alias="Idempotency-Key"),
    lease_token: str | None = Header(None, alias="X-Case-Lease-Token"),
    page_instance_id: str | None = Header(None, alias="X-Case-Page-Instance-Id"),
    replaces_image_id: str | None = Header(None, alias="X-Replaces-Image-Id"),
    expected_revision: int | None = Header(None, alias="X-Case-Expected-Revision", ge=0),
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
    laterality_confirmation: Annotated[str | None, Form(max_length=66)] = None,
):
    """
    Upload an ultrasound image, validate format & size, store securely, and attach to a study.
    """
    if anonymized_pid is not None:
        anonymized_pid = anonymized_pid.strip()
        if not anonymized_pid:
            raise HTTPException(status_code=422, detail="PID must not be blank.")
    kiem_tra_hop_le_khoang_cach_diem_anh(pixel_spacing_mm)
    if laterality is not None and laterality not in {"R", "L"}:
        raise HTTPException(status_code=422, detail="Bên khám phải là R hoặc L.")
    if replaces_image_id is not None and laterality is None:
        raise HTTPException(status_code=422, detail="Cần xác nhận bên của ảnh thay thế.")
    study = db.query(StudyModel).filter(StudyModel.id == study_id).first() if study_id else None
    if study_id and study is None:
        raise HTTPException(status_code=404, detail="Mã ca khám không tồn tại.")
    if SYNTHETIC_DEMO_MODE and study is None:
        raise HTTPException(
            status_code=422,
            detail="Chế độ demo yêu cầu ca DEMO-SYNTHETIC-* đã được tạo trước khi tải ảnh.",
        )
    existing_study_id = study.id if study else None
    initial_assignment_revision = study.review_revision or 0 if study else None
    replacement_upload = replaces_image_id is not None
    if replacement_upload and expected_revision is None:
        raise HTTPException(status_code=409, detail="A replacement requires the current case revision.")
    initial_image_exists = (
        db.query(ImageModel.id).filter(ImageModel.study_id == existing_study_id).first() is not None
        if existing_study_id
        else False
    )
    if existing_study_id:
        require_case_edit_access(db, current_user, study)
        if study.ovary_side in {"L", "R", "LEFT", "RIGHT", "BOTH"} and laterality is None:
            raise HTTPException(status_code=422, detail="Cần xác nhận bên của ảnh trong ca khám này.")
    first_pending_upload = bool(
        study
        and (study.report_status or "").upper() == "PENDING"
        and not initial_image_exists
        and not replacement_upload
    )
    active_lease_exists = bool(
        first_pending_upload and existing_study_id and co_quyen_giu_ca_benh_dang_hoat_dong(db, existing_study_id)
    )
    requires_lease = bool(
        existing_study_id
        and (
            replacement_upload
            or lease_token is not None
            or page_instance_id is not None
            or not first_pending_upload
            or active_lease_exists
        )
    )
    if expected_revision is not None and not requires_lease and not replacement_upload:
        raise HTTPException(status_code=409, detail="A case revision requires an active case lease.")
    if laterality and study:
        allowed_lateralities = {
            "BOTH": {"L", "R"},
            "LEFT": {"L"},
            "RIGHT": {"R"},
        }.get(study.ovary_side)
        if allowed_lateralities is not None and laterality not in allowed_lateralities:
            raise HTTPException(status_code=422, detail="Bên ảnh không khớp với phạm vi bên đã khai báo cho ca khám.")
    ext = os.path.splitext(file.filename or "uploaded_image.png")[1].lower()
    if ext not in [".png", ".jpg", ".jpeg", ".dcm"]:
        raise HTTPException(
            status_code=400, detail="Định dạng file không hợp lệ. Vui lòng chọn ảnh PNG, JPG, JPEG hoặc DICOM (.dcm)."
        )

    contents = await _read_upload_contents(file)
    uploaded_hash = hashlib.sha256(contents).hexdigest()
    if SYNTHETIC_DEMO_MODE and uploaded_hash not in SYNTHETIC_DEMO_ALLOWED_UPLOAD_SHA256:
        raise HTTPException(
            status_code=422,
            detail="Chế độ demo chỉ chấp nhận fixture tổng hợp đã được cấu hình.",
        )
    source_content_sha256 = uploaded_hash
    upload_key_digest = None
    upload_request_digest = None
    if isinstance(idempotency_key, UUID):
        upload_key_digest, upload_request_digest = upload_idempotency_digests(
            idempotency_key,
            current_user.id,
            {
                "study_id": study_id,
                "laterality": laterality,
                "source_content_sha256": source_content_sha256,
                "extension": ext,
                "pixel_spacing_mm": pixel_spacing_mm,
                "anonymized_pid": anonymized_pid,
                "patient_age": patient_age,
                "replaces_image_id": replaces_image_id,
                "expected_revision": expected_revision,
            },
        )

    dicom_metadata = None
    ma_anh = str(uuid.uuid4())
    if ext == ".dcm":
        contents, uploaded_hash, dicom_metadata = await _sanitize_dicom_upload(
            contents, existing_study_id, laterality, ma_anh
        )
    else:
        # Corrupt or unsupported raster bytes continue through the normal 400 path.
        await run_in_threadpool(_preflight_raster_dimensions, contents)

    if upload_key_digest is not None:
        previous_upload = _find_upload_replay(db, upload_key_digest, upload_request_digest)
        if previous_upload is not None:
            return _stored_upload_replay_response(
                db,
                previous_upload,
                du_lieu_mo_ta_dicom=dicom_metadata,
                ten_tep_tho=file.filename,
            )

    if replacement_upload:
        replacement_source = (
            db.query(ImageModel)
            .filter(ImageModel.id == replaces_image_id, ImageModel.study_id == existing_study_id)
            .first()
        )
        if replacement_source is None or replacement_source.quality_status != "NEEDS_REUPLOAD":
            raise HTTPException(status_code=409, detail="The selected image is not awaiting replacement in this case.")
        if (study.review_revision or 0) != expected_revision:
            raise HTTPException(status_code=409, detail="The case changed; refresh it before replacing this image.")

    if existing_study_id and requires_lease:
        try:
            verify_active_case_lease_readonly(
                db,
                existing_study_id,
                current_user,
                lease_token,
                page_instance_id,
            )
        except HTTPException as exc:
            if (replacement_upload or active_lease_exists) and exc.status_code == 423:
                raise HTTPException(
                    status_code=409,
                    detail="An image upload requires an active case lease.",
                ) from exc
            raise
        if expected_revision is None and not replacement_upload:
            raise HTTPException(status_code=422, detail="An expected case revision is required for this upload.")

    if laterality and laterality_confirmation != f"{laterality}:{source_content_sha256}":
        raise HTTPException(status_code=422, detail="Cần đối chiếu và xác nhận bên của đúng tệp ảnh.")
    if study:
        _reject_duplicate_in_study(db, study, source_content_sha256, uploaded_hash)

    save_filename = f"{ma_anh}{ext}"
    duong_dan_tep = os.path.join(UPLOAD_DIR, save_filename)
    staged_path = None
    response_payload = None

    try:
        # Decode a same-root temporary file; the final name appears only after
        # validation and immediately before the database commit.
        db.close()
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        with tempfile.NamedTemporaryFile(prefix=".upload-", suffix=ext, dir=UPLOAD_DIR, delete=False) as staged_file:
            staged_path = staged_file.name
            staged_file.write(contents)
        staged = await _validate_staged_upload(staged_path)
        img_np = staged.pixels
        calibrated_spacing, auto_cal_source = staged.spacing, staged.calibration_source
        if dicom_metadata is not None:
            dicom_metadata["calibrated_spacing_mm"] = calibrated_spacing if auto_cal_source == "DICOM" else None
        h, w = img_np.shape[:2]

        if upload_key_digest is not None:
            concurrent_upload = _find_upload_replay(db, upload_key_digest, upload_request_digest)
            if concurrent_upload is not None:
                db.rollback()
                _remove_if_exists(staged_path)
                staged_path = None
                return _stored_upload_replay_response(
                    db,
                    concurrent_upload,
                    du_lieu_mo_ta_dicom=dicom_metadata,
                    ten_tep_tho=file.filename,
                )

        if existing_study_id:
            # This is the transaction boundary for lease semantics: expiry at
            # this checkpoint returns 423; after renewal, the lease update and
            # image/audit writes remain held together through commit or rollback.
            if first_pending_upload and not requires_lease:
                khoa_ca_benh_de_ghi(db, existing_study_id)
            if requires_lease:
                try:
                    yeu_cau_quyen_giu_ca_benh_dang_hoat_dong(
                        db,
                        existing_study_id,
                        current_user,
                        lease_token,
                        page_instance_id,
                        expected_revision=expected_revision,
                        advance_revision=True,
                    )
                except HTTPException as exc:
                    if exc.status_code == 409 and upload_key_digest is not None:
                        db.rollback()
                        committed_upload = _find_upload_replay(db, upload_key_digest, upload_request_digest)
                        if committed_upload is not None:
                            _remove_if_exists(staged_path)
                            staged_path = None
                            return _stored_upload_replay_response(
                                db,
                                committed_upload,
                                du_lieu_mo_ta_dicom=dicom_metadata,
                                ten_tep_tho=file.filename,
                            )
                    if replacement_upload and exc.status_code == 423:
                        raise HTTPException(
                            status_code=409,
                            detail="An image replacement requires an active case lease.",
                        ) from exc
                    raise
            study = db.query(StudyModel).filter(StudyModel.id == existing_study_id).first()
            if not study:
                raise HTTPException(status_code=404, detail="Mã ca khám không tồn tại hoặc đã bị xóa.")
            require_case_edit_access(db, current_user, study)
            if first_pending_upload and not requires_lease:
                has_images = db.query(ImageModel.id).filter(ImageModel.study_id == study.id).first() is not None
                if (
                    (study.report_status or "").upper() != "PENDING"
                    or study.review_revision != initial_assignment_revision
                    or has_images
                    or co_quyen_giu_ca_benh_dang_hoat_dong(db, study.id)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="The case changed before the first image was committed; refresh it before uploading.",
                    )
            if replacement_upload:
                replacement_source = (
                    db.query(ImageModel)
                    .filter(ImageModel.id == replaces_image_id, ImageModel.study_id == study.id)
                    .first()
                )
                if replacement_source is None or replacement_source.quality_status != "NEEDS_REUPLOAD":
                    raise HTTPException(
                        status_code=409,
                        detail="The selected image is not awaiting replacement in this case.",
                    )
                if replacement_source.laterality and replacement_source.laterality != laterality:
                    raise HTTPException(status_code=422, detail="Bên ảnh thay thế phải khớp với bên của ảnh cần tải lại.")

        _enforce_case_image_limit(db, study, replaces_image_id)
        if study_id:
            target_study_id = study.id if study else None
        else:
            study = _create_study_for_upload(db, current_user, anonymized_pid, patient_age)
            target_study_id = study.id

        ban_ghi_anh = ImageModel(
            id=ma_anh,
            study_id=target_study_id,
            filename=save_filename,
            laterality=laterality,
            raw_path=duong_dan_tep,
            source_content_sha256=source_content_sha256,
            upload_idempotency_key_digest=upload_key_digest,
            upload_idempotency_request_digest=upload_request_digest,
            quality_status="PENDING_REVIEW",
            replaces_image_id=replaces_image_id,
            width=w,
            height=h,
            pixel_spacing_mm=pixel_spacing_mm if pixel_spacing_mm is not None else calibrated_spacing,
            calibration_source=("MANUAL" if pixel_spacing_mm is not None else auto_cal_source),
        )
        db.add(ban_ghi_anh)
        study.visit_updated_at = datetime.now(UTC)

        # Log Clinical Audit Trail
        audit_log = AuditLogModel(
            entity_name="image",
            entity_id=ma_anh,
            action_type="UPLOAD_IMAGE",
            actor_id=current_user.id,
            details={
                "dimensions": [w, h],
                "size_kb": round(len(contents) / 1024, 1),
                "study_id": target_study_id,
                "laterality": laterality,
                "laterality_confirmed": laterality is not None,
            },
        )
        db.add(audit_log)
        if study is not None:
            # The upload already advances the revision once; the status change shares that revision.
            _start_exam_on_persisted_image(db, study, current_user, bump_revision=False)

        autofill_meta = extract_file_metadata(staged_path, file.filename)
        autofill_calib = get_automatic_calibration(staged_path, img_np)

        db.flush()
        response_payload = {
            "exam_status": study.exam_status,
            "image_id": ma_anh,
            "study_id": target_study_id,
            "visit_no": study.visit_no if study is not None else None,
            "laterality": laterality,
            "filename": save_filename,
            "dimensions": [w, h],
            "size_kb": round(len(contents) / 1024, 1),
            "dicom_metadata": dicom_metadata,
            "autofill_metadata": autofill_meta,
            "calibration": autofill_calib,
            "quality_status": ban_ghi_anh.quality_status,
            "quality_reason": ban_ghi_anh.quality_reason,
            "replaces_image_id": ban_ghi_anh.replaces_image_id,
            "review_revision": (study.review_revision or 0) if study is not None else None,
            "message": "Upload và kiểm tra file thành công.",
            "idempotent_replay": False,
        }

        try:
            if staged_path is None:
                raise RuntimeError("Upload staging file was not created.")
            os.replace(staged_path, duong_dan_tep)
            staged_path = None
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if upload_key_digest is not None:
                committed_upload = _find_upload_replay(db, upload_key_digest, upload_request_digest)
                if committed_upload is not None:
                    _remove_if_exists(duong_dan_tep)
                    return _stored_upload_replay_response(
                        db,
                        committed_upload,
                        du_lieu_mo_ta_dicom=dicom_metadata,
                        ten_tep_tho=file.filename,
                    )
            _map_upload_integrity_error(exc)
            raise
    except VisitNumberCapacityExceeded as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Đã hết dải Visit No 6 chữ số. Cần quản trị viên xử lý trước khi tạo lượt mới.",
        ) from exc
    except Exception:
        verified_payload = _reconcile_failed_upload(
            db, ma_anh, duong_dan_tep, source_content_sha256, staged_path, response_payload
        )
        if verified_payload is not None:
            return verified_payload
        raise

    response_payload["exam_status"] = study.exam_status
    return response_payload


@router.post("/api/intake/cases")
async def create_case_with_images(
    case: str = Form(max_length=8000),
    lateralities: list[Literal["L", "R"]] = Form(),
    files: list[UploadFile] = File(),
    laterality_confirmations: list[str] = Form(),
    study_id: str | None = Form(None, max_length=36),
    expected_revision: int | None = Form(None, ge=0),
    start_exam: bool = Form(False),
    idempotency_key: UUID = Header(alias="Idempotency-Key"),
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """Commit the initial image batch, optionally using an already confirmed encounter."""
    from backend.app.routers.cases import _phan_hoi_tao_ca_benh, create_study

    try:
        request = CreateCaseRequest.model_validate_json(case)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Thông tin tiếp nhận ca không hợp lệ.") from exc
    if not files or len(files) != len(lateralities) or len(files) > 2:
        raise HTTPException(status_code=422, detail="Khai báo bên cho từng ảnh. Mỗi ca khám được tải tối đa 2 ảnh.")
    if len(laterality_confirmations) != len(files):
        raise HTTPException(status_code=422, detail="Bác sĩ cần xác nhận bên cho từng ảnh.")
    expected_sides = {"BOTH": {"L", "R"}, "LEFT": {"L"}, "RIGHT": {"R"}}.get(request.active_ovary_side)
    if set(lateralities) != expected_sides or (
        len(expected_sides) == 1 and request.contralateral_status not in {"NOT_VISUALIZED", "SURGICALLY_ABSENT"}
    ):
        raise HTTPException(status_code=422, detail="Ảnh cần khớp với thông tin khai báo hai bên của ca.")

    if study_id is not None:
        target = db.get(StudyModel, study_id)
        yeu_cau_truy_cap_doc_ca_benh(db, current_user, target)
        if request.facility_id and request.facility_id != target.facility_id:
            raise HTTPException(status_code=403, detail="Không thể lưu ảnh vào ca khám ngoài cơ sở của bạn.")
        if expected_revision is None:
            raise HTTPException(status_code=422, detail="Thiếu phiên bản ca khám.")
    target_study_id = study_id or str(uuid.uuid4())
    staged_images: list[tuple[str, ImageModel]] = []
    staged_paths: list[str] = []
    fingerprints: list[tuple[str, str, str]] = []
    digests: set[str] = set()
    published: list[str] = []
    commit_started = False
    first_image_id = None
    result = None
    bind = db.get_bind()
    try:
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        for file, side, confirmation in zip(files, lateralities, laterality_confirmations, strict=True):
            extension = os.path.splitext(file.filename or "")[1].lower()
            if extension not in {".png", ".jpg", ".jpeg", ".dcm"}:
                raise HTTPException(status_code=400, detail="Chỉ hỗ trợ ảnh PNG, JPG, JPEG và DICOM.")
            contents = await _read_upload_contents(file)
            digest = hashlib.sha256(contents).hexdigest()
            if confirmation != f"{side}:{digest}":
                raise HTTPException(status_code=422, detail="Ảnh hoặc bên đã thay đổi. Hãy đối chiếu và xác nhận lại.")
            if SYNTHETIC_DEMO_MODE and digest not in SYNTHETIC_DEMO_ALLOWED_UPLOAD_SHA256:
                raise HTTPException(status_code=422, detail="Chế độ demo chỉ chấp nhận ảnh tổng hợp đã cấu hình.")
            if digest in digests:
                raise HTTPException(status_code=409, detail=_DUPLICATE_IMAGE_DETAIL)
            digests.add(digest)
            fingerprints.append((side, extension, digest))
            image_id = str(uuid.uuid4())
            if extension == ".dcm":
                contents, _, _ = await _sanitize_dicom_upload(contents, target_study_id, side, image_id)
            else:
                await run_in_threadpool(_preflight_raster_dimensions, contents)
            with tempfile.NamedTemporaryFile(
                prefix=".upload-", suffix=extension, dir=UPLOAD_DIR, delete=False
            ) as staged_file:
                staged_paths.append(staged_file.name)
                staged_file.write(contents)
            staged = await _validate_staged_upload(staged_paths[-1])
            height, width = staged.pixels.shape[:2]
            filename = image_id + extension
            staged_images.append(
                (
                    staged.path,
                    ImageModel(
                        id=image_id,
                        study_id=target_study_id,
                        filename=filename,
                        laterality=side,
                        raw_path=os.path.join(UPLOAD_DIR, filename),
                        source_content_sha256=digest,
                        quality_status="PENDING_REVIEW",
                        width=width,
                        height=height,
                        pixel_spacing_mm=staged.spacing,
                        calibration_source=staged.calibration_source,
                    ),
                )
            )

        if study_id is None:
            result = create_study(
                request, idempotency_key, current_user, db, initial_intake=(target_study_id, fingerprints),
                start_with_images=start_exam,
            )
            replayed = result["study_id"] != target_study_id
            study = db.get(StudyModel, result["study_id"])
        else:
            khoa_ca_benh_de_ghi(db, study_id)
            study = db.get(StudyModel, study_id, populate_existing=True)
            yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)
            key_digest, request_digest = upload_idempotency_digests(
                idempotency_key,
                current_user.id,
                {
                    "initial_intake_study": study_id,
                    "case": request.model_dump(mode="json"),
                    "images": fingerprints,
                    "expected_revision": expected_revision,
                    **({"start_with_images": True} if start_exam else {}),
                },
            )
            replayed = _find_upload_replay(db, key_digest, request_digest) is not None
            if not replayed:
                require_case_edit_access(db, current_user, study)
                if request.patient_directory_id != study.patient_id or request.patient_id is not None:
                    raise HTTPException(status_code=422, detail="Hồ sơ bệnh nhân không khớp với ca khám.")
                if (
                    study.report_status != "PENDING"
                    or (study.review_revision or 0) != expected_revision
                    or db.query(ImageModel.id).filter(ImageModel.study_id == study_id).first()
                ):
                    raise HTTPException(status_code=409, detail="Ca khám đã thay đổi. Mở lại ca để tiếp tục.")
                if co_quyen_giu_ca_benh_dang_hoat_dong(db, study_id):
                    raise HTTPException(status_code=423, detail="Ca khám đang được chỉnh sửa ở phiên khác.")
                study.study_date = request.study_date
                study.patient_age = request.patient_age
                study.menopausal_status = request.menopausal_status
                study.ovary_side = request.active_ovary_side
                study.contralateral_status = request.contralateral_status
                if request.probe_type is not None:
                    study.probe_type = request.probe_type
                if request.clinical_notes is not None:
                    study.clinical_indication = request.clinical_notes
                study.review_revision = expected_revision + 1
                study.visit_updated_at = datetime.now(UTC)
                first_image = staged_images[0][1]
                first_image.upload_idempotency_key_digest = key_digest
                first_image.upload_idempotency_request_digest = request_digest
            result = _phan_hoi_tao_ca_benh(study, replayed=replayed)
        if replayed:
            saved_images = {
                image.source_content_sha256: image
                for image in db.query(ImageModel).filter(
                    ImageModel.study_id == result["study_id"], ImageModel.source_content_sha256.in_(digests)
                )
            }
            if saved_images.keys() != digests or not all(os.path.isfile(row.raw_path) for row in saved_images.values()):
                raise HTTPException(status_code=503, detail="Cần đối soát tệp ảnh đã ghi nhận trước khi tiếp tục.")
            return {
                **result,
                "images": [_initial_image_response(saved_images[digest]) for _, _, digest in fingerprints],
            }

        if study.exam_status != ExamStatus.IN_PROGRESS:
            # An explicit start request keeps its original rule: only the assignee may start the exam.
            if start_exam and study.exam_status == ExamStatus.WAITING and study.assignee_id != current_user.id:
                raise HTTPException(status_code=403, detail="Chỉ bác sĩ được phân công ca mới có thể bắt đầu khám.")
            _start_exam_on_persisted_image(db, study, current_user, bump_revision=study_id is None)
            result = _phan_hoi_tao_ca_benh(study)

        for path, image in staged_images:
            db.add(image)
            db.add(
                AuditLogModel(
                    entity_name="image",
                    entity_id=image.id,
                    action_type="UPLOAD_IMAGE",
                    actor_id=current_user.id,
                    details={
                        "dimensions": [image.width, image.height],
                        "size_kb": round(os.path.getsize(path) / 1024, 1),
                        "study_id": target_study_id,
                        "laterality": image.laterality,
                        "laterality_confirmed": True,
                    },
                )
            )
        db.flush()
        result["exam_status"] = study.exam_status
        result["images"] = [_initial_image_response(image) for _, image in staged_images]
        for path, image in staged_images:
            os.replace(path, image.raw_path)
            published.append(image.raw_path)
        first_image_id = staged_images[0][1].id
        commit_started = True
        db.commit()
        return result
    except BaseException as exc:
        try:
            db.close()
        except Exception:
            logger.critical("Could not close the intake transaction before reconciling its outcome.")
        if commit_started:
            # A failed commit call can mean the response was lost after durable commit.
            # Keep published files if durability is uncertain.
            try:
                with Session(bind=bind) as verification:
                    committed = verification.get(ImageModel, first_image_id) is not None
            except Exception:
                logger.critical("Intake commit outcome is unknown. Published files were retained for reconciliation.")
                raise exc
            if committed:
                if isinstance(exc, Exception):
                    return result
                raise
        _cleanup_intake_files(bind, published)
        raise
    finally:
        _cleanup_intake_files(bind, staged_paths)


def _cleanup_intake_files(bind, paths: list[str]) -> None:
    failed = []
    for path in paths:
        try:
            _remove_if_exists(path)
        except OSError:
            failed.append(path)
    if failed:
        _enqueue_failed_upload_cleanup(bind, failed)


def _initial_image_response(image: ImageModel) -> dict:
    return {
        "image_id": image.id,
        "study_id": image.study_id,
        "laterality": image.laterality,
        "dimensions": [image.width, image.height],
        "quality_status": image.quality_status,
        "pixel_spacing_mm": image.pixel_spacing_mm,
        "calibration_source": image.calibration_source,
    }


@router.post("/api/intake/extract-metadata", dependencies=[Depends(require_clinical)])
async def extract_intake_metadata(file: UploadFile = File(...), validate_quality: bool = False, include_preview: bool = False):
    """
    Extracts intake metadata, laterality, and calibration preview from an ultrasound file
    before committing to a study.
    """
    contents = await file.read(BYTE_TAI_LEN_TOI_DA + 1)
    if len(contents) > BYTE_TAI_LEN_TOI_DA:
        raise HTTPException(status_code=413, detail="File quá lớn (> 20MB).")
    if len(contents) < 64:
        raise HTTPException(status_code=400, detail="File rỗng hoặc quá nhỏ (< 64 bytes).")
    if SYNTHETIC_DEMO_MODE and hashlib.sha256(contents).hexdigest() not in SYNTHETIC_DEMO_ALLOWED_UPLOAD_SHA256:
        raise HTTPException(
            status_code=422,
            detail="Chế độ demo chỉ chấp nhận fixture tổng hợp đã được cấu hình.",
        )

    filename = file.filename or "unknown.png"
    ext = os.path.splitext(filename)[1].lower()
    if ext not in [".png", ".jpg", ".jpeg", ".dcm"]:
        raise HTTPException(
            status_code=400, detail="Định dạng file không hợp lệ. Vui lòng chọn PNG, JPG, JPEG hoặc DICOM (.dcm)."
        )

    if ext == ".dcm":
        try:
            import pydicom

            dicom_header = await run_in_threadpool(pydicom.dcmread, BytesIO(contents), stop_before_pixels=True)
        except Exception:
            dicom_header = None
        if dicom_header is not None:
            _preflight_dicom_dimensions(dicom_header)
    else:
        await run_in_threadpool(_preflight_raster_dimensions, contents)

    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
        tmp.write(contents)
        tmp_path = tmp.name

    try:
        meta = await run_in_threadpool(extract_file_metadata, tmp_path, filename)
        decoded = await run_in_threadpool(decode_ultrasound_image, tmp_path)
        if decoded is None:
            raise HTTPException(status_code=400, detail="Không thể đọc nội dung file ảnh y tế.")
        if validate_quality:
            quality = await run_in_threadpool(preprocessor.validate_ultrasound_suitability, decoded)
            if not quality.get("is_acceptable", quality.get("is_suitable", False)):
                raise HTTPException(
                    status_code=422,
                    detail=quality.get("error_message") or "Ảnh không phù hợp để phân tích siêu âm. Hãy chọn ảnh khác.",
                )
        calib = await run_in_threadpool(get_automatic_calibration, tmp_path, decoded)
        preview = {}
        if include_preview and ext == ".dcm":
            def encode_preview():
                height, width = decoded.shape[:2]
                scale = min(1, 320 / max(width, height))
                pixels = cv2.resize(decoded, (max(1, round(width * scale)), max(1, round(height * scale))),
                                    interpolation=cv2.INTER_AREA)
                ok, encoded = cv2.imencode(".png", pixels)
                if not ok:
                    raise HTTPException(status_code=422, detail="Không thể tạo ảnh xem trước DICOM.")
                return base64.b64encode(encoded).decode("ascii")
            preview["preview_png"] = await run_in_threadpool(encode_preview)
        return {
            "filename": filename,
            "metadata": meta,
            "calibration": calib,
            **preview,
        }
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


@router.get("/api/images/{image_id}/viewer-source")
def get_viewer_source(
    image_id: str,
    enable_caliper_removal: bool = False,
    denoise_method: Literal["none", "lee", "srad", "median"] = "none",
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_case_reader),
):
    """Return the same preprocessed pixels used for inference when reopening a case."""
    ban_ghi_anh = db.query(ImageModel).filter(ImageModel.id == image_id).first()
    if not ban_ghi_anh:
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh của ca khám.")
    study = db.query(StudyModel).filter(StudyModel.id == ban_ghi_anh.study_id).first() if ban_ghi_anh.study_id else None
    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)
    if not os.path.isfile(ban_ghi_anh.raw_path):
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp ảnh gốc trên máy chủ.")
    decoded = decode_ultrasound_image(ban_ghi_anh.raw_path, grayscale=True)
    if decoded is None:
        raise HTTPException(status_code=422, detail="Không thể giải mã ảnh của ca khám.")
    try:
        _, padded_gray, transform_params, iqa_report = preprocessor.preprocess_for_inference(
            decoded,
            enable_caliper_removal=enable_caliper_removal,
            denoise_method=denoise_method,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    encoded, buffer = cv2.imencode(".png", padded_gray)
    if not encoded:
        raise HTTPException(status_code=500, detail="Không thể tạo ảnh cho viewer.")
    record_clinical_access(
        db,
        current_user,
        loai_hanh_dong="CLINICAL_IMAGE_READ",
        ten_thuc_the="image",
        ma_thuc_the=ban_ghi_anh.id,
        ma_ca_chup=ban_ghi_anh.study_id,
    )
    return {
        "image_id": image_id,
        "original_image_base64": f"data:image/png;base64,{base64.b64encode(buffer).decode('ascii')}",
        "caliper_removed": bool(enable_caliper_removal),
        "denoise_method": str(denoise_method),
        "denoise_enl": transform_params.get("denoise_enl") or iqa_report.get("denoise_enl"),
        "denoise_epi": transform_params.get("denoise_epi") or iqa_report.get("denoise_epi"),
    }


def _selected_source_mask(
    image_id: str,
    kind: Literal["ai", "reviewed"],
    review_id: str | None,
    prediction_id: str | None,
    db: Session,
    current_user: UserModel,
):
    """Resolve access, immutable saved result and decoded-source mask for exports."""
    if kind == "ai" and review_id is not None:
        raise HTTPException(status_code=422, detail="review_id không thể kết hợp với kind='ai'.")
    if kind == "reviewed" and prediction_id is not None:
        raise HTTPException(status_code=422, detail="prediction_id không thể kết hợp với kind='reviewed'.")

    ban_ghi_anh = db.query(ImageModel).filter(ImageModel.id == image_id).first()
    if not ban_ghi_anh or not os.path.isfile(ban_ghi_anh.raw_path):
        raise HTTPException(status_code=404, detail="Source image unavailable.")

    study = db.query(StudyModel).filter(StudyModel.id == ban_ghi_anh.study_id).first() if ban_ghi_anh.study_id else None
    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)

    if kind == "reviewed":
        if review_id is not None:
            result = db.query(ReviewModel).filter(ReviewModel.id == review_id).first()
            if not result or result.image_id != image_id:
                raise HTTPException(status_code=404, detail="Requested review mask unavailable.")
        else:
            result = (
                db.query(ReviewModel)
                .filter(ReviewModel.image_id == image_id)
                .order_by(ReviewModel.created_at.desc(), ReviewModel.id.desc())
                .first()
            )
        rle = result.verified_mask_rle if result else None
    else:
        if prediction_id is not None:
            result = db.query(PredictionModel).filter(PredictionModel.id == prediction_id).first()
            if not result or result.image_id != image_id:
                raise HTTPException(status_code=404, detail="Requested prediction mask unavailable.")
        else:
            result = (
                db.query(PredictionModel)
                .filter(PredictionModel.image_id == image_id)
                .order_by(PredictionModel.created_at.desc(), PredictionModel.id.desc())
                .first()
            )
        rle = result.raw_mask_rle if result else None
    if rle is None:
        raise HTTPException(status_code=404, detail="Requested mask unavailable.")
    decoded = decode_ultrasound_image(ban_ghi_anh.raw_path, grayscale=True)
    if decoded is None:
        raise HTTPException(status_code=422, detail="Source image cannot be decoded.")
    _, transform = preprocessor.letterbox_resize(decoded)
    try:
        mat_na_mo_hinh = InferenceEngine.rle_to_mask(rle)
        mat_na_nguon = preprocessor.inverse_letterbox_mask(mat_na_mo_hinh, transform)
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="Stored mask is invalid.") from exc
    return ban_ghi_anh, result, decoded, mat_na_nguon


@router.get("/api/images/{image_id}/follicles.zip")
def export_source_follicle_bundle(
    image_id: str,
    kind: Literal["ai", "reviewed"] = "reviewed",
    review_id: str | None = None,
    prediction_id: str | None = None,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """Download source-coordinate masks and measurements, without source image pixels.

    The bundle excludes source-image overlays and does not confirm clinical truth.
    """
    from backend.services.follicle_artifacts import build_follicle_artifacts

    image, result, decoded, semantic = _selected_source_mask(
        image_id,
        kind,
        review_id,
        prediction_id,
        db,
        current_user,
    )
    calibration = lay_hieu_chuan_anh(image)
    try:
        files, analysis = build_follicle_artifacts(
            decoded,
            semantic,
            kind,
            pixel_spacing_mm=calibration["pixel_spacing_mm"],
        )
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=422, detail="Follicle bundle could not be generated.") from exc
    # The existing research gate prohibits downloadable source/overlay imagery.
    files = {name: files[name] for name in (f"{kind}_mask.png", f"{kind}_instance.png")}
    analysis.get("files", {}).pop("overlay", None)
    analysis.get("sha256", {}).pop("overlay", None)
    analysis.update(
        {
            "selected_result": {"kind": kind, "id": result.id, "image_id": image.id},
            "calibration": calibration,
            "purpose": "RESEARCH_MASK_QC",
            "clinical_follicle_count": None,
            "overlay_included": False,
            "source_image_included": False,
            "overlay_exclusion_reason": "MASK_BUNDLE_EXCLUDES_SOURCE_IMAGE",
        }
    )
    files[f"{kind}_items.json"] = (json.dumps(analysis, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    archive_bytes = BytesIO()
    with ZipFile(archive_bytes, "w", compression=ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    record_clinical_access(
        db,
        current_user,
        loai_hanh_dong="CLINICAL_FOLLICLE_BUNDLE_READ",
        ten_thuc_the="image",
        ma_thuc_the=image.id,
        ma_ca_chup=image.study_id,
        route_template="/api/images/{image_id}/follicles.zip",
    )
    return Response(
        content=archive_bytes.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename={kind}_follicles.zip",
            "Cache-Control": "no-store",
            "X-Mask-Coordinate-Space": "decoded-source-image",
        },
    )


def tai_nguon_da_giai_ma(image_record):
    if image_record is None or not os.path.isfile(image_record.raw_path):
        raise HTTPException(status_code=404, detail="Source image unavailable.")
    try:
        decoded = decode_ultrasound_image(image_record.raw_path)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Source image cannot be decoded.") from exc
    if decoded is None:
        raise HTTPException(status_code=422, detail="Source image cannot be decoded.")
    return decoded


def export_decoded_source(
    image_id: str,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_case_reader),
):
    """Compatibility entry point; the cases router owns source-image access."""
    from backend.app.routers.cases import get_image_source_png

    return get_image_source_png(image_id, current_user=current_user, db=db)


@router.post("/api/images/{image_id}/measurements")
def source_mask_measurements(
    image_id: str,
    req: MaskMeasurementsRequest,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """Measure the supplied editable mask in actual source pixels; do not persist it."""
    ban_ghi = db.query(ImageModel).filter(ImageModel.id == image_id).first()
    if not ban_ghi:
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh.")
    study = db.query(StudyModel).filter(StudyModel.id == ban_ghi.study_id).first() if ban_ghi.study_id else None
    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)
    decoded = tai_nguon_da_giai_ma(ban_ghi)
    return measure_source_mask(
        decoded,
        req.rle_mask,
        preprocessor,
        model_registry.lay_bo_chuyen_doi_chinh().engine,
        lay_hieu_chuan_anh(ban_ghi),
    )


@router.post(
    "/api/validate-image",
    response_model=ImageQualityLifecycleResult,
    response_model_exclude_none=True,
)
def validate_image_quality(
    image_id: str,
    quality_status: Literal["PENDING_REVIEW", "ACCEPTED", "NEEDS_REUPLOAD", "REJECTED"] | None = Query(None),
    quality_reason: str | None = Query(None, max_length=240),
    expected_revision: int | None = Query(None, ge=0),
    lease_token: str | None = Header(None, alias="X-Case-Lease-Token"),
    page_instance_id: str | None = Header(None, alias="X-Case-Page-Instance-Id"),
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """
    Performs pre-inference Image Quality Assessment (IQA) & Modality Validation.
    Verifies ultrasound format, resolution, blur, saturation, and exposure.
    """
    quality_reason = quality_reason.strip() if quality_reason else None
    if quality_status is None and (quality_reason is not None or expected_revision is not None):
        raise HTTPException(status_code=422, detail="Quality state and expected revision must be supplied together.")
    if quality_status is not None and expected_revision is None:
        raise HTTPException(status_code=422, detail="An expected case revision is required for a quality update.")
    if quality_status == "NEEDS_REUPLOAD" and not quality_reason:
        raise HTTPException(status_code=422, detail="A reason is required when an image needs re-upload.")

    img_record = db.query(ImageModel).filter(ImageModel.id == image_id).first()
    if not img_record:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản ghi ảnh y tế trên hệ thống.")
    if not img_record.study_id:
        raise HTTPException(status_code=409, detail="Ảnh chưa thuộc một ca khám có thể chỉnh sửa.")
    study = db.query(StudyModel).filter(StudyModel.id == img_record.study_id).first()
    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)
    yeu_cau_quyen_giu_ca_benh_dang_hoat_dong(
        db,
        img_record.study_id,
        current_user,
        lease_token,
        page_instance_id,
        allow_reviewed=quality_status is None,
        expected_revision=expected_revision,
        advance_revision=quality_status is not None,
    )
    duong_dan_tep = img_record.raw_path

    if not os.path.exists(duong_dan_tep):
        raise HTTPException(status_code=404, detail="File ảnh không tồn tại trên hệ thống lưu trữ.")

    img_np = decode_ultrasound_image(duong_dan_tep)
    if img_np is None:
        raise HTTPException(status_code=400, detail="File ảnh bị lỗi không thể giải mã.")

    validation = preprocessor.validate_ultrasound_suitability(img_np)

    # Record IQA Validation in Audit Logs
    audit_log = AuditLogModel(
        entity_name="image",
        entity_id=image_id,
        action_type="VALIDATE_IQA",
        actor_id=current_user.id,
        details={
            "is_acceptable": validation["is_suitable"],
            "iqa_score": validation["iqa_score"],
            "laplacian_variance": validation.get("laplacian_variance"),
            "contrast_std": validation.get("contrast_std"),
        },
    )
    db.add(audit_log)
    if quality_status is not None:
        img_record.quality_status = quality_status
        img_record.quality_reason = quality_reason if quality_status == "NEEDS_REUPLOAD" else None
        db.add(
            AuditLogModel(
                entity_name="image",
                entity_id=image_id,
                action_type="IMAGE_QUALITY_UPDATED",
                actor_id=current_user.id,
                details={
                    "study_id": img_record.study_id,
                    "quality_status": quality_status,
                    "review_revision": expected_revision + 1,
                },
            )
        )
    db.commit()

    response_data = {
        "is_acceptable": validation["is_suitable"],
        "warning_override_required": _has_iqa_warning(validation) and _iqa_warning_override(db, img_record) is None,
        "status_text": "Ảnh đủ điều kiện phân tích" if validation["is_suitable"] else "Ảnh không phù hợp để phân tích",
        "iqa_score": validation["iqa_score"],
        "details": validation["checklist"],
        "message": validation["error_message"],
    }
    if quality_status is not None:
        response_data.update(
            {
                "image_id": image_id,
                "study_id": img_record.study_id,
                "quality_status": img_record.quality_status,
                "quality_reason": img_record.quality_reason,
                "review_revision": expected_revision + 1,
            }
        )
        return response_data
    return response_data


@router.post("/api/images/{image_id}/iqa-override")
def override_iqa_warning(
    image_id: str,
    payload: ImageQualityOverrideRequest,
    expected_revision: int = Header(alias="X-Case-Expected-Revision", ge=0),
    lease_token: str | None = Header(None, alias="X-Case-Lease-Token"),
    page_instance_id: str | None = Header(None, alias="X-Case-Page-Instance-Id"),
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    image = db.get(ImageModel, image_id)
    study = db.get(StudyModel, image.study_id) if image and image.study_id else None
    if not image or not study:
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh thuộc ca khám.")
    yeu_cau_quyen_giu_ca_benh_dang_hoat_dong(db, study.id, current_user, lease_token, page_instance_id)
    db.refresh(image)
    if image.quality_status in {"REJECTED", "NEEDS_REUPLOAD"}:
        raise HTTPException(status_code=409, detail="Ảnh đã bị loại hoặc cần được tải lại.")
    existing = _iqa_warning_override(db, image)
    if existing:
        details = existing.details if isinstance(existing.details, dict) else {}
        if (
            existing.actor_id == current_user.id
            and details.get("reason") == payload.reason
            and details.get("review_revision") == study.review_revision
            and expected_revision in {study.review_revision - 1, study.review_revision}
        ):
            return {"image_id": image.id, "review_revision": details["review_revision"]}
        raise HTTPException(status_code=409, detail="Cảnh báo chất lượng của ảnh này đã được xác nhận.")
    if study.review_revision != expected_revision:
        raise HTTPException(status_code=409, detail="Dữ liệu ca đã thay đổi. Vui lòng tải lại.")
    decoded = decode_ultrasound_image(image.raw_path)
    if decoded is None or not _has_iqa_warning(preprocessor.validate_ultrasound_suitability(decoded)):
        raise HTTPException(
            status_code=422, detail="Chỉ có thể xác nhận cảnh báo khi ảnh đạt yêu cầu kỹ thuật tối thiểu."
        )
    new_revision = expected_revision + 1
    study.review_revision = new_revision
    db.add(
        AuditLogModel(
            entity_name="image",
            entity_id=image.id,
            action_type="IMAGE_IQA_WARNING_OVERRIDE",
            actor_id=current_user.id,
            details={"study_id": study.id, "reason": payload.reason, "review_revision": new_revision},
        )
    )
    db.commit()
    return {"image_id": image_id, "review_revision": new_revision}


def _adapter_available_for_serving(adapter) -> bool:
    return (
        getattr(adapter, "is_loaded", False)
        and getattr(adapter, "CHE_DO_BO_CHUYEN_DOI", None) != "FALLBACK_TO_PRIMARY_MODEL"
        and not getattr(adapter, "research_only", False)
    )


@router.post("/api/predict/{image_id}", response_model=PredictionResponse)
def run_ai_prediction(
    image_id: str,
    pixel_spacing_mm: float | None = None,
    generate_overlay: bool = False,
    include_overlay: bool | None = None,
    include_original_image: bool = True,
    enable_caliper_removal: bool = False,
    denoise_method: Literal["none", "lee", "srad", "median"] = "none",
    model_key: str | None = None,
    use_gradient_watershed: bool = True,
    expected_revision: int | None = Header(None, ge=0, alias="X-Case-Expected-Revision"),
    lease_token: str | None = Header(None, alias="X-Case-Lease-Token"),
    page_instance_id: str | None = Header(None, alias="X-Case-Page-Instance-Id"),
    idempotency_key: UUID | None = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """
    Executes end-to-end preprocessing and manifest-selected model inference via SoDangKyMoHinh,
    uncertainty estimation, and automated caliper measurement.
    Rejects unsuitable images with HTTP 422.
    """
    should_generate_overlay = generate_overlay if include_overlay is None else include_overlay
    img_record = db.query(ImageModel).filter(ImageModel.id == image_id).first()
    if not img_record:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản ghi ảnh y tế trên hệ thống.")
    study = db.query(StudyModel).filter(StudyModel.id == img_record.study_id).first() if img_record.study_id else None
    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)
    duong_dan_tep = img_record.raw_path
    filename = img_record.filename
    study_id = img_record.study_id

    if study_id:
        study_status = db.query(StudyModel.report_status).filter(StudyModel.id == study_id).scalar()
        if (study_status or "").upper() in _DANH_SACH_TRANG_THAI_CUOI_CUNG:
            raise HTTPException(
                status_code=409,
                detail="Ca khám đã hoàn tất rà soát hoặc đã khóa, không thể chạy lại dự đoán AI.",
            )

    if not image_id.startswith("sample_"):
        if not study_id:
            raise HTTPException(status_code=409, detail="Ảnh chưa thuộc một ca khám có thể chỉnh sửa.")
        yeu_cau_quyen_giu_ca_benh_dang_hoat_dong(
            db,
            study_id,
            current_user,
            lease_token,
            page_instance_id,
            allow_reviewed=True,
        )
        if expected_revision is None:
            db.rollback()
            raise HTTPException(status_code=422, detail="An expected review revision is required.")

    kiem_tra_hop_le_khoang_cach_diem_anh(pixel_spacing_mm)
    stored_calibration = lay_hieu_chuan_anh(img_record)
    pixel_spacing = pixel_spacing_mm if pixel_spacing_mm is not None else stored_calibration["pixel_spacing_mm"]
    nguon_hieu_chuan = "MANUAL" if pixel_spacing_mm is not None else stored_calibration["calibration_source"]
    # Validate explicit selection before replay: a cached primary prediction must
    # never masquerade as a response to an unavailable research model request.
    if model_key is not None:
        selected_adapter = model_registry.get_adapter(model_key)
        if selected_adapter is None:
            raise HTTPException(status_code=422, detail="Mã mô hình không tồn tại.")
        if not _adapter_available_for_serving(selected_adapter):
            raise HTTPException(
                status_code=503, detail="Mô hình được chọn chưa có triển khai và checkpoint độc lập đã xác minh."
            )

    prediction_key_digest = None
    prediction_request_digest = None
    if isinstance(idempotency_key, UUID):
        prediction_key_digest, prediction_request_digest = prediction_idempotency_digests(
            idempotency_key,
            current_user.id,
            {
                "image_id": image_id,
                "source_sha256": img_record.source_content_sha256,
                "pixel_spacing_mm": pixel_spacing,
                "calibration_source": nguon_hieu_chuan,
            },
        )
        previous_prediction = (
            db.query(PredictionModel).filter(PredictionModel.idempotency_key_digest == prediction_key_digest).first()
        )
        if previous_prediction is not None:
            if previous_prediction.idempotency_request_digest != prediction_request_digest:
                raise HTTPException(
                    status_code=409,
                    detail="Khóa thử lại đã được dùng cho một yêu cầu phân tích ảnh khác.",
                )
            if study is not None:
                db.refresh(study)
            return _stored_prediction_replay_response(
                previous_prediction,
                img_record,
                sinh_lop_phu=should_generate_overlay,
                bao_gom_anh_goc=include_original_image,
                ban_sua_doi_ban_xem_xet=study.review_revision or 0 if study else None,
            )

    if not image_id.startswith("sample_"):
        yeu_cau_quyen_giu_ca_benh_dang_hoat_dong(
            db,
            study_id,
            current_user,
            lease_token,
            page_instance_id,
            allow_reviewed=True,
            expected_revision=expected_revision,
        )

    if not model_registry.lay_bo_chuyen_doi_chinh().is_loaded:
        raise HTTPException(
            status_code=503,
            detail="Phân tích AI tạm thời không khả dụng. Mô hình chưa hoàn tất kiểm định hoặc chưa sẵn sàng phục vụ.",
            headers={"X-Model-Unavailability-Reason": model_unavailability_reason() or "CHECKPOINT_UNAVAILABLE"},
        )

    if not os.path.exists(duong_dan_tep):
        raise HTTPException(status_code=404, detail="File ảnh không tồn tại trên ổ đĩa.")

    # Read image with unicode support
    img_np = decode_ultrasound_image(duong_dan_tep, grayscale=True)
    if img_np is None:
        raise HTTPException(status_code=400, detail="Không thể đọc dữ liệu ảnh y tế.")

    # Strict suitability check: reject unsuitable/non-ultrasound images
    if not image_id.startswith("sample_"):
        validation = preprocessor.validate_ultrasound_suitability(img_np)
        if not validation["is_suitable"]:
            raise HTTPException(
                status_code=422, detail=f"Hình ảnh không phù hợp để phân tích: {validation['error_message']}"
            )
        if _has_iqa_warning(validation) and _iqa_warning_override(db, img_record) is None:
            raise HTTPException(status_code=409, detail="Cần xác nhận cảnh báo chất lượng ảnh trước khi phân tích AI.")
        # Persist the lease renewal and release the SQLite writer lock before the
        # multi-model inference below; holding it would block every other case's
        # write past busy_timeout. The write step re-checks lease and revision (CAS).
        db.commit()

    pipeline_start = time.perf_counter()
    start_time = datetime.now()

    # 1. Preprocess & IQA
    try:
        tensor, padded_gray, transform_params, iqa_report = preprocessor.preprocess_for_inference(
            img_np,
            enable_caliper_removal=enable_caliper_removal,
            denoise_method=denoise_method,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    # 2. Screening & Auto-Routing: Pre-screen image with PCOS Classifier
    auto_model_key = model_key
    decoded_ultrasound = decode_ultrasound_image(duong_dan_tep)
    pcos_phan_loai = None
    try:
        from backend.services.pcos_classifier import pcos_classifier

        pcos_phan_loai = pcos_classifier.predict(decoded_ultrasound if decoded_ultrasound is not None else img_np)
        if auto_model_key is None:
            if (
                isinstance(pcos_phan_loai, dict)
                and pcos_phan_loai.get("suggested_label") == "PCOS"
                and float(pcos_phan_loai.get("pcos_probability", 0.0)) >= PCOS_AUTO_ROUTING_THRESHOLD
            ):
                follicle_ad = model_registry.get_adapter("follicle_unet")
                if _adapter_available_for_serving(follicle_ad):
                    auto_model_key = "follicle_unet"
                    logger.info(
                        "Auto-routed to follicle_unet adapter based on PCOS confidence (%.4f >= %.2f) [image_id=%s]",
                        float(pcos_phan_loai.get("pcos_probability", 0.0)),
                        PCOS_AUTO_ROUTING_THRESHOLD,
                        image_id,
                    )
    except Exception:
        logger.exception("PCOS screening prior to inference failed [image_id=%s]", image_id)

    # 3. Coexisting Follicle + Lesion Routing:
    # Do not rely solely on PCOS probability >= 0.90 (catches false-negative PCOS e.g. p=0.13
    # and supports coexisting follicles alongside an ovarian lesion).
    scale = float(transform_params.get("scale", 1.0))
    coexisting_follicles = None
    follicle_co_mask = None
    follicle_ad = model_registry.get_adapter("follicle_unet")
    if (
        model_key is None
        and auto_model_key is None
        and _adapter_available_for_serving(follicle_ad)
        and getattr(follicle_ad, "engine", None) is not None
    ):
        try:
            co_res = follicle_ad.predict(
                tensor,
                padded_gray,
                pixel_spacing_mm=pixel_spacing,
                scale=scale,
                generate_overlay=False,
                use_gradient_watershed=use_gradient_watershed,
            )
            coexisting_follicles = (co_res.get("measurements") or {}).get("follicles")
            follicle_co_mask = co_res.get("binary_mask_np")
        except Exception:
            logger.warning("Coexisting follicle_unet pre-check failed [image_id=%s]", image_id)

    # 4. Run Pure Neural Network Inference via SoDangKyMoHinh
    primary_start = time.perf_counter()
    try:
        inference_result = model_registry.predict(
            tensor,
            padded_gray,
            pixel_spacing_mm=pixel_spacing,
            model_key=auto_model_key,
            scale=scale,
            generate_overlay=should_generate_overlay,
            use_gradient_watershed=use_gradient_watershed,
            follicle_mask=follicle_co_mask,
        )
    except InferenceBusyError:
        raise
    except InvalidModelOutputError:
        logger.exception("AI output rejected [image_id=%s]", image_id)
        raise HTTPException(
            status_code=502,
            detail="Kết quả AI không hợp lệ và đã bị loại bỏ. Dữ liệu ca khám không thay đổi; có thể đo thủ công.",
            headers={"X-Model-Unavailability-Reason": "INVALID_MODEL_OUTPUT"},
        )
    except RuntimeError:
        logger.exception("AI inference runtime failure [image_id=%s]", image_id)
        raise HTTPException(
            status_code=503,
            detail="AI tạm thời không chạy được. Dữ liệu ca khám không thay đổi; thử lại sau hoặc đo thủ công.",
            headers={"X-Model-Unavailability-Reason": "INFERENCE_RUNTIME_FAILURE"},
        )

    primary_ms = (time.perf_counter() - primary_start) * 1000
    routed_follicle_count = ((inference_result.get("measurements") or {}).get("follicles") or {}).get("count")
    if (
        model_key is None
        and auto_model_key == "follicle_unet"
        and isinstance(routed_follicle_count, int)
        and routed_follicle_count == 0
    ):
        try:
            fallback_result = model_registry.predict(
                tensor,
                padded_gray,
                pixel_spacing_mm=pixel_spacing,
                model_key=None,
                scale=scale,
                generate_overlay=should_generate_overlay,
                use_gradient_watershed=use_gradient_watershed,
            )
            logger.info(
                "Auto-routed follicle_unet found 0 follicles; fell back to primary lesion model [image_id=%s]",
                image_id,
            )
            inference_result = fallback_result
            auto_model_key = None
        except (InferenceBusyError, InvalidModelOutputError, RuntimeError):
            logger.warning("Primary lesion fallback after 0-follicle auto-routing failed [image_id=%s]", image_id)

    if isinstance(inference_result.get("measurements"), dict):
        inference_result["measurements"]["calibration_source"] = nguon_hieu_chuan

    inference_duration_ms = int((datetime.now() - start_time).total_seconds() * 1000)

    # Encode original 512x512 gray to base64 if requested
    if include_original_image:
        _, orig_buffer = cv2.imencode(".png", padded_gray)
        orig_b64 = f"data:image/png;base64,{base64.b64encode(orig_buffer).decode('utf-8')}"
    else:
        orig_b64 = None

    clean_transform = {
        "scale": float(transform_params.get("scale", 1.0)),
        "pad_w": int(transform_params.get("pad_w", transform_params.get("pad_x", 0))),
        "pad_h": int(transform_params.get("pad_h", transform_params.get("pad_y", 0))),
        "new_w": int(transform_params.get("new_w", 512)),
        "new_h": int(transform_params.get("new_h", 512)),
        "orig_w": int(img_np.shape[1]),
        "orig_h": int(img_np.shape[0]),
    }

    import json
    from datetime import UTC

    model_sel = getattr(model_registry, "lua_chon_mo_hinh", {}) or {}
    serving_config_bytes = json.dumps(model_sel, sort_keys=True).encode("utf-8")
    serving_config_sha256 = hashlib.sha256(serving_config_bytes).hexdigest()

    primary_ad = model_registry.lay_bo_chuyen_doi_chinh()
    engine_obj = getattr(primary_ad, "engine", None)

    chk_sum = inference_result.get("provenance", {}).get("model_checksum") or getattr(
        engine_obj, "model_checksum", None
    )
    arch_name = inference_result.get("provenance", {}).get("architecture") or getattr(
        primary_ad, "architecture", "Standard U-Net"
    )
    provenance_payload = {
        "checkpoint_sha256": chk_sum,
        "model_checksum": chk_sum,
        "serving_config_sha256": serving_config_sha256,
        "architecture": arch_name,
        "model_name": arch_name,
        "threshold": float(getattr(engine_obj, "threshold", 0.5)),
        "native_shape": [int(img_np.shape[0]), int(img_np.shape[1])],
        "transform": clean_transform,
        "model_version": inference_result.get("provenance", {}).get("model_version", "unspecified"),
        "pixel_spacing_mm": inference_result.get("provenance", {}).get("pixel_spacing_mm"),
        "calibration_source": nguon_hieu_chuan,
        "created_at": datetime.now(UTC).isoformat(),
    }

    # Include source decoding and classification in the end-to-end server timing.
    classification_start = time.perf_counter()
    phan_loai = image_classifier.predict(decoded_ultrasound)
    classification_duration_ms = (time.perf_counter() - classification_start) * 1000.0

    # Shadow anatomical ovary segmentation (candidate-only, never alters primary lesion mask).
    primary_mask_np = inference_result.get("binary_mask_np")
    if primary_mask_np is None and inference_result.get("rle_mask"):
        primary_mask_np = InferenceEngine.rle_to_mask(inference_result["rle_mask"])
    follicle_items = ((inference_result.get("measurements") or {}).get("follicles") or {}).get("items")
    if not follicle_items and isinstance(coexisting_follicles, dict):
        follicle_items = coexisting_follicles.get("items")
    ovary_anatomy = ovary_anatomy_shadow.analyze(
        tensor,
        padded_gray,
        primary_mask=primary_mask_np,
        follicle_items=follicle_items,
        pixel_spacing_mm=pixel_spacing if nguon_hieu_chuan in TRUSTED_CALIBRATION_SOURCES else None,
    )
    non_ovarian_check = non_ovarian_classifier.predict(img_np)
    workbook_check = workbook_multitask_classifier.predict(img_np)

    patient_ctx = {"menopausal_status": img_record.study.menopausal_status if img_record.study else None}
    auto_assessment_payload = generate_auto_assessment(
        phan_loai,
        inference_result["measurements"],
        patient_ctx,
    )
    unified_findings_payload = build_unified_findings(
        iqa_report=iqa_report,
        measurements=inference_result["measurements"],
        ai_diagnosis=phan_loai,
        pcos_raw=pcos_phan_loai,
        ovary_anatomy=ovary_anatomy,
        auto_assessment=auto_assessment_payload,
        routed_model_key=auto_model_key,
        coexisting_follicles=coexisting_follicles,
        non_ovarian_check=non_ovarian_check,
        workbook_check=workbook_check,
    )

    pipeline_duration_ms = (time.perf_counter() - pipeline_start) * 1000.0
    forward_ms = inference_result.get("timings", {}).get("model_forward_ms")
    timings = {
        "model_forward_ms": round(float(forward_ms), 2) if forward_ms is not None else None,
        "server_pipeline_ms": round(float(pipeline_duration_ms), 2),
        "classification_ms": round(float(classification_duration_ms), 2),
    }
    response_extras = {
        "iqa": iqa_report,
        "uncertainty": inference_result.get("uncertainty"),
        "quality_gate": inference_result.get("quality_gate"),
        "timings": timings,
        "acoustic_profile": inference_result.get("acoustic_profile"),
        "cdss_classification": inference_result.get("cdss_classification"),
        "ai_diagnosis": phan_loai,
        "pcos_classification": withhold_pcos_suggestion(pcos_phan_loai),
        "ovary_anatomy": ovary_anatomy,
        "unified_findings": unified_findings_payload,
    }

    ma_du_doan = None
    response_review_revision = None
    # If real DB record, save prediction and update study status
    shadow_source_hash = img_record.source_content_sha256
    if not image_id.startswith("sample_"):
        yeu_cau_quyen_giu_ca_benh_dang_hoat_dong(
            db,
            study_id,
            current_user,
            lease_token,
            page_instance_id,
            allow_reviewed=True,
            expected_revision=expected_revision,
            advance_revision=True,
        )
        assert expected_revision is not None
        response_review_revision = expected_revision + 1
        response_extras["case_review_revision"] = response_review_revision
        if pixel_spacing_mm is not None:
            img_record.pixel_spacing_mm = pixel_spacing_mm
            img_record.calibration_source = "MANUAL"
        ma_du_doan = str(uuid.uuid4())
        pred_record = PredictionModel(
            id=ma_du_doan,
            image_id=image_id,
            model_version=inference_result.get("provenance", {}).get("model_version", "unspecified"),
            inference_time_ms=inference_duration_ms,
            confidence_score=inference_result["confidence_score"],
            iqa_score=iqa_report["iqa_score"],
            raw_mask_rle=inference_result["rle_mask"],
            measurements=inference_result["measurements"],
            provenance_json=provenance_payload,
            idempotency_key_digest=prediction_key_digest,
            idempotency_request_digest=prediction_request_digest,
            response_extras_json=response_extras,
        )
        db.add(pred_record)

        # Update Study status to ANALYZED
        if study_id:
            study = db.query(StudyModel).filter(StudyModel.id == study_id).first()
            if study and study.report_status == "PENDING":
                study.report_status = "ANALYZED"
            if study:
                study.visit_updated_at = datetime.now(UTC)

        # Log AI Prediction in Audit Trail
        audit_log = AuditLogModel(
            entity_name="image",
            entity_id=image_id,
            action_type="RUN_PREDICTION",
            actor_id="system_ai_engine",
            details={
                "model_version": inference_result.get("provenance", {}).get("model_version"),
                "model_checksum": inference_result.get("provenance", {}).get("model_checksum"),
                "confidence_score": inference_result["confidence_score"],
                "quality_gate_passed": inference_result.get("quality_gate", {}).get("passed", False),
                "uncertainty_level": inference_result.get("uncertainty", {}).get("uncertainty_level"),
                "total_lesions": inference_result.get("measurements", {}).get("total_lesions", 0),
                "max_diameter_mm": inference_result.get("measurements", {}).get("max_diameter_mm", 0.0),
                "inference_time_ms": inference_duration_ms,
            },
        )
        db.add(audit_log)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if prediction_key_digest is not None:
                committed_prediction = (
                    db.query(PredictionModel)
                    .filter(PredictionModel.idempotency_key_digest == prediction_key_digest)
                    .first()
                )
                if committed_prediction is not None:
                    if committed_prediction.idempotency_request_digest != prediction_request_digest:
                        raise HTTPException(
                            status_code=409,
                            detail="Khóa thử lại đã được dùng cho một yêu cầu phân tích ảnh khác.",
                        ) from exc
                    committed_study = db.get(StudyModel, study_id) if study_id else None
                    if committed_study is not None:
                        db.refresh(committed_study)
                    return _stored_prediction_replay_response(
                        committed_prediction,
                        img_record,
                        sinh_lop_phu=should_generate_overlay,
                        bao_gom_anh_goc=include_original_image,
                        ban_sua_doi_ban_xem_xet=((committed_study.review_revision or 0) if committed_study else None),
                    )
            raise

        if model_key is None:
            follicle_shadow.submit(shadow_source_hash, tensor, padded_gray, scale, inference_result, primary_ms)

    return {
        "image_id": image_id,
        "prediction_id": ma_du_doan,
        "study_id": study_id,
        "review_revision": response_review_revision,
        "filename": filename,
        "confidence_score": inference_result["confidence_score"],
        "inference_time_ms": inference_duration_ms,
        "iqa": iqa_report,
        "measurements": inference_result["measurements"],
        "acoustic_profile": inference_result.get("acoustic_profile"),
        "cdss_classification": inference_result.get("cdss_classification"),
        "rle_mask": inference_result["rle_mask"],
        "overlay_base64": inference_result.get("overlay_base64") if should_generate_overlay else None,
        "original_image_base64": orig_b64,
        "uncertainty": inference_result.get("uncertainty"),
        "quality_gate": inference_result.get("quality_gate"),
        "provenance": provenance_payload,
        "timings": timings,
        # Image classification comes from its separate hash-verified checkpoint,
        # never from segmentation geometry; it does not establish histology.
        "ai_diagnosis": phan_loai,
        "pcos_classification": withhold_pcos_suggestion(pcos_phan_loai),
        "auto_assessment": auto_assessment_payload,
        "unified_findings": unified_findings_payload,
        "idempotent_replay": False,
    }


@router.post("/api/images/{image_id}/calibrate")
def calibrate_image_spacing(
    image_id: str,
    pixel_spacing_mm: float | None = None,
    distance_mm: float | None = None,
    distance_pixels: float | None = None,
    point1_x: float | None = None,
    point1_y: float | None = None,
    point2_x: float | None = None,
    point2_y: float | None = None,
    known_distance_mm: float | None = None,
    calibration_source: str | None = None,
    calibration_choice: str | None = None,
    expected_revision: int | None = Header(None, ge=0, alias="X-Case-Expected-Revision"),
    lease_token: str | None = Header(None, alias="X-Case-Lease-Token"),
    page_instance_id: str | None = Header(None, alias="X-Case-Page-Instance-Id"),
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """
    Calibrate physical scale (mm/pixel) for an ultrasound image.
    Supports:
    1. Two-point caliper on canvas: (point1_x, point1_y) -> (point2_x, point2_y) with known_distance_mm.
    2. Direct pixel_spacing_mm or depth scale calibration (distance_mm / distance_pixels).
    Updates ImageModel and recomputes prediction measurements if available.
    """
    img_record = db.query(ImageModel).filter(ImageModel.id == image_id).first()
    if not img_record:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản ghi ảnh y tế trên hệ thống.")
    study = db.query(StudyModel).filter(StudyModel.id == img_record.study_id).first() if img_record.study_id else None
    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)

    # A client may only assert clinician-entered scale; DICOM and automatic sources are server-derived.
    if calibration_source not in (None, "MANUAL", "manual_caliper"):
        raise HTTPException(
            status_code=422,
            detail="calibration_source chỉ nhận MANUAL hoặc manual_caliper; nguồn DICOM/tự động do máy chủ xác định.",
        )
    if calibration_choice not in (None, "MANUAL", "DICOM"):
        raise HTTPException(status_code=422, detail="calibration_choice chỉ nhận MANUAL hoặc DICOM.")
    source_tag = calibration_source or "manual_caliper"
    spacing = None
    if point1_x is not None and point1_y is not None and point2_x is not None and point2_y is not None:
        eff_dist_mm = known_distance_mm if known_distance_mm is not None else distance_mm
        if eff_dist_mm is not None and eff_dist_mm > 0:
            from backend.core.calibration import suy_ra_khoang_cach_diem_anh_tu_caliper

            spacing = suy_ra_khoang_cach_diem_anh_tu_caliper((point1_x, point1_y), (point2_x, point2_y), eff_dist_mm)
            source_tag = "manual_caliper"
    if spacing is None and pixel_spacing_mm is not None:
        spacing = kiem_tra_hop_le_khoang_cach_diem_anh(pixel_spacing_mm)
    elif spacing is None and distance_mm is not None and distance_pixels is not None and distance_pixels > 0:
        spacing = float(distance_mm) / float(distance_pixels)

    if spacing is None:
        raise HTTPException(
            status_code=422,
            detail="Vui lòng cung cấp pixel_spacing_mm hợp lệ (> 0) hoặc thông số khoảng cách chuẩn.",
        )
    spacing = kiem_tra_hop_le_khoang_cach_diem_anh(round(spacing, 4))
    # Compare the clinician's value with the image's own DICOM scale; warn, never block, and record the choice.
    dicom_spacing = trich_xuat_khoang_cach_hieu_chuan_dicom(img_record.raw_path) if img_record.raw_path else None
    calibration_conflict = doi_chieu_hieu_chuan_dicom(spacing, dicom_spacing)
    if calibration_choice == "DICOM":
        if dicom_spacing is None:
            raise HTTPException(status_code=422, detail="Ảnh không có tỷ lệ DICOM hợp lệ để chọn.")
        spacing, source_tag = dicom_spacing, "DICOM"
    calibration_decision = {
        "dicom_pixel_spacing_mm": dicom_spacing,
        "calibration_conflict": calibration_conflict,
        "chosen_source": "DICOM" if calibration_choice == "DICOM" else "MANUAL",
        "choice_confirmed": calibration_choice is not None,
    }
    yeu_cau_quyen_giu_ca_benh_dang_hoat_dong(
        db,
        img_record.study_id,
        current_user,
        lease_token,
        page_instance_id,
        allow_reviewed=True,
        expected_revision=expected_revision,
        advance_revision=True,
    )
    assert study is not None
    db.refresh(study)

    # If prediction exists, update measurements with calibrated spacing
    du_doan = (
        db.query(PredictionModel)
        .filter(PredictionModel.image_id == image_id)
        .order_by(PredictionModel.created_at.desc())
        .first()
    )
    updated_measurements = None
    updated_provenance = None
    if du_doan and du_doan.raw_mask_rle:
        prov = dict(du_doan.provenance_json) if isinstance(du_doan.provenance_json, dict) else {}
        calib_scale = _validated_prediction_letterbox_scale(prov.get("transform"), img_record)
        if calib_scale is None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Không thể cập nhật số đo vì provenance letterbox của dự đoán không hợp lệ; "
                    "hãy chạy lại phân tích ảnh trước."
                ),
            )
        engine = model_registry.lay_bo_chuyen_doi_chinh().engine
        mat_na = engine.rle_to_mask(du_doan.raw_mask_rle)
        if mat_na.shape != (512, 512):
            raise HTTPException(
                status_code=409,
                detail="Không thể cập nhật số đo vì kích thước mặt nạ dự đoán không hợp lệ; hãy chạy lại phân tích ảnh.",
            )
        effective_spacing = kiem_tra_hop_le_khoang_cach_diem_anh(spacing / calib_scale)
        updated_measurements = engine.trich_xuat_danh_sach_caliper_va_danh_sach_phep_do(
            mat_na, pixel_spacing_mm=effective_spacing
        )
        if updated_measurements.get("calibrated") is not True:
            raise HTTPException(
                status_code=422,
                detail="Tỷ lệ hiệu chuẩn không an toàn để tính lại số đo; không có dữ liệu nào được cập nhật.",
            )
        updated_measurements["calibrated"] = True
        updated_measurements["pixel_spacing_mm"] = spacing
        updated_measurements["calibration_source"] = source_tag

        # AI-09: Synchronize provenance_json and preserve original inference provenance separately
        from datetime import UTC

        calib_history = list(prov.get("calibration_history") or [])
        old_spacing = prov.get("pixel_spacing_mm")
        calib_history.append(
            {
                "calibrated_at": datetime.now(UTC).isoformat(),
                "actor": current_user.id,
                "previous_pixel_spacing_mm": old_spacing,
                "new_pixel_spacing_mm": spacing,
                "calibration_source": source_tag,
                **calibration_decision,
            }
        )
        if "original_inference_pixel_spacing_mm" not in prov:
            prov["original_inference_pixel_spacing_mm"] = old_spacing
        prov["pixel_spacing_mm"] = spacing
        prov["calibration_source"] = source_tag
        prov["calibration_history"] = calib_history
        prov["last_calibrated_at"] = datetime.now(UTC).isoformat()
        prov["calibrated_by"] = current_user.id
        updated_provenance = prov

    img_record.pixel_spacing_mm = spacing
    img_record.calibration_source = source_tag
    if updated_measurements is not None:
        du_doan.measurements = updated_measurements
        du_doan.provenance_json = updated_provenance

    audit = AuditLogModel(
        entity_name="image",
        entity_id=image_id,
        action_type="CALIBRATE_SPACING",
        actor_id=current_user.id,
        details={"pixel_spacing_mm": spacing, **calibration_decision},
    )
    db.add(audit)
    db.commit()

    return {
        "success": True,
        "image_id": image_id,
        "review_revision": study.review_revision or 0,
        "pixel_spacing_mm": spacing,
        "calibration_source": source_tag,
        "calibration_conflict": calibration_conflict,
        "measurements": updated_measurements,
        "message": f"Đã hiệu chuẩn tỉ lệ vật lý: {spacing} mm/pixel.",
    }


@router.post("/api/v1/inference/interactive-prompt", include_in_schema=False, dependencies=[Depends(require_clinical)])
def run_interactive_prompt_segmentation(_req: InteractivePromptRequest):
    """Fail closed until a validated, reviewed interactive-segmentation workflow exists."""
    raise HTTPException(
        status_code=501,
        detail=(
            "Interactive prompt segmentation is disabled in this RUO build because no validated model implementation is available."
        ),
    )


class ClassifyLesionRequest(BaseModel):
    model_config = {"extra": "forbid"}
    mask_rle: dict[str, Any] | None = None
    pixel_spacing_mm: float | None = Field(default=None, gt=0, allow_inf_nan=False, strict=True)


@router.post("/api/images/{image_id}/classify")
def classify_lesion(
    image_id: str,
    payload: ClassifyLesionRequest | None = None,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """
    Classifies ovarian pathology across 8 VINMEC disease categories given an image and optional mask.
    Returns research classifier probabilities and optional mask geometry measurements.
    """
    img_record = db.query(ImageModel).filter(ImageModel.id == image_id).first()
    if not img_record:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản ghi ảnh y tế trên hệ thống.")
    study = db.query(StudyModel).filter(StudyModel.id == img_record.study_id).first() if img_record.study_id else None
    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)

    image_np = tai_nguon_da_giai_ma(img_record)

    mask_np = None
    pixel_spacing = None
    if payload:
        pixel_spacing = kiem_tra_hop_le_khoang_cach_diem_anh(payload.pixel_spacing_mm)
        if payload.mask_rle is not None:
            try:
                from backend.services.inference_engine import InferenceEngine

                if payload.mask_rle.get("shape") != [512, 512]:
                    raise ValueError("Expected viewer mask in 512×512 coordinates.")
                mask_np = InferenceEngine.rle_to_mask(payload.mask_rle)
                _, transform = preprocessor.letterbox_resize(image_np)
                mask_np = preprocessor.inverse_letterbox_mask(mask_np, transform)
            except Exception as exc:
                raise HTTPException(status_code=422, detail=f"Dữ liệu mask RLE không hợp lệ: {exc}")

    if pixel_spacing is not None:
        spacing_source = "CLIENT_SUPPLIED"
    else:
        # Same trust rule as review save: only a verified stored scale yields physical units.
        stored = lay_hieu_chuan_anh(img_record)
        trusted = stored["calibration_source"] in TRUSTED_CALIBRATION_SOURCES
        pixel_spacing = stored["pixel_spacing_mm"] if trusted else None
        spacing_source = stored["calibration_source"] if pixel_spacing is not None else "NONE"

    from backend.services.disease_classifier import DiseaseClassifierService

    classifier = DiseaseClassifierService()
    try:
        result = classifier.predict_disease(image_np, mask=mask_np, khoang_cach_diem_anh_mm=pixel_spacing)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # A caller-supplied scale is honoured for research use but never reported as verified calibration.
    result["mask_measurements"]["calibration_source"] = spacing_source
    result["mask_measurements"]["calibrated"] = spacing_source in TRUSTED_CALIBRATION_SOURCES
    return result
