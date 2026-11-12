# CLEANUP_PROGRESS

- Nhánh làm việc: `feat/calibration-volume-split` (giữ nguyên).

## Mục A — DỪNG, cần quyết định về schema drift có sẵn

- Trạng thái lúc bắt đầu phiên đã là sau migration 2-actor: backup trước đó `backups/demo_before_migration_20261112_062142.db` có 16 `technician_id` khác NULL và bảng `consumed_password_reset_tokens`; DB hiện tại không còn cả hai.
- Dữ liệu được bảo toàn theo đối chiếu backup: `correction_requests=16`, `studies=82`, `images=162`, `predictions=2`, `reviews=2`, `users=49`, `audit_logs=107` ở cả hai DB.
- Hiện tại: 27 bảng; so sánh tên bảng/cột 0 chênh lệch; `foreign_key_check` rỗng; `integrity_check=ok`.
- So sánh kiểu và NOT NULL với `Base.metadata` còn 3 sai khác (đều đã có trước migration): `notifications.event_type` VARCHAR(50)/VARCHAR(64), `notifications.created_at` NOT NULL/nullable, `users.is_global_admin` nullable/NOT NULL. Không re-seed; không chạy migration hoặc restore trong phiên này vì DB không bị thay đổi trong phiên.
- Backup hiện trạng: `backups/demo_before_migration_20261112_132353.db`, mở đọc được và có 82 studies. Migration implementation commit: `7cd8371`.
- Commit checkpoint A: `1ae2fa8cd836000dc4c21b5d5f2b0ba48885bd82` (`chore(db): record demo schema verification blocker`).

## Mục B — CHƯA THỂ XÁC NHẬN TUYÊN BỐ BASELINE

- Không tìm thấy ref/reflog cho `chore/cleanup-schema-mismatch`; commit ngay trước nhánh đó chưa được xác định chắc chắn.
- Baseline candidate `7282a5c0e4035b96cbd275327857b05dc6855548`, chạy bằng Python repo chính tại `E:\baseline_check`: `1723 passed, 9 failed, 4 skipped`, exit 1. `baseline_failures.txt` có 9 node-id, sort và duy nhất.
- Checkout hiện tại, cùng lệnh, exit 1: `1759 passed, 17 failed, 2 skipped, 8 errors`. `current_failures.txt` có 17 node-id `FAILED`, sort và duy nhất.
- So sánh candidate baseline với current: overlap 0, current-only 17, baseline-only 9. Chưa chứng minh các lỗi hiện tại có sẵn. Pytest báo 8 errors nhưng `-rf` không liệt kê node-id errors trong artifact.
- Parent migration commit `7cd8371` là `8f3f2ecde3d2ab380894f72b966e5f5d0e4a79a5`; pytest ở đó exit 4 do import thiếu `patient_display_id` trong service.
- Commit checkpoint B: pending; cần xác định đúng baseline commit trước khi chốt hạng mục.

## Mục C–F — Chưa có nội dung trong prompt nhận được

## Việc tiếp theo

Cần xác nhận commit trước `chore/cleanup-schema-mismatch` (hoặc cho phép dùng baseline khác). Sau đó hoàn tất B; cần nội dung các mục C–F để tiếp tục.
