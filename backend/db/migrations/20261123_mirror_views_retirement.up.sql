-- SQLite only. Step 1 of 8: run FIRST (before 20261117_image_content_index).
-- Retires 25 Vietnamese mirror views (one per table, 1:1 column renames) and nguoi_dung (exposes user e-mail).
-- No application, script, test or document reads them; they were created outside the repository.
-- Three of them reference retired objects and would block ALTER TABLE ... DROP COLUMN.
-- Canonical business views are rebuilt by 20261123_canonical_views (step 8).
-- Requires explicit approval, stopped workers and a verified backup. Offline-only.
BEGIN IMMEDIATE;
DROP VIEW "Bản thảo mặt nạ thủ công";
DROP VIEW "Bệnh nhân";
DROP VIEW "Bệnh nhân ẩn danh";
DROP VIEW "Bộ đếm số lượt khám";
DROP VIEW "Ca khám";
DROP VIEW "Cơ sở y tế";
DROP VIEW "Cấp quyền người dùng";
DROP VIEW "Dự đoán AI";
DROP VIEW "Giới hạn lượt xác thực";
DROP VIEW "Hàng đợi học chủ động";
DROP VIEW "Hình ảnh siêu âm";
DROP VIEW "Khóa truy cập ca khám";
DROP VIEW "Liên kết Google chờ duyệt";
DROP VIEW "Lô phân vùng tổn thương";
DROP VIEW "Lô xác nhận đánh giá";
DROP VIEW "Người dùng";
DROP VIEW "Nhật ký kiểm toán";
DROP VIEW "Phiên làm việc HITL";
DROP VIEW "Sự kiện HITL";
DROP VIEW "Sự kiện giao diện";
DROP VIEW "Sự kiện thước đo vùng";
DROP VIEW "Thông báo";
DROP VIEW "Tệp chờ xóa";
DROP VIEW "Đánh giá CDSS theo vùng";
DROP VIEW "Đánh giá của bác sĩ";
DROP VIEW "nguoi_dung";
COMMIT;
