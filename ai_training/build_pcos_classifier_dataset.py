"""Build label-isolated PCOS classification and ovary/follicle presence splits.

Only the two diagnosis-labelled sources feed the PCOS task. The multiclass
follicle/ovary export is kept as a separate object-presence task.
"""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

OUT_DIR = ROOT / "ai_training" / "splits" / "pcos_classification_verified_20261118"
OBJECT_PRESENCE_OUT_DIR = ROOT / "ai_training" / "splits" / "ovary_follicle_presence_20261118"


def load_pcos_detection() -> dict[str, list[dict[str, Any]]]:
    base = ROOT / "dataset" / "PCOS DETECTION.v1i.multiclass"
    records: dict[str, list[dict[str, Any]]] = {"train": [], "val": [], "test": []}
    split_map = {"train": "train", "val": "valid", "test": "test"}

    for split_key, folder_name in split_map.items():
        csv_file = base / folder_name / "_classes.csv"
        if not csv_file.is_file():
            continue
        with csv_file.open(newline="", encoding="utf-8-sig") as stream:
            rows = csv.DictReader(stream)
            for row in rows:
                fname = str(row["filename"]).strip()
                img_path = base / folder_name / fname
                if not img_path.is_file():
                    raise FileNotFoundError(f"Labelled image is missing: {img_path}")
                try:
                    normal, pcos = int(row["normal"]), int(row["pcos"])
                except (KeyError, TypeError, ValueError) as exc:
                    raise ValueError("PCOS detection rows require binary normal and pcos labels") from exc
                if normal not in (0, 1) or pcos not in (0, 1) or normal + pcos != 1:
                    raise ValueError("normal and pcos disease labels must be complementary binary values")
                label = pcos
                records[split_key].append(
                    {
                        "image_path": str(img_path.relative_to(ROOT)).replace("\\", "/"),
                        "label": label,
                        "label_name": "PCOS" if label == 1 else "Normal",
                        "source": "pcos_detection_multiclass",
                    }
                )
    return records


def load_pcos_folder() -> dict[str, list[dict[str, Any]]]:
    base = ROOT / "dataset" / "PCOS image classification.v1i.folder"
    records: dict[str, list[dict[str, Any]]] = {"train": [], "val": [], "test": []}
    split_map = {"train": "train", "val": "valid", "test": "test"}

    for split_key, folder_name in split_map.items():
        sdir = base / folder_name
        if not sdir.is_dir():
            continue
        for class_name, label in [("Normal", 0), ("PCOS", 1)]:
            cdir = sdir / class_name
            if not cdir.is_dir():
                continue
            for img_path in cdir.glob("*.*"):
                if img_path.suffix.lower() in [".jpg", ".jpeg", ".png", ".bmp"]:
                    records[split_key].append(
                        {
                            "image_path": str(img_path.relative_to(ROOT)).replace("\\", "/"),
                            "label": label,
                            "label_name": class_name,
                            "source": "pcos_image_classification_folder",
                        }
                    )
    return records


def load_pcos_over_segmentasyon() -> dict[str, list[dict[str, Any]]]:
    base = ROOT / "dataset" / "pcos-over-segmentasyon.v4i.multiclass"
    records: dict[str, list[dict[str, Any]]] = {"train": [], "val": [], "test": []}
    split_map = {"train": "train", "val": "valid", "test": "test"}

    for split_key, folder_name in split_map.items():
        csv_file = base / folder_name / "_classes.csv"
        if not csv_file.is_file():
            continue
        with csv_file.open(newline="", encoding="utf-8-sig") as stream:
            rows = csv.DictReader(stream)
            for row in rows:
                fname = str(row["filename"]).strip()
                img_path = base / folder_name / fname
                if not img_path.is_file():
                    continue
                try:
                    follicle = int(row["follicle"])
                    ovary = int(row["ovary"])
                except (KeyError, TypeError, ValueError) as exc:
                    raise ValueError("Object-presence rows require binary follicle and ovary labels") from exc
                if follicle not in (0, 1) or ovary not in (0, 1):
                    raise ValueError("follicle and ovary presence labels must be binary")
                records[split_key].append(
                    {
                        "image_path": str(img_path.relative_to(ROOT)).replace("\\", "/"),
                        "follicle_present": follicle,
                        "ovary_present": ovary,
                        "source": "pcos_over_segmentasyon_multiclass",
                    }
                )
    return records


def _without_exact_duplicate_leakage(
    records_by_split: dict[str, list[dict[str, Any]]], root: Path
) -> tuple[dict[str, list[dict[str, Any]]], int, int]:
    groups: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    for split, records in records_by_split.items():
        for record in records:
            image_path = root / record["image_path"]
            digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
            record["image_sha256"] = digest
            groups[digest].append((split, record))

    safe: dict[str, list[dict[str, Any]]] = {split: [] for split in records_by_split}
    quarantined_groups = duplicate_groups = 0
    target_fields = ("label", "follicle_present", "ovary_present")
    for occurrences in groups.values():
        if len(occurrences) > 1:
            duplicate_groups += 1
        splits = {split for split, _ in occurrences}
        labels = {tuple(record.get(field) for field in target_fields) for _, record in occurrences}
        if len(splits) > 1 or len(labels) > 1:
            quarantined_groups += 1
            continue
        safe[occurrences[0][0]].append(occurrences[0][1])
    return safe, duplicate_groups, quarantined_groups


def _write_task_splits(
    output_dir: Path,
    records_by_split: dict[str, list[dict[str, Any]]],
    fields: list[str],
    task: str,
    task_specs: dict[str, Any],
    duplicate_groups: int,
    quarantined_groups: int,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {
        "task": task,
        "tasks": task_specs,
        "patient_level_identity_verified": False,
        "split_level": "source-provided image split; patient identity unavailable",
        "exact_duplicate_groups": duplicate_groups,
        "quarantined_cross_split_or_conflicting_label_groups": quarantined_groups,
        "splits": {},
    }
    for split, records in records_by_split.items():
        with (output_dir / f"{split}.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(records)
        summary["splits"][split] = {
            "total": len(records),
            "source_counts": dict(Counter(record["source"] for record in records)),
        }
    (output_dir / "manifest.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


def main():
    for output_dir in (OUT_DIR, OBJECT_PRESENCE_OUT_DIR):
        if output_dir.exists() and any(output_dir.iterdir()):
            raise FileExistsError(f"Refusing to overwrite existing dataset outputs: {output_dir}")

    rec_det = load_pcos_detection()
    rec_fol = load_pcos_folder()
    rec_presence = load_pcos_over_segmentasyon()
    disease, disease_dups, disease_quarantined = _without_exact_duplicate_leakage(
        {split: rec_det[split] + rec_fol[split] for split in ("train", "val", "test")},
        ROOT,
    )
    presence, presence_dups, presence_quarantined = _without_exact_duplicate_leakage(rec_presence, ROOT)

    _write_task_splits(
        OUT_DIR,
        disease,
        ["image_path", "label", "label_name", "source", "image_sha256"],
        "pcos_image_classification",
        {"label": {"label_field": "label", "class_names": ["Normal", "PCOS"], "unknown_value": -1}},
        disease_dups,
        disease_quarantined,
    )
    _write_task_splits(
        OBJECT_PRESENCE_OUT_DIR,
        presence,
        ["image_path", "follicle_present", "ovary_present", "source", "image_sha256"],
        "ovary_follicle_object_presence",
        {
            "follicle_present": {
                "label_field": "follicle_present",
                "class_names": ["Absent", "Present"],
                "unknown_value": -1,
            },
            "ovary_present": {
                "label_field": "ovary_present",
                "class_names": ["Absent", "Present"],
                "unknown_value": -1,
            },
        },
        presence_dups,
        presence_quarantined,
    )
    logger.info("Wrote verified task splits to %s and %s", OUT_DIR, OBJECT_PRESENCE_OUT_DIR)


if __name__ == "__main__":
    main()
