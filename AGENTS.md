# Working in this repository

## Entry points and structure
- Windows workspace: `Mo_Ung_Dung.bat` / desktop shortcut -> `scripts/serve.py` -> `backend.app.main:app`.
- Frontend: `frontend/index.html` -> `app/bootstrap.js` -> `main.js` / `navigation.js`.
- `viewer.js` starts `measure-worker.js` by URL: an import-only graph misses this dependency.
- API: `backend/app/routers`; business logic: `backend/services`; ORM and upgrade logic: `backend/db/database.py`.
- `ai_training`, `evaluation`, `checkpoints`, `dataset` also support research/reproducibility; absence from UI does not mean dead code.

## Database and data safety
- Default operational DB: `data/demo_workspace/ovarian_ai.db`; storage: `data/demo_workspace`.
- `APP_DB_PATH` / `APP_DATA_DIR` override paths. Direct ORM deployments also honor `DATABASE_URL` (including PostgreSQL); the Windows launcher selects SQLite explicitly.
- Importing `backend.app.main` runs initialization/migrations and pending file cleanup. Never import it against live data merely to inspect code.
- Use SQLite `mode=ro` / `PRAGMA query_only=ON` for live inspection and `Connection.backup()` for consistent backups; preserve WAL/SHM.
- `database_queries.sql` contains read-only, facility-scoped examples. They do not replace authorization.
- `docs/migrations/20261117_image_content_index.*.sql` is an offline, reversible index migration, not an automatic live-schema change.

## Contracts to preserve
- Keep facility isolation, doctor assignment, laterality, lease tokens, revision/CAS and idempotency checks.
- Keep patient directory identity separate from pseudonymized `patients`; keep study/visit identifiers distinct.
- Keep source coordinates, calibration provenance, NULL-as-unknown measurements and saved review snapshots consistent.
- Keep audit/history, ground-truth QC, consent/export gates and research-only notices; 410/501 boundaries are intentional contracts.
- Preserve model-selection/checkpoint hashes and evidence. Health readiness is technical, not clinical approval.

## Verification
- Dependency groups: `requirements-runtime.txt` for serving, `requirements-training.txt` for research, `requirements.txt` for the full development environment. Existing full lock remains unchanged.
- Use `.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider <focused tests>`.
- `tests/conftest.py` redirects database/uploads/backups to a disposable temporary runtime before application imports.
- JS unit tests: `node --test <focused tests/*.mjs>`; syntax check: `npm run syntax-check`.
- Browser/write tests must use the isolated harness, never the operational workspace.
- Compare failures against the starting tree. Do not weaken tests or overwrite concurrent edits to make cleanup pass.

## No backup or temp file clutter (hard rule)
- Do not create backup or temp copies (`*.bak`, `*.old`, `*.orig`, `*_backup*`, `*_copy*`, dated snapshots, scratch scripts/outputs) in the repo or `data/`. Edit in place; git and the editor history are the undo.
- If a temp file is truly unavoidable, put it in the session scratchpad/system temp, never in the workspace, and remove it before finishing.
- Deleted means deleted: when removing a file that is allowed to be removed, do not keep a renamed/moved/archived copy "just in case".
- This does not override the next section: existing operational backups, DB files and the data listed there still must never be deleted automatically.

## Never delete automatically
- Patient records, uploads, masks, reviews, audit logs, secrets, DB files/sidecars or backups.
- Datasets/annotations/split manifests, model weights or selection/evaluation evidence.
- `.git`, environments, user documents, uncommitted work or other worktrees.
- Hidden panels, compatibility routes, migration history or patient-history modules solely because they lack a visible UI link.
