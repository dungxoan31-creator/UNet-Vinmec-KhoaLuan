"""Tests for prolate ellipsoid ovarian volume calculation and PCOM morphological criteria."""

import math

import pytest

from backend.services.ovarian_volume_service import (
    calculate_prolate_ellipsoid_volume_ml,
    danh_gia_hinh_thai_buong_trung,
)


def test_prolate_ellipsoid_volume_formula():
    """Verify formula V = (pi/6) * D1 * D2 * D3 (cm3/mL) with known dimensions."""
    # 30mm x 20mm x 20mm = 3.0cm x 2.0cm x 2.0cm -> 12 * pi/6 = 6.28 mL
    vol = calculate_prolate_ellipsoid_volume_ml(30.0, 20.0, 20.0)
    assert vol is not None
    assert vol == 6.28

    # 40mm x 30mm x 25mm = 4.0cm x 3.0cm x 2.5cm -> 30 * pi/6 = 15.71 mL
    vol_large = calculate_prolate_ellipsoid_volume_ml(40.0, 30.0, 25.0)
    assert vol_large is not None
    assert vol_large == 15.71


def test_prolate_ellipsoid_invalid_dimensions():
    """Missing, negative, zero, or non-numeric inputs return None."""
    assert calculate_prolate_ellipsoid_volume_ml(None, 20.0, 20.0) is None
    assert calculate_prolate_ellipsoid_volume_ml(30.0, -5.0, 20.0) is None
    assert calculate_prolate_ellipsoid_volume_ml(30.0, 0.0, 20.0) is None
    assert calculate_prolate_ellipsoid_volume_ml(30.0, float("nan"), 20.0) is None


def test_evaluate_ovary_morphology_uncalibrated():
    """When pixel_spacing_mm is None, calculation is refused with UNCALIBRATED status."""
    res = danh_gia_hinh_thai_buong_trung(
        laterality="LEFT",
        d1_mm=40.0,
        d2_mm=30.0,
        d3_mm=25.0,
        khoang_cach_diem_anh_mm=None,
    )
    assert res["calibrated"] is False
    assert res["calculation_status"] == "UNCALIBRATED"
    assert res["volume_ml"] is None
    assert res["pcom_morphology"]["status"] == "INSUFFICIENT_DATA"


def test_evaluate_ovary_morphology_laterality():
    """Requires laterality tagging and normalizes correctly."""
    res_left = danh_gia_hinh_thai_buong_trung("left", d1_mm=30.0, d2_mm=20.0, d3_mm=20.0, khoang_cach_diem_anh_mm=0.1)
    assert res_left["laterality"] == "LEFT"

    res_right = danh_gia_hinh_thai_buong_trung("RIGHT", d1_mm=30.0, d2_mm=20.0, d3_mm=20.0, khoang_cach_diem_anh_mm=0.1)
    assert res_right["laterality"] == "RIGHT"

    res_unk = danh_gia_hinh_thai_buong_trung("", d1_mm=30.0, d2_mm=20.0, d3_mm=20.0, khoang_cach_diem_anh_mm=0.1)
    assert res_unk["laterality"] == "UNKNOWN"


def test_evaluate_ovary_pcom_criteria_monash():
    """Monash 2018/2023: volume >= 10 mL or >= 20 follicles."""
    # Case 1: Normal volume (6.28 mL) and 8 follicles -> Not met
    res_normal = danh_gia_hinh_thai_buong_trung(
        laterality="RIGHT",
        d1_mm=30.0,
        d2_mm=20.0,
        d3_mm=20.0,
        so_luong_nang_noan_2_9mm=8,
        khoang_cach_diem_anh_mm=0.1,
        guideline="monash_2018_2023",
    )
    assert res_normal["volume_ml"] == 6.28
    assert res_normal["pcom_morphology"]["status"] == "PCOM_CRITERIA_NOT_MET"

    # Case 2: Enlarged volume (15.71 mL >= 10.0 mL) -> Met
    res_large = danh_gia_hinh_thai_buong_trung(
        laterality="LEFT",
        d1_mm=40.0,
        d2_mm=30.0,
        d3_mm=25.0,
        so_luong_nang_noan_2_9mm=5,
        khoang_cach_diem_anh_mm=0.1,
        guideline="monash_2018_2023",
    )
    assert res_large["volume_ml"] == 15.71
    assert res_large["pcom_morphology"]["status"] == "PCOM_CRITERIA_MET"
    assert res_large["pcom_morphology"]["criteria_met"]["volume_threshold_met"] is True

    # Case 3: High follicle count (22 >= 20) -> Met
    res_follicles = danh_gia_hinh_thai_buong_trung(
        laterality="LEFT",
        d1_mm=30.0,
        d2_mm=20.0,
        d3_mm=20.0,
        so_luong_nang_noan_2_9mm=22,
        khoang_cach_diem_anh_mm=0.1,
        guideline="monash_2018_2023",
    )
    assert res_follicles["pcom_morphology"]["status"] == "PCOM_CRITERIA_MET"
    assert res_follicles["pcom_morphology"]["criteria_met"]["follicle_count_threshold_met"] is True


def test_evaluate_ovary_clinical_disclaimer_present():
    """Strict clinical safety: Output must contain disclaimer emphasizing PCOM != confirmed PCOS."""
    res = danh_gia_hinh_thai_buong_trung(
        laterality="RIGHT",
        d1_mm=40.0,
        d2_mm=30.0,
        d3_mm=25.0,
        khoang_cach_diem_anh_mm=0.1,
    )
    disclaimer = res["pcom_morphology"]["clinical_disclaimer"]
    assert "PCOM" in disclaimer
    assert "PCOS" in disclaimer
    # Forbidden words in clinical_statement
    statement = res["pcom_morphology"]["clinical_statement"]
    assert "chẩn đoán xác định PCOS" not in statement
    assert "confirmed PCOS" not in statement


def test_ovarian_volume_router_endpoint():
    """Verify endpoint evaluate_ovarian_volume_and_pcom handles request properly."""
    from unittest.mock import MagicMock

    from backend.app.routers.inference import OvarianVolumeRequest, evaluate_ovarian_volume_and_pcom

    mock_doctor = MagicMock()
    mock_doctor.role = "DOCTOR"
    mock_doctor.username = "test_doctor"

    req = OvarianVolumeRequest(
        laterality="RIGHT",
        d1_mm=38.0,
        d2_mm=28.0,
        d3_mm=22.0,
        follicle_count_2_9mm=14,
        pixel_spacing_mm=0.1,
        guideline="rotterdam_2003",
    )
    result = evaluate_ovarian_volume_and_pcom(payload=req, current_user=mock_doctor)
    assert result["laterality"] == "RIGHT"
    assert result["calibrated"] is True
    assert result["volume_ml"] is not None
    # 3.8 * 2.8 * 2.2 * 0.5233 ≈ 12.25 mL (> 10 mL Rotterdam)
    assert result["volume_ml"] > 10.0
    assert result["pcom_morphology"]["status"] == "PCOM_CRITERIA_MET"


def test_coefficient_is_pi_over_6_and_40x30x25_is_15_71():
    from backend.services.ovarian_volume_service import PROLATE_ELLIPSOID_COEFFICIENT

    assert PROLATE_ELLIPSOID_COEFFICIENT == pytest.approx(math.pi / 6)
    assert calculate_prolate_ellipsoid_volume_ml(40, 30, 25) == 15.71


@pytest.mark.parametrize(
    "kwargs",
    [
        # Volume below threshold, follicle count not provided: PCOM is volume OR count, so undecided.
        {"d1_mm": 30.0, "d2_mm": 20.0, "d3_mm": 20.0, "khoang_cach_diem_anh_mm": 0.1},
        # Count below threshold, no volume: undecided.
        {"so_luong_nang_noan_2_9mm": 8},
    ],
)
def test_single_negative_criterion_is_not_reported_as_not_met(kwargs):
    res = danh_gia_hinh_thai_buong_trung("LEFT", **kwargs)
    assert res["pcom_morphology"]["status"] == "INSUFFICIENT_DATA"


@pytest.mark.parametrize("bad", [-5.0, 0.0, float("nan"), float("inf"), True, "30"])
def test_invalid_dimension_is_invalid_measurement(bad):
    res = danh_gia_hinh_thai_buong_trung("LEFT", d1_mm=bad, d2_mm=20.0, d3_mm=20.0, khoang_cach_diem_anh_mm=0.1)
    assert res["calculation_status"] == "INVALID_MEASUREMENT"
    assert res["volume_ml"] is None


def test_partial_dimensions_are_incomplete():
    res = danh_gia_hinh_thai_buong_trung("LEFT", d1_mm=30.0, d2_mm=20.0, khoang_cach_diem_anh_mm=0.1)
    assert res["calculation_status"] == "INCOMPLETE_DIMENSIONS"


def test_boolean_follicle_count_is_ignored():
    res = danh_gia_hinh_thai_buong_trung("LEFT", so_luong_nang_noan_2_9mm=True)
    assert res["pcom_morphology"]["criteria_met"]["follicle_count_threshold_met"] is None

