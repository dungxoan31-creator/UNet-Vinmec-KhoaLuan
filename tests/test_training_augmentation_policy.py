from ai_training.dataset_loader import OvarianUltrasoundDataset


def test_training_augmentation_uses_no_geometric_deformation(tmp_path):
    manifest = tmp_path / "train.csv"
    manifest.write_text("image_path,mask_path,case_id\nimage.png,mask.png,synthetic\n", encoding="utf-8")

    dataset = OvarianUltrasoundDataset(str(manifest), is_train=True, seed=1)

    assert [type(transform).__name__ for transform in dataset.transform.transforms] == [
        "HorizontalFlip",
        "RandomBrightnessContrast",
    ]
