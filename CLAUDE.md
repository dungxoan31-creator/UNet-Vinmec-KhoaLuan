# CLAUDE PROJECT INSTRUCTIONS & PERMANENT CONSTRAINTS
> Workspace: Ovarian Ultrasound RUO Research Workstation (`UNet-Vinmec-KhoaLuan`)
> Environment: Windows Localhost (Python 3.12, FastAPI, SQLite WAL, PyTorch 2.6)

## 1. STRICT 2-ACTOR ARCHITECTURE ONLY
- There are strictly **ONLY TWO ROLES**: `DOCTOR` and `ADMIN`.
- **NEVER** introduce, reference, or preserve `TECHNICIAN` workflows. All image intake, upload, caliper calibration, AI segmentation, contour editing, O-RADS/IOTA assessment, and report exports belong entirely to `DOCTOR`.

## 2. MANDATORY VERIFICATION GATES (RUN BEFORE COMPLETION)
Before completing any task or reporting changes, you must execute and verify:
1. `.\.venv\Scripts\python.exe -m ruff check --fix .` (Must exit cleanly)
2. `.\.venv\Scripts\python.exe -m pyright` (Must report 0 critical type errors)
3. `.\.venv\Scripts\python.exe -m pytest tests/` (Tests must PASS with green log)

## 3. CORE TECHNICAL & MEDICAL INVARIANTS
- **AI Core**: U-Net++ ResNet34 scSE with Letterbox 512×512 padding. Aspect ratio must always be preserved.
- **Database**: SQLite WAL mode (`PRAGMA journal_mode=WAL; PRAGMA busy_timeout=10000;`).
- **No Docker**: This is a standalone Windows Localhost environment. Do NOT generate Dockerfiles, docker-compose, or container scripts.
- **De-identification**: Zero PII leakage. Patient identifiers are pseudonymized via HMAC-SHA256 (`APP_PATIENT_PID_HMAC_SECRET`). Do not generate fake patient IDs.
- **RUO Compliance**: Diagnostic clinical PDF export (`POST /api/generate-report`) is legally locked (`HTTP 501 Not Implemented`); only de-identified research bundles and CSV exports are permitted.
