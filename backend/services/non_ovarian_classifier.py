"""CPU Tier-1 non-ovarian B-mode ultrasound warning classifier.

Distinguishes ovarian B-mode ultrasound from external non-ovarian B-mode images
(Zenodo 7272660 liver + Hugging Face BUSI breast, CC BY 4.0) using exact-parity
``tensor_pcos_letterbox`` preprocessing and strict SHA-256 weight verification.
Fail-closed and warning-only: never suppresses clinician upload or diagnosis.
"""

from __future__ import annotations

import hashlib
import logging
import os
import threading
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
from torchvision.models import resnet34

from backend.services.pcos_classifier import tensor_pcos_letterbox

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
NON_OVARIAN_CHECKPOINT = ROOT / "checkpoints/non_ovarian_classifier_20261127/multitask_resnet34_best.pth"
NON_OVARIAN_SHA256 = "22dd6109aee6a73310030b78e55a2eeb19fa5fbd826e60446a043ed7c63d7d61"
NON_OVARIAN_THRESHOLD = 0.50


class ResNet34MultiHead(nn.Module):
    def __init__(self, head_names: tuple[str, ...]) -> None:
        super().__init__()
        self.encoder = resnet34(weights=None)
        features = self.encoder.fc.in_features
        self.encoder.fc = nn.Identity()
        self.heads = nn.ModuleDict({name: nn.Linear(features, 1) for name in head_names})

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        features = self.encoder(images)
        return torch.cat([self.heads[name](features) for name in self.heads], dim=1)


def load_verified_resnet34_multihead(
    checkpoint_path: Path,
    expected_sha256: str,
    head_names: tuple[str, ...],
) -> ResNet34MultiHead:
    if not checkpoint_path.is_file():
        raise FileNotFoundError(f"Classifier weights missing: {checkpoint_path}")
    h = hashlib.sha256()
    with checkpoint_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    actual = h.hexdigest()
    if actual != expected_sha256:
        raise ValueError(f"Checksum mismatch for {checkpoint_path}: {actual} != {expected_sha256}")
    model = ResNet34MultiHead(head_names)
    state = torch.load(str(checkpoint_path), map_location="cpu", weights_only=True)
    model.load_state_dict(state, strict=True)
    model.eval()
    return model


class NonOvarianClassifierService:
    def __init__(
        self,
        checkpoint_path: Path | None = None,
        expected_sha256: str = NON_OVARIAN_SHA256,
        threshold: float = NON_OVARIAN_THRESHOLD,
    ) -> None:
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path else NON_OVARIAN_CHECKPOINT
        self.expected_sha256 = expected_sha256
        self.threshold = float(threshold)
        self.model: nn.Module | None = None
        self.lock = threading.Lock()

    def _ensure_loaded(self) -> nn.Module:
        if self.model is None:
            self.model = load_verified_resnet34_multihead(
                self.checkpoint_path,
                self.expected_sha256,
                ("non_ovarian_image",),
            )
        return self.model

    def predict(self, image_bgr: np.ndarray) -> dict[str, Any]:
        if os.getenv("APP_NON_OVARIAN_GATE_ENABLED", "true").strip().lower() in ("false", "0", "no"):
            return {"status": "DISABLED", "non_ovarian_detected": None, "warning_only": True}
        if not self.lock.acquire(timeout=1.5):
            return {"status": "UNAVAILABLE", "reason": "NON_OVARIAN_GATE_BUSY", "non_ovarian_detected": None, "warning_only": True}
        try:
            model = self._ensure_loaded()
            tensor = tensor_pcos_letterbox(image_bgr)
            with torch.inference_mode():
                logit = float(model(tensor)[0, 0].item())
                prob = float(torch.sigmoid(torch.tensor(logit)).item())
            detected = prob >= self.threshold
            return {
                "status": "AVAILABLE",
                "non_ovarian_detected": detected,
                "non_ovarian_probability": round(prob, 4),
                "threshold": self.threshold,
                "warning_only": True,
                "clinical_validation_status": "TECHNICAL_VALIDATION_ONLY",
                "model": "non_ovarian_classifier_20261127",
                "checkpoint_sha256": self.expected_sha256,
            }
        except (OSError, ValueError, RuntimeError, AttributeError, TypeError) as exc:  # shadow-only: never break the primary result
            logger.warning("non_ovarian_classifier outcome=unavailable reason=%s", exc)
            return {
                "status": "UNAVAILABLE",
                "reason": "NON_OVARIAN_CLASSIFIER_UNAVAILABLE",
                "non_ovarian_detected": None,
                "warning_only": True,
            }
        finally:
            self.lock.release()


non_ovarian_classifier = NonOvarianClassifierService()
