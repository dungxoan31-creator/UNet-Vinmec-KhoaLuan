import json

import cv2
import numpy as np

from ai_training.import_pcos_ovaries import build_ovary_dataset


def test_ovary_import_uses_active_ovary_category_only(tmp_path):
    root = tmp_path / "project"
    source = root / "dataset" / "pcos-over-segmentasyon.v4i.coco-segmentation" / "train"
    source.mkdir(parents=True)
    image = np.full((40, 40, 3), 70, dtype=np.uint8)
    assert cv2.imwrite(str(source / "sample.jpg"), image)
    coco = {
        "images": [{"id": 7, "file_name": "sample.jpg", "width": 40, "height": 40}],
        "categories": [
            {"id": 0, "name": "ovary"},
            {"id": 1, "name": "follicle"},
            {"id": 2, "name": "ovary"},
        ],
        "annotations": [
            {"id": 1, "image_id": 7, "category_id": 1, "segmentation": [[2, 2, 8, 2, 8, 8, 2, 8]]},
            {"id": 2, "image_id": 7, "category_id": 2, "segmentation": [[10, 10, 30, 10, 30, 30, 10, 30]]},
        ],
    }
    (source / "_annotations.coco.json").write_text(json.dumps(coco), encoding="utf-8")
    output = root / "ai_training" / "derived_ovaries"

    manifest = build_ovary_dataset(root, output)

    rows = (output / "train.csv").read_text(encoding="utf-8-sig").splitlines()
    assert len(rows) == 2
    row = json.loads((output / "manifest.json").read_text(encoding="utf-8"))["records"][0]
    mask = cv2.imread(str(root / row["mask_path"]), cv2.IMREAD_GRAYSCALE)
    assert row["patient_id"] is None
    assert row["category_id"] == 2
    assert mask[20, 20] == 255
    assert mask[4, 4] == 0
    assert manifest["split_counts"]["train"] == 1
