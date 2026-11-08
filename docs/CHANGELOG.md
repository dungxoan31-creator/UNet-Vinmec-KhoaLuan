# Changelog — Branch `feat/calibration-volume-split`

## [2026-11-08] - Patient Split Tooling, Caliper Millimeter Calibration, Gradient Watershed & Ovarian Volume

### 1. Item 1: Patient-Level Split Tooling & Data Leakage Audit (`feat(split)`)
- **`tools/make_patient_split.py`**:
  - Implemented group-aware patient-level train/val/test splitting for new clinical cohorts.
  - Enforces mandatory `patient_id` column; fails loudly with clear diagnostic error if missing or blank.
  - Ensures exactly 0% patient ID overlap across splits with reproducible fixed seed (`seed=42`).
  - Outputs `train.csv`, `val.csv`, `test.csv`, `manifest.json`, and `split_verification_report.json`.
- **`tools/audit_existing_split_leakage.py`**:
  - Read-only audit tool computing exact SHA-256 matches and 64-bit dHash Hamming distances ($\le 4$).
  - Evaluated existing 1,604-image dataset: confirmed 0 exact cross-split hash collisions, but identified 50 train-val, 47 train-test, and 23 val-test near-duplicate image pairs, mathematically demonstrating image-level leakage in the legacy split.
- **`scripts/run_independent_validation.py`**:
  - Enhanced to optionally calculate follicle count Mean Absolute Error (MAE) vs. physician count and F1 score if present in metadata, without altering existing metric calculation.
- **Tests**: `tests/test_patient_split_tooling.py` (6 tests, all passing).

### 2. Item 2: Millimeter Calibration & Uncalibrated Fallback (`feat(calib)`)
- **`backend/core/calibration.py`**:
  - Added `derive_pixel_spacing_from_caliper(point1, point2, known_distance_mm)` with strict distance ($\ge 5$ px) and positive numeric validation.
- **`backend/services/source_measurements.py` & `backend/services/calibration_service.py`**:
  - Added support for calibration sources: `"MANUAL"` (`"manual_caliper"`) and `"auto_scalebar"` (`"ruler_detection"`).
  - Implemented `calibrate_by_two_point_caliper()`.
- **`backend/app/routers/inference.py`**:
  - Extended `calibrate_image_spacing` endpoint to support manual 2-point caliper parameters (`point1_x`, `point1_y`, `point2_x`, `point2_y`, `known_distance_mm`).
- **Uncalibrated Fallback Contract**:
  - When `pixel_spacing_mm` is `None` or uncalibrated, pixel measurements (`diameters_px`, `area_px`) remain intact, but physical measurements (`diameters_mm`, `count_in_range`, `max_diameter_mm`, `volume_cm3`) are strictly set to `None` with `calibrated: False`.
  - The 2-9 mm follicle size filter is suppressed until explicit calibration is supplied.
- **Tests**: `tests/test_millimeter_calibration.py` (7 tests, all passing).

### 3. Item 3: Opt-in Gradient-Guided Watershed & Prolate Ellipsoid Volume (`feat(volume)`)
- **`backend/services/morphology_extractor.py`**:
  - Preserved existing `separate_and_count_follicles()` 100% byte-for-byte unchanged as default.
  - Added `separate_and_count_follicles_gradient()` incorporating Sobel intensity gradient magnitude and distance-transform topography to resolve thin septa in multilocular cysts and polycystic ovaries.
  - Added CLAHE ablation verification (`scripts/ablate_clahe_parameters.py`): confirmed aggressive CLAHE amplifies speckle noise, keeping `enable_clahe=False` by default.
- **`backend/services/ovarian_volume_service.py`**:
  - Implemented prolate ellipsoid volume calculation: $V = 0.5233 \times D_1 \times D_2 \times D_3$ (in $\text{cm}^3$ / $\text{mL}$).
  - Strictly requires laterality (`LEFT`, `RIGHT`, or `UNKNOWN`). Never automatically aggregates `max(FNPS)` across images without clinician review.
  - Enforces configurable thresholds (`PCOM_OVARIAN_VOLUME_THRESHOLD_ML = 10.0`, `PCOM_FOLLICLE_COUNT_THRESHOLD = 12 / 20`).
  - Strict clinical distinction: reports "meets morphological PCOM criteria", never "confirmed PCOS" or "definitive diagnosis" (which requires $\ge 2$ Rotterdam criteria).
  - Calculation refused with status `"UNCALIBRATED"` if scale/calibration is unknown.
- **`scripts/benchmark_follicle_methods.py`**:
  - Evaluated on hard cases (`293.JPG`, `34.JPG`, `1088.JPG`, `1253.JPG`).
  - Gradient method separates subtle compartments along intensity ridges within 50-75 ms execution time.
- **Tests**: `tests/test_gradient_follicle_watershed.py` (5 tests) and `tests/test_ovarian_volume.py` (6 tests), all passing.
