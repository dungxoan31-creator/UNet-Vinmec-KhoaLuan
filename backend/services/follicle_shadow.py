"""Best-effort comparison for explicitly allowlisted research uploads."""

import json
import logging
import re
from pathlib import Path
from threading import Lock, Thread
from time import perf_counter

import numpy as np
import torch

from backend.services.inference_engine import InferenceEngine

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
CANDIDATE_MANIFEST = ROOT / "evaluation/follicle_prototype_20261118.json"
CANDIDATE_SHA256 = "cc5128568fc35d1cfedc2459318231d811bafb1932bd0395819d1d7e74bd2a57"


def load_candidate():
    selection = json.loads(CANDIDATE_MANIFEST.read_text(encoding="utf-8"))
    if (
        selection.get("checkpoint_sha256") != CANDIDATE_SHA256
        or selection.get("task") != "follicle_semantic_segmentation"
        or selection.get("research_use_only") is not True
    ):
        raise ValueError("Invalid follicle shadow manifest")
    engine = InferenceEngine(
        duong_dan_trong_so_mo_hinh=ROOT / selection["checkpoint"],
        expected_checkpoint_sha256=CANDIDATE_SHA256,
        device="cpu",
        architecture=selection["architecture"],
        threshold=selection["threshold"],
        input_normalization=selection["input_normalization"],
        horizontal_flip_tta=selection["horizontal_flip_tta"],
    )
    if not engine.la_mo_hinh_san_sang:
        raise RuntimeError("Follicle shadow checkpoint unavailable")
    return engine


class FollicleShadow:
    def __init__(self, source_hashes=(), loader=load_candidate, stop_file=None):
        self.source_hashes = frozenset(source_hashes)
        self._loader = loader
        self._engine = None
        self._slot = Lock()
        self._stop_file = Path(stop_file) if stop_file else None

    @classmethod
    def from_manifest(cls, path, stop_file=None):
        if not path:
            return cls()
        try:
            manifest = json.loads(Path(path).read_text(encoding="utf-8"))
            hashes = manifest["allowed_upload_sha256"]
            if (
                manifest["purpose"] != "INTERNAL_FOLLICLE_SHADOW"
                or not isinstance(hashes, list)
                or not hashes
                or any(not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest) for digest in hashes)
            ):
                raise ValueError("Invalid shadow allowlist")
            return cls(hashes, stop_file=stop_file)
        except (OSError, KeyError, TypeError, ValueError):
            logger.warning("Follicle shadow disabled: invalid research allowlist")
            return cls()

    def _paused(self):
        if self._stop_file is None:
            return False
        try:
            self._stop_file.stat()
        except FileNotFoundError:
            return False
        except OSError:
            pass
        return True

    def submit(self, source_sha256, tensor, gray, scale, primary, primary_ms):
        if source_sha256 not in self.source_hashes:
            return False
        if self._paused():
            logger.info("follicle_shadow outcome=paused")
            return False
        if not self._slot.acquire(blocking=False):
            logger.info("follicle_shadow outcome=busy")
            return False
        try:
            rle = primary["rle_mask"]
            Thread(
                target=self._compare,
                args=(
                    tensor.detach().clone(), gray.copy(), scale,
                    {**rle, "counts": list(rle["counts"])}, primary["measurements"]["follicles"]["count"], primary_ms,
                ),
                daemon=True,
                name="follicle-shadow",
            ).start()
        except Exception:
            self._slot.release()
            logger.warning("follicle_shadow outcome=submit_failed")
            return False
        return True

    def _compare(self, tensor, gray, scale, primary_rle, primary_count, primary_ms):
        phase = "load"
        try:
            if self._engine is None:
                self._engine = self._loader()
            if self._paused():
                logger.info("follicle_shadow outcome=canceled")
                return
            phase = "inference"
            start = perf_counter()
            result = self._engine.run_inference(tensor, gray, scale=scale, use_gradient_watershed=True)
            elapsed_ms = (perf_counter() - start) * 1000
            shadow_count = result["measurements"]["follicles"]["count"]
            if self._paused():
                logger.info("follicle_shadow outcome=canceled")
                return
            if shadow_count is None:
                raise RuntimeError("Follicle region analysis failed")
            baseline = InferenceEngine.rle_to_mask(primary_rle) > 0
            candidate = InferenceEngine.rle_to_mask(result["rle_mask"]) > 0
            union = np.count_nonzero(baseline | candidate)
            iou = np.count_nonzero(baseline & candidate) / union if union else 1.0
            logger.info(
                "follicle_shadow outcome=compared primary_ms=%.2f shadow_ms=%.2f "
                "primary_regions=%s shadow_regions=%s mask_iou=%.4f",
                primary_ms, elapsed_ms, primary_count, shadow_count, iou,
            )
        except (MemoryError, torch.OutOfMemoryError):
            self._engine = None
            logger.warning("follicle_shadow outcome=failed reason=memory")
        except Exception:
            logger.warning("follicle_shadow outcome=failed reason=%s", phase)
        finally:
            self._slot.release()
