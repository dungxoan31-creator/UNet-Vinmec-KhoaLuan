import numpy as np

from backend.services.inference_engine import synthesize_multibranch_findings

PROBABILITIES = {
    "simple_cyst": 0.80,
    "serous_cystadenoma": 0.10,
    "mucinous_cystadenoma": 0.05,
    "chocolate_cyst": 0.02,
    "teratoma": 0.01,
    "theca_cell_tumor": 0.01,
    "high_grade_serous_cystadenocarcinoma": 0.01,
    "normal_ovary": 0.0,
}


def hoan_tat_ket_qua_ghi_nhan_bac_si_lam_sang():
    return {
        "assessment_source": "clinician",
        "modality": "ultrasound_2d",
        "ultrasound_exam_complete": True,
        "max_diameter_mm": 35.0,
        "locules_count": 1,
        "has_solid_component": False,
        "papillary_projections_count": 0,
        "fluid_echogenicity": "anechoic",
        "acoustic_shadowing": False,
        "wall_irregular": False,
        "color_score": 1,
        "has_ascites": False,
        "has_peritoneal_nodules": False,
    }


def test_estimated_mask_features_are_not_automatically_sent_to_cdss():
    img_gray = np.full((512, 512), 40, dtype=np.uint8)
    mat_na = np.zeros((512, 512), dtype=np.uint8)
    mat_na[200:300, 200:300] = 1
    img_gray[200:300, 200:300] = 5

    findings = synthesize_multibranch_findings(
        ma_ca_chup="STUDY-TEST-001",
        side="right",
        khoang_cach_diem_anh_mm=0.2,
        danh_sach_phep_do_ton_thuong={"longest_diameter_mm": 25.0},
        danh_sach_phep_do_nang_noan=None,
        lesion_probs=PROBABILITIES,
        anh_xam=img_gray,
        mat_na_nhi_phan=mat_na,
    )

    assert findings["study_id"] == "STUDY-TEST-001"
    assert findings["side"] == "right"
    assert findings["follicles"] is None
    assert findings["ai_diagnosis"]["pcos_suggestion"] is None
    assert "cdss_raw" not in findings["ai_diagnosis"]
    assert findings["ai_diagnosis"]["orads_suggested"]["complete"] is False


def test_explicit_clinician_findings_use_nested_orads_category_mapping():
    findings = synthesize_multibranch_findings(
        ma_ca_chup="STUDY-TEST-002",
        side="left",
        lesion_probs=PROBABILITIES,
        ket_qua_ghi_nhan_bac_si_lam_sang=hoan_tat_ket_qua_ghi_nhan_bac_si_lam_sang(),
    )

    chan_doan = findings["ai_diagnosis"]
    assert chan_doan["cdss_raw"]["status"] == "RULE_MATCHED"
    assert chan_doan["cdss_raw"]["orads_stratification"]["category"] == "O-RADS 2"
    assert chan_doan["orads_suggested"]["category"] == "O-RADS 2"


def test_missing_clinician_descriptors_are_not_marked_complete():
    findings = synthesize_multibranch_findings(
        ma_ca_chup="STUDY-TEST-003",
        side="left",
        lesion_probs=PROBABILITIES,
        ket_qua_ghi_nhan_bac_si_lam_sang={
            "assessment_source": "clinician",
            "modality": "ultrasound_2d",
            "max_diameter_mm": 40.0,
        },
    )

    chan_doan = findings["ai_diagnosis"]
    assert chan_doan["cdss_raw"]["status"] == "INSUFFICIENT_DATA"
    assert chan_doan["cdss_raw"]["orads_stratification"]["missing_fields"]
    assert chan_doan["orads_suggested"]["complete"] is False
    assert chan_doan["orads_suggested"]["category"] is None


def test_synthesize_abstains_on_invalid_probability_vector():
    findings = synthesize_multibranch_findings(
        ma_ca_chup="STUDY-TEST-004",
        side="left",
        lesion_probs={"simple_cyst": float("nan")},
    )

    assert findings["ai_diagnosis"]["abstain"] is True
    assert findings["ai_diagnosis"]["malignancy_risk"] is None
