"""Research-only IOTA/O-RADS suggestions from the VINMEC image label and caliper size.

A suggestion is only a pre-fill for the doctor's form: it never replaces
clinician-entered descriptors, and every result requires clinician confirmation.
"""

import math
from typing import Any

# label -> (Vietnamese label, IOTA option, short morphology, conclusion template,
#           fixed O-RADS or None, size thresholds as (D1 < bound_mm -> category))
_LUAT: dict[str, tuple[str, str, str, str, str | None, tuple[tuple[float, str], ...]]] = {
    "normal_ovary": (
        "Buồng trứng bình thường",
        "",
        "Buồng trứng cấu trúc bình thường",
        "Hình ảnh buồng trứng bình thường, không ghi nhận khối khu trú nghi ngờ.",
        "O-RADS 1",
        (),
    ),
    "simple_cyst": (
        "Nang đơn giản",
        "Nang đơn thùy dịch trong",
        "Nang dịch trong đơn thùy, bờ mỏng đều",
        "Tổn thương dạng nang đơn thùy dịch trong, bờ đều, kích thước {kich_thuoc}. Hướng tới nang đơn giản lành tính.",
        None,
        # D1 <= 30 mm depends on menopausal status; handled in generate_auto_assessment.
        ((100, "O-RADS 2"), (math.inf, "O-RADS 3")),
    ),
    "teratoma": (
        "U quái",
        "Nang đơn thùy có phần đặc",
        "Cấu trúc hỗn hợp, âm vang dày, bóng cản âm",
        "Tổn thương cấu trúc hỗn hợp có thành phần âm vang dày/bóng cản âm, kích thước {kich_thuoc}. "
        "Đặc điểm điển hình của U quái (Teratoma) lành tính.",
        None,
        ((100, "O-RADS 2"), (math.inf, "O-RADS 3")),
    ),
    "chocolate_cyst": (
        "Nang lạc nội mạc tử cung",
        "Nang đơn thùy dịch trong",
        "Nang thành nhẵn, âm vang đồng nhất dạng kính mờ",
        "Tổn thương dạng nang thành nhẵn, âm vang bên trong đồng nhất dạng kính mờ (ground glass), kích thước {kich_thuoc}. "
        "Hướng tới Nang lạc nội mạc tử cung (Endometrioma).",
        None,
        ((100, "O-RADS 2"), (math.inf, "O-RADS 3")),
    ),
    "serous_cystadenoma": (
        "U nang tuyến thanh dịch",
        "Nang đơn thùy dịch trong",
        "Nang dịch trong vách mỏng, bờ đều",
        "Tổn thương dạng nang dịch trong vách mỏng, bờ đều, kích thước {kich_thuoc}. Định hướng U nang tuyến thanh dịch lành tính.",
        None,
        ((100, "O-RADS 2"), (math.inf, "O-RADS 3")),
    ),
    "mucinous_cystadenoma": (
        "U nang tuyến nhầy",
        "Nang nhiều thùy",
        "Nang nhiều vách ngăn, dịch nhầy",
        "Tổn thương dạng nang nhiều vách ngăn dịch nhầy, kích thước {kich_thuoc}. Định hướng U nang tuyến nhầy.",
        "O-RADS 3",
        (),
    ),
    "theca_cell_tumor": (
        "U tế bào vỏ",
        "Khối u đặc",
        "Khối đặc bờ rõ, bóng cản âm suy giảm phía sau",
        "Khối tổn thương đặc bờ rõ, có bóng cản âm suy giảm âm phía sau, kích thước {kich_thuoc}. "
        "Cần theo dõi sát hoặc hội chẩn chuyên khoa.",
        # O-RADS 3 vs 4 depends on Doppler colour score, which the image label cannot see; suggest the higher.
        "O-RADS 4",
        (),
    ),
    "high_grade_serous_cystadenocarcinoma": (
        "Ung thư biểu mô tuyến thanh dịch độ cao",
        "Nang nhiều thùy có phần đặc",
        "Cấu trúc phức tạp/u đặc nghi ác tính",
        "Tổn thương cấu trúc phức tạp/u đặc nghi ngờ ác tính cao, kích thước {kich_thuoc}. "
        "Đề nghị chuyển chuyên khoa Ung bướu phụ khoa đánh giá khẩn.",
        "O-RADS 5",
        (),
    ),
}


def _so_do_mm(measurements: dict[str, Any], key: str) -> float | None:
    value = measurements.get(key)
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) or value <= 0:
        return None
    return float(value)


def generate_auto_assessment(
    ai_diagnosis: dict[str, Any] | None,
    measurements: dict[str, Any] | None,
    patient_context: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Return a form pre-fill suggestion, or None when the classifier gave no confident label."""
    if not isinstance(ai_diagnosis, dict) or ai_diagnosis.get("status") != "PREDICTED":
        return None
    nhan = ai_diagnosis.get("suggested_label")
    if nhan not in _LUAT:
        return None
    nhan_vi, iota, hinh_thai, mau, orads_co_dinh, nguong = _LUAT[nhan]

    so_do = measurements if isinstance(measurements, dict) and measurements.get("calibrated") is True else {}
    d1, d2 = _so_do_mm(so_do, "max_diameter_mm"), _so_do_mm(so_do, "ortho_diameter_mm")
    kich_thuoc = f"{d1:g}x{d2:g} mm" if d1 is not None and d2 is not None else "chưa hiệu chuẩn (cần đo caliper)"
    orads = orads_co_dinh
    thieu_man_kinh = False
    if orads is None and d1 is not None:
        if nhan == "simple_cyst" and d1 <= 30:
            # ACR O-RADS US v2022: simple cyst <=3 cm is O-RADS 1 premenopausal, O-RADS 2 postmenopausal.
            man_kinh = (patient_context or {}).get("menopausal_status")
            if man_kinh is None:
                is_pre = (patient_context or {}).get("is_premenopausal")
                if is_pre is True:
                    man_kinh = "PRE"
                elif is_pre is False:
                    man_kinh = "POST"
            orads = {"PRE": "O-RADS 1", "POST": "O-RADS 2"}.get(man_kinh)
            thieu_man_kinh = orads is None
        else:
            orads = next(category for upper, category in nguong if d1 < upper)

    xac_suat = (ai_diagnosis.get("probabilities") or {}).get(nhan)
    critical = nhan == "high_grade_serous_cystadenocarcinoma"
    tom_tat = f"Gợi ý AI (RUO, chưa xác nhận): {nhan_vi}, kích thước {kich_thuoc}."
    # Without a calibrated D1 a size-dependent category is left for the doctor, not guessed.
    if orads:
        tom_tat += f" {orads}."
    elif thieu_man_kinh:
        tom_tat += " Nang ≤30 mm: cần ghi nhận tình trạng mãn kinh để gợi ý phân tầng."
    else:
        tom_tat += " Chưa đủ số đo để gợi ý O-RADS."
    return {
        "label": nhan,
        "suggested_iota": iota,
        "suggested_orads": orads,
        "suggested_morphology_desc": hinh_thai,
        "suggested_notes": f"{tom_tat}\n{mau.format(kich_thuoc=kich_thuoc)}",
        "confidence": round(float(xac_suat), 4)
        if isinstance(xac_suat, int | float) and math.isfinite(xac_suat)
        else None,
        "score_type": "uncalibrated_image_class_probability",
        "critical_alert": critical,
        "alert_code": "CRITICAL_ALERT" if critical else None,
        "requires_clinician_confirmation": True,
        "research_use_only": True,
        "source": "ai_suggested_autofill",
    }
