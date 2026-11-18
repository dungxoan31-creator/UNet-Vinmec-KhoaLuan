import csv
import json
from pathlib import Path

import cv2
import numpy as np
from openpyxl import Workbook

from scripts.audit_local_ovarian_datasets import audit_dataset


def _image(path: Path, value: int = 20) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, encoded = cv2.imencode(".jpg", np.full((8, 9, 3), value, dtype=np.uint8))
    assert ok
    path.write_bytes(encoded.tobytes())


def _classes(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_object_presence_is_not_converted_to_pcos_and_exact_split_duplicates_are_reported(
    tmp_path,
):
    root = tmp_path
    object_dir = root / "dataset" / "pcos-over-segmentasyon.v4i.multiclass" / "train"
    _image(object_dir / "object.jpg")
    _classes(
        object_dir / "_classes.csv",
        [{"filename": "object.jpg", "follicle": 1, "ovary": 1}],
    )

    disease_root = root / "dataset" / "PCOS DETECTION.v1i.multiclass"
    for split, filename in (("train", "train.jpg"), ("test", "test.jpg")):
        _image(disease_root / split / filename, value=80)
        _classes(
            disease_root / split / "_classes.csv",
            [{"filename": filename, "normal": 0, "pcos": 1}],
        )

    result = audit_dataset(root)
    object_record = next(row for row in result["manifest"] if row["source_image_id"] == "object")
    assert object_record["task"] == "object_presence_classification"
    assert object_record["label"] == {"follicle_present": 1, "ovary_present": 1}
    assert object_record["patient_id"] is None
    assert object_record["image_hash"] == object_record["image_sha256"]
    assert object_record["decoded_image_sha256"]
    assert object_record["perceptual_hash"]
    assert isinstance(object_record["quality_flags"], list)
    assert result["quality"]["exact_duplicate_split_conflicts"] == 1


def test_unknown_and_unmatched_workbook_rows_remain_unknown(tmp_path):
    base = tmp_path / "dataset" / "updated train dataset"
    _image(base / "images" / "known.jpg")
    book = Workbook()
    sheet = book.active
    sheet.append(("imagePath", "Class label whether normal or abnormal", "Class label whether visible"))
    sheet.append(("known.jpg", "Unknown", "Visible"))
    sheet.append(("missing.jpg", "Appears abnormal", "Not-visible"))
    base.mkdir(parents=True, exist_ok=True)
    book.save(base / "class_label.xlsx")

    result = audit_dataset(tmp_path)
    rows = [row for row in result["manifest"] if row["source_dataset"] == "updated train dataset"]
    unknown = next(row for row in rows if row["task"] == "appearance_abnormality_classification")
    missing = next(row for row in rows if row["source_image_id"] == "missing")
    assert unknown["label"] == "Unknown"
    assert unknown["annotation_status"] == "unknown_label"
    assert missing["image_path"] is None
    assert missing["annotation_status"] == "missing_image"


def test_duplicate_2d_masks_are_not_silently_selected(tmp_path):
    base = tmp_path / "dataset" / "2d"
    _image(base / "images" / "image_1.jpg")
    for name in ("mask_1.png", "mask_1_binary.png"):
        path = base / "masks" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        ok, encoded = cv2.imencode(".png", np.ones((8, 9), dtype=np.uint8) * 255)
        assert ok
        path.write_bytes(encoded.tobytes())

    result = audit_dataset(tmp_path)
    row = next(row for row in result["manifest"] if row["source_dataset"] == "2d")
    assert row["mask_path"] is None
    assert row["annotation_status"] == "ambiguous_mask_mapping"


def test_processed_instance_mask_must_match_source_image_geometry(tmp_path):
    base = tmp_path / "dataset" / "processed_pcos_follicles"
    image = base / "images" / "sample.jpg"
    _image(image)
    semantic = base / "masks" / "sample.png"
    semantic.parent.mkdir(parents=True, exist_ok=True)
    ok, encoded = cv2.imencode(".png", np.ones((7, 9), dtype=np.uint8) * 255)
    assert ok
    semantic.write_bytes(encoded.tobytes())
    instance = base / "instances" / "sample.png"
    instance.parent.mkdir(parents=True, exist_ok=True)
    mask = np.zeros((8, 9), dtype=np.uint16)
    mask[1:3, 1:3] = 1
    mask[4:6, 4:6] = 2
    ok, encoded = cv2.imencode(".png", mask)
    assert ok
    instance.write_bytes(encoded.tobytes())
    split = base / "splits"
    split.mkdir()
    with (split / "train.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=("case_id", "image_path", "mask_path", "instance_path", "follicle_count"),
        )
        writer.writeheader()
        writer.writerow(
            {
                "case_id": "sample-case",
                "image_path": image.relative_to(tmp_path).as_posix(),
                "mask_path": semantic.relative_to(tmp_path).as_posix(),
                "instance_path": instance.relative_to(tmp_path).as_posix(),
                "follicle_count": 2,
            }
        )

    result = audit_dataset(tmp_path)
    row = next(row for row in result["manifest"] if row["source_dataset"] == "processed_pcos_follicles")
    assert row["annotation_status"] == "mask_shape_mismatch"
    assert result["quality"]["processed_follicle_masks"]["shape_mismatches"] == 1
    assert result["quality"]["datasets"]["processed_pcos_follicles"]["source_splits"] == {"train": 1}


def test_processed_semantic_mask_must_equal_instance_union(tmp_path):
    base = tmp_path / "dataset" / "processed_pcos_follicles"
    image = base / "images" / "sample.jpg"
    _image(image)
    semantic_path = base / "masks" / "sample.png"
    instance_path = base / "instances" / "sample.png"
    semantic_path.parent.mkdir(parents=True)
    instance_path.parent.mkdir(parents=True)
    semantic = np.full((8, 9), 255, dtype=np.uint8)
    instances = np.zeros((8, 9), dtype=np.uint16)
    instances[2:5, 2:5] = 1
    assert cv2.imwrite(str(semantic_path), semantic)
    assert cv2.imwrite(str(instance_path), instances)
    splits = base / "splits"
    splits.mkdir()
    with (splits / "train.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=("case_id", "image_path", "mask_path", "instance_path", "follicle_count"),
        )
        writer.writeheader()
        writer.writerow(
            {
                "case_id": "sample",
                "image_path": image.relative_to(tmp_path).as_posix(),
                "mask_path": semantic_path.relative_to(tmp_path).as_posix(),
                "instance_path": instance_path.relative_to(tmp_path).as_posix(),
                "follicle_count": 1,
            }
        )

    result = audit_dataset(tmp_path)

    assert result["quality"]["processed_follicle_masks"]["semantic_instance_union_mismatches"] == 1


def test_exact_duplicate_with_conflicting_disease_labels_is_reported(tmp_path):
    disease = tmp_path / "dataset" / "PCOS DETECTION.v1i.multiclass" / "train"
    folder = tmp_path / "dataset" / "PCOS image classification.v1i.folder" / "train"
    _image(disease / "pcos.jpg", value=100)
    _image(folder / "Normal" / "normal.jpg", value=100)
    _classes(
        disease / "_classes.csv",
        [{"filename": "pcos.jpg", "normal": 0, "pcos": 1}],
    )

    result = audit_dataset(tmp_path)

    assert result["quality"]["exact_duplicate_label_conflicts"] == 1


def test_decoded_pixel_duplicates_across_splits_are_reported(tmp_path):
    base = tmp_path / "dataset" / "PCOS DETECTION.v1i.multiclass"
    image = np.full((12, 14, 3), 130, dtype=np.uint8)
    for split, compression in (("train", 1), ("test", 9)):
        folder = base / split
        folder.mkdir(parents=True)
        ok, encoded = cv2.imencode(".png", image, [cv2.IMWRITE_PNG_COMPRESSION, compression])
        assert ok
        (folder / f"{split}.png").write_bytes(encoded.tobytes())
        _classes(
            folder / "_classes.csv",
            [{"filename": f"{split}.png", "normal": 0, "pcos": 1}],
        )

    result = audit_dataset(tmp_path)

    assert result["quality"]["exact_duplicate_groups"] == 0
    assert result["quality"]["decoded_image_duplicate_groups"] == 1
    assert result["quality"]["decoded_duplicate_split_conflicts"] == 1


def test_large_coco_follicle_area_is_flagged_for_review_not_relabelled(tmp_path):
    split = tmp_path / "dataset" / "pcos-over-segmentasyon.v4i.coco-segmentation" / "train"
    _image(split / "sample.jpg")
    (split / "_annotations.coco.json").write_text(
        json.dumps(
            {
                "images": [{"id": 1, "file_name": "sample.jpg", "width": 9, "height": 8}],
                "categories": [{"id": 1, "name": "follicle"}],
                "annotations": [
                    {
                        "id": 2,
                        "image_id": 1,
                        "category_id": 1,
                        "area": 25000,
                        "segmentation": [[0, 0, 8, 0, 8, 7, 0, 7]],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    result = audit_dataset(tmp_path)
    row = next(row for row in result["manifest"] if row["source_dataset"].endswith("coco-segmentation"))

    assert row["task"] == "ovary_follicle_instance_segmentation"
    assert "large_follicle_area_review" in row["quality_flags"]
    assert result["quality"]["coco_annotation_quality"]["train"]["large_follicle_area_review"] == 1
