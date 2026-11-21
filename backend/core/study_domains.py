"""Allowed case workflow and ovary assessment domains."""

from enum import StrEnum
from typing import Literal


class ExamStatus(StrEnum):
    WAITING = "WAITING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"


LegacyCaseStatus = Literal[
    "PENDING", "ANALYZED", "PARTIALLY_REVIEWED", "REVIEWED", "SIGNED_PRELIM", "APPROVED", "LOCKED", "ALL"
]


REPORT_FINAL_STATUSES = frozenset({"SIGNED_PRELIM", "APPROVED", "LOCKED"})
REPORT_REVIEWED_STATUSES = REPORT_FINAL_STATUSES | {"REVIEWED"}

DANH_SACH_TRANG_THAI_BAO_CAO = frozenset(
    {
        "PENDING",
        "ANALYZED",
        "PARTIALLY_REVIEWED",
        "REVIEWED",
        "SIGNED_PRELIM",
        "APPROVED",
        "LOCKED",
    }
)


DANH_SACH_BEN_BUONG_TRUNG_CA_CHUP = frozenset({"RIGHT", "LEFT", "BOTH", "UNKNOWN"})
DANH_SACH_TRANG_THAI_DOI_BEN = frozenset({"UNKNOWN", "NOT_VISUALIZED", "SURGICALLY_ABSENT", "NORMAL", "SUSPECTED"})


def has_completed_review(doctor_id: str | None, feedback: object) -> bool:
    """Legacy finalized reviews may predate the per-image review-status field."""
    return (
        bool(doctor_id)
        and doctor_id != "UNVERIFIED_REVIEWER"
        and (
            feedback is None or isinstance(feedback, dict) and feedback.get("review_status", "COMPLETED") == "COMPLETED"
        )
    )
