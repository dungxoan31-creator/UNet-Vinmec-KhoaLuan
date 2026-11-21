from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.security import require_admin
from backend.db.database import (
    Base,
    FacilityModel,
    ImageModel,
    PredictionModel,
    ReviewModel,
    StudyModel,
    UserModel,
    lay_db,
)

REPORT_DETAIL_DENIED = "Báo cáo quản trị chỉ cung cấp số liệu tổng hợp."


@pytest.fixture
def admin_client(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'admin-pagination.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    admin = UserModel(
        id="test-global-admin",
        username="test-global-admin",
        full_name="Synthetic Test Admin",
        role="ADMIN",
        facility_id=None,
        is_global_admin=True,
    )

    def temporary_db():
        with Session(engine) as db:
            yield db

    previous_db_override = app.dependency_overrides.get(lay_db)
    previous_admin_override = app.dependency_overrides.get(require_admin)
    app.dependency_overrides[lay_db] = temporary_db
    app.dependency_overrides[require_admin] = lambda: admin
    try:
        with TestClient(app) as client:
            yield client, engine
    finally:
        if previous_db_override is None:
            app.dependency_overrides.pop(lay_db, None)
        else:
            app.dependency_overrides[lay_db] = previous_db_override
        if previous_admin_override is None:
            app.dependency_overrides.pop(require_admin, None)
        else:
            app.dependency_overrides[require_admin] = previous_admin_override
        engine.dispose()


@pytest.fixture
def facility_scoped_admin_client(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'facility-admin-reports.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    admin = UserModel(
        id="facility-admin-alpha",
        username="facility-admin-alpha",
        full_name="Synthetic Facility Admin",
        role="ADMIN",
        facility_id="facility-alpha",
        is_global_admin=False,
    )

    def temporary_db():
        with Session(engine) as db:
            yield db

    previous_db_override = app.dependency_overrides.get(lay_db)
    previous_admin_override = app.dependency_overrides.get(require_admin)
    app.dependency_overrides[lay_db] = temporary_db
    app.dependency_overrides[require_admin] = lambda: admin
    try:
        with Session(engine) as db:
            db.add_all(
                [
                    FacilityModel(
                        id="facility-alpha",
                        facility_code="TEST-ALPHA",
                        name="Synthetic Facility Alpha",
                        is_active=True,
                    ),
                    FacilityModel(
                        id="facility-beta",
                        facility_code="TEST-BETA",
                        name="Synthetic Facility Beta",
                        is_active=True,
                    ),
                ]
            )
            db.commit()
        with TestClient(app) as client:
            yield client, engine
    finally:
        if previous_db_override is None:
            app.dependency_overrides.pop(lay_db, None)
        else:
            app.dependency_overrides[lay_db] = previous_db_override
        if previous_admin_override is None:
            app.dependency_overrides.pop(require_admin, None)
        else:
            app.dependency_overrides[require_admin] = previous_admin_override
        engine.dispose()


def test_case_metadata_summarizes_current_ai_reviews(facility_scoped_admin_client):
    client, engine = facility_scoped_admin_client
    now = datetime(2026, 11, 10, tzinfo=UTC)
    with Session(engine) as db:
        db.add_all(
            [
                StudyModel(id="alpha", facility_id="facility-alpha", study_date="2026-11-10"),
                StudyModel(id="beta", facility_id="facility-beta", study_date="2026-11-10"),
            ]
        )
        db.flush()
        for image_id, action, feedback in [
            ("accepted", "ACCEPTED_RAW", None),
            ("modified", "MODIFIED", None),
            ("rejected", "REJECTED_ALL", None),
            ("draft", "ACCEPTED_RAW", {"review_status": "DRAFT"}),
            ("excluded", "ACCEPTED_RAW", {"disposition": "EXCLUDED"}),
            ("stale", "ACCEPTED_RAW", None),
            ("manual", "MODIFIED", None),
            ("unreviewed", None, None),
            ("other-facility", "ACCEPTED_RAW", None),
        ]:
            db.add(
                ImageModel(
                    id=image_id,
                    study_id="beta" if image_id == "other-facility" else "alpha",
                    filename="fixture.png",
                    raw_path="fixture.png",
                )
            )
            db.flush()
            prediction_id = None if image_id == "manual" else f"pred-{image_id}"
            if prediction_id:
                db.add(
                    PredictionModel(
                        id=prediction_id,
                        image_id=image_id,
                        raw_mask_rle={},
                        measurements={},
                        created_at=now,
                    )
                )
                if image_id == "stale":
                    db.add(
                        PredictionModel(
                            id="pred-current",
                            image_id=image_id,
                            raw_mask_rle={},
                            measurements={},
                            created_at=now + timedelta(seconds=1),
                        )
                    )
                db.flush()
            if image_id == "modified":
                db.add(
                    ReviewModel(
                        id="older-accepted",
                        image_id=image_id,
                        prediction_id=prediction_id,
                        doctor_action="ACCEPTED_RAW",
                        verified_mask_rle={},
                        created_at=now - timedelta(seconds=1),
                    )
                )
            if action:
                db.add(
                    ReviewModel(
                        id=f"review-{image_id}",
                        image_id=image_id,
                        prediction_id=prediction_id,
                        doctor_action=action,
                        verified_mask_rle={},
                        hitl_feedback=feedback,
                        created_at=now,
                    )
                )
        db.commit()

    response = client.get("/api/admin/cases")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["study_id"] == "alpha"
    assert body["items"][0]["ai_review_summary"] == {
        "ACCEPTED_RAW": 1,
        "MODIFIED": 1,
        "REJECTED_ALL": 1,
        "PENDING": 3,
        "EXCLUDED": 1,
    }

    item = client.get("/api/admin/cases", params={"include_ai_details": True}).json()["items"][0]
    assert "exam_status" in item
    assert len(item["ai_review_details"]) == 7
    assert {row["decision"] for row in item["ai_review_details"]} == {
        "ACCEPTED_RAW",
        "MODIFIED",
        "REJECTED_ALL",
        "PENDING",
        "EXCLUDED",
    }
    assert all(set(row) == {"laterality", "decision"} for row in item["ai_review_details"])
    report = client.get("/api/admin/analytics/summary").json()
    assert report["ai_review_count"] == 5
    assert report["overall_consensus_rate_pct"] == 60.0


def test_drilldown_filters_before_limit_when_match_is_beyond_old_window(admin_client):
    client, engine = admin_client
    newest = datetime(2026, 11, 10, tzinfo=UTC)

    with Session(engine) as db:
        db.add_all(
            [
                StudyModel(
                    id=f"nonmatch-{index:04d}",
                    study_date="2026-11-10",
                    status="REVIEWED",
                    created_at=newest - timedelta(seconds=index),
                )
                for index in range(1501)
            ]
        )
        db.add(
            StudyModel(
                id="matching-study",
                study_date="2026-11-09",
                status="REVIEWED",
                created_at=newest - timedelta(days=2),
            )
        )
        db.add(
            ImageModel(
                id="matching-image",
                study_id="matching-study",
                filename="synthetic-test.png",
                raw_path="synthetic-test.png",
            )
        )
        db.add(
            ReviewModel(
                id="matching-review",
                image_id="matching-image",
                doctor_id="target-doctor",
                verified_mask_rle={"counts": [1, 1]},
                created_at=newest,
            )
        )
        db.commit()

    response = client.get(
        "/api/admin/reports/cases",
        params={"doctor_id": "target-doctor", "limit": 500},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == REPORT_DETAIL_DENIED


def test_csv_exports_all_matching_rows_beyond_json_limit(admin_client):
    client, engine = admin_client
    created_at = datetime(2026, 11, 10, tzinfo=UTC)

    with Session(engine) as db:
        db.add_all(
            [
                StudyModel(
                    id=f"csv-study-{index:04d}",
                    study_date="2026-11-10",
                    status="PENDING",
                    created_at=created_at - timedelta(seconds=index),
                )
                for index in range(501)
            ]
        )
        db.commit()

    page_response = client.get(
        "/api/admin/reports/cases",
        params={"status": "PENDING", "limit": 500},
    )
    response = client.get("/api/admin/reports/cases/export-csv", params={"status": "PENDING"})

    assert page_response.status_code == 403
    assert page_response.json()["detail"] == REPORT_DETAIL_DENIED
    assert response.status_code == 403
    assert response.json()["detail"] == REPORT_DETAIL_DENIED


def test_report_drilldown_offset_pages_cover_every_matching_study(admin_client):
    client, engine = admin_client
    newest = datetime(2026, 11, 10, tzinfo=UTC)
    expected_codes = [f"TEST-PAGE-{index:04d}" for index in range(205)]

    with Session(engine) as db:
        db.add_all(
            [
                StudyModel(
                    id=f"page-study-{index:04d}",
                    study_date="2026-11-10",
                    status="PENDING",
                    created_at=newest - timedelta(seconds=index),
                )
                for index, code in enumerate(expected_codes)
            ]
        )
        db.commit()

    pages = [
        client.get(
            "/api/admin/reports/cases",
            params={"status": "PENDING", "limit": 101, "offset": offset},
        )
        for offset in (0, 100, 200)
    ]

    assert all(page.status_code == 403 for page in pages)
    assert all(page.json()["detail"] == REPORT_DETAIL_DENIED for page in pages)


def test_doctor_filter_resolves_user_uuid_to_review_username_and_assignee(admin_client):
    client, engine = admin_client
    base = datetime(2026, 11, 10, tzinfo=UTC)

    with Session(engine) as db:
        db.add(
            UserModel(
                id="uuid-doctor-filter",
                username="doctor-filter",
                full_name="Synthetic Doctor",
                role="DOCTOR",
                facility_id="FAC-DEFAULT-TEST",
            )
        )
        db.flush()
        db.add_all(
            [
                StudyModel(
                    id="reviewed-by-filter-doctor",
                    study_date="2026-11-10",
                    status="REVIEWED",
                    created_at=base,
                ),
                StudyModel(
                    id="assigned-to-filter-doctor",
                    study_date="2026-11-09",
                    status="PENDING",
                    assignee_id="uuid-doctor-filter",
                    created_at=base - timedelta(days=1),
                ),
            ]
        )
        db.flush()
        db.add(
            ImageModel(
                id="doctor-filter-image",
                study_id="reviewed-by-filter-doctor",
                filename="synthetic-doctor-filter.png",
                raw_path="synthetic-doctor-filter.png",
            )
        )
        db.flush()
        db.add(
            ReviewModel(
                id="doctor-filter-review",
                image_id="doctor-filter-image",
                doctor_id="doctor-filter",
                verified_mask_rle={"counts": [1, 1]},
                hitl_feedback={"orads": "O-RADS 2"},
                created_at=base,
            )
        )
        db.commit()

    summary = client.get("/api/admin/analytics/summary", params={"doctor_id": "uuid-doctor-filter"})
    drilldown = client.get("/api/admin/reports/cases", params={"doctor_id": "uuid-doctor-filter"})

    assert summary.status_code == 200
    assert drilldown.status_code == 403
    assert drilldown.json()["detail"] == REPORT_DETAIL_DENIED
    assert summary.json()["total_cases"] == 2


def test_orads_zero_is_distinct_from_missing_and_filters_to_its_case(admin_client):
    client, engine = admin_client
    created_at = datetime(2026, 11, 10, tzinfo=UTC)

    with Session(engine) as db:
        db.add(
            StudyModel(
                id="orads-zero-case",
                study_date="2026-11-10",
                status="REVIEWED",
                created_at=created_at,
            )
        )
        db.flush()
        db.add(
            ImageModel(
                id="orads-zero-case-image",
                study_id="orads-zero-case",
                filename="synthetic-orads-zero.png",
                raw_path="synthetic-orads-zero.png",
            )
        )
        db.flush()
        db.add(
            ReviewModel(
                id="orads-zero-case-review",
                image_id="orads-zero-case-image",
                doctor_id="synthetic-reviewer",
                verified_mask_rle={"counts": [1, 1]},
                hitl_feedback={"orads": "O-RADS 0"},
                created_at=created_at,
            )
        )
        db.commit()

    summary = client.get("/api/admin/analytics/summary").json()
    filtered_cases = client.get("/api/admin/reports/cases", params={"orads": "O-RADS 0"})

    assert summary["orads_distribution"]["O-RADS 0"] == 1
    assert summary["orads_distribution"]["Chưa ghi nhận"] == 0
    assert filtered_cases.status_code == 403
    assert filtered_cases.json()["detail"] == REPORT_DETAIL_DENIED


def test_facility_admin_reports_summary_drilldown_and_csv_stay_in_facility(
    facility_scoped_admin_client,
):
    client, engine = facility_scoped_admin_client
    created_at = datetime(2026, 11, 10, tzinfo=UTC)

    with Session(engine) as db:
        for facility_id, study_id, study_code, orads in (
            ("facility-alpha", "alpha-study", "SYNTHETIC-ALPHA", "O-RADS 2"),
            ("facility-beta", "beta-study", "SYNTHETIC-BETA", "O-RADS 5"),
        ):
            db.add(
                StudyModel(
                    id=study_id,
                    study_date="2026-11-10",
                    status="REVIEWED",
                    facility_id=facility_id,
                    created_at=created_at,
                )
            )
            db.flush()
            image_id = f"{study_id}-image"
            db.add(
                ImageModel(
                    id=image_id,
                    study_id=study_id,
                    filename=f"{study_id}.png",
                    raw_path=f"{study_id}.png",
                )
            )
            db.flush()
            db.add(
                ReviewModel(
                    id=f"{study_id}-review",
                    image_id=image_id,
                    doctor_id=f"{study_id}-doctor",
                    verified_mask_rle={"counts": [1, 1]},
                    hitl_feedback={"orads": orads},
                    created_at=created_at,
                )
            )
        db.commit()

    summary_response = client.get("/api/admin/analytics/summary")
    drilldown_response = client.get("/api/admin/reports/cases")
    excluded_filter_response = client.get("/api/admin/reports/cases", params={"orads": "O-RADS 5"})
    csv_response = client.get("/api/admin/reports/cases/export-csv")

    assert summary_response.status_code == 200
    assert drilldown_response.status_code == 403
    assert excluded_filter_response.status_code == 403
    assert csv_response.status_code == 403
    assert drilldown_response.json()["detail"] == REPORT_DETAIL_DENIED
    assert excluded_filter_response.json()["detail"] == REPORT_DETAIL_DENIED
    assert csv_response.json()["detail"] == REPORT_DETAIL_DENIED
    summary = summary_response.json()
    assert summary["total_cases"] == summary["total_images"] == summary["total_reviews"] == 1
    assert summary["orads_distribution"]["O-RADS 2"] == 1
    assert summary["orads_distribution"]["O-RADS 5"] == 0


def test_analytics_case_distributions_match_latest_per_study_drilldown(admin_client):
    client, engine = admin_client
    base = datetime(2026, 11, 10, tzinfo=UTC)

    with Session(engine) as db:
        db.add_all(
            [
                UserModel(
                    id="uuid-doctor-a",
                    username="doctor-a",
                    full_name="Doctor A",
                    role="DOCTOR",
                    facility_id="FAC-DEFAULT-TEST",
                ),
                UserModel(
                    id="uuid-doctor-b",
                    username="doctor-b",
                    full_name="Doctor B",
                    role="DOCTOR",
                    facility_id="FAC-DEFAULT-TEST",
                ),
            ]
        )
        db.flush()
        db.add_all(
            [
                StudyModel(
                    id="multi-review-study",
                    study_date="2026-11-10",
                    status="REVIEWED",
                    created_at=base,
                ),
                StudyModel(
                    id="unreviewed-study",
                    study_date="2026-11-09",
                    status="PENDING",
                    assignee_id="uuid-doctor-a",
                    created_at=base - timedelta(days=1),
                ),
                StudyModel(
                    id="orads-zero-study",
                    study_date="2026-11-08",
                    status="REVIEWED",
                    created_at=base - timedelta(days=2),
                ),
            ]
        )
        db.add_all(
            [
                ImageModel(
                    id="older-image",
                    study_id="multi-review-study",
                    filename="synthetic-older.png",
                    raw_path="synthetic-older.png",
                ),
                ImageModel(
                    id="latest-image",
                    study_id="multi-review-study",
                    filename="synthetic-latest.png",
                    raw_path="synthetic-latest.png",
                ),
                ImageModel(
                    id="orads-zero-image",
                    study_id="orads-zero-study",
                    filename="synthetic-orads-zero.png",
                    raw_path="synthetic-orads-zero.png",
                ),
            ]
        )
        db.add_all(
            [
                ReviewModel(
                    id="older-review",
                    image_id="older-image",
                    doctor_id="doctor-a",
                    verified_mask_rle={"counts": [1, 1]},
                    lesion_type="Nang đơn giản",
                    hitl_feedback={"orads": "O-RADS 2"},
                    created_at=base,
                ),
                ReviewModel(
                    id="latest-review",
                    image_id="latest-image",
                    doctor_id="doctor-b",
                    verified_mask_rle={"counts": [1, 1]},
                    lesion_type="U quái (Dermoid cyst)",
                    hitl_feedback={"orads": "O-RADS 3"},
                    created_at=base + timedelta(minutes=1),
                ),
                ReviewModel(
                    id="orads-zero-review",
                    image_id="orads-zero-image",
                    doctor_id="doctor-a",
                    verified_mask_rle={"counts": [1, 1]},
                    lesion_type="UNSPECIFIED",
                    hitl_feedback={"orads": "O-RADS 0"},
                    created_at=base - timedelta(days=2),
                ),
            ]
        )
        db.commit()

    summary_response = client.get("/api/admin/analytics/summary")
    drilldown_response = client.get("/api/admin/reports/cases")

    assert summary_response.status_code == 200
    assert drilldown_response.status_code == 403
    assert drilldown_response.json()["detail"] == REPORT_DETAIL_DENIED
    summary = summary_response.json()

    assert summary["total_reviews"] == 3
    assert summary["total_cases"] == 3
    assert summary["orads_distribution"]["O-RADS 3"] == 1
    assert summary["orads_distribution"]["O-RADS 0"] == 1
    assert summary["orads_distribution"]["Chưa ghi nhận"] == 1

    orads_zero_cases = client.get("/api/admin/reports/cases", params={"orads": "O-RADS 0"})
    assert orads_zero_cases.status_code == 403
    assert orads_zero_cases.json()["detail"] == REPORT_DETAIL_DENIED

    prior_doctor_summary_response = client.get("/api/admin/analytics/summary", params={"doctor_id": "uuid-doctor-a"})
    prior_doctor_detail = client.get("/api/admin/reports/cases", params={"doctor_id": "uuid-doctor-a"})
    latest_doctor_summary_response = client.get("/api/admin/analytics/summary", params={"doctor_id": "uuid-doctor-b"})
    latest_doctor_detail = client.get("/api/admin/reports/cases", params={"doctor_id": "uuid-doctor-b"})
    assert prior_doctor_summary_response.status_code == 200
    assert latest_doctor_summary_response.status_code == 200
    assert prior_doctor_detail.status_code == latest_doctor_detail.status_code == 403
    assert prior_doctor_summary_response.json()["total_cases"] == 2
    assert latest_doctor_summary_response.json()["total_cases"] == 1
