import json

import pandas as pd
import pytest

from ai_training import train_pcos_classifier as trainer


def test_trainer_refuses_object_presence_manifest(tmp_path, monkeypatch):
    split_dir = tmp_path / "splits"
    split_dir.mkdir()
    (split_dir / "manifest.json").write_text(json.dumps({"task": "ovary_follicle_object_presence"}), encoding="utf-8")
    output_dir = tmp_path / "candidate"
    monkeypatch.setattr(trainer, "ROOT", tmp_path)

    with pytest.raises(ValueError, match="pcos_image_classification"):
        trainer.train_pcos_classifier(split_dir, output_dir)

    assert not output_dir.exists()


def test_classifier_dataset_rejects_undecodable_images(tmp_path, monkeypatch):
    csv_path = tmp_path / "train.csv"
    pd.DataFrame([{"image_path": "missing.jpg", "label": 1}]).to_csv(csv_path, index=False)
    monkeypatch.setattr(trainer, "ROOT", tmp_path)
    dataset = trainer.PCOSImageDataset(csv_path)

    with pytest.raises(ValueError, match="Could not decode labelled training image"):
        dataset[0]


def test_pcos_metrics_include_confusion_and_class_specific_recall():
    metrics = trainer.classification_metrics([0, 0, 1, 1], [0, 1, 1, 1], [0.1, 0.8, 0.6, 0.9])

    assert metrics["confusion_matrix"] == [[1, 1], [0, 2]]
    assert metrics["macro_f1"] == pytest.approx((2 / 3 + 0.8) / 2)
    assert metrics["class_metrics"]["Normal"]["recall"] == 0.5
