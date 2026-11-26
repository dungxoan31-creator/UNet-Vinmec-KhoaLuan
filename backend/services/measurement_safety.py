"""Fail-closed guards for physical measurements crossing API boundaries."""

import math

NGUON_HIEU_CHUAN_DANG_TIN_CAY = frozenset({"MANUAL", "manual_caliper", "MANUAL_CALIPER", "DICOM"})
TRUSTED_CALIBRATION_SOURCES = NGUON_HIEU_CHUAN_DANG_TIN_CAY


def la_gia_tri_vat_ly_huu_han(value) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


# Backward compatibility alias
is_finite_physical_value = la_gia_tri_vat_ly_huu_han


def loai_bo_phep_do_vat_ly_chua_xac_minh(value):
    if isinstance(value, list):
        return [loai_bo_phep_do_vat_ly_chua_xac_minh(item) for item in value]
    if not isinstance(value, dict):
        return value
    sanitized = {}
    for key, item in value.items():
        if key.endswith(("_mm", "_mm2", "_cm2")) or key == "pixel_spacing_mm":
            sanitized[key] = None
        elif key == "calibrated":
            sanitized[key] = False
        elif key == "calibration_source":
            sanitized[key] = item if item in ("NONE", "UNKNOWN") else "UNKNOWN"
        else:
            sanitized[key] = loai_bo_phep_do_vat_ly_chua_xac_minh(item)
    return sanitized


# Backward compatibility alias
strip_unverified_physical_measurements = loai_bo_phep_do_vat_ly_chua_xac_minh


def phep_do_du_doan_khop_hieu_chuan(measurements, calibration, provenance) -> bool:
    """Trust prediction millimetres only when image, result and provenance agree."""
    if not isinstance(measurements, dict) or not isinstance(calibration, dict):
        return False
    provenance = provenance if isinstance(provenance, dict) else {}
    nguon = calibration.get("calibration_source")
    expected_spacing = calibration.get("pixel_spacing_mm")
    recorded_spacing = provenance.get("pixel_spacing_mm")
    if (
        calibration.get("calibrated") is not True
        or nguon not in NGUON_HIEU_CHUAN_DANG_TIN_CAY
        or measurements.get("calibrated") is not True
        or measurements.get("calibration_source") != nguon
        or not la_gia_tri_vat_ly_huu_han(expected_spacing)
        or not la_gia_tri_vat_ly_huu_han(recorded_spacing)
        or expected_spacing <= 0
        or recorded_spacing <= 0
    ):
        return False
    if provenance.get("calibration_source") not in (None, nguon):
        return False
    try:
        if not math.isclose(float(expected_spacing), float(recorded_spacing), rel_tol=0.001, abs_tol=0.00005):
            return False
        measurement_spacing = measurements.get("pixel_spacing_mm")
        if measurement_spacing is not None and (
            not la_gia_tri_vat_ly_huu_han(measurement_spacing)
            or measurement_spacing <= 0
            or not math.isclose(float(expected_spacing), float(measurement_spacing), rel_tol=0.001, abs_tol=0.00005)
        ):
            return False
    except (OverflowError, TypeError, ValueError):
        return False
    return True


# Backward compatibility alias
prediction_measurements_match_calibration = phep_do_du_doan_khop_hieu_chuan
