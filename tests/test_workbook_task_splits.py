import csv
import hashlib
import json

import cv2
import numpy as np
from openpyxl import Workbook

from ai_training import build_workbook_task_splits as builder


def _write_image(path, pixel=20):
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, data = cv2.imencode(".jpg", np.full((12, 16, 3), pixel, dtype=np.uint8))
    assert ok
    path.write_bytes(data.tobytes())


def _write_workbook(path, rows):
    book = Workbook()
    sheet = book.active
    sheet.append(
        (
            "imagePath",
            "Class label (whether the ultrasound images appears normal or has some abnormality)",
            "Class label (whether polycsytic ovary is visible or not visible)",
        )
    )
    for row in rows:
        sheet.append(row)
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)


def test_workbook_tasks_are_separate_unknowns_are_masked_and_duplicates_stay_grouped(tmp_path):
    root = tmp_path / "project"
    images = root / "dataset" / "updated train dataset" / "images"
    _write_image(images / "normal.jpg", 20)
    _write_image(images / "abnormal.jpg", 80)
    (images / "abnormal-copy.jpg").write_bytes((images / "abnormal.jpg").read_bytes())
    _write_image(images / "unknown.jpg", 120)
    _write_workbook(
        root / "dataset" / "updated train dataset" / "class_label.xlsx",
        [
            ("normal.jpg", "Appears normal", "Not-visible"),
            ("abnormal.jpg", "Appears abnormal", "Visible"),
            ("abnormal-copy.jpg", "Appears abnormal", "Visible"),
            ("unknown.jpg", "Unknown", "Visible"),
            ("missing.jpg", "Appears abnormal", "Not-visible"),
        ],
    )

    output_dir = tmp_path / "splits"
    summary = builder.build_task_splits(root, output_dir, seed=7)

    rows = []
    for split in ("train", "val", "test"):
        with (output_dir / f"{split}.csv").open(newline="", encoding="utf-8") as stream:
            rows.extend(csv.DictReader(stream))
    unknown = next(row for row in rows if row["image_path"].endswith("unknown.jpg"))

    assert unknown["appears_abnormal"] == "-1"
    assert unknown["morphology_visible"] == "1"
    assert "label" not in unknown
    assert summary["unmatched_or_ambiguous_rows"] == 1
    assert summary["deduplicated_exact_image_groups"] == 1
    assert summary["patient_level_identity_verified"] is False

    duplicate_splits = {
        row["split"]
        for row in summary["image_groups"]
        if row["image_hash"] == hashlib.sha256((images / "abnormal.jpg").read_bytes()).hexdigest()
    }
    assert len(duplicate_splits) == 1
    assert json.loads((output_dir / "manifest.json").read_text())["tasks"].keys() == {
        "appears_abnormal",
        "morphology_visible",
    }
