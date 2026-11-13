"""Clinical records and images require an authenticated account."""

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.db.database import Base, UserModel, UserRoleGrantModel, lay_db


def test_clinical_api_requires_token_and_doctor_can_read_cases(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-only-long-random-signing-secret-123456")
    from backend.app.main import app

    engine = create_engine(f"sqlite:///{tmp_path / 'protected.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        from backend.db.database import FacilityModel
        fac = FacilityModel(id="FAC-DEFAULT-TEST", facility_code="FAC-DEFAULT-TEST", name="Default Facility", is_active=True)
        doc = UserModel(id="doctor-id", username="doctor", full_name="Doctor", role="DOCTOR", facility_id="FAC-DEFAULT-TEST")
        db.add_all([fac, doc, UserRoleGrantModel(user_id="doctor-id", role="DOCTOR")])
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    try:
        with TestClient(app) as client:
            prompt_payload = {"image_id": "any-image-id", "box": [0, 0, 8, 8]}
            for method, duong_dan in [
                ("GET", "/api/cases"),
                ("GET", "/api/stats"),
                ("POST", "/api/upload"),
                ("POST", "/api/review"),
                ("POST", "/api/v1/cdss/evaluate"),
                ("GET", "/api/evaluation/metrics"),
                ("GET", "/api/images/missing/viewer-source"),
                ("GET", "/api/notifications"),
                ("POST", "/api/notifications/read"),
                ("GET", "/api/v1/clinical-templates"),
                ("POST", "/api/v1/clinical-templates/apply"),
            ]:
                assert client.request(method, duong_dan).status_code == 401, duong_dan
            assert client.post(
                "/api/v1/inference/interactive-prompt", json=prompt_payload
            ).status_code == 401

            from backend.app.security import create_access_token

            cookie_only_token = create_access_token({"sub": "doctor", "uid": "doctor-id"})
            client.cookies.set("ova_access_token", cookie_only_token, domain="testserver.local", path="/")
            client.cookies.set("ova_csrf_token", "csrf-test-token", domain="testserver.local", path="/")
            cookie_only = client.get("/api/cases")
            assert cookie_only.status_code == 200, "HttpOnly browser sessions must authenticate from the access cookie."
            csrf_missing = client.post("/api/notifications/read", json={"ids": []})
            assert csrf_missing.status_code == 403, "Cookie-authenticated writes require a CSRF header."
            csrf_valid = client.post(
                "/api/notifications/read",
                headers={"X-CSRF-Token": "csrf-test-token"},
                json={"ids": []},
            )
            assert csrf_valid.status_code == 200, csrf_valid.text
            assert client.post("/api/auth/login", json={"username": "doctor", "password": "wrong"}).status_code == 404
            csrf_token = client.cookies.get("ova_csrf_token")
            refresh = client.post(
                "/api/auth/refresh",
                headers={"X-Auth-Mode": "cookie", "X-CSRF-Token": csrf_token},
            )
            assert refresh.status_code == 200, refresh.text
            assert refresh.json()["access_token"] is None
            assert refresh.json()["token_type"] == "cookie"
            assert refresh.headers["cache-control"] == "no-store"
            refreshed_csrf_token = client.cookies.get("ova_csrf_token")
            assert refreshed_csrf_token and refreshed_csrf_token != csrf_token
            csrf_token = refreshed_csrf_token
            logout = client.post(
                "/api/auth/logout",
                headers={"X-Auth-Mode": "cookie", "X-CSRF-Token": csrf_token},
            )
            assert logout.status_code == 200, logout.text
            assert client.get("/api/auth/current-user").status_code == 401
            client.cookies.clear()

            token = create_access_token({"sub": "doctor", "uid": "doctor-id", "token_version": 2})
            headers = {"Authorization": f"Bearer {token}"}
            phan_hoi_ca_benh = client.get("/api/cases", headers=headers)
            assert phan_hoi_ca_benh.status_code == 200
            assert phan_hoi_ca_benh.headers["cache-control"] == "no-store"
            assert client.get("/api/stats", headers=headers).status_code == 200
            notification_response = client.get("/api/notifications", headers=headers)
            assert notification_response.json() == []
            assert notification_response.headers["cache-control"] == "no-store"
            empty_read = client.post("/api/notifications/read", headers=headers, json={"ids": []})
            assert empty_read.json() == {"status": "NOOP", "updated": 0}
            unsupported_read = client.post(
                "/api/notifications/read", headers=headers, json={"ids": ["notification-id"]}
            )
            assert unsupported_read.status_code == 501
            assert client.get("/api/health").status_code == 200
            assert client.get("/data/anything.png").status_code == 404
            foreign = client.get("/api/health", headers={"Origin": "https://untrusted.example"})
            assert "access-control-allow-origin" not in foreign.headers

            # UAT-04: Admin token must be forbidden (403) from accessing clinical details and images
            with Session(engine) as db:
                db.add_all([
                    UserModel(id="admin-id", username="admin", full_name="Admin", role="ADMIN", is_global_admin=True),
                    UserRoleGrantModel(user_id="admin-id", role="ADMIN"),
                ])
                db.commit()
            admin_token = create_access_token({"sub": "admin", "uid": "admin-id", "token_version": 1})
            admin_headers = {"Authorization": f"Bearer {admin_token}"}
            assert client.get("/api/notifications", headers=admin_headers).status_code == 403
            assert client.post(
                "/api/notifications/read", headers=admin_headers, json={"ids": []}
            ).status_code == 403
            assert client.post(
                "/api/v1/inference/interactive-prompt",
                headers=admin_headers,
                json=prompt_payload,
            ).status_code == 403

            import cv2
            import numpy as np

            from backend.app.routers import inference as inference_router

            upload_dir = tmp_path / "admin-upload-attempts"
            upload_dir.mkdir()
            monkeypatch.setattr(inference_router, "UPLOAD_DIR", str(upload_dir))
            encoded, byte_anh = cv2.imencode(
                ".png", np.full((128, 128), 127, dtype=np.uint8)
            )
            assert encoded
            upload_response = client.post(
                "/api/upload",
                headers=admin_headers,
                data={"anonymized_pid": "ADMIN-MUST-NOT-CREATE-PATIENT"},
                files={"file": ("standalone.png", byte_anh.tobytes(), "image/png")},
            )
            assert upload_response.status_code == 403, upload_response.text
            assert list(upload_dir.iterdir()) == []
            with Session(engine) as db:
                from backend.db.database import ImageModel, PatientModel, StudyModel

                assert db.query(PatientModel).count() == 0
                assert db.query(StudyModel).count() == 0
                assert db.query(ImageModel).count() == 0

            for method, duong_dan in [
                ("GET", "/api/cases"),
                ("GET", "/api/workspace/cases"),
                ("POST", "/api/workspace/cases/search"),
                ("GET", "/api/workspace/dashboard/summary?date=2026-10-26"),
                ("POST", "/api/v1/cdss/evaluate"),
                ("GET", "/api/v1/clinical-templates"),
                ("POST", "/api/v1/clinical-templates/apply"),
            ]:
                assert client.request(method, duong_dan, headers=admin_headers, json={}).status_code == 403, duong_dan
            # The archive is withheld until its provenance is verified, even for an authorized administrator.
            from backend.app.routers import evaluation as evaluation_router

            monkeypatch.setattr(evaluation_router, "SYNTHETIC_DEMO_MODE", False)
            for duong_dan in (
                "/api/evaluation/samples/43/workstation-bundle",
                "/api/evaluation/samples/43/download/image",
            ):
                phan_hoi = client.get(duong_dan, headers=admin_headers)
                assert phan_hoi.status_code == 503, f"{duong_dan}: {phan_hoi.status_code} {phan_hoi.text}"

            assert client.get("/api/cases/any-study-id", headers=admin_headers).status_code == 403
            assert client.get("/api/images/any-image-id/source.png", headers=admin_headers).status_code == 403
            assert client.get("/api/images/any-image-id/viewer-source", headers=admin_headers).status_code == 403
            assert client.get("/api/images/any-image-id/mask.png", headers=admin_headers).status_code == 403
            valid_mask_rle = {"shape": [512, 512], "counts": [512 * 512], "first_val": 0}
            assert (
                client.post(
                    "/api/images/any-image-id/measurements",
                    headers=admin_headers,
                    json={"rle_mask": valid_mask_rle},
                ).status_code
                == 403
            )
            assert (
                client.post(
                    "/api/images/any-image-id/calibrate?distance_mm=10&distance_pixels=20",
                    headers=admin_headers,
                ).status_code
                == 403
            )
            admin_lease_request = {
                "tab_id": "admin-tab-lease-1234",
                "page_instance_id": "admin-page-instance-1234",
            }
            assert (
                client.post(
                    "/api/workspace/cases/any-study-id/lease",
                    headers=admin_headers,
                    json=admin_lease_request,
                ).status_code
                == 403
            )
            assert (
                client.request(
                    "DELETE",
                    "/api/workspace/cases/any-study-id/lease",
                    headers=admin_headers,
                    json={"lease_token": "a" * 32, "page_instance_id": admin_lease_request["page_instance_id"]},
                ).status_code
                == 403
            )
            for method, duong_dan in [
                ("POST", "/api/upload"),
                ("POST", "/api/validate-image?image_id=any-image-id"),
                ("POST", "/api/predict/any-image-id"),
            ]:
                phan_hoi = client.request(method, duong_dan, headers=admin_headers)
                assert phan_hoi.status_code == 403, (duong_dan, phan_hoi.status_code, phan_hoi.text)

            mat_na_hop_le = {"shape": [512, 512], "counts": [512 * 512], "first_val": 0}
            ban_xem_xet_hop_le = {
                "image_id": "image-id",
                "study_id": "study-id",
                "prediction_id": "prediction-id",
                "verified_mask_rle": mat_na_hop_le,
                "expected_revision": 0,
                "request_id": "admin-review-request",
            }
            for method, duong_dan, body in [
                (
                    "POST",
                    "/api/reviews/batch",
                    {
                        "study_id": "study-id",
                        "expected_revision": 0,
                        "request_id": "admin-batch-request",
                        "reviews": [ban_xem_xet_hop_le],
                    },
                ),
                ("POST", "/api/review", ban_xem_xet_hop_le),
                (
                    "POST",
                    "/api/hitl/sessions",
                    {"study_id": "study-id", "participant_code": "admin-test"},
                ),
                ("GET", "/api/hitl/sessions/other-user-session", None),
            ]:
                phan_hoi = client.request(method, duong_dan, headers=admin_headers, json=body)
                assert phan_hoi.status_code == 403, (duong_dan, phan_hoi.status_code, phan_hoi.text)
            assert client.get("/api/evaluation/samples", headers=admin_headers).status_code == 503
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_clinical_case_and_image_access_audit_omits_patient_identifier(tmp_path, monkeypatch):
    from uuid import uuid4

    from backend.app.main import app
    from backend.app.security import create_access_token
    from backend.db.database import (
        AuditLogModel,
        FacilityModel,
        ImageModel,
        StudyModel,
        UserModel,
    )

    monkeypatch.setenv("APP_JWT_SECRET", "test-only-long-random-signing-secret-123456")
    engine = create_engine(f"sqlite:///{tmp_path / 'clinical_access_audit.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    facility_a = "FAC-AUDIT-A"
    facility_b = "FAC-AUDIT-B"
    study_id = str(uuid4())
    ma_anh = str(uuid4())
    duong_dan_anh = tmp_path / "synthetic-audit-image.png"
    byte_anh = b"synthetic image access fixture"
    duong_dan_anh.write_bytes(byte_anh)
    with Session(engine) as db:
        db.add_all([
            FacilityModel(id=facility_a, facility_code=facility_a, name="Synthetic Facility A", is_active=True),
            FacilityModel(id=facility_b, facility_code=facility_b, name="Synthetic Facility B", is_active=True),
        ])
        db.commit()
        doctor_a = UserModel(
            id="synthetic-doctor-a",
            username="synthetic_doctor_a",
            full_name="Synthetic Doctor A",
            role="DOCTOR",
            facility_id=facility_a,
            is_active=True,
            token_version=1,
        )
        doctor_b = UserModel(
            id="synthetic-doctor-b",
            username="synthetic_doctor_b",
            full_name="Synthetic Doctor B",
            role="DOCTOR",
            facility_id=facility_b,
            is_active=True,
            token_version=1,
        )
        admin_only = UserModel(
            id="synthetic-admin-only",
            username="synthetic_admin_only",
            full_name="Synthetic Admin Only",
            role="ADMIN",
            is_global_admin=True,
            is_active=True,
            token_version=1,
        )
        db.add_all([doctor_a, doctor_b, admin_only])
        db.commit()
        db.add_all([
            UserRoleGrantModel(user_id=doctor_a.id, role="DOCTOR"),
            UserRoleGrantModel(user_id=doctor_b.id, role="DOCTOR"),
            UserRoleGrantModel(user_id=admin_only.id, role="ADMIN"),
        ])
        db.commit()
        db.add(
            StudyModel(
                id=study_id,
                study_code=f"SYNTHETIC-{study_id[:8]}",
                study_date="2026-11-13",
                status="PENDING",
                facility_id=facility_a,
                assignee_id=doctor_a.id,
                ovary_side="UNKNOWN",
                contralateral_status="UNKNOWN",
            )
        )
        db.commit()
        db.add(ImageModel(
            id=ma_anh,
            study_id=study_id,
            filename="synthetic.png",
            laterality="L",
            raw_path=str(duong_dan_anh),
            file_hash="synthetic-image-access-hash",
            source_content_sha256="synthetic-image-access-content-hash",
        ))
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    previous_override = app.dependency_overrides.get(lay_db)
    app.dependency_overrides[lay_db] = temporary_db
    token_a = create_access_token({"sub": "synthetic_doctor_a", "uid": "synthetic-doctor-a", "token_version": 1})
    token_b = create_access_token({"sub": "synthetic_doctor_b", "uid": "synthetic-doctor-b", "token_version": 1})
    admin_token = create_access_token({"sub": "synthetic_admin_only", "uid": "synthetic-admin-only", "token_version": 1})
    try:
        with TestClient(app) as client:
            phan_hoi_ca_benh = client.get(f"/api/cases/{study_id}", headers={"Authorization": f"Bearer {token_a}"})
            assert phan_hoi_ca_benh.status_code == 200, phan_hoi_ca_benh.text
            phan_hoi_anh = client.get(
                f"/api/cases/{study_id}/images/{ma_anh}",
                headers={"Authorization": f"Bearer {token_a}"},
            )
            assert phan_hoi_anh.status_code == 200, phan_hoi_anh.text
            assert phan_hoi_anh.content == byte_anh
            denied_response = client.get(f"/api/cases/{study_id}", headers={"Authorization": f"Bearer {token_b}"})
            assert denied_response.status_code == 404, denied_response.text
            phan_hoi_quan_tri_vien = client.get(
                f"/api/cases/{study_id}",
                headers={"Authorization": f"Bearer {admin_token}"},
            )
            assert phan_hoi_quan_tri_vien.status_code == 403, phan_hoi_quan_tri_vien.text
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(lay_db, None)
        else:
            app.dependency_overrides[lay_db] = previous_override
        engine.dispose()

    with Session(engine) as db:
        # The engine is disposed above; SQLite can reconnect to this test-only database.
        events = db.query(AuditLogModel).order_by(AuditLogModel.id).all()
        by_action = {event.action_type: event for event in events}
        assert by_action["CLINICAL_CASE_READ"].entity_id == study_id
        assert "patient_id" not in by_action["CLINICAL_CASE_READ"].details
        assert by_action["CLINICAL_IMAGE_READ"].entity_id == ma_anh
        assert by_action["CLINICAL_CASE_ACCESS_DENIED"].entity_id == study_id
        assert by_action["CLINICAL_CASE_ACCESS_DENIED"].details["outcome"] == "DENIED"
        role_denial = by_action["CLINICAL_API_ACCESS_DENIED"]
        assert role_denial.entity_name == "route"
        assert role_denial.entity_id == "clinical"
        assert role_denial.details["route_template"] == "/api/cases/{study_id}"
        assert study_id not in str(role_denial.details)
