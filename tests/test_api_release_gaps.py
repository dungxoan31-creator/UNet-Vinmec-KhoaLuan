"""Release-matrix evidence for clinical write routes that had no direct API test.

Each test checks the HTTP status, the response shape and what the database kept,
including that rejected requests leave the stored row and audit trail unchanged.
"""

from backend.db.database import AuditLogModel, ImageModel, StudyModel, UserModel
from tests.test_case_leases import OWNER, duong_dan_quyen_giu, lease_api  # noqa: F401 (fixture)


def _lease_headers(client, expected_revision=None):
    lease = client.post(duong_dan_quyen_giu(), json=OWNER)
    assert lease.status_code == 200, lease.text
    headers = {
        "X-Case-Lease-Token": lease.json()["lease_token"],
        "X-Case-Page-Instance-Id": OWNER["page_instance_id"],
    }
    if expected_revision is not None:
        headers["X-Case-Expected-Revision"] = str(expected_revision)
    return headers


def _study_state(test_session):
    with test_session() as db:
        study = db.get(StudyModel, "lease-study")
        audits = db.query(AuditLogModel).filter_by(entity_id="lease-study", action_type="INTAKE_SIDES_UPDATED").count()
        return (study.ovary_side, study.contralateral_status, study.menopausal_status, study.review_revision or 0, audits)


def test_intake_sides_requires_lease_validates_and_records_one_audited_revision(lease_api):  # noqa: F811
    client, _, test_session = lease_api
    url = "/api/cases/lease-study/intake-sides"
    body = {"active_ovary_side": "LEFT", "contralateral_status": "NOT_VISUALIZED", "menopausal_status": "PRE",
            "expected_revision": 0}
    before = _study_state(test_session)

    assert client.put(url, json=body).status_code == 423
    assert _study_state(test_session) == before

    headers = _lease_headers(client)
    missing_status = client.put(url, json={**body, "contralateral_status": "UNKNOWN"}, headers=headers)
    assert missing_status.status_code == 422, missing_status.text
    assert _study_state(test_session) == before

    saved = client.put(url, json=body, headers=headers)
    assert saved.status_code == 200, saved.text
    data = saved.json()
    assert data["study_id"] == "lease-study"
    assert data["ovary_side"] == "LEFT"
    assert data["contralateral_status"] == "NOT_VISUALIZED"
    assert data["menopausal_status"] == "PRE"
    assert data["review_revision"] == 1
    assert {"status", "exam_status", "assignee_id", "patient_linked"} <= data.keys()
    assert _study_state(test_session) == ("LEFT", "NOT_VISUALIZED", "PRE", 1, 1)

    stale = client.put(url, json={**body, "active_ovary_side": "RIGHT"}, headers=headers)
    assert stale.status_code == 409, stale.text
    assert _study_state(test_session) == ("LEFT", "NOT_VISUALIZED", "PRE", 1, 1)


def test_intake_sides_is_frozen_once_an_image_exists_even_by_visit_number(lease_api):  # noqa: F811
    client, _, test_session = lease_api
    with test_session() as db:
        db.get(StudyModel, "lease-study").visit_no = "482913"
        db.add(ImageModel(id="sides-image", study_id="lease-study", filename="s.png", raw_path="s.png",
                          width=64, height=64))
        db.commit()
    before = _study_state(test_session)
    headers = _lease_headers(client)
    body = {"active_ovary_side": "BOTH", "expected_revision": 0}

    # By study ID the image guard answers 409; by visit number the lease lookup
    # (keyed by study ID) answers 404, so neither path can change laterality.
    for path_id, expected in (("lease-study", 409), ("482913", 404)):
        changed = client.put(f"/api/cases/{path_id}/intake-sides", json=body, headers=headers)
        assert changed.status_code == expected, (path_id, changed.status_code, changed.text)
        assert _study_state(test_session) == before


def _calibration_state(test_session):
    with test_session() as db:
        image = db.get(ImageModel, "cal-image")
        study = db.get(StudyModel, "lease-study")
        audits = db.query(AuditLogModel).filter_by(entity_id="cal-image", action_type="IMAGE_CALIBRATE_MANUAL").count()
        return (image.pixel_spacing_mm, image.calibration_source, study.review_revision or 0, audits)


def test_case_scoped_manual_calibration_is_lease_bound_cas_checked_and_audited(lease_api):  # noqa: F811
    client, active_user, test_session = lease_api
    with test_session() as db:
        db.add(ImageModel(id="cal-image", study_id="lease-study", filename="c.png", raw_path="c.png",
                          width=100, height=100, pixel_spacing_mm=0.2))
        db.add(StudyModel(id="other-study", patient_id="lease-patient", study_date="2026-10-21", status="PENDING",
                          assignee_id="lease-doctor"))
        db.commit()
    url = "/api/cases/lease-study/images/cal-image/calibrate"
    body = {"point1": [0, 0], "point2": [50, 0], "known_distance_mm": 20}
    before = _calibration_state(test_session)

    assert client.post(url, json=body, headers={"X-Case-Expected-Revision": "0"}).status_code == 423
    assert _calibration_state(test_session) == before

    wrong_case = client.post("/api/cases/other-study/images/cal-image/calibrate", json=body)
    assert wrong_case.status_code == 404, wrong_case.text
    assert _calibration_state(test_session) == before

    headers = _lease_headers(client, expected_revision=0)
    degenerate = client.post(url, json={**body, "point2": [0, 0]}, headers=headers)
    assert degenerate.status_code == 422, degenerate.text
    assert _calibration_state(test_session) == before

    saved = client.post(url, json=body, headers=headers)
    assert saved.status_code == 200, saved.text
    data = saved.json()
    assert data == {
        "image_id": "cal-image",
        "study_id": "lease-study",
        "review_revision": 1,
        "pixel_spacing_mm": data["pixel_spacing_mm"],
        "calibration_source": "MANUAL_CALIPER",
        "calibrated": True,
        "confidence": 1.0,
    }
    assert abs(data["pixel_spacing_mm"] - 0.4) < 1e-9
    assert _calibration_state(test_session) == (data["pixel_spacing_mm"], "MANUAL_CALIPER", 1, 1)
    after = _calibration_state(test_session)

    stale = client.post(url, json={**body, "known_distance_mm": 30}, headers=headers)
    assert stale.status_code == 409, stale.text
    assert _calibration_state(test_session) == after

    active_user["value"] = UserModel(id="lease-admin", full_name="Admin", role="ADMIN")
    admin = client.post(url, json={**body, "known_distance_mm": 30}, headers={**headers, "X-Case-Expected-Revision": "1"})
    assert admin.status_code in {403, 404, 423}, admin.text
    assert _calibration_state(test_session) == after


def test_iqa_warning_override_is_lease_bound_cas_checked_idempotent_and_audited(lease_api, monkeypatch):  # noqa: F811
    import numpy as np

    from backend.app.routers import inference

    client, active_user, test_session = lease_api
    with test_session() as db:
        db.add(ImageModel(id="iqa-image", study_id="lease-study", filename="q.png", raw_path="q.png", width=64, height=64))
        db.commit()
    verdict = {"is_suitable": True, "checklist": [{"status": "WARN", "code": "LOW_CONTRAST"}]}
    monkeypatch.setattr(inference, "decode_ultrasound_image", lambda _path: np.zeros((64, 64, 3), dtype=np.uint8))
    monkeypatch.setattr(inference.preprocessor, "validate_ultrasound_suitability", lambda _img: verdict)

    def state():
        with test_session() as db:
            audits = db.query(AuditLogModel).filter_by(entity_id="iqa-image", action_type="IMAGE_IQA_WARNING_OVERRIDE").all()
            # The audit hook also records actor context; compare the business fields.
            business = ("study_id", "reason", "review_revision")
            return (db.get(StudyModel, "lease-study").review_revision or 0,
                    [(a.actor_id, {k: a.details.get(k) for k in business}) for a in audits])

    url = "/api/images/iqa-image/iqa-override"
    body = {"reason": "  Đã kiểm tra lại, ảnh đủ chẩn đoán  "}
    before = state()
    assert client.post(url, json=body, headers={"X-Case-Expected-Revision": "0"}).status_code == 423
    assert client.post("/api/images/missing/iqa-override", json=body, headers={"X-Case-Expected-Revision": "0"}).status_code == 404
    assert state() == before

    headers = _lease_headers(client, expected_revision=0)
    assert client.post(url, json={"reason": "ok"}, headers=headers).status_code == 422
    assert client.post(url, json=body, headers={**headers, "X-Case-Expected-Revision": "5"}).status_code == 409
    verdict["checklist"] = [{"status": "PASS"}]
    assert client.post(url, json=body, headers=headers).status_code == 422
    assert state() == before
    verdict["checklist"] = [{"status": "WARN", "code": "LOW_CONTRAST"}]

    saved = client.post(url, json=body, headers=headers)
    assert saved.status_code == 200, saved.text
    assert saved.json() == {"image_id": "iqa-image", "review_revision": 1}
    reason = body["reason"].strip()
    expected = (1, [("lease-doctor", {"study_id": "lease-study", "reason": reason, "review_revision": 1})])
    assert state() == expected

    # Retrying the acknowledged request replays it; a different reason cannot overwrite it.
    replay = client.post(url, json=body, headers=headers)
    assert replay.status_code == 200 and replay.json() == {"image_id": "iqa-image", "review_revision": 1}
    changed = client.post(url, json={"reason": "Lý do khác hoàn toàn"}, headers={**headers, "X-Case-Expected-Revision": "1"})
    assert changed.status_code == 409, changed.text
    assert state() == expected

    with test_session() as db:
        db.get(ImageModel, "iqa-image").quality_status = "REJECTED"
        db.commit()
    rejected = client.post(url, json=body, headers={**headers, "X-Case-Expected-Revision": "1"})
    assert rejected.status_code == 409
    assert state() == expected
