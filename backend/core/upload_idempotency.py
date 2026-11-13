"""Keyed, actor-scoped idempotency digests for image upload retries."""

import hashlib
import hmac
import json
from typing import Any
from uuid import UUID

from backend.core.patient_identity import bi_mat_pid_benh_nhan

_NGU_CANH_KHOA_TAI_LEN = b"ovarian-ultrasound:image-upload-idempotency:v1\0"
_NGU_CANH_YEU_CAU_TAI_LEN = b"ovarian-ultrasound:image-upload-request:v1\0"


def upload_idempotency_digests(key: UUID, ma_tac_nhan: str, payload: dict[str, Any]) -> tuple[str, str]:
    """Return a unique retry-key digest and a digest binding it to one upload request."""
    if not ma_tac_nhan:
        raise ValueError("Upload idempotency keys require an authenticated actor.")
    secret = bi_mat_pid_benh_nhan()
    actor = ma_tac_nhan.encode("utf-8")
    key_message = _NGU_CANH_KHOA_TAI_LEN + actor + b"\0" + key.bytes
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    request_message = _NGU_CANH_YEU_CAU_TAI_LEN + actor + b"\0" + canonical.encode("utf-8")
    return (
        hmac.new(secret, key_message, hashlib.sha256).hexdigest(),
        hmac.new(secret, request_message, hashlib.sha256).hexdigest(),
    )
