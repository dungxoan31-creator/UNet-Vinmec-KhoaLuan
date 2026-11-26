from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import (
    AuditLogModel,
    Base,
    FacilityModel,
    ImageModel,
    PatientModel,
    StudyModel,
    UserModel,
    lay_db,
)


def test_intake_queue_orders_by_assignment_status_and_event_time_before_pagination(patient_directory_env):
    env = patient_directory_env
    mine = "dir-doctor-a"
    other = "queue-colleague"
    fixtures = [
        # Case ID, assignee, status, received hour, event hour.
        ("start-late", mine, "IN_PROGRESS", 1, 8),
        ("start-early", mine, "IN_PROGRESS", 2, 7),
        ("waiting-b", mine, "WAITING", 3, None),
        ("waiting-a", mine, "WAITING", 3, None),
        ("waiting-new", mine, "WAITING", 4, None),
        ("unassigned", None, "WAITING", 2, None),
        ("other-start", other, "IN_PROGRESS", 1, 6),
        ("other-wait", other, "WAITING", 1, None),
        ("done-mine", mine, "COMPLETED", 5, 9),
        ("done-other", other, "COMPLETED", 4, 10),
    ]
    with Session(env["engine"]) as db:
        db.add(UserModel(id=other, full_name="Queue Doctor", role="DOCTOR", facility_id="DIR-FAC-A"))
        db.flush()
        for study_id, owner, status, received, event_hour in fixtures:
            patient_id = f"p-{study_id}"
            db.add(
                PatientModel(
                    id=patient_id,
                    facility_id="DIR-FAC-A",
                    display_name=study_id,
                    received_by_id=owner,
                    created_at=datetime(2026, 11, 21, received),
                )
            )
            db.flush()
            db.add(
                StudyModel(
                    id=study_id,
                    facility_id="DIR-FAC-A",
                    patient_id=patient_id,
                    assignee_id=owner,
                    study_date="2026-11-21",
                    exam_status=status,
                    created_at=datetime(2026, 11, 21, received),
                    visit_updated_at=datetime(2026, 11, 21, 23 - received),
                )
            )
            if status == "IN_PROGRESS":
                db.add(ImageModel(id=f"image-{study_id}", study_id=study_id, filename="test.png", raw_path="test.png"))
            if event_hour is not None:
                db.add(
                    AuditLogModel(
                        entity_name="study",
                        entity_id=study_id,
                        actor_id=owner,
                        action_type="EXAM_COMPLETED" if status == "COMPLETED" else "EXAM_STARTED",
                        timestamp=datetime(2026, 11, 21, event_hour),
                    )
                )
        db.commit()

    headers = {"Authorization": f"Bearer {env['token_a']}"}

    def ids(**params):
        result = env["client"].get("/api/patient-directory", headers=headers, params=params)
        assert result.status_code == 200, result.text
        return [row["study_id"] for row in result.json()["items"]]

    expected = [
        "start-early",
        "start-late",
        "waiting-a",
        "waiting-b",
        "waiting-new",
        "unassigned",
        "other-start",
        "other-wait",
        "done-other",
        "done-mine",
    ]
    assert ids() == expected
    assert ids(prefer_active=True) == expected
    assert [value for offset in range(0, len(expected), 3) for value in ids(limit=3, offset=offset)] == expected
    assert ids(doctor_scope="mine") == expected[:5] + ["done-mine"]
    assert ids(sort="display_name", direction="desc") == [
        "start-late",
        "start-early",
        "waiting-new",
        "waiting-b",
        "waiting-a",
        "unassigned",
        "other-start",
        "other-wait",
        "done-other",
        "done-mine",
    ]


@pytest.mark.parametrize("doctor_id", ["dir-doctor-a", "dir-colleague"])
@pytest.mark.parametrize(
    "filters",
    [
        {},
        {"search": "Priority"},
        {"examination_status": "WAITING"},
        {"examination_status": "EXAMINED"},
        {"received_by": "Doctor A"},
    ],
)
def test_directory_my_pending_priority_preserves_status_dates_and_pagination(patient_directory_env, doctor_id, filters):
    env = patient_directory_env
    # Same display name deliberately: assignment priority must use IDs.
    cases = [
        ("other-old", "dir-colleague", None, "ANALYZED", 1),
        ("unassigned", None, None, None, 2),
        ("mine-fallback", None, "dir-doctor-a", "PARTIALLY_REVIEWED", 3),
        ("mine-new", "dir-doctor-a", "dir-colleague", "ANALYZED", 4),
        ("other-override", "dir-colleague", "dir-doctor-a", "ANALYZED", 5),
        ("done-other", "dir-colleague", None, "LOCKED", 10),
        ("done-mine", "dir-doctor-a", None, "REVIEWED", 9),
        ("done-approved", "dir-doctor-a", None, "APPROVED", 8),
        ("done-signed", "dir-colleague", None, "SIGNED_PRELIM", 7),
    ]
    with Session(env["engine"]) as db:
        db.add(
            UserModel(
                id="dir-colleague",
                full_name="Doctor A",
                role="DOCTOR",
                facility_id="DIR-FAC-A",
                is_active=True,
            )
        )
        db.flush()
        for patient_id, receiver, _, _, hour in cases:
            db.add(
                PatientModel(
                    id=patient_id,
                    facility_id="DIR-FAC-A",
                    display_name=f"Priority {patient_id}",
                    received_by_id=receiver,
                    created_at=datetime(2026, 11, 14, hour),
                    birth_date="1990-01-01",
                    phone="0900000000",
                    gender="female",
                    national_id_hmac=f"synthetic-hmac-{patient_id}",
                )
            )
        db.flush()
        for patient_id, _, assignee, status, hour in cases:
            if status:
                db.add(
                    StudyModel(
                        id=f"visit-{patient_id}",
                        patient_id=patient_id,
                        facility_id="DIR-FAC-A",
                        study_date="2026-11-14",
                        status=status,
                        exam_status="COMPLETED" if patient_id.startswith("done-") else "WAITING",
                        assignee_id=assignee,
                        created_at=datetime(2026, 11, 14, hour),
                    )
                )
        db.commit()
    headers = {"Authorization": "Bearer " + create_access_token({"sub": doctor_id, "uid": doctor_id})}
    pending = cases[:5]

    def pending_order(row):
        assignee = row[2] if row[3] else row[1]
        return (0 if assignee == doctor_id else 1 if assignee is None else 2, row[4])

    expected = sorted(pending, key=pending_order) + cases[5:]
    if filters.get("examination_status") == "WAITING":
        expected = expected[:5]
    elif filters.get("examination_status") == "EXAMINED":
        expected = expected[5:]
    if filters.get("received_by"):
        expected = [row for row in expected if (row[2] if row[3] else row[1])]
    expected_ids = [row[0] for row in expected]

    def listed_ids(params):
        response = env["client"].get("/api/patient-directory", headers=headers, params=params)
        assert response.status_code == 200, response.text
        assert response.json()["total"] == len(expected_ids)
        return [row["id"] for row in response.json()["items"]]

    assert listed_ids(filters) == expected_ids
    paged = []
    for offset in range(0, len(expected_ids), 2):
        paged.extend(listed_ids({**filters, "offset": offset, "limit": 2}))
    assert paged == expected_ids
    if not filters:
        response = env["client"].post(
            "/api/cases/visit-other-old/assign",
            headers=headers,
            json={"assignee_id": doctor_id, "expected_revision": 0},
        )
        assert response.status_code == 200, response.text
        pending[0] = ("other-old", "dir-colleague", doctor_id, "ANALYZED", 1)
        expected_ids = [row[0] for row in sorted(pending, key=pending_order) + cases[5:]]
        assert listed_ids({}) == expected_ids


@pytest.mark.parametrize(
    "filters",
    [
        {},
        {"search": "Queue"},
        {"search": "PID-QUEUE"},
        {"display_name": "Queue"},
        {"patient_code": "PID-QUEUE"},
        {"received_by": "Doctor A"},
        {"examination_status": "WAITING"},
        {"examination_status": "EXAMINED"},
    ],
)
def test_directory_priority_sorting_before_pagination(patient_directory_env, filters):
    env = patient_directory_env
    # Deliberately make names and directory dates disagree with visit admission order.
    cases = [
        ("waiting-first", "Zulu Queue", None, 8),
        ("waiting-visit-a", "Yankee Queue", "ANALYZED", 9),
        ("waiting-visit-b", "Xray Queue", "PARTIALLY_REVIEWED", 9),
        ("waiting-no-visit", "Whiskey Queue", None, 9),
        ("examined-new", "Bravo Queue", "LOCKED", 12),
        ("examined-old", "Alpha Queue", "REVIEWED", 10),
    ]
    with Session(env["engine"]) as db:
        for patient_id, name, status, hour in cases:
            db.add(
                PatientModel(
                    id=patient_id,
                    facility_id="DIR-FAC-A",
                    patient_code=f"PID-QUEUE-{patient_id}",
                    display_name=name,
                    received_by_id="dir-doctor-a",
                    created_at=datetime(2026, 11, 14, 1 if status else hour),
                )
            )
        db.add_all(
            [
                PatientModel(
                    id="queue-inactive",
                    facility_id="DIR-FAC-A",
                    is_active=False,
                    display_name="Queue inactive",
                    created_at=datetime(2026, 11, 14),
                ),
                PatientModel(
                    id="queue-other-facility",
                    facility_id="DIR-FAC-B",
                    display_name="Queue other",
                    created_at=datetime(2026, 11, 14),
                ),
            ]
        )
        db.flush()
        for patient_id, _, status, hour in cases:
            if status:
                db.add(
                    StudyModel(
                        id=f"visit-{patient_id}",
                        patient_id=patient_id,
                        facility_id="DIR-FAC-A",
                        study_date="2026-11-14",
                        assignee_id="dir-doctor-a",
                        status=status,
                        exam_status="COMPLETED" if patient_id.startswith("examined-") else "WAITING",
                        created_at=datetime(2026, 11, 14, hour),
                    )
                )
        db.add_all(
            [
                # An older completed visit must not classify the latest waiting visit as examined.
                StudyModel(
                    id="old-completed",
                    patient_id="waiting-visit-a",
                    facility_id="DIR-FAC-A",
                    study_date="2026-11-13",
                    status="APPROVED",
                    exam_status="COMPLETED",
                    created_at=datetime(2026, 11, 13),
                ),
                # A newer visit in another facility must not affect status or admission time.
                StudyModel(
                    id="foreign-completed",
                    patient_id="queue-other-facility",
                    facility_id="DIR-FAC-B",
                    study_date="2026-11-15",
                    status="SIGNED_PRELIM",
                    exam_status="COMPLETED",
                    created_at=datetime(2026, 11, 15),
                ),
            ]
        )
        db.commit()
    expected = [row[0] for row in cases]
    if filters.get("examination_status") == "WAITING":
        expected = expected[:4]
    elif filters.get("examination_status") == "EXAMINED":
        expected = expected[4:]
    headers = {"Authorization": "Bearer " + env["token_a"]}
    full = env["client"].get("/api/patient-directory", headers=headers, params=filters)
    assert full.status_code == 200, full.text
    assert full.json()["total"] == len(expected)
    assert [row["id"] for row in full.json()["items"]] == expected
    paged_ids = []
    for offset in range(0, len(expected), 2):
        response = env["client"].get(
            "/api/patient-directory", headers=headers, params={**filters, "limit": 2, "offset": offset}
        )
        assert response.status_code == 200, response.text
        assert response.json()["total"] == len(expected)
        paged_ids.extend(row["id"] for row in response.json()["items"])
    assert paged_ids == expected
    assert len(set(paged_ids)) == len(expected)


def test_directory_priority_ties_without_cases_use_directory_id(patient_directory_env):
    env = patient_directory_env
    with Session(env["engine"]) as db:
        for patient_id, code in [("tie-z", "PID-TIE-A"), ("tie-b", "PID-TIE-Z"), ("tie-a", None), ("tie-y", None)]:
            db.add(
                PatientModel(
                    id=patient_id,
                    patient_code=code,
                    facility_id="DIR-FAC-A",
                    display_name="Synthetic Queue tie",
                    created_at=datetime(2026, 11, 14, 8),
                )
            )
        db.commit()
    ids = []
    for offset in (0, 2):
        response = env["client"].get(
            "/api/patient-directory",
            headers={"Authorization": "Bearer " + env["token_a"]},
            params={"limit": 2, "offset": offset},
        )
        assert response.status_code == 200, response.text
        ids.extend(row["id"] for row in response.json()["items"])
    assert ids == ["tie-a", "tie-b", "tie-y", "tie-z"]


def test_directory_column_filters_before_pagination(patient_directory_env):
    from datetime import datetime

    env = patient_directory_env
    headers = {"Authorization": "Bearer " + env["token_a"]}
    with Session(env["engine"]) as db:
        for index in range(3):
            db.add(
                PatientModel(
                    id=f"filter-{index}",
                    facility_id="DIR-FAC-A",
                    patient_code=f"PID-FILTER-{index}",
                    display_name=f"Synthetic Filter {index}",
                    birth_date=f"{1990 + index}-05-02",
                    phone=f"090000000{index}",
                    received_by_id="dir-doctor-a",
                    created_at=datetime(2026, 11, 14, 18),
                )
            )
        db.flush()
        db.add_all(
            [
                StudyModel(
                    id="filter-old",
                    patient_id="filter-2",
                    facility_id="DIR-FAC-A",
                    study_date="2026-11-13",
                    status="APPROVED",
                    created_at=datetime(2026, 11, 13),
                ),
                StudyModel(
                    id="filter-new",
                    patient_id="filter-2",
                    facility_id="DIR-FAC-A",
                    study_date="2026-11-14",
                    assignee_id="dir-doctor-a",
                    created_at=datetime(2026, 11, 14, 18),
                ),
            ]
        )
        db.commit()
        visit_no = db.get(StudyModel, "filter-new").visit_no
        old_visit_no = db.get(StudyModel, "filter-old").visit_no
    filters = {
        "patient_code": "FILTER-2",
        "display_name": "Filter 2",
        "birth_year": 1992,
        "birth_date": "1992-05-02",
        "phone": "000002",
        "received_by": "Doctor A",
        "received_date": "2026-11-15",
        "examination_status": "WAITING",
        "visit_no": visit_no,
    }
    for key, value in filters.items():
        response = env["client"].get("/api/patient-directory", headers=headers, params={key: value, "limit": 1})
        assert response.status_code == 200, response.text
        data = response.json()
        if key in {"received_by", "received_date", "examination_status"}:
            assert data["total"] == 3
        else:
            assert data["total"] == 1
            assert data["items"][0]["id"] == "filter-2"
    combined = env["client"].get("/api/patient-directory", headers=headers, params=filters).json()
    assert combined["total"] == 1
    assert combined["items"][0]["id"] == "filter-2"
    for params in ({"visit_no": old_visit_no}, {"examination_status": "EXAMINED"}):
        assert env["client"].get("/api/patient-directory", headers=headers, params=params).json()["total"] == 0


def _patient_payload(overrides):
    birth_date = overrides.get("birth_date", f"{overrides.get('birth_year', 1990)}-01-01")
    return {
        "birth_date": birth_date,
        "national_id": "000000000001",
        "phone": "0900000000",
        "gender": "female",
        **overrides,
    }


@pytest.mark.parametrize("field", ["display_name", "birth_date", "national_id", "phone", "gender"])
@pytest.mark.parametrize("empty", [None, "omit"])
def test_directory_requires_all_patient_demographics(patient_directory_env, field, empty):
    env = patient_directory_env
    payload = {
        "display_name": "Synthetic Required Patient",
        "birth_date": "2004-05-06",
        "national_id": "000000000001",
        "phone": "0900000000",
        "gender": "female",
    }
    if empty == "omit":
        payload.pop(field)
    else:
        payload[field] = empty
    response = env["client"].post(
        "/api/patient-directory",
        headers={"Authorization": "Bearer " + env["token_a"]},
        json=payload,
    )
    assert response.status_code == 422, response.text


@pytest.mark.parametrize(
    "status", [None, "PENDING", "ANALYZED", "PARTIALLY_REVIEWED", "REVIEWED", "SIGNED_PRELIM", "APPROVED", "LOCKED"]
)
def test_patient_directory_examination_status(patient_directory_env, status):
    env = patient_directory_env
    headers = {"Authorization": "Bearer " + env["token_a"]}
    created = env["client"].post(
        "/api/patient-directory", headers=headers, json=_patient_payload({"display_name": "Synthetic status patient"})
    )
    assert created.status_code == 201, created.text
    assert created.json()["examination_status"] == "WAITING"
    patient_id = created.json()["id"]
    if status:
        with Session(env["engine"]) as db:
            db.add(
                StudyModel(
                    id="directory-status-visit",
                    patient_id=patient_id,
                    facility_id="DIR-FAC-A",
                    study_date="2026-11-14",
                    status=status,
                )
            )
            db.commit()
    expected = "EXAMINED" if status in {"REVIEWED", "SIGNED_PRELIM", "APPROVED", "LOCKED"} else "WAITING"
    listed = env["client"].get("/api/patient-directory", headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["items"][0]["examination_status"] == expected
    if status:
        assert listed.json()["items"][0]["study_id"] == "directory-status-visit"
    detail = env["client"].get(f"/api/patient-directory/{patient_id}", headers=headers)
    assert detail.json()["examination_status"] == expected


def test_directory_updates_preserve_required_details_and_stored_cccd(patient_directory_env):
    env = patient_directory_env
    headers = {"Authorization": "Bearer " + env["token_a"]}
    created = env["client"].post(
        "/api/patient-directory", headers=headers, json=_patient_payload({"display_name": "Synthetic Required Update"})
    )
    assert created.status_code == 201, created.text
    path = "/api/patient-directory/" + created.json()["id"]
    for field in ("birth_date", "phone", "gender", "national_id"):
        response = env["client"].put(
            path,
            headers=headers,
            json={"display_name": "Synthetic Required Update", "expected_version": 1, field: None},
        )
        assert response.status_code == 422, response.text
    updated = env["client"].put(
        path, headers=headers, json={"display_name": "Synthetic Renamed Patient", "expected_version": 1}
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["has_national_id"] is True
    assert updated.json()["birth_year"] == created.json()["birth_year"]


def test_intake_can_select_an_active_facility_doctor(patient_directory_env):
    env = patient_directory_env
    headers = {"Authorization": "Bearer " + env["token_a"]}
    with Session(env["engine"]) as db:
        db.add_all(
            [
                UserModel(
                    id="dir-colleague",
                    full_name="Colleague",
                    role="DOCTOR",
                    facility_id="DIR-FAC-A",
                    is_active=True,
                ),
                UserModel(
                    id="dir-inactive",
                    full_name="Inactive",
                    role="DOCTOR",
                    facility_id="DIR-FAC-A",
                    is_active=False,
                ),
            ]
        )
        db.commit()
    response = env["client"].get("/api/patient-directory/doctors", headers=headers)
    assert response.status_code == 200, response.text
    assert {row["id"] for row in response.json()} == {"dir-doctor-a", "dir-colleague"}
    created = env["client"].post(
        "/api/patient-directory",
        headers=headers,
        json=_patient_payload({"display_name": "Synthetic selection", "responsible_doctor_id": "dir-colleague"}),
    )
    assert created.status_code == 201, created.text
    assert created.json()["received_by"] == "Colleague"
    with Session(env["engine"]) as db:
        db.add(
            StudyModel(
                id="selected-doctor-visit",
                patient_id=created.json()["id"],
                facility_id="DIR-FAC-A",
                study_date="2026-11-14",
                assignee_id="dir-doctor-a",
            )
        )
        db.commit()
    listed = env["client"].get("/api/patient-directory", headers=headers).json()
    assert listed["items"][0]["received_by"] == "Doctor A"
    patient = created.json()
    updated = env["client"].put(
        f"/api/patient-directory/{patient['id']}",
        headers=headers,
        json={
            "display_name": patient["display_name"],
            "expected_version": patient["version"],
            "responsible_doctor_id": "dir-doctor-a",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["responsible_doctor_id"] == "dir-doctor-a"
    assert updated.json()["received_by"] == "Doctor A"
    listed = env["client"].get("/api/patient-directory", headers=headers).json()
    assert listed["items"][0]["responsible_doctor_id"] == "dir-doctor-a"
    for doctor_id in ("dir-doctor-b", "dir-inactive", "missing", None):
        rejected_update = env["client"].put(
            f"/api/patient-directory/{patient['id']}",
            headers=headers,
            json={
                "display_name": patient["display_name"],
                "expected_version": updated.json()["version"],
                "responsible_doctor_id": doctor_id,
            },
        )
        assert rejected_update.status_code == 422, rejected_update.text
    preserved = env["client"].get(f"/api/patient-directory/{patient['id']}", headers=headers).json()
    assert preserved["responsible_doctor_id"] == "dir-doctor-a"
    assert preserved["version"] == updated.json()["version"]
    for doctor_id in ("dir-doctor-b", "dir-inactive", "missing"):
        rejected = env["client"].post(
            "/api/patient-directory",
            headers=headers,
            json=_patient_payload(
                {"display_name": "Synthetic invalid", "national_id": "000000000002", "responsible_doctor_id": doctor_id}
            ),
        )
        assert rejected.status_code == 422, rejected.text


@pytest.mark.parametrize("status", ["REVIEWED", "SIGNED_PRELIM", "APPROVED", "LOCKED", "ANALYZED"])
def test_directory_edit_blocked_after_examination(patient_directory_env, status):
    env = patient_directory_env
    headers = {"Authorization": "Bearer " + env["token_a"]}
    patient = (
        env["client"]
        .post(
            "/api/patient-directory",
            headers=headers,
            json=_patient_payload({"display_name": "Synthetic edit lock"}),
        )
        .json()
    )
    with Session(env["engine"]) as db:
        db.add(
            StudyModel(
                id="edit-lock-visit",
                patient_id=patient["id"],
                facility_id="DIR-FAC-A",
                study_date="2026-11-15",
                assignee_id="dir-doctor-a",
                status=status,
            )
        )
        db.commit()
    response = env["client"].put(
        f"/api/patient-directory/{patient['id']}",
        headers=headers,
        json={
            "display_name": "Synthetic changed",
            "responsible_doctor_id": "dir-doctor-a",
            "expected_version": patient["version"],
        },
    )
    if status == "ANALYZED":
        assert response.status_code == 200, response.text
    else:
        assert response.status_code == 403, response.text
        preserved = env["client"].get(f"/api/patient-directory/{patient['id']}", headers=headers).json()
        assert preserved["display_name"] == patient["display_name"]
        assert preserved["version"] == patient["version"]


def test_directory_permissions_do_not_grant_access_to_colleague_case(patient_directory_env):
    env = patient_directory_env
    client = env["client"]
    actor = {"Authorization": f"Bearer {env['token_a']}"}
    outsider = {"Authorization": f"Bearer {env['token_b']}"}
    with Session(env["engine"]) as db:
        db.add(UserModel(
            id="dir-colleague", full_name="Colleague",
            role="DOCTOR", facility_id="DIR-FAC-A", is_active=True,
        ))
        db.commit()
    created = client.post(
        "/api/patient-directory?start_exam=true",
        headers={**actor, "Idempotency-Key": str(uuid4())},
        json=_patient_payload({"display_name": "Synthetic colleague case", "responsible_doctor_id": "dir-colleague"}),
    )
    assert created.status_code == 201, created.text
    patient = created.json()
    directory = f"/api/patient-directory/{patient['id']}"
    encounter = f"/api/cases/{patient['study_id']}"
    assert client.get(encounter, headers=actor).status_code == 404
    changes = {"display_name": "Synthetic demographic edit", "expected_version": patient["version"]}
    assert client.put(directory, headers=outsider, json=changes).status_code == 404
    # Describe the current API contract independently of the narrower UI.
    changed = client.put(directory, headers=actor, json=changes)
    assert changed.status_code == 200, changed.text
    assert changed.json()["responsible_doctor_id"] == "dir-colleague"
    transfer = {**changes, "expected_version": changed.json()["version"], "responsible_doctor_id": "dir-doctor-a"}
    assert client.put(directory, headers=actor, json=transfer).status_code == 409
    version = {"expected_version": changed.json()["version"]}
    assert client.delete(directory, headers=outsider, params=version).status_code == 405
    assert client.delete(directory, headers=actor, params=version).status_code == 405
    with Session(env["engine"]) as db:
        assert db.get(StudyModel, patient["study_id"]).patient_id == patient["id"]


@pytest.fixture
def patient_directory_env(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "isolated-patient-directory-test-secret-123456")
    engine = create_engine(
        f"sqlite:///{tmp_path / 'patient-directory.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        facility_a = FacilityModel(id="DIR-FAC-A", facility_code="DIR-A", name="Directory A", is_active=True)
        facility_b = FacilityModel(id="DIR-FAC-B", facility_code="DIR-B", name="Directory B", is_active=True)
        doctor_a = UserModel(
            id="dir-doctor-a",
            full_name="Doctor A",
            role="DOCTOR",
            facility_id=facility_a.id,
            is_active=True,
        )
        doctor_b = UserModel(
            id="dir-doctor-b",
            full_name="Doctor B",
            role="DOCTOR",
            facility_id=facility_b.id,
            is_active=True,
        )
        doctor_unassigned = UserModel(
            id="dir-doctor-unassigned",
            full_name="Doctor Unassigned",
            role="DOCTOR",
            facility_id=None,
            is_active=True,
        )
        db.add_all([facility_a, facility_b, doctor_a, doctor_b, doctor_unassigned])
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    client = TestClient(app)
    try:
        yield {
            "client": client,
            "engine": engine,
            "token_a": create_access_token({"sub": "dir-doctor-a", "uid": "dir-doctor-a"}),
            "token_b": create_access_token({"sub": "dir-doctor-b", "uid": "dir-doctor-b"}),
            "token_unassigned": create_access_token({"sub": "dir-doctor-unassigned", "uid": "dir-doctor-unassigned"}),
        }
    finally:
        app.dependency_overrides.pop(lay_db, None)
        client.close()
        engine.dispose()


def test_patient_directory_is_facility_scoped_and_uses_optimistic_versions(patient_directory_env):
    env = patient_directory_env
    client = env["client"]
    headers_a = {"Authorization": f"Bearer {env['token_a']}"}
    headers_b = {"Authorization": f"Bearer {env['token_b']}"}

    created = client.post(
        "/api/patient-directory",
        headers=headers_a,
        json=_patient_payload({"display_name": "Synthetic Patient Alpha", "birth_date": "1988-01-01"}),
    )
    benh_nhan = created.json()
    listed_a = client.get("/api/patient-directory", headers=headers_a)
    listed_b = client.get("/api/patient-directory", headers=headers_b)
    update_a = client.put(
        f"/api/patient-directory/{benh_nhan.get('id', 'missing')}",
        headers=headers_a,
        json={"display_name": "Synthetic Patient Alpha Updated", "expected_version": 1},
    )
    stale_update = client.put(
        f"/api/patient-directory/{benh_nhan.get('id', 'missing')}",
        headers=headers_a,
        json={"display_name": "Stale Overwrite", "expected_version": 1},
    )
    cross_facility_update = client.put(
        f"/api/patient-directory/{benh_nhan.get('id', 'missing')}",
        headers=headers_b,
        json={"display_name": "Cross-Facility Overwrite", "expected_version": 2},
    )
    deleted = client.delete(
        f"/api/patient-directory/{benh_nhan.get('id', 'missing')}?expected_version=2",
        headers=headers_a,
    )
    reopened_list = client.get("/api/patient-directory", headers=headers_a)

    assert created.status_code == 201, created.text
    assert benh_nhan["version"] == 1
    assert "source_patient_id" not in benh_nhan
    assert listed_a.status_code == listed_b.status_code == 200
    assert len(listed_a.json()["items"]) == 1
    assert listed_b.json()["items"] == []
    assert update_a.status_code == 200, update_a.text
    assert update_a.json()["version"] == 2
    assert stale_update.status_code == 409
    assert cross_facility_update.status_code == 404
    assert deleted.status_code == 405
    assert [item["id"] for item in reopened_list.json()["items"]] == [benh_nhan["id"]]

    with Session(env["engine"]) as db:
        row = db.execute(
            text("SELECT ten_hien_thi, kich_hoat FROM benh_nhan WHERE benh_nhan_id = :id"),
            {"id": benh_nhan["id"]},
        ).one()
        assert row.ten_hien_thi == "Synthetic Patient Alpha Updated"
        assert row.kich_hoat


def test_patient_directory_rejects_raw_identifier_fields_and_unassigned_users(patient_directory_env):
    client = patient_directory_env["client"]
    headers_a = {"Authorization": f"Bearer {patient_directory_env['token_a']}"}
    headers_unassigned = {"Authorization": f"Bearer {patient_directory_env['token_unassigned']}"}
    invalid = client.post(
        "/api/patient-directory",
        headers=headers_a,
        json=_patient_payload(
            {"display_name": "Synthetic Patient", "source_patient_id": "REAL-PID-MUST-NOT-BE-STORED"}
        ),
    )
    denied = client.post(
        "/api/patient-directory",
        headers=headers_unassigned,
        json=_patient_payload({"display_name": "Unassigned User Record"}),
    )

    assert invalid.status_code == 422
    assert denied.status_code == 403


def test_patient_directory_search_and_pagination_are_facility_scoped(patient_directory_env):
    client = patient_directory_env["client"]
    headers_a = {"Authorization": f"Bearer {patient_directory_env['token_a']}"}
    headers_b = {"Authorization": f"Bearer {patient_directory_env['token_b']}"}
    for index, name in enumerate(("Directory Alpha", "Directory Beta", "Directory Gamma"), 1):
        phan_hoi = client.post(
            "/api/patient-directory",
            headers=headers_a,
            json=_patient_payload(
                {"display_name": name, "national_id": f"{index:012d}", "phone": f"09000000{index:02d}"}
            ),
        )
        assert phan_hoi.status_code == 201, phan_hoi.text

    page = client.get("/api/patient-directory?limit=1&offset=1", headers=headers_a)
    searched = client.get("/api/patient-directory?search=Beta", headers=headers_a)
    cross_facility = client.get("/api/patient-directory?search=Beta", headers=headers_b)

    assert page.status_code == 200
    assert page.json()["total"] == 3
    assert len(page.json()["items"]) == 1
    assert searched.json()["total"] == 1
    assert searched.json()["items"][0]["display_name"] == "Directory Beta"
    assert cross_facility.json()["total"] == 0
    assert cross_facility.json()["items"] == []


def test_case_links_facility_directory_record_and_rejects_cross_facility_reference(patient_directory_env):
    env = patient_directory_env
    client = env["client"]
    headers_a = {"Authorization": f"Bearer {env['token_a']}", "Idempotency-Key": str(uuid4())}
    headers_b = {"Authorization": f"Bearer {env['token_b']}", "Idempotency-Key": str(uuid4())}
    phan_hoi_benh_nhan = client.post(
        "/api/patient-directory",
        headers={"Authorization": f"Bearer {env['token_a']}"},
        json=_patient_payload({"display_name": "Directory Linked Patient", "birth_date": "1990-01-01"}),
    )
    ma_benh_nhan = phan_hoi_benh_nhan.json()["id"]

    case_a = client.post(
        "/api/cases",
        headers=headers_a,
        json={
            "patient_directory_id": ma_benh_nhan,
            "patient_age": "34",
            "study_date": "2026-11-04",
            "active_ovary_side": "UNKNOWN",
        },
    )
    case_b = client.post(
        "/api/cases",
        headers=headers_b,
        json={
            "patient_directory_id": ma_benh_nhan,
            "study_date": "2026-11-04",
            "active_ovary_side": "UNKNOWN",
        },
    )

    assert phan_hoi_benh_nhan.status_code == 201, phan_hoi_benh_nhan.text
    assert case_a.status_code == 200, case_a.text
    assert case_a.json()["patient_directory_id"] == ma_benh_nhan
    assert case_a.json()["patient_name"] == "Directory Linked Patient"
    assert case_a.json()["patient_age"] == "34"
    assert case_b.status_code == 404
    with Session(env["engine"]) as db:
        study = db.query(StudyModel).filter_by(id=case_a.json()["study_id"]).one()
        directory_patient = db.query(PatientModel).filter_by(id=ma_benh_nhan).one()
        assert study.patient_id == ma_benh_nhan
        assert study.patient_age == "34"
        assert study.facility_id == directory_patient.facility_id == "DIR-FAC-A"
        assert db.query(StudyModel).count() == 1


def test_start_exam_calculates_age_from_birth_date(patient_directory_env):
    env = patient_directory_env
    client = env["client"]
    now = datetime.now()
    birth_year = now.year - 30
    birth_date = f"{birth_year}-12-31" if now.month < 12 else f"{birth_year}-01-01"
    expected_age = "29" if now.month < 12 else "30"

    idempotency_key = str(uuid4())
    response = client.post(
        "/api/patient-directory?start_exam=true",
        headers={
            "Authorization": f"Bearer {env['token_a']}",
            "Idempotency-Key": idempotency_key,
        },
        json=_patient_payload({
            "display_name": "Birthday Patient",
            "birth_date": birth_date,
        }),
    )
    assert response.status_code == 201, response.text
    study_id = response.json().get("study_id")
    assert study_id, "start_exam should return study_id in response item"
    with Session(env["engine"]) as db:
        study = db.query(StudyModel).filter_by(id=study_id).one()
        assert study.patient_age == expected_age


def test_concurrent_patient_directory_updates_do_not_overwrite_each_other(patient_directory_env):
    env = patient_directory_env
    client = env["client"]
    created = client.post(
        "/api/patient-directory",
        headers={"Authorization": f"Bearer {env['token_a']}"},
        json=_patient_payload({"display_name": "Concurrent Original", "birth_date": "1991-01-01"}),
    )
    ma_benh_nhan = created.json()["id"]
    select_barrier = Barrier(2)

    def synchronize_reads(_connection, _cursor, statement, parameters, _context, _executemany):
        normalized = statement.lower()
        values = parameters.values() if isinstance(parameters, dict) else parameters
        if normalized.startswith("update patients") and ma_benh_nhan in values:
            select_barrier.wait(timeout=10)

    event.listen(env["engine"], "before_cursor_execute", synchronize_reads)

    def update(name):
        with TestClient(client.app) as concurrent_client:
            return concurrent_client.put(
                f"/api/patient-directory/{ma_benh_nhan}",
                headers={"Authorization": f"Bearer {env['token_a']}"},
                json={"display_name": name, "expected_version": 1},
            )

    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            responses = list(workers.map(update, ["Concurrent Edit A", "Concurrent Edit B"]))
    finally:
        event.remove(env["engine"], "before_cursor_execute", synchronize_reads)

    assert sorted(response.status_code for response in responses) == [200, 409], [
        (response.status_code, response.text) for response in responses
    ]
    with Session(env["engine"]) as db:
        saved = db.get(PatientModel, ma_benh_nhan)
        assert saved.version == 2
        assert saved.display_name in {"Concurrent Edit A", "Concurrent Edit B"}


def test_patient_directory_patient_code_generation_and_search(patient_directory_env):
    env = patient_directory_env
    client = env["client"]

    # 1. Create with auto-generated patient_code
    res_auto = client.post(
        "/api/patient-directory",
        headers={"Authorization": f"Bearer {env['token_a']}"},
        json=_patient_payload({"display_name": "Nguyen Van Tu Dong", "birth_date": "1990-01-01"}),
    )
    assert res_auto.status_code == 201
    auto_data = res_auto.json()
    assert auto_data["patient_code"] is not None
    assert auto_data["patient_code"].startswith("PID-")

    # 2. Create with explicit HIS patient_code
    res_his = client.post(
        "/api/patient-directory",
        headers={"Authorization": f"Bearer {env['token_a']}"},
        json=_patient_payload(
            {
                "display_name": "Tran Thi HIS",
                "birth_date": "1985-01-01",
                "national_id": "000000000002",
                "patient_code": "BN-2026-999",
            }
        ),
    )
    assert res_his.status_code == 201
    his_data = res_his.json()
    assert his_data["patient_code"] == "BN-2026-999"

    # 3. Search by patient_code
    search_res = client.get(
        "/api/patient-directory?search=BN-2026-999",
        headers={"Authorization": f"Bearer {env['token_a']}"},
    )
    assert search_res.status_code == 200
    search_data = search_res.json()
    assert search_data["total"] == 1
    assert search_data["items"][0]["display_name"] == "Tran Thi HIS"


def test_directory_demographics_roundtrip_and_identifier_privacy(patient_directory_env):
    env = patient_directory_env
    client = env["client"]
    headers = {"Authorization": f"Bearer {env['token_a']}"}
    payload = _patient_payload(
        {
            "display_name": "Synthetic Demographics",
            "birth_date": "1997-06-28",
            "phone": "0900000000",
            "national_id": "000000000001",
        }
    )
    result = client.post("/api/patient-directory", headers=headers, json=payload)
    assert result.status_code == 201, result.text
    row = result.json()
    assert row["gender"] == "female"
    assert row["birth_year"] == 1997
    assert row["birth_date"] == "1997-06-28"
    assert row["phone"] == payload["phone"]
    assert row["has_national_id"] is True
    assert row["received_by"] == "Doctor A"
    assert payload["national_id"] not in result.text
    listed = client.get("/api/patient-directory", headers=headers).json()["items"][0]
    assert listed["phone"] == payload["phone"]
    updated = client.put(
        "/api/patient-directory/" + row["id"],
        headers=headers,
        json={"display_name": payload["display_name"], "phone": "0900000001", "expected_version": 1},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["phone"] == "0900000001"
    assert updated.json()["has_national_id"] is True
    contradictory = client.put(
        "/api/patient-directory/" + row["id"],
        headers=headers,
        json={"display_name": payload["display_name"], "birth_year": 1998, "expected_version": 2},
    )
    assert contradictory.status_code == 422
    with Session(env["engine"]) as db:
        stored = db.get(PatientModel, row["id"])
        assert len(stored.national_id_hmac) == 64
        assert stored.national_id_hmac != payload["national_id"]
        from backend.db.database import AuditLogModel

        assert payload["national_id"] not in str([r.details for r in db.query(AuditLogModel).all()])
    denied = client.get("/api/patient-directory/" + row["id"], headers={"Authorization": f"Bearer {env['token_b']}"})
    assert denied.status_code == 404


@pytest.mark.parametrize(
    "extra",
    [
        {"phone": "abc"},
        {"national_id": "abc"},
        {"gender": "invalid"},
        {"birth_date": "2999-01-01"},
        {"birth_date": "1997-06-28", "birth_year": 1998},
    ],
)
def test_directory_rejects_invalid_demographics(patient_directory_env, extra):
    env = patient_directory_env
    result = env["client"].post(
        "/api/patient-directory",
        headers={"Authorization": f"Bearer {env['token_a']}"},
        json=_patient_payload({"display_name": "Synthetic Invalid", **extra}),
    )
    assert result.status_code == 422, result.text


def test_directory_migration_preserves_legacy_rows(tmp_path):
    from backend.db.schema_normalization import ap_dung_viet_hoa_toan_dien

    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.sqlite3'}")
    with engine.begin() as connection:
        connection.connection.driver_connection.executescript("""
            CREATE TABLE co_so_y_te (
                co_so_y_te_id VARCHAR(36) PRIMARY KEY, ma_co_so_viet_tat VARCHAR(32) NOT NULL UNIQUE,
                ten VARCHAR(128) NOT NULL, kich_hoat BOOLEAN NOT NULL DEFAULT 1,
                cau_hinh_json JSON, tao_luc DATETIME
            );
            CREATE TABLE patients (
                id VARCHAR(36) PRIMARY KEY, facility_id VARCHAR(36) NOT NULL REFERENCES co_so_y_te(co_so_y_te_id),
                patient_code VARCHAR(32), display_name VARCHAR(120) NOT NULL, birth_year INTEGER,
                gender VARCHAR(10) NOT NULL DEFAULT 'female',
                version INTEGER NOT NULL DEFAULT 1, is_active BOOLEAN NOT NULL DEFAULT 1,
                created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL
            );
            CREATE TABLE audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT, entity_name VARCHAR(50) NOT NULL,
                entity_id VARCHAR(36) NOT NULL, action_type VARCHAR(50) NOT NULL,
                actor_id VARCHAR(64) NOT NULL, details JSON, created_at DATETIME
            );
            INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat)
                VALUES ('legacy-fac', 'LEG', 'Legacy Facility', 1);
            INSERT INTO patients (id, facility_id, patient_code, display_name, birth_year, gender, created_at, updated_at)
                VALUES ('legacy-row', 'legacy-fac', 'INTERNAL-LEGACY', 'Synthetic Legacy', 1980, 'female', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP);
        """)
    with engine.connect() as conn:
        raw = conn.connection.driver_connection
        assert ap_dung_viet_hoa_toan_dien(raw) is True
        assert ap_dung_viet_hoa_toan_dien(raw) is False
        assert raw.execute("PRAGMA foreign_key_check").fetchall() == []
        conn.commit()
    with Session(engine) as db:
        row = db.get(PatientModel, "legacy-row")
        assert row is not None
        assert row.facility_id == "legacy-fac"
        assert row.display_name == "Synthetic Legacy"
        assert row.patient_code == "INTERNAL-LEGACY"
        assert row.birth_year is None
        assert row.gender == "female"
        assert row.national_id_hmac is None
        assert row.phone is None
    engine.dispose()


def test_directory_lists_latest_visit_and_assigned_doctor(patient_directory_env):
    env = patient_directory_env
    headers = {"Authorization": f"Bearer {env['token_a']}"}
    patient = (
        env["client"]
        .post(
            "/api/patient-directory",
            headers=headers,
            json=_patient_payload({"display_name": "Synthetic Visit Patient"}),
        )
        .json()
    )
    from datetime import datetime

    with Session(env["engine"]) as db:
        db.add_all(
            [
                StudyModel(
                    id="synthetic-old",
                    patient_id=patient["id"],
                    facility_id="DIR-FAC-A",
                    study_date="2026-11-12",
                    created_at=datetime(2026, 11, 12),
                    assignee_id="dir-doctor-a",
                ),
                StudyModel(
                    id="synthetic-new",
                    patient_id=patient["id"],
                    facility_id="DIR-FAC-A",
                    study_date="2026-11-13",
                    created_at=datetime(2026, 11, 13),
                    assignee_id="dir-doctor-a",
                ),
            ]
        )
        db.commit()
        visit_no = db.get(StudyModel, "synthetic-new").visit_no
    listed = env["client"].get("/api/patient-directory", headers=headers).json()["items"][0]
    assert listed["visit_no"] == visit_no
    assert listed["received_at"].startswith("2026-11-13")
    assert listed["received_at"].endswith(("Z", "+00:00"))
    assert listed["received_by"] == "Doctor A"


def test_directory_cccd_without_secret_fails_closed(patient_directory_env, monkeypatch):
    from backend.app.routers import patient_directory

    def unavailable_key(**kwargs):
        raise RuntimeError("Key unavailable")

    monkeypatch.setattr(patient_directory, "bi_mat_pid_benh_nhan", unavailable_key)
    env = patient_directory_env
    response = env["client"].post(
        "/api/patient-directory",
        headers={"Authorization": f"Bearer {env['token_a']}"},
        json=_patient_payload({"display_name": "Synthetic Missing Key", "national_id": "000000000001"}),
    )
    assert response.status_code == 503
    with Session(env["engine"]) as db:
        assert db.query(PatientModel).count() == 0


def test_directory_validation_does_not_echo_cccd(patient_directory_env):
    env = patient_directory_env
    response = env["client"].post(
        "/api/patient-directory",
        headers={"Authorization": f"Bearer {env['token_a']}"},
        json=_patient_payload(
            {
                "display_name": "Synthetic Validation",
                "national_id": "000000000001",
                "birth_date": "1997-06-28",
                "birth_year": 1998,
            }
        ),
    )
    assert response.status_code == 422
    assert "000000000001" not in response.text
    assert "input" not in response.json()["detail"][0]


def test_directory_records_dual_role_receiver(patient_directory_env):
    from backend.db.database import UserRoleGrantModel

    env = patient_directory_env
    with Session(env["engine"]) as db:
        db.add(
            UserModel(
                id="dir-dual",
                full_name="Dual Role",
                role="ADMIN",
                facility_id="DIR-FAC-A",
                is_active=True,
            )
        )
        db.add_all(
            [
                UserRoleGrantModel(user_id="dir-dual", role="ADMIN"),
                UserRoleGrantModel(user_id="dir-dual", role="DOCTOR"),
            ]
        )
        db.commit()
    headers = {"Authorization": "Bearer " + create_access_token({"sub": "dir-dual", "uid": "dir-dual"})}
    created = env["client"].post(
        "/api/patient-directory", headers=headers, json=_patient_payload({"display_name": "Synthetic Dual"})
    )
    assert created.status_code == 201, created.text
    assert created.json()["received_by"] == "Dual Role"
    listed = env["client"].get("/api/patient-directory", headers=headers).json()["items"]
    assert [item["received_by"] for item in listed] == ["Dual Role"]


@pytest.mark.parametrize("dual_role", [False, True])
def test_patient_creation_records_doctor_and_visit_is_assigned_immediately(patient_directory_env, dual_role):

    env = patient_directory_env
    if dual_role:
        with Session(env["engine"]) as db:
            doctor = db.get(UserModel, "dir-doctor-a")  # already holds the DOCTOR grant
            doctor.role = "ADMIN"  # requests the (single, global) ADMIN grant
            db.commit()
    headers = {"Authorization": f"Bearer {env['token_a']}"}
    created = env["client"].post(
        "/api/patient-directory", headers=headers, json=_patient_payload({"display_name": "Synthetic Assigned Patient"})
    )
    assert created.status_code == 201, created.text
    patient = created.json()
    assert patient["received_by"] == "Doctor A"
    visit = env["client"].post(
        "/api/cases",
        headers={**headers, "Idempotency-Key": str(uuid4())},
        json={"patient_directory_id": patient["id"], "study_date": "2026-11-14T09:00"},
    )
    assert visit.status_code == 200, visit.text
    with Session(env["engine"]) as db:
        study = db.get(StudyModel, visit.json()["study_id"])
        assert study.assignee_id == "dir-doctor-a"
        assert study.patient_id == patient["id"]
        assert study.facility_id == "DIR-FAC-A"
        assert study.visit_no
    listed = env["client"].get("/api/patient-directory", headers=headers).json()["items"]
    assert listed[0]["received_by"] == "Doctor A"
    assert listed[0]["visit_no"] == visit.json()["visit_no"]


def test_case_detail_carries_persisted_report_demographics(patient_directory_env):
    env = patient_directory_env
    headers = {"Authorization": f"Bearer {env['token_a']}"}
    patient = (
        env["client"]
        .post(
            "/api/patient-directory",
            headers=headers,
            json=_patient_payload(
                {"display_name": "Synthetic Report Patient", "birth_date": "1990-02-03", "gender": "female"}
            ),
        )
        .json()
    )
    year_only = (
        env["client"]
        .post(
            "/api/patient-directory",
            headers=headers,
            json=_patient_payload(
                {
                    "display_name": "Synthetic Year Patient",
                    "birth_date": "1985-01-01",
                    "national_id": "000000000002",
                    "gender": "female",
                }
            ),
        )
        .json()
    )
    with Session(env["engine"]) as db:
        legacy = db.get(PatientModel, year_only["id"])
        legacy.birth_date = None
        legacy.gender = "unknown"
        db.add_all(
            [
                StudyModel(
                    id="synthetic-report-study",
                    patient_id=patient["id"],
                    facility_id="DIR-FAC-A",
                    study_date="2026-11-13",
                    assignee_id="dir-doctor-a",
                ),
                StudyModel(
                    id="synthetic-year-study",
                    patient_id=year_only["id"],
                    facility_id="DIR-FAC-A",
                    study_date="2026-11-13",
                    assignee_id="dir-doctor-a",
                ),
            ]
        )
        db.commit()
    detail = env["client"].get("/api/cases/synthetic-report-study", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["patient_birth_date"] == "1990-02-03"
    assert detail.json()["patient_gender"] == "female"
    year_detail = env["client"].get("/api/cases/synthetic-year-study", headers=headers).json()
    assert year_detail["patient_birth_date"] is None
    assert year_detail["patient_gender"] == "unknown"


@pytest.mark.parametrize(
    "term",
    ["đặng thị ánh", "ĐẶNG", "dang thi anh", "Dang Thi", "ánh", "anh", "  dang  "],
)
def test_directory_search_ignores_vietnamese_case_and_accents(patient_directory_env, term):
    client = patient_directory_env["client"]
    headers_a = {"Authorization": f"Bearer {patient_directory_env['token_a']}"}
    for index, name in enumerate(("Đặng Thị Ánh", "Nguyễn Văn Bình"), 1):
        created = client.post(
            "/api/patient-directory",
            headers=headers_a,
            json=_patient_payload({"display_name": name, "national_id": f"{index:012d}", "phone": f"09100000{index:02d}"}),
        )
        assert created.status_code == 201, created.text

    for found in (
        client.post("/api/patient-directory/search", headers=headers_a, json={"search_text": term}),
        client.get("/api/patient-directory", headers=headers_a, params={"search": term}),
        client.get("/api/patient-directory", headers=headers_a, params={"display_name": term}),
    ):
        assert found.status_code == 200, found.text
        assert [item["display_name"] for item in found.json()["items"]] == ["Đặng Thị Ánh"]


def test_directory_search_folding_keeps_literal_wildcards_escaped(patient_directory_env):
    client = patient_directory_env["client"]
    headers_a = {"Authorization": f"Bearer {patient_directory_env['token_a']}"}
    assert client.post(
        "/api/patient-directory", headers=headers_a, json=_patient_payload({"display_name": "Trần Thu"})
    ).status_code == 201
    found = client.post("/api/patient-directory/search", headers=headers_a, json={"search_text": "tr%u"})
    assert found.json()["items"] == []


def test_worklist_search_ignores_vietnamese_case_and_accents(patient_directory_env):
    env = patient_directory_env
    headers = {"Authorization": f"Bearer {env['token_a']}"}
    for index, name in enumerate(("Đặng Thị Ánh", "Nguyễn Văn Bình"), 1):
        created = env["client"].post(
            "/api/patient-directory?start_exam=true",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json=_patient_payload({"display_name": name, "national_id": f"{index:012d}", "phone": f"09200000{index:02d}"}),
        )
        assert created.status_code == 201, created.text
    for term in ("dang thi anh", "ĐẶNG", "ánh"):
        found = env["client"].get("/api/workspace/cases", headers=headers, params={"search": term})
        assert found.status_code == 200, found.text
        assert [item.get("patient_name") or item.get("display_name") for item in found.json()] == ["Đặng Thị Ánh"], found.json()
