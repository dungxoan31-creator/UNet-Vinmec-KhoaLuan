import csv

import cv2
import numpy as np
import pytest

from ai_training.train_multitask_image_classifier import MultiTaskImageDataset, binary_metrics


def test_dataset_keeps_task_specific_unknown_labels_masked(tmp_path, monkeypatch):
    image_path = tmp_path / "sample.jpg"
    ok, encoded = cv2.imencode(".jpg", np.full((16, 12, 3), 40, dtype=np.uint8))
    assert ok
    image_path.write_bytes(encoded.tobytes())
    csv_path = tmp_path / "train.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=("image_path", "appears_abnormal", "morphology_visible"))
        writer.writeheader()
        writer.writerow({"image_path": "sample.jpg", "appears_abnormal": -1, "morphology_visible": 1})
    monkeypatch.setattr("ai_training.train_multitask_image_classifier.ROOT", tmp_path)

    sample = MultiTaskImageDataset(csv_path, ("appears_abnormal", "morphology_visible"))[0]

    assert tuple(sample["labels"].tolist()) == (-1.0, 1.0)
    assert tuple(sample["image"].shape) == (3, 256, 256)


def test_multitask_dataset_rejects_invalid_label_values(tmp_path):
    csv_path = tmp_path / "train.csv"
    csv_path.write_text("image_path,task\nsample.jpg,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="-1, 0, or 1"):
        MultiTaskImageDataset(csv_path, ("task",))


def test_binary_metrics_report_confusion_and_macro_f1():
    metrics = binary_metrics([0, 0, 1, 1], [0, 1, 1, 1])
    assert metrics["confusion_matrix"] == [[1, 1], [0, 2]]
    assert metrics["macro_f1"] == pytest.approx((2 / 3 + 0.8) / 2)
    assert metrics["class_metrics"]["0"]["recall"] == 0.5
