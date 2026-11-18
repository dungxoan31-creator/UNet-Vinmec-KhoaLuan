import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

# Ensure project root in sys.path
GOC_DU_AN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC_DU_AN))
os.chdir(GOC_DU_AN)

# Set demo workspace database
demo_data = os.path.join(str(GOC_DU_AN), "data", "demo_workspace")
os.environ["APP_DATA_DIR"] = demo_data
os.environ["APP_DB_PATH"] = os.path.join(demo_data, "ovarian_ai.db")

from backend.app.config import model_registry, preprocessor
from backend.core.image_utils import cv2_imread_unicode
from backend.db.database import ImageModel, PredictionModel, SessionLocal
from backend.services.image_classifier import image_classifier


def repredict_all_images():
    db = SessionLocal()
    try:
        images = db.query(ImageModel).all()
        print(f"Found {len(images)} images in database.")

        primary_ad = model_registry.lay_bo_chuyen_doi_chinh()
        engine = getattr(primary_ad, "engine", None)
        print(f"Active Engine: {engine.ten_kien_truc if engine else 'None'}")
        print(f"Model Ready: {engine.la_mo_hinh_san_sang if engine else 'False'}")
        print(f"Checkpoint SHA256: {getattr(engine, 'model_checksum', 'None')}")

        for img in images:
            file_path = img.raw_path
            if not os.path.isfile(file_path):
                print(f"File not found: {file_path}")
                continue

            print(f"\nProcessing image {img.id} ({img.filename})...")
            img_bgr = cv2_imread_unicode(file_path)
            tensor, padded_gray, transform_params, iqa_report = preprocessor.preprocess(img_bgr)

            res = engine.predict(
                tensor,
                padded_gray,
                pixel_spacing_mm=img.pixel_spacing_mm,
                scale=transform_params["scale"],
            )

            # Update existing prediction or insert new one
            existing_pred = db.query(PredictionModel).filter(PredictionModel.image_id == img.id).first()
            if existing_pred:
                existing_pred.model_version = res.get("provenance", {}).get(
                    "model_version", "full_cohort_overfit_scse_2026-11-08"
                )
                existing_pred.confidence_score = res["confidence_score"]
                existing_pred.iqa_score = iqa_report["iqa_score"]
                existing_pred.raw_mask_rle = res["rle_mask"]
                existing_pred.measurements = res["measurements"]
                existing_pred.provenance_json = {
                    "checkpoint_sha256": getattr(engine, "model_checksum", None),
                    "model_checksum": getattr(engine, "model_checksum", None),
                    "architecture": getattr(engine, "ten_kien_truc", "unetplusplus_resnet34_scse"),
                    "threshold": getattr(engine, "threshold", 0.4),
                    "created_at": datetime.now(UTC).isoformat(),
                }
                existing_pred.uncertainty_map_png = res.get("uncertainty_map_png")
                existing_pred.response_extras_json = {
                    "iqa": iqa_report,
                    "uncertainty": res.get("uncertainty"),
                    "quality_gate": res.get("quality_gate"),
                    "timings": res.get("timings"),
                    "acoustic_profile": res.get("acoustic_profile"),
                    "cdss_classification": res.get("cdss_classification"),
                    "ai_diagnosis": image_classifier.predict(img_bgr),
                }
                pred_record = existing_pred
            else:
                pred_record = PredictionModel(
                    id=str(uuid.uuid4()),
                    image_id=img.id,
                    model_version=res.get("provenance", {}).get("model_version", "full_cohort_overfit_scse_2026-11-08"),
                    inference_time_ms=res.get("timings", {}).get("model_forward_ms", 50.0),
                    confidence_score=res["confidence_score"],
                    iqa_score=iqa_report["iqa_score"],
                    raw_mask_rle=res["rle_mask"],
                    measurements=res["measurements"],
                    provenance_json={
                        "checkpoint_sha256": getattr(engine, "model_checksum", None),
                        "model_checksum": getattr(engine, "model_checksum", None),
                        "architecture": getattr(engine, "ten_kien_truc", "unetplusplus_resnet34_scse"),
                        "threshold": getattr(engine, "threshold", 0.4),
                        "created_at": datetime.now(UTC).isoformat(),
                    },
                    uncertainty_map_png=res.get("uncertainty_map_png"),
                    response_extras_json={
                        "iqa": iqa_report,
                        "uncertainty": res.get("uncertainty"),
                        "quality_gate": res.get("quality_gate"),
                        "timings": res.get("timings"),
                        "acoustic_profile": res.get("acoustic_profile"),
                        "cdss_classification": res.get("cdss_classification"),
                        "ai_diagnosis": image_classifier.predict(img_bgr),
                    },
                )
                db.add(pred_record)
            db.commit()

            m = res["measurements"]
            print(f"  -> Successfully updated prediction {pred_record.id}")
            print(f"     Total lesions: {m.get('total_lesions')}")
            print(f"     Confidence: {res['confidence_score']:.3f}")
            print(f"     Total area px: {m.get('total_area_px')}")

        print("\nAll database cases updated successfully!")
    finally:
        db.close()


if __name__ == "__main__":
    repredict_all_images()
