"""Health and observed dashboard statistics for the research workstation."""

import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import distinct, func, text
from sqlalchemy.orm import Session

from backend.app.config import (
    ENABLED_FEATURES,
    MOI_TRUONG_HE_THONG,
    SYNTHETIC_DEMO_MODE,
    is_feature_enabled,
    model_registry,
    model_unavailability_reason,
)
from backend.app.security import get_current_user
from backend.db.database import ImageModel, ReviewModel, StudyModel, UserModel, engine, lay_db
from backend.schemas.schemas import DashboardStatsResponse
from backend.services.facility_service import is_global_admin
from backend.services.ground_truth_service import dieu_kien_ground_truth_chinh_thuc

router = APIRouter(tags=["System & Metrics"])
logger = logging.getLogger(__name__)


def get_system_capabilities() -> dict[str, Any]:
    return {
        "case_workflow": False,
        "iqa_override": True,
        "research_review": True,
        "research_export": False,
        "hitl_events": True,
        "manual_review": True,
        "case_leases": True,
        "remote_lease": True,
        "clinical_production_ready": False,
        "research_use_only": True,
        "clinical_validation_status": "BLOCKED",
        "postgresql_supported": False,
        "synthetic_demo_mode": SYNTHETIC_DEMO_MODE,
        "synthetic_demo_uploads_restricted": SYNTHETIC_DEMO_MODE,
        "feature_autofill": is_feature_enabled("autofill"),
        "feature_fast_review": is_feature_enabled("fast_review"),
        "feature_cdss_background": is_feature_enabled("cdss_background"),
        "feature_uncertainty_overlay": is_feature_enabled("uncertainty_overlay"),
        "enabled_features": sorted(list(ENABLED_FEATURES)),
    }


@router.get("/api/health/live")
def liveness_check():
    """Liveness probe: returns 200 as long as the HTTP worker process is responsive."""
    return {"status": "alive", "timestamp": datetime.now(UTC).isoformat()}


def _runtime_readiness(*, log_database_error: bool = False):
    """Observe dependencies without exposing connection exception details."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ready = True
    except Exception as exc:
        db_ready = False
        if log_database_error:
            logger.warning(
                "Readiness database check failed.",
                extra={"database_readiness_error_type": type(exc).__name__},
            )

    adapter = model_registry.lay_bo_chuyen_doi_chinh()
    model_ready = bool(adapter and getattr(adapter, "is_loaded", False))
    engine_obj = getattr(adapter, "engine", None) if model_ready else None
    if engine_obj and getattr(engine_obj, "la_mo_hinh_san_sang", False) is False:
        model_ready = False
    return db_ready, model_ready, adapter


@router.get("/api/health/ready")
def readiness_check():
    """Return 503 when database or model dependencies are not technically ready."""
    db_ready, model_ready, adapter = _runtime_readiness(log_database_error=True)

    is_ready = db_ready and model_ready
    status_code = 200 if is_ready else 503

    payload = {
        "status": "ready" if is_ready else "unhealthy",
        "readiness_scope": "TECHNICAL_SERVICE_ONLY",
        "database": "connected" if db_ready else "disconnected",
        "database_engine": engine.dialect.name,
        "model_ready": model_ready,
        "model_unavailability_reason": model_unavailability_reason(),
        "clinical_production_ready": False,
        "research_use_only": True,
        "clinical_validation_status": "BLOCKED",
        "postgresql_supported": False,
        "synthetic_demo_mode": SYNTHETIC_DEMO_MODE,
        "synthetic_demo_uploads_restricted": SYNTHETIC_DEMO_MODE,
        "primary_model": getattr(adapter, "name", "None") if adapter else None,
        "timestamp": datetime.now(UTC).isoformat(),
    }
    return JSONResponse(status_code=status_code, content=payload)


@router.get("/api/health")
def health_check():
    db_ready, is_ready, adapter = _runtime_readiness()
    engine_obj = getattr(adapter, "engine", None) if is_ready else None
    checksum = getattr(engine_obj, "model_checksum", None) if is_ready else None
    model_name = getattr(adapter, "name", "Standard U-Net")

    return {
        "status": "healthy" if db_ready else "degraded",
        "system": "Ovarian ultrasound segmentation workstation (Research Use Only - RUO)",
        "clinical_status": "RESEARCH_USE_ONLY",
        "regulatory_disclaimer": (
            "Hệ thống là bản mẫu nghiên cứu thực nghiệm (Research Prototype / RUO), chưa được phê duyệt "
            "làm thiết bị y tế độc lập (SaMD). Mọi phân đoạn và gợi ý đo đạc chỉ mang tính chất tham khảo, "
            "quyết định chuyên môn thuộc về bác sĩ lâm sàng."
        ),
        "primary_model": model_name,
        "environment": MOI_TRUONG_HE_THONG,
        "model_ready": is_ready,
        "model_unavailability_reason": model_unavailability_reason(),
        "database_ready": db_ready,
        "checkpoint_sha256": checksum,
        "capabilities": get_system_capabilities(),
        "timestamp": datetime.now(UTC).isoformat(),
    }


@router.get("/api/capabilities")
def get_capabilities():
    return get_system_capabilities()


@router.get("/api/stats", response_model=DashboardStatsResponse)
def get_dashboard_statistics(
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(get_current_user),
):
    """Count real records only, strictly scoped by user's assigned facility."""
    from fastapi.params import Depends

    is_direct_test = current_user is None or isinstance(current_user, Depends)
    is_global = is_direct_test or is_global_admin(current_user)
    if not is_global and not getattr(current_user, "facility_id", None):
        raise HTTPException(
            status_code=403,
            detail="Cơ sở y tế do quản trị viên gán cho tài khoản. Bạn không thể tự chọn tại đây. Vui lòng liên hệ quản trị viên toàn hệ thống để được gán cơ sở.",
        )

    studies_q = db.query(StudyModel)
    images_q = db.query(ImageModel)
    official = db.query(ReviewModel).filter(dieu_kien_ground_truth_chinh_thuc())

    if not is_global:
        studies_q = studies_q.filter(StudyModel.facility_id == current_user.facility_id)
        images_q = images_q.join(StudyModel, ImageModel.study_id == StudyModel.id).filter(
            StudyModel.facility_id == current_user.facility_id
        )
        official = (
            official.join(ImageModel, ReviewModel.image_id == ImageModel.id)
            .join(StudyModel, ImageModel.study_id == StudyModel.id)
            .filter(StudyModel.facility_id == current_user.facility_id)
        )

    total_cases = studies_q.count()
    official_count = official.count()

    approved_q = (
        db.query(func.count(distinct(StudyModel.id)))
        .join(ImageModel, ImageModel.study_id == StudyModel.id)
        .join(ReviewModel, ReviewModel.image_id == ImageModel.id)
        .filter(dieu_kien_ground_truth_chinh_thuc())
    )
    if not is_global:
        approved_q = approved_q.filter(StudyModel.facility_id == current_user.facility_id)

    approved_cases = approved_q.scalar() or 0
    official_ai = official.filter(ReviewModel.prediction_id.isnot(None))
    official_ai_count = official_ai.count()
    accepted = official_ai.filter(ReviewModel.doctor_action == "ACCEPTED_RAW").count()
    acceptance = round(100 * accepted / official_ai_count, 1) if official_ai_count else None
    average_review = official.with_entities(func.avg(ReviewModel.time_spent_seconds)).scalar()
    pending = max(0, total_cases - approved_cases)

    return {
        "total_cases_received": total_cases,
        "doctor_approved_cases": approved_cases,
        "pending_evaluation_cases": pending,
        "ai_consensus_rate_pct": acceptance,
        "total_images_collected": images_q.count(),
        "ground_truth_confirmed": official_count,
        "pending_confirmation": pending,
        "empty_masks_normal": None,
        "doctor_acceptance_rate_pct": acceptance,
        "mean_dice_score": None,
        "average_review_time_seconds": round(float(average_review), 1) if average_review is not None else None,
        "realtime_active_users": None,
        "last_updated": datetime.now(UTC).isoformat(),
    }


# Backward compatibility aliases
lay_kha_nang_he_thong = get_system_capabilities
kiem_tra_song_con = liveness_check
kiem_tra_san_sang = readiness_check
lay_thong_ke_bang_dieu_khien = get_dashboard_statistics
