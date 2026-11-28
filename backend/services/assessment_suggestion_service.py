"""Clinical Assessment Suggestion Service.

Coordinates:
1. Verified data extraction
2. Clinical rule engine for IOTA morphology & ACR O-RADS US
3. Local LLM / deterministic fallback for Vietnamese notes drafting
4. Validation and structured response generation
"""

from __future__ import annotations

from typing import Any

from backend.services.auto_assessment_service import _LUAT, _so_do_mm
from backend.services.llm_assessment_service import draft_clinical_notes

VALID_IOTA_MORPHOLOGY_VALUES = frozenset(
    {
        "Nang đơn thùy dịch trong",
        "Nang đơn thùy",
        "Nang nhiều thùy",
        "Nang đơn thùy có phần đặc",
        "Nang nhiều thùy có phần đặc",
        "Khối u đặc",
    }
)

VALID_ORADS_VALUES = frozenset(
    {
        "O-RADS 0",
        "O-RADS 1",
        "O-RADS 2",
        "O-RADS 3",
        "O-RADS 4",
        "O-RADS 5",
    }
)


# Classes whose definition fixes the IOTA category: a simple cyst is unilocular anechoic by definition and a
# thecoma/fibrothecoma is a solid tumour. Other classes (dermoid, endometrioma, cystadenomas) vary in
# locularity, content and solid parts, so their label alone never fills IOTA.
LABELS_ESTABLISHING_IOTA = frozenset({"simple_cyst", "theca_cell_tumor"})

ORADS_RULE_VERSION = "ACR O-RADS US v2022"
# Physician-entered wall descriptors (echo chips) that the simple-cyst rule needs.
SMOOTH_THIN_WALL = "Thành mỏng, nhẵn"
IRREGULAR_WALL = "Thành không đều"

# Typical structured echo/wall chips per verified 8-class pathology label for AI draft pre-fill.
# Composition chips ("Dạng nang", "Dạng đặc", "Hỗn hợp") are implied by the IOTA select in the UI.
SUGGESTED_ECHO_FEATURES_BY_LABEL: dict[str, tuple[str, ...]] = {
    "simple_cyst": ("Thành mỏng, nhẵn",),
    "chocolate_cyst": ("Phản âm bên trong", "Thành mỏng, nhẵn"),
    "serous_cystadenoma": ("Thành mỏng, nhẵn",),
    "mucinous_cystadenoma": ("Có vách", "Phản âm bên trong"),
    "teratoma": ("Bóng cản âm", "Phản âm bên trong"),
    "theca_cell_tumor": ("Bóng cản âm",),
    "high_grade_serous_cystadenocarcinoma": ("Có vách", "Thành không đều"),
}


def evaluate_suggested_echo_features(ai_diagnosis: dict[str, Any] | None) -> list[str]:
    """Return typical UI echo chips for a confident 8-class prediction (research draft only)."""
    if not isinstance(ai_diagnosis, dict) or ai_diagnosis.get("status") != "PREDICTED":
        return []
    label = ai_diagnosis.get("suggested_label")
    if not isinstance(label, str) or label == "normal_ovary":
        return []
    return list(SUGGESTED_ECHO_FEATURES_BY_LABEL.get(label, ()))


def evaluate_descriptor_orads(
    morphology_value: str | None,
    features: list[str] | None,
    measurements: dict[str, Any] | None,
    patient_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """ACR O-RADS US v2022 from observed descriptors, never from an image-class label.

    Only the simple-cyst branch is computed: the other lexicon categories need descriptors the workstation
    does not capture (colour score, papillary projection count, outer contour, ascites/peritoneal nodules),
    so they stay physician-selected. O-RADS 0 is never used for missing data.
    """
    base = {"method": "DESCRIPTOR_RULES", "rule_version": ORADS_RULE_VERSION}
    feats = set(features or [])
    so_do = measurements if isinstance(measurements, dict) and measurements.get("calibrated") is True else {}
    d1 = _so_do_mm(so_do, "max_diameter_mm")
    missing = []
    if morphology_value != "Nang đơn thùy dịch trong":
        missing.append("unilocular_anechoic_cyst")
    if SMOOTH_THIN_WALL not in feats or IRREGULAR_WALL in feats:
        missing.append("smooth_thin_wall")
    if d1 is None:
        missing.append("calibrated_max_diameter_mm")
    if missing:
        return {**base, "value": None, "status": "insufficient_data", "evidence": [], "missing": missing}

    evidence = [f"Nang đơn thùy dịch trống âm, thành mỏng nhẵn, D1 {d1:g} mm"]
    if d1 <= 30:
        menopause = (patient_context or {}).get("menopausal_status")
        if menopause not in ("PRE", "POST"):
            return {**base, "value": None, "status": "insufficient_data", "evidence": evidence,
                    "missing": ["menopausal_status"]}
        value = "O-RADS 1" if menopause == "PRE" else "O-RADS 2"
        evidence.append("Tiền mãn kinh" if menopause == "PRE" else "Sau mãn kinh")
    else:
        value = "O-RADS 2" if d1 < 100 else "O-RADS 3"
    return {**base, "value": value, "status": "suggested", "evidence": evidence, "missing": []}


def evaluate_clinical_morphology(
    ai_diagnosis: dict[str, Any] | None,
) -> dict[str, Any]:
    """Evaluate IOTA lesion morphology strictly from verified classification model.

    Segmentation masks, area, or caliper alone MUST NOT be used to infer morphology.
    """
    if not isinstance(ai_diagnosis, dict) or ai_diagnosis.get("status") != "PREDICTED":
        return {
            "value": None,
            "status": "insufficient_data",
            "evidence": [],
            "missing": ["verified_morphology_classification"],
        }

    label = ai_diagnosis.get("suggested_label")
    if label == "normal_ovary" or ai_diagnosis.get("reason") == "NORMAL_OVARY_OUTSIDE_CLINICAL_SCOPE":
        return {
            "value": None,
            "status": "insufficient_data",
            "evidence": [],
            "missing": ["normal_ovary_outside_scope"],
        }

    if label not in _LUAT:
        return {
            "value": None,
            "status": "insufficient_data",
            "evidence": [],
            "missing": ["unrecognized_morphology_label"],
        }
    if label not in LABELS_ESTABLISHING_IOTA:
        # The class name does not establish locularity, content or solid parts: the morphology stays unknown.
        return {
            "value": None,
            "status": "insufficient_data",
            "evidence": [],
            "missing": ["observed_morphology_descriptors"],
        }

    nhan_vi, iota_option, _hinh_thai, _mau, _orads, _nguong = _LUAT[label]
    if iota_option not in VALID_IOTA_MORPHOLOGY_VALUES:
        return {
            "value": None,
            "status": "insufficient_data",
            "evidence": [],
            "missing": ["invalid_morphology_enum"],
        }

    probs = ai_diagnosis.get("probabilities") or {}
    prob = probs.get(label)
    prob_str = f" (độ tin cậy: {prob * 100:.1f}%)" if isinstance(prob, (int, float)) else ""

    return {
        "value": iota_option,
        "status": "suggested",
        "evidence": [f"Mô hình phân loại hình thái VINMEC: {nhan_vi}{prob_str}"],
        "missing": [],
    }


def evaluate_clinical_orads(
    morphology_result: dict[str, Any],
    ai_diagnosis: dict[str, Any] | None,
    measurements: dict[str, Any] | None,
    patient_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate ACR O-RADS US stratification strictly from rule engine.

    LLM is forbidden from guessing O-RADS. O-RADS 0 is not used as an error state.
    """
    # Label-derived proxy of ACR O-RADS US v2022; descriptors are not observed, so it is never authoritative.
    method = "IMAGE_LABEL_PROXY_ACR_O-RADS_US"
    evidence: list[str] = []
    missing: list[str] = []

    if morphology_result.get("status") != "suggested" or not isinstance(ai_diagnosis, dict):
        return {
            "value": None,
            "status": "insufficient_data",
            "method": method,
            "evidence": [],
            "missing": ["required_morphology"],
        }

    label = ai_diagnosis.get("suggested_label")
    if label not in _LUAT:
        return {
            "value": None,
            "status": "insufficient_data",
            "method": method,
            "evidence": [],
            "missing": ["unrecognized_label_rules"],
        }

    nhan_vi, _iota, _hinh_thai, _mau, orads_co_dinh, nguong = _LUAT[label]

    # Fixed category cases (e.g. mucinous_cystadenoma -> O-RADS 3, theca_cell_tumor -> O-RADS 4, high_grade -> O-RADS 5)
    if orads_co_dinh:
        evidence.append(f"Quy tắc ACR O-RADS US cho {nhan_vi}: cố định {orads_co_dinh}")
        return {
            "value": orads_co_dinh,
            "status": "suggested",
            "method": method,
            "evidence": evidence,
            "missing": [],
        }

    # Size-dependent rules require calibrated D1
    so_do = measurements if isinstance(measurements, dict) and measurements.get("calibrated") is True else {}
    d1 = _so_do_mm(so_do, "max_diameter_mm")

    if d1 is None:
        missing.append("calibrated_max_diameter_mm")
        return {
            "value": None,
            "status": "insufficient_data",
            "method": method,
            "evidence": [],
            "missing": missing,
        }

    orads_value: str | None = None

    if label == "simple_cyst" and d1 <= 30:
        # ACR O-RADS US v2022: simple cyst <= 30 mm is O-RADS 1 in premenopausal, O-RADS 2 in postmenopausal
        ctx = patient_context if isinstance(patient_context, dict) else {}
        menopausal_status = ctx.get("menopausal_status")
        if menopausal_status is None:
            is_pre = ctx.get("is_premenopausal")
            if is_pre is True:
                menopausal_status = "PRE"
            elif is_pre is False:
                menopausal_status = "POST"

        if menopausal_status == "PRE":
            orads_value = "O-RADS 1"
            evidence.append(f"Nang đơn giản {d1:g} mm (<=30 mm) ở bệnh nhân tiền mãn kinh (nang sinh lý)")
        elif menopausal_status == "POST":
            orads_value = "O-RADS 2"
            evidence.append(f"Nang đơn giản {d1:g} mm (<=30 mm) ở bệnh nhân sau mãn kinh")
        else:
            missing.append("menopausal_status")
            return {
                "value": None,
                "status": "insufficient_data",
                "method": method,
                "evidence": [f"Nang đơn giản {d1:g} mm (<=30 mm) cần tình trạng mãn kinh để phân tầng O-RADS 1 vs 2"],
                "missing": missing,
            }
    else:
        # Size threshold bands
        try:
            orads_value = next(category for upper, category in nguong if d1 < upper)
            evidence.append(f"{nhan_vi} đường kính lớn nhất {d1:g} mm phân tầng theo ACR O-RADS US: {orads_value}")
        except StopIteration:
            orads_value = None
            missing.append("size_threshold_out_of_bounds")

    if orads_value in VALID_ORADS_VALUES:
        return {
            "value": orads_value,
            "status": "suggested",
            "method": method,
            "evidence": evidence,
            "missing": [],
        }

    return {
        "value": None,
        "status": "insufficient_data",
        "method": method,
        "evidence": evidence,
        "missing": missing or ["unresolved_orads_rule"],
    }


def _resolved_sizes_with_scalebar(
    measurements: dict[str, Any] | None,
    viewer: dict[str, Any],
) -> tuple[dict[str, Any] | None, bool]:
    """Return physical-scale measurements for rule evaluation and whether they come from auto_scalebar."""
    if isinstance(viewer.get("d1_mm"), (int, float)) and not isinstance(viewer.get("d1_mm"), bool):
        provisional = bool(
            isinstance(measurements, dict)
            and measurements.get("calibrated") is not True
            and measurements.get("calibration_source") == "auto_scalebar"
        )
        return {"calibrated": True, "max_diameter_mm": viewer["d1_mm"]}, provisional
    if isinstance(measurements, dict) and measurements.get("calibrated") is True:
        return measurements, False
    if (
        isinstance(measurements, dict)
        and measurements.get("calibration_source") == "auto_scalebar"
        and _so_do_mm(measurements, "detected_pixel_spacing_mm") is not None
        and _so_do_mm(measurements, "max_diameter_px") is not None
    ):
        spacing = float(measurements["detected_pixel_spacing_mm"])
        d1_mm = round(float(measurements["max_diameter_px"]) * spacing, 1)
        d2_px = _so_do_mm(measurements, "ortho_diameter_px")
        d2_mm = round(d2_px * spacing, 1) if d2_px is not None else None
        return {
            **measurements,
            "calibrated": True,
            "max_diameter_mm": d1_mm,
            "ortho_diameter_mm": d2_mm,
        }, True
    return measurements, False


def generate_assessment_suggestions_v1(
    case_id: str,
    image_id: str | None,
    source_version: int | str | None,
    laterality: str | None,
    ai_diagnosis: dict[str, Any] | None,
    measurements: dict[str, Any] | None,
    patient_context: dict[str, Any] | None = None,
    findings: dict[str, Any] | None = None,
    include_notes: bool = True,
) -> dict[str, Any]:
    """Generate verified, structured assessment suggestions matching the Section IV specification."""
    morphology = evaluate_clinical_morphology(ai_diagnosis)
    viewer = findings if isinstance(findings, dict) else {}
    label = (
        ai_diagnosis.get("suggested_label")
        if isinstance(ai_diagnosis, dict) and ai_diagnosis.get("status") == "PREDICTED"
        else None
    )

    # When morphology is not strictly established by classifier definition alone (e.g. teratoma, chocolate cyst),
    # provide the rule-based clinical recommendation from _LUAT so the clinician's form is populated for review.
    if morphology.get("value") is None and label in _LUAT and label != "normal_ovary":
        nhan_vi, iota_option, _hinh_thai, _mau, _orads, _nguong = _LUAT[label]
        if iota_option in VALID_IOTA_MORPHOLOGY_VALUES:
            probs = ai_diagnosis.get("probabilities") or {}
            prob = probs.get(label)
            prob_str = f" (độ tin cậy: {prob * 100:.1f}%)" if isinstance(prob, (int, float)) else ""
            morphology = {
                "value": iota_option,
                "status": "suggested",
                "evidence": [f"Gợi ý hình thái IOTA từ phân loại VINMEC: {nhan_vi}{prob_str}"],
                "missing": [],
            }

    iota = viewer.get("iota") if viewer.get("iota") in VALID_IOTA_MORPHOLOGY_VALUES else morphology.get("value")
    sizes, provisional_scalebar = _resolved_sizes_with_scalebar(measurements, viewer)
    features = [f for f in viewer.get("echo_features") or [] if isinstance(f, str)]
    orads = evaluate_descriptor_orads(iota, features, sizes, patient_context)

    # If descriptor rules could not resolve O-RADS (e.g. echo chips not selected yet) and findings are provided,
    # evaluate clinical rule-based O-RADS fallback.
    if orads.get("value") is None and findings is not None:
        clinical_orads = evaluate_clinical_orads(morphology, ai_diagnosis, sizes, patient_context)
        if clinical_orads.get("value") or (label in _LUAT and label != "simple_cyst"):
            orads = clinical_orads

    if provisional_scalebar and orads.get("value"):
        orads = {
            **orads,
            "evidence": [
                *(orads.get("evidence") or []),
                "Ước tính theo thước đo tự động trên ảnh (chờ bác sĩ xác nhận)",
            ],
        }

    echo_features = evaluate_suggested_echo_features(ai_diagnosis)

    # Pass resolved iota morphology to drafting so Ollama / template writes the actual impression
    notes_orads = orads.get("value") if findings is not None else None
    notes_text, notes_status = draft_clinical_notes(
        laterality,
        measurements,
        ai_diagnosis,
        iota,
        notes_orads,
        patient_context,
        findings=findings,
    ) if include_notes else (None, "insufficient_data")

    notes = {
        "text": notes_text,
        "status": notes_status,
        "is_ai_draft": True,
    }

    # Top-level status: 'suggested' if any field has a value, else 'insufficient_data'
    has_any_suggestion = (
        morphology.get("value") is not None
        or orads.get("value") is not None
        or notes.get("text") is not None
        or bool(echo_features)
    )
    overall_status = "suggested" if has_any_suggestion else "insufficient_data"

    version_str = str(source_version) if source_version is not None else "1"

    return {
        "status": overall_status,
        "case_id": case_id,
        "image_id": image_id or "",
        "source_version": version_str,
        "morphology": morphology,
        "orads": orads,
        "notes": notes,
        "echo_features": echo_features,
    }
