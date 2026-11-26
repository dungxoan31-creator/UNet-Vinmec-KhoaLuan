from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.routers import cases
from backend.app.security import get_current_user
from backend.db.database import (
    AuditLogModel,
    FacilityModel,
    ImageModel,
    PatientModel,
    ReviewModel,
    SessionLocal,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
)


def _review_single_image(db, visit):
    image = ImageModel(id=str(uuid4()), visit_id=visit.id, filename="synthetic.png", raw_path="synthetic.png",
                       laterality="L", quality_status="ACCEPTED")
    db.add(image)
    db.flush()
    db.add(ReviewModel(id=str(uuid4()), image_id=image.id, doctor_user_id=visit.assignee_id,
                       doctor_action="REJECTED_ALL",
                       clinical_notes="Đã đối chiếu ảnh tổng hợp bên trái.",
                       verified_mask_rle={"shape": [1, 1], "counts": [1], "first_val": 0}))
    db.flush()
    visit.report_status = "REVIEWED"


def intake_headers():
    return {"Idempotency-Key": str(uuid4())}


def registration():
    return {
        "display_name": f"Đặng Ánh {uuid4().hex}",
        "birth_date": "1995-04-15",
        "gender": "female",
        "national_id": str(uuid4().int % 10**12).zfill(12),
        "phone": "0900214789",
    }


def test_intake_lookup_duplicate_resolution_and_retry(doctor_access):
    original = registration()
    key = intake_headers()
    url = "/api/patient-directory?start_exam=true&resolve_duplicates=true"
    with TestClient(app) as client:
        created = client.post(url, json=original, headers=key)
        assert created.status_code == 201, created.text
        patient = created.json()
        selected = client.get(f"/api/patient-directory/{patient['id']}?intake=true").json()
        assert selected["study_id"] is None
        assert selected["unfinished_exam_confirmation"]
        assert selected["phone"].endswith(original["phone"][-4:])
        assert selected["phone"] != original["phone"]
        assert client.post(url, json=original, headers=key).json()["study_id"] == patient["study_id"]
        assert client.get("/api/cases/intake-recovery", headers=key).json()["study_id"] == patient["study_id"]

        for term in (patient["patient_code"].lower(), original["national_id"], "  dang   anh  " + original["display_name"].split()[-1]):
            found = client.post("/api/patient-directory/search?intake=true", json={"search_text": term})
            assert found.status_code == 200, found.text
            assert [row["id"] for row in found.json()["items"]] == [patient["id"]]
            identity = found.json()["items"][0]
            assert identity["phone"] == selected["phone"]
            assert identity["birth_year"] == 1995
            assert "birth_date" not in identity and "national_id" not in identity
            full = client.post("/api/patient-directory/search?intake=true&include_identity=true",
                               json={"search_text": term})
            assert full.status_code == 200
            full_identity, = full.json()["items"]
            assert full_identity["id"] == patient["id"]
            assert full_identity["birth_date"] == original["birth_date"]
            assert full_identity["phone"] == original["phone"]
            assert full_identity.get("national_id") == (original["national_id"] if term == original["national_id"] else None)
        listing = client.get("/api/patient-directory?intake=true").json()
        listed = next(row for row in listing["items"] if row["id"] == patient["id"])
        assert listed["phone"] == selected["phone"]
        assert "national_id" not in listed
        partial = client.post("/api/patient-directory/search?intake=true", json={"search_text": patient["patient_code"][:-1]})
        assert partial.json()["total"] == 0

        confirmed = client.post(url, json=original, headers=intake_headers())
        assert confirmed.status_code == 409, confirmed.text
        assert confirmed.json()["detail"]["code"] == "confirmed_duplicate"
        assert confirmed.json()["detail"]["patients"][0]["id"] == patient["id"]
        distinct = {**original, "national_id": str(uuid4().int % 10**12).zfill(12)}
        possible = client.post(url, json=distinct, headers=intake_headers())
        assert possible.status_code == 409, possible.text
        assert possible.json()["detail"]["code"] == "possible_duplicate"
        confirmed = client.post(url + "&confirm_distinct=true", json=original, headers=intake_headers())
        assert confirmed.status_code == 409
        distinct_url = url + "&confirm_distinct=true"
        assert client.post(distinct_url, json=distinct, headers=intake_headers()).status_code == 409
        confirmation = possible.json()["detail"]["confirmation"]
        accepted = client.post(distinct_url, json=distinct, headers={
            **intake_headers(), "X-Intake-Confirmation": confirmation,
        })
        assert accepted.status_code == 201, accepted.text
        assert accepted.json()["id"] != patient["id"]
        third = {**distinct, "national_id": str(uuid4().int % 10**12).zfill(12)}
        stale_confirmation = client.post(distinct_url, json=third, headers={
            **intake_headers(), "X-Intake-Confirmation": confirmation,
        })
        assert stale_confirmation.status_code == 409
        assert stale_confirmation.json()["detail"]["confirmation"] != confirmation


def test_intake_search_keeps_same_name_rows_distinct_and_audits_without_identifiers(doctor_access):
    first = registration()
    second = {**registration(), "display_name": first["display_name"],
              "birth_date": "1995-06-22", "phone": "0900015678"}
    with TestClient(app) as client:
        a = client.post("/api/patient-directory", json=first).json()
        b = client.post("/api/patient-directory", json=second).json()
        response = client.post("/api/patient-directory/search?intake=true&include_identity=true",
                               json={"search_text": first["display_name"]})
        assert response.status_code == 200
        rows = {row["id"]: row for row in response.json()["items"]}
        assert set(rows) == {a["id"], b["id"]}
        for saved, supplied in [(a, first), (b, second)]:
            row = rows[saved["id"]]
            assert (row["patient_code"], row["birth_date"], row["phone"]) == (
                saved["patient_code"], supplied["birth_date"], supplied["phone"],
            )
            assert row.get("national_id") is None
    with SessionLocal() as db:
        audits = db.query(AuditLogModel).filter_by(action_type="CLINICAL_INTAKE_PATIENT_SEARCH").all()
        assert audits
        assert all(first["display_name"] not in str(event.details) and first["phone"] not in str(event.details)
                   and first["national_id"] not in str(event.details) for event in audits)


def test_intake_search_restricts_sensitive_fields_by_role_and_facility(doctor_access, monkeypatch):
    payload = registration()
    search = "/api/patient-directory/search?intake=true&include_identity=true"
    with TestClient(app) as client:
        created = client.post("/api/patient-directory", json=payload)
        assert created.status_code == 201
        with monkeypatch.context() as patch:
            patch.setitem(app.dependency_overrides, get_current_user, lambda: UserModel(
                id="test-doctor", facility_id="FAC-OTHER",
                role_grants=[UserRoleGrantModel(role="DOCTOR")],
            ))
            assert client.post(search, json={"search_text": payload["national_id"]}).json()["items"] == []
            patch.setitem(app.dependency_overrides, get_current_user, lambda: UserModel(
                id="test-doctor", facility_id="FAC-DEFAULT-TEST",
                role_grants=[UserRoleGrantModel(role="ADMIN")],
            ))
            denied = client.post(search, json={"search_text": payload["national_id"]})
            assert denied.status_code == 403
            assert payload["national_id"] not in denied.text
            assert payload["phone"] not in denied.text
        general = client.post("/api/patient-directory/search?include_identity=true",
                              json={"search_text": payload["national_id"]})
        assert general.status_code == 200
        assert payload["national_id"] not in general.text


def test_intake_case_confirmation_and_concurrent_retry(doctor_access):
    with TestClient(app) as client:
        patient = client.post("/api/patient-directory", json=registration()).json()
        body = {"patient_directory_id": patient["id"], "study_date": "2026-11-21"}
        url = "/api/cases?confirm_unfinished=false"

        def create(key):
            return client.post(url, json=body, headers=key)

        key = intake_headers()
        with ThreadPoolExecutor(max_workers=3) as pool:
            first, retry, other = list(pool.map(create, (key, key, intake_headers())))
        if first.status_code == 409:
            assert retry.status_code == 409
            assert other.status_code == 200
        else:
            assert first.status_code == retry.status_code == 200
            assert first.json()["study_id"] == retry.json()["study_id"]
            assert other.status_code == 409
        rejected = first if first.status_code == 409 else other
        confirmation = rejected.json()["detail"]["confirmation"]
        confirm_url = "/api/cases?confirm_unfinished=true"

        def create_confirmed(headers):
            return client.post(confirm_url, json=body, headers=headers)

        confirmation_header = {"X-Intake-Confirmation": confirmation}
        headers = [{**intake_headers(), **confirmation_header} for _ in range(2)]
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(create_confirmed, headers))
        assert sorted(response.status_code for response in outcomes) == [200, 409]
        index = next(i for i, response in enumerate(outcomes) if response.status_code == 200)
        assert create_confirmed(headers[index]).json()["study_id"] == outcomes[index].json()["study_id"]
        with SessionLocal() as db:
            assert db.query(StudyModel).filter_by(patient_id=patient["id"]).count() == 2
            signed = db.get(StudyModel, outcomes[index].json()["study_id"])
            _review_single_image(db, signed)
            db.commit()
            revision = signed.review_revision
            visit_id = signed.id
        approval = client.post(f"/api/cases/{visit_id}/sign-off", json={
            "expected_revision": revision, "final_status": "APPROVED", "conclusion": "Synthetic reviewed result",
        })
        assert approval.status_code == 200, approval.text
        unfinished = client.post("/api/workspace/cases/search", json={
            "patient_directory_id": patient["id"], "intake_unfinished": True,
        }).json()
        assert unfinished["total"] == 1
        assert unfinished["items"][0]["study_id"] != outcomes[index].json()["study_id"]


def test_new_exam_ignores_previous_doctor_assignment_and_facility_scope(doctor_access):
    with SessionLocal() as db:
        colleague = db.query(UserModel).filter_by(id="test-bacsi").one()
        me = db.query(UserModel).filter_by(id="test-doctor").one()
        facility = me.facility_id
        db.merge(FacilityModel(id="FAC-OTHER", facility_code="FAC-OTHER", name="Other"))
        row = PatientModel(
            id=str(uuid4()), display_name="Lịch sử BS khác", facility_id=facility, received_by_id=colleague.id,
            birth_date="1990-01-01", phone="0900000000", gender="female",
            national_id_hmac="synthetic-hmac")
        other = PatientModel(
            id=str(uuid4()), display_name="Khác cơ sở", facility_id="FAC-OTHER",
            birth_date="1990-01-01", phone="0900000001", gender="female",
            national_id_hmac="synthetic-hmac-2")
        db.add_all([row, other])
        db.flush()
        old = StudyModel(id=str(uuid4()), patient_id=row.id, facility_id=facility,
                         assignee_id=colleague.id, study_date="2026-11-01")
        db.add(old)
        db.flush()
        _review_single_image(db, old)
        old.exam_status = "COMPLETED"
        db.commit()
        patient_id, old_id, other_id, my_id, colleague_id = row.id, old.id, other.id, me.id, colleague.id
    body = {"patient_directory_id": patient_id, "study_date": "2026-11-21"}
    with TestClient(app) as client:
        created = client.post("/api/cases?confirm_unfinished=false", json=body, headers=intake_headers())
        assert created.status_code == 200, created.text
        assert created.json()["patient_directory_id"] == patient_id
        denied = client.post("/api/cases", json={**body, "patient_directory_id": other_id},
                             headers=intake_headers())
        assert denied.status_code == 404
        # Ownership still guards the colleague's existing study.
        other_study = client.post(f"/api/cases/{old_id}/exam-status", json={"action": "start", "expected_revision": 0})
        assert other_study.status_code in (403, 404, 409), other_study.text
        app.dependency_overrides.pop(get_current_user, None)
        assert client.post("/api/cases", json=body, headers=intake_headers()).status_code in (401, 403)
    with SessionLocal() as db:
        new = db.get(StudyModel, created.json()["study_id"])
        assert new.assignee_id == my_id and new.id != old_id
        before = db.get(StudyModel, old_id)
        assert (before.assignee_id, before.exam_status, before.report_status) == (colleague_id, "COMPLETED", "REVIEWED")


def test_registration_rolls_back_if_first_case_fails(doctor_access, monkeypatch):
    payload = registration()

    def fail(*args, **kwargs):
        raise RuntimeError("Simulated failure before case commit")

    with monkeypatch.context() as patch, TestClient(app) as client:
        patch.setattr(cases, "create_study", fail)
        failed = client.post("/api/patient-directory?start_exam=true", json=payload, headers=intake_headers())
        assert failed.status_code == 500
    with SessionLocal() as db:
        assert not db.query(PatientModel).filter_by(display_name=payload["display_name"]).count()


def test_inactive_duplicate_preserves_reservation_without_disclosing_record(doctor_access):
    payload = registration()
    with TestClient(app) as client:
        created = client.post("/api/patient-directory", json=payload)
        assert created.status_code == 201, created.text
        patient_id = created.json()["id"]
        path = f"/api/patient-directory/{patient_id}"
        # The DELETE route is retired (405); inactive rows still exist from earlier data, so seed one directly.
        with SessionLocal() as db:
            db.get(PatientModel, patient_id).is_active = False
            db.commit()
        assert client.get(path).status_code == 404
        assert client.post("/api/patient-directory", json=payload).status_code == 409
        response = client.post(
            "/api/patient-directory?start_exam=true&resolve_duplicates=true", json=payload, headers=intake_headers(),
        )
    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "confirmed_duplicate"
    assert detail["patients"] == []
    assert "không còn hoạt động" in detail["message"]
    assert patient_id not in response.text
