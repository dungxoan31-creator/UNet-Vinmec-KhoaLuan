"""
Application configuration, storage directory paths, baseline statistics, and shared service instances.
"""

import hashlib
import json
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
    # Approved by the project owner 2026-11-24 for the U-Net++ scSE lesion checkpoint (Dice+BCE plus FocalTversky).
    "advancedhybridloss(0.5focaltversky+0.3softdice+0.2bce)",
}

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
