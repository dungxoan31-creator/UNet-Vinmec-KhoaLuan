"""Hash-verified, image-level VINMEC research classification. Never assigns O-RADS."""

import hashlib
import io
import threading
from pathlib import Path

import torch
from torchvision.models import resnet34

from backend.core.vinmec_labels import DANH_SACH_LOP_VINMEC_8
from backend.services.pcos_classifier import tensor_pcos_letterbox

ROOT = Path(__file__).resolve().parents[2]
# HGSC safety arm (recipe_v2 256px + flip TTA; higher HGSC recall and AUC than trial_02).
CHECKPOINT = ROOT / "checkpoints/vinmec_8class_recipe_v2_20261123/vinmec_resnet34_8class_last.pth"
CHECKSUM = "9dd33c0283f9a5d19d77674f2d84a93987ba453caf6c6849dce52007a50afc45"
# Label arm (ResNet34 320px + flip TTA); evidence: evaluation/vinmec_8class_res320_20261127_metrics.json.
LABEL_CHECKPOINT = ROOT / "checkpoints/vinmec_8class_res320_20261127/vinmec_resnet34_8class_last.pth"
LABEL_CHECKSUM = "c5ff0bea7fecbcfc0ccf9cc2b3178e2da17d3b60033e276cf09dcad7d7ca5a42"
HGSC = "high_grade_serous_cystadenocarcinoma"


def _load_resnet34_8class(path: Path, checksum: str) -> torch.nn.Module:
    snapshot = path.read_bytes()
    if hashlib.sha256(snapshot).hexdigest() != checksum:
        raise ValueError("Checkpoint checksum mismatch")
    mo_hinh = resnet34(weights=None)
    mo_hinh.fc = torch.nn.Linear(mo_hinh.fc.in_features, 8)
    mo_hinh.load_state_dict(torch.load(io.BytesIO(snapshot), map_location="cpu", weights_only=True), strict=True)
    return mo_hinh.eval()


def _abstains(probs: torch.Tensor) -> bool:
    values, _ = probs.topk(2)
    return values[0].item() < 0.60 or (values[0] - values[1]).item() < 0.15


def withhold_normal_ovary_suggestion(result: dict | None) -> dict | None:
    """Apply the current scope to fresh and previously saved classifier output."""
    if not isinstance(result, dict) or result.get("suggested_label") != "normal_ovary":
        return result
    return {
        **result,
        "status": "ABSTAIN",
        "suggested_label": None,
        "suggested_label_vi": None,
        "reason": "NORMAL_OVARY_OUTSIDE_CLINICAL_SCOPE",
    }


def tensor_phan_loai(image):
    return tensor_pcos_letterbox(image)


class ResearchImageClassifier:
    def __init__(self, checkpoint_path=None):
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path is not None else None
        self.model = None
        self.label_model = None
        self.lock = threading.Lock()

    def predict(self, image):
        # CPU and a single bounded critical section avoid competing for segmentation VRAM.
        if not self.lock.acquire(timeout=2):
            return {"status": "UNAVAILABLE", "reason": "CLASSIFIER_BUSY", "suggested_label": None, "research_use_only": True}
        try:
            if self.model is None:
                self.model = _load_resnet34_8class(self.checkpoint_path or CHECKPOINT, CHECKSUM)
            if self.label_model is None:
                self.label_model = _load_resnet34_8class(LABEL_CHECKPOINT, LABEL_CHECKSUM)
            tensor_256 = tensor_pcos_letterbox(image, target_size=256)
            tensor_320 = tensor_pcos_letterbox(image, target_size=320)
            with torch.inference_mode():
                safety_probs = (
                    self.model(tensor_256).softmax(dim=1)[0]
                    + self.model(torch.flip(tensor_256, dims=[3])).softmax(dim=1)[0]
                ) / 2
                label_probs = (
                    self.label_model(tensor_320).softmax(dim=1)[0]
                    + self.label_model(torch.flip(tensor_320, dims=[3])).softmax(dim=1)[0]
                ) / 2
            if not (torch.isfinite(safety_probs).all() and torch.isfinite(label_probs).all()):
                raise ValueError("Nonfinite classifier output")
            # Safety arm decides first: a confident HGSC call from the served model is never overridden.
            safety_hgsc = not _abstains(safety_probs) and DANH_SACH_LOP_VINMEC_8[int(safety_probs.argmax())] == HGSC
            probs = safety_probs if safety_hgsc else label_probs
            abstain = _abstains(probs)
            result = {
                "status": "ABSTAIN" if abstain else "PREDICTED",
                "suggested_label": None if abstain else DANH_SACH_LOP_VINMEC_8[int(probs.argmax())],
                "probabilities": dict(zip(DANH_SACH_LOP_VINMEC_8, probs.tolist(), strict=True)),
                "decision_source": "hgsc_safety_arm" if safety_hgsc else "label_arm",
                "research_use_only": True,
                "score_type": "uncalibrated_image_class_probability",
                "requires_clinician_confirmation": True,
                "provenance": {
                    "model": "VINMEC ResNet34 8-class",
                    "arms": "HGSC safety arm (recipe-v2 256px flip-TTA) + ResNet34-320px flip-TTA label arm",
                    "checkpoint_sha256": CHECKSUM,
                    "label_checkpoint_sha256": LABEL_CHECKSUM,
                    "preprocessing": "rgb-lab-clahe-letterbox256/320-imagenet-v1",
                    "device": "cpu",
                },
            }
            return withhold_normal_ovary_suggestion(result)
        except (OSError, ValueError, RuntimeError):
            return {"status": "UNAVAILABLE", "reason": "CLASSIFIER_LOAD_OR_INFERENCE_FAILED", "suggested_label": None, "research_use_only": True}
        finally:
            self.lock.release()


image_classifier = ResearchImageClassifier()
