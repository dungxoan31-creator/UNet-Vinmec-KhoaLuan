-- SQLite only. Restores the 26 views exactly as captured from the live database on 2026-11-23.
-- Run LAST, after every other down migration has restored tables and columns.
BEGIN IMMEDIATE;
CREATE VIEW "Bản thảo mặt nạ thủ công" AS
SELECT
    "id" AS "Mã bản thảo",
    "request_id" AS "Mã yêu cầu",
    "study_id" AS "Mã ca khám",
    "image_id" AS "Mã hình ảnh",
    "revision" AS "Phiên bản bản thảo",
    "expected_revision" AS "Phiên bản kỳ vọng",
    "actor_user_id" AS "Mã người thao tác",
    "provenance" AS "Nguồn gốc bản thảo",
    "mask_rle" AS "Mặt nạ RLE",
    "created_at" AS "Ngày tạo"
FROM "manual_mask_drafts";
CREATE VIEW "Bệnh nhân" AS
SELECT
    "id" AS "Mã hồ sơ bệnh nhân",
    "facility_id" AS "Mã cơ sở",
    "display_name" AS "Họ và tên",
    "birth_year" AS "Năm sinh",
    "version" AS "Phiên bản",
    "is_active" AS "Đang hoạt động",
    "created_at" AS "Ngày tạo",
    "updated_at" AS "Ngày cập nhật",
    "patient_code" AS "Mã bệnh nhân",
    "birth_date" AS "Ngày sinh",
    "nationality" AS "Quốc tịch",
    "phone" AS "Số điện thoại",
    "gender" AS "Giới tính",
    "national_id_hmac" AS "Mã băm số định danh",
    "received_by_id" AS "Mã người tiếp nhận"
FROM "patient_directory";
CREATE VIEW "Bệnh nhân ẩn danh" AS
SELECT
    "id" AS "Mã bệnh nhân ẩn danh",
    "anonymized_pid" AS "PID ẩn danh",
    "source_pid_hmac" AS "Mã băm HMAC PID nguồn",
    "pid_hmac_key_id" AS "Mã khóa HMAC",
    "age_bucket" AS "Nhóm tuổi",
    "menopausal_status" AS "Tình trạng mãn kinh",
    "created_at" AS "Ngày tạo",
    "legacy_source_pid_hmac" AS "Mã băm HMAC PID cũ",
    "pid_hmac_scope_version" AS "Phiên bản phạm vi HMAC",
    "facility_id" AS "Mã cơ sở"
FROM "patients";
CREATE VIEW "Bộ đếm số lượt khám" AS
SELECT
    "id" AS "Mã bộ đếm",
    "next_value" AS "Giá trị tiếp theo"
FROM "visit_number_sequences";
CREATE VIEW "Ca khám" AS
SELECT
    "id" AS "Mã ca khám",
    "patient_id" AS "Mã bệnh nhân ẩn danh",
    "visit_no" AS "Số thứ tự khám",
    "idempotency_key_digest" AS "Mã băm khóa idempotency",
    "idempotency_request_digest" AS "Mã băm yêu cầu idempotency",
    "study_date" AS "Ngày khám",
    "report_status" AS "Trạng thái báo cáo",
    "device_vendor" AS "Hãng máy siêu âm",
    "probe_type" AS "Loại đầu dò",
    "ovary_side" AS "Bên buồng trứng",
    "contralateral_status" AS "Trạng thái buồng trứng đối bên",
    "clinical_indication" AS "Chỉ định lâm sàng",
    "review_revision" AS "Phiên bản duyệt ca",
    "facility_id" AS "Mã cơ sở",
    "assignee_id" AS "Mã bác sĩ phụ trách",
    "created_at" AS "Ngày tạo",
    "patient_directory_id" AS "Mã hồ sơ bệnh nhân",
    "patient_age" AS "Tuổi bệnh nhân",
    "is_demo" AS "Là dữ liệu demo",
    "menopausal_status" AS "Tình trạng mãn kinh",
    "legacy_visit_id" AS "Mã lượt khám cũ",
    "legacy_visit_code" AS "Số lượt khám cũ",
    "legacy_visit_created_at" AS "Ngày tạo lượt khám cũ",
    "visit_updated_at" AS "Ngày cập nhật lượt khám",
    "status" AS "Trạng thái"
FROM "studies";
CREATE VIEW "Cơ sở y tế" AS
SELECT
    "id" AS "Mã cơ sở",
    "facility_code" AS "Mã viết tắt cơ sở",
    "name" AS "Tên cơ sở",
    "is_active" AS "Đang hoạt động",
    "config" AS "Cấu hình",
    "created_at" AS "Ngày tạo"
FROM "facilities";
CREATE VIEW "Cấp quyền người dùng" AS
SELECT
    "id" AS "Mã cấp quyền",
    "user_id" AS "Mã người dùng",
    "role" AS "Vai trò",
    "created_at" AS "Ngày tạo"
FROM "user_role_grants";
CREATE VIEW "Dự đoán AI" AS
SELECT
    "id" AS "Mã dự đoán",
    "image_id" AS "Mã hình ảnh",
    "model_version" AS "Phiên bản mô hình",
    "inference_time_ms" AS "Thời gian suy luận ms",
    "confidence_score" AS "Điểm tin cậy",
    "iqa_score" AS "Điểm chất lượng ảnh IQA",
    "raw_mask_rle" AS "Mặt nạ thô RLE",
    "measurements" AS "Thông số đo",
    "provenance_json" AS "Nguồn gốc mô hình",
    "uncertainty_map_png" AS "Bản đồ bất định PNG",
    "idempotency_key_digest" AS "Mã băm khóa idempotency",
    "idempotency_request_digest" AS "Mã băm yêu cầu idempotency",
    "response_extras_json" AS "Thông tin bổ sung",
    "created_at" AS "Ngày tạo"
FROM "predictions";
CREATE VIEW "Giới hạn lượt xác thực" AS
SELECT
    "subject_key" AS "Khóa chủ thể",
    "window_started_at" AS "Thời điểm bắt đầu cửa sổ",
    "attempt_count" AS "Số lần thử"
FROM "auth_rate_limits";
CREATE VIEW "Hàng đợi học chủ động" AS
SELECT
    "review_id" AS "Mã đánh giá",
    "sample" AS "Mẫu dữ liệu",
    "created_at" AS "Ngày tạo"
FROM "active_learning_queue";
CREATE VIEW "Hình ảnh siêu âm" AS
SELECT
    "id" AS "Mã hình ảnh",
    "study_id" AS "Mã ca khám",
    "filename" AS "Tên tệp ảnh",
    "laterality" AS "Bên của ảnh",
    "raw_path" AS "Đường dẫn tệp gốc",
    "source_content_sha256" AS "Mã băm SHA-256 nội dung gốc",
    "upload_idempotency_key_digest" AS "Mã băm khóa idempotency tải lên",
    "upload_idempotency_request_digest" AS "Mã băm yêu cầu idempotency tải lên",
    "quality_status" AS "Trạng thái chất lượng ảnh",
    "quality_reason" AS "Lý do chất lượng",
    "replaces_image_id" AS "Mã hình ảnh được thay thế",
    "width" AS "Chiều rộng pixel",
    "height" AS "Chiều cao pixel",
    "pixel_spacing_mm" AS "Khoảng cách điểm ảnh mm",
    "calibration_source" AS "Nguồn hiệu chuẩn",
    "is_empty_mask" AS "Mặt nạ rỗng",
    "dataset_split" AS "Tập dữ liệu",
    "created_at" AS "Ngày tạo"
FROM "images";
CREATE VIEW "Khóa truy cập ca khám" AS
SELECT
    "study_id" AS "Mã ca khám",
    "owner_user_id" AS "Mã người giữ khóa",
    "tab_id" AS "Mã tab trình duyệt",
    "page_instance_id" AS "Mã phiên trang",
    "token_hash" AS "Mã băm token",
    "acquired_at" AS "Thời điểm nhận khóa",
    "expires_at" AS "Thời điểm hết hạn"
FROM "case_leases";
CREATE VIEW "Liên kết Google chờ duyệt" AS
SELECT
    "id" AS "Mã liên kết",
    "user_id" AS "Mã người dùng",
    "google_subject" AS "Định danh Google",
    "email" AS "Email",
    "status" AS "Trạng thái",
    "created_at" AS "Ngày tạo",
    "reviewed_at" AS "Thời điểm duyệt",
    "reviewed_by_user_id" AS "Mã người duyệt"
FROM "pending_google_identity_links";
CREATE VIEW "Lô phân vùng tổn thương" AS
SELECT
    "request_id" AS "Mã yêu cầu phân vùng",
    "study_id" AS "Mã ca khám",
    "image_id" AS "Mã hình ảnh",
    "review_id" AS "Mã đánh giá",
    "actor_id" AS "Mã người thao tác",
    "request_hash" AS "Mã băm yêu cầu",
    "review_revision" AS "Phiên bản duyệt ca",
    "response_json" AS "Nội dung phản hồi",
    "created_at" AS "Ngày tạo"
FROM "region_assignment_batches";
CREATE VIEW "Lô xác nhận đánh giá" AS
SELECT
    "id" AS "Mã lô đánh giá",
    "request_id" AS "Mã yêu cầu",
    "actor_id" AS "Mã người thao tác",
    "study_id" AS "Mã ca khám",
    "request_hash" AS "Mã băm yêu cầu",
    "response_json" AS "Nội dung phản hồi",
    "created_at" AS "Ngày tạo"
FROM "review_batches";
CREATE VIEW "Người dùng" AS
SELECT
    "id" AS "Mã người dùng",
    "username" AS "Tên đăng nhập",
    "email" AS "Email",
    "email_verified" AS "Email đã xác thực",
    "full_name" AS "Họ và tên",
    "role" AS "Vai trò",
    "department" AS "Khoa phòng",
    "title" AS "Tiêu đề",
    "hospital" AS "Bệnh viện",
    "facility_id" AS "Mã cơ sở",
    "avatar" AS "Ảnh đại diện",
    "is_active" AS "Đang hoạt động",
    "must_change_password" AS "Phải đổi mật khẩu",
    "token_version" AS "Phiên bản token",
    "tokens_revoked_at" AS "Thời điểm thu hồi token",
    "created_at" AS "Ngày tạo",
    "is_global_admin" AS "Là quản trị viên toàn cục",
    "google_subject" AS "Định danh Google"
FROM "users";
CREATE VIEW "Nhật ký kiểm toán" AS
SELECT
    "id" AS "Mã nhật ký",
    "entity_name" AS "Tên thực thể",
    "entity_id" AS "Mã thực thể",
    "action_type" AS "Loại hành động",
    "actor_id" AS "Mã người thao tác",
    "details" AS "Chi tiết thao tác",
    "timestamp" AS "Thời gian ghi nhận"
FROM "audit_logs";
CREATE VIEW "Phiên làm việc HITL" AS
SELECT
    "id" AS "Mã phiên HITL",
    "study_id" AS "Mã ca khám",
    "actor_id" AS "Mã người thao tác",
    "participant_code" AS "Mã người tham gia",
    "participant_role" AS "Vai trò người tham gia",
    "data_origin" AS "Nguồn gốc dữ liệu",
    "status" AS "Trạng thái",
    "review_batch_id" AS "Mã lô đánh giá",
    "created_at" AS "Ngày tạo",
    "completed_at" AS "Thời điểm hoàn thành"
FROM "hitl_sessions";
CREATE VIEW "Sự kiện HITL" AS
SELECT
    "id" AS "Mã bản ghi sự kiện",
    "event_id" AS "Mã sự kiện",
    "session_id" AS "Mã phiên HITL",
    "task_id" AS "Mã nhiệm vụ HITL",
    "image_id" AS "Mã hình ảnh",
    "prediction_id" AS "Mã dự đoán",
    "seq" AS "Số thứ tự",
    "event_type" AS "Loại sự kiện",
    "client_utc" AS "Thời gian máy khách UTC",
    "elapsed_ms" AS "Thời gian trôi qua ms",
    "session_elapsed_ms" AS "Thời gian phiên trôi qua ms",
    "payload_hash" AS "Mã băm payload",
    "payload" AS "Dữ liệu payload",
    "actor_id" AS "Mã người thao tác",
    "received_at" AS "Thời điểm tiếp nhận"
FROM "hitl_events";
CREATE VIEW "Sự kiện giao diện" AS
SELECT
    "id" AS "Mã sự kiện giao diện",
    "case_id" AS "Mã ca khám",
    "user_id" AS "Mã người dùng",
    "event_type" AS "Loại sự kiện",
    "payload_json" AS "Dữ liệu payload",
    "t_ms" AS "Thời điểm t ms",
    "created_at" AS "Ngày tạo"
FROM "ui_events";
CREATE VIEW "Sự kiện thước đo vùng" AS
SELECT
    "request_id" AS "Mã sự kiện thước đo",
    "assignment_request_id" AS "Mã yêu cầu phân vùng",
    "study_id" AS "Mã ca khám",
    "image_id" AS "Mã hình ảnh",
    "review_id" AS "Mã đánh giá",
    "region_id" AS "Mã vùng tổn thương",
    "review_revision" AS "Phiên bản duyệt ca",
    "mask_sha256" AS "Mã băm SHA-256 mặt nạ",
    "label" AS "Nhãn thước đo",
    "measurement_revision" AS "Phiên bản số đo",
    "coordinate_space" AS "Không gian tọa độ",
    "points_json" AS "Tọa độ điểm đo",
    "source_width" AS "Chiều rộng gốc",
    "source_height" AS "Chiều cao gốc",
    "diameter_px" AS "Đường kính pixel",
    "diameter_mm" AS "Đường kính mm",
    "pixel_spacing_mm" AS "Khoảng cách điểm ảnh mm",
    "calibration_source" AS "Nguồn hiệu chuẩn",
    "calibration_hash" AS "Mã băm hiệu chuẩn",
    "actor_id" AS "Mã người thao tác",
    "request_hash" AS "Mã băm yêu cầu",
    "created_at" AS "Ngày tạo"
FROM "region_caliper_events";
CREATE VIEW "Thông báo" AS
SELECT
    "id" AS "Mã thông báo",
    "recipient_id" AS "Mã người nhận",
    "facility_id" AS "Mã cơ sở",
    "study_id" AS "Mã ca khám",
    "event_type" AS "Loại sự kiện",
    "title" AS "Tiêu đề",
    "message" AS "Nội dung",
    "is_read" AS "Đã đọc",
    "read_at" AS "Thời điểm đọc",
    "created_at" AS "Ngày tạo",
    "dedup_key" AS "Khóa chống trùng lặp"
FROM "notifications";
CREATE VIEW "Tệp chờ xóa" AS
SELECT
    "id" AS "Mã yêu cầu xóa",
    "relative_path" AS "Đường dẫn tương đối",
    "created_at" AS "Ngày tạo"
FROM "pending_file_deletions";
CREATE VIEW "Đánh giá CDSS theo vùng" AS
SELECT
    "request_id" AS "Mã đánh giá CDSS",
    "assignment_request_id" AS "Mã yêu cầu phân vùng",
    "study_id" AS "Mã ca khám",
    "image_id" AS "Mã hình ảnh",
    "review_id" AS "Mã đánh giá",
    "region_id" AS "Mã vùng tổn thương",
    "review_revision" AS "Phiên bản duyệt ca",
    "mask_sha256" AS "Mã băm SHA-256 mặt nạ",
    "assessment_revision" AS "Phiên bản đánh giá CDSS",
    "vision_findings_json" AS "Dấu hiệu hình ảnh",
    "patient_context_json" AS "Bối cảnh bệnh nhân",
    "source_caliper_event_id" AS "Mã sự kiện thước đo nguồn",
    "source_caliper_revision" AS "Phiên bản thước đo nguồn",
    "result_json" AS "Kết quả CDSS",
    "actor_id" AS "Mã người thao tác",
    "request_hash" AS "Mã băm yêu cầu",
    "created_at" AS "Ngày tạo"
FROM "region_cdss_assessments";
CREATE VIEW "Đánh giá của bác sĩ" AS
SELECT
    "id" AS "Mã đánh giá",
    "image_id" AS "Mã hình ảnh",
    "prediction_id" AS "Mã dự đoán",
    "doctor_id" AS "Mã bác sĩ",
    "doctor_action" AS "Hành động bác sĩ",
    "verified_mask_rle" AS "Mặt nạ đã xác nhận RLE",
    "max_diameter_mm" AS "Đường kính lớn nhất mm",
    "ortho_diameter_mm" AS "Đường kính trực giao mm",
    "total_area_cm2" AS "Tổng diện tích cm2",
    "lesion_type" AS "Loại tổn thương",
    "clinical_notes" AS "Ghi chú lâm sàng",
    "time_spent_seconds" AS "Thời gian đánh giá giây",
    "hitl_feedback" AS "Phản hồi HITL",
    "is_official_ground_truth" AS "Là ground truth chính thức",
    "created_at" AS "Ngày tạo",
    "ground_truth_confirmed_by" AS "Mã người xác nhận ground truth",
    "ground_truth_confirmed_at" AS "Thời điểm xác nhận ground truth",
    "ground_truth_mask_sha256" AS "Mã băm mặt nạ ground truth"
FROM "reviews";
CREATE VIEW nguoi_dung AS
SELECT
    id AS ma_nguoi_dung,
    username AS ten_dang_nhap,
    email AS thu_dien_tu,
    full_name AS ho_va_ten,
    role AS vai_tro,
    department AS khoa_phong,
    hospital AS benh_vien,
    is_active AS dang_hoat_dong,
    created_at AS thoi_diem_tao
FROM users;
COMMIT;
