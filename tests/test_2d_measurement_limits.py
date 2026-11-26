"""A single 2D image cannot provide a third diameter or lesion volume."""

import numpy as np
import pytest

from backend.services.inference_engine import InferenceEngine


def test_calibrated_2d_mask_does_not_report_unobserved_volume():
    engine = InferenceEngine.__new__(InferenceEngine)
    engine.default_pixel_spacing_mm = 0.1
    mat_na = np.zeros((512, 512), dtype=np.uint8)
    mat_na[100:200, 150:250] = 1
    result = engine.trich_xuat_danh_sach_caliper_va_danh_sach_phep_do(mat_na, pixel_spacing_mm=0.2)
    assert result["max_diameter_mm"] > 0
    assert result["total_area_cm2"] > 0
    assert result["d3_mm"] is None
    assert result["total_volume_cm3"] is None
    assert result["lesions"][0]["d3_mm"] is None
    assert result["lesions"][0]["volume_cm3"] is None


def test_missing_calibration_does_not_fall_back_to_default_spacing():
    engine = InferenceEngine.__new__(InferenceEngine)
    engine.default_pixel_spacing_mm = 0.1
    mat_na = np.zeros((128, 128), dtype=np.uint8)
    mat_na[20:80, 30:90] = 1

    result = engine.trich_xuat_danh_sach_caliper_va_danh_sach_phep_do(mat_na)

    assert result["max_diameter_mm"] is None
    assert result["ortho_diameter_mm"] is None
    assert result["total_area_cm2"] is None
    assert result["lesions"][0]["max_diameter_mm"] is None
    assert result["lesions"][0]["area_cm2"] is None
    assert result["lesions"][0]["perimeter_mm"] is None
    assert result["lesions"][0]["max_diameter_px"] > 0


def test_empty_mask_has_no_zero_mm_measurements_without_calibration():
    engine = InferenceEngine.__new__(InferenceEngine)
    engine.default_pixel_spacing_mm = 0.1

    result = engine.trich_xuat_danh_sach_caliper_va_danh_sach_phep_do(np.zeros((64, 64), dtype=np.uint8))

    assert result["max_diameter_mm"] is None
    assert result["ortho_diameter_mm"] is None
    assert result["total_area_cm2"] is None


def test_mixed_size_regions_retains_all_lesions_without_area_filter():
    import cv2
    mat_na = np.zeros((128, 128), dtype=np.uint8)
    cv2.rectangle(mat_na, (10, 10), (40, 40), 1, -1)
    cv2.rectangle(mat_na, (80, 80), (84, 84), 1, -1)
    result = InferenceEngine.__new__(InferenceEngine).trich_xuat_danh_sach_caliper_va_danh_sach_phep_do(mat_na, 0.2)
    assert len(result["lesions"]) == 2
    assert len(result["filtered_components"]) == 0
    assert result["warning"] is None
    assert result["exclusion_reason"] is None


def test_mixed_size_source_measurement_retains_all_lesions():
    import cv2

    from backend.services.preprocessor import UltrasoundPreprocessor
    from backend.services.source_measurements import measure_source_mask
    mat_na = np.zeros((512, 512), dtype=np.uint8)
    cv2.rectangle(mat_na, (10, 10), (40, 40), 1, -1)
    cv2.rectangle(mat_na, (80, 80), (84, 84), 1, -1)
    engine = InferenceEngine.__new__(InferenceEngine)
    result = measure_source_mask(mat_na, engine.mask_to_rle(mat_na), UltrasoundPreprocessor(), engine,
        {"pixel_spacing_mm": 0.2, "calibrated": True, "calibration_source": "MANUAL"})
    assert len(result["lesions"]) == 2
    assert result.get("exclusion_reason") is None
    assert result.get("warning") is None



@pytest.mark.parametrize(
    "source_hw, model_rect, expected_mm",
    # Max Feret of an a x b rectangle is its diagonal hypot(a, b); the longest chord perpendicular
    # to it is b * hypot(a, b) / a.
    [
        # Wide 512x1024 source: scale 0.5, pad_y 128. Model rect 100x50 px -> source 200x100 px.
        ((512, 1024), (150, 128 + 75, 250, 128 + 125), (22.36, 11.18)),
        # Tall 1024x512 source: scale 0.5, pad_x 128. Model rect 50x100 px -> source 100x200 px.
        ((1024, 512), (128 + 75, 150, 128 + 125, 250), (22.36, 11.18)),
        # Square 256x256 source: scale 2, no pad. Model rect 200x100 px -> source 100x50 px.
        ((256, 256), (100, 200, 300, 300), (11.18, 5.59)),
    ],
)
def test_source_measurement_maps_known_rectangle_to_physical_size(source_hw, model_rect, expected_mm):
    from backend.services.preprocessor import UltrasoundPreprocessor
    from backend.services.source_measurements import measure_source_mask

    x0, y0, x1, y1 = model_rect
    model_mask = np.zeros((512, 512), dtype=np.uint8)
    model_mask[y0:y1, x0:x1] = 1
    engine = InferenceEngine.__new__(InferenceEngine)
    decoded = np.zeros(source_hw, dtype=np.uint8)
    result = measure_source_mask(decoded, engine.mask_to_rle(model_mask), UltrasoundPreprocessor(), engine,
        {"pixel_spacing_mm": 0.1, "calibrated": True, "calibration_source": "MANUAL"})

    assert result["coordinate_space"] == "decoded-source-image"
    assert result["source_dimensions"] == [source_hw[1], source_hw[0]]
    # 0.1 mm/px: one source pixel of contour discretisation is 0.1 mm per side.
    assert result["max_diameter_mm"] == pytest.approx(expected_mm[0], abs=0.3)
    assert result["ortho_diameter_mm"] == pytest.approx(expected_mm[1], abs=0.3)
    # Viewer calipers are in 512 model space and must land on the drawn rectangle.
    for key in ("viewer_caliper_dmax_points", "viewer_caliper_dorth_points"):
        for x, y in result["lesions"][0][key]:
            assert x0 - 2 <= x <= x1 + 2 and y0 - 2 <= y <= y1 + 2


def test_source_measurement_without_calibration_reports_no_millimetres():
    from backend.services.preprocessor import UltrasoundPreprocessor
    from backend.services.source_measurements import measure_source_mask

    model_mask = np.zeros((512, 512), dtype=np.uint8)
    model_mask[200:300, 150:250] = 1
    engine = InferenceEngine.__new__(InferenceEngine)
    result = measure_source_mask(np.zeros((512, 1024), dtype=np.uint8), engine.mask_to_rle(model_mask),
        UltrasoundPreprocessor(), engine, {"pixel_spacing_mm": None, "calibrated": False, "calibration_source": "NONE"})
    assert result["max_diameter_mm"] is None and result["total_area_cm2"] is None
    assert result["max_diameter_px"] > 0


def _contour(mask):
    import cv2
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    return max(contours, key=cv2.contourArea)


def test_feret_calipers_match_rotated_ellipse_axes():
    import cv2

    from backend.core.image_utils import feret_calipers
    mask = np.zeros((400, 400), dtype=np.uint8)
    cv2.ellipse(mask, (200, 200), (80, 30), 30, 0, 360, 1, -1)
    d1, d2, p1, p2 = feret_calipers(_contour(mask))
    assert d1 == pytest.approx(160, abs=2) and d2 == pytest.approx(60, abs=2)
    import math
    assert math.dist(*p1) == pytest.approx(d1) and math.dist(*p2) == pytest.approx(d2)


def test_feret_caliper_endpoints_stay_on_concave_lesion():
    import cv2
    mask = np.zeros((400, 400), dtype=np.uint8)
    cv2.circle(mask, (200, 200), 100, 1, -1)
    cv2.circle(mask, (260, 200), 90, 0, -1)  # crescent: minAreaRect midpoints fall outside
    result = InferenceEngine.__new__(InferenceEngine).trich_xuat_danh_sach_caliper_va_danh_sach_phep_do(mask, 0.2)
    lesion = result["lesions"][0]
    assert lesion["endpoints_outside_mask"] is False
    assert lesion["max_diameter_px"] == pytest.approx(200, abs=2)
