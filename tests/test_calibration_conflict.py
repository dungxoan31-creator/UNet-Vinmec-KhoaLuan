"""Manual calibration that differs from the image's DICOM spacing by more than 5% is flagged, never blocked."""

import pytest

from backend.db.database import AuditLogModel, ImageModel, StudyModel
from backend.services.source_measurements import doi_chieu_hieu_chuan_dicom, du_lieu_mo_ta_hieu_chuan
from tests.test_case_leases import OWNER, duong_dan_quyen_giu, lease_api  # noqa: F401  (fixture)


@pytest.mark.parametrize(
    ("manual", "dicom", "expected_pct"),
    [
        (0.105, 0.1, None),  # exactly 5% is not "above 5%"
        (0.095, 0.1, None),
        (0.106, 0.1, 6.0),
        (0.094, 0.1, 6.0),
        (0.15, 0.1, 50.0),
        (0.15, None, None),
    ],
)
def test_conflict_is_relative_to_dicom_and_strictly_above_five_percent(manual, dicom, expected_pct):
    conflict = doi_chieu_hieu_chuan_dicom(manual, dicom)
    if expected_pct is None:
        assert conflict is None
    else:
        assert conflict == {
            "dicom_pixel_spacing_mm": dicom,
            "manual_pixel_spacing_mm": manual,
            "relative_difference_pct": expected_pct,
            "threshold_pct": 5.0,
        }


def test_stored_metadata_shows_both_values_for_manual_calibration_on_dicom_image():
    meta = du_lieu_mo_ta_hieu_chuan(0.15, 0.1, "MANUAL")
    assert meta["pixel_spacing_mm"] == 0.15 and meta["calibration_source"] == "MANUAL"
    assert meta["dicom_pixel_spacing_mm"] == 0.1
    assert meta["calibration_conflict"]["relative_difference_pct"] == 50.0
    close = du_lieu_mo_ta_hieu_chuan(0.102, 0.1, "manual_caliper")
    assert close["dicom_pixel_spacing_mm"] == 0.1 and close["calibration_conflict"] is None
    # Non-manual sources keep their existing shape.
    assert du_lieu_mo_ta_hieu_chuan(0.1, 0.1, "DICOM") == {
        "pixel_spacing_mm": 0.1,
        "calibrated": True,
        "calibration_source": "DICOM",
    }


@pytest.fixture
def calibrate(lease_api, monkeypatch, tmp_path):  # noqa: F811
    from backend.app.routers import inference

    client, _, test_session = lease_api
    dicom = {"spacing": 0.1}
    monkeypatch.setattr(inference, "trich_xuat_khoang_cach_hieu_chuan_dicom", lambda _path: dicom["spacing"])
    with test_session() as db:
        db.get(StudyModel, "lease-study").status = "ANALYZED"
        db.add(
            ImageModel(
                id="cal-image",
                study_id="lease-study",
                filename="s.dcm",
                laterality="L",
                raw_path=str(tmp_path / "s.dcm"),
                pixel_spacing_mm=0.1,
                calibration_source="DICOM",
            )
        )
        db.commit()
    lease = client.post(duong_dan_quyen_giu(), json=OWNER).json()
    state = {"revision": 0}

    def call(query):
        headers = {
            "X-Case-Lease-Token": lease["lease_token"],
            "X-Case-Page-Instance-Id": OWNER["page_instance_id"],
            "X-Case-Expected-Revision": str(state["revision"]),
        }
        response = client.post(f"/api/images/cal-image/calibrate?{query}", headers=headers)
        if response.status_code == 200:
            state["revision"] = response.json()["review_revision"]
        return response

    def last_audit():
        with test_session() as db:
            row = (
                db.query(AuditLogModel)
                .filter_by(action_type="CALIBRATE_SPACING")
                .order_by(AuditLogModel.id.desc())
                .first()
            )
            return row.details if row else None

    def image():
        with test_session() as db:
            row = db.get(ImageModel, "cal-image")
            return row.pixel_spacing_mm, row.calibration_source

    return call, last_audit, image, dicom


def test_conflicting_manual_value_is_applied_and_flagged_without_confirmation(calibrate):
    call, last_audit, image, _ = calibrate
    response = call("pixel_spacing_mm=0.15")
    assert response.status_code == 200, response.text
    assert response.json()["calibration_conflict"]["relative_difference_pct"] == 50.0
    assert image() == (0.15, "manual_caliper")
    audit = last_audit()
    assert audit["calibration_conflict"]["dicom_pixel_spacing_mm"] == 0.1
    assert audit["chosen_source"] == "MANUAL" and audit["choice_confirmed"] is False


def test_doctor_confirms_manual_value_and_choice_is_recorded(calibrate):
    call, last_audit, image, _ = calibrate
    assert call("pixel_spacing_mm=0.15&calibration_choice=MANUAL").status_code == 200
    assert image() == (0.15, "manual_caliper")
    assert last_audit()["chosen_source"] == "MANUAL" and last_audit()["choice_confirmed"] is True


def test_doctor_chooses_dicom_value_derived_by_the_server(calibrate):
    call, last_audit, image, _ = calibrate
    response = call("pixel_spacing_mm=0.15&calibration_choice=DICOM")
    assert response.status_code == 200, response.text
    assert response.json()["pixel_spacing_mm"] == 0.1
    assert image() == (0.1, "DICOM")
    audit = last_audit()
    assert audit["chosen_source"] == "DICOM" and audit["choice_confirmed"] is True
    assert audit["calibration_conflict"]["manual_pixel_spacing_mm"] == 0.15


def test_choice_without_dicom_or_unknown_choice_is_rejected_without_writes(calibrate):
    call, last_audit, image, dicom = calibrate
    assert call("pixel_spacing_mm=0.15&calibration_choice=AUTO").status_code == 422
    dicom["spacing"] = None
    assert call("pixel_spacing_mm=0.15&calibration_choice=DICOM").status_code == 422
    assert image() == (0.1, "DICOM") and last_audit() is None


def test_manual_value_within_five_percent_has_no_conflict(calibrate):
    call, last_audit, _, _ = calibrate
    response = call("pixel_spacing_mm=0.103")
    assert response.status_code == 200 and response.json()["calibration_conflict"] is None
    assert last_audit()["calibration_conflict"] is None


def test_frontend_threshold_matches_backend():
    from pathlib import Path

    from backend.services.source_measurements import NGUONG_LECH_HIEU_CHUAN_PCT

    js = (Path(__file__).resolve().parents[1] / "frontend/app/measurement-fallback.js").read_text(encoding="utf-8")
    assert f"export const CALIBRATION_CONFLICT_PCT = {NGUONG_LECH_HIEU_CHUAN_PCT:g};" in js
