from backend.services.cdss_engine import CDSSReasoningEngine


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


def test_explicit_clinician_findings_use_nested_orads_category_mapping():
    result = CDSSReasoningEngine().danh_gia_ca_benh(
        vision_findings=hoan_tat_ket_qua_ghi_nhan_bac_si_lam_sang(),
        ngu_canh_benh_nhan={},
    )

    assert result["status"] == "RULE_MATCHED"
    assert result["orads_stratification"]["category"] == "O-RADS 2"


def test_missing_clinician_descriptors_are_not_marked_complete():
    result = CDSSReasoningEngine().danh_gia_ca_benh(
        vision_findings={
            "assessment_source": "clinician",
            "modality": "ultrasound_2d",
            "max_diameter_mm": 40.0,
        },
        ngu_canh_benh_nhan={},
    )

    assert result["status"] == "INSUFFICIENT_DATA"
    assert result["orads_stratification"]["missing_fields"]
