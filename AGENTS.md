# Luật cứng cho mọi AI agent trong repo này

Áp dụng cho mọi agent (Claude Code, Codex, Gemini, Qwen, Cursor, Antigravity, ...). Không có ngoại lệ ngoài những gì ghi dưới đây.

## CẤM TẠO FILE MARKDOWN MỚI

- KHÔNG tạo file mới có đuôi `.md`, `.markdown`, `.mdx` ở bất kỳ đâu trong repo — kể cả báo cáo, tổng kết, audit, ghi chú, changelog, README phụ.
- Mọi báo cáo / tổng kết / kết quả kiểm tra phải viết bằng TEXT trực tiếp trong câu trả lời cho người dùng.
- Log hoặc output cần lưu: dùng `.txt` / `.json`, đặt NGOÀI repo.
- Ngoại lệ duy nhất:
  - File plan (tên file chứa chữ `plan`).
  - File luật cho agent: `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `QWEN.md`.
- ĐƯỢC PHÉP sửa file `.md` đã tồn tại (ví dụ `README.md`, `reports/SRS_HE_THONG_HIEN_TRANG(1).md`).
- Git pre-commit hook sẽ từ chối mọi commit thêm file Markdown mới vi phạm luật này. Không dùng `--no-verify` để lách.

# Hard rule for every AI agent in this repo

NEVER create new Markdown files (`.md`, `.markdown`, `.mdx`). Write every report or summary as plain text in your reply. Exceptions: plan files (filename contains `plan`) and agent rule files (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `QWEN.md`). Editing existing `.md` files is allowed. A git pre-commit hook rejects violating commits; do not bypass it with `--no-verify`.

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

## Never delete automatically
- Patient records, uploads, masks, reviews, audit logs, secrets, DB files/sidecars or backups.
- Datasets/annotations/split manifests, model weights or selection/evaluation evidence.
- `.git`, environments, user documents, uncommitted work or other worktrees.
- Hidden panels, compatibility routes, migration history or patient-history modules solely because they lack a visible UI link.
- Deleted means deleted for files that are allowed to go: no renamed/archived copy kept "just in case".

## No backup or temp file clutter (hard rule)
- Do not create backup or temp copies (`*.bak`, `*.old`, `*.orig`, `*_backup*`, `*_copy*`, dated snapshots, scratch scripts/outputs) in the repo or `data/`. Edit in place; git is the undo.
- Temp files go in the session scratchpad or system temp, never in the workspace, and are removed before finishing.

## Verification
- Dependency groups: `requirements-runtime.txt` for serving, `requirements-training.txt` for research, `requirements.txt` for the full development environment.
- Python tests: `.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider <focused tests>`.
- `tests/conftest.py` redirects database/uploads/backups to a disposable temporary runtime before application imports.
- JS unit tests: `node --test <focused tests/*.mjs>`; syntax check: `npm run syntax-check`.
- Browser/write tests must use the isolated harness, never the operational workspace.
- Compare failures against the starting tree. Do not weaken tests or overwrite concurrent edits to make cleanup pass.

# Task routing (model yếu và model mạnh)

Phân loại task trước khi làm. Chỉ nạp skill/MCP/tài liệu khớp loại task.

| Loại task | Công cụ ưu tiên | Kiểm chứng bắt buộc |
| --- | --- | --- |
| Sửa code backend | codebase-memory, grep, Context7 (khi dùng thư viện) | pytest focused, syntax/import check |
| Sửa frontend | grep, Playwright plugin khi cần kiểm UI | node --test, npm run syntax-check, screenshot/E2E nếu đổi UI |
| Sửa lỗi | tái hiện lỗi trước, sau đó sửa | test tái hiện fail trước, pass sau; chạy test liên quan |
| API | đọc `backend/app/routers` | test router/contract |
| Database/migration | đọc schema, `mode=ro` | ràng buộc, migration thuận nghịch, không đụng DB live |
| AI/ML | script evaluation có sẵn | metrics tái lập, không rò rỉ split |
| Word/PowerPoint/draw.io | skill tương ứng, chỉ khi cần | render, kiểm tra nội dung/chồng lấn |
| Tra cứu/khảo sát | grep/glob, Explore | trích dẫn `path:line` |
| Quyết định nghiệp vụ, kiến trúc, lỗi khó | model mạnh hoặc hỏi người dùng | không tự quyết |

## Quy tắc task
- Mỗi task có một mục tiêu, đầu vào, đầu ra, danh sách file, tiêu chí nghiệm thu.
- Tối đa 1-5 file sửa mỗi task. Vượt quá thì tách task.
- Không đọc lại toàn bộ repo. Tìm theo symbol/đường dẫn trước, đọc đúng đoạn cần.
- Không nạp toàn bộ skill. Chỉ dùng skill khi task khớp mô tả của skill.
- Không sửa thứ không thuộc phạm vi task. Không tạo file, abstraction, framework dư thừa.
- Không dùng lời tự đánh giá làm bằng chứng. Chỉ báo PASS khi có output lệnh kiểm thử.

## Retry và dừng
- Sửa cùng một lỗi tối đa 3 lần. Sau 3 lần FAIL: đánh dấu BLOCKED, ghi bằng chứng, dừng vòng đó.
- Không lặp vô hạn. Không dùng model đắt hơn nếu chưa được cho phép.
- Blocker cần quyết định nghiệp vụ hoặc quyền truy cập: dừng và hỏi người dùng.

## Kiểm chứng độc lập
- Worker không tự xác nhận PASS. PASS là exit code 0 của lệnh verify đã định nghĩa trong task.
- Test bị fail: sửa code, không sửa test để qua, không hardcode kết quả.

## Checkpoint và phục hồi
- Trạng thái vận hành dài hạn nằm ngoài repo: `E:\AI-Core-state\UNet-Vinmec-KhoaLuan\` (TASKS.json, STATE.json, CHECKPOINT.json, LOCK.json).
- Sau mỗi task PASS: ghi checkpoint. Khi tiếp tục: đọc state trước, không làm lại task đã PASS nếu đầu vào không đổi.
- Quyết định đã xác minh và lỗi đã biết: lưu trong memory dir hiện có, không tạo file mới trong repo.

## Chống trùng lặp và vòng lặp
- Trước khi tạo hàm/file mới: tìm xem đã có chức năng tương tự chưa.
- Không sửa cùng một phạm vi song song với agent khác. Kiểm tra LOCK.json trước khi sửa.

## Không làm
- Không `git reset`, `git checkout -- <file>`, `git stash`, `git clean` trên thay đổi chưa commit của người dùng.
- Không commit, không xóa file ngoài phạm vi task. Không chạm dataset, DB live, model weights.
- Không báo "hoàn thành" khi chưa chạy kiểm chứng.
