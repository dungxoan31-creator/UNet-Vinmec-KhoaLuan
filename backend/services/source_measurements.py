"""Calipers in decoded source coordinates; no assumed physical pixel spacing."""

import math

from backend.core.calibration import chuan_hoa_khoang_cach_diem_anh
from backend.services.inference_engine import InferenceEngine

# Owner decision 2026-11-15: warn (never block) when manual scale differs from DICOM by more than 5%.
NGUONG_LECH_HIEU_CHUAN_PCT = 5.0


def doi_chieu_hieu_chuan_dicom(manual_spacing, dicom_spacing):
    """Return both values when manual spacing differs from DICOM by more than the threshold, else None."""
    manual = chuan_hoa_khoang_cach_diem_anh(manual_spacing)
    dicom = chuan_hoa_khoang_cach_diem_anh(dicom_spacing)
    if manual is None or dicom is None:
        return None
    pct = round(abs(manual - dicom) / dicom * 100, 1)
    if pct <= NGUONG_LECH_HIEU_CHUAN_PCT:
        return None
    return {
        "dicom_pixel_spacing_mm": float(dicom),
        "manual_pixel_spacing_mm": float(manual),
        "relative_difference_pct": pct,
        "threshold_pct": NGUONG_LECH_HIEU_CHUAN_PCT,
    }


def du_lieu_mo_ta_hieu_chuan(stored_spacing, dicom_spacing=None, source=None):
    """Expose millimetres only when a stored value has trusted provenance."""
    spacing = chuan_hoa_khoang_cach_diem_anh(stored_spacing)
    if spacing is None:
        return {"pixel_spacing_mm": None, "calibrated": False, "calibration_source": "NONE"}
    normalized_dicom_spacing = chuan_hoa_khoang_cach_diem_anh(dicom_spacing)
    verified_dicom = (
        normalized_dicom_spacing is not None
        and math.isclose(spacing, normalized_dicom_spacing, rel_tol=.001, abs_tol=.00005)
    )
    if source in ("MANUAL", "manual_caliper", "MANUAL_CALIPER"):
        manual = {
            "pixel_spacing_mm": float(spacing), "calibrated": True,
            "calibration_source": source,
        }
        if normalized_dicom_spacing is not None:
            # Keep the DICOM value visible so the clinician can compare it with the chosen manual scale.
            manual["dicom_pixel_spacing_mm"] = float(normalized_dicom_spacing)
            manual["calibration_conflict"] = doi_chieu_hieu_chuan_dicom(spacing, normalized_dicom_spacing)
        return manual
    # Recognition is separate from trust: intake stores RULER_DETECTION (upper case), older code wrote
    # lower case. An automatic ruler scale is never a physical scale until a clinician confirms it.
    if isinstance(source, str) and source.lower() in ("auto_scalebar", "ruler_detection"):
        return {
            "pixel_spacing_mm": None, "calibrated": False,
            "calibration_source": "auto_scalebar",
            "detected_pixel_spacing_mm": float(spacing),
        }
    if source == "DICOM" and verified_dicom:
        return {
            "pixel_spacing_mm": float(spacing), "calibrated": True,
            "calibration_source": "DICOM",
        }
    return {"pixel_spacing_mm": None, "calibrated": False, "calibration_source": "UNKNOWN"}


def measure_source_mask(decoded, rle_mask, preprocessor, engine, calibration):
    """Reuse the existing contour/min-area-rectangle algorithm after inverse letterbox.

    Diameters refer to the largest-area contour; total area sums retained contours.
    Unit spacing is used only to extract geometry, never presented as calibration.
    """
    _, transform = preprocessor.letterbox_resize(decoded)
    mat_na_nguon = preprocessor.inverse_letterbox_mask(InferenceEngine.rle_to_mask(rle_mask), transform)
    danh_sach_phep_do = engine.trich_xuat_danh_sach_caliper_va_danh_sach_phep_do(mat_na_nguon, pixel_spacing_mm=1.0)
    spacing = calibration["pixel_spacing_mm"]
    scale_x = int(transform["orig_w"] * transform["scale"]) / transform["orig_w"]
    scale_y = int(transform["orig_h"] * transform["scale"]) / transform["orig_h"]
    components_to_scale = list(danh_sach_phep_do.get("lesions", [])) + list(danh_sach_phep_do.get("filtered_components", []))
    for lesion in components_to_scale:
        # Normalize the existing engine's endpoint labels to the actual major/minor
        # axes, without changing its inference overlay or contour calculation.
        if math.dist(*lesion["caliper_dmax_points"]) < math.dist(*lesion["caliper_dorth_points"]):
            lesion["caliper_dmax_points"], lesion["caliper_dorth_points"] = (
                lesion["caliper_dorth_points"], lesion["caliper_dmax_points"]
            )
        for key in ("caliper_dmax_points", "caliper_dorth_points"):
            lesion[f"viewer_{key}"] = [
                [x * scale_x + transform["pad_x"], y * scale_y + transform["pad_y"]]
                for x, y in lesion[key]
            ]
        if spacing is None:
            for key in ("max_diameter_mm", "ortho_diameter_mm", "area_cm2", "perimeter_mm"):
                lesion[key] = None
        else:
            for name, points in (("max_diameter_mm", "caliper_dmax_points"), ("ortho_diameter_mm", "caliper_dorth_points")):
                a, b = lesion[points]
                lesion[name] = round(math.dist(a, b) * spacing, 2)
            lesion["area_cm2"] = round(lesion["area_px"] * spacing**2 / 100, 3)
            lesion["perimeter_mm"] = round(lesion["perimeter_mm"] * spacing, 2)
    if "follicles" in danh_sach_phep_do and danh_sach_phep_do["follicles"]:
        danh_sach_nang_noan = danh_sach_phep_do["follicles"]
        items = danh_sach_nang_noan.get("items", [])
        if spacing is None or danh_sach_nang_noan.get("analysis_status") == "FAILED":
            danh_sach_nang_noan["diameters_mm"] = None
            danh_sach_nang_noan["count_in_range"] = None
            for item in items:
                item["diameter_mm"] = None
                item["in_pcos_range"] = None
        else:
            diameters_px = danh_sach_nang_noan.get("diameters_px", [])
            d_mm = [float(d * spacing) for d in diameters_px]
            danh_sach_nang_noan["diameters_mm"] = [round(d, 2) for d in d_mm]
            danh_sach_nang_noan["count_in_range"] = sum(2.0 <= d <= 9.0 for d in d_mm)
            for item in items:
                d_val = float(item["diameter_px"] * spacing)
                item["diameter_mm"] = round(d_val, 2)
                item["in_pcos_range"] = bool(2.0 <= d_val <= 9.0)

        for item in items:
            if "center" in item:
                cx, cy = item["center"]
                item["viewer_center"] = [
                    round(cx * scale_x + transform["pad_x"], 1),
                    round(cy * scale_y + transform["pad_y"], 1),
                ]
            if "diameter_px" in item:
                item["viewer_radius"] = round((item["diameter_px"] / 2.0) * scale_x, 1)
    dominant = (
        danh_sach_phep_do["lesions"][0]
        if danh_sach_phep_do.get("lesions")
        else (danh_sach_phep_do.get("filtered_components", [{}])[0] if danh_sach_phep_do.get("filtered_components") else {})
    )
    has_components = bool(danh_sach_phep_do.get("lesions") or danh_sach_phep_do.get("filtered_components"))
    total_area = sum(lesion["area_px"] for lesion in danh_sach_phep_do.get("lesions", [])) or sum(
        comp["area_px"] for comp in danh_sach_phep_do.get("filtered_components", [])
    )
    danh_sach_phep_do.update({
        **calibration,
        "coordinate_space": "decoded-source-image",
        "source_dimensions": [transform["orig_w"], transform["orig_h"]],
        "max_diameter_px": dominant.get("max_diameter_px", 0.0),
        "ortho_diameter_px": dominant.get("ortho_diameter_px", 0.0),
        "total_area_px": total_area,
        "max_diameter_mm": dominant.get("max_diameter_mm") if spacing is not None and has_components else None,
        "ortho_diameter_mm": dominant.get("ortho_diameter_mm") if spacing is not None and has_components else None,
        "total_area_cm2": round(total_area * spacing**2 / 100, 3) if spacing is not None and has_components else None,
        "measurement_method": "max_feret_with_perpendicular_chord",
        "proxy_type": "feret_diameter",
        "diameter_reference": "largest_area_contour",
        "clinical_disclaimer": (
            "Automated 2D proxy. D1 is the in-plane maximum Feret diameter and D2 the longest chord perpendicular to it, "
            "not a full 3D clinical diameter."
        ),
    })
    return danh_sach_phep_do
