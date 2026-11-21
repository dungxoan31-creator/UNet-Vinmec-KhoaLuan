"""Tests for opt-in gradient-guided follicle separation and watershed."""

import cv2
import numpy as np

from backend.services.morphology_extractor import (
    separate_and_count_follicles,
    separate_and_count_follicles_gradient,
)


def _create_synthetic_two_follicles_with_septum() -> tuple[np.ndarray, np.ndarray]:
    """
    Creates a 100x100 synthetic ultrasound image with two anechoic (dark, ~20) follicles
    separated by a thin hyperechoic (bright, ~200) septum, with surrounding stroma (~100).
    Returns (img_gray, binary_mask).
    """
    img = np.full((100, 100), 100, dtype=np.uint8)
    mat_na = np.zeros((100, 100), dtype=np.uint8)

    # Left follicle (center (50, 30), radius 16)
    yy, xx = np.ogrid[:100, :100]
    left_dist = np.sqrt((yy - 50) ** 2 + (xx - 30) ** 2)
    right_dist = np.sqrt((yy - 50) ** 2 + (xx - 70) ** 2)

    left_follicle = left_dist <= 18
    right_follicle = right_dist <= 18

    # Both follicles are anechoic
    img[left_follicle] = 25
    img[right_follicle] = 25

    # Combined mask (e.g. segmentation model segmented both together across the thin 4px bridge)
    mat_na[left_follicle | right_follicle] = 1
    # Bridge between them (x from 45 to 55, y from 47 to 53)
    mat_na[47:54, 45:56] = 1

    # In the image, the septum between them is bright hyperechoic tissue
    img[45:56, 48:52] = 210

    return img, mat_na


def test_baseline_separate_and_count_follicles_unchanged():
    """Baseline function signature and return schema must remain identical."""
    img_gray, mat_na = _create_synthetic_two_follicles_with_septum()
    res = separate_and_count_follicles(mat_na, pixel_spacing_mm=None)
    assert "count" in res
    assert "diameters_px" in res
    assert "items" in res
    assert res["count_in_range"] is None
    assert res["diameters_mm"] is None
    assert res.get("gradient_guided") is None or res.get("gradient_guided") is False


def test_gradient_watershed_with_gray_image():
    """Gradient-guided watershed separates touching compartments using intensity ridge."""
    img_gray, mat_na = _create_synthetic_two_follicles_with_septum()
    res = separate_and_count_follicles_gradient(mat_na, img_gray=img_gray, pixel_spacing_mm=0.1)

    assert res["gradient_guided"] is True
    assert res["method"] == "gradient_watershed"
    assert res["count"] >= 2
    assert res["count_in_range"] is not None
    assert isinstance(res["diameters_mm"], list)
    assert len(res["items"]) == res["count"]
    for item in res["items"]:
        assert item["diameter_mm"] is not None
        assert item["in_pcos_range"] in (True, False)


def test_gradient_watershed_fallback_when_gray_missing():
    """When img_gray is None, fallback gracefully to baseline method without error."""
    _, mat_na = _create_synthetic_two_follicles_with_septum()
    res = separate_and_count_follicles_gradient(mat_na, img_gray=None, pixel_spacing_mm=None)

    assert res["gradient_guided"] is False
    assert res["method"] == "baseline_distance_transform"
    assert "count" in res
    assert res["count_in_range"] is None
    assert res["diameters_mm"] is None


def test_gradient_watershed_does_not_seed_extra_regions_from_speckle():
    gray = np.random.default_rng(47).integers(0, 256, (160, 220), dtype=np.uint8)
    mask = np.zeros_like(gray)
    cv2.ellipse(mask, (110, 80), (90, 60), 0, 0, 360, 1, -1)

    result = separate_and_count_follicles_gradient(mask, img_gray=gray)

    assert result["count"] == 1


def test_gradient_watershed_empty_mask():
    """Empty mask returns zero counts cleanly."""
    img_gray = np.zeros((100, 100), dtype=np.uint8)
    mat_na = np.zeros((100, 100), dtype=np.uint8)

    res = separate_and_count_follicles_gradient(mat_na, img_gray=img_gray, pixel_spacing_mm=0.1)
    assert res["count"] == 0
    assert res["count_in_range"] == 0
    assert res["diameters_px"] == []
    assert res["items"] == []


def test_gradient_watershed_uncalibrated_suppression():
    """When pixel_spacing_mm is None, millimeter metrics and PCOS range counts are None."""
    img_gray, mat_na = _create_synthetic_two_follicles_with_septum()
    res = separate_and_count_follicles_gradient(mat_na, img_gray=img_gray, pixel_spacing_mm=None)

    assert res["count"] >= 1
    assert res["count_in_range"] is None
    assert res["diameters_mm"] is None
    for item in res["items"]:
        assert item["diameter_mm"] is None
        assert item["in_pcos_range"] is None
