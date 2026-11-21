"""
Doctor Review, Ground Truth Sign-Off, and Medical PDF Report Generation endpoints.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from backend.app.config import model_registry, preprocessor
from backend.app.security import get_current_user, require_case_reader, require_clinical
from backend.db.database import ImageModel, RegionAssignmentBatchModel, ReviewModel, StudyModel, UserModel, lay_db
from backend.schemas.schemas import (
    BatchReviewRequest,
    BatchReviewResponse,
    DoctorReviewRequest,
    DoctorReviewResponse,
    GroundTruthConfirmationRequest,
    RegionCaliperWriteRequest,
    ResearchExportRequest,
)
from backend.services.correction_access import yeu_cau_truy_cap_doc_ca_benh
from backend.services.ground_truth_service import xac_nhan_ground_truth
from backend.services.inference_engine import InferenceEngine
from backend.services.lesion_reconciliation import danh_sach_ung_vien_thanh_phan_ban_xem_xet
from backend.services.region_assignment_service import (
    RegionAssignmentRequest,
    region_proposals,
    verified_previous_regions,
    xac_nhan_danh_sach_vung,
)
from backend.services.region_clinical_service import (
    lay_danh_sach_caliper_vung,
    luu_caliper_vung,
)
from backend.services.research_export import build_research_bundle
from backend.services.review_service import persist_review_batch, persist_single_review

router = APIRouter(
    tags=["Doctor Review & Reports"],
    dependencies=[Depends(require_case_reader)],
)


def _yeu_cau_truy_cap_ca_chup(db: Session, ma_ca_chup: str, user: UserModel) -> StudyModel:
    study = db.query(StudyModel).filter(StudyModel.id == ma_ca_chup).first()
    if not study:
        raise HTTPException(status_code=404, detail="Không tìm thấy ca khám.")
    yeu_cau_truy_cap_doc_ca_benh(db, user, study)
    return study


@router.post("/api/cases/{study_id}/images/{image_id}/reviews/{review_id}/region-assignments")
def confirm_review_regions(
    study_id: str,
    image_id: str,
    review_id: str,
    request: RegionAssignmentRequest,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    study = _yeu_cau_truy_cap_ca_chup(db, study_id, current_user)
    if study.report_status in {"SIGNED_PRELIM", "APPROVED", "LOCKED"}:
        raise HTTPException(status_code=409, detail="Ca khám đã được khóa hồ sơ lâm sàng, không thể thay đổi dữ liệu.")
    return xac_nhan_danh_sach_vung(db, study_id, image_id, review_id, request, current_user)


@router.get("/api/cases/{study_id}/images/{image_id}/region-assignments")
def latest_review_regions(
    study_id: str, image_id: str, db: Session = Depends(lay_db), current_user: UserModel = Depends(get_current_user)
):
    _yeu_cau_truy_cap_ca_chup(db, study_id, current_user)
    anh = db.query(ImageModel).filter_by(id=image_id, study_id=study_id).first()
    if anh is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh trong ca.")
    batch = (
        db.query(RegionAssignmentBatchModel)
        .filter_by(study_id=study_id, image_id=image_id)
        .order_by(RegionAssignmentBatchModel.review_revision.desc())
        .first()
    )
    if batch is None:
        return {"assignment": None, "stale": False}
    verified_previous_regions(db, batch, image_id)
    latest = (
        db.query(ReviewModel)
        .filter_by(image_id=image_id)
        .order_by(ReviewModel.created_at.desc(), ReviewModel.id.desc())
        .first()
    )
    return {
        "assignment": {**batch.response_json, "assignment_request_id": batch.request_id},
        "stale": latest is None or latest.id != batch.review_id,
    }


@router.get("/api/cases/{study_id}/images/{image_id}/regions/{region_id}/calipers")
def read_region_calipers(
    study_id: str,
    image_id: str,
    region_id: str,
    assignment_request_id: UUID,
    review_id: UUID,
    mask_sha256: str,
    limit: int = Query(default=100, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=512),
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(get_current_user),
):
    _yeu_cau_truy_cap_ca_chup(db, study_id, current_user)
    return lay_danh_sach_caliper_vung(
        db,
        study_id,
        image_id,
        str(assignment_request_id),
        str(review_id),
        region_id,
        mask_sha256,
        limit=limit,
        cursor=cursor,
    )


@router.post("/api/cases/{study_id}/images/{image_id}/regions/{region_id}/calipers")
def write_region_caliper(
    study_id: str,
    image_id: str,
    region_id: str,
    request: RegionCaliperWriteRequest,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    study = _yeu_cau_truy_cap_ca_chup(db, study_id, current_user)
    if study.report_status in {"SIGNED_PRELIM", "APPROVED", "LOCKED"}:
        raise HTTPException(status_code=409, detail="Ca khám đã được khóa hồ sơ lâm sàng, không thể thay đổi dữ liệu.")
    if str(request.region_id) != region_id:
        raise HTTPException(status_code=404, detail="Region ID không khớp đường dẫn.")
    return luu_caliper_vung(db, study_id, image_id, request, current_user)


@router.post("/api/cases/{study_id}/images/{image_id}/reviews/{review_id}/ground-truth-confirmation")
def confirm_review_ground_truth(
    study_id: str,
    image_id: str,
    review_id: str,
    request: GroundTruthConfirmationRequest,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """The assigned doctor confirms the latest finalized mask of an image as official ground truth."""
    study = _yeu_cau_truy_cap_ca_chup(db, study_id, current_user)
    return xac_nhan_ground_truth(
        db,
        current_user,
        study,
        image_id,
        review_id,
        overlay_qc_confirmed=request.overlay_qc_confirmed,
    )


@router.get("/api/cases/{study_id}/images/{image_id}/reviews/{review_id}/region-candidates")
def get_review_region_candidates(
    study_id: str,
    image_id: str,
    review_id: str,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(get_current_user),
):
    """List candidate regions from one immutable review; indices are not lesion IDs."""
    _yeu_cau_truy_cap_ca_chup(db, study_id, current_user)
    anh = db.query(ImageModel).filter_by(id=image_id, study_id=study_id).first()
    ban_xem_xet = db.query(ReviewModel).filter_by(id=review_id, image_id=image_id).first() if anh else None
    if ban_xem_xet is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản rà soát của ảnh trong ca.")
    try:
        mat_na = InferenceEngine.rle_to_mask(ban_xem_xet.verified_mask_rle)
        result = danh_sach_ung_vien_thanh_phan_ban_xem_xet(mat_na)
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        raise HTTPException(status_code=422, detail="Không thể phân tích mask của bản rà soát.") from exc
    return {"study_id": study_id, "image_id": image_id, "review_id": review_id, **result}


@router.get("/api/cases/{study_id}/images/{image_id}/reviews/{review_id}/region-proposals")
def get_review_region_proposals(
    study_id: str,
    image_id: str,
    review_id: str,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(get_current_user),
):
    _yeu_cau_truy_cap_ca_chup(db, study_id, current_user)
    return region_proposals(db, study_id, image_id, review_id)


@router.post("/api/reviews/batch", response_model=BatchReviewResponse)
def submit_batch_reviews(
    request: BatchReviewRequest,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """
    Persist atomic, version-guarded, idempotent research reviews for a study.
    """
    return persist_review_batch(
        db,
        request,
        current_user,
        cho_phep_mot_phan=False,
        engine_suy_luan=model_registry.lay_bo_chuyen_doi_chinh().engine,
        bo_tien_xu_ly_anh=preprocessor,
    )


@router.post("/api/review", response_model=DoctorReviewResponse)
def submit_doctor_review(
    review_req: DoctorReviewRequest,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """Persist one review through the shared atomic review service."""
    return persist_single_review(
        db,
        review_req,
        current_user,
        engine_suy_luan=model_registry.lay_bo_chuyen_doi_chinh().engine,
        bo_tien_xu_ly_anh=preprocessor,
    )


@router.post("/api/cases/{study_id}/research-export")
def export_case_research_bundle(
    study_id: str,
    export_req: ResearchExportRequest,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """
    Research export is unavailable until authorization and de-identification can be verified.
    """
    bundle_bytes = build_research_bundle(
        db=db,
        ma_ca_chup=study_id,
        danh_sach_ma_ban_xem_xet=export_req.review_ids,
        ban_sua_doi_ky_vong=export_req.expected_revision,
        actor=current_user,
        ethics_approval_code=export_req.ethics_approval_code,
        patient_consent_confirmed=export_req.patient_consent_confirmed,
    )
    _yeu_cau_truy_cap_ca_chup(db, study_id, current_user)
    return Response(
        content=bundle_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename=study_{study_id}_research_export.zip",
        },
    )


@router.post("/api/generate-report")
def generate_report_pdf():
    """Clinical PDF requires a verified reviewer workflow."""
    raise HTTPException(status_code=501, detail="Chưa hỗ trợ xuất báo cáo lâm sàng khi chưa có xác thực chuyên môn.")


# Backward compatibility aliases
xac_nhan_vung_ban_xem_xet = confirm_review_regions
cac_vung_ban_xem_xet_moi_nhat = latest_review_regions
doc_caliper_vung = read_region_calipers
ghi_caliper_vung = write_region_caliper
xac_nhan_chuan_thuc_ban_xem_xet = confirm_review_ground_truth
lay_ung_vien_vung_ban_xem_xet = get_review_region_candidates
lay_de_xuat_vung_ban_xem_xet = get_review_region_proposals
gui_lo_ban_xem_xet = submit_batch_reviews
gui_ban_xem_xet_bac_si = submit_doctor_review
xuat_goi_nghien_cuu_ca_benh = export_case_research_bundle
sinh_bao_cao_pdf_api = generate_report_pdf
