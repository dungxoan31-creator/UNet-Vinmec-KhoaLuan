from backend.schemas.schemas import CreateCaseRequest


def test_case_can_record_unconfirmed_laterality():
    ca_benh = CreateCaseRequest(
        patient_directory_id="900000117", study_date="2026-10-21", active_ovary_side="UNKNOWN"
    )
    assert ca_benh.active_ovary_side == "UNKNOWN"
