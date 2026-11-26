import pytest
from pydantic import ValidationError

from backend.schemas.schemas import (
    FollicleAnalysisResponse,
    FollicleItemResponse,
    GroundTruthConfirmationRequest,
    OverallMeasurements,
)


def test_partial_and_failed_analyses_keep_unknown_counts():
    for payload in ({}, {"analysis_status": "FAILED", "error_code": "REGION_SEPARATION_FAILED"}):
        response = FollicleAnalysisResponse.model_validate(payload)
        assert response.count is None
        assert response.count_in_range is None
        assert response.region_semantics == "UNCONFIRMED"
        assert response.items == []


def test_typed_items_preserve_existing_engine_provenance_and_explicit_ambiguity():
    response = FollicleAnalysisResponse.model_validate(
        {
            "count": 1,
            "analysis_status": "SUCCEEDED",
            "diameters_mm": None,
            "method": "watershed",
            "ambiguity_flags": ["AMBIGUOUS_STRUCTURE"],
            "items": [{"id": 1, "area_px": 32, "diameter_px": 6.38, "viewer_radius": 3.19}],
        }
    )
    assert isinstance(response.items[0], FollicleItemResponse)
    serialized = response.model_dump()
    assert serialized["method"] == "watershed"
    assert serialized["items"][0]["viewer_radius"] == 3.19
    assert serialized["ambiguity_flags"] == ["AMBIGUOUS_STRUCTURE"]
    assert serialized["diameters_mm"] is None


def test_both_response_contracts_accept_empty_partial_and_failed_records():
    for payload in ({}, {"count": 0}, {"analysis_status": "FAILED", "count": None}):
        overall = OverallMeasurements(
            has_lesion=False,
            total_lesions=0,
            lesions=[],
            max_diameter_mm=None,
            ortho_diameter_mm=None,
            total_area_cm2=None,
            follicles=payload,
        )
        assert isinstance(overall.follicles, FollicleAnalysisResponse)


def test_prediction_measurements_retain_pixel_geometry_and_calibration():
    payload = OverallMeasurements(
        has_lesion=True,
        total_lesions=1,
        lesions=[{
            "lesion_id": 1,
            "center": [25, 30],
            "max_diameter_mm": 8,
            "ortho_diameter_mm": 4,
            "area_cm2": 0.25,
            "perimeter_mm": 20,
            "perimeter_px": 100,
            "principal_axis_d1_px": 39,
            "principal_axis_d2_px": 19,
        }],
        max_diameter_mm=8,
        ortho_diameter_mm=4,
        max_diameter_px=40,
        ortho_diameter_px=20,
        total_area_cm2=0.25,
        calibrated=True,
        calibration_source="DICOM",
        pixel_spacing_mm=0.2,
        coordinate_space="decoded-source-image",
    ).model_dump()

    assert payload["max_diameter_px"] == 40
    assert payload["ortho_diameter_px"] == 20
    assert payload["calibration_source"] == "DICOM"
    assert payload["pixel_spacing_mm"] == 0.2
    assert payload["coordinate_space"] == "decoded-source-image"
    assert payload["lesions"][0]["perimeter_px"] == 100
    assert payload["lesions"][0]["principal_axis_d1_px"] == 39
    assert payload["lesions"][0]["principal_axis_d2_px"] == 19


def test_ground_truth_qc_requires_explicit_boolean_and_fixed_overlay_context():
    request = GroundTruthConfirmationRequest(overlay_qc_confirmed=True)
    assert request.model_dump() == {
        "overlay_qc_confirmed": True,
        "overlay_alpha": 0.4,
        "coordinate_space": "decoded-source-image",
    }
    for payload in (
        {},
        {"overlay_qc_confirmed": "true"},
        {"overlay_qc_confirmed": 1},
        {"overlay_qc_confirmed": True, "overlay_alpha": 0.35},
        {"overlay_qc_confirmed": True, "coordinate_space": "model"},
    ):
        with pytest.raises(ValidationError):
            GroundTruthConfirmationRequest.model_validate(payload)
    # Service checks that the explicit boolean is true before confirming.
    assert GroundTruthConfirmationRequest(overlay_qc_confirmed=False).overlay_qc_confirmed is False
