"""Canonical client-side HITL telemetry event vocabulary."""

DANH_SACH_LOAI_SU_KIEN_HITL_MAY_KHACH = frozenset(
    {
        "SESSION_START",
        "INFERENCE_START",
        "INFERENCE_END",
        "INFERENCE_FAILED",
        "PREDICTION_VIEWED",
        "CORRECTION_START",
        "EDIT_COMMITTED",
        "UNDO",
        "REDO",
        "RESET_AI",
        "CLEAR_MASK",
        "PAUSE",
        "RESUME",
        "CONFIRM_ATTEMPT",
        "CONFIRM_ACK",
        "SAVE_FAILED",
        "EXPORT_SUCCEEDED",
        "EXPORT_FAILED",
        "SESSION_ABORTED",
    }
)

DANH_SACH_LOAI_SU_KIEN_HITL_MAY_CHU = frozenset({"CONFIRM_SUCCEEDED"})

HITL_EVENT_TYPES = DANH_SACH_LOAI_SU_KIEN_HITL_MAY_KHACH | DANH_SACH_LOAI_SU_KIEN_HITL_MAY_CHU
