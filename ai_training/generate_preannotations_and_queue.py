"""Generate structured pseudo-labels & active-learning queue for missing taxonomy tiers.

Strict data hygiene:
- Every generated entry is flagged ``is_pseudo_label=True`` and ``requires_expert_confirmation=True``.
- Never modifies raw ``dataset/`` files and never writes pseudo-labels into official ground truth or test splits.
- Prioritizes high-value / conflicting / uncertain samples for physician review.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.core.vinmec_labels import DANH_SACH_LOP_VINMEC_8  # noqa: E402
from backend.services.assessment_suggestion_service import SUGGESTED_ECHO_FEATURES_BY_LABEL  # noqa: E402
from backend.services.auto_assessment_service import _LUAT  # noqa: E402
from backend.services.image_classifier import image_classifier  # noqa: E402
from backend.services.morphology_extractor import MorphologicalFeatureExtractor  # noqa: E402


def _read_vinmec_list(path: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        fn, cid = s.split()
        out.append({"filename": fn, "class_id": int(cid), "vinmec_label": DANH_SACH_LOP_VINMEC_8[int(cid)]})
    return out


def generate_preannotations(
    max_vinmec_samples: int | None = None,
    max_follicle_samples: int | None = None,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Create pseudo-labels across all eligible non-test images, deduplicated by SHA-256."""
    import hashlib

    out_dir = output_dir or (ROOT / "ai_training/splits/preannotations_20261127")
    out_dir.mkdir(parents=True, exist_ok=True)
    extractor = MorphologicalFeatureExtractor()

    vinmec_train = _read_vinmec_list(ROOT / "dataset/metadata/vinmec_2d_train_cls.txt")
    vinmec_val = _read_vinmec_list(ROOT / "dataset/metadata/vinmec_2d_val_cls.txt")
    vinmec_rows = [(r, "vinmec_2d_train") for r in vinmec_train] + [(r, "vinmec_2d_val") for r in vinmec_val]
    if max_vinmec_samples is not None:
        vinmec_rows = vinmec_rows[:max_vinmec_samples]

    seen_hashes: set[str] = set()
    records: list[dict[str, Any]] = []
    active_learning_queue: list[dict[str, Any]] = []

    for row, src_split in vinmec_rows:
        fn = row["filename"]
        img_path = ROOT / "dataset/2d/images" / fn
        mask_path = ROOT / "dataset/2d/masks" / f"{Path(fn).stem}.PNG"
        if not img_path.is_file() or not mask_path.is_file():
            continue
        digest = hashlib.sha256(img_path.read_bytes()).hexdigest()
        if digest in seen_hashes:
            continue
        seen_hashes.add(digest)
        bgr = cv2.imread(str(img_path), cv2.IMREAD_COLOR)
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        mask = cv2.imread(str(mask_path), cv2.IMREAD_GRAYSCALE)
        if gray is None or mask is None:
            continue
        morph = extractor.extract_features(gray, (mask > 0).astype(np.uint8), pixel_spacing_mm=None)
        acoustic = morph.get("acoustic_profile", {})
        meas = morph.get("measurements", {})
        diag = image_classifier.predict(bgr)

        lbl = row["vinmec_label"]
        luat = _LUAT.get(lbl)
        pseudo_iota = luat[1] if luat else None
        pseudo_echo = list(SUGGESTED_ECHO_FEATURES_BY_LABEL.get(lbl, ()))

        # Heuristic acoustic signals strictly flagged as pseudo-label hints for human annotators
        shadow_idx = acoustic.get("posterior_shadow_index")
        rel_echo = acoustic.get("relative_echogenicity_ratio")
        solid_frac = (acoustic.get("internal_solid_components") or {}).get("solid_fraction", 0.0)
        if shadow_idx is not None and shadow_idx < 0.72 and "Bóng cản âm" not in pseudo_echo:
            pseudo_echo.append("Bóng cản âm")

        # Active learning priority: model abstains or disagrees with source VINMEC label
        pred_lbl = diag.get("suggested_label")
        probs = diag.get("probabilities") or {}
        sorted_p = sorted(probs.values(), reverse=True)
        top_prob = sorted_p[0] if sorted_p else 0.0
        margin = (sorted_p[0] - sorted_p[1]) if len(sorted_p) >= 2 else top_prob
        disagrees = pred_lbl is not None and pred_lbl != lbl
        abstained = diag.get("status") == "ABSTAIN"
        priority = 0.0
        reasons: list[str] = []
        if disagrees:
            priority += 2.0
            reasons.append("model_disagrees_with_source_label")
        if abstained:
            priority += 1.5
            reasons.append("model_abstained_low_margin_or_conf")
        if margin < 0.20:
            priority += 0.5
            reasons.append("low_margin_uncertainty")
        if lbl in ("theca_cell_tumor", "simple_cyst", "high_grade_serous_cystadenocarcinoma", "mucinous_cystadenoma"):
            priority += 1.0
            reasons.append("rare_or_critical_class")
        if solid_frac and solid_frac > 0.15 and lbl == "simple_cyst":
            priority += 1.0
            reasons.append("solid_fraction_conflicts_with_simple_cyst")

        rec = {
            "sample_id": Path(fn).stem,
            "image_sha256": digest,
            "source_split": src_split,
            "image_path": str(img_path.relative_to(ROOT)).replace("\\", "/"),
            "mask_path": str(mask_path.relative_to(ROOT)).replace("\\", "/"),
            "ground_truth_vinmec_label": lbl,
            "is_pseudo_label": True,
            "requires_expert_confirmation": True,
            "pseudo_tier4_iota": pseudo_iota,
            "pseudo_tier5_echo_features": pseudo_echo,
            "pixel_cues": {
                "relative_echogenicity_ratio": rel_echo,
                "posterior_shadow_index": shadow_idx,
                "solid_fraction": solid_frac,
                "lesion_count": morph.get("lesion_count"),
                "area_px": meas.get("area_px"),
            },
            "classifier_prediction": pred_lbl,
            "classifier_top_probability": round(float(top_prob), 4),
            "classifier_margin": round(float(margin), 4),
        }
        records.append(rec)
        if reasons:
            active_learning_queue.append(
                {
                    "priority_score": round(priority, 2),
                    "reasons": reasons,
                    "sample_id": rec["sample_id"],
                    "image_sha256": digest,
                    "source_split": src_split,
                    "image_path": rec["image_path"],
                    "ground_truth_vinmec_label": lbl,
                    "classifier_prediction": pred_lbl,
                    "pseudo_tier4_iota": pseudo_iota,
                    "pseudo_tier5_echo_features": pseudo_echo,
                    "is_pseudo_label": True,
                }
            )

    # Also add ALL non-test follicle-slice pre-annotations (train + val)
    follicle_records: list[dict[str, Any]] = []
    for sp_name, csv_rel in (("train", "dataset/processed_pcos_follicles/splits/train.csv"), ("val", "dataset/processed_pcos_follicles/splits/val.csv")):
        follicle_csv = ROOT / csv_rel
        if not follicle_csv.is_file():
            continue
        with follicle_csv.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        if max_follicle_samples is not None:
            rows = rows[:max_follicle_samples]
        for row in rows:
            inst_path = ROOT / str(row["instance_path"])
            img_p = ROOT / str(row["image_path"])
            if not inst_path.is_file() or not img_p.is_file():
                continue
            digest = hashlib.sha256(img_p.read_bytes()).hexdigest()
            if digest in seen_hashes:
                continue
            seen_hashes.add(digest)
            inst = cv2.imread(str(inst_path), cv2.IMREAD_UNCHANGED)
            if inst is None:
                continue
            ids = [int(v) for v in np.unique(inst) if v > 0]
            areas = [int(np.count_nonzero(inst == i)) for i in ids]
            max_area = max(areas) if areas else 0
            follicle_records.append(
                {
                    "case_id": row["case_id"],
                    "source_split": f"processed_pcos_follicles_{sp_name}",
                    "image_sha256": digest,
                    "image_path": str(row["image_path"]).replace("\\", "/"),
                    "follicle_instance_count": len(ids),
                    "max_follicle_area_px": max_area,
                    "is_pseudo_label": True,
                    "requires_expert_confirmation": True,
                    "pseudo_tier3_morphology": "multiple_follicles" if len(ids) >= 6 else "indeterminate_morphology",
                    "note": "Needs physical mm calibration to distinguish dominant_follicle (>=10-14 mm) and PCOM (>=20 follicles/ovary).",
                }
            )

    # Include the 36 workbook conflict groups in active learning priority queue for expert arbitration
    audit_path = ROOT / "ai_training/splits/dataset_audit_and_quarantine_20261127.json"
    if audit_path.is_file():
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        wb_q = audit.get("workbook_quarantine", {})
        for c_kind, key in (("appears_abnormal_conflict", "appears_abnormal_conflicts"), ("morphology_visible_conflict", "morphology_visible_conflicts")):
            for item in wb_q.get(key, []):
                active_learning_queue.append(
                    {
                        "priority_score": 4.0,
                        "reasons": [c_kind],
                        "sample_id": f"workbook_conflict_{item['image_sha256'][:12]}",
                        "image_sha256": item["image_sha256"],
                        "source_split": f"workbook_{item.get('split')}",
                        "conflicting_rows": item.get("conflicting_rows"),
                        "is_pseudo_label": False,
                        "requires_expert_confirmation": True,
                    }
                )

    active_learning_queue.sort(key=lambda item: (-item["priority_score"], item["sample_id"]))

    preann_path = out_dir / "pseudo_labels_tier4_tier5_20261127.jsonl"
    with preann_path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    al_path = out_dir / "active_learning_priority_queue_20261127.jsonl"
    with al_path.open("w", encoding="utf-8") as fh:
        for item in active_learning_queue:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")

    fol_path = out_dir / "pseudo_labels_follicles_20261127.jsonl"
    with fol_path.open("w", encoding="utf-8") as fh:
        for item in follicle_records:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")

    summary = {
        "is_pseudo_label": True,
        "excluded_from_ground_truth_and_test": True,
        "vinmec_preannotated_samples": len(records),
        "active_learning_flagged_samples": len(active_learning_queue),
        "follicle_preannotated_samples": len(follicle_records),
        "missing_data_only_labels": [
            "non_ovarian_image",
            "corpus_luteum",
            "extraovarian_structure",
            "bilocular",
            "bilocular_solid",
            "hemorrhagic_cyst",
            "papillary_projection",
            "ascites",
            "peritoneal_nodule",
            "color_score_1",
            "color_score_2",
            "color_score_3",
            "color_score_4",
        ],
        "outputs": {
            "tier4_tier5": str(preann_path.relative_to(ROOT)).replace("\\", "/"),
            "active_learning_queue": str(al_path.relative_to(ROOT)).replace("\\", "/"),
            "follicle_cues": str(fol_path.relative_to(ROOT)).replace("\\", "/"),
        },
    }
    (out_dir / "manifest.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(json.dumps(generate_preannotations(), indent=2, ensure_ascii=False))
