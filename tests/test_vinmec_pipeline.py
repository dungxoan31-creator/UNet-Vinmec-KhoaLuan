import csv
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from ai_training.dataset_loader import OvarianUltrasoundDataset
from scripts.prepare_vinmec import prepare_splits


def _pair(root: Path, group: str, stem: str, value: int = 255) -> None:
    thu_muc_anh = root / group / ("train_image" if group == "train" else "image")
    thu_muc_mat_na = root / group / ("train_label/label" if group == "train" else "label/black_write")
    thu_muc_anh.mkdir(parents=True, exist_ok=True)
    thu_muc_mat_na.mkdir(parents=True, exist_ok=True)
    anh = np.full((32, 40), int(stem) + 80, dtype=np.uint8)
    mat_na = np.zeros_like(anh)
    mat_na[5:20, 7:25] = value
    assert cv2.imwrite(str(thu_muc_anh / f"{stem}.JPG"), anh)
    assert cv2.imwrite(str(thu_muc_mat_na / f"{stem}.PNG"), mat_na)


def test_prepare_splits_preserves_source_test_and_writes_image_level_rows(tmp_path):
    for i in range(10):
        _pair(tmp_path, "train", str(i))
    for i in range(3):
        _pair(tmp_path, "test", str(i + 10))
    output = tmp_path / "splits"
    prepare_splits(tmp_path, output, val_fraction=0.2, seed=42)
    rows = {}
    fieldnames = {}
    for name in ("train", "val", "test"):
        with (output / f"{name}.csv").open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            fieldnames[name] = reader.fieldnames
            rows[name] = list(reader)
    assert [len(rows[name]) for name in ("train", "val", "test")] == [8, 2, 3]
    assert {r["case_id"] for r in rows["test"]} == {"10", "11", "12"}
    assert all("patient_id" not in columns for columns in fieldnames.values())
    manifest_data = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest_data["split_level"] == "image-level"
    assert manifest_data["patient_identity_used_for_training"] is False
    assert len({r["image_path"] for group in rows.values() for r in group}) == 13


def test_dataset_preserves_binary_zero_one_mask_and_rejects_missing_mask(tmp_path):
    _pair(tmp_path, "train", "1", value=1)
    manifest = tmp_path / "pairs.csv"
    anh = tmp_path / "train" / "train_image" / "1.JPG"
    mat_na = tmp_path / "train" / "train_label" / "label" / "1.PNG"
    manifest.write_text(f"case_id,image_path,mask_path\n1,{anh},{mat_na}\n", encoding="utf-8")
    sample = OvarianUltrasoundDataset(manifest)[0]
    assert sample["mask"].sum().item() > 0
    assert set(sample["mask"].unique().tolist()) <= {0.0, 1.0}
    assert "patient_id" not in sample
    mat_na.unlink()
    with pytest.raises(FileNotFoundError, match="Mask not found"):
        OvarianUltrasoundDataset(manifest)[0]


def test_dataset_rejects_image_mask_dimension_mismatch(tmp_path):
    _pair(tmp_path, "train", "1")
    manifest = tmp_path / "pairs.csv"
    anh = tmp_path / "train" / "train_image" / "1.JPG"
    mat_na = tmp_path / "train" / "train_label" / "label" / "1.PNG"
    assert cv2.imwrite(str(mat_na), np.zeros((16, 20), dtype=np.uint8))
    manifest.write_text(f"case_id,image_path,mask_path\n1,{anh},{mat_na}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="(?i)image/mask dimensions differ"):
        OvarianUltrasoundDataset(manifest)[0]


def test_dataset_rejects_nonbinary_source_mask_values(tmp_path):
    _pair(tmp_path, "train", "1")
    manifest = tmp_path / "pairs.csv"
    anh = tmp_path / "train" / "train_image" / "1.JPG"
    mat_na = tmp_path / "train" / "train_label" / "label" / "1.PNG"
    assert cv2.imwrite(str(mat_na), np.full((32, 40), 42, dtype=np.uint8))
    manifest.write_text(f"case_id,image_path,mask_path\n1,{anh},{mat_na}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="(?i)non-binary source values"):
        OvarianUltrasoundDataset(manifest)[0]


def test_dataset_reader_rejects_oversized_raster_before_opencv_decode(tmp_path, monkeypatch):
    from PIL import Image

    import ai_training.dataset_loader as dataset_loader

    duong_dan = tmp_path / "oversized.png"
    duong_dan.write_bytes(b"header only")

    class ImageHeader:
        size = (5001, 5000)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(Image, "open", lambda _path: ImageHeader())
    monkeypatch.setattr(
        dataset_loader.cv2,
        "imdecode",
        lambda *_args: pytest.fail("Oversized raster reached OpenCV decode"),
    )

    with pytest.raises(ValueError, match="(?i)decoded image exceeds the pixel limit"):
        dataset_loader.cv2_imread_unicode(str(duong_dan))


def test_dataset_reader_checks_decoded_size_against_the_header(tmp_path, monkeypatch):
    from PIL import Image

    import ai_training.dataset_loader as dataset_loader

    duong_dan = tmp_path / "header-mismatch.png"
    duong_dan.write_bytes(b"fixture")

    class ImageHeader:
        size = (32, 24)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class DecodedImage:
        ndim = 2
        shape = (5000, 5001)

    monkeypatch.setattr(Image, "open", lambda _path: ImageHeader())
    monkeypatch.setattr(dataset_loader.cv2, "imdecode", lambda *_args: DecodedImage())

    with pytest.raises(ValueError, match="(?i)decoded image exceeds the pixel limit"):
        dataset_loader.cv2_imread_unicode(str(duong_dan))
