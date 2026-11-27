"""CPU research-only multi-task screening classifier (appears_abnormal & morphology_visible)."""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Any

import numpy as np
import torch

from backend.services.non_ovarian_classifier import load_verified_resnet34_multihead
from backend.services.pcos_classifier import tensor_pcos_letterbox

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
WORKBOOK_MULTITASK_CHECKPOINT = ROOT / "checkpoints/workbook_multitask_classifier_20261127/multitask_resnet34_best.pth"
WORKBOOK_MULTITASK_SHA256 = "d935fd7c64723419583fa5f19ccfa9a99294427effb862c281f83964f83829a4"
WORKBOOK_TASK_HEADS = ("appears_abnormal", "morphology_visible")
WORKBOOK_DEFAULT_THRESHOLDS = {"appears_abnormal": 0.50, "morphology_visible": 0.35}


class WorkbookMultitaskClassifierService:
    def __init__(
        self,
        checkpoint_path: Path | None = None,
        expected_sha256: str = WORKBOOK_MULTITASK_SHA256,
        thresholds: dict[str, float] | None = None,
    ) -> None:
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path else WORKBOOK_MULTITASK_CHECKPOINT
        self.expected_sha256 = expected_sha256
        self.thresholds = dict(thresholds or WORKBOOK_DEFAULT_THRESHOLDS)
        self.model: torch.nn.Module | None = None
        self.lock = threading.Lock()

    def _ensure_loaded(self) -> torch.nn.Module:
        if self.model is None:
            self.model = load_verified_resnet34_multihead(
                self.checkpoint_path,
                self.expected_sha256,
                WORKBOOK_TASK_HEADS,
            )
        return self.model

    def predict(self, image_bgr: np.ndarray) -> dict[str, Any]:
        if os.getenv("APP_WORKBOOK_SCREENING_ENABLED", "true").strip().lower() in ("false", "0", "no"):
            return {"status": "DISABLED", "research_use_only": True}
        if not self.lock.acquire(timeout=1.5):
            return {"status": "UNAVAILABLE", "reason": "WORKBOOK_SCREENING_BUSY", "research_use_only": True}
        try:
            model = self._ensure_loaded()
            tensor = tensor_pcos_letterbox(image_bgr)
            with torch.inference_mode():
                logits = model(tensor)[0]
                probs = torch.sigmoid(logits).tolist()
            abn_p, morph_p = float(probs[0]), float(probs[1])
            return {
                "status": "AVAILABLE",
                "research_use_only": True,
                "clinical_validation_status": "TECHNICAL_VALIDATION_ONLY",
                "appears_abnormal": abn_p >= self.thresholds["appears_abnormal"],
                "appears_abnormal_probability": round(abn_p, 4),
                "morphology_visible": morph_p >= self.thresholds["morphology_visible"],
                "morphology_visible_probability": round(morph_p, 4),
                "thresholds": dict(self.thresholds),
                "model": "workbook_multitask_classifier_20261127",
                "checkpoint_sha256": self.expected_sha256,
            }
        except (OSError, ValueError, RuntimeError, AttributeError, TypeError) as exc:  # shadow-only: never break the primary result
            logger.warning("workbook_multitask_classifier outcome=unavailable reason=%s", exc)
            return {"status": "UNAVAILABLE", "reason": "WORKBOOK_SCREENING_UNAVAILABLE", "research_use_only": True}
        finally:
            self.lock.release()


workbook_multitask_classifier = WorkbookMultitaskClassifierService()
