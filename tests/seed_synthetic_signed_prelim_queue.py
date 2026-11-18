"""Seed patientless synthetic signed studies in an isolated E2E database."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.db.database import (
    FacilityModel,
    ImageModel,
    PredictionModel,
    ReviewModel,
    SessionLocal,
    StudyModel,
)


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
        for index in range(count):
            study_id = str(uuid.uuid4())
            db.add(
                StudyModel(
                    id=study_id,
                    patient_id=None,
                    is_demo=True,
                    study_date="2026-10-29",
                    status="SIGNED_PRELIM",
                    ovary_side="LEFT",
                    contralateral_status="NOT_VISUALIZED",
                    facility_id=ma_co_so,
                    review_revision=1,
                    created_at=created_at + timedelta(seconds=index),
                )
            )
            ma_anh = str(uuid.uuid4())
            ma_du_doan = str(uuid.uuid4())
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
                    id=str(uuid.uuid4()),
                    image_id=ma_anh,
                    prediction_id=ma_du_doan,
                    doctor_id="synthetic-doctor",
                    doctor_action="ACCEPTED_RAW",
                    verified_mask_rle=mask_rle,
                    max_diameter_mm=0.0,
                    ortho_diameter_mm=0.0,
                    total_area_cm2=0.0,
                    lesion_type="UNSPECIFIED",
                    clinical_notes="",
                    hitl_feedback={"data_origin": "synthetic_fixture"},
                    is_official_ground_truth=False,
                    created_at=created_at + timedelta(seconds=index),
                )
            )
            db.flush()
            seeded.append({"study_id": study_id, "visit_no": db.get(StudyModel, study_id).visit_no, "image_id": ma_anh})
        db.commit()

    print(json.dumps(seeded, separators=(",", ":")))


if __name__ == "__main__":
    main()
