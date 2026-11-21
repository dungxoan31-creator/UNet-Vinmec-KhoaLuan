"""
Tests for UI event telemetry batch ingestion endpoint (POST /api/hitl/events)
and KPI calculation script.
"""

import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("APP_JWT_SECRET", "production-ready-jwt-secret-key-32-chars-minimum")
os.environ.setdefault("APP_PATIENT_PID_HMAC_SECRET", "production-ready-hmac-secret-key-32-chars-min")

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import (
    Base,
    FacilityModel,
    SessionLocal,
    StudyModel,
    UIEventModel,
    UserModel,
    UserRoleGrantModel,
    engine,
)


@pytest.fixture(scope="module", autouse=True)
def setup_test_db():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        co_so = db.query(FacilityModel).filter(FacilityModel.id == "FAC-DEFAULT-TEST").first()
        if not co_so:
            db.add(
                FacilityModel(
                    id="FAC-DEFAULT-TEST",
                    facility_code="FAC-DEF-TEST",
                    name="Default Test Facility",
                    is_active=True,
                )
            )
            db.flush()
        nguoi_dung = db.query(UserModel).filter(UserModel.username == "doctor_telemetry_test").first()
        if not nguoi_dung:
            nguoi_dung = UserModel(
                id="user-telemetry-test",
                username="doctor_telemetry_test",
                full_name="Dr. Test Telemetry",
                password_hash=None,
                role="DOCTOR",
                facility_id="FAC-DEFAULT-TEST",
                is_active=True,
            )
            db.add(nguoi_dung)
            db.flush()
            db.add(UserRoleGrantModel(user_id=nguoi_dung.id, role="DOCTOR"))
            db.commit()
        else:
            if not any(g.role == "DOCTOR" for g in nguoi_dung.role_grants):
                db.add(UserRoleGrantModel(user_id=nguoi_dung.id, role="DOCTOR"))
                db.commit()


@pytest.fixture
def auth_headers():
    token = create_access_token(
        data={"sub": "doctor_telemetry_test", "role": "DOCTOR", "user_id": "user-telemetry-test"},
        expires_delta=timedelta(hours=1),
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def test_study():
    with SessionLocal() as db:
        study_id = str(uuid.uuid4())
        study = StudyModel(
            id=study_id,
            patient_id=None,
            facility_id="FAC-DEFAULT-TEST",
            assignee_id="user-telemetry-test",
            status="PENDING",
            study_date="2026-10-25T14:00",
            created_at=datetime.now(UTC),
        )
        db.add(study)
        db.commit()
        return study_id


def test_post_ui_events_batch(auth_headers, test_study):
    client = TestClient(app)
    payload = {
        "events": [
            {
                "case_id": test_study,
                "event": "case_open",
                "t_ms": 1729860000000.0,
                "payload": {"source": "worklist"},
            },
            {
                "case_id": test_study,
                "event": "side_switch",
                "t_ms": 1729860002500.0,
                "payload": {"from": "L", "to": "R"},
            },
            {
                "case_id": test_study,
                "event": "field_edit",
                "t_ms": 1729860008000.0,
                "payload": {
                    "field": "oradsScore",
                    "old": "2",
                    "new": "3",
                    "source": "manual",
                },
            },
            {
                "case_id": test_study,
                "event": "print_click",
                "t_ms": 1729860015000.0,
                "payload": {"status": "SUCCESS"},
            },
        ]
    }
    phan_hoi = client.post("/api/hitl/events", json=payload, headers=auth_headers)
    assert phan_hoi.status_code == 200, phan_hoi.text
    data = phan_hoi.json()
    assert data["received"] == 4

    # Verify rows persisted in DB
    with SessionLocal() as db:
        events = (
            db.query(UIEventModel).filter(UIEventModel.case_id == test_study).order_by(UIEventModel.t_ms.asc()).all()
        )
        assert len(events) >= 4
        assert events[0].event_type == "case_open"
        assert events[1].event_type == "side_switch"
        assert events[2].event_type == "field_edit"
        assert events[2].payload_json["field"] == "oradsScore"
        assert events[3].event_type == "print_click"

        # Verify KPI report script calculations
        from scripts.kpi_report import calculate_case_kpis, generate_kpi_summary

        kpi = calculate_case_kpis(db, test_study)
        assert kpi["t_total_sec"] == 15.0  # 1729860015000 - 1729860000000 = 15000ms = 15s
        assert kpi["n_actions"] == 4
        assert kpi["n_fields_manual"] == 1

        summary = generate_kpi_summary(db)
        assert summary["total_cases"] >= 1
        assert summary["avg_t_total_sec"] > 0


def test_post_ui_events_discards_batch_entries_for_deleted_cases(auth_headers):
    client = TestClient(app)
    phan_hoi = client.post(
        "/api/hitl/events",
        json={
            "events": [
                {
                    "case_id": "deleted-synthetic-study",
                    "event": "case_open",
                    "t_ms": 1729860000000.0,
                    "payload": {"source": "synthetic-test"},
                }
            ]
        },
        headers=auth_headers,
    )

    assert phan_hoi.status_code == 200, phan_hoi.text
    assert phan_hoi.json() == {
        "status": "SUCCESS",
        "received": 0,
        "discarded_unknown_case": 1,
    }


def test_case_kpis_use_first_completion_window_for_actions_and_manual_fields(test_study):
    from scripts.kpi_report import calculate_case_kpis

    with SessionLocal() as db:
        db.add_all(
            [
                UIEventModel(
                    id=str(uuid.uuid4()),
                    case_id=test_study,
                    user_id="doctor-test",
                    event_type="case_open",
                    payload_json={},
                    t_ms=1000.0,
                ),
                UIEventModel(
                    id=str(uuid.uuid4()),
                    case_id=test_study,
                    user_id="doctor-test",
                    event_type="field_edit",
                    payload_json={"field": "oradsScore", "source": "manual"},
                    t_ms=2000.0,
                ),
                UIEventModel(
                    id=str(uuid.uuid4()),
                    case_id=test_study,
                    user_id="doctor-test",
                    event_type="print_click",
                    payload_json={"status": "SUCCESS"},
                    t_ms=5000.0,
                ),
                UIEventModel(
                    id=str(uuid.uuid4()),
                    case_id=test_study,
                    user_id="doctor-test",
                    event_type="case_open",
                    payload_json={"reopen": True},
                    t_ms=10000.0,
                ),
                UIEventModel(
                    id=str(uuid.uuid4()),
                    case_id=test_study,
                    user_id="doctor-test",
                    event_type="field_edit",
                    payload_json={"field": "clinicalNotes", "source": "manual"},
                    t_ms=12000.0,
                ),
                UIEventModel(
                    id=str(uuid.uuid4()),
                    case_id=test_study,
                    user_id="doctor-test",
                    event_type="print_click",
                    payload_json={"status": "SUCCESS"},
                    t_ms=15000.0,
                ),
            ]
        )
        db.commit()

        kpi = calculate_case_kpis(db, test_study)

    assert kpi["t_total_sec"] == 4.0
    assert kpi["n_actions"] == 3
    assert kpi["n_fields_manual"] == 1
    assert kpi["events_count"] == 6
