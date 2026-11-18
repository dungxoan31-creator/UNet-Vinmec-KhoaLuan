# AI Engineering Upgrade Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix verified defects in the existing ovarian ultrasound workstation without changing clinical release gates.

**Architecture:** Changes stay inside the existing service layer (`backend/services/`) and its tests. No new framework, no new endpoint, no unlocking of HTTP 501 clinical report or research export, no CDSS rule change.

**Tech Stack:** Python 3.12, FastAPI, pytest, PyTorch (existing `.venv`).

**Spec:** `docs/project-overview-pdr.md` (scope and exclusions) and the master prompt in the session transcript (workstreams A–K).

## Global Constraints

- Clinical output stays gated: report endpoint returns 501; research export returns 501 without approval.
- No fabricated metrics, patient IDs, or clinical validation claims.
- Each change ships with a test; failing baseline must be reported, not hidden.

## Review Focus

- Volume rounding change alters reported mL values by up to 0.01 mL — tests must pin the new expected values.
- Coordinate restoration after letterbox — wide, tall, and border lesions must map back exactly (existing tests to be confirmed).
- Test suite has an order-dependent E2E failure — must be identified, not silenced.

---

## Task 1: Volume coefficient equals π/6 (Workstream B1)

**Files:**
- Modify: `backend/services/ovarian_volume_service.py:5,28-29,41,161`
- Modify: `backend/app/routers/inference.py:1994`
- Modify: `tests/test_ovarian_volume.py:11-17,142`
- Test: `tests/test_ovarian_volume.py`

**Interfaces:**
- Consumes: none
- Produces: `PROLATE_ELLIPSOID_COEFFICIENT == math.pi / 6`; `calculate_prolate_ellipsoid_volume_ml(d1_mm, d2_mm, d3_mm) -> float | None` unchanged signature.

- [ ] **Step 1: Write the failing test** — assert `PROLATE_ELLIPSOID_COEFFICIENT == pytest.approx(math.pi / 6)` and `calculate_prolate_ellipsoid_volume_ml(40, 30, 25) == 15.71`.
- [ ] **Step 2: Run** `pytest tests/test_ovarian_volume.py -v` — expect FAIL (coefficient 0.5233, result 15.70).
- [ ] **Step 3: Set** `PROLATE_ELLIPSOID_COEFFICIENT = math.pi / 6`; update docstrings, formula string, and inference router comment to `π/6`.
- [ ] **Step 4: Run** the same test file — expect PASS; then update old 15.70 expectation in test lines 17, 20-cases that assert 15.70 to 15.71.
- [ ] **Step 5: Run** `pytest tests/test_ovarian_volume.py tests/test_v21_*.py -q` — expect all pass.

## Task 2: Baseline E2E order dependence (Workstream K4)

- [ ] **Step 1:** Record baseline (done: 1853 passed, 1 failed `test_step6_worklist_images_array`, 3 errors in `tests/e2e/test_e2e_workflow.py`, all before any change).
- [ ] **Step 2:** Confirm `tests/e2e/test_e2e_workflow.py` passes in isolation (done: 10 passed, 1 skipped).
- [ ] **Step 3:** Report as pre-existing, order-dependent; do not weaken the tests.

## Task 3: Measurement and PCOM status correctness (Workstream B2) — DONE

- [x] Provided-but-invalid dimension (≤0, NaN, inf, bool, non-number) → `INVALID_MEASUREMENT` (was `INCOMPLETE_DIMENSIONS` or `CALCULATION_ERROR`).
- [x] One negative PCOM criterion with the other missing → `INSUFFICIENT_DATA` (was `PCOM_CRITERIA_NOT_MET`; PCOM is volume OR count).
- [x] Boolean follicle count rejected.
- [x] Tests: `tests/test_ovarian_volume.py` (+11 cases); full suite 1875 passed, 2 skipped.
- `CALIBRATION_CONFLICT` not added: this function receives one spacing value, so no conflict can arise here.

## Task 4: Mask-derived measurement geometry (Workstreams B3–B4, A3) — VERIFIED, no code change

- [x] Inspected `source_measurements.measure_source_mask`, `preprocessor.letterbox_resize/inverse_letterbox_mask`, `image_service.trich_xuat_khoang_cach_hieu_chuan_dicom`: same `int()` rounding both ways, anisotropic DICOM spacing rejected, no mm without trusted calibration.
- [x] Added known-rectangle tests (wide, tall, square source; 0.1 mm/px) for mm size and viewer caliper placement, plus an uncalibrated case: `tests/test_2d_measurement_limits.py`. All passed on existing code.
- Open decision, not implemented: manual calibration that disagrees with a verified DICOM spacing is accepted as MANUAL. Flagging `CALIBRATION_CONFLICT` needs a tolerance chosen by the clinical owner.

## Task 5: Follicle candidate over-segmentation (Workstream C2) — DONE

- [x] Defect: `peak_local_max` markers split one oval region into many (ellipse 80×20 → 4, rectangle 140×40 → 21).
- [x] Fix: shared `_watershed_markers` (h-maxima on reconstruction, 8-connected plateaus, saddle depth 2 px) used by both `separate_and_count_follicles` and `separate_and_count_follicles_gradient`; `min_distance_px` replaced by `min_saddle_depth_px`; duplicated region loop merged into `_vung_tu_nhan`.
- [x] Tests: 41 new cases in `tests/test_follicle_watershed.py` (rotated ellipses, rectangle, overlapping circles must still split).
- [x] Descriptive check on 1469 VINMEC lesion masks: single connected region counted as >1 dropped from 545 to 62 masks; count never increased. Not an accuracy result — no follicle ground truth exists (C5 NOT EVALUATED).
- [x] Latency: 1024×768 typical mask 82 ms; 2048² worst case 0.85 s (old 0.58 s), after bounding-box crop.

## Task 6: HITL review audit integrity (Workstream D5) — DONE; D1–D4 inspected

- [x] Defect: review audit `dmax_mm` logged the automatic diameter while the review row stored the clinician's manual D1 (test showed `None` logged vs 10.0 mm stored).
- [x] Fix in `review_service.persist_review_batch`: log the persisted `max_diameter_mm`; add `previous_revision` / `new_revision`.
- [x] Test: assertions added to `tests/test_review_batch.py::test_manual_calipers_are_saved_as_source_image_measurements`.
- Inspected, no defect found: manual review without prediction (D2), lease ownership/expiry/renewal and optimistic revision (D3), DOCTOR-only save (D4); existing tests cover them.
- Not done: browser E2E of the review lifecycle (D1) — frontend files were being edited by a parallel session.
- Full suite: 1929 passed, 2 failed (`test_case_creation_concurrency.py`, FK error from the parallel session's case/conftest edits).

## Task 7: CDSS rule verification (Workstream F) — DONE

- [x] Verified against sources: ACR O-RADS US v2022 simple cyst (>30 & <100 mm → 2, ≥100 mm → 3), IOTA Simple Rules verdict (B only → BENIGN, M only → MALIGNANT, both/none → INCONCLUSIVE), project follicle policy `project-follicle-lt30-v3` (exact 30 mm unclassified, documented deviation).
- [x] Defect 1 (test): `test_conflicting_iota_flags_and_morphology_fail_closed` used colour score 1 with b5=False, so every case passed through an unrelated b5 conflict. Base colour score set to 2 and each case now asserts the conflict names its own feature.
- [x] Defect 2 (engine): B1/B2/B4/M1/M4 flags contradicting entered morphology were not detected. Added one-way definitional checks in `_danh_gia_iota`; engine version 0.2.0 → 0.3.0-research.
- [x] Tests: 8 new conflict cases + 5 consistent cases (no false conflicts). Full suite 1942 passed; 2 failed are the parallel session's `test_case_creation_concurrency.py`.

## Task 8: Draft report calibration path (Workstream E) — DONE

- [x] Traced: draft report is built client-side in `frontend/app/report-preview.js` and printed via the browser; backend `MedicalReportGenerator` is instantiated in `config.py` but never called. Official issuance stays 501.
- [x] Defect 1: the viewer's calibrate call is stored as `manual_caliper`, but the report trusted only `MANUAL`/`DICOM`, so a calibrated image printed pixel values with "cần xác nhận". Report now trusts the same calibrated sources the server returns; labelled "nhập tay". Test added in `tests/test_fe_02_report_preview.mjs`.
- [x] Defect 2: `POST /api/images/{id}/calibrate` stored any client-supplied `calibration_source`, so a client could claim `auto_scalebar` without a detected scale bar. Now only `MANUAL`/`manual_caliper` accepted (422 otherwise). Test added in `tests/test_case_leases.py`.
- Suites: Python 1928 passed / 2 failed (parallel session's case-creation tests); node 201 passed / 2 failed (patient-directory browser E2E from the parallel session's intake commit).

## Task 9: Active-learning provenance (Workstream G) — DONE; G2/G3 inspected

- [x] Gap: queued correction samples did not record which model produced the proposal or how much the clinician changed it.
- [x] Fix in `review_service.persist_review_batch`: sample now carries `model_version` and `mask_agreement` (`dice`, `changed_pixels`) computed from masks already decoded for validation (`_do_dong_thuan_mat_na`). Original prediction row is untouched.
- [x] Tests: assertions in `test_atomic_success_and_idempotent_retry`, unit test `test_mask_agreement_reports_dice_and_changed_pixels`.
- G2 inspected: `research_export.build_research_bundle` refuses every export (403 without consent, 422 without approval code, 501 otherwise). No change.
- G3 BLOCKED: nothing consumes the queue; building a training pipeline needs approved data scope, consent records and a patient-level split, none of which exist.
- Full suite: 1929 passed, 2 failed (parallel session's case-creation tests).

## Task 10: Live end-to-end verification (Workstream H) — PARTIAL

Re-run 18:57 (repo quiet >1 h): same three failures. `report_review_p0_e2e` also fails identically with this plan's `manual_caliper` trust change reverted, so that failure is not caused by this plan. None of the three failures is in code this plan changed.


- [x] Used the repo's isolated live harness (`tests/helpers/isolated_browser.cjs`: temp DB, random port, fixture Google sign-in).
- [x] `tests/interface_smoke.cjs`: PASS (login, dashboard, intake).
- [ ] `tests/manual_review_real_e2e.cjs`: FAIL — manual-mode draft saved with `result_source` AI_ASSISTED instead of MANUAL (frontend `manualReview` flag not reaching the payload). Frontend review code is uncommitted work of the parallel session; not caused by this plan's changes (backend result_source logic untouched).
- [ ] `tests/report_review_p0_e2e.cjs`: core flow verified (draft, save, DB readback, reload, RUO print, PDF, stale revision, clinical 501); final step FAIL — report not rendered when the measurement endpoint returns 503. Re-run with this plan's `report-preview.js` hunks removed was impossible: app would not start (see below).
- [ ] `tests/clinical_panel_live.cjs`: FAIL — script uploads without `X-Case-Expected-Revision`, which the API requires (stale script).
- HEAD baseline impossible: E2E scripts/helpers and fixture sign-in exist only as uncommitted changes.
- At 17:11 the parallel session was editing `case_lease_service.py` (SyntaxError at line 460), `review_service.py`, `schemas.py`, `test_review_batch.py`. Stopped to avoid conflicting edits.

## Task 11: Performance (Workstream I) — DONE

Measured on RTX 3050 Laptop (4 GB), real VINMEC images, warm model:

| Stage | Median |
|---|---|
| decode + suitability + preprocess | 13 ms |
| segmentation forward (horizontal-flip TTA, 2 passes) | 72 ms |
| measurements + follicle count | 34 ms (max 76) |
| overlay + uncertainty PNG + RLE | 15 ms |
| 8-class classifier | 59 ms |
| full server pipeline | ~260 ms |

- Inspected, no change: model is loaded once per process; inference admission already bounds concurrency (1 running, 2 waiting); identical requests already replay the stored prediction; second image decode costs 1.5 ms; per-call `torch.cuda.empty_cache()` costs ~5 ms and keeps memory low on a 4 GB GPU; TTA is a manifest choice that affects accuracy, so it was not touched.
- [x] Defect: `predictions` and `reviews` had no index on `image_id`, so every "latest prediction/review for this image" lookup scanned the table. Benchmark with real-sized rows: 14 ms per lookup at 10k rows, 69 ms at 50k → 0.05 ms with the index.
- [x] Fix: `ix_predictions_image_created` and `ix_reviews_image_created` on `(image_id, created_at)`, declared in the models and created with `CREATE INDEX IF NOT EXISTS` in the SQLite migration. Verified on a copy of `data/ovarian_ai.db`: indexes created, row counts unchanged, integrity ok.
- [x] Test: `test_latest_row_per_image_lookup_uses_index_on_existing_database` (drops the index, re-runs `init_db`, asserts the query plan uses it with no temp sort).
- Not done: PostgreSQL existing databases get the index only on fresh create (the Postgres migration path has no index step for these tables; same as `ix_studies_facility_status_created`). Frontend rendering not profiled.
- Full suite: 1940 passed, 2 failed (parallel session's `test_case_creation_concurrency.py`).

## Task 12: Error handling (Workstream J) — DONE

Failure-case matrix (existing test unless marked new):

| Case | Behaviour | Test |
|---|---|---|
| Missing checkpoint | 503 + `X-Model-Unavailability-Reason` | `test_case_leases.py`, `test_runtime_configuration.py` |
| Corrupted checkpoint | SHA-256 mismatch refuses load | `test_verified_checkpoint_loading.py` |
| Oversized file / pixels | 413 | `test_request_body_limit.py`, `test_dicom_scope_guard.py` |
| Unsuitable image | 422 with reason | `test_case_leases.py` |
| GPU OOM | CPU fallback | `test_cuda_cpu_fallback.py` |
| **Invalid model output (NaN/empty)** | **was 500 "internal error"; now 502 `INVALID_MODEL_OUTPUT`, nothing written** | **new `test_error_handling_contracts.py`** |
| **Inference runtime failure** | **was 500; now 503 `INFERENCE_RUNTIME_FAILURE`, nothing written** | **new** |
| **Inference queue full / timeout** | 503 + Retry-After; **reason header `INFERENCE_BUSY` added** | **new** |
| Missing calibration / invalid dims / missing D3 | `UNCALIBRATED` / `INVALID_MEASUREMENT` / `INCOMPLETE_DIMENSIONS` | Task 3 tests |
| Missing / conflicting CDSS inputs | fail closed | `test_cdss_fail_closed.py` |
| Expired lease / stale revision | 423 / 409, no writes | `test_case_leases.py` |
| Unauthorized | 401 / 403 | many |
| Review save failure | atomic rollback incl. active-learning queue | `test_review_batch.py` |
| Clinical report / research export | 501 / 403 / 422 | `test_hitl_contract.py` |

Defects fixed:
- [x] Model failures reached the generic 500 handler, indistinguishable from a server bug. `InvalidModelOutputError` (subclass of `RuntimeError`, so CUDA fallback is unchanged) now separates "AI result invalid" (502) from "AI unavailable" (503).
- [x] SQLAlchemy error text (logged by the 500 handler) included bound SQL parameters, which can be patient identifiers. All engines now use `hide_parameters=True`. Test proves the sentinel value leaked before and is hidden after.
- [x] Admin dashboard and service-health panel showed "Hoạt động"/"healthy" from the DB-only HTTP status while the model was not loaded. Both now show AI readiness from `model_ready`; missing field means not ready. Test in `test_admin_dashboard_ui.mjs`.
- [x] Intake showed "AI tạm thời không khả dụng" for an invalid AI result. Now says the result was invalid and discarded. Test in `test_inference_unavailability.mjs`.
- Not changed: `/api/health` `status` stays DB-only because E2E readiness scripts depend on it; `/api/health/ready` already returns 503 when the model is not ready. PDF is browser print; no server-side failure path exists.

## Task 13: Regression (Workstream K) — DONE with known external failures

- Python: 1950 passed, 2 skipped, 8 failed on first run. 6 were `test_prototype_extensions.py` tests that used `RuntimeError("captured")` as a stop signal, which the new 503 mapping now catches; sentinel changed to `LookupError` (test intent unchanged) → 69/69 pass. Remaining 2: `test_case_creation_concurrency.py` (parallel session, pre-existing).
- Node: 210 tests, 208 pass; 2 failing are the patient-directory browser E2E from the parallel session's intake commit (pre-existing).
- Live: `interface_smoke.cjs` PASS after J changes. Task 10 failures unchanged and outside this plan's code.

## Task 14: Close remaining failures (H re-run, K follow-up) — DONE except one product decision

Root causes, each verified before fixing:

| Failure | Root cause | Fix |
|---|---|---|
| `test_case_creation_concurrency.py` ×2 | Case creation now assigns `assignee_id=current_user.id` (FK to users); the tests' isolated DB had no acting-user row | Seed `test-doctor` in the isolated DB |
| `test_patient_crud_e2e.mjs`, `test_intake_recovery_visibility.mjs` | Tests predate the patient form change (gender must be chosen, birth year/date/CCCD required) and visit auto-creation on patient open; mocked `/doctors` returned the directory object | Align tests with current form and flow; mock `/doctors` as the real array |
| `clinical_panel_live.cjs` | Upload lacked `X-Case-Expected-Revision`; advanced section is now `#doctorConclusion`; reopened completed review reads "Đã hoàn tất rà soát" | Script updated |
| `manual_review_real_e2e.cjs` | **Playwright `waitForFunction` does not await async predicates** (verified: `async () => false` resolves in 18 ms). The wait never waited, so the test ticked manual mode before the viewer selected L. Same defect in `doctor_workflow_e2e.js`, `resource_integration_e2e.js` | Use the repo's existing `waitForAppState` helper or a synchronous predicate; quick print now locks the case (`LOCKED`) |
| `report_review_p0_e2e.cjs` | **Product bug (also in HEAD):** a failed optional `/measurements` request threw out of the report render, replacing the saved report with an error | `report-preview.js` falls back to `unavailableMeasurements` (existing helper); AbortError still propagates |
| `doctor_workflow_e2e.js` | Stale favicon/visit/payload expectations; print now uses the Vinmec form | Test updated |
| `manual_review_real_e2e.cjs` intermittent (2 of 5 runs) | `__printCalls` survives hash navigation, so the print wait passed on the previous print before the auto-lock finished; after reload `?print=1` auto-print briefly disables the print button | Reset the counter before quick print; wait for auto-print to settle. 5/5 runs pass |

Final verification: Python 1962 passed, 2 skipped, 0 failed; Node 210/210; live `manual_review_real_e2e` 5/5, `clinical_panel_live`, `report_review_p0_e2e`, `resource_integration_e2e`, `interface_smoke` 2/2 each; `doctor_workflow_e2e` passes every step except the one-page print assertion below.

Open, needs an owner decision (not changed):
- **Vinmec print overflows to 2 A4 pages** although `report-preview.css` labels it a one-page A4 report: content ≈1290 px vs ≈1030 px printable (12 mm margins); conclusion and signature fall on page 2. `doctor_workflow_e2e.js` asserts one page and fails until the layout is decided (smaller images vs two pages).
- Quick print locks the case without the confirmation dialog the explicit "Khóa hồ sơ" button requires.
- The visit is created on patient open and its study date can no longer be edited (retrospective entry impossible).
- Admin sign-in in `doctor_workflow_e2e.js` once failed to show `#dashData .metrics` within 30 s and passed on re-run (intermittent).

## Task 15: Owner decisions applied (2026-11-14)

1. **Vinmec print on exactly one A4 page** — DONE.
   - Print-only spacing compaction in `report-preview.css` (font sizes unchanged): synthetic case 1303 → 992 px of 1032 px printable.
   - `frontend/app/print-fit.js` `fitPrintRootToOnePage(root)` measures the form at the A4 printable width before `window.print()` and scales it down uniformly if needed (floor 0.7 to keep text readable). Long notes (+12 lines) print on one page at 0.84.
   - `#printRoot` descendant rules moved out of `@media print` so they can be measured (the root is hidden on screen, so the preview is unchanged).
   - Tests: `tests/test_print_one_page.mjs` (call order, JS/CSS printable area in sync, rule scope); `doctor_workflow_e2e.js` asserts a 1-page PDF (3/3 runs pass).
   - Limit: content needing a scale below 0.7 (about +30 extra lines) still spills to a second page.
2. **"Khóa ca bệnh" → "Khám xong"; quick print never locks** — DONE. Only "Khám xong" (with confirmation) calls `/lock`. Also fixed: the confirmation dialog stayed open after locking, and a failed lock left the button disabled. Tests: `test_case_locking_ui.mjs`; `manual_review_real_e2e.cjs` asserts quick print leaves `REVIEWED` and "Khám xong" sets `LOCKED` (3/3 runs).
3. Study date locked at visit creation — kept as is (owner: no impact).
4. `CALIBRATION_CONFLICT` — see Task 16.

## Task 16: Manual vs DICOM calibration conflict (owner decision 2026-11-15) — DONE

- Rule: conflict when |manual − DICOM| / DICOM > 5% (exactly 5% is not a conflict). Warn only; nothing is blocked.
- Backend: `source_measurements.doi_chieu_hieu_chuan_dicom`; stored calibration metadata for a manual scale on a DICOM image now also returns `dicom_pixel_spacing_mm` and `calibration_conflict` (both values, % difference). `POST /api/images/{id}/calibrate` accepts `calibration_choice=MANUAL|DICOM`; choosing DICOM applies the spacing the server reads from the file (clients still cannot assert DICOM). Every calibration records `dicom_pixel_spacing_mm`, `calibration_conflict`, `chosen_source`, `choice_confirmed` in the audit log and the prediction's calibration history.
- Viewer: before saving, a dialog shows both values and the difference; the doctor picks "Dùng giá trị nhập tay", "Dùng giá trị DICOM" or cancels (no change). The calibration badge keeps showing "lệch DICOM X%" with both values after reload. Also fixed: the badge showed "nguồn chưa xác định" for the server's `manual_caliper` tag.
- Tests: `tests/test_calibration_conflict.py` (13), `tests/test_measurement_fallback.mjs` (+2), live `tests/calibration_conflict_live.cjs` (3/3 runs: warn with both values, keep manual, cancel, choose DICOM, audit rows).

## Commit scope and known gaps

- The commit contains only this session's product code, unit/integration tests and this plan, applied on HEAD (verified: full Python suite on the commit snapshot has the same 35 failures as plain HEAD and 89 more passes; node unit tests pass).
- Left uncommitted because they modify the parallel session's uncommitted work: "Khám xong"/quick-print lock changes and the lock dialog fix (`viewer.js`, `tests/test_case_locking_ui.mjs`), the `INVALID_MODEL_OUTPUT` intake message (`upload.js`, `tests/test_inference_unavailability.mjs`), patient-form test alignment (`test_patient_crud_e2e.mjs`, `test_intake_recovery_visibility.mjs`).
- Left uncommitted because they cannot be verified at the commit (browser E2E needs uncommitted harness changes): edits to `manual_review_real_e2e.cjs`, `clinical_panel_live.cjs`, `doctor_workflow_e2e.js`, `resource_integration_e2e.js`, and the new `calibration_conflict_live.cjs`.
- **Admin sign-in step in `doctor_workflow_e2e.js` fails intermittently (about 2 in 10 runs: `#dashData .metrics` never appears within 30 s after admin sign-in). Root cause not identified.** Browser E2E is therefore not fully stable.

## Out of scope in this plan (blocked or gated)

- Official report issuance and research export (clinical release gate).
- CDSS rule changes (need clinical sign-off).
- Model retraining and promotion (needs patient-level test set; none exists).
- Browser E2E against live inference (requires running server + data; not executed here).
