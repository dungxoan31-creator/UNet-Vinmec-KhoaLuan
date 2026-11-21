"""
E2E pytest wrapper cho scripts/test_e2e_workflow.py.

Kiểm tra luồng API bằng synthetic inference stub; KHÔNG kiểm tra chất lượng
mô hình, hiệu năng lâm sàng hoặc độ chính xác của kết quả AI.

Kịch bản bao gồm 11 bước:
1. Xác thực Token cho DOCTOR A, DOCTOR B, ADMIN.
2. DOCTOR A tạo ca khám mới (Clinical Intake).
3. DOCTOR A tải lên ảnh siêu âm.
4. API predict bằng deterministic synthetic adapter (không chạy mô hình).
5. DOCTOR A xác nhận batch review (HITL).
6. Worklist kiểm tra mảng images[...].
7. Retired correction flow → HTTP 410 Gone (2-actor rule).
8. RUO Gate → POST /api/generate-report = HTTP 501.
9. Multi-facility isolation: Doctor B không truy cập được ca của Doctor A.
10. Admin đọc audit logs thành công.
11. (UI-only steps không tự động hóa được ở đây — ghi chú chờ kiểm thử thủ công.)

NOTE: Sử dụng synthetic inference adapter, không cần model checkpoint thực tế.
      Các bước UI thực (cọ/tẩy canvas, caliper pixel) chưa tự động hóa qua API;
      xem docs/E2E_CHECKLIST.md → cột "Đã tự động hóa ở API?"
"""

import io
import os
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import pytest

# Ensure project root in path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

os.environ.setdefault("APP_ADMIN_EMAIL", "admin@vinmec.com")
os.environ.setdefault("APP_JWT_SECRET", "production-ready-jwt-secret-key-32-chars-minimum")
os.environ.setdefault("APP_PATIENT_PID_HMAC_SECRET", "production-ready-hmac-secret-key-32-chars-min")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app.config import model_registry  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.security import create_access_token  # noqa: E402
from backend.db.database import (  # noqa: E402
    FacilityModel,
    SessionLocal,
    UserModel,
    UserRoleGrantModel,
    init_db,
)
from tests.helpers.synthetic_inference import bat_suy_luan_tong_hop  # noqa: E402


@pytest.fixture(scope="module")
def e2e_client(tmp_path_factory):
    """Khởi tạo client TestClient với synthetic inference và DB in-memory."""
    init_db()

    class _SimpleMonkeyPatch:
        def setattr(self, target, name, value):
            setattr(target, name, value)

    bat_suy_luan_tong_hop(_SimpleMonkeyPatch(), model_registry)
    return TestClient(app)


@pytest.fixture(scope="module")
def e2e_actors(e2e_client):
    """Tạo facility A/B, Doctor A/B, Admin; trả về headers và IDs."""
    db = SessionLocal()
    try:
        # Facility A
        fac_a = db.query(FacilityModel).filter_by(facility_code="FAC-E2E-A").first()
        if not fac_a:
            fac_a = FacilityModel(
                id=str(uuid.uuid4()),
                facility_code="FAC-E2E-A",
                name="Bệnh viện Đa khoa Quốc tế Vinmec Times City (Cơ sở A)",
                is_active=True,
            )
            db.add(fac_a)

        # Facility B
        fac_b = db.query(FacilityModel).filter_by(facility_code="FAC-E2E-B").first()
        if not fac_b:
            fac_b = FacilityModel(
                id=str(uuid.uuid4()),
                facility_code="FAC-E2E-B",
                name="Bệnh viện Đa khoa Quốc tế Vinmec Central Park (Cơ sở B)",
                is_active=True,
            )
            db.add(fac_b)
        db.commit()

        # Doctor A
        doc_a = db.query(UserModel).filter_by(username="dr_e2e_alpha").first()
        if not doc_a:
            doc_a = UserModel(
                id=str(uuid.uuid4()),
                username="dr_e2e_alpha",
                email="doctor.alpha@vinmec.com",
                email_verified=True,
                full_name="BS. Nguyễn Văn An",
                role="DOCTOR",
                facility_id=fac_a.id,
                is_active=True,
            )
            db.add(doc_a)
            db.flush()
            db.add(UserRoleGrantModel(user_id=doc_a.id, role="DOCTOR"))
        db.commit()

        # Doctor B
        doc_b = db.query(UserModel).filter_by(username="dr_e2e_beta").first()
        if not doc_b:
            doc_b = UserModel(
                id=str(uuid.uuid4()),
                username="dr_e2e_beta",
                email="doctor.beta@vinmec.com",
                email_verified=True,
                full_name="BS. Trần Thị Bình",
                role="DOCTOR",
                facility_id=fac_b.id,
                is_active=True,
            )
            db.add(doc_b)
            db.flush()
            db.add(UserRoleGrantModel(user_id=doc_b.id, role="DOCTOR"))
        db.commit()

        # Admin
        nguoi_dung_quan_tri = db.query(UserModel).filter_by(is_global_admin=True).first()
        if not nguoi_dung_quan_tri:
            nguoi_dung_quan_tri = UserModel(
                id=str(uuid.uuid4()),
                username="admin_e2e",
                email="admin@vinmec.com",
                email_verified=True,
                full_name="Quản trị viên Hệ thống",
                role="ADMIN",
                is_global_admin=True,
                is_active=True,
            )
            db.add(nguoi_dung_quan_tri)
            db.flush()
            db.add(UserRoleGrantModel(user_id=nguoi_dung_quan_tri.id, role="ADMIN"))
        else:
            nguoi_dung_quan_tri.email_verified = True
            nguoi_dung_quan_tri.is_active = True
        db.commit()

        actors = {
            "fac_a_id": fac_a.id,
            "fac_b_id": fac_b.id,
            "doc_a_id": doc_a.id,
            "doc_a_username": doc_a.username,
            "doc_b_id": doc_b.id,
            "doc_b_username": doc_b.username,
            "admin_id": nguoi_dung_quan_tri.id,
            "admin_username": nguoi_dung_quan_tri.username,
        }
    finally:
        db.close()

    # Build tokens
    actors["headers_doc_a"] = {
        "Authorization": "Bearer "
        + create_access_token(
            data={
                "sub": actors["doc_a_username"],
                "role": "DOCTOR",
                "user_id": actors["doc_a_id"],
                "uid": actors["doc_a_id"],
                "facility_id": actors["fac_a_id"],
            },
            expires_delta=timedelta(hours=2),
        )
    }
    actors["headers_doc_b"] = {
        "Authorization": "Bearer "
        + create_access_token(
            data={
                "sub": actors["doc_b_username"],
                "role": "DOCTOR",
                "user_id": actors["doc_b_id"],
                "uid": actors["doc_b_id"],
                "facility_id": actors["fac_b_id"],
            },
            expires_delta=timedelta(hours=2),
        )
    }
    actors["headers_admin"] = {
        "Authorization": "Bearer "
        + create_access_token(
            data={
                "sub": actors["admin_username"],
                "role": "ADMIN",
                "user_id": actors["admin_id"],
                "uid": actors["admin_id"],
            },
            expires_delta=timedelta(hours=2),
        )
    }
    return actors


@pytest.fixture(scope="module")
def e2e_case(e2e_client, e2e_actors):
    """Tạo ca khám (Step 2) và trả về study_id + lease_token."""
    headers = e2e_actors["headers_doc_a"]
    intake_payload = {
        "study_date": "2026-11-11",
        "patient_age": "38",
        "active_ovary_side": "LEFT",
        "contralateral_status": "NORMAL",
        "clinical_notes": "Nghiên cứu quy trình API E2E; dữ liệu ca và ảnh đều tổng hợp.",
    }
    res = e2e_client.post(
        "/api/cases",
        json=intake_payload,
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert res.status_code == 200, f"Intake failed: {res.text}"
    data = res.json()
    ma_ca_benh = data.get("id") or data.get("study_id")
    assert ma_ca_benh, f"No case id in response: {data}"
    return {"case_id": ma_ca_benh}


@pytest.fixture(scope="module")
def e2e_lease(e2e_client, e2e_actors, e2e_case):
    """Mở lease cho ca khám."""
    headers = e2e_actors["headers_doc_a"]
    ma_ca_benh = e2e_case["case_id"]
    page_id = str(uuid.uuid4())
    tab_id = str(uuid.uuid4())
    res = e2e_client.post(
        f"/api/workspace/cases/{ma_ca_benh}/lease",
        json={"tab_id": tab_id, "page_instance_id": page_id},
        headers=headers,
    )
    assert res.status_code == 200, f"Lease failed: {res.text}"
    data = res.json()
    return {
        "lease_token": data.get("lease_token") or data.get("token"),
        "page_id": page_id,
        "tab_id": tab_id,
    }


@pytest.fixture(scope="module")
def e2e_image(e2e_client, e2e_actors, e2e_case):
    """Upload ảnh (Step 3) và trả về image_id."""
    headers = e2e_actors["headers_doc_a"]
    ma_ca_benh = e2e_case["case_id"]
    sample_path = Path(__file__).resolve().parents[2] / "data/demo_workspace/uploads/synthetic-demo/synthetic_left.jpg"
    if sample_path.exists():
        img_bytes = sample_path.read_bytes()
    else:
        import cv2
        import numpy as np

        anh = np.full((480, 640), 90, dtype=np.uint8)
        anh[60:360, 100:500] = 140
        _, buf = cv2.imencode(".jpg", anh)
        img_bytes = buf.tobytes()
    res = e2e_client.post(
        "/api/upload",
        data={"study_id": ma_ca_benh, "laterality": "L"},
        files={"file": ("synthetic_left.jpg", io.BytesIO(img_bytes), "image/jpeg")},
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert res.status_code in (200, 201), f"Upload failed: {res.text}"
    data = res.json()
    ma_anh = data.get("id") or data.get("image_id")
    assert ma_anh, f"No image_id in response: {data}"
    return {"image_id": ma_anh}


@pytest.mark.e2e
class TestE2EWorkflow:
    """
    Kiểm tra 11 bước của luồng API tổng hợp; không phải kiểm thử mô hình hay UI.
    Các bước UI-only (canvas, caliper pixel) chưa tự động hóa; xem docs/E2E_CHECKLIST.md.
    """

    def test_step1_auth_tokens_generated(self, e2e_actors):
        """Step 1: Token DOCTOR A/B và ADMIN được tạo thành công."""
        assert "Authorization" in e2e_actors["headers_doc_a"]
        assert "Authorization" in e2e_actors["headers_doc_b"]
        assert "Authorization" in e2e_actors["headers_admin"]

    def test_step2_clinical_intake(self, e2e_case):
        """Step 2: Doctor A tạo ca khám, nhận study_id hợp lệ."""
        assert e2e_case["case_id"]

    def test_step3_image_upload(self, e2e_image):
        """Step 3: Tải lên ảnh siêu âm thành công, nhận image_id."""
        assert e2e_image["image_id"]

    def test_step4_ai_inference(self, e2e_client, e2e_actors, e2e_image, e2e_lease):
        """Step 4: API predict với synthetic adapter trả mask RLE; không chạy U-Net++."""
        headers = e2e_actors["headers_doc_a"]
        ma_anh = e2e_image["image_id"]
        lease_token = e2e_lease["lease_token"]
        page_id = e2e_lease["page_id"]
        headers = {
            **headers,
            "X-Case-Lease-Token": lease_token,
            "X-Case-Page-Instance-Id": page_id,
            "X-Case-Expected-Revision": "0",
        }
        quality = e2e_client.post("/api/validate-image", params={"image_id": ma_anh}, headers=headers)
        assert quality.status_code == 200, quality.text
        assert quality.json()["is_acceptable"], quality.text
        if quality.json()["warning_override_required"]:
            override = e2e_client.post(
                f"/api/images/{ma_anh}/iqa-override",
                headers=headers,
                json={"reason": "Synthetic test frame reviewed for the inference integration check."},
            )
            assert override.status_code == 200, override.text
            headers["X-Case-Expected-Revision"] = str(override.json()["review_revision"])
        res = e2e_client.post(f"/api/predict/{ma_anh}", headers=headers)
        assert res.status_code in (200, 202), f"Inference failed: {res.text}"
        data = res.json()
        pred_id = data.get("prediction_id") or data.get("id") or (data.get("predictions") or [{}])[0].get("id")
        assert pred_id, f"Inference response omitted prediction id: {data}"
        e2e_image["pred_id"] = pred_id
        e2e_image["review_revision"] = data["review_revision"]

    def test_step5_batch_review(self, e2e_client, e2e_actors, e2e_case, e2e_image, e2e_lease):
        """Step 5: Doctor A lưu batch review với mask RLE, O-RADS, caliper."""
        headers = e2e_actors["headers_doc_a"]
        ma_ca_benh = e2e_case["case_id"]
        ma_anh = e2e_image["image_id"]
        pred_id = e2e_image.get("pred_id")
        lease_token = e2e_lease["lease_token"]
        page_id = e2e_lease["page_id"]

        review_payload = {
            "study_id": ma_ca_benh,
            "expected_revision": e2e_image["review_revision"],
            "request_id": str(uuid.uuid4()),
            "lease_token": lease_token,
            "page_instance_id": page_id,
            "reviews": [
                {
                    "image_id": ma_anh,
                    "prediction_id": pred_id,
                    "doctor_action": "MODIFIED",
                    "verified_mask_rle": {
                        "shape": [512, 512],
                        "first_val": 0,
                        "counts": [100000, 62144, 100000],
                    },
                    "lesion_type": "Nang nhầy buồng trứng (Mucinous Cyst)",
                    "clinical_notes": "Bác sĩ xác nhận bờ tổn thương nang nhầy buồng trứng trái.",
                    "orads": "O-RADS 3",
                    "manual_calipers": [{"label": "D1", "points": [[120.0, 150.0], [320.0, 150.0]]}],
                }
            ],
        }
        res = e2e_client.post("/api/reviews/batch", json=review_payload, headers=headers)
        assert res.status_code == 200, f"Review batch failed: {res.text}"

    def test_step6_worklist_images_array(self, e2e_client, e2e_actors, e2e_case):
        """Step 6: Worklist trả về mảng images[...] cho ca vừa tạo."""
        headers = e2e_actors["headers_doc_a"]
        ma_ca_benh = e2e_case["case_id"]
        res = e2e_client.get("/api/cases", headers=headers)
        assert res.status_code == 200, f"Worklist failed: {res.text}"
        danh_sach_ca_benh = res.json()
        my_case = next((c for c in danh_sach_ca_benh if c["id"] == ma_ca_benh), None)
        assert my_case is not None, "Ca vừa tạo không xuất hiện trong Worklist của Doctor A"
        assert len(my_case.get("images", [])) > 0, "Mảng images[] rỗng trong CaseItem response"

    def test_step7_retired_correction_flow_410(self, e2e_client, e2e_actors, e2e_case):
        """Step 7: Retired correction flow → HTTP 410 Gone (2-actor rule)."""
        headers = e2e_actors["headers_doc_a"]
        ma_ca_benh = e2e_case["case_id"]
        res = e2e_client.post(
            f"/api/workspace/cases/{ma_ca_benh}/corrections",
            json={"reason": "test"},
            headers=headers,
        )
        assert res.status_code == 410, f"Expected 410 Gone cho retired correction flow, nhận {res.status_code}"

    def test_step8_ruo_gate_501(self, e2e_client, e2e_actors, e2e_case):
        """Step 8: RUO Gate → POST /api/generate-report = HTTP 501 Not Implemented."""
        headers = e2e_actors["headers_doc_a"]
        ma_ca_benh = e2e_case["case_id"]
        res = e2e_client.post(
            "/api/generate-report",
            json={"case_id": ma_ca_benh, "study_id": ma_ca_benh},
            headers=headers,
        )
        assert res.status_code == 501, f"RUO Gate sai: kỳ vọng 501, nhận {res.status_code}"

    def test_step9_multifacility_isolation(self, e2e_client, e2e_actors, e2e_case):
        """Step 9: Doctor B (Facility B) không được xem ca của Doctor A (Facility A)."""
        headers_b = e2e_actors["headers_doc_b"]
        ma_ca_benh = e2e_case["case_id"]
        res = e2e_client.get(f"/api/cases/{ma_ca_benh}", headers=headers_b)
        assert res.status_code in (403, 404), (
            f"Multi-facility isolation sai: Doctor B được xem ca của Facility A (status {res.status_code})"
        )

    def test_step10_admin_audit_logs(self, e2e_client, e2e_actors):
        """Step 10: Admin đọc audit logs thành công."""
        headers = e2e_actors["headers_admin"]
        res = e2e_client.get("/api/admin/audit-logs?limit=10", headers=headers)
        assert res.status_code == 200, f"Audit logs failed: {res.text}"
        logs = res.json()
        assert isinstance(logs, list), "Audit logs không phải list"

    def test_step11_ui_only_note(self):
        """
        Step 11: Các bước UI-only chưa tự động hóa qua API pytest.

        Các bước sau yêu cầu kiểm thử thủ công theo docs/E2E_CHECKLIST.md:
        - Bước 5: Hiệu chỉnh mask cọ/tẩy trên HTML5 Canvas
        - Bước 6: Đo caliper D1/D2 bằng pixel trên UI

        Đánh dấu: "Chưa kiểm UI" trong E2E_CHECKLIST.md
        """
        # Đây là test ghi nhận, không thể fail.
        # Nếu cần automation UI, dùng tests/e2e/test_comprehensive_workstation.js (Playwright).
        pytest.skip(
            "UI-only steps (canvas brush/eraser, pixel caliper) chưa tự động hóa qua pytest API. "
            "Xem docs/E2E_CHECKLIST.md → cột 'Đã tự động hóa ở API?'"
        )
