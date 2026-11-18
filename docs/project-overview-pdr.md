# Tổng quan dự án và Product Definition

## Bối cảnh

Đề tài xây dựng workstation nghiên cứu hỗ trợ phân đoạn siêu âm buồng trứng và rà soát Human-in-the-Loop. Hệ thống được định vị RUO; hiện không có bằng chứng trong repository để tuyên bố clinical validation hoặc triển khai lâm sàng. `SYSTEM_SPECIFICATION.md` là bản dự thảo BLOCKED FOR SIGN-OFF.

## Mục tiêu sản phẩm

1. Tiếp nhận ảnh và metadata theo quy trình có kiểm soát quyền.
2. Sinh mask phân đoạn và phép đo hình học 2D có provenance rõ ràng.
3. Cho phép bác sĩ xem/chỉnh sửa kết quả trên workstation HITL.
4. Cung cấp logic rule nghiên cứu có input, giới hạn và version minh bạch; không tự đưa ra chẩn đoán.
5. Hỗ trợ nghiên cứu mô hình theo quy trình dữ liệu có kiểm tra và báo cáo giới hạn bằng chứng.

## Người dùng và quyền mục tiêu

- `DOCTOR`: tiếp nhận ca, nạp ảnh, rà soát mask, đo đạc và xác nhận thông tin chuyên môn trong phạm vi được cấp.
- `ADMIN`: quản trị tài khoản, cơ sở và cấu hình; không sửa đánh giá lâm sàng thay bác sĩ.
- Nhà nghiên cứu và hội đồng chuyên môn là stakeholder, không phải role đăng nhập bổ sung.

Backend và frontend hiện chỉ cấp quyền cho `DOCTOR`/`ADMIN`; tài khoản role legacy bị từ chối ở login và token authorization. Bản ghi legacy được giữ nguyên, chưa có kế hoạch chuyển/xóa dữ liệu được phê duyệt. Không sinh patient ID giả.

## Phạm vi

**Trong phạm vi mục tiêu:**

- API và giao diện workstation cho case, ảnh, inference draft và HITL review.
- Letterbox 512×512; huấn luyện phân đoạn theo Combo Loss Dice+BCE.
- Tách dữ liệu image-level có SHA-256 dedup; ghi rõ patient-level independence chưa xác minh.
- Đo mm chỉ khi calibration/spacing hợp lệ và có provenance.
- Nền tảng CDSS deterministic RUO dựa trên input bác sĩ, sau khi phiên bản rule và phê duyệt chuyên môn được chốt.

**Ngoài phạm vi hiện tại:**

- Chẩn đoán mô bệnh học, khuyến nghị điều trị hoặc tự động kết luận lành/ác.
- Báo cáo lâm sàng chính thức; endpoint hiện khóa HTTP 501.
- Tuyên bố clinical performance hoặc patient-level independence từ metric image-level.
- Bật research export khi consent, approval và de-identification chưa thể xác minh tin cậy.
- Gán patient ID giả, sửa dữ liệu định danh/facility cũ hoặc tự phê duyệt chính sách lâm sàng.

## Nguyên tắc dữ liệu và AI

- Loader phải tuân `dataset_mapping_ai_training.md`: resolve đường dẫn bằng helper chính tắc; đọc/ghi ảnh Unicode an toàn; kiểm tra tính tương đương SHA-256 trước khi chọn `*_binary.PNG`; validate mask và chuẩn hóa thành `{0, 1}`.
- Quy tắc augmentation trong `dataset_mapping_ai_training.md` cấm VerticalFlip và mọi biến đổi hình học. Loader hiện chỉ bật HorizontalFlip và thay đổi brightness/contrast; các checkpoint có trước thay đổi này chưa được huấn luyện lại hoặc xác minh theo policy mới.
- Tách tập theo ảnh và deduplicate SHA-256 không chứng minh độc lập theo bệnh nhân. Báo cáo chỉ số không được chuyển thành bằng chứng thử nghiệm lâm sàng.
- Không đồng nhất bất thường với ác tính. Quy tắc nang đơn giản/nang noãn `≤30 mm` theo nhánh mãn kinh ACR v2022, O-RADS/IOTA và dấu hiệu hình thái giữ theo policy chuyên môn được phê duyệt; phần chưa được duyệt phải để mở.

## Tiêu chí chấp nhận cấp sản phẩm

- Mọi route bảo vệ dữ liệu xác thực actor và facility ở server; trường hợp thiếu quyền phải bị từ chối.
- Patient ID nguồn tùy chọn; không sinh mã giả. Nếu source ID không có hoặc không được phép dùng, workflow vẫn không tạo pseudonym bệnh nhân thay thế.
- Write nhạy cảm có lease/revision rõ ràng và test stale/conflict; upload/re-upload có trạng thái và khôi phục nhất quán.
- Số đo mm dùng hiệu chuẩn từng trục phù hợp với metadata; thiếu hiệu chuẩn thì không hiển thị đơn vị vật lý.
- Bác sĩ kiểm soát mask và input lâm sàng; hệ thống ghi rõ bất định và không kết luận tự động.
- Report/export giữ fail-closed cho đến khi các kiểm soát governance được chứng minh.

## Vấn đề cần quyết định

- Lập quy trình quản trị có audit để xử lý bản ghi account legacy và patient rows `SYN-*`; không tự xóa hoặc đổi lịch sử trong audit.
- Quy tắc facility/Visit cho dữ liệu cũ và transaction/idempotency khi tạo Study.
- Lease TTL, actor/tab scope, expected revision, draft recovery và file crash recovery.
- Chính sách DICOM region/manual calibration per-axis.
- Phê duyệt lâm sàng cho exact 30 mm và phạm vi versioned O-RADS/IOTA.
- Quy trình PHI/burned-in text, audit integrity, backup/restore và điều kiện research export.
