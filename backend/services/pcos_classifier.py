"""
Hash-verified, image-level PCOS / PCOM pattern classification service.
Predicts likelihood of Polycystic Ovarian Morphology (PCOM) from 2D ultrasound images.
Research Use Only (RUO).
"""

from __future__ import annotations

import hashlib
import io
import logging
import os
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402
from torchvision.models import resnet34  # noqa: E402

logger = logging.getLogger(__name__)

DEFAULT_CHECKPOINT: Path | None = None
EXPECTED_PCOS_CHECKSUM = "6ceda2dae45a15ba6f0b503485d55d4d1e8f6b04be80ba88cd7fa015663c5e56"
IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


def tensor_pcos_letterbox(image: np.ndarray, target_size: int = 256) -> torch.Tensor:
    if not isinstance(image, np.ndarray) or image.size == 0 or image.dtype != np.uint8:
        raise ValueError("Expected nonempty uint8 image")
    if image.ndim == 2:
        image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    elif image.ndim == 3 and image.shape[2] == 4:
        image = cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
    elif image.ndim != 3 or image.shape[2] != 3:
        raise ValueError("Unsupported image channels")

    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    lab[:, :, 0] = clahe.apply(lab[:, :, 0])
    rgb = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)

    h, w = rgb.shape[:2]
    scale = min(target_size / w, target_size / h)
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    resized = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)

    canvas = np.zeros((target_size, target_size, 3), dtype=np.uint8)
    x_off, y_off = (target_size - nw) // 2, (target_size - nh) // 2
    canvas[y_off : y_off + nh, x_off : x_off + nw] = resized

    arr = canvas.astype(np.float32) / 255.0
    for c in range(3):
        arr[:, :, c] = (arr[:, :, c] - IMAGENET_MEAN[c]) / IMAGENET_STD[c]

    tensor = torch.from_numpy(arr.transpose(2, 0, 1).copy()).float().unsqueeze(0)
    return tensor


class PCOSPatternClassifier:
    def __init__(self, checkpoint_path: Path | str | None = None):
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path is not None else DEFAULT_CHECKPOINT
        self.model: torch.nn.Module | None = None
        self.lock = threading.Lock()
        self.checksum: str = ""

    def predict(self, image: np.ndarray) -> dict[str, Any]:
        if not self.lock.acquire(timeout=2):
            return {"status": "UNAVAILABLE", "reason": "CLASSIFIER_BUSY", "research_use_only": True}
        try:
            if self.model is None:
                if self.checkpoint_path is None:
                    return {"status": "UNAVAILABLE", "reason": "CHECKPOINT_NOT_CONFIGURED", "research_use_only": True}
                if not self.checkpoint_path.is_file():
                    return {"status": "UNAVAILABLE", "reason": "CHECKPOINT_NOT_FOUND", "research_use_only": True}
                snapshot = self.checkpoint_path.read_bytes()
                self.checksum = hashlib.sha256(snapshot).hexdigest()
                if EXPECTED_PCOS_CHECKSUM and self.checksum != EXPECTED_PCOS_CHECKSUM:
                    raise ValueError(f"PCOS checkpoint checksum mismatch: {self.checksum}")
                mo_hinh = resnet34(weights=None)
                mo_hinh.fc = torch.nn.Linear(mo_hinh.fc.in_features, 2)
                mo_hinh.load_state_dict(
                    torch.load(io.BytesIO(snapshot), map_location="cpu", weights_only=True),
                    strict=True,
                )
                self.model = mo_hinh.eval()

            with torch.inference_mode():
                logits = self.model(tensor_pcos_letterbox(image))
                probs = torch.softmax(logits, dim=1)[0]

            if not torch.isfinite(probs).all():
                raise ValueError("Nonfinite classifier output")

            p_norm = float(probs[0].item())
            p_pcos = float(probs[1].item())
            is_pcos = p_pcos >= 0.5
            confidence = max(p_norm, p_pcos)

            return {
                "status": "PREDICTED",
                "suggested_label": "PCOS" if is_pcos else "Normal",
                "pcos_probability": round(p_pcos, 4),
                "normal_probability": round(p_norm, 4),
                "confidence": round(confidence, 4),
                "research_use_only": True,
                "score_type": "binary_image_class_probability",
                "requires_clinician_confirmation": True,
                "provenance": {
                    "model": "PCOS ResNet34 Candidate Classifier",
                    "checkpoint_sha256": self.checksum,
                    "preprocessing": "rgb-lab-clahe-letterbox256-imagenet-v1",
                    "device": "cpu",
                },
            }
        except (OSError, ValueError, RuntimeError) as exc:
            logger.warning("PCOS Classifier inference failed: %s", exc)
            return {"status": "UNAVAILABLE", "reason": "CLASSIFIER_INFERENCE_FAILED", "research_use_only": True}
        finally:
            self.lock.release()


def withhold_pcos_suggestion(result: dict[str, Any] | None) -> dict[str, Any] | None:
    """Apply clinical scope withholding to PCOS / PCOM candidate classifier output.

    PCOM evaluation has not been validated on an independent patient cohort with
    physician-confirmed reference standard. Diagnostic suggestions are withheld.
    """
    if not isinstance(result, dict) or result.get("status") not in ("PREDICTED", "ABSTAIN"):
        return result
    return {
        **result,
        "status": "ABSTAIN",
        "suggested_label": None,
        "reason": "PCOM_OUTSIDE_CLINICAL_SCOPE",
    }


# The serving singleton names its candidate checkpoint explicitly; the bare class stays
# unconfigured. Without it, PCOS screening never runs and auto-routing to the follicle
# model never fires, so polycystic ovaries were segmented as one large lesion.
# APP_PCOS_CHECKPOINT overrides the path; an empty value disables screening.
_SERVING_CHECKPOINT = os.getenv(
    "APP_PCOS_CHECKPOINT",
    str(ROOT / "checkpoints/pcos_classifier_borna_20261127/pcos_resnet34_borna_best.pth"),
)
pcos_classifier = PCOSPatternClassifier(_SERVING_CHECKPOINT or None)
