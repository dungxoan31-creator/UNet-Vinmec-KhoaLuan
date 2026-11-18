"""Source-coordinate research artifacts; does not establish clinical confirmation."""

import hashlib
import json
import re
from pathlib import Path

import cv2
import numpy as np

from backend.core.calibration import chuan_hoa_khoang_cach_diem_anh
from backend.services.morphology_extractor import separate_and_count_follicles


def build_follicle_artifacts(
    image: np.ndarray,
    semantic_mask: np.ndarray,
    prefix: str,
    pixel_spacing_mm: float | None = None,
    ambiguous_structure: bool = False,
) -> tuple[dict[str, bytes], dict]:
    """Build binary/instance masks, JSON and alpha QC overlay in memory.

    Input masks are model/annotation masks, never intensity thresholds of the ultrasound.
    Ambiguity is explicit review input, not an inferred O-RADS category. Region labels
    retain the counter's 12-pixel noise cutoff; semantic geometry remains unchanged.
    """
    if not re.fullmatch(r"[A-Za-z0-9_-]+", prefix):
        raise ValueError("Artifact prefix must be a plain filename stem")
    if (
        not isinstance(image, np.ndarray)
        or image.dtype != np.uint8
        or image.size == 0
        or image.ndim not in (2, 3)
        or (image.ndim == 3 and image.shape[2] != 3)
    ):
        raise ValueError("Expected a nonempty grayscale or BGR uint8 source image")
    if (
        not isinstance(semantic_mask, np.ndarray)
        or semantic_mask.ndim != 2
        or semantic_mask.shape != image.shape[:2]
        or not np.isin(semantic_mask, (0, 1, 255)).all()
    ):
        raise ValueError("Mask must be binary and match source image coordinates")
    spacing = chuan_hoa_khoang_cach_diem_anh(pixel_spacing_mm)
    if pixel_spacing_mm is not None and spacing is None:
        raise ValueError("Pixel spacing must be finite and positive when supplied")
    binary = (semantic_mask > 0).astype(np.uint8)
    analysis = separate_and_count_follicles(binary, pixel_spacing_mm=spacing, return_instance_labels=True)
    labels = analysis.pop("instance_labels_np")
    semantic = binary * 255
    base = image if image.ndim == 3 else cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    overlay = base.copy()
    color = np.array([0, 220, 255], dtype=np.float32)
    overlay[binary > 0] = np.round(0.6 * base[binary > 0] + 0.4 * color).astype(np.uint8)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(overlay, contours, -1, (0, 220, 255), 1)
    for item in analysis["items"]:
        center = tuple(round(value) for value in item["center"])
        cv2.putText(overlay, str(item["id"]), center, cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 3)
        cv2.putText(overlay, str(item["id"]), center, cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    names = {
        "semantic_mask": f"{prefix}_mask.png",
        "instance_mask": f"{prefix}_instance.png",
        "overlay": f"{prefix}_overlay.png",
    }
    files: dict[str, bytes] = {}
    for key, array in (("semantic_mask", semantic), ("instance_mask", labels), ("overlay", overlay)):
        encoded, data = cv2.imencode(".png", array)
        if not encoded:
            raise OSError(f"Could not encode {key}")
        files[names[key]] = data.tobytes()
    analysis.update(
        {
            "specification": "SPEC-MED-FOLLICLE-SEG-01",
            "coordinate_space": "decoded-source-image",
            "source_dimensions": [int(image.shape[1]), int(image.shape[0])],
            "calibrated": spacing is not None,
            "pixel_spacing_mm": spacing,
            "overlay_alpha": 0.4,
            "overlay_qc_status": "REQUIRES_VISUAL_REVIEW",
            "roi_status": "REQUIRES_DOCTOR_REVIEW",
            "ambiguity_flags": ["AMBIGUOUS_STRUCTURE"] if ambiguous_structure else [],
            "ambiguity_assessment": "EXPLICIT_REVIEW_INPUT" if ambiguous_structure else "NOT_ASSESSED",
            "research_use_only": True,
            "official_training_eligible": False,
            "minimum_instance_area_px": 12,
            "files": names,
            "sha256": {key: hashlib.sha256(files[name]).hexdigest() for key, name in names.items()},
        }
    )
    files[f"{prefix}_items.json"] = (json.dumps(analysis, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return files, analysis


def export_follicle_artifacts(
    output_dir: Path,
    image: np.ndarray,
    semantic_mask: np.ndarray,
    prefix: str,
    pixel_spacing_mm: float | None = None,
    ambiguous_structure: bool = False,
) -> dict:
    """Write the same artifact bytes used by the runtime bundle builder."""
    files, analysis = build_follicle_artifacts(image, semantic_mask, prefix, pixel_spacing_mm, ambiguous_structure)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, payload in files.items():
        (output_dir / name).write_bytes(payload)
    return analysis
