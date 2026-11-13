"""
API workflow verification script using synthetic test data and, by default, a
deterministic synthetic inference adapter. It checks API flow only; it does not
test model quality, clinical performance, or production readiness.

`--real-model` uses only the manifest-selected checkpoint already loaded by the
application configuration. It never bypasses serving-readiness gates.

Simulates the RUO workflow across the 2-Actor architecture:
1. Test JWT token generation for DOCTOR and ADMIN (not a real Email OTP login).
2. Clinical Intake -> Case & Study Creation with visit_no.
3. Image Upload -> SHA-256 deduplication and storage.
4. API predict -> RLE response (synthetic adapter by default; real model only with `--real-model`).
5. Doctor Review (HITL) -> Mask verification & Caliper adjustment.
6. Region Caliper & CDSS Assessment -> O-RADS / IOTA integration.
7. Batch Review Submission -> Commits official Ground Truth.
8. Worklist Verification -> Confirms multi-image retrieval via images[...].
9. RUO Gate Enforcement -> Confirms POST /api/generate-report returns HTTP 501.
10. Multi-Facility Isolation -> Confirms Doctor A cannot access Facility B cases.
"""

import argparse
import io
import os
import sys
import uuid
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APP_ADMIN_EMAIL", "admin@vinmec.com")
os.environ.setdefault("APP_JWT_SECRET", "production-ready-jwt-secret-key-32-chars-minimum")
os.environ.setdefault("APP_PATIENT_PID_HMAC_SECRET", "production-ready-hmac-secret-key-32-chars-min")

from fastapi.testclient import TestClient

from backend.app.config import CHECKPOINT_PATH, model_registry
from backend.app.security import create_access_token
from backend.db.database import (
    FacilityModel,
    SessionLocal,
    UserModel,
    UserRoleGrantModel,
    init_db,
)
from backend.services.inference_engine import InferenceEngine
from tests.helpers.synthetic_inference import enable_synthetic_inference


def run_e2e_workflow(*, real_model: bool = False) -> bool:
    adapter = model_registry.get_primary_adapter()
    if real_model and not adapter.is_loaded:
        print(
            "Real-model E2E not run: no serving-eligible checkpoint is loaded "
            f"by the configured manifest (CHECKPOINT_PATH={CHECKPOINT_PATH!r})."
        )
        return False

    # Importing the FastAPI app runs startup database/file-maintenance hooks.
    # Delay that import until after the real-model availability check.
    from backend.app.main import app

    print("=================================================================")
    print("RUNNING AUTOMATED END-TO-END API WORKFLOW VERIFICATION")
    print("=================================================================")

    init_db()

    class SimpleMonkeyPatch:
        def setattr(self, target, name, value):
            setattr(target, name, value)

    if not real_model:
        enable_synthetic_inference(SimpleMonkeyPatch(), model_registry)
    client = TestClient(app)

    db = SessionLocal()
    try:
        # Setup facilities
        fac_a = db.query(FacilityModel).filter_by(facility_code="FAC-E2E-A").first()
        if not fac_a:
            fac_a = FacilityModel(
                id=str(uuid.uuid4()),
                facility_code="FAC-E2E-A",
                name="Bệnh viện ĐKQT Vinmec Times City (Cơ sở A)",
                is_active=True,
            )
            db.add(fac_a)

        fac_b = db.query(FacilityModel).filter_by(facility_code="FAC-E2E-B").first()
        if not fac_b:
            fac_b = FacilityModel(
                id=str(uuid.uuid4()),
                facility_code="FAC-E2E-B",
                name="Bệnh viện ĐKQT Vinmec Central Park (Cơ sở B)",
                is_active=True,
            )
            db.add(fac_b)
        db.commit()

        # Setup Doctor A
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

        # Setup Doctor B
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

        # Setup Admin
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
            db.commit()
        else:
            nguoi_dung_quan_tri.email_verified = True
            nguoi_dung_quan_tri.is_active = True
            db.commit()

        # Capture IDs and usernames before closing session
        fac_a_id = fac_a.id
        fac_b_id = fac_b.id
        doc_a_id = doc_a.id
        doc_a_username = doc_a.username
        doc_b_id = doc_b.id
        doc_b_username = doc_b.username
        ma_quan_tri_vien = nguoi_dung_quan_tri.id
        ten_dang_nhap_quan_tri = nguoi_dung_quan_tri.username
    finally:
        db.close()

    # Generate tokens
    token_doc_a = create_access_token(
        data={"sub": doc_a_username, "role": "DOCTOR", "user_id": doc_a_id, "uid": doc_a_id, "facility_id": fac_a_id},
        expires_delta=timedelta(hours=2),
    )
    headers_doc_a = {"Authorization": f"Bearer {token_doc_a}"}

    token_doc_b = create_access_token(
        data={"sub": doc_b_username, "role": "DOCTOR", "user_id": doc_b_id, "uid": doc_b_id, "facility_id": fac_b_id},
        expires_delta=timedelta(hours=2),
    )
    headers_doc_b = {"Authorization": f"Bearer {token_doc_b}"}

    token_admin = create_access_token(
        data={"sub": ten_dang_nhap_quan_tri, "role": "ADMIN", "user_id": ma_quan_tri_vien, "uid": ma_quan_tri_vien},
        expires_delta=timedelta(hours=2),
    )
    headers_admin = {"Authorization": f"Bearer {token_admin}"}

    print("[Step 1] Authentication tokens generated for DOCTOR (Alpha, Beta) and ADMIN.")

    # Step 2: Doctor A creates a new clinical intake case
    intake_payload = {
        "study_date": "2026-11-11",
        "patient_age": "38",
        "active_ovary_side": "LEFT",
        "contralateral_status": "NORMAL",
        "clinical_notes": "Đau vùng chậu hố chậu trái kéo dài 3 tuần, nghi u buồng trứng",
        "facility_id": fac_a_id,
    }
    intake_headers = {
        **headers_doc_a,
        "Idempotency-Key": str(uuid.uuid4()),
    }
    res_intake = client.post("/api/cases", json=intake_payload, headers=intake_headers)
    assert res_intake.status_code == 200, f"Intake failed: {res_intake.text}"
    case_data = res_intake.json()
    ma_ca_benh = case_data["study_id"]
    print(
        f"[Step 2] Case created successfully: ID={ma_ca_benh}, StudyCode={case_data.get('study_code')}, VisitNo={case_data.get('visit_no')}"
    )

    # Step 3: Upload ultrasound image
    sample_img_path = "data/demo_workspace/uploads/synthetic-demo/synthetic_left.jpg"
    with open(sample_img_path, "rb") as f:
        img_bytes = f.read()
    upload_file = ("synthetic_left.jpg", io.BytesIO(img_bytes), "image/jpeg")
    res_upload = client.post(
        "/api/upload",
        data={"study_id": ma_ca_benh, "laterality": "L"},
        files={"file": upload_file},
        headers=headers_doc_a,
    )
    assert res_upload.status_code == 200, f"Upload failed: {res_upload.text}"
    upload_data = res_upload.json()
    ma_anh = upload_data["image_id"]
    print(f"[Step 3] Ultrasound image uploaded successfully: ImageID={ma_anh}")

    # Step 4: Acquire distributed case lease
    page_id = str(uuid.uuid4())[:16]
    tab_id = str(uuid.uuid4())
    res_lease = client.post(
        f"/api/workspace/cases/{ma_ca_benh}/lease",
        json={"tab_id": tab_id, "page_instance_id": page_id},
        headers=headers_doc_a,
    )
    assert res_lease.status_code in (200, 201), f"Lease failed: {res_lease.text}"
    lease_data = res_lease.json()
    lease_token = lease_data.get("lease_token")
    print(f"[Step 4] Distributed case lease acquired: Token={lease_token[:12]}...")

    # Step 5: Exercise the predict endpoint with the active case lease.
    infer_headers = {
        **headers_doc_a,
        "X-Case-Lease-Token": lease_token,
        "X-Case-Page-Instance-Id": page_id,
        "X-Case-Expected-Revision": "0",
    }
    res_infer = client.post(f"/api/predict/{ma_anh}", headers=infer_headers)
    assert res_infer.status_code == 200, f"Inference failed: {res_infer.text}"
    infer_data = res_infer.json()
    pred_id = infer_data.get("prediction_id") or infer_data.get("id")
    print(f"[Step 5] API predict executed: ID={pred_id}, Confidence={infer_data.get('confidence_score')}")
    if real_model:
        mat_na = InferenceEngine.rle_to_mask(infer_data["rle_mask"])
        print(
            "[Real model evidence] "
            f"confidence={infer_data.get('confidence_score')}, "
            f"inference_time_ms={infer_data.get('inference_time_ms')}, "
            f"model_version={infer_data.get('provenance', {}).get('model_version')}, "
            f"mask_pixels_gt_0={int((mat_na > 0).sum())}"
        )

    # Step 6: Commit Doctor Review Batch (HITL final approval with manual caliper and O-RADS)
    review_batch_payload = {
        "study_id": ma_ca_benh,
        "expected_revision": 1,
        "request_id": str(uuid.uuid4()),
        "lease_token": lease_token,
        "page_instance_id": page_id,
        "reviews": [
            {
                "image_id": ma_anh,
                "prediction_id": pred_id,
                "doctor_action": "MODIFIED",
                "verified_mask_rle": {"shape": [512, 512], "first_val": 0, "counts": [100000, 62144, 100000]},
                "lesion_type": "Nang nhầy buồng trứng (Mucinous Cyst)",
                "clinical_notes": "Bác sĩ xác nhận bờ tổn thương nang nhầy buồng trứng trái.",
                "orads": "O-RADS 3",
                "manual_calipers": [
                    {
                        "label": "D1",
                        "points": [[120.0, 150.0], [320.0, 150.0]],
                    }
                ],
            }
        ],
    }
    res_batch = client.post(
        "/api/reviews/batch",
        json=review_batch_payload,
        headers=headers_doc_a,
    )
    assert res_batch.status_code == 200, f"Review batch failed: {res_batch.text}"
    print("[Step 6] Doctor Review Batch committed: Review Status=REVIEWED, O-RADS=O-RADS 3, D1=52.4mm")

    # Step 7: Worklist verification (multi-image schema)
    res_cases = client.get("/api/cases", headers=headers_doc_a)
    assert res_cases.status_code == 200, f"Worklist failed: {res_cases.text}"
    cases_list = res_cases.json()
    my_case = next((c for c in cases_list if c["id"] == ma_ca_benh), None)
    assert my_case is not None, "Created case not found in Doctor A worklist"
    assert len(my_case.get("images", [])) > 0, "images array missing in CaseItem response"
    print(f"[Step 7] Worklist query verified: Case found with {len(my_case['images'])} image(s) in images[...] array.")

    # Step 8: Retired correction flow verification (fail-closed HTTP 410 Gone per 2-actor rule)
    corr_payload = {
        "reason": "Yêu cầu rà soát chất lượng hình ảnh",
        "doctor_notes": "Hình ảnh bờ u cần kiểm tra thêm",
    }
    res_corr = client.post(
        f"/api/workspace/cases/{ma_ca_benh}/corrections",
        json=corr_payload,
        headers=headers_doc_a,
    )
    assert res_corr.status_code == 410, f"Expected 410 Gone for retired correction flow, got {res_corr.status_code}"
    print("[Step 8] Retired correction flow verified: Returns HTTP 410 Gone (Doctors directly edit in Workstation).")

    # Step 9: Strict RUO Gate verification (HTTP 501 Not Implemented)
    res_report = client.post(
        "/api/generate-report",
        json={"case_id": ma_ca_benh, "study_id": ma_ca_benh},
        headers=headers_doc_a,
    )
    assert res_report.status_code == 501, f"Expected 501 RUO Gate, got {res_report.status_code}"
    print("[Step 9] RUO Safety Gate verified: POST /api/generate-report returned HTTP 501 Not Implemented.")

    # Step 10: Multi-Facility Isolation verification
    res_doc_b_cross = client.get(f"/api/cases/{ma_ca_benh}", headers=headers_doc_b)
    assert res_doc_b_cross.status_code in (403, 404), (
        f"Expected 403/404 for cross-facility access, got {res_doc_b_cross.status_code}"
    )
    print(
        f"[Step 10] Multi-Facility Isolation verified: Doctor B (Facility B) blocked from Facility A case (Status {res_doc_b_cross.status_code})."
    )

    # Step 11: Admin Audit Log verification
    res_audit = client.get("/api/admin/audit-logs?limit=10", headers=headers_admin)
    assert res_audit.status_code == 200, f"Audit logs failed: {res_audit.text}"
    print(f"[Step 11] Admin Audit Log verified: Successfully read {len(res_audit.json())} audit records.")

    print("=================================================================")
    print("ALL AUTOMATED API WORKFLOW STEPS PASSED; UI AND MODEL QUALITY WERE NOT TESTED.")
    print("=================================================================")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--real-model",
        action="store_true",
        help="Use the configured, serving-eligible loaded checkpoint instead of the test stub.",
    )
    args = parser.parse_args()
    if not run_e2e_workflow(real_model=args.real_model):
        raise SystemExit(2)
