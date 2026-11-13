import cv2
import numpy as np
import pytest

from backend.services.morphology_extractor import MorphologicalFeatureExtractor


def _assert_not_classified(result):
    danh_gia = result["cdss_classification"]
    assert danh_gia["orads_category"] is None
    assert danh_gia["iota_rule"] == "NOT_EVALUATED"
    assert danh_gia["malignancy_risk"] is None
    assert danh_gia["management"] is None


def test_empty_mask_does_not_establish_a_normal_ovary():
    result = MorphologicalFeatureExtractor().extract_features(
        np.zeros((64, 64), dtype=np.uint8),
        np.zeros((64, 64), dtype=np.uint8),
    )

    _assert_not_classified(result)
    assert result["acoustic_profile"]["posterior_shadow_index"] is None


def test_posterior_shadow_index_is_unknown_without_lateral_reference_tissue():
    anh = np.full((96, 96), 100, dtype=np.uint8)
    mat_na = np.ones_like(anh)

    result = MorphologicalFeatureExtractor().extract_features(anh, mat_na)

    assert result["acoustic_profile"]["posterior_shadow_index"] is None


def test_posterior_shadow_index_is_unknown_when_reference_tissue_has_zero_intensity():
    anh = np.zeros((96, 96), dtype=np.uint8)
    anh[40:60, 30:66] = 100
    mat_na = np.zeros_like(anh)
    cv2.rectangle(mat_na, (30, 20), (65, 39), 1, -1)

    result = MorphologicalFeatureExtractor().extract_features(anh, mat_na)

    assert result["acoustic_profile"]["posterior_shadow_index"] is None


def test_mask_texture_does_not_assign_orads_or_management():
    anh = np.zeros((96, 96), dtype=np.uint8)
    mat_na = np.zeros_like(anh)
    cv2.circle(mat_na, (48, 48), 20, 1, -1)

    result = MorphologicalFeatureExtractor().extract_features(anh, mat_na)

    _assert_not_classified(result)


def test_uncalibrated_mask_reports_pixels_without_fabricated_physical_units():
    anh = np.zeros((96, 96), dtype=np.uint8)
    mat_na = np.zeros_like(anh)
    cv2.circle(mat_na, (48, 48), 20, 1, -1)

    result = MorphologicalFeatureExtractor().extract_features(anh, mat_na)

    danh_sach_phep_do = result["measurements"]
    assert danh_sach_phep_do["max_diameter_mm"] is None
    assert danh_sach_phep_do["ortho_diameter_mm"] is None
    assert danh_sach_phep_do["total_area_cm2"] is None
    assert danh_sach_phep_do["perimeter_mm"] is None
    assert danh_sach_phep_do["volume_cm3"] is None


@pytest.mark.parametrize(
    ("image", "mask"),
    [
        (np.zeros((0, 0), dtype=np.uint8), np.zeros((0, 0), dtype=np.uint8)),
        (np.zeros((32, 32), dtype=np.uint8), np.zeros((16, 32), dtype=np.uint8)),
        (np.zeros((32, 32, 3), dtype=np.uint8), np.zeros((32, 32), dtype=np.uint8)),
        (np.zeros((32, 32), dtype=np.uint8), np.full((32, 32), np.nan)),
    ],
)
def test_malformed_image_or_mask_dimensions_and_values_are_rejected(image, mask):
    with pytest.raises(ValueError):
        MorphologicalFeatureExtractor().extract_features(image, mask)
