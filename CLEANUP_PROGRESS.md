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
- Tám `ERROR` không nằm trong failure sets: `tests/e2e/test_e2e_workflow.py::TestE2EWorkflow::test_step2_clinical_intake` đến `test_step9_multifacility_isolation`. Bước 2 gửi `indication`, trong khi schema hiện hành chỉ nhận `clinical_notes`; fixture setup lỗi rồi chặn các bước phụ thuộc. Không nới kiểm tra ảnh để chiều theo fixture upload giả.
- Parent migration commit `7cd8371` là `8f3f2ecde3d2ab380894f72b966e5f5d0e4a79a5`; pytest ở đó exit 4 do import thiếu `patient_display_id` trong service.
- Commit checkpoint trước: `c3d1b60f37721b094bd0cb130d5dbc7f722ddfb7` (`test(baseline): record unresolved baseline mismatch`). Commit vá B: chờ tạo sau khi chốt các file được stage.

### Cần người quyết định

- E2E pytest wrapper dùng hợp đồng cũ (`indication`, lease dưới `/api/cases/{id}/lease`, upload dưới `/api/cases/{id}/images`) trong khi API hiện hành dùng `clinical_notes`, `/api/workspace/cases/{id}/lease` và `/api/upload` với `study_id` multipart. Cần xác định có nâng cấp test wrapper hay bổ sung các alias tương thích; không chấp nhận ảnh giả không giải mã được.

## Mục C–F — Chưa có nội dung trong prompt nhận được

## Việc tiếp theo

Đọc nội dung mục C–F nếu được cung cấp; tiếp tục từ mục chưa hoàn thành và giữ nguyên các kết quả B ở trên.
