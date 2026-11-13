"""Keyed, actor-scoped idempotency digests for persisted inference requests."""

import hashlib
import hmac
import json
from typing import Any
from uuid import UUID

from backend.core.patient_identity import bi_mat_pid_benh_nhan

_NGU_CANH_KHOA_DU_DOAN = b"ovarian-ultrasound:prediction-idempotency:v1\0"
_NGU_CANH_YEU_CAU_DU_DOAN = b"ovarian-ultrasound:prediction-request:v1\0"


def prediction_idempotency_digests(key: UUID, ma_tac_nhan: str, payload: dict[str, Any]) -> tuple[str, str]:
    """Return a retry-key digest and a digest binding it to an image/calibration snapshot."""
    if not ma_tac_nhan:
        raise ValueError("Prediction idempotency keys require an authenticated actor.")
    secret = bi_mat_pid_benh_nhan()
    actor = ma_tac_nhan.encode("utf-8")
    key_message = _NGU_CANH_KHOA_DU_DOAN + actor + b"\0" + key.bytes
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    request_message = _NGU_CANH_YEU_CAU_DU_DOAN + actor + b"\0" + canonical.encode("utf-8")
    return (
        hmac.new(secret, key_message, hashlib.sha256).hexdigest(),
        hmac.new(secret, request_message, hashlib.sha256).hexdigest(),
    )
