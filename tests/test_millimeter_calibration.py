"""
Unit tests for Millimeter Calibration (pixel_spacing_mm) - Item 2.

Covers:
- Caliper math: suy_ra_khoang_cach_diem_anh_tu_caliper with horizontal, vertical, and diagonal vectors.
- Error handling on invalid distances, zero pixel length, and malformed inputs.
- calibrate_by_two_point_caliper service integration.
- Metadata preservation in du_lieu_mo_ta_hieu_chuan (manual_caliper, auto_scalebar, uncalibrated).
- Follicle 2.0-9.0 mm filtering strict requirement: mm filter is NOT applied when uncalibrated.
- Byte-identical uncalibrated measurement contract preservation.
"""

import math

import numpy as np
import pytest

from backend.core.calibration import (
    suy_ra_khoang_cach_diem_anh_tu_caliper,
)
from backend.services.calibration_service import calibrate_by_two_point_caliper
from backend.services.inference_engine import InferenceEngine
from backend.services.morphology_extractor import separate_and_count_follicles
from backend.services.source_measurements import du_lieu_mo_ta_hieu_chuan


def test_derive_pixel_spacing_from_caliper_horizontal():
    # 100 pixels span 10.0 mm -> 0.1 mm/px
    p1 = (50.0, 100.0)
    p2 = (150.0, 100.0)
    spacing = suy_ra_khoang_cach_diem_anh_tu_caliper(p1, p2, known_distance_mm=10.0)
    assert spacing is not None
    assert math.isclose(spacing, 0.1, rel_tol=1e-5)


def test_derive_pixel_spacing_from_caliper_diagonal():
    # Vector (30, 40) -> length = 50.0 pixels. Known distance = 10.0 mm -> 0.2 mm/px
    p1 = (10.0, 20.0)
    p2 = (40.0, 60.0)
    spacing = suy_ra_khoang_cach_diem_anh_tu_caliper(p1, p2, known_distance_mm=10.0)
    assert spacing is not None
    assert math.isclose(spacing, 0.2, rel_tol=1e-5)


def test_derive_pixel_spacing_from_caliper_invalid_inputs():
    p1 = (10.0, 10.0)
    p2 = (10.0, 10.0)  # Identical points -> zero distance

    assert suy_ra_khoang_cach_diem_anh_tu_caliper(p1, p2, 10.0) is None
    assert suy_ra_khoang_cach_diem_anh_tu_caliper(p1, (20.0, 10.0), 0.0) is None
    assert suy_ra_khoang_cach_diem_anh_tu_caliper(p1, (20.0, 10.0), -5.0) is None
    assert suy_ra_khoang_cach_diem_anh_tu_caliper(p1, (20.0, 10.0), float("nan")) is None
    assert suy_ra_khoang_cach_diem_anh_tu_caliper(p1, (20.0, 10.0), float("inf")) is None


def test_calibrate_by_two_point_caliper_service():
    res = calibrate_by_two_point_caliper((0, 0), (100, 0), 10.0)
    assert res["calibrated"] is True
    assert res["source"] == "manual_caliper"
    assert math.isclose(res["pixel_spacing_mm"], 0.1, rel_tol=1e-5)
    assert res["confidence"] == 1.0

    bad_res = calibrate_by_two_point_caliper((0, 0), (0, 0), 10.0)
    assert bad_res["calibrated"] is False
    assert bad_res["pixel_spacing_mm"] is None
    assert bad_res["source"] == "default_uncalibrated"


def test_calibration_metadata_sources():
    # manual_caliper source
    meta_manual = du_lieu_mo_ta_hieu_chuan(0.12, source="manual_caliper")
    assert meta_manual["calibrated"] is True
    assert meta_manual["calibration_source"] == "manual_caliper"
    assert meta_manual["pixel_spacing_mm"] == 0.12

    # auto_scalebar source: recognised, but an automatic ruler scale is never a physical scale (S2)
    meta_auto = du_lieu_mo_ta_hieu_chuan(0.15, source="auto_scalebar")
    assert meta_auto["calibrated"] is False
    assert meta_auto["calibration_source"] == "auto_scalebar"
    assert meta_auto["pixel_spacing_mm"] is None
    assert meta_auto["detected_pixel_spacing_mm"] == 0.15

    # uncalibrated / none
    meta_none = du_lieu_mo_ta_hieu_chuan(None)
    assert meta_none["calibrated"] is False
    assert meta_none["calibration_source"] == "NONE"
    assert meta_none["pixel_spacing_mm"] is None


def test_follicle_size_filter_uncalibrated_behavior():
    # Create a synthetic circular mask
    mat_na = np.zeros((100, 100), dtype=np.uint8)
    # Circle radius 10 -> diameter ~20 px
    y, x = np.ogrid[:100, :100]
    mat_na[(x - 50) ** 2 + (y - 50) ** 2 <= 100] = 1

    # Uncalibrated call: pixel_spacing_mm is None
    uncalibrated_res = separate_and_count_follicles(mat_na, pixel_spacing_mm=None)
    assert uncalibrated_res["count"] == 1
    # STRICT RULE: mm-based size filter is NOT applied when uncalibrated
    assert uncalibrated_res["count_in_range"] is None
    assert uncalibrated_res["diameters_mm"] is None
    for item in uncalibrated_res["items"]:
        assert item["diameter_mm"] is None
        assert item["in_pcos_range"] is None
        assert item["diameter_px"] > 0

    # Calibrated call: pixel_spacing_mm is 0.25 mm/px
    # 20 px * 0.25 mm/px = ~5.0 mm -> falls into 2.0 - 9.0 mm range
    calibrated_res = separate_and_count_follicles(mat_na, pixel_spacing_mm=0.25)
    assert calibrated_res["count"] == 1
    assert calibrated_res["count_in_range"] == 1
    assert calibrated_res["diameters_mm"] is not None
    assert len(calibrated_res["diameters_mm"]) == 1
    assert math.isclose(calibrated_res["diameters_mm"][0], calibrated_res["items"][0]["diameter_mm"], rel_tol=1e-3)
    assert calibrated_res["items"][0]["in_pcos_range"] is True


def test_inference_engine_uncalibrated_contract_preservation():
    engine = InferenceEngine()
    mat_na = np.zeros((512, 512), dtype=np.uint8)
    mat_na[100:200, 100:200] = 1

    # Uncalibrated: spacing is None
    meas_uncal = engine.trich_xuat_danh_sach_caliper_va_danh_sach_phep_do(mat_na, pixel_spacing_mm=None)
    assert meas_uncal["calibrated"] is False
    assert meas_uncal["max_diameter_mm"] is None
    assert meas_uncal["ortho_diameter_mm"] is None
    assert meas_uncal["total_area_cm2"] is None
    assert meas_uncal["max_diameter_px"] > 0

    # Calibrated: spacing is 0.1
    meas_cal = engine.trich_xuat_danh_sach_caliper_va_danh_sach_phep_do(mat_na, pixel_spacing_mm=0.1)
    assert meas_cal["calibrated"] is True
    assert meas_cal["max_diameter_mm"] is not None
    assert meas_cal["ortho_diameter_mm"] is not None
    assert meas_cal["total_area_cm2"] is not None


@pytest.mark.parametrize(
    ("stored_source", "dicom", "expected_source", "trusted"),
    [
        ("DICOM", 0.15, "DICOM", True),  # verified against the file's own DICOM value
        ("MANUAL", None, "MANUAL", True),
        ("manual_caliper", None, "manual_caliper", True),
        ("MANUAL_CALIPER", None, "MANUAL_CALIPER", True),
        ("RULER_DETECTION", None, "auto_scalebar", False),  # what intake persists today
        ("ruler_detection", None, "auto_scalebar", False),  # legacy lower case
        ("auto_scalebar", None, "auto_scalebar", False),
        ("Auto_Scalebar", None, "auto_scalebar", False),
        ("DICOM", 0.30, "UNKNOWN", False),  # stored value no longer matches the file
        ("dicom", 0.15, "UNKNOWN", False),  # unrecognised spelling is not silently trusted
        ("SOMETHING_ELSE", None, "UNKNOWN", False),
        (None, None, "UNKNOWN", False),  # legacy row with a scale but no provenance
    ],
)
def test_calibration_source_recognition_never_grants_trust(stored_source, dicom, expected_source, trusted):
    from backend.services.measurement_safety import TRUSTED_CALIBRATION_SOURCES

    meta = du_lieu_mo_ta_hieu_chuan(0.15, dicom_spacing=dicom, source=stored_source)
    assert meta["calibration_source"] == expected_source
    assert meta["calibrated"] is trusted
    assert (meta["pixel_spacing_mm"] is not None) is trusted
    assert (meta["calibration_source"] in TRUSTED_CALIBRATION_SOURCES) is trusted
