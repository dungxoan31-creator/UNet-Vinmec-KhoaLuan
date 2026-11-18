import csv
from pathlib import Path

from ai_training import build_pcos_classifier_dataset as builder


def _write_classes(path: Path, row: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)


def test_object_presence_labels_are_not_written_as_pcos_labels(tmp_path, monkeypatch):
    root = tmp_path / "project"
    data = root / "dataset" / "pcos-over-segmentasyon.v4i.multiclass" / "train"
    data.mkdir(parents=True)
    (data / "sample.jpg").write_bytes(b"image")
    _write_classes(
        data / "_classes.csv",
        {"filename": "sample.jpg", "follicle": 1, "ovary": 1},
    )
    monkeypatch.setattr(builder, "ROOT", root)
    monkeypatch.setattr(builder, "OUT_DIR", tmp_path / "pcos-classification")
    monkeypatch.setattr(builder, "OBJECT_PRESENCE_OUT_DIR", tmp_path / "object-presence", raising=False)

    builder.main()

    with (tmp_path / "pcos-classification" / "train.csv").open(newline="", encoding="utf-8") as stream:
        disease_rows = list(csv.DictReader(stream))
    with (tmp_path / "object-presence" / "train.csv").open(newline="", encoding="utf-8") as stream:
        presence_rows = list(csv.DictReader(stream))

    assert disease_rows == []
    assert len(presence_rows) == 1
    assert presence_rows[0]["ovary_present"] == "1"
    assert presence_rows[0]["follicle_present"] == "1"
    assert "label" not in presence_rows[0]


def test_direct_disease_labels_must_be_complementary(tmp_path, monkeypatch):
    root = tmp_path / "project"
    data = root / "dataset" / "PCOS DETECTION.v1i.multiclass" / "train"
    data.mkdir(parents=True)
    (data / "sample.jpg").write_bytes(b"image")
    _write_classes(
        data / "_classes.csv",
        {"filename": "sample.jpg", "normal": 1, "pcos": 1},
    )
    monkeypatch.setattr(builder, "ROOT", root)

    try:
        builder.load_pcos_detection()
    except ValueError as exc:
        assert "complementary" in str(exc)
    else:
        raise AssertionError("inconsistent disease labels must not be converted to a class")


def test_exact_duplicate_images_across_source_splits_are_quarantined(tmp_path, monkeypatch):
    root = tmp_path / "project"
    base = root / "dataset" / "PCOS DETECTION.v1i.multiclass"
    for split, filename in (("train", "train.jpg"), ("test", "test.jpg")):
        folder = base / split
        folder.mkdir(parents=True)
        (folder / filename).write_bytes(b"same exact image")
        _write_classes(
            folder / "_classes.csv",
            {"filename": filename, "normal": 0, "pcos": 1},
        )
    monkeypatch.setattr(builder, "ROOT", root)
    monkeypatch.setattr(builder, "OUT_DIR", tmp_path / "pcos-classification")
    monkeypatch.setattr(builder, "OBJECT_PRESENCE_OUT_DIR", tmp_path / "object-presence", raising=False)

    builder.main()

    for split in ("train", "test"):
        with (tmp_path / "pcos-classification" / f"{split}.csv").open(newline="", encoding="utf-8") as stream:
            assert list(csv.DictReader(stream)) == []
    summary = (tmp_path / "pcos-classification" / "manifest.json").read_text(encoding="utf-8")
    assert '"quarantined_cross_split_or_conflicting_label_groups": 1' in summary
