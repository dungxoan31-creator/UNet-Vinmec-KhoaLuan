# Implementation Plan: Calibration, Ovarian Volume & Patient-Level Split Tooling

> **Harness Workflow:** SDLC Harness (`plan` → `cook` → `test` → `ship`).
> **Branch:** `feat/calibration-volume-split`
> **Target Scope:** Item 1 (Patient-level split & leakage check), Item 2 (Millimeter calibration), Item 3 (Opt-in gradient watershed & ellipsoid volume).

---

## 1. Phase 1: Analysis Report (Read-Only)

### 1.1 Repo Mapping & Touch Boundaries
| Work Item | Target Files to Create / Modify | Callers / Dependent Modules | Covering Tests | Critical Risks & Safeguards |
| :--- | :--- | :--- | :--- | :--- |
| **Item 1: Patient-level Split & Leakage Tooling** | - Create `tools/make_patient_split.py`<br>- Create `tools/audit_existing_split_leakage.py`<br>- Optional additive update to `scripts/run_independent_validation.py` | Standalone CLI, researcher evaluation pipeline, thesis verification | - Create `tests/test_patient_split_tooling.py`<br>- Existing `tests/test_training_split_safety.py` | **Zero Leakage Risk**: Existing 1,604-image split CANNOT be re-split by patient (no patient IDs). Existing split files must remain 100% read-only and untouched. |
| **Item 2: Millimeter Calibration (pixel_spacing_mm)** | - Modify `backend/core/calibration.py`<br>- Modify `backend/services/calibration_service.py`<br>- Additive endpoints in `backend/app/routers/inference.py`<br>- Frontend manual 2-point canvas caliper in `frontend/app/viewer.js` | `InferenceEngine`, `calculate_measurements`, `separate_and_count_follicles`, UI Caliper panel | - Existing `tests/test_live_caliper_viewer_api.py`<br>- Create `tests/test_millimeter_calibration.py` | **Uncalibrated Fallback Risk**: If pixel_spacing_mm is absent/unknown, mm size filtering MUST NOT be applied; default pixel behavior must remain byte-identical. |
| **Item 3a: Opt-in Gradient Watershed** | - Modify `backend/services/morphology_extractor.py` (add `separate_and_count_follicles_gradient`, leave existing function untouched)<br>- Add opt-in parameter to `InferenceEngine.extract_calipers_and_measurements()` | `backend/services/inference_engine.py`, API `/api/inference` | - Create `tests/test_gradient_follicle_watershed.py`<br>- Existing `tests/test_follicle_watershed.py` | **Regression Risk**: Existing `separate_and_count_follicles()` must remain byte-for-byte unchanged and remain default. New logic is opt-in only. |
| **Item 3b: Ovarian Volume (Prolate Ellipsoid)** | - Create `backend/services/ovarian_volume_service.py`<br>- Additive API in `backend/app/routers/inference.py`<br>- Laterality UI measurement panel in `frontend/app/viewer.js` | Frontend viewer, case review, clinical report generation | - Create `tests/test_ovarian_volume.py` | **Clinical & Laterality Risk**: Never output "confirmed PCOS". Only "meets morphological PCOM criteria". Strictly enforce `LEFT` vs `RIGHT` separation. Refuse if uncalibrated. |

---

## 2. Phase 2: Baseline Verification Report

Recorded on branch `feat/calibration-volume-split` prior to modifying any production code:

1. **Linter Baseline (`ruff check .`)**:
   - Status: **PASSED (0 errors, 0 warnings)**.
2. **Type Check Baseline (`pyright backend/ ai_training/ scripts/`)**:
   - Status: **0 errors, 3 warnings** (pre-existing optional external research prototypes `prepare_mmotu_for_nnunet.py` and `prototype_tinyusfm_adapter.py`). Core backend and ai_training are 100% clean.
3. **Core Test Baseline (`pytest`)**:
   - Status: **48/48 PASSED** in 5.33s.
   - Tests verified: `test_unetplusplus_inference.py`, `test_model_selection.py`, `test_verified_checkpoint_loading.py`, `test_vinmec_clean_dataset.py`, `test_training_split_safety.py`, `test_unified_vinmec_split_builder.py`.

---

## 3. Phase 3: Design Notes & Task-by-Task Specification

### Task 1: Patient-Level Split Tooling & Leakage Check (Item 1)
- **File 1.1**: `tools/make_patient_split.py`
  - Input: CSV dataset with columns `image_path`, `mask_path`, `patient_id`.
  - Logic: Group-aware split (grouped by `patient_id`) with target proportions (default 70% train, 15% val, 15% test) and fixed random seed (`42`).
  - Validation:
    - Raises loud `ValueError("patient_id column is mandatory and cannot contain empty values")` if missing or blank.
    - Asserts $\text{Patients(Train)} \cap \text{Patients(Val)} = \emptyset$, $\text{Patients(Train)} \cap \text{Patients(Test)} = \emptyset$, $\text{Patients(Val)} \cap \text{Patients(Test)} = \emptyset$.
    - Writes `train.csv`, `val.csv`, `test.csv`, `manifest.json`, and `split_verification_report.json`.
- **File 1.2**: `tools/audit_existing_split_leakage.py`
  - Input: Path to split directory (default: `ai_training/splits/unified_vinmec_clean_2026-10-06` or `dataset/index.csv`).
  - Read-only execution: Checks exact duplicates via SHA-256 and near-duplicates via difference hash (dHash 64-bit with Hamming distance $\le 4$).
  - Output: JSON summary report with counts of within-split and cross-split matches. Does not touch or modify split files.
- **File 1.3**: `scripts/run_independent_validation.py`
  - Additive metrics: If ground truth provides `physician_follicle_count` or follicle instances, compute and output `follicle_mae` and `follicle_f1`. Keep existing arguments and behavior 100% backward-compatible.
- **File 1.4**: `tests/test_patient_split_tooling.py`
  - Unit tests covering:
    - Zero patient overlap across splits.
    - Failure when `patient_id` column is missing or has blank values.
    - Reproducibility with fixed seed.
    - Read-only leakage auditor on synthetic duplicate fixtures.

---

### Task 2: Millimeter Calibration (Item 2)
- **File 2.1**: `backend/core/calibration.py` & `backend/services/calibration_service.py`
  - Add `derive_pixel_spacing_from_caliper(point1: tuple[float, float], point2: tuple[float, float], physical_distance_mm: float) -> tuple[float | None, str]`.
    $$\text{pixel\_distance} = \sqrt{(x_2 - x_1)^2 + (y_2 - y_1)^2}, \quad \text{spacing} = \frac{\text{physical\_distance\_mm}}{\text{pixel\_distance}}$$
  - Maintain `calibration_source`: `"manual_caliper"`, `"auto_scalebar"`, `"dicom"`, `"default_uncalibrated"`.
- **File 2.2**: Backend API additive handling
  - `/api/images/{image_id}/calibration`: Allows saving manual calibration point pairs.
  - If uncalibrated: `calibrated: false`, `pixel_spacing_mm: null`, `follicles.count_in_range: null`.
- **File 2.3**: `frontend/app/viewer.js`
  - Add manual 2-point caliper tool on canvas when doctor clicks "Hiệu chuẩn thước đo".
- **File 2.4**: `tests/test_millimeter_calibration.py`
  - Test synthetic known-scale images, caliper math, uncalibrated fallbacks.

---

### Task 3: Opt-in Gradient-Guided Follicle Separation & Ovarian Volume (Item 3)
- **File 3.1**: `backend/services/morphology_extractor.py`
  - Keep `separate_and_count_follicles()` 100% untouched.
  - Implement `separate_and_count_follicles_gradient(follicle_mask, img_gray, pixel_spacing_mm=None, ...)`:
    - Computes Scharr/Sobel gradient magnitude of `img_gray` masked by `follicle_mask`.
    - Detects LoG/h-maxima markers within follicles.
    - Runs marker-controlled watershed on gradient landscape.
    - Additive output fields: `gradient_guided: true`, `markers_detected`.
- **File 3.2**: `backend/services/ovarian_volume_service.py`
  - Function `calculate_ovarian_volume(d1_mm: float, d2_mm: float, d3_mm: float, laterality: str) -> dict`:
    $$V = 0.5233 \times D_1 \times D_2 \times D_3 \quad (\text{mm}^3 \to \text{cm}^3 / \text{mL})$$
    - Validates `laterality in ("LEFT", "RIGHT")`.
    - If uncalibrated, refuses volume calculation (`status: "UNCALIBRATED"`).
    - Clinical wording strictly locked: `"meets morphological PCOM criteria"` (threshold configurable: `PCOM_OVARIAN_VOLUME_THRESHOLD_ML = 10.0`, with guideline comment).
- **File 3.3**: Regression benchmark on fixed hard cases:
  - Script `scripts/benchmark_follicle_methods.py`: Evaluates `293.JPG`, `34.JPG`, `1088.JPG`, `1253.JPG` comparing baseline vs. gradient-guided watershed.
- **File 3.4**: `tests/test_gradient_follicle_watershed.py` & `tests/test_ovarian_volume.py`.

---

## 4. Rollback & Safety Plan
- Each item is developed sequentially.
- If any test regression occurs, `git checkout -- <file>` or `git revert <commit_hash>`.
- Core baseline test suite (`48 items`) will be executed after every single task.
