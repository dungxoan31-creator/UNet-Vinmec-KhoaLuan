import os

os.environ.setdefault("APP_JWT_SECRET", "test-secret-at-least-32-chars-long-12345")

import uuid

import cv2
import numpy as np
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import (
    FacilityModel,
    ImageModel,
    PatientModel,
    SessionLocal,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
)
from backend.services.facility_service import kiem_tra_truy_cap_co_so
from backend.services.patient_identity import ma_bam_cccd


def _role_grants(*roles: str):
    return [UserRoleGrantModel(role=role) for role in roles]


class TestFacilityIsolationP0:
    """Test suite for fail-closed facility tenant access control (R1 P0)."""

    def test_same_facility_access_allowed(self):
        """User accessing entity in the same facility is permitted."""
        bac_si = UserModel(
            id="doc-1",
            full_name="Dr. Alpha",
            role="DOCTOR",
            role_grants=_role_grants("DOCTOR"),
            facility_id="FAC-001",
        )
        # Should not raise any exception
        kiem_tra_truy_cap_co_so(bac_si, "FAC-001")

    def test_different_facility_access_forbidden(self):
        """User accessing entity in a different facility raises 403."""
        bac_si = UserModel(
            id="doc-1",
            full_name="Dr. Alpha",
            role="DOCTOR",
            role_grants=_role_grants("DOCTOR"),
            facility_id="FAC-001",
        )
        with pytest.raises(HTTPException) as exc_info:
            kiem_tra_truy_cap_co_so(bac_si, "FAC-002")

        assert exc_info.value.status_code == 403
        assert exc_info.value.detail == "Không có quyền truy cập dữ liệu của cơ sở khác."

    def test_dependency_attribute_does_not_bypass_facility_isolation(self):
        bac_si = UserModel(
            id="doc-proxy",
            full_name="Dr. Proxy",
            role="DOCTOR",
            role_grants=_role_grants("DOCTOR"),
            facility_id="FAC-001",
        )
        bac_si.dependency = object()

        with pytest.raises(HTTPException) as exc_info:
            kiem_tra_truy_cap_co_so(bac_si, "FAC-002")

        assert exc_info.value.status_code == 403
        assert exc_info.value.detail == "Không có quyền truy cập dữ liệu của cơ sở khác."

    def test_user_without_facility_forbidden(self):
        """User without facility assignment (facility_id is None) raises 403."""
        bac_si = UserModel(
            id="doc-unassigned",
            full_name="Dr. Floating",
            role="DOCTOR",
            role_grants=_role_grants("DOCTOR"),
            facility_id=None,
        )
        # Even if entity has facility_id
        with pytest.raises(HTTPException) as exc_info:
            kiem_tra_truy_cap_co_so(bac_si, "FAC-001")

        assert exc_info.value.status_code == 403
        assert exc_info.value.detail == "Tài khoản chưa được gán cơ sở y tế. Vui lòng liên hệ quản trị viên."

        # Even if entity facility_id is also None
        with pytest.raises(HTTPException) as exc_info_null:
            kiem_tra_truy_cap_co_so(bac_si, None)

        assert exc_info_null.value.status_code == 403
        assert exc_info_null.value.detail == "Tài khoản chưa được gán cơ sở y tế. Vui lòng liên hệ quản trị viên."

    def test_entity_without_facility_forbidden(self):
        """Entity without facility (entity_facility_id is None) raises 403 for scoped doctor."""
        bac_si = UserModel(
            id="doc-1",
            full_name="Dr. Alpha",
            role="DOCTOR",
            role_grants=_role_grants("DOCTOR"),
            facility_id="FAC-001",
        )
        with pytest.raises(HTTPException) as exc_info:
            kiem_tra_truy_cap_co_so(bac_si, None)

        assert exc_info.value.status_code == 403
        assert exc_info.value.detail == "Bản ghi không thuộc cơ sở y tế hợp lệ hoặc chưa được định danh cơ sở."

    def test_global_admin_allowed_everywhere(self):
        """Global Admin (role == 'ADMIN' and facility_id is None) can access any facility and unassigned entities."""
        global_admin = UserModel(
            id="admin-1",
            full_name="Super Admin",
            role="ADMIN",
            role_grants=_role_grants("ADMIN", "DOCTOR"),
            facility_id=None,
            is_global_admin=True,
        )
        # Access facility Alpha
        kiem_tra_truy_cap_co_so(global_admin, "FAC-001")
        # Access facility Beta
        kiem_tra_truy_cap_co_so(global_admin, "FAC-002")
        # Access unassigned record (entity_facility_id is None)
        kiem_tra_truy_cap_co_so(global_admin, None)

    def test_facility_scoped_account_restricted_to_own_facility(self):
        """Without the (single, global) ADMIN grant an account with facility FAC-001 is confined to it."""
        quan_tri_vien_co_so = UserModel(
            id="admin-fac1",
            full_name="Facility 1 Account",
            role_grants=_role_grants("DOCTOR"),
            facility_id="FAC-001",
        )
        # Can access own facility
        kiem_tra_truy_cap_co_so(quan_tri_vien_co_so, "FAC-001")

        # Cannot access another facility
        with pytest.raises(HTTPException) as exc_diff:
            kiem_tra_truy_cap_co_so(quan_tri_vien_co_so, "FAC-002")
        assert exc_diff.value.status_code == 403
        assert exc_diff.value.detail == "Không có quyền truy cập dữ liệu của cơ sở khác."

        # Cannot access entity with None facility
        with pytest.raises(HTTPException) as exc_null:
            kiem_tra_truy_cap_co_so(quan_tri_vien_co_so, None)
        assert exc_null.value.status_code == 403
        assert exc_null.value.detail == "Bản ghi không thuộc cơ sở y tế hợp lệ hoặc chưa được định danh cơ sở."


# --- Integration Tests for End-to-End Tenant Isolation (R1 P0) ---


@pytest.fixture
def facility_env(tmp_path):
    test_db = SessionLocal()
    prefix = uuid.uuid4().hex[:6]

    fac_a = FacilityModel(
        id=str(uuid.uuid4()),
        facility_code=f"FA-{prefix}".upper(),
        name=f"Hospital Alpha {prefix}",
        is_active=True,
    )
    fac_b = FacilityModel(
        id=str(uuid.uuid4()),
        facility_code=f"FB-{prefix}".upper(),
        name=f"Hospital Beta {prefix}",
        is_active=True,
    )
    test_db.add_all([fac_a, fac_b])

    doc_a = UserModel(
        id=str(uuid.uuid4()),
        full_name="Dr. Alpha",
        role="DOCTOR",
        role_grants=_role_grants("DOCTOR"),
        facility_id=fac_a.id,
        is_active=True,
    )
    doc_b = UserModel(
        id=str(uuid.uuid4()),
        full_name="Dr. Beta",
        role="DOCTOR",
        role_grants=_role_grants("DOCTOR"),
        facility_id=fac_b.id,
        is_active=True,
    )
    doc_unassigned = UserModel(
        id=str(uuid.uuid4()),
        full_name="Dr. Floating",
        role="DOCTOR",
        role_grants=_role_grants("DOCTOR"),
        facility_id=None,
        is_active=True,
    )
    test_db.add_all([doc_a, doc_b, doc_unassigned])
    admin_grant = test_db.query(UserRoleGrantModel).filter_by(role="ADMIN").first()
    if admin_grant:
        admin_global = test_db.get(UserModel, admin_grant.user_id)
    else:
        admin_global = test_db.query(UserModel).filter_by(role="ADMIN").first()
        if not admin_global:
            admin_global = UserModel(
                id=str(uuid.uuid4()),
                full_name="Global Administrator",
                role="ADMIN",
                facility_id=None,
                is_global_admin=True,
                is_active=True,
            )
            test_db.add(admin_global)
        admin_global.role_grants.append(UserRoleGrantModel(role="ADMIN"))
    admin_global.is_global_admin = True
    admin_global.facility_id = None
    if not any(grant.role == "DOCTOR" for grant in admin_global.role_grants):
        admin_global.role_grants.append(UserRoleGrantModel(role="DOCTOR"))
    test_db.commit()

    prefix_pid = f"{int(prefix, 16) % 10_000_000:07d}"
    for suffix in ("01", "10", "20", "30", "40", "50", "70", "99"):
        code = prefix_pid + suffix
        test_db.add(PatientModel(id=str(uuid.uuid4()), facility_id=fac_a.id, patient_code=code, display_name=code))
    shared_national_id = "001234567890"
    directory_rows = []
    for facility, doctor, suffix in ((fac_a, doc_a, "91"), (fac_b, doc_b, "92")):
        patient = PatientModel(
            id=str(uuid.uuid4()), facility_id=facility.id, patient_code=prefix_pid + suffix,
            display_name="Synthetic record", received_by_id=doctor.id,
            national_id_hmac=ma_bam_cccd(shared_national_id, facility.id),
        )
        test_db.add(patient)
        directory_rows.append(patient)
    test_db.commit()

    token_a = create_access_token({"sub": doc_a.id, "uid": doc_a.id})
    token_b = create_access_token({"sub": doc_b.id, "uid": doc_b.id})
    token_none = create_access_token({"sub": doc_unassigned.id, "uid": doc_unassigned.id})
    token_admin = create_access_token({"sub": admin_global.id, "uid": admin_global.id})

    # Prepare dummy image file
    img_file = tmp_path / f"test_{prefix}.png"
    dummy_img = np.repeat(np.random.default_rng(42).integers(30, 200, (256, 256, 1), dtype=np.uint8), 3, axis=2)
    dummy_img[20:80, 20:80] = 200
    cv2.imwrite(str(img_file), dummy_img)

    client = TestClient(app)
    try:
        yield {
            "client": client,
            "fac_a": fac_a,
            "fac_b": fac_b,
            "doc_a": doc_a,
            "doc_b": doc_b,
            "doc_unassigned": doc_unassigned,
            "admin_global": admin_global,
            "token_a": token_a,
            "token_b": token_b,
            "token_none": token_none,
            "token_admin": token_admin,
            "db": test_db,
            "prefix": prefix,
            "patient_pair": directory_rows,
            "img_path": str(img_file),
        }
    finally:
        test_db.close()


def test_same_local_pid_maps_to_separate_patients_per_facility(facility_env):
    client = facility_env["client"]
    patient_a, patient_b = facility_env["patient_pair"]
    national_id = "001234567890"
    assert patient_a.national_id_hmac == ma_bam_cccd(national_id, patient_a.facility_id)
    assert patient_b.national_id_hmac == ma_bam_cccd(national_id, patient_b.facility_id)
    assert patient_a.national_id_hmac != patient_b.national_id_hmac
    created = []
    for token, patient in zip((facility_env["token_a"], facility_env["token_b"]), (patient_a, patient_b), strict=True):
        phan_hoi = client.post(
            "/api/cases",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": str(uuid.uuid4())},
            json={"patient_directory_id": patient.id, "study_date": "2026-11-04", "active_ovary_side": "LEFT"},
        )
        assert phan_hoi.status_code == 200, phan_hoi.text
        created.append(phan_hoi.json())

    assert created[0]["patient_id"] != created[1]["patient_id"]
    db = facility_env["db"]
    assert db.get(StudyModel, created[0]["study_id"]).patient_id == patient_a.id
    assert db.get(StudyModel, created[1]["study_id"]).patient_id == patient_b.id
    assert patient_a.facility_id == facility_env["fac_a"].id
    assert patient_b.facility_id == facility_env["fac_b"].id


def test_post_case_facility_assignment(facility_env):
    """POST /api/cases automatically assigns facility and blocks unassigned/mismatched users."""
    client = facility_env["client"]
    token_a = facility_env["token_a"]
    token_none = facility_env["token_none"]
    fac_a = facility_env["fac_a"]
    fac_b = facility_env["fac_b"]
    db = facility_env["db"]

    # 1. Doctor A creates a case -> automatically assigned fac_a.id
    resp = client.post(
        "/api/cases",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": str(uuid.uuid4())},
        json={
            "patient_id": f"{int(facility_env['prefix'], 16) % 10_000_000:07d}01",
            "study_date": "2026-10-31",
            "active_ovary_side": "RIGHT",
        },
    )
    assert resp.status_code == 200, resp.text
    study_id = resp.json()["study_id"]

    study = db.get(StudyModel, study_id)
    assert study is not None
    assert study.facility_id == fac_a.id

    # 2. Doctor without facility tries to create a case -> 403 Forbidden
    resp_unassigned = client.post(
        "/api/cases",
        headers={"Authorization": f"Bearer {token_none}", "Idempotency-Key": str(uuid.uuid4())},
        json={
            "patient_id": f"{int(facility_env['prefix'], 16) % 10_000_000:07d}02",
            "study_date": "2026-10-31",
            "active_ovary_side": "LEFT",
        },
    )
    assert resp_unassigned.status_code == 403
    assert "chưa được gán cơ sở" in resp_unassigned.json()["detail"]

    # 3. Doctor A passes a different facility_id -> 403 Forbidden
    resp_mismatch = client.post(
        "/api/cases",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": str(uuid.uuid4())},
        json={
            "patient_id": f"{int(facility_env['prefix'], 16) % 10_000_000:07d}03",
            "study_date": "2026-10-31",
            "active_ovary_side": "BOTH",
            "facility_id": fac_b.id,
        },
    )
    assert resp_mismatch.status_code == 403


def test_get_case_detail_isolation(facility_env):
    """GET /api/cases/{study_id} enforces tenant isolation."""
    client = facility_env["client"]
    token_a = facility_env["token_a"]
    token_b = facility_env["token_b"]
    facility_env["token_admin"]

    # Doctor A creates case
    resp_create = client.post(
        "/api/cases",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": str(uuid.uuid4())},
        json={
            "patient_id": f"{int(facility_env['prefix'], 16) % 10_000_000:07d}10",
            "study_date": "2026-10-31",
            "active_ovary_side": "RIGHT",
        },
    )
    assert resp_create.status_code == 200
    study_id = resp_create.json()["study_id"]

    # Doctor B reads Doctor A's case -> generic 404 to hide case existence
    resp_b = client.get(
        f"/api/cases/{study_id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp_b.status_code == 404
    assert resp_b.json()["detail"] == "Không tìm thấy ca khám."

    # Doctor A reads own case -> 200 OK
    resp_a = client.get(
        f"/api/cases/{study_id}",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert resp_a.status_code == 200
    assert resp_a.json()["study_id"] == study_id


def test_case_search_isolation(facility_env):
    """POST /api/workspace/cases/search and GET /api/cases filter cases by tenant."""
    client = facility_env["client"]
    token_a = facility_env["token_a"]
    token_b = facility_env["token_b"]
    facility_env["token_admin"]

    # Doctor A creates case
    resp_create = client.post(
        "/api/cases",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": str(uuid.uuid4())},
        json={
            "patient_id": f"{int(facility_env['prefix'], 16) % 10_000_000:07d}20",
            "study_date": "2026-10-31",
            "active_ovary_side": "RIGHT",
        },
    )
    assert resp_create.status_code == 200
    study_id = resp_create.json()["study_id"]

    # Doctor B searches workspace cases -> Does NOT see Doctor A's study
    resp_b_search = client.post(
        "/api/workspace/cases/search",
        headers={"Authorization": f"Bearer {token_b}"},
        json={"limit": 50, "offset": 0},
    )
    assert resp_b_search.status_code == 200
    study_ids_b = [item["study_id"] for item in resp_b_search.json().get("items", [])]
    assert study_id not in study_ids_b

    # Doctor B searches via /api/cases/search -> Does NOT see Doctor A's study
    resp_b_cases_search = client.post(
        "/api/cases/search",
        headers={"Authorization": f"Bearer {token_b}"},
        json={"limit": 50, "offset": 0},
    )
    assert resp_b_cases_search.status_code == 200
    study_ids_b_cases = [item["study_id"] for item in resp_b_cases_search.json()]
    assert study_id not in study_ids_b_cases

    # Doctor B lists cases via GET /api/cases -> Does NOT see Doctor A's study
    resp_b_list = client.get(
        "/api/cases",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp_b_list.status_code == 200
    study_ids_b_list = [item["study_id"] for item in resp_b_list.json()]
    assert study_id not in study_ids_b_list

    # Doctor A searches -> Sees own study
    resp_a_search = client.post(
        "/api/workspace/cases/search",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"limit": 50, "offset": 0},
    )
    assert resp_a_search.status_code == 200
    study_ids_a = [item["study_id"] for item in resp_a_search.json().get("items", [])]
    assert study_id in study_ids_a


def test_case_lease_isolation(facility_env):
    """POST /api/workspace/cases/{id}/lease restricts edit lease to the owning facility."""
    client = facility_env["client"]
    token_a = facility_env["token_a"]
    token_b = facility_env["token_b"]

    # Doctor A creates case
    resp_create = client.post(
        "/api/cases",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": str(uuid.uuid4())},
        json={
            "patient_id": f"{int(facility_env['prefix'], 16) % 10_000_000:07d}30",
            "study_date": "2026-10-31",
            "active_ovary_side": "RIGHT",
        },
    )
    assert resp_create.status_code == 200
    study_id = resp_create.json()["study_id"]

    lease_payload = {
        "tab_id": "tab-test-1234567890",
        "page_instance_id": "page-instance-1234567890",
        "lease_token": None,
    }

    # Doctor B attempts to acquire lease -> generic 404 to hide case existence
    resp_b_lease = client.post(
        f"/api/workspace/cases/{study_id}/lease",
        headers={"Authorization": f"Bearer {token_b}"},
        json=lease_payload,
    )
    assert resp_b_lease.status_code == 404
    assert resp_b_lease.json()["detail"] == "Không tìm thấy ca khám."

    # Doctor A acquires lease -> 200 OK
    resp_a_lease = client.post(
        f"/api/workspace/cases/{study_id}/lease",
        headers={"Authorization": f"Bearer {token_a}"},
        json=lease_payload,
    )
    assert resp_a_lease.status_code == 200
    assert resp_a_lease.json()["granted"] is True


def test_case_image_endpoints_isolation(facility_env):
    """Image endpoints prevent cross-facility image retrieval."""
    client = facility_env["client"]
    token_a = facility_env["token_a"]
    token_b = facility_env["token_b"]
    db = facility_env["db"]

    # Doctor A creates case
    resp_create = client.post(
        "/api/cases",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": str(uuid.uuid4())},
        json={
            "patient_id": f"{int(facility_env['prefix'], 16) % 10_000_000:07d}40",
            "study_date": "2026-10-31",
            "active_ovary_side": "LEFT",
        },
    )
    assert resp_create.status_code == 200
    study_id = resp_create.json()["study_id"]

    # Link an image to this study
    ma_anh = f"img-{uuid.uuid4().hex[:8]}"
    img_record = ImageModel(
        id=ma_anh,
        study_id=study_id,
        filename="test.png",
        raw_path=facility_env["img_path"],
        width=100,
        height=100,
        pixel_spacing_mm=0.2,
    )
    db.add(img_record)
    db.commit()

    # Doctor B calls /api/images/{image_id}/source.png -> generic 404
    resp_b_img = client.get(
        f"/api/images/{ma_anh}/source.png",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp_b_img.status_code == 404

    # Doctor B calls /api/cases/{study_id}/images/{image_id} -> generic 404
    resp_b_case_img = client.get(
        f"/api/cases/{study_id}/images/{ma_anh}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp_b_case_img.status_code == 404

    # Doctor A calls /api/images/{image_id}/source.png -> 200 OK
    resp_a_img = client.get(
        f"/api/images/{ma_anh}/source.png",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert resp_a_img.status_code == 200

    # Doctor A calls /api/cases/{study_id}/images/{image_id} -> 200 OK
    resp_a_case_img = client.get(
        f"/api/cases/{study_id}/images/{ma_anh}",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert resp_a_case_img.status_code == 200


def test_viewer_source_and_measurements_isolation(facility_env):
    """Deep isolation tests across viewer-source, measurements, predict, calibrate, and candidate endpoints."""
    client = facility_env["client"]
    token_a = facility_env["token_a"]
    token_b = facility_env["token_b"]
    db = facility_env["db"]

    # Doctor A creates case
    resp_create = client.post(
        "/api/cases",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": str(uuid.uuid4())},
        json={
            "patient_id": f"{int(facility_env['prefix'], 16) % 10_000_000:07d}50",
            "study_date": "2026-10-31",
            "active_ovary_side": "RIGHT",
        },
    )
    assert resp_create.status_code == 200
    study_id = resp_create.json()["study_id"]

    ma_anh = f"img-{uuid.uuid4().hex[:8]}"
    img_record = ImageModel(
        id=ma_anh,
        study_id=study_id,
        filename="test_deep.png",
        raw_path=facility_env["img_path"],
        width=100,
        height=100,
        pixel_spacing_mm=0.2,
    )
    db.add(img_record)
    db.commit()

    # Doctor B requests viewer-source -> 403
    resp_b_vs = client.get(
        f"/api/images/{ma_anh}/viewer-source",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp_b_vs.status_code == 404

    # Doctor B requests measurements -> generic 404
    resp_b_meas = client.post(
        f"/api/images/{ma_anh}/measurements",
        headers={"Authorization": f"Bearer {token_b}"},
        json={"rle_mask": {"shape": [512, 512], "first_val": 0, "counts": [262144]}},
    )
    assert resp_b_meas.status_code == 404

    # Doctor B requests region-assignments -> generic 404
    resp_b_regions = client.get(
        f"/api/cases/{study_id}/images/{ma_anh}/region-assignments",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp_b_regions.status_code == 404

    # Doctor B requests calibration -> generic 404
    resp_b_cal = client.post(
        f"/api/images/{ma_anh}/calibrate",
        headers={"Authorization": f"Bearer {token_b}"},
        json={"pixel_spacing_mm": 0.3},
    )
    assert resp_b_cal.status_code == 404

    # Doctor A requests viewer-source -> 200
    resp_a_vs = client.get(
        f"/api/images/{ma_anh}/viewer-source",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert resp_a_vs.status_code == 200
    assert resp_a_vs.json()["image_id"] == ma_anh


def test_direct_upload_assigns_facility_and_no_fake_pid(facility_env):
    """Direct upload without existing study attaches doctor's facility and never creates fake ANON-UPLOAD PID."""
    client = facility_env["client"]
    token_a = facility_env["token_a"]
    token_b = facility_env["token_b"]
    db = facility_env["db"]

    with open(facility_env["img_path"], "rb") as f:
        img_bytes = f.read()

    # Doctor A uploads directly without study_id or patient_id
    resp_upload = client.post(
        "/api/upload",
        headers={"Authorization": f"Bearer {token_a}"},
        files={"file": ("direct_upload.png", img_bytes, "image/png")},
    )
    assert resp_upload.status_code == 200
    upload_data = resp_upload.json()
    created_study_id = upload_data["study_id"]
    created_image_id = upload_data["image_id"]

    # Verify study in DB
    created_study = db.query(StudyModel).filter(StudyModel.id == created_study_id).first()
    assert created_study is not None
    assert created_study.facility_id == facility_env["fac_a"].id
    # Never create fake ANON-UPLOAD patient ID
    assert created_study.patient_id is None
    assert len(created_study.visit_no) == 6
    assert created_study.visit_no.isdigit()

    # Doctor B cannot access this newly uploaded case
    resp_b_case = client.get(
        f"/api/cases/{created_study_id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp_b_case.status_code == 404

    # Doctor B cannot access the uploaded image
    resp_b_img = client.get(
        f"/api/images/{created_image_id}/viewer-source",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp_b_img.status_code == 404

    # Doctor A can access both
    resp_a_case = client.get(
        f"/api/cases/{created_study_id}",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert resp_a_case.status_code == 200

    resp_a_img = client.get(
        f"/api/images/{created_image_id}/viewer-source",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert resp_a_img.status_code == 200


def test_visit_patient_id_mismatch_rejected(facility_env):
    """Visit cannot link to study with differing non-empty patient_id; inherits study patient_id if omitted."""
    client = facility_env["client"]
    token_a = facility_env["token_a"]

    # Doctor A creates case with patient ID
    pid = f"{int(facility_env['prefix'], 16) % 10_000_000:07d}99"
    resp_case = client.post(
        "/api/cases",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": str(uuid.uuid4())},
        json={
            "patient_id": pid,
            "study_date": "2026-10-31",
            "active_ovary_side": "LEFT",
        },
    )
    assert resp_case.status_code == 200
    study_id = resp_case.json()["study_id"]
    case_pid = resp_case.json()["patient_id"]
    conflicting_patient, _ = facility_env["patient_pair"]

    # Attempt to create visit with conflicting patient ID -> 422
    resp_mismatch = client.post(
        "/api/v1/visits",
        headers={"Authorization": f"Bearer {token_a}"},
        json={
            "study_id": study_id,
            "patient_id": conflicting_patient.patient_code,
        },
    )
    assert resp_mismatch.status_code == 422
    assert "không khớp" in resp_mismatch.json()["detail"]

    # Create visit with matching patient ID -> 201
    resp_match = client.post(
        "/api/v1/visits",
        headers={"Authorization": f"Bearer {token_a}"},
        json={
            "study_id": study_id,
            "patient_id": pid,
        },
    )
    assert resp_match.status_code == 201, f"Failed: {resp_match.json()}"
    assert resp_match.json()["patient_id"] == case_pid

    # Create visit with null patient ID -> 201 and inherits study patient_id
    resp_inherit = client.post(
        "/api/v1/visits",
        headers={"Authorization": f"Bearer {token_a}"},
        json={
            "study_id": study_id,
        },
    )
    assert resp_inherit.status_code == 201
    assert resp_inherit.json()["patient_id"] == case_pid


def test_account_without_role_grants_fails_closed_for_case_workspace_and_visit_reads(facility_env):
    client = facility_env["client"]
    db = facility_env["db"]
    bac_si = facility_env["doc_a"]
    token = facility_env["token_a"]
    headers = {"Authorization": f"Bearer {token}"}

    created = client.post("/api/v1/visits", headers=headers, json={})
    assert created.status_code == 201, created.text
    visit_code = created.json()["visit_code"]

    phan_hoi_ca_benh = client.post(
        "/api/cases",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "patient_id": f"{int(facility_env['prefix'], 16) % 10_000_000:07d}70",
            "study_date": "2026-10-31",
            "active_ovary_side": "RIGHT",
        },
    )
    assert phan_hoi_ca_benh.status_code == 200, phan_hoi_ca_benh.text
    study_id = phan_hoi_ca_benh.json()["study_id"]
    ma_anh = f"img-{uuid.uuid4().hex[:8]}"
    db.add(
        ImageModel(
            id=ma_anh,
            study_id=study_id,
            filename="legacy-role.png",
            raw_path=facility_env["img_path"],
            width=100,
            height=100,
            pixel_spacing_mm=0.2,
        )
    )
    db.commit()

    # The same authenticated account loses its grants (the only stored authority). Its existing
    # token must not keep clinical read access on any route.
    db.query(UserRoleGrantModel).filter_by(user_id=bac_si.id).delete(synchronize_session=False)
    db.commit()

    list_response = client.get("/api/v1/visits", headers=headers)
    detail_response = client.get(f"/api/v1/visits/{visit_code}", headers=headers)
    case_detail_response = client.get(f"/api/cases/{study_id}", headers=headers)
    phan_hoi_anh_ca_benh = client.get(f"/api/cases/{study_id}/images/{ma_anh}", headers=headers)
    phan_hoi_anh_nguon = client.get(f"/api/images/{ma_anh}/source.png", headers=headers)
    cases_list_response = client.get("/api/cases", headers=headers)
    workspace_cases_response = client.get("/api/workspace/cases", headers=headers)
    workspace_search_response = client.post(
        "/api/workspace/cases/search",
        headers=headers,
        json={"limit": 50, "offset": 0},
    )
    dashboard_response = client.get(
        "/api/workspace/dashboard/summary",
        params={"date": "2026-10-31", "queue": "doctor"},
        headers=headers,
    )

    assert list_response.status_code == 403
    assert detail_response.status_code == 403
    assert case_detail_response.status_code == 403
    assert phan_hoi_anh_ca_benh.status_code == 403
    assert phan_hoi_anh_nguon.status_code == 403
    assert cases_list_response.status_code == 403
    assert workspace_cases_response.status_code == 403
    assert workspace_search_response.status_code == 403
    assert dashboard_response.status_code == 403


def test_case_list_hides_cases_assigned_to_another_doctor_and_scopes_dual_admin(facility_env):
    client = facility_env["client"]
    db = facility_env["db"]
    doc_a = facility_env["doc_a"]
    fac_a = facility_env["fac_a"]
    doc_a_other = UserModel(
        id=str(uuid.uuid4()),
        full_name="Dr. Alpha Other",
        role="DOCTOR",
        role_grants=_role_grants("DOCTOR"),
        facility_id=fac_a.id,
        is_active=True,
    )
    db.add(doc_a_other)
    db.flush()
    own_case = StudyModel(
        id=f"assigned-own-{facility_env['prefix']}",
        study_date="2026-11-04",
        facility_id=fac_a.id,
        status="PENDING",
        assignee_id=doc_a.id,
    )
    other_case = StudyModel(
        id=f"assigned-other-{facility_env['prefix']}",
        study_date="2026-11-04",
        facility_id=fac_a.id,
        status="PENDING",
        assignee_id=doc_a_other.id,
    )
    unassigned_case = StudyModel(
        id=f"unassigned-{facility_env['prefix']}",
        study_date="2026-11-04",
        facility_id=fac_a.id,
        status="PENDING",
    )
    global_dual = facility_env["admin_global"]
    global_dual.is_active = True
    global_dual.email_verified = True
    db.add_all([own_case, other_case, unassigned_case])
    db.commit()
    global_dual_token = create_access_token({"sub": global_dual.id, "uid": global_dual.id})

    phan_hoi = client.get(
        "/api/cases",
        headers={"Authorization": f"Bearer {facility_env['token_a']}"},
    )
    assert phan_hoi.status_code == 200, phan_hoi.text
    visible_ids = {item["study_id"] for item in phan_hoi.json()}
    assert own_case.id in visible_ids
    assert unassigned_case.id not in visible_ids
    assert other_case.id not in visible_ids

    dual_admin_response = client.get(
        "/api/cases",
        headers={"Authorization": f"Bearer {global_dual_token}"},
    )
    assert dual_admin_response.status_code == 403

    dual_admin_detail = client.get(
        f"/api/cases/{own_case.id}",
        headers={"Authorization": f"Bearer {global_dual_token}"},
    )
    assert dual_admin_detail.status_code == 404

    dual_visit_list = client.get(
        "/api/v1/visits",
        headers={"Authorization": f"Bearer {global_dual_token}"},
    )
    assert dual_visit_list.status_code == 403

    dual_visit_create = client.post(
        "/api/v1/visits",
        headers={"Authorization": f"Bearer {global_dual_token}"},
        json={},
    )
    assert dual_visit_create.status_code == 403
