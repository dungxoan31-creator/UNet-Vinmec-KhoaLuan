"""
Ovarian Volume Calculation and PCOM Morphological Criteria Service.

Calculates ovarian volume via the international prolate ellipsoid formula:
    V = (π/6) * D1 * D2 * D3  (in cm³ / mL)
where D1, D2, D3 are orthogonal diameters in centimeters.

Clinical Reference:
- Rotterdam 2003: Ovarian volume > 10 cm³ or >= 12 follicles (2-9 mm).
- Monash / ESHRE / ASRM 2018/2023: Ovarian volume >= 10 mL (provided no corpus luteum / dominant follicle > 10 mm)
  or >= 20 follicles per ovary when using transducer >= 8 MHz, or 10-12 per 2D section.

CLINICAL SAFETY CONSTRAINTS:
1. Ultrasonic findings indicate PolyCystic Ovarian Morphology (PCOM), NOT a definitive diagnosis of PCOS.
   Clinical diagnosis of PCOS requires >= 2 of 3 Rotterdam criteria (hyperandrogenism, ovulatory dysfunction, PCOM).
2. Calculation requires verified millimeter calibration. Uncalibrated studies return status 'UNCALIBRATED' with volume None.
3. Strict laterality (LEFT / RIGHT) tracking. Never aggregate follicle counts (e.g. max(FNPS)) across ovaries or images automatically.
"""

import math
from typing import Any, Literal

# Threshold constants (verify against current guideline; Rotterdam 2003 > 10 cm³, Monash 2018/2023 >= 10 mL)
NGUONG_THE_TICH_BUONG_TRUNG_PCOM_ML: float = 10.0
PCOM_OVARIAN_VOLUME_THRESHOLD_ML = NGUONG_THE_TICH_BUONG_TRUNG_PCOM_ML

NGUONG_SO_LUONG_NANG_ROTTERDAM_PCOM: int = 12
PCOM_FOLLICLE_COUNT_THRESHOLD_ROTTERDAM = NGUONG_SO_LUONG_NANG_ROTTERDAM_PCOM

NGUONG_SO_LUONG_NANG_MONASH_PCOM: int = 20
PCOM_FOLLICLE_COUNT_THRESHOLD_MONASH = NGUONG_SO_LUONG_NANG_MONASH_PCOM

# Prolate ellipsoid coefficient pi/6 (exact); previously a 0.5233 rounding.
HE_SO_HINH_BAU_DUC_XOAY: float = math.pi / 6
PROLATE_ELLIPSOID_COEFFICIENT = HE_SO_HINH_BAU_DUC_XOAY

BenHopLe = Literal["LEFT", "RIGHT", "UNKNOWN"]


def tinh_the_tich_hinh_bau_duc_xoay_ml(
    d1_mm: float | None,
    d2_mm: float | None,
    d3_mm: float | None,
) -> float | None:
    """
    Calculates ovarian volume in mL (cm³) from three orthogonal diameters in mm.
    Formula: V = (pi/6) * (d1 / 10) * (d2 / 10) * (d3 / 10)
    Returns None if any diameter is missing, non-positive, or non-finite.
    """
    for d in (d1_mm, d2_mm, d3_mm):
        if d is None or isinstance(d, bool):
            return None
        if not isinstance(d, (int, float)):
            return None
        if not math.isfinite(d) or d <= 0.0:
            return None

    assert d1_mm is not None and d2_mm is not None and d3_mm is not None
    # Convert mm to cm for each dimension: d_cm = d_mm / 10.0
    d1_cm = float(d1_mm) / 10.0
    d2_cm = float(d2_mm) / 10.0
    d3_cm = float(d3_mm) / 10.0

    vol_ml = HE_SO_HINH_BAU_DUC_XOAY * d1_cm * d2_cm * d3_cm
    return round(vol_ml, 2)


# Backward compatibility alias
calculate_prolate_ellipsoid_volume_ml = tinh_the_tich_hinh_bau_duc_xoay_ml


def danh_gia_hinh_thai_buong_trung(
    laterality: str,
    d1_mm: float | None = None,
    d2_mm: float | None = None,
    d3_mm: float | None = None,
    so_luong_nang_noan_2_9mm: int | None = None,
    khoang_cach_diem_anh_mm: float | None = None,
    guideline: str = "monash_2018_2023",
    volume_threshold_ml: float = PCOM_OVARIAN_VOLUME_THRESHOLD_ML,
    nguong_so_luong_nang_noan: int | None = None,
) -> dict[str, Any]:
    """
    Evaluates ovarian volume and morphological PCOM criteria.
    Requires laterality ('LEFT', 'RIGHT', or 'UNKNOWN').
    Strictly distinguishes PCOM morphological criteria from clinical PCOS diagnosis.
    """
    lat_normalized = str(laterality or "UNKNOWN").strip().upper()
    if lat_normalized not in ("LEFT", "RIGHT", "UNKNOWN"):
        lat_normalized = "UNKNOWN"

    is_calibrated = (
        khoang_cach_diem_anh_mm is not None
        and not isinstance(khoang_cach_diem_anh_mm, bool)
        and isinstance(khoang_cach_diem_anh_mm, (int, float))
        and math.isfinite(khoang_cach_diem_anh_mm)
        and khoang_cach_diem_anh_mm > 0.0
    )

    # Resolve threshold by guideline
    if guideline == "rotterdam_2003":
        default_follicle_thresh = PCOM_FOLLICLE_COUNT_THRESHOLD_ROTTERDAM
    else:
        default_follicle_thresh = PCOM_FOLLICLE_COUNT_THRESHOLD_MONASH

    effective_follicle_thresh = (
        nguong_so_luong_nang_noan
        if nguong_so_luong_nang_noan is not None and nguong_so_luong_nang_noan > 0
        else default_follicle_thresh
    )

    provided = [d for d in (d1_mm, d2_mm, d3_mm) if d is not None]
    invalid_dimension = any(
        isinstance(d, bool) or not isinstance(d, (int, float)) or not math.isfinite(d) or d <= 0 for d in provided
    )
    dimensions_present = len(provided) == 3 and not invalid_dimension

    volume_ml = None
    if invalid_dimension:
        calc_status = "INVALID_MEASUREMENT"
    elif not is_calibrated and provided:
        calc_status = "UNCALIBRATED"
    elif not dimensions_present:
        calc_status = "INCOMPLETE_DIMENSIONS"
    else:
        volume_ml = calculate_prolate_ellipsoid_volume_ml(d1_mm, d2_mm, d3_mm)
        calc_status = "CALCULATED" if volume_ml is not None else "CALCULATION_ERROR"

    # Evaluation logic
    volume_met = False
    if volume_ml is not None:
        if guideline == "rotterdam_2003":
            volume_met = volume_ml > volume_threshold_ml
        else:
            volume_met = volume_ml >= volume_threshold_ml

    count_valid = (
        isinstance(so_luong_nang_noan_2_9mm, int)
        and not isinstance(so_luong_nang_noan_2_9mm, bool)
        and so_luong_nang_noan_2_9mm >= 0
    )
    count_met = count_valid and so_luong_nang_noan_2_9mm >= effective_follicle_thresh

    if volume_met or count_met:
        eval_status = "PCOM_CRITERIA_MET"
        statement = "Đáp ứng tiêu chí hình thái buồng trứng đa nang (PCOM)"
    elif volume_ml is not None and count_valid:
        eval_status = "PCOM_CRITERIA_NOT_MET"
        statement = "Chưa đáp ứng tiêu chí hình thái buồng trứng đa nang (PCOM)"
    # PCOM is volume OR count: one negative criterion with the other missing cannot establish NOT_MET.
    elif volume_ml is not None:
        eval_status = "INSUFFICIENT_DATA"
        statement = "Thể tích buồng trứng dưới ngưỡng PCOM; cần FNPO đã xác nhận để kết luận"
    elif count_valid:
        eval_status = "INSUFFICIENT_DATA"
        statement = "Số nang dưới ngưỡng PCOM; cần đo thể tích 3 chiều đã hiệu chuẩn để kết luận"
    else:
        eval_status = "INSUFFICIENT_DATA"
        statement = "Chưa đủ dữ liệu kích thước hoặc hiệu chuẩn mm để đánh giá hình thái PCOM"

    return {
        "laterality": lat_normalized,
        "calibrated": is_calibrated,
        "calculation_status": calc_status,
        "volume_ml": volume_ml,
        "dimensions_mm": {
            "d1_length_mm": d1_mm,
            "d2_height_mm": d2_mm,
            "d3_width_mm": d3_mm,
        },
        "formula": "V = (pi/6) * D1 * D2 * D3 (prolate ellipsoid in cm3/mL)",
        "pcom_morphology": {
            "status": eval_status,
            "clinical_statement": statement,
            "guideline": guideline,
            "thresholds": {
                "volume_threshold_ml": volume_threshold_ml,
                "follicle_count_threshold": effective_follicle_thresh,
            },
            "criteria_met": {
                "volume_threshold_met": volume_met if volume_ml is not None else None,
                "follicle_count_threshold_met": count_met if count_valid else None,
            },
            "clinical_disclaimer": (
                "LƯU Ý LÂM SÀNG: Kết quả siêu âm chỉ ghi nhận hình thái buồng trứng đa nang (PCOM). "
                "Chẩn đoán xác định hội chứng buồng trứng đa nang (PCOS) bắt buộc phải do bác sĩ chuyên khoa "
                "kết hợp các triệu chứng lâm sàng (rối loạn kinh nguyệt, rậm lông, mụn trứng cá) và xét nghiệm "
                "nội tiết sinh hóa theo đồng thuận quốc tế (Rotterdam / Monash guidelines)."
            ),
        },
    }
