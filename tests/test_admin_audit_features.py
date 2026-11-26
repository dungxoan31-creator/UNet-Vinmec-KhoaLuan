"""Unit and integration tests for admin audit event filtering, categorization, and actor name resolution."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.security import create_access_token
from backend.db.database import (
    AuditLogModel,
    Base,
    FacilityModel,
    ImageModel,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
    lay_db,
)


def test_admin_audit_filtering_and_actor_name(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-secret-for-audit-features-654321")
    from backend.app.main import app

    engine = create_engine(
        f"sqlite:///{tmp_path / 'admin-audit-features.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        admin_user = UserModel(
            id="admin-user-01",
            email="admin01@test.local",
            email_verified=True,
            full_name="Quản Trị Viên Hệ Thống",
            role="ADMIN",
            is_global_admin=True,
            is_active=True,
        )
        doctor_user = UserModel(
            id="doctor-uuid-99",
            email="dr_mai@test.local",
            email_verified=True,
            full_name="BS. Lê Thị Mai",
            role="DOCTOR",
            is_active=True,
        )
        fac = FacilityModel(id="fac-audit-01", facility_code="AUDIT01", name="Audit Fac", is_active=True)
        test_study = StudyModel(
            id="study-002",
            facility_id="fac-audit-01",
            study_date=datetime(2026, 11, 21, 15, 0, 0, tzinfo=UTC),
        )
        test_image = ImageModel(
            id="img-001",
            study_id="study-002",
            filename="vinmec_us_001.jpg",
            raw_path="uploads/vinmec_us_001.jpg",
            laterality="L",
        )
        db.add_all([
            fac,
            admin_user,
            doctor_user,
            test_study,
            test_image,
            UserRoleGrantModel(user_id="admin-user-01", role="ADMIN"),
            UserRoleGrantModel(user_id="doctor-uuid-99", role="DOCTOR"),
            # Event 1: Auth / Success
            AuditLogModel(
                entity_name="user",
                entity_id="admin-user-01",
                action_type="GOOGLE_LOGIN_SUCCESS",
                actor_id="admin-user-01",
                details={},
                timestamp=datetime(2026, 11, 21, 15, 0, 0, tzinfo=UTC),
            ),
            # Event 2: Image / Allowed
            AuditLogModel(
                entity_name="image",
                entity_id="img-001",
                action_type="CLINICAL_IMAGE_READ",
                actor_id="doctor-uuid-99",
                details={"outcome": "ALLOWED"},
                timestamp=datetime(2026, 11, 21, 15, 1, 0, tzinfo=UTC),
            ),
            # Event 3: Case / Denied
            AuditLogModel(
                entity_name="study",
                entity_id="study-002",
                action_type="CLINICAL_CASE_ACCESS_DENIED",
                actor_id="doctor-uuid-99",
                details={"outcome": "DENIED"},
                timestamp=datetime(2026, 11, 21, 15, 2, 0, tzinfo=UTC),
            ),
            # Event 4: Report / Success
            AuditLogModel(
                entity_name="report",
                entity_id="rep-003",
                action_type="EXPORT_REPORT",
                actor_id="admin-user-01",
                details={},
                timestamp=datetime(2026, 11, 21, 15, 3, 0, tzinfo=UTC),
            ),
        ])
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    headers = {"Authorization": f"Bearer {create_access_token({'sub': 'admin-user-01', 'uid': 'admin-user-01'})}"}

    try:
        with TestClient(app) as client:
            # 1. Test actor_name resolution
            resp = client.get("/api/admin/audit-events", headers=headers)
            assert resp.status_code == 200
            data = resp.json()
            assert data["total"] == 4
            items_by_action = {it["action_type"]: it for it in data["items"]}

            assert items_by_action["CLINICAL_IMAGE_READ"]["actor_name"] == "BS. Lê Thị Mai"
            assert items_by_action["CLINICAL_IMAGE_READ"]["actor_id"] == "doctor-uuid-99"
            assert items_by_action["CLINICAL_IMAGE_READ"]["object_name"] == "Ảnh buồng trứng Trái (vinmec_us_001.jpg)"
            assert items_by_action["CLINICAL_CASE_ACCESS_DENIED"]["object_name"] == "Ca khám 000001"
            assert items_by_action["GOOGLE_LOGIN_SUCCESS"]["actor_name"] == "Quản Trị Viên Hệ Thống"
            assert items_by_action["GOOGLE_LOGIN_SUCCESS"]["actor_id"] == "admin-user-01"

            # 2. Test Category filter: auth
            resp_auth = client.get("/api/admin/audit-events?category=auth", headers=headers)
            assert resp_auth.status_code == 200
            assert resp_auth.json()["total"] == 1
            assert resp_auth.json()["items"][0]["action_type"] == "GOOGLE_LOGIN_SUCCESS"

            # 3. Test Category filter: image
            resp_img = client.get("/api/admin/audit-events?category=image", headers=headers)
            assert resp_img.status_code == 200
            assert resp_img.json()["total"] == 1
            assert resp_img.json()["items"][0]["action_type"] == "CLINICAL_IMAGE_READ"

            # 4. Test Result filter: failure / denied
            resp_fail = client.get("/api/admin/audit-events?result=failure", headers=headers)
            assert resp_fail.status_code == 200
            assert resp_fail.json()["total"] == 1
            assert resp_fail.json()["items"][0]["action_type"] == "CLINICAL_CASE_ACCESS_DENIED"

            # 5. Test Result filter: success
            resp_succ = client.get("/api/admin/audit-events?result=success", headers=headers)
            assert resp_succ.status_code == 200
            assert resp_succ.json()["total"] == 3

            # 6. Test Search by user full name
            resp_search_name = client.get("/api/admin/audit-events?q=Lê Thị Mai", headers=headers)
            assert resp_search_name.status_code == 200
            assert resp_search_name.json()["total"] == 2
            for it in resp_search_name.json()["items"]:
                assert it["actor_id"] == "doctor-uuid-99"

            # 7. Test Export with category filter
            resp_export = client.get("/api/admin/audit-events/export?category=report", headers=headers)
            assert resp_export.status_code == 200
            export_data = resp_export.json()
            assert export_data["total"] == 1
            assert export_data["items"][0]["action_type"] == "EXPORT_REPORT"
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_audit_search_finds_events_recorded_with_user_id(tmp_path, monkeypatch):
    # EXAM_COMPLETED and several other writers store user.id rather than username as actor_id.
    monkeypatch.setenv("APP_JWT_SECRET", "test-secret-for-audit-features-654321")
    from backend.app.main import app

    engine = create_engine(f"sqlite:///{tmp_path / 'audit-id.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([
            UserModel(id="admin-user-01", email="admin01@test.local", email_verified=True, full_name="Quản Trị", role="ADMIN",
                      is_global_admin=True, is_active=True),
            UserModel(id="doctor-uuid-99", email="dr_mai@test.local", email_verified=True, full_name="BS. Lê Thị Mai", role="DOCTOR",
                      is_active=True),
            FacilityModel(id="fac-audit-id", facility_code="AUDITID", name="Audit ID Fac", is_active=True),
            UserRoleGrantModel(user_id="admin-user-01", role="ADMIN"),
            StudyModel(id="study-002", facility_id="fac-audit-id", study_date=datetime(2026, 11, 21, tzinfo=UTC)),
            AuditLogModel(entity_name="study", entity_id="study-002", action_type="EXAM_COMPLETED",
                          actor_id="doctor-uuid-99", details={}, timestamp=datetime(2026, 11, 21, tzinfo=UTC)),
        ])
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    headers = {"Authorization": f"Bearer {create_access_token({'sub': 'admin-user-01', 'uid': 'admin-user-01'})}"}
    try:
        with TestClient(app) as client:
            for param in ("q", "actor"):
                for term in ("Lê Thị Mai", "doctor-uuid-99"):
                    for path in ("/api/admin/audit-events", "/api/admin/audit-events/export"):
                        data = client.get(path, params={param: term}, headers=headers).json()
                        assert [it["action_type"] for it in data["items"]] == ["EXAM_COMPLETED"], (path, param, term)
            assert client.get("/api/admin/audit-events", params={"actor": "nobody"}, headers=headers).json()["total"] == 0
            # Historical rows are matched in place, never rewritten.
            with Session(engine) as db:
                assert db.query(AuditLogModel).filter_by(action_type="EXAM_COMPLETED").one().actor_id == "doctor-uuid-99"
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_admin_user_delete_is_audited_and_refusals_leave_no_row(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-secret-for-audit-features-654321")
    from backend.app.main import app

    engine = create_engine(f"sqlite:///{tmp_path / 'user-delete.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([
            UserModel(id="admin-user-01", email="admin01@test.local", email_verified=True, full_name="Quản Trị", role="ADMIN",
                      is_global_admin=True, is_active=True),
            UserModel(id="doctor-gone", email="dr_gone@test.local", email_verified=True, full_name="BS. Rời Đi", role="DOCTOR",
                      is_active=True),
            UserRoleGrantModel(user_id="admin-user-01", role="ADMIN"),
        ])
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    headers = {"Authorization": f"Bearer {create_access_token({'sub': 'admin-user-01', 'uid': 'admin-user-01'})}"}
    try:
        with TestClient(app) as client:
            assert client.delete("/api/admin/users/admin-user-01", headers=headers).status_code == 400
            assert client.delete("/api/admin/users/doctor-gone", headers=headers).status_code == 200
    finally:
        app.dependency_overrides.pop(lay_db, None)

    with Session(engine) as db:
        rows = db.query(AuditLogModel).filter(AuditLogModel.action_type == "ADMIN_USER_DELETE").all()
        assert [(r.entity_id, r.actor_id, r.details["email"]) for r in rows] == [("doctor-gone", "admin-user-01", "dr_gone@test.local")]
        assert db.get(UserModel, "doctor-gone") is None
    engine.dispose()
