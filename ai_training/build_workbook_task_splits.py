"""Build reproducible, duplicate-aware splits for the workbook's two labels."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "ai_training" / "splits" / "workbook_multitask_20261118"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
TASKS = {
    "appears_abnormal": {
        "column_hint": "normal or has some abnormality",
        "label_field": "appears_abnormal",
        "class_names": ["Appears normal", "Appears abnormal"],
        "labels": {"appears normal": 0, "appears abnormal": 1},
    },
    "morphology_visible": {
        "column_hint": "visible or not visible",
        "label_field": "morphology_visible",
        "class_names": ["Not-visible", "Visible"],
        "labels": {"not-visible": 0, "visible": 1},
    },
}


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _label(value: Any, mapping: dict[str, int]) -> int:
    return mapping.get(str(value or "Unknown").strip().casefold(), -1)


def _split_groups(groups: list[dict[str, Any]], seed: int) -> None:
    random.Random(seed).shuffle(groups)
    count = len(groups)
    if count == 1:
        groups[0]["split"] = "train"
        return
    train_end = max(1, round(count * 0.8))
    val_count = max(1, round(count * 0.1)) if count >= 3 else 0
    if train_end + val_count >= count:
        train_end = count - val_count - 1
    for index, group in enumerate(groups):
        group["split"] = "train" if index < train_end else "val" if index < train_end + val_count else "test"


def build_task_splits(
    root: Path | str,
    output_dir: Path | str,
    seed: int = 20261118,
) -> dict[str, Any]:
    root = Path(root).resolve()
    output_dir = Path(output_dir)
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"Refusing to overwrite task splits: {output_dir}")

    source_dir = root / "dataset" / "updated train dataset"
    workbook_path = source_dir / "class_label.xlsx"
    images_dir = source_dir / "images"
    if not workbook_path.is_file() or not images_dir.is_dir():
        raise FileNotFoundError("Expected class_label.xlsx and images/ under updated train dataset")

    images_by_name: dict[str, list[Path]] = defaultdict(list)
    for path in images_dir.rglob("*"):
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES:
            images_by_name[path.name.casefold()].append(path)

    workbook = load_workbook(workbook_path, read_only=True, data_only=True)
    sheet = workbook.active
    iterator = sheet.iter_rows(values_only=True)
    headers = [str(value or "").strip() for value in next(iterator, ())]
    normalized_headers = {header.casefold(): index for index, header in enumerate(headers)}
    image_column = next((index for name, index in normalized_headers.items() if name == "imagepath"), None)
    task_columns = {
        task: next(
            (index for name, index in normalized_headers.items() if spec["column_hint"] in name),
            None,
        )
        for task, spec in TASKS.items()
    }
    if image_column is None or any(index is None for index in task_columns.values()):
        workbook.close()
        raise ValueError("Workbook is missing the imagePath or one of the two task columns")

    rows_by_image: dict[Path, list[dict[str, int]]] = defaultdict(list)
    input_rows = unmatched = 0
    for values in iterator:
        input_rows += 1
        raw_path = str(values[image_column] or "").strip().replace("\\", "/")
        candidates = images_by_name.get(Path(raw_path).name.casefold(), [])
        if len(candidates) != 1:
            unmatched += 1
            continue
        rows_by_image[candidates[0].resolve()].append(
            {
                task: _label(values[column] if column < len(values) else None, spec["labels"])
                for task, spec in TASKS.items()
                for column in [task_columns[task]]
            }
        )
    workbook.close()

    records_by_hash: dict[str, list[tuple[Path, dict[str, int]]]] = defaultdict(list)
    for image_path, image_rows in rows_by_image.items():
        digest = _file_sha256(image_path)
        for labels in image_rows:
            records_by_hash[digest].append((image_path, labels))

    duplicate_groups = 0
    conflicts = Counter()
    groups: list[dict[str, Any]] = []
    for digest, occurrences in records_by_hash.items():
        unique_paths = sorted({path for path, _ in occurrences})
        if len(unique_paths) > 1 or len(occurrences) > len(unique_paths):
            duplicate_groups += 1
        merged_labels: dict[str, int] = {}
        for task in TASKS:
            known = {labels[task] for _, labels in occurrences if labels[task] >= 0}
            if len(known) > 1:
                conflicts[task] += 1
                merged_labels[task] = -1
            else:
                merged_labels[task] = next(iter(known), -1)
        if all(value < 0 for value in merged_labels.values()):
            continue
        image_path = unique_paths[0]
        groups.append(
            {
                "sample_id": hashlib.sha256(f"updated train dataset|{digest}".encode()).hexdigest()[:20],
                "source_dataset": "updated train dataset",
                "source_image_id": image_path.stem,
                "source_group_id": digest,
                "patient_id": None,
                "study_id": None,
                "image_path": image_path.relative_to(root).as_posix(),
                "image_hash": digest,
                "image_sha256": digest,
                **merged_labels,
                "quality_flags": "patient_identity_unverified",
            }
        )

    _split_groups(groups, seed)
    output_dir.mkdir(parents=True, exist_ok=True)
    fields = [
        "sample_id",
        "source_dataset",
        "source_image_id",
        "source_group_id",
        "patient_id",
        "study_id",
        "image_path",
        "image_hash",
        "image_sha256",
        "appears_abnormal",
        "morphology_visible",
        "quality_flags",
    ]
    split_counts: dict[str, Any] = {}
    for split in ("train", "val", "test"):
        rows = [dict(group, split=split) for group in groups if group["split"] == split]
        with (output_dir / f"{split}.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields + ["split"])
            writer.writeheader()
            writer.writerows(rows)
        split_counts[split] = {
            "total": len(rows),
            "appears_abnormal": dict(Counter(str(row["appears_abnormal"]) for row in rows)),
            "morphology_visible": dict(Counter(str(row["morphology_visible"]) for row in rows)),
        }

    manifest: dict[str, Any] = {
        "source_dataset": "updated train dataset",
        "source_workbook": workbook_path.relative_to(root).as_posix(),
        "tasks": {
            task: {"label_field": spec["label_field"], "class_names": spec["class_names"], "unknown_value": -1}
            for task, spec in TASKS.items()
        },
        "patient_level_identity_verified": False,
        "split_level": "exact-file-hash groups; patient identity unavailable",
        "seed": seed,
        "input_rows": input_rows,
        "unmatched_or_ambiguous_rows": unmatched,
        "deduplicated_exact_image_groups": duplicate_groups,
        "conflicting_duplicate_labels": dict(conflicts),
        "split_counts": split_counts,
        "image_groups": [dict(group, split=group["split"]) for group in groups],
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--seed", type=int, default=20261118)
    args = parser.parse_args()
    summary = build_task_splits(args.root, args.output_dir, args.seed)
    print(json.dumps({key: value for key, value in summary.items() if key != "image_groups"}, indent=2))


if __name__ == "__main__":
    main()
