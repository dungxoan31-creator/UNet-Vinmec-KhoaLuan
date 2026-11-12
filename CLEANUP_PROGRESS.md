# CLEANUP_PROGRESS

- Nhánh làm việc: `feat/calibration-volume-split` (giữ nguyên).

## Mục A — DỪNG, cần quyết định về schema drift có sẵn

- Trạng thái lúc bắt đầu phiên đã là sau migration 2-actor: backup trước đó `backups/demo_before_migration_20261112_062142.db` có 16 `technician_id` khác NULL và bảng `consumed_password_reset_tokens`; DB hiện tại không còn cả hai.
- Dữ liệu được bảo toàn theo đối chiếu backup: `correction_requests=16`, `studies=82`, `images=162`, `predictions=2`, `reviews=2`, `users=49`, `audit_logs=107` ở cả hai DB.
- Hiện tại: 27 bảng; so sánh tên bảng/cột 0 chênh lệch; `foreign_key_check` rỗng; `integrity_check=ok`.
- So sánh kiểu và NOT NULL với `Base.metadata` còn 3 sai khác (đều đã có trước migration): `notifications.event_type` VARCHAR(50)/VARCHAR(64), `notifications.created_at` NOT NULL/nullable, `users.is_global_admin` nullable/NOT NULL. Vì bước A yêu cầu 0 chênh lệch, dừng tại đây; chưa sửa schema ngoài migration đã chỉ định. Không re-seed; không chạy migration hoặc restore trong phiên này vì DB không bị thay đổi trong phiên.
- Backup an toàn tạo trong phiên: `backups/demo_before_migration_20261112_132353.db`, mở đọc được và có 82 studies. Commit migration implementation liên quan: `7cd8371`.
- Commit checkpoint/báo cáo A: sẽ được cập nhật sau khi commit.

## Mục B — Chưa tiếp tục

Có commit `eaca707` và artifacts baseline, nhưng chưa xác minh độc lập vì mục A dừng theo tiêu chí mismatch.

## Mục C–F — Chưa có nội dung trong prompt nhận được

## Việc tiếp theo

Cần quyết định có tạo migration riêng cho ba sai khác schema đã tồn tại trước mục A hay không. Sau khi xử lý mục A, tiếp tục xác minh mục B; cần nội dung các mục C–F để thực hiện.
