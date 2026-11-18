"""
Unit tests for Follicle Dataset Importer & Standardization Engine.
Verifies compliance with SPEC-MED-FOLLICLE-SEG-01 (Semantic/Instance masks, 1:1 coordinates, zero leakage).
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from ai_training.external_dataset_adapters import (
    SUPPORTED_EXTERNAL_DATASETS,
    ExternalUltrasoundAdapter,
)
from ai_training.follicle_dataset_importer import (
    create_patient_aware_splits,
    extract_patient_id_from_filename,
    import_coco_follicle_dataset,
    import_fuid_folder,
    render_polygons_to_masks,
)
from ai_training.mask_mapping import load_verified_mask


def test_registered_dataset_configs():
    """Verify new follicle datasets are properly registered in external adapter."""
    expected_keys = [
        "fuid_xiangya",
        "roboflow_follicles_ranaudio",
        "roboflow_pcos_school",
        "roboflow_follicles_vamsi",
        "roboflow_pcos_mukilans",
    ]
    for key in expected_keys:
        assert key in SUPPORTED_EXTERNAL_DATASETS
        cfg = SUPPORTED_EXTERNAL_DATASETS[key]
        assert cfg.has_pixel_masks is True
        assert "follicle" in cfg.clinical_focus.lower() or "pcos" in cfg.clinical_focus.lower()


def test_render_polygons_to_masks():
    """Verify polygon rendering into binary semantic mask and uint16 instance mask."""
    h, w = 100, 100
    # Create two non-overlapping follicle polygons
    poly1 = [20.0, 20.0, 40.0, 20.0, 40.0, 40.0, 20.0, 40.0]  # Follicle 1
    poly2 = [60.0, 60.0, 80.0, 60.0, 80.0, 80.0, 60.0, 80.0]  # Follicle 2
    tiny_poly = [1.0, 1.0, 2.0, 1.0, 2.0, 2.0]  # Area too small (< 12 px)

    semantic, instance, count = render_polygons_to_masks([poly1, poly2, tiny_poly], height=h, width=w, min_area_px=12)

    assert count == 2
    assert semantic.shape == (h, w)
    assert instance.shape == (h, w)
    assert set(np.unique(semantic)).issubset({0, 255})
    assert set(np.unique(instance)).issubset({0, 1, 2})
    # Follicle 1 center
    assert semantic[30, 30] == 255
    assert instance[30, 30] == 1
    # Follicle 2 center
    assert semantic[70, 70] == 255
    assert instance[70, 70] == 2
    # Background
    assert semantic[0, 0] == 0
    assert instance[0, 0] == 0


def test_polygon_fragments_from_one_annotation_keep_one_instance_id():
    first = [10.0, 10.0, 30.0, 10.0, 30.0, 30.0, 10.0, 30.0]
    second = [60.0, 60.0, 80.0, 60.0, 80.0, 80.0, 60.0, 80.0]

    semantic, instance, count = render_polygons_to_masks([[first, second]], height=100, width=100)

    assert count == 1
    assert semantic[20, 20] == semantic[70, 70] == 255
    assert instance[20, 20] == instance[70, 70] == 1
    assert set(np.unique(instance)) == {0, 1}


def test_filename_alone_does_not_establish_patient_identity():
    assert extract_patient_id_from_filename("case_042_frame_015.png") is None
    assert extract_patient_id_from_filename("patient-108_slice_2.jpg") is None
    assert extract_patient_id_from_filename("PCOS_007_scan.png") is None
    assert extract_patient_id_from_filename("sample_image_test.png") is None


def test_missing_patient_identity_keeps_source_groups_together_and_reports_limit(tmp_path: Path):
    records = [
        {"case_id": "frame_1", "patient_id": None, "source_group_id": "case_a"},
        {"case_id": "frame_2", "patient_id": None, "source_group_id": "case_a"},
        {"case_id": "frame_3", "patient_id": None, "source_group_id": "case_b"},
    ]

    files = create_patient_aware_splits(records, tmp_path / "splits", seed=3)

    manifest = json.loads(Path(files["manifest"]).read_text(encoding="utf-8"))
    assert manifest["split_level"] == "source_group_or_image"
    assert manifest["source_patient_identity_verified"] is False
    split_for_case_a = [
        split
        for split in ("train", "val", "test")
        if any(case_id in Path(files[split]).read_text(encoding="utf-8") for case_id in ("frame_1", "frame_2"))
    ]
    assert len(split_for_case_a) == 1


def test_import_coco_workflow_and_splits(tmp_path: Path):
    """End-to-end test of COCO ingestion, mask generation, split creation, and adapter loading."""
    src_dir = tmp_path / "raw_roboflow"
    src_images = src_dir / "images"
    src_images.mkdir(parents=True)

    # 1. Create a dummy ultrasound test image
    img_h, img_w = 200, 200
    dummy_img = np.full((img_h, img_w), 50, dtype=np.uint8)
    cv2.circle(dummy_img, (60, 60), 20, 10, -1)  # Follicle 1 cavity
    cv2.circle(dummy_img, (140, 140), 25, 10, -1)  # Follicle 2 cavity
    test_img_name = "patient_01_frame_01.png"
    cv2.imwrite(str(src_images / test_img_name), dummy_img)

    # 2. Create COCO annotation JSON
    coco_data = {
        "images": [{"id": 1, "file_name": test_img_name, "width": img_w, "height": img_h}],
        "annotations": [
            {
                "id": 101,
                "image_id": 1,
                "category_id": 1,
                "segmentation": [[40.0, 40.0, 80.0, 40.0, 80.0, 80.0, 40.0, 80.0]],
                "area": 1600.0,
            },
            {
                "id": 102,
                "image_id": 1,
                "category_id": 1,
                "segmentation": [[115.0, 115.0, 165.0, 115.0, 165.0, 165.0, 115.0, 165.0]],
                "area": 2500.0,
            },
            {
                "id": 103,
                "image_id": 1,
                "category_id": 2,
                "segmentation": [[10.0, 10.0, 190.0, 10.0, 190.0, 190.0, 10.0, 190.0]],
                "area": 32400.0,
            },
        ],
        "categories": [{"id": 1, "name": "follicle"}, {"id": 2, "name": "ovary"}],
    }
    coco_json_path = src_dir / "_annotations.coco.json"
    with open(coco_json_path, "w", encoding="utf-8") as f:
        json.dump(coco_data, f)

    # 3. Import dataset
    dest_dir = tmp_path / "processed_roboflow"
    records = import_coco_follicle_dataset(
        coco_json_path=coco_json_path,
        images_dir=src_images,
        output_dir=dest_dir,
        dataset_key="roboflow_follicles_ranaudio",
    )

    assert len(records) == 1
    rec = records[0]
    assert rec["follicle_count"] == 2
    assert Path(rec["image_path"]).is_file()
    assert Path(rec["mask_path"]).is_file()
    assert Path(rec["instance_path"]).is_file()

    # Verify mask properties
    mask = cv2.imread(rec["mask_path"], cv2.IMREAD_GRAYSCALE)
    assert mask is not None
    assert set(np.unique(mask)).issubset({0, 255})
    assert mask.shape == (img_h, img_w)

    # 4. Verify SHA-256 mask mapping compatibility
    _, loaded_mask = load_verified_mask(
        Path(rec["mask_path"]),
        doc_mat_na=lambda p: cv2.imread(p, cv2.IMREAD_GRAYSCALE),
        prefer_binary=False,
    )
    assert loaded_mask.shape == (img_h, img_w)
    assert set(np.unique(loaded_mask)).issubset({0, 1})

    # 5. Test patient-aware splits
    splits_dir = dest_dir / "splits"
    split_files = create_patient_aware_splits(
        records=records,
        output_split_dir=splits_dir,
        train_ratio=1.0,
        val_ratio=0.0,
        test_ratio=0.0,
    )
    assert Path(split_files["train"]).is_file()
    assert Path(split_files["manifest"]).is_file()

    # 6. Test loading into ExternalUltrasoundAdapter
    adapter = ExternalUltrasoundAdapter(
        samples=records,
        khoa_tap_du_lieu="roboflow_follicles_ranaudio",
        kich_thuoc_muc_tieu=(512, 512),
        la_huan_luyen=True,
    )
    assert len(adapter) == 1
    sample = adapter[0]
    assert sample["image"].shape == (1, 512, 512)
    assert sample["mask"].shape == (1, 512, 512)
    assert sample["has_mask"] is True
    assert sample["dataset_name"] == "Follicles Detection (ranaudio)"


def test_import_fuid_folder(tmp_path: Path):
    """Verify importing FUID folder structure."""
    fuid_dir = tmp_path / "raw_fuid" / "case_001"
    fuid_dir.mkdir(parents=True)

    img = np.full((120, 120), 40, dtype=np.uint8)
    mask = np.zeros((120, 120), dtype=np.uint8)
    cv2.circle(mask, (60, 60), 20, 255, -1)

    cv2.imwrite(str(fuid_dir / "frame_001.png"), img)
    cv2.imwrite(str(fuid_dir / "frame_001_mask.png"), mask)

    dest_dir = tmp_path / "processed_fuid"
    records = import_fuid_folder(
        fuid_root_dir=tmp_path / "raw_fuid",
        output_dir=dest_dir,
        stride=1,
        dataset_key="fuid_xiangya",
    )

    assert len(records) == 1
    assert records[0]["patient_id"] is None
    assert records[0]["source_group_id"] == "case_001"
    assert records[0]["follicle_count"] == 1
    assert Path(records[0]["mask_path"]).is_file()
