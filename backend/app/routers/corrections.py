"""Retired correction endpoints."""

from typing import NoReturn

from fastapi import APIRouter, Depends, HTTPException

from backend.app.security import require_clinical
from backend.db.database import UserModel

router = APIRouter(tags=["Correction Workflow"])


def _retired_correction_workflow() -> NoReturn:
    raise HTTPException(
        status_code=410,
        detail=(
            "Luồng phân công hiệu chỉnh cho kỹ thuật viên đã ngừng hỗ trợ. "
            "Với ca còn cho phép chỉnh sửa, bác sĩ hãy mở ca trong Workstation "
            "để hiệu chỉnh mask và lưu rà soát."
        ),
    )


@router.post("/api/workspace/cases/{study_id}/corrections")
@router.post("/api/cases/{study_id}/corrections")
def create_correction_request(
    study_id: str,
    current_user: UserModel = Depends(require_clinical),
):
    return _retired_correction_workflow()


@router.put("/api/workspace/cases/{study_id}/corrections")
@router.put("/api/cases/{study_id}/corrections")
def save_draft_correction(
    study_id: str,
    current_user: UserModel = Depends(require_clinical),
):
    return _retired_correction_workflow()


@router.get("/api/workspace/cases/{study_id}/correction-technicians")
def list_correction_technicians(
    study_id: str,
    current_user: UserModel = Depends(require_clinical),
):
    return _retired_correction_workflow()
