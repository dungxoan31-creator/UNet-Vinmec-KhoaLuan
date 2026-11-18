import pytest
from pydantic import ValidationError

from backend.schemas.schemas import (
    FollicleAnalysisResponse,
    FollicleItemResponse,
    GroundTruthConfirmationRequest,
    OverallMeasurements,
    UnifiedCaseFindingsResponse,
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
        findings = UnifiedCaseFindingsResponse(study_id="study", side="left", follicles=payload)
        assert isinstance(overall.follicles, FollicleAnalysisResponse)
        assert isinstance(findings.follicles, FollicleAnalysisResponse)
    assert UnifiedCaseFindingsResponse(study_id="study", side="left").follicles.count is None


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
