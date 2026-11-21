import csv
import io

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.security import create_access_token, require_admin
from backend.db.database import (
    Base,
    ImageModel,
    PredictionModel,
    ReviewModel,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
    lay_db,
)


def test_admin_analytics_summary_and_doctor_stats(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-only-secret-for-admin-reports-123456")

    from backend.app.main import app

    engine = create_engine(
        f"sqlite:///{tmp_path / 'admin-reports.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        nguoi_dung_quan_tri = UserModel(
            id="admin-1",
            username="admin",
            full_name="Quản trị viên",
            role="ADMIN",
            is_global_admin=True,
            password_hash=None,
        )
        nguoi_dung_bac_si = UserModel(
            id="doc-1",
            username="doctor",
            full_name="BS.CKI Nguyễn Văn A",
            role="DOCTOR",
            department="Khoa Chẩn đoán Hình ảnh",
            password_hash=None,
        )
        inactive_doctor = UserModel(
            id="doc-2",
            username="doctor-no-reviews",
            full_name="BS chưa có lượt rà soát",
            role="DOCTOR",
            password_hash=None,
        )
        study = StudyModel(
            id="study-1",
            study_date="2026-11-01",
            status="REVIEWED",
            exam_status="COMPLETED",
        )
        img1 = ImageModel(
            id="img-1",
            study_id="study-1",
            filename="us_01.png",
            raw_path="uploads/us_01.png",
            source_content_sha256="hash123",
            laterality="L",
        )
        pred1 = PredictionModel(
            id="pred-1",
            image_id="img-1",
            iqa_score=0.85,
            confidence_score=0.92,
            raw_mask_rle={"counts": [10, 20]},
            measurements={"has_lesion": True},
        )
        review1 = ReviewModel(
            id="rev-1",
            image_id="img-1",
            prediction_id="pred-1",
            doctor_id="doctor",
            doctor_action="ACCEPTED_RAW",
            verified_mask_rle={"counts": [10, 20]},
            lesion_type="U quái (Dermoid cyst)",
            max_diameter_mm=25.4,
            ortho_diameter_mm=18.2,
            time_spent_seconds=65,
            hitl_feedback={"orads": "O-RADS 2", "orads_score": "O-RADS 2", "lesion_type": "teratoma"},
        )
        db.add_all(
            [
                nguoi_dung_quan_tri,
                nguoi_dung_bac_si,
                inactive_doctor,
                UserRoleGrantModel(user_id=nguoi_dung_quan_tri.id, role="ADMIN"),
                UserRoleGrantModel(user_id=nguoi_dung_quan_tri.id, role="DOCTOR"),
                UserRoleGrantModel(user_id=nguoi_dung_bac_si.id, role="DOCTOR"),
                UserRoleGrantModel(user_id=inactive_doctor.id, role="DOCTOR"),
                study,
                img1,
                pred1,
                review1,
            ]
        )
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db

    try:
        with TestClient(app) as client:
            # Test clients sign bearer tokens directly; local password login is retired.
            admin_token = create_access_token({"sub": "admin", "uid": "admin-1", "token_version": 1})
            admin_headers = {"Authorization": f"Bearer {admin_token}"}

            # 2. Test GET /api/admin/analytics/summary
            summary_res = client.get("/api/admin/analytics/summary", headers=admin_headers)
            assert summary_res.status_code == 200
            summary = summary_res.json()
            assert summary["total_cases"] == 1
            assert summary["completed_cases"] == 1
            assert summary["total_images"] == 1
            assert summary["total_predictions"] == 1
            assert summary["total_reviews"] == 1
            assert summary["overall_consensus_rate_pct"] == 100.0
            assert summary["avg_iqa_score"] == 0.85
            assert summary["iqa_pass_rate_pct"] == 100.0
            assert summary["iqa_scored_count"] == 1
            assert summary["active_doctors_count"] == 1
            assert summary["orads_distribution"]["O-RADS 2"] == 1
            assert summary["lesion_distribution"]["U quái (Dermoid cyst)"] == 1
            assert summary["action_distribution"]["ACCEPTED_RAW"] == 1
            assert summary["iqa_tiers"]["Xuất sắc (≥ 0.8)"] == 1
            assert isinstance(summary["timeline_trend"], list)
            assert len(summary["timeline_trend"]) > 0
            assert summary["avg_review_seconds"] == 65.0
            assert summary["review_duration_count"] == 1
            assert "generated_at" in summary

            # Test summary with filters
            filtered_summary = client.get(
                "/api/admin/analytics/summary?days=30&status=REVIEWED&doctor_id=doctor", headers=admin_headers
            )
            assert filtered_summary.status_code == 200
            assert filtered_summary.json()["total_cases"] == 1

            empty_summary = client.get("/api/admin/analytics/summary?days=30&status=PENDING", headers=admin_headers)
            assert empty_summary.status_code == 200
            empty_metrics = empty_summary.json()
            assert empty_metrics["total_cases"] == 0
            assert empty_metrics["overall_consensus_rate_pct"] is None
            assert empty_metrics["avg_iqa_score"] is None
            assert empty_metrics["iqa_pass_rate_pct"] is None
            assert empty_metrics["avg_review_seconds"] is None
            assert empty_metrics["iqa_scored_count"] == 0
            assert empty_metrics["review_duration_count"] == 0

            # Calendar bounds include the whole selected day in Vietnam (UTC+7).
            from datetime import datetime

            with Session(engine) as db:
                original_created_at = db.get(StudyModel, "study-1").created_at
                db.get(StudyModel, "study-1").created_at = datetime(2026, 11, 1, 16, 59, 59)
                db.commit()
            for query, expected in [
                ("start_date=2026-11-01&end_date=2026-11-01", 1),
                ("start_date=2026-11-02", 0),
                ("end_date=2026-10-31", 0),
            ]:
                result = client.get(f"/api/admin/analytics/summary?{query}", headers=admin_headers)
                assert result.status_code == 200
                assert result.json()["total_cases"] == expected
            for query in ["start_date=2026-11-02&end_date=2026-11-01", "start_date=invalid"]:
                assert client.get(f"/api/admin/analytics/summary?{query}", headers=admin_headers).status_code == 422
            with Session(engine) as db:
                db.get(StudyModel, "study-1").created_at = original_created_at
                db.commit()

            # Admin reporting must not expose case-level clinical details.
            drilldown_all = client.get("/api/admin/reports/cases", headers=admin_headers)
            assert drilldown_all.status_code == 403

            # Case-level CSV export follows the same restriction.
            drilldown_csv = client.get("/api/admin/reports/cases/export-csv?orads=O-RADS 2", headers=admin_headers)
            assert drilldown_csv.status_code == 403

            # 4. Test GET /api/admin/doctor-stats
            doc_stats_res = client.get("/api/admin/doctor-stats", headers=admin_headers)
            assert doc_stats_res.status_code == 200
            doc_stats = doc_stats_res.json()
            assert len(doc_stats) >= 1
            doc_item = next((d for d in doc_stats if d["doctor_id"] == "doc-1"), None)
            assert doc_item is not None
            assert doc_item["doctor_name"] == "BS.CKI Nguyễn Văn A"
            assert doc_item["signed_count"] == 1
            assert doc_item["raw_accepted_count"] == 1
            assert doc_item["modified_count"] == 0
            assert doc_item["consensus_rate_pct"] == 100.0
            assert doc_item["avg_review_seconds"] == 65.0
            assert doc_item["review_duration_count"] == 1
            no_review_item = next((d for d in doc_stats if d["doctor_id"] == "doc-2"), None)
            assert no_review_item is not None
            assert no_review_item["consensus_rate_pct"] is None
            assert no_review_item["avg_review_seconds"] is None
            assert no_review_item["review_duration_count"] == 0

            with Session(engine) as db:
                db.query(PredictionModel).filter_by(id="pred-1").update({"iqa_score": 0.0})
                db.query(ReviewModel).filter_by(id="rev-1").update(
                    {
                        "doctor_action": "MODIFIED",
                        "time_spent_seconds": 0,
                    }
                )
                db.commit()
            measured_zero = client.get("/api/admin/analytics/summary", headers=admin_headers)
            assert measured_zero.status_code == 200
            zero_metrics = measured_zero.json()
            assert zero_metrics["iqa_scored_count"] == 1
            assert zero_metrics["avg_iqa_score"] == 0.0
            assert zero_metrics["iqa_pass_rate_pct"] == 0.0
            assert zero_metrics["overall_consensus_rate_pct"] == 0.0
            assert zero_metrics["review_duration_count"] == 1
            assert zero_metrics["avg_review_seconds"] == 0.0

            # 5. Test Doctor isolation: Doctor cannot access admin reports
            doc_token = create_access_token({"sub": "doctor", "uid": "doc-1", "token_version": 1})
            doc_headers = {"Authorization": f"Bearer {doc_token}"}

            forbidden_summary = client.get("/api/admin/analytics/summary", headers=doc_headers)
            assert forbidden_summary.status_code == 403

            forbidden_cases = client.get("/api/admin/reports/cases", headers=doc_headers)
            assert forbidden_cases.status_code == 403
    finally:
        app.dependency_overrides.pop(lay_db, None)


def test_admin_csv_exports_round_trip_commas_quotes_and_newlines(tmp_path):
    from backend.app.main import app

    engine = create_engine(
        f"sqlite:///{tmp_path / 'admin-csv-round-trip.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    quan_tri_vien = UserModel(
        id="csv-admin",
        username="csv-admin",
        full_name="Synthetic Admin",
        role="ADMIN",
        facility_id=None,
        is_global_admin=True,
        role_grants=[
            UserRoleGrantModel(user_id="csv-admin", role="ADMIN"),
            UserRoleGrantModel(user_id="csv-admin", role="DOCTOR"),
        ],
    )
    doctor_name = 'Dr, "Quoted"' + chr(10) + "Second Line"
    bac_si = UserModel(
        id="csv-doctor-id",
        username="csv-doctor",
        full_name=doctor_name,
        role="DOCTOR",
        department="Synthetic",
    )
    with Session(engine) as db:
        study = StudyModel(
            id="csv-study",
            study_date="2026-11-10",
            status="REVIEWED",
        )
        db.add_all([bac_si, UserRoleGrantModel(user_id=bac_si.id, role="DOCTOR"), study])
        db.flush()
        anh = ImageModel(
            id="csv-image",
            study_id=study.id,
            filename="synthetic.png",
            raw_path="synthetic.png",
        )
        db.add(anh)
        db.flush()
        db.add(
            ReviewModel(
                id="csv-review",
                image_id=anh.id,
                doctor_id=bac_si.username,
                doctor_action="ACCEPTED_RAW",
                verified_mask_rle={"counts": [1, 1]},
                time_spent_seconds=10,
            )
        )
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    previous_db_override = app.dependency_overrides.get(lay_db)
    previous_admin_override = app.dependency_overrides.get(require_admin)
    app.dependency_overrides[lay_db] = temporary_db
    app.dependency_overrides[require_admin] = lambda: quan_tri_vien
    try:
        with TestClient(app) as client:
            drilldown_response = client.get("/api/admin/reports/cases/export-csv")
            assert drilldown_response.status_code == 403

            productivity_response = client.get("/api/admin/reports/doctor-productivity/export-csv")
            assert productivity_response.status_code == 200
            assert productivity_response.content.startswith(b"\xef\xbb\xbf")
            assert "filename=doctor_productivity_report.csv" in productivity_response.headers["content-disposition"]
            productivity_rows = list(
                csv.reader(io.StringIO(productivity_response.content.decode("utf-8-sig"), newline=""))
            )
            assert len(productivity_rows) == 2
            assert productivity_rows[0] == [
                "Mã BS",
                "Họ và tên",
                "Khoa phòng",
                "Số lượt rà soát",
                "Chấp nhận AI",
                "Chỉnh sửa",
                "Từ chối",
                "Tỷ lệ đồng thuận (%)",
                "Thời gian TB (giây)",
                "Hoạt động cuối",
            ]
            assert len(productivity_rows[1]) == 10
            assert productivity_rows[1][0] == "csv-doctor-id"
            assert productivity_rows[1][1] == doctor_name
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


def test_ai_agreement_metrics_exclude_manual_reviews(tmp_path, monkeypatch):
    """Manual reviews have no AI result, so they cannot count as agreeing or disagreeing with AI."""
    monkeypatch.setenv("APP_JWT_SECRET", "test-only-secret-for-admin-reports-123456")
    from backend.app.main import app

    engine = create_engine(f"sqlite:///{tmp_path / 'manual-metrics.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all(
            [
                UserModel(id="admin-1", username="admin", full_name="Admin", role="ADMIN", is_global_admin=True),
                UserModel(id="doc-1", username="doctor", full_name="Doctor", role="DOCTOR"),
                UserRoleGrantModel(user_id="admin-1", role="ADMIN"),
                UserRoleGrantModel(user_id="doc-1", role="DOCTOR"),
                StudyModel(id="study-1", study_date="2026-11-01", status="REVIEWED"),
                ImageModel(
                    id="img-ai",
                    study_id="study-1",
                    filename="a.png",
                    raw_path="a.png",
                    source_content_sha256="h1",
                    laterality="L",
                ),
                ImageModel(
                    id="img-manual",
                    study_id="study-1",
                    filename="b.png",
                    raw_path="b.png",
                    source_content_sha256="h2",
                    laterality="R",
                ),
                PredictionModel(id="pred-1", image_id="img-ai", raw_mask_rle={"counts": [1]}, measurements={}),
                ReviewModel(
                    id="rev-ai",
                    image_id="img-ai",
                    prediction_id="pred-1",
                    doctor_id="doctor",
                    doctor_action="ACCEPTED_RAW",
                    verified_mask_rle={"counts": [1]},
                    is_official_ground_truth=True,
                    ground_truth_confirmed_by="doc-1",
                    ground_truth_mask_sha256="0" * 64,
                ),
                ReviewModel(
                    id="rev-manual",
                    image_id="img-manual",
                    prediction_id=None,
                    doctor_id="doctor",
                    doctor_action="MODIFIED",
                    verified_mask_rle={"counts": [1]},
                    is_official_ground_truth=True,
                    ground_truth_confirmed_by="doc-1",
                    ground_truth_mask_sha256="0" * 64,
                    hitl_feedback={"result_source": "MANUAL"},
                ),
            ]
        )
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    try:
        with TestClient(app) as client:
            headers = {
                "Authorization": "Bearer " + create_access_token({"sub": "admin", "uid": "admin-1", "token_version": 1})
            }
            summary = client.get("/api/admin/analytics/summary", headers=headers).json()
            assert summary["total_reviews"] == 2
            # The agreement denominator is AI-backed reviews only, not total_reviews.
            assert summary["ai_review_count"] == 1
            assert summary["overall_consensus_rate_pct"] == 100.0
            assert summary["action_distribution"] == {"ACCEPTED_RAW": 1, "MODIFIED": 0, "REJECTED_ALL": 0}
            doctor = next(
                row
                for row in client.get("/api/admin/doctor-stats", headers=headers).json()
                if row["doctor_name"] == "Doctor"
            )
            assert doctor["signed_count"] == 2
            assert doctor["modified_count"] == 0
            assert doctor["consensus_rate_pct"] == 100.0
            stats = client.get("/api/stats", headers=headers).json()
            assert stats["ground_truth_confirmed"] == 2
            assert stats["ai_consensus_rate_pct"] == 100.0
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_lesion_groups_put_malignancy_first_and_ignore_morphology_only_text():
    from backend.app.routers.admin import _phan_loai_nhom_ton_thuong as nhom

    assert nhom("Ung thư biểu mô tuyến thanh dịch độ cao") == "Ung thư / ác tính"
    assert nhom("Ung thư buồng trứng ác tính (Carcinoma)") == "Ung thư / ác tính"
    assert nhom("U nang tuyến thanh dịch") == "U nang tuyến thanh dịch"
    assert nhom("Nang buồng trứng chưa phân loại (O-RADS 0)") == "Khác / Chưa ghi nhận"
    assert nhom("Nang đơn thùy có phần đặc") == "Khác / Chưa ghi nhận"
    assert nhom("Nang đơn giản") == "Nang đơn giản"


def test_doctor_table_and_csv_follow_report_date_filters(tmp_path, monkeypatch):
    """The productivity table must cover the same studies as the charts, not every review ever made."""
    from datetime import datetime

    monkeypatch.setenv("APP_JWT_SECRET", "test-only-secret-for-admin-reports-123456")
    from backend.app.main import app

    engine = create_engine(f"sqlite:///{tmp_path / 'filters.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        rows = [
            UserModel(id="admin-1", username="admin", full_name="Admin", role="ADMIN", is_global_admin=True),
            UserModel(id="doc-1", username="doctor", full_name="Doctor", role="DOCTOR"),
            UserRoleGrantModel(user_id="admin-1", role="ADMIN"),
            UserRoleGrantModel(user_id="doc-1", role="DOCTOR"),
        ]
        # 2026-11-01 00:30 Vietnam time is 2026-10-31 17:30 UTC.
        for key, created_at, meno in (
            ("old", datetime(2026, 10, 1, 3), "POST"),
            ("new", datetime(2026, 10, 31, 17, 30), "PRE"),
        ):
            rows += [
                StudyModel(
                    id=f"study-{key}",
                    study_date="2026-11-01",
                    status="REVIEWED",
                    created_at=created_at,
                    menopausal_status=meno,
                ),
                ImageModel(
                    id=f"img-{key}",
                    study_id=f"study-{key}",
                    filename="a.png",
                    raw_path="a.png",
                    source_content_sha256=f"h-{key}",
                    laterality="L",
                ),
                PredictionModel(id=f"pred-{key}", image_id=f"img-{key}", raw_mask_rle={"counts": [1]}, measurements={}),
                ReviewModel(
                    id=f"rev-{key}",
                    image_id=f"img-{key}",
                    prediction_id=f"pred-{key}",
                    doctor_id="doctor",
                    doctor_action="ACCEPTED_RAW" if key == "new" else "REJECTED_ALL",
                    verified_mask_rle={"counts": [1]},
                    created_at=created_at,
                ),
            ]
        db.add_all(rows)
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    try:
        with TestClient(app) as client:
            headers = {
                "Authorization": "Bearer " + create_access_token({"sub": "admin", "uid": "admin-1", "token_version": 1})
            }
            params = {"start_date": "2026-11-01", "end_date": "2026-11-01"}
            summary = client.get("/api/admin/analytics/summary", headers=headers, params=params).json()
            assert summary["total_cases"] == 1

            doctor = next(
                r
                for r in client.get("/api/admin/doctor-stats", headers=headers, params=params).json()
                if r["doctor_id"] == "doc-1"
            )
            assert (doctor["signed_count"], doctor["rejected_count"], doctor["consensus_rate_pct"]) == (1, 0, 100.0)
            assert doctor["last_active"] == "01/11/2026 00:30"

            unfiltered = next(
                r for r in client.get("/api/admin/doctor-stats", headers=headers).json() if r["doctor_id"] == "doc-1"
            )
            assert unfiltered["signed_count"] == 2

            csv_rows = list(
                csv.reader(
                    io.StringIO(
                        client.get(
                            "/api/admin/reports/doctor-productivity/export-csv",
                            headers=headers,
                            params={**params, "doctor_id": "doc-1"},
                        ).content.decode("utf-8-sig"),
                        newline="",
                    )
                )
            )
            assert len(csv_rows) == 2
            assert csv_rows[1][3] == "1"
            assert "None" not in csv_rows[1]
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()
