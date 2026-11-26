import re

import pytest

from backend.core.vinmec_labels import DANH_SACH_LOP_VINMEC_8
from backend.services.auto_assessment_service import generate_auto_assessment


def _chan_doan(nhan: str, xac_suat: float = 0.85) -> dict:
    return {"status": "PREDICTED", "suggested_label": nhan, "probabilities": {nhan: xac_suat}}


def _so_do(d1: float, d2: float = 20.0) -> dict:
    return {"calibrated": True, "max_diameter_mm": d1, "ortho_diameter_mm": d2}


@pytest.mark.parametrize(
    ("nhan", "d1", "iota", "orads"),
    [
        ("simple_cyst", 30.1, "Nang đơn thùy dịch trong", "O-RADS 2"),
        ("simple_cyst", 99.9, "Nang đơn thùy dịch trong", "O-RADS 2"),
        ("simple_cyst", 100, "Nang đơn thùy dịch trong", "O-RADS 3"),
        ("teratoma", 99.9, "Nang đơn thùy có phần đặc", "O-RADS 2"),
        ("teratoma", 100, "Nang đơn thùy có phần đặc", "O-RADS 3"),
        ("chocolate_cyst", 45, "Nang đơn thùy", "O-RADS 2"),
        ("chocolate_cyst", 120, "Nang đơn thùy", "O-RADS 3"),
        ("serous_cystadenoma", 60, "Nang đơn thùy", "O-RADS 2"),
        ("serous_cystadenoma", 100, "Nang đơn thùy", "O-RADS 3"),
        ("mucinous_cystadenoma", 25, "Nang nhiều thùy", "O-RADS 3"),
        ("theca_cell_tumor", 50, "Khối u đặc", "O-RADS 4"),
        ("high_grade_serous_cystadenocarcinoma", 20, "Nang nhiều thùy có phần đặc", "O-RADS 5"),
    ],
)
def test_bang_luat_theo_nhan_va_d1(nhan, d1, iota, orads):
    ket_qua = generate_auto_assessment(_chan_doan(nhan), _so_do(d1))
    assert ket_qua is not None
    assert ket_qua["suggested_iota"] == iota
    assert ket_qua["suggested_orads"] == orads
    assert ket_qua["requires_clinician_confirmation"] is True
    assert ket_qua["research_use_only"] is True
    assert ket_qua["source"] == "ai_suggested_autofill"
    assert ket_qua["confidence"] == 0.85
    # The UI flags notes whose O-RADS differs from the selected category.
    assert f"{orads}." in ket_qua["suggested_notes"]
    assert len(ket_qua["suggested_morphology_desc"]) <= 100


@pytest.mark.parametrize(
    ("d1", "man_kinh", "orads"),
    [
        (29.9, "PRE", "O-RADS 1"),
        (30, "PRE", "O-RADS 1"),
        (30, "POST", "O-RADS 2"),
        (12, "POST", "O-RADS 2"),
        (30, None, None),
        (30, "UNKNOWN", None),
        (30.1, None, "O-RADS 2"),
    ],
)
def test_nang_don_gian_le_30mm_theo_tinh_trang_man_kinh(d1, man_kinh, orads):
    ket_qua = generate_auto_assessment(_chan_doan("simple_cyst"), _so_do(d1), {"menopausal_status": man_kinh})
    assert ket_qua is not None
    assert ket_qua["suggested_orads"] == orads
    if orads is None:
        assert "tình trạng mãn kinh" in ket_qua["suggested_notes"]
        assert not re.search(r"O-RADS\s*\d", ket_qua["suggested_notes"])


def test_auto_assessment_withholds_legacy_normal_ovary_label():
    assert "normal_ovary" in DANH_SACH_LOP_VINMEC_8
    assert generate_auto_assessment(_chan_doan("normal_ovary", 0.999), _so_do(150)) is None


def test_van_ban_mau_chen_kich_thuoc():
    ket_qua = generate_auto_assessment(_chan_doan("simple_cyst"), _so_do(42, 35))
    assert ket_qua is not None
    assert "kích thước 42x35 mm" in ket_qua["suggested_notes"]
    assert ket_qua["suggested_notes"].startswith("Nang đơn giản")


def test_canh_bao_do_chi_cho_ung_thu():
    for nhan in DANH_SACH_LOP_VINMEC_8:
        if nhan == "normal_ovary":
            continue
        ket_qua = generate_auto_assessment(_chan_doan(nhan), _so_do(50))
        assert ket_qua is not None
        la_ung_thu = nhan == "high_grade_serous_cystadenocarcinoma"
        assert ket_qua["critical_alert"] is la_ung_thu
        assert ket_qua["alert_code"] == ("CRITICAL_ALERT" if la_ung_thu else None)


@pytest.mark.parametrize(
    "so_do",
    [
        None,
        {"calibrated": False, "max_diameter_mm": 42, "ortho_diameter_mm": 35},
        {"calibrated": True, "max_diameter_mm": None, "ortho_diameter_mm": None},
        {"calibrated": True, "max_diameter_mm": float("nan"), "ortho_diameter_mm": 10},
    ],
)
def test_chua_hieu_chuan_khong_doan_orads_phu_thuoc_kich_thuoc(so_do):
    ket_qua = generate_auto_assessment(_chan_doan("simple_cyst"), so_do)
    assert ket_qua is not None
    assert ket_qua["suggested_orads"] is None
    assert not re.search(r"O-RADS\s*\d", ket_qua["suggested_notes"])
    assert "chưa hiệu chuẩn" in ket_qua["suggested_notes"]
    # Size-independent categories still apply.
    ung_thu = generate_auto_assessment(_chan_doan("high_grade_serous_cystadenocarcinoma"), so_do)
    assert ung_thu is not None and ung_thu["suggested_orads"] == "O-RADS 5"


@pytest.mark.parametrize(
    "chan_doan",
    [
        None,
        {"status": "ABSTAIN", "suggested_label": None},
        {"status": "UNAVAILABLE", "reason": "CLASSIFIER_BUSY"},
        {"status": "PREDICTED", "suggested_label": "invented"},
    ],
)
def test_khong_goi_y_khi_khong_co_nhan_tin_cay(chan_doan):
    assert generate_auto_assessment(chan_doan, _so_do(42)) is None


def test_only_simple_cyst_is_described_as_anechoic_unilocular():
    # Endometrioma content is ground glass; an image label cannot observe serous cyst content.
    from backend.services.assessment_suggestion_service import (
        VALID_IOTA_MORPHOLOGY_VALUES,
        evaluate_clinical_morphology,
    )

    # Only classes whose definition fixes the IOTA category fill it; the others stay unknown.
    expected = {
        "simple_cyst": "Nang đơn thùy dịch trong", "theca_cell_tumor": "Khối u đặc",
        "chocolate_cyst": None, "serous_cystadenoma": None, "teratoma": None, "mucinous_cystadenoma": None,
        "high_grade_serous_cystadenocarcinoma": None,
    }
    for label, value in expected.items():
        result = evaluate_clinical_morphology({"status": "PREDICTED", "suggested_label": label, "probabilities": {label: 0.9}})
        assert result["value"] == value and (value is None or value in VALID_IOTA_MORPHOLOGY_VALUES), label
    assert "Nang đơn thùy dịch trong" in VALID_IOTA_MORPHOLOGY_VALUES  # stored legacy values stay valid
