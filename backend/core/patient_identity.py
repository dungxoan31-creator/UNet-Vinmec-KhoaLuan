"""Keyed patient-ID pseudonyms for stable case linkage without storing source IDs."""

import hashlib
import hmac
import os

_PATIENT_PID_CONTEXT = b"ovarian-ultrasound:patient-id:v1\0"
_FACILITY_PATIENT_PID_CONTEXT = b"ovarian-ultrasound:patient-id:facility-v2\0"
_KEY_ID_CONTEXT = b"ovarian-ultrasound:patient-id-key-id:v1"


def patient_pid_secret(*, create_if_missing: bool = True) -> bytes:
    """Return the dedicated HMAC key; do not reuse the JWT signing secret."""
    value = os.environ.get("APP_PATIENT_PID_HMAC_SECRET", "")
    if len(value) < 32:
        try:
            from backend.app.config import DATA_DIR
            secret_file = os.path.join(DATA_DIR, ".patient_pid_hmac_secret")
            if os.path.isfile(secret_file):
                with open(secret_file, encoding="ascii") as sf:
                    value = sf.read().strip()
            elif create_if_missing and os.environ.get("APP_ENVIRONMENT", "LOCAL") in (
                "LOCAL",
                "TEST",
                "DEV",
                "DEVELOPMENT",
            ):
                import secrets
                generated = secrets.token_urlsafe(48)
                with open(secret_file, "w", encoding="ascii") as sf:
                    sf.write(generated)
                value = generated
        except Exception:
            pass
    key = value.encode("utf-8")
    if len(key) < 32:
        raise RuntimeError("APP_PATIENT_PID_HMAC_SECRET must contain at least 32 bytes.")
    return key


def patient_pid_key_id(secret: bytes | None = None, *, create_if_missing: bool = True) -> str:
    key = secret if secret is not None else patient_pid_secret(create_if_missing=create_if_missing)
    return hmac.new(key, _KEY_ID_CONTEXT, hashlib.sha256).hexdigest()


def normalize_source_patient_id(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Source patient ID must be text.")
    normalized = value.strip()
    if not normalized:
        raise ValueError("Source patient ID must not be blank.")
    if len(normalized) > 64:
        raise ValueError("Source patient ID must not exceed 64 characters.")
    return normalized


def patient_id_digest(
    value: str,
    secret: bytes | None = None,
    *,
    facility_id: str | None = None,
) -> str:
    key = secret if secret is not None else patient_pid_secret()
    ma_nguon = normalize_source_patient_id(value)
    if facility_id is None:
        payload = _PATIENT_PID_CONTEXT + ma_nguon.encode("utf-8")
    else:
        co_so = str(facility_id).strip()
        if not co_so:
            raise ValueError("Facility ID must not be blank.")
        payload = _FACILITY_PATIENT_PID_CONTEXT + co_so.encode("utf-8") + b":" + ma_nguon.encode("utf-8")
    return hmac.new(key, payload, hashlib.sha256).hexdigest()


def is_synthetic_patient_id(value: str | None) -> bool:
    return isinstance(value, str) and value.strip().upper().startswith("SYN-")
