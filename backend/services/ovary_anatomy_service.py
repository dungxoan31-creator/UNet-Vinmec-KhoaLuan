"""Hash-verified shadow service for anatomical ovary segmentation (candidate only).

Uses ``checkpoints/ovary_unetplusplus_resnet34_20261118`` on CPU to evaluate
anatomical containment of segmented follicles and lesions. Strictly read-only
advisory metadata: it NEVER crops or suppresses primary lesion segmentation.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch

from backend.core.image_utils import feret_calipers
from backend.services.inference_engine import InferenceEngine

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
OVARY_CHECKPOINT = (
    ROOT / "checkpoints/ovary_unetplusplus_resnet34_20261127/ovary_anatomical_segmentation_unetplusplus_resnet34_best.pth"
)
OVARY_CHECKSUM = "abc7e4329c7002581567d7a51fbc7aac629c4e98703e8024533049593492e7c9"


def compare_ovary_anatomy(
    ovary_mask: np.ndarray,
    lesion_mask: np.ndarray | None = None,
    follicle_items: list[dict[str, Any]] | None = None,
    pixel_spacing_mm: float | None = None,
) -> dict[str, Any]:
    """Compare predicted ovary anatomy against segmented lesion and follicle regions."""
    ovary_bin = np.asarray(ovary_mask > 0, dtype=np.uint8)
    h, w = ovary_bin.shape[:2]
    ovary_area = int(np.count_nonzero(ovary_bin))
    ovary_detected = ovary_area > 0

    d1_px: float | None = None
    d2_px: float | None = None
    if ovary_detected:
        contours, _ = cv2.findContours(ovary_bin, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if contours:
            dominant = max(contours, key=cv2.contourArea)
            f1, f2, _, _ = feret_calipers(dominant)
            d1_px = round(float(f1), 2)
            d2_px = round(float(f2), 2)

    spacing = (
        float(pixel_spacing_mm)
        if isinstance(pixel_spacing_mm, (int, float)) and not isinstance(pixel_spacing_mm, bool) and pixel_spacing_mm > 0
        else None
    )

    lesion_inside_ratio: float | None = None
    outlier_lesion_warning = False
    if lesion_mask is not None:
        lesion_bin = np.asarray(lesion_mask > 0, dtype=np.uint8)
        lesion_area = int(np.count_nonzero(lesion_bin))
        if lesion_area > 0 and ovary_detected:
            overlap = int(np.count_nonzero(lesion_bin & ovary_bin))
            lesion_inside_ratio = round(overlap / lesion_area, 4)
            outlier_lesion_warning = lesion_inside_ratio < 0.25
        elif lesion_area > 0 and not ovary_detected:
            lesion_inside_ratio = 0.0
            outlier_lesion_warning = True

    follicles_total = 0
    follicles_inside = 0
    for item in follicle_items or []:
        if not isinstance(item, dict):
            continue
        center = item.get("inner_center") or item.get("center")
        if isinstance(center, (list, tuple)) and len(center) == 2:
            try:
                cx = int(round(float(center[0])))
                cy = int(round(float(center[1])))
            except (TypeError, ValueError):
                continue
            follicles_total += 1
            if 0 <= cy < h and 0 <= cx < w and ovary_bin[cy, cx] > 0:
                follicles_inside += 1

    follicles_ratio = round(follicles_inside / follicles_total, 4) if follicles_total > 0 else None

    return {
        "status": "AVAILABLE",
        "shadow_only": True,
        "ovary_detected": ovary_detected,
        "ovary_area_px": ovary_area,
        "ovary_d1_px": d1_px,
        "ovary_d2_px": d2_px,
        "ovary_d1_mm": round(d1_px * spacing, 2) if (d1_px is not None and spacing is not None) else None,
        "ovary_d2_mm": round(d2_px * spacing, 2) if (d2_px is not None and spacing is not None) else None,
        "lesion_inside_ovary_ratio": lesion_inside_ratio,
        "outlier_lesion_warning": outlier_lesion_warning,
        "follicles_total": follicles_total,
        "follicles_inside_ovary": follicles_inside,
        "follicles_inside_ovary_ratio": follicles_ratio,
        "model": "ovary_unetplusplus_resnet34_20261127",
        "checkpoint_sha256": OVARY_CHECKSUM,
    }


class OvaryAnatomyShadow:
    def __init__(self, checkpoint_path: Path | None = None):
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path is not None else OVARY_CHECKPOINT
        self.engine: InferenceEngine | None = None
        self.lock = threading.Lock()

    def _ensure_engine(self) -> InferenceEngine:
        if self.engine is None:
            if not self.checkpoint_path.is_file():
                raise FileNotFoundError(f"Ovary shadow checkpoint missing: {self.checkpoint_path}")
            eng = InferenceEngine(
                duong_dan_trong_so_mo_hinh=str(self.checkpoint_path),
                device="cpu",
                architecture="unetplusplus_resnet34_scse",
                threshold=0.4,
                input_normalization={"mean": 0.449, "std": 0.226},
                horizontal_flip_tta=False,
                expected_checkpoint_sha256=OVARY_CHECKSUM,
                model_version="ovary_unetplusplus_resnet34_20261127",
            )
            if not eng.la_mo_hinh_san_sang:
                raise RuntimeError("Ovary shadow engine failed readiness check")
            self.engine = eng
        return self.engine

    def analyze(
        self,
        tensor_512: torch.Tensor,
        padded_gray: np.ndarray,
        primary_mask: np.ndarray | None = None,
        follicle_items: list[dict[str, Any]] | None = None,
        pixel_spacing_mm: float | None = None,
    ) -> dict[str, Any]:
        if os.getenv("APP_OVARY_SHADOW_ENABLED", "true").strip().lower() in ("false", "0", "no"):
            return {"status": "DISABLED", "shadow_only": True}
        if not self.lock.acquire(timeout=1.5):
            return {"status": "UNAVAILABLE", "reason": "OVARY_SHADOW_BUSY", "shadow_only": True}
        start = time.perf_counter()
        try:
            engine = self._ensure_engine()
            out = engine.run_inference(
                tensor_512,
                padded_gray,
                pixel_spacing_mm=pixel_spacing_mm or 0.1,
                scale=1.0,
                generate_overlay=False,
                use_gradient_watershed=False,
            )
            ovary_mask = out.get("binary_mask_np")
            if ovary_mask is None:
                raise RuntimeError("Ovary shadow returned no mask")
            summary = compare_ovary_anatomy(
                ovary_mask,
                lesion_mask=primary_mask,
                follicle_items=follicle_items,
                pixel_spacing_mm=pixel_spacing_mm,
            )
            summary["shadow_ms"] = round((time.perf_counter() - start) * 1000.0, 2)
            return summary
        except (MemoryError, torch.OutOfMemoryError):
            self.engine = None
            logger.warning("ovary_shadow outcome=failed reason=memory")
            return {"status": "UNAVAILABLE", "reason": "OVARY_SHADOW_MEMORY", "shadow_only": True}
        except (OSError, ValueError, RuntimeError, AttributeError, TypeError) as exc:  # shadow-only: never break the primary result
            logger.warning("ovary_shadow outcome=unavailable reason=%s", exc)
            return {"status": "UNAVAILABLE", "reason": "OVARY_SHADOW_UNAVAILABLE", "shadow_only": True}
        finally:
            self.lock.release()


ovary_anatomy_shadow = OvaryAnatomyShadow()
