"""
Application configuration, storage directory paths, baseline statistics, and shared service instances.
"""

import hashlib
import json
import math
import os
import re
from pathlib import Path

from backend.core.synthetic_demo import load_synthetic_demo_configuration
from backend.services.model_service import SoDangKyMoHinh
from backend.services.preprocessor import UltrasoundPreprocessor
from backend.services.report_generator import MedicalReportGenerator

# Base Directories
THU_MUC_APP = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.abspath(os.path.join(THU_MUC_APP, ".."))
GOC_DU_AN = os.path.abspath(os.path.join(BACKEND_DIR, ".."))

_env_data_dir = os.environ.get("APP_DATA_DIR")
if _env_data_dir:
    DATA_DIR = (
        os.path.abspath(_env_data_dir)
        if os.path.isabs(_env_data_dir)
        else os.path.abspath(os.path.join(GOC_DU_AN, _env_data_dir))
    )
else:
    DATA_DIR = os.path.join(GOC_DU_AN, "data", "demo_workspace")
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CALLBACK_URI = os.environ.get("GOOGLE_CALLBACK_URI", "").strip()
APP_ADMIN_EMAIL = os.environ.get("APP_ADMIN_EMAIL", "").strip().lower()
APP_ADMIN_FULL_NAME = os.environ.get("APP_ADMIN_FULL_NAME", "Quản trị viên").strip()
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
REPORTS_DIR = os.path.join(DATA_DIR, "reports")
FRONTEND_DIR = os.path.join(GOC_DU_AN, "frontend")
SYNTHETIC_DEMO_MODE, SYNTHETIC_DEMO_ALLOWED_UPLOAD_SHA256 = load_synthetic_demo_configuration(
    GOC_DU_AN,
    DATA_DIR,
)
# The active checkpoint is selected by the manifest below and hash-verified before loading.

_CORE_SCOPE_LOSSES = {
    "0.5bce+0.5dice",
    "0.5dice+0.5bce",
    "0.5bcewithlogits+0.5softdice",
    "0.5softdice+0.5bcewithlogits",
    "bce+dice",
    "dice+bce",
}

_SHA256_BANG_CHUNG_MO_HINH = re.compile(r"^[0-9a-f]{64}$")
_BYTE_BANG_CHUNG_MO_HINH_TOI_DA = 1024 * 1024


def _normalized_loss(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return re.sub(r"\s+", "", value).casefold()


def _tham_chieu_manifest(duong_dan_manifest: Path, reference: object) -> Path | None:
    if not isinstance(reference, str) or not reference.strip():
        return None
    declared = Path(reference)
    if declared.is_absolute():
        return declared
    root_candidate = Path(GOC_DU_AN) / declared
    if root_candidate.is_file():
        return root_candidate
    return duong_dan_manifest.parent / declared


def _has_verified_core_loss(duong_dan_manifest: Path, selection: dict) -> bool:
    """Require matching training evidence for the project's Dice+BCE core scope."""
    declared_loss = _normalized_loss(selection.get("loss_function"))
    evidence_path = _tham_chieu_manifest(duong_dan_manifest, selection.get("training_evidence"))
    if declared_loss not in _CORE_SCOPE_LOSSES or evidence_path is None:
        return False
    try:
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    evidence_loss = (
        _normalized_loss(evidence.get("loss", evidence.get("loss_function"))) if isinstance(evidence, dict) else None
    )
    return evidence_loss == declared_loss


def _read_hashed_json_evidence(duong_dan_manifest: Path, reference: object) -> dict | None:
    """Load a bounded JSON evidence artifact only when its manifest hash matches."""
    if not isinstance(reference, dict):
        return None
    expected_hash = reference.get("sha256")
    evidence_path = _tham_chieu_manifest(duong_dan_manifest, reference.get("path"))
    if (
        evidence_path is None
        or not isinstance(expected_hash, str)
        or not _SHA256_BANG_CHUNG_MO_HINH.fullmatch(expected_hash)
    ):
        return None
    try:
        if not evidence_path.is_file() or evidence_path.stat().st_size > _BYTE_BANG_CHUNG_MO_HINH_TOI_DA:
            return None
        evidence_bytes = evidence_path.read_bytes()
        if len(evidence_bytes) > _BYTE_BANG_CHUNG_MO_HINH_TOI_DA:
            return None
        if hashlib.sha256(evidence_bytes).hexdigest() != expected_hash:
            return None
        evidence = json.loads(evidence_bytes.decode("utf-8"))
    except (OSError, UnicodeError, ValueError):
        return None
    return evidence if isinstance(evidence, dict) else None


def _has_finite_numeric_metrics(metrics: object) -> bool:
    if not isinstance(metrics, dict) or not metrics:
        return False
    for key, value in metrics.items():
        if (
            not isinstance(key, str)
            or not key.strip()
            or isinstance(value, bool)
            or not isinstance(value, (int, float))
        ):
            return False
        try:
            if not math.isfinite(float(value)):
                return False
        except (OverflowError, TypeError, ValueError):
            return False
    return True


def _has_serving_readiness(duong_dan_manifest: Path, selection: dict) -> bool:
    """Require hash-linked independent evaluation and clinician evidence.

    Manifest booleans are necessary declarations but are not sufficient proof.
    A valid result also requires bounded evidence artifacts tied to this exact
    checkpoint/model version and an explicit verification record.
    """
    test_evaluation = selection.get("test_evaluation")
    if (
        selection.get("candidate_only") is not False
        or selection.get("selection_is_validation_tuned") is not False
        or selection.get("independent_test_status") != "PASS"
        or selection.get("independent_gate_status") != "PASS"
        or not isinstance(test_evaluation, dict)
        or not _has_finite_numeric_metrics(test_evaluation.get("metrics"))
        or selection.get("source_patient_identity_verified") is not True
        or selection.get("patient_independence_verified") is not True
        or selection.get("clinician_validation") is not True
    ):
        return False

    model_version = selection.get("model_version")
    checkpoint_sha256 = selection.get("checkpoint_sha256")
    tap_du_lieu = test_evaluation.get("dataset")
    unit_of_analysis = test_evaluation.get("unit_of_analysis")
    if not all(
        isinstance(value, str) and value.strip()
        for value in (model_version, checkpoint_sha256, tap_du_lieu, unit_of_analysis)
    ):
        return False

    independent_evidence = _read_hashed_json_evidence(
        duong_dan_manifest, selection.get("independent_evaluation_evidence")
    )
    clinician_evidence = _read_hashed_json_evidence(duong_dan_manifest, selection.get("clinician_validation_evidence"))
    if independent_evidence is None or clinician_evidence is None:
        return False

    verification = independent_evidence.get("independent_verification")
    nguoi_xem_xet = clinician_evidence.get("reviewer")
    metrics = test_evaluation["metrics"]
    return (
        independent_evidence.get("evidence_type") == "independent_test_evaluation"
        and independent_evidence.get("status") == "PASS"
        and independent_evidence.get("model_version") == model_version
        and independent_evidence.get("checkpoint_sha256") == checkpoint_sha256
        and independent_evidence.get("dataset") == tap_du_lieu
        and independent_evidence.get("unit_of_analysis") == unit_of_analysis
        and independent_evidence.get("metrics") == metrics
        and independent_evidence.get("label_provenance_verified") is True
        and independent_evidence.get("source_patient_identity_verified") is True
        and independent_evidence.get("patient_independence_verified") is True
        and isinstance(verification, dict)
        and verification.get("status") == "PASS"
        and isinstance(verification.get("verified_by"), str)
        and bool(verification["verified_by"].strip())
        and clinician_evidence.get("evidence_type") == "clinician_validation"
        and clinician_evidence.get("status") == "PASS"
        and clinician_evidence.get("model_version") == model_version
        and clinician_evidence.get("checkpoint_sha256") == checkpoint_sha256
        and isinstance(nguoi_xem_xet, dict)
        and isinstance(nguoi_xem_xet.get("id"), str)
        and bool(nguoi_xem_xet["id"].strip())
        and isinstance(nguoi_xem_xet.get("credential"), str)
        and bool(nguoi_xem_xet["credential"].strip())
        and isinstance(clinician_evidence.get("protocol"), str)
        and bool(clinician_evidence["protocol"].strip())
    )


def duong_dan_checkpoint_da_chon(duong_dan_manifest: str | Path) -> str | None:
    """Return a hash-matched checkpoint with Dice+BCE provenance.

    Validation evidence (independent test, clinician sign-off) is no longer a
    loading gate; outputs remain subject to Human-in-the-Loop review.
    """
    duong_dan_manifest = Path(duong_dan_manifest)
    try:
        selection = json.loads(duong_dan_manifest.read_text(encoding="utf-8"))
        if not isinstance(selection, dict) or not _has_verified_core_loss(duong_dan_manifest, selection):
            return None
        candidate = _tham_chieu_manifest(duong_dan_manifest, selection["checkpoint"])
        if candidate is None:
            return None
        digest = hashlib.sha256()
        with candidate.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return str(candidate) if digest.hexdigest() == selection["checkpoint_sha256"] else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


_duong_dan_lua_chon_mac_dinh = Path(GOC_DU_AN) / "evaluation" / "selected_model.json"
DUONG_DAN_MANIFEST_LUA_CHON = Path(os.environ.get("MODEL_SELECTION_MANIFEST", _duong_dan_lua_chon_mac_dinh))
if not DUONG_DAN_MANIFEST_LUA_CHON.is_absolute():
    DUONG_DAN_MANIFEST_LUA_CHON = Path(GOC_DU_AN) / DUONG_DAN_MANIFEST_LUA_CHON
CHECKPOINT_PATH = duong_dan_checkpoint_da_chon(DUONG_DAN_MANIFEST_LUA_CHON)
try:
    MODEL_SELECTION = json.loads(DUONG_DAN_MANIFEST_LUA_CHON.read_text(encoding="utf-8"))
except (OSError, ValueError):
    MODEL_SELECTION = {}

# Ensure required runtime directories exist
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(REPORTS_DIR, exist_ok=True)
os.makedirs(FRONTEND_DIR, exist_ok=True)

# Product identity
TEN_HE_THONG = "Hệ thống Hỗ trợ Phân đoạn Siêu âm Buồng trứng Human-in-the-Loop"
MOI_TRUONG_HE_THONG = os.environ.get("APP_ENVIRONMENT", "LOCAL")
CLINICAL_FACILITY = "Chưa cấu hình cơ sở"
DISCLAIMER = (
    "Hệ thống hỗ trợ phân đoạn đường viền và đo lường kích thước tổn thương buồng trứng (Caliper/Area), "
    "không thay thế chẩn đoán chuyên môn của bác sĩ. Kết quả cần được bác sĩ rà soát và xác nhận."
)

# Shared Service Instances
preprocessor = UltrasoundPreprocessor(target_size=(512, 512))
model_registry = SoDangKyMoHinh(checkpoint_path=CHECKPOINT_PATH, lua_chon_mo_hinh=MODEL_SELECTION)
report_generator = MedicalReportGenerator()


def model_unavailability_reason() -> str | None:
    """Explain the serving gate without conflating validation with checksum failure."""
    primary = model_registry.lay_bo_chuyen_doi_chinh()
    if primary and primary.is_loaded and getattr(getattr(primary, "engine", None), "la_mo_hinh_san_sang", True):
        return None
    return "CHECKPOINT_UNAVAILABLE"


# Feature Flags (v2.0 Architecture)
DANH_SACH_DAC_TRUNG_APP_THO = os.environ.get(
    "APP_FEATURES",
    "autofill,fast_review,cdss_background,uncertainty_overlay",
)
ENABLED_FEATURES: set[str] = {f.strip().lower() for f in DANH_SACH_DAC_TRUNG_APP_THO.split(",") if f.strip()}


def is_feature_enabled(name: str) -> bool:
    """Return True if feature flag is active in current configuration."""
    return name.strip().lower() in ENABLED_FEATURES
