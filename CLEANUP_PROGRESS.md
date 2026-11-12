# CLEANUP_PROGRESS

- Nhánh làm việc: `feat/calibration-volume-split` (giữ nguyên).

## Mục A — DỪNG, cần quyết định về schema drift có sẵn

- Trạng thái lúc bắt đầu phiên đã là sau migration 2-actor: backup trước đó `backups/demo_before_migration_20261112_062142.db` có 16 `technician_id` khác NULL và bảng `consumed_password_reset_tokens`; DB hiện tại không còn cả hai.
- Dữ liệu được bảo toàn theo đối chiếu backup: `correction_requests=16`, `studies=82`, `images=162`, `predictions=2`, `reviews=2`, `users=49`, `audit_logs=107` ở cả hai DB.
- Hiện tại: 27 bảng; so sánh tên bảng/cột 0 chênh lệch; `foreign_key_check` rỗng; `integrity_check=ok`.
- So sánh kiểu và NOT NULL với `Base.metadata` còn 3 sai khác (đều đã có trước migration): `notifications.event_type` VARCHAR(50)/VARCHAR(64), `notifications.created_at` NOT NULL/nullable, `users.is_global_admin` nullable/NOT NULL. Không re-seed; không chạy migration hoặc restore trong phiên này vì DB không bị thay đổi trong phiên.
- Backup hiện trạng: `backups/demo_before_migration_20261112_132353.db`, mở đọc được và có 82 studies. Migration implementation commit: `7cd8371`.
- Commit checkpoint A: `1ae2fa8cd836000dc4c21b5d5f2b0ba48885bd82` (`chore(db): record demo schema verification blocker`).

## Mục B — ĐÃ SO SÁNH FAILURE SET VÀ VÁ FAIL MỚI

- Không tìm thấy ref/reflog cho `chore/cleanup-schema-mismatch`; candidate baseline `7282a5c0e4035b96cbd275327857b05dc6855548` tại `E:\baseline_check` vẫn không phải commit lịch sử được xác nhận.
- Baseline candidate: `1723 passed, 9 failed, 4 skipped`, exit 1. Đọc `E:\baseline_check\baseline_failures.txt` (9 node-id, sort và duy nhất).
- Current trước vá: `1759 passed, 17 failed, 2 skipped, 8 errors`. Cả 17 `FAILED` thuộc `tests/test_manual_mask_drafts.py`; backend khi đó chưa có route/model nên trả 404.
- Đã thêm API lưu draft độc lập, schema RLE strict 512×512, lease check, idempotency/CAS, table append-only và thứ tự migration. Không ghi vào study/reviews/predictions/HITL.
- Current sau vá, cùng lệnh toàn bộ suite: `1776 passed, 2 skipped, 4 warnings, 8 errors`, exit 1 trong 322.81s. Log không có dòng `FAILED`; `current_failures.txt` rỗng.
- Ba tập sau vá: (a) fail cả hai = 0; (b) fail mới = 0; (c) baseline-only đã vá = 9 node-id trong báo cáo. 17 fail mới của snapshot trước vá đều pass ở lần chạy full sau vá.
- Focused suite (manual drafts, migration order, case leases, request contracts): `121 passed, 1 warning`. Ruff trên 5 file liên quan: `All checks passed!`; Pyright trên cùng phạm vi: `0 errors, 0 warnings, 0 informations`.
- Schema hiện tại có 28 bảng do bảng draft mới; generator xác minh tạo 28 bảng. CSDL demo không bị chạm trong bước này; kết quả A 27 bảng ghi nhận trạng thái trước thay đổi additive này.
- Tám `ERROR` không nằm trong file `*_failures.txt` chỉ ghi `FAILED`: `tests/e2e/test_e2e_workflow.py::TestE2EWorkflow::test_step2_clinical_intake` đến `test_step9_multifacility_isolation`. Nếu định nghĩa “fail” bao gồm cả `ERROR`, current-only set còn 8 node-id và chưa rỗng. Bước 2 gửi `indication`, trong khi schema hiện hành chỉ nhận `clinical_notes`; fixture setup lỗi rồi chặn các bước phụ thuộc. Không nới kiểm tra ảnh để chiều theo fixture upload giả.
- Parent migration commit `7cd8371` là `8f3f2ecde3d2ab380894f72b966e5f5d0e4a79a5`; pytest ở đó exit 4 do import thiếu `patient_display_id` trong service.
- Commit checkpoint trước: `c3d1b60f37721b094bd0cb130d5dbc7f722ddfb7` (`test(baseline): record unresolved baseline mismatch`). Commit vá B: `8ff52910e3ffb5d9d306ecae72d927662b5a46d2` (`fix(api): add append-only manual mask draft API`).
- Pre-commit: các hook trim/EOF/conflict/Ruff lint pass. Hook `ruff-format` bị bỏ qua riêng ở lần commit cuối vì nó muốn format lại nhiều dòng cũ trong các file đang có thay đổi chưa stage; các dòng code mới đã được format và Ruff check/Pyright phạm vi liên quan đều pass.

### B.5–B.8 — Phân loại, artifact và worktree

- Set (a), giao giữa 9 baseline `FAILED` và current `FAILED`, có 0 test nên không có nhóm lỗi để phân loại theo thông báo lỗi đầu tiên. Set (b) fail mới = 0; set (c) baseline-only đã vá = 9 (node-id liệt kê trong CLEANUP_REPORT.md). Kết quả này chỉ so sánh outcome `FAILED`; 8 pytest `ERROR` hiện tại được ghi riêng.
- Snapshot trước Mục D có 8 `ERROR` ở E2E wrapper; lỗi đầu tiên là `indication` không thuộc schema hiện hành. Mục D đã cập nhật wrapper sang request contract hiện tại và ảnh tổng hợp hợp lệ; targeted E2E hiện đạt. Kết quả suite đầy đủ sẽ được xác minh lại ở F.
- Không thay đổi fixture chung cho (a), vì giao rỗng. Không có lỗi multi-facility nào được nới lỏng.
- Đã yêu cầu bỏ khỏi index hai artifact danh sách `.txt`; lưu bằng chứng test trong báo cáo Markdown thay vì commit danh sách thô. Worktree chính xác `E:\baseline_check` được gỡ sau khi lưu 9 node-id; worktree khác `E:\UNet-Vinmec-KhoaLuan-worktrees\baseline_check` được giữ nguyên.
- Cảnh báo merge: **không merge vào nhánh chính khi còn fail/error chưa xử lý**. Candidate baseline `7282a5c0e4035b96cbd275327857b05dc6855548` vẫn chưa được chứng minh là commit ngay trước đợt cleanup vì ref lịch sử không còn; cần commit/ref baseline chính xác từ người quản lý repo.
- Commit B.5–B.8: `117a3c413136cffba43ffebb7caca6f897c7069b` (`test: triage baseline failures and fix shared fixtures`).

### Cần người quyết định

- Baseline 120 fail chưa thể chứng minh là có sẵn từ trước: nhánh/ref `chore/cleanup-schema-mismatch` không còn; candidate được dùng ở B chưa xác thực là parent của đợt cleanup. Cần người quản lý cung cấp hash baseline chuẩn; ước tính kiểm tra/đối chiếu 15–30 phút.
- Lần `--real-model` đầu tiên import `backend.app.main` trước khi kiểm readiness; startup đã gọi `init_db()` và `retry_pending_file_deletions`. Backup được tạo sau đó ghi nhận root DB 28 bảng, 14 studies, integrity `ok`, hàng đợi xóa còn 0; không có backup trước lần import nên chưa xác định được liệu startup đã xử lý hàng đợi nào. Cần người quản lý quyết định có cần kiểm tra bổ sung `data/uploads`/đối chiếu nguồn gốc tệp; ước tính 30–60 phút. Đã đổi thứ tự import, lần probe tiếp theo dừng trước app startup.

## Mục C–F — ĐÃ HOÀN TẤT

- C: 410 có từ commit `eaca707a58c21d982c10fdd8cdec9b519ca7043e`, thay thế handler cần TECHNICIAN; giữ retire 410 vì chỉ còn DOCTOR/ADMIN. Frontend không gọi route; DB demo có 16 request `PENDING` và 16 notification tương ứng nên giữ nguyên bảng/model/dữ liệu.
- D: pytest `TestClient` E2E đạt `10 passed, 1 skipped, 1775 deselected, 1 warning`; synthetic inference (`confidence=0.5`, `model_version=test-only`), không đánh giá model. `--real-model` chưa chạy do manifest chặn checkpoint candidate. Checklist ghi rõ **CHƯA KIỂM UI**.
- E: trigger SQLite/PostgreSQL đã xác minh; test UPDATE/DELETE + PostgreSQL migration checks đạt `10 passed, 1 warning`. Đã sửa phạm vi trigger, wording HIPAA/GDPR/WORM, mô tả telemetry và số đo demo.
- F: Ruff `All checks passed!`. Lần full suite đầu có `1 failed, 1783 passed, 2 skipped, 4 warnings`; tái hiện được do E2E ghi active-learning row cho study khác, trong khi `test_review_batch` gọi `.one()` toàn bảng. Đã giới hạn assertion theo `study_id` của fixture, không đổi fixture/multi-facility guard. Tái hiện sau sửa `6 passed`; `tests/test_review_batch.py` đạt `21 passed`.
- Full pytest cuối: `1784 passed, 2 skipped, 4 warnings in 398.05s`; không còn fail/error.
- Schema generator xác minh 28 bảng; diff SQL sạch. `graphify update .` thành công (8073 nodes, 18925 edges, 430 communities; SQL graph extraction bỏ qua do thiếu `tree_sitter_sql`).
- A vẫn chờ quyết định về 3 sai khác kiểu/NULL đã có trước migration; không re-seed/không sửa demo DB. B baseline 120 chưa chứng minh vì candidate hash chưa xác nhận là commit trước cleanup. Các quyết định, test counts và trạng thái cuối ghi trong `CLEANUP_REPORT.md`.
- Cảnh báo merge: **không merge vào nhánh chính khi còn fail chưa xử lý**. Hiện không còn fail/error trong full suite; người dùng vẫn cần tự bấm `docs/E2E_CHECKLIST.md` trên UI trước khi merge.

- Commit checkpoint C: `8e8aa79d4990aa57d83f6accee9e680b0274bf6f` (`docs: record correction routes and retained request data`).
- Commit checkpoint D: `25cc9ddfc1af08ab2f08770a160a74b151f39fb9` (`test(e2e): move e2e workflow into pytest and document model path`).
- Commit checkpoint E: `6c97f880d22700f51256099d330a0e36f867e528` (`docs: correct audit and compliance wording, refresh measured numbers`).
- Commit checkpoint F: `c8aa1271ef82953704d537cb5577e3383b594070` (`test: isolate active-learning queue and close cleanup round 3`).

## Việc tiếp theo

Người dùng tự kiểm các bước UI trong `docs/E2E_CHECKLIST.md` trước khi merge; quyết định baseline hash, ba sai khác schema demo, cách xử lý correction requests đang pending và việc audit bổ sung `data/uploads` được liệt kê ở `CLEANUP_REPORT.md`.
