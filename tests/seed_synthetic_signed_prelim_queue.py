"""Seed signed visits with synthetic clinical provenance in an isolated E2E database."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import uuid
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.db.database import (
    AuditLogModel,
    FacilityModel,
    ImageModel,
    PatientModel,
    PredictionModel,
    ReviewModel,
    SessionLocal,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
)
with redirect_stdout(sys.stderr):
    from backend.app.routers.cases import _signoff_digest


def main() -> None:
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 51
    if count < 1 or count > 100:
        raise SystemExit("count must be between 1 and 100")
    if len(sys.argv) < 3 or len(sys.argv) > 5:
        raise SystemExit(
            "usage: seed_synthetic_signed_prelim_queue.py COUNT FIXTURE_PNG [FACILITY_ID] [STUDY_CODE_PREFIX]"
        )

    duong_dan_nguon = Path(sys.argv[2]).resolve(strict=True)
    ma_co_so = (
        sys.argv[3]
        if len(sys.argv) > 3 and sys.argv[3]
        else os.environ.get("APP_DOCTOR_FACILITY_ID", "fac-vinmec-times-city")
    )
    fixture_prefix = sys.argv[4] if len(sys.argv) > 4 and sys.argv[4] else "SYNTHETIC-SIGNED"
    byte_nguon = duong_dan_nguon.read_bytes()
    content_hash = hashlib.sha256(byte_nguon).hexdigest()
    upload_path = Path(os.environ["APP_DATA_DIR"]) / "uploads" / "synthetic-signed-queue.png"
    upload_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(duong_dan_nguon, upload_path)
    mask_rle = {"shape": [512, 512], "first_val": 0, "counts": [1000, 200, 260944]}
    created_at = datetime.now(UTC).replace(microsecond=0) - timedelta(seconds=count)
    seeded = []
    with SessionLocal() as db:
        doctor = db.get(UserModel, "e2e-doctor-user")
        if not db.get(FacilityModel, ma_co_so):
            db.add(
                FacilityModel(
                    id=ma_co_so,
                    name=f"Synthetic facility {fixture_prefix}",
                    facility_code=f"SYN-{uuid.uuid4().hex[:12]}",
                    is_active=True,
                )
            )
            db.flush()
        if not doctor or doctor.facility_id != ma_co_so:
            doctor = UserModel(id=str(uuid.uuid4()),
                               full_name="Synthetic clinician", facility_id=ma_co_so, is_active=True)
            db.add(doctor)
            db.flush()
            db.add(UserRoleGrantModel(user_id=doctor.id, role="DOCTOR"))
            db.flush()
        patient = PatientModel(
            id=str(uuid.uuid4()), facility_id=ma_co_so, display_name="Synthetic test patient", is_active=False,
        )
        db.add(patient)
        db.flush()
        for index in range(count):
            study_id = str(uuid.uuid4())
            reviewed_at = created_at + timedelta(seconds=index)
            visit = StudyModel(
                    id=study_id,
                    patient_id=patient.id,
                    is_demo=True,
                    study_date="2026-10-29",
                    status="REVIEWED",
                    ovary_side="LEFT",
                    contralateral_status="NOT_VISUALIZED",
                    facility_id=ma_co_so,
                    assignee_id=doctor.id,
                    review_revision=0,
                    created_at=reviewed_at,
                )
            db.add(visit)
            ma_anh = str(uuid.uuid4())
            ma_du_doan = str(uuid.uuid4())
            review_id = str(uuid.uuid4())
            db.add(
                ImageModel(
                    id=ma_anh,
                    study_id=study_id,
                    filename=f"synthetic-signed-{index + 1:04d}.png",
                    laterality="L",
                    raw_path=str(upload_path),
                    source_content_sha256=content_hash,
                    width=512,
                    height=512,
                )
            )
            db.add(
                PredictionModel(
                    id=ma_du_doan,
                    image_id=ma_anh,
                    model_version="synthetic-fixture",
                    inference_time_ms=0,
                    confidence_score=1.0,
                    iqa_score=1.0,
                    raw_mask_rle=mask_rle,
                    measurements={},
                    provenance_json={"status": "SYNTHETIC", "model_name": "synthetic-fixture"},
                )
            )
            db.add(
                ReviewModel(
                    id=review_id,
                    image_id=ma_anh,
                    prediction_id=ma_du_doan,
                    doctor_user_id=doctor.id,
                    doctor_action="ACCEPTED_RAW",
                    verified_mask_rle=mask_rle,
                    max_diameter_mm=0.0,
                    ortho_diameter_mm=0.0,
                    total_area_cm2=0.0,
                    lesion_type="UNSPECIFIED",
                    clinical_notes="",
                    hitl_feedback={"data_origin": "synthetic_fixture"},
                    created_at=reviewed_at,
                )
            )
            db.flush()
            details = {
                "doctor_id": doctor.id, "doctor_name": doctor.full_name,
                "doctor_title": "Bác sĩ", "status": "SIGNED_PRELIM", "conclusion": "Synthetic result",
                "facility_id": ma_co_so, "patient_id": patient.id,
                "signed_at": reviewed_at.strftime("%d/%m/%Y %H:%M"), "digest_version": 2,
                "review_revision": 1, "image_measurements": [{"image_id": ma_anh, "review_id": review_id, "laterality": "L"}],
            }
            db.add(AuditLogModel(
                entity_name="study", entity_id=study_id, action_type="CLINICAL_CASE_SIGNOFF", actor_id=doctor.id,
                timestamp=reviewed_at, details={**details, "signoff_digest": _signoff_digest(study_id, reviewed_at, details)},
            ))
            db.flush()
            visit.report_status = "SIGNED_PRELIM"
            visit.review_revision = 1
            db.flush()
            seeded.append({"study_id": study_id, "visit_no": db.get(StudyModel, study_id).visit_no, "image_id": ma_anh})
        db.commit()

    print(json.dumps(seeded, separators=(",", ":")))


if __name__ == "__main__":
    main()
