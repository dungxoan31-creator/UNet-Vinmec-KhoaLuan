import json

import cv2
import numpy as np
import pytest

from backend.services.follicle_artifacts import build_follicle_artifacts, export_follicle_artifacts
from backend.services.morphology_extractor import separate_and_count_follicles, separate_and_count_follicles_gradient


@pytest.mark.parametrize("gradient", [False, True])
def test_instance_image_ids_and_diameters_match_spatially_sorted_items(gradient):
    mask = np.zeros((100, 130), dtype=np.uint8)
    # First raster component starts higher, but the smaller left component sorts first.
    cv2.circle(mask, (95, 23), 15, 255, -1)
    cv2.circle(mask, (24, 20), 5, 255, -1)
    function = separate_and_count_follicles_gradient if gradient else separate_and_count_follicles
    kwargs = {"img_gray": mask} if gradient else {}
    result = function(mask, return_instance_labels=True, **kwargs)
    labels = result["instance_labels_np"]
    assert labels.shape == mask.shape and labels.dtype == np.uint16
    assert np.array_equal(labels > 0, mask > 0)
    assert result["count"] == 2
    for item, diameter in zip(result["items"], result["diameters_px"], strict=True):
        ys, xs = np.nonzero(labels == item["id"])
        assert len(xs) == item["area_px"]
        assert [round(float(xs.mean()), 1), round(float(ys.mean()), 1)] == item["center"]
        assert round(diameter, 2) == item["diameter_px"]


@pytest.mark.parametrize("gradient", [False, True])
def test_empty_optional_label_image_and_default_json_compatibility(gradient):
    mask = np.zeros((31, 47), dtype=np.uint8)
    function = separate_and_count_follicles_gradient if gradient else separate_and_count_follicles
    kwargs = {"img_gray": mask} if gradient else {}
    result = function(mask, return_instance_labels=True, **kwargs)
    assert result["instance_labels_np"].dtype == np.uint16
    assert not result["instance_labels_np"].any()
    assert "instance_labels_np" not in function(mask, **kwargs)
    json.dumps(function(mask, **kwargs))


def test_export_preserves_source_coordinates_binary_masks_small_regions_and_uncalibrated_status(tmp_path):
    image = np.full((61, 93, 3), 85, dtype=np.uint8)
    mask = np.zeros(image.shape[:2], dtype=np.uint8)
    cv2.circle(mask, (22, 18), 2, 1, -1)  # 13 pixels: survives the configured 12 px cutoff.
    cv2.ellipse(mask, (65, 37), (14, 7), 20, 0, 360, 1, -1)
    result = export_follicle_artifacts(tmp_path, image, mask, prefix="case")
    semantic = cv2.imread(str(tmp_path / "case_mask.png"), cv2.IMREAD_UNCHANGED)
    instances = cv2.imread(str(tmp_path / "case_instance.png"), cv2.IMREAD_UNCHANGED)
    metadata = json.loads((tmp_path / "case_items.json").read_text())
    assert semantic.dtype == np.uint8 and set(np.unique(semantic)) == {0, 255}
    assert np.array_equal(semantic > 0, mask > 0)
    assert instances.dtype == np.uint16 and instances.shape == mask.shape
    assert result["count"] == len(metadata["items"]) == 2
    assert metadata["coordinate_space"] == "decoded-source-image"
    assert metadata["region_semantics"] == "UNCONFIRMED"
    assert metadata["calibrated"] is False
    assert metadata["count_in_range"] is None
    assert all(item["diameter_mm"] is None and item["in_pcos_range"] is None for item in metadata["items"])
    assert metadata["overlay_alpha"] == 0.4
    assert metadata["overlay_qc_status"] == "REQUIRES_VISUAL_REVIEW"


def test_explicit_ambiguity_is_flagged_without_assigning_diagnosis(tmp_path):
    image = np.zeros((20, 30, 3), dtype=np.uint8)
    mask = np.zeros((20, 30), dtype=np.uint8)
    mask[4:10, 4:10] = 255
    result = export_follicle_artifacts(tmp_path, image, mask, prefix="review", ambiguous_structure=True)
    assert result["ambiguity_flags"] == ["AMBIGUOUS_STRUCTURE"]
    assert result["region_semantics"] == "UNCONFIRMED"
    assert "diagnosis" not in result


@pytest.mark.parametrize("failure", ["shape", "gray", "prefix"])
def test_invalid_exports_fail_before_writing(tmp_path, failure):
    image = np.zeros((20, 30, 3), dtype=np.uint8)
    mask = np.zeros((20, 30), dtype=np.uint8)
    prefix = "case"
    if failure == "shape":
        mask = mask[:10]
    elif failure == "gray":
        mask[5, 5] = 127
    else:
        prefix = "../escape"
    with pytest.raises(ValueError):
        export_follicle_artifacts(tmp_path, image, mask, prefix=prefix)
    assert not list(tmp_path.iterdir())


def test_memory_bundle_matches_disk_exports_and_json_hashes(tmp_path):
    import hashlib

    image = np.full((40, 70, 3), 100, dtype=np.uint8)
    mask = np.zeros(image.shape[:2], dtype=np.uint8)
    mask[10:20, 20:35] = 255
    files, analysis = build_follicle_artifacts(image, mask, prefix="sample")
    assert set(files) == {"sample_mask.png", "sample_instance.png", "sample_overlay.png", "sample_items.json"}
    assert not list(tmp_path.iterdir())
    disk_analysis = export_follicle_artifacts(tmp_path, image, mask, prefix="sample")
    assert analysis == disk_analysis == json.loads(files["sample_items.json"])
    for name, payload in files.items():
        assert (tmp_path / name).read_bytes() == payload
    for key, digest in analysis["sha256"].items():
        assert hashlib.sha256(files[analysis["files"][key]]).hexdigest() == digest
