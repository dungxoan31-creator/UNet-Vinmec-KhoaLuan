# Gộp lượt khám vào ca siêu âm

Mỗi bản ghi `studies` đại diện cho một lượt khám. API cấp `studies.visit_no` khi tạo ca và tái sử dụng ca đó khi tải thêm ảnh hoặc lưu kết quả. Phân công, hồ sơ hành chính, định danh bệnh nhân giả danh hóa và mã cơ sở vẫn thuộc ca.

Migration giữ nguyên `studies.id` và `visit_no`, chuyển ID và mã Visit cũ sang `legacy_visit_id` và `legacy_visit_code`, rồi bỏ khóa ngoại `studies.visit_id` và bảng `visits`. Mốc tạo và cập nhật cũ cũng được chuyển. Trạng thái khóa cũ được đưa về `studies.status`.

`POST /visits` và `POST /api/v1/visits` tạo ca `PENDING` chưa có ảnh khi bên gọi gửi yêu cầu mà thiếu `study_id`. Khi đã có `study_id`, API dùng lại ca đó sau khi kiểm tra quyền và định danh bệnh nhân. Các API đọc và khóa chấp nhận số Visit lẫn mã cũ. Thao tác khóa dùng chung quy tắc của `POST /api/cases/{study_id}/lock`.

Dừng các máy chủ phiên bản cũ trước khi nâng cấp. Sao lưu nhất quán DB SQLite bằng `Connection.backup()` theo quy trình vận hành. Khi khởi động, migration dừng nếu gặp lượt chưa liên kết, lượt liên kết nhiều ca, dữ liệu cơ sở hoặc bệnh nhân mâu thuẫn, hoặc trạng thái hoàn tất không thể ánh xạ. Một lần chạy thất bại sẽ rollback giao dịch gộp.

Bước preflight dừng trước khi thay đổi bảng nếu `visits` có cột ngoài schema lịch sử, trạng thái ngoài tập `ACTIVE`, `COMPLETED`, `LOCKED` hoặc mã cũ trùng Visit No của ca khác. Đối soát các giá trị đó trước khi chạy lại.

Để kiểm tra sau nâng cấp, đối chiếu mã Visit, mã cũ, số lượng các bảng còn lại, `PRAGMA foreign_key_check` và `PRAGMA integrity_check`. Nếu phải quay lại sau khi đã mở hệ thống cho người dùng, bảo toàn mọi ghi mới trước khi khôi phục DB và phiên bản ứng dụng trước nâng cấp.
