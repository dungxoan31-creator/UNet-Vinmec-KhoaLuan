# Tóm tắt codebase

**Ảnh chụp trạng thái:** 08/11/2026. Đây là RUO research prototype; các mô tả dưới đây phân biệt phần đã quan sát trong source với yêu cầu mục tiêu. Tài liệu đặc tả hiện ở trạng thái BLOCKED FOR SIGN-OFF.

## Mục tiêu

Repository phát triển workstation hỗ trợ phân đoạn ảnh siêu âm buồng trứng và rà soát Human-in-the-Loop (HITL). Mask AI và phép đo 2D là dữ liệu tham khảo để bác sĩ kiểm tra; chúng không tự xác định bệnh lý, không thay thế chẩn đoán hoặc quyết định điều trị.

## Các lớp chính

| Lớp | Trách nhiệm quan sát được | Điểm vào |
|---|---|---|
| Web/API | FastAPI khởi tạo router, phục vụ tài nguyên frontend và bảo vệ các endpoint. | `backend/app/main.py` |
| Quyền truy cập | Dependency xác thực và kiểm tra role cho router; một số route nghiệp vụ còn nhánh role cũ cần loại bỏ theo mục tiêu hai role. | `backend/app/security.py` |
| Nghiệp vụ và lưu trữ | Router xử lý case, Visit, upload, review và HITL; SQLAlchemy lưu dữ liệu. Ảnh và model artifact nằm trên filesystem. | `backend/app/routers/`, `backend/db/database.py` |
| Model và tiền xử lý | Dịch vụ Letterbox, suy luận, morphology, phép đo nguồn và CDSS nghiên cứu. | `backend/services/` |
| Giao diện | JavaScript ES modules cho intake, worklist, viewer/canvas, upload, HITL và khu vực quản trị. | `frontend/app/` |
| Huấn luyện | Loader, loss, chia tập và kiểm tra provenance cho pipeline nghiên cứu. | `ai_training/`, `scripts/` |
| Kiểm chứng | Pytest kiểm tra API, quyền, vòng đời, ranh giới lâm sàng, dữ liệu và huấn luyện. | `tests/` |

## Hợp đồng cốt lõi

- Tiền xử lý giữ Letterbox 512×512; huấn luyện dùng Combo Loss Dice + BCE. Loader chuẩn hóa mask về `{0, 1}`. Xem `backend/services/preprocessor.py`, `ai_training/dataset_loader.py` và `ai_training/train_baseline_unet.py`.
- Tập huấn luyện/đánh giá được tách ở cấp ảnh và khử trùng lặp SHA-256. Tính độc lập cấp bệnh nhân chưa được xác minh; không được diễn giải metric cấp ảnh thành hiệu năng độc lập theo bệnh nhân hoặc bằng chứng lâm sàng. Xem `ai_training/train_baseline_unet.py` và `scripts/prepare_vinmec_for_nnunet.py`.
- Patient identifier nguồn là tùy chọn; không được tạo ID bệnh nhân giả. Chỉ dùng HMAC cho source ID hợp lệ và được phép. Source hiện còn tạo nhãn hiển thị `SYN-*` khi tạo patient row, nên cần xử lý theo chính sách dự án trước khi coi đó là định danh bệnh nhân. Xem `backend/services/patient_identity.py` và `backend/core/patient_identity.py`.
- Chỉ `DOCTOR` và `ADMIN` được phép đăng nhập. Tại snapshot audit 08/11/2026, backend từ chối login và token cũ của role khác; bản ghi tài khoản legacy không bị xóa hoặc migration trong audit.
- HITL cho phép bác sĩ rà soát/chỉnh sửa kết quả. CDSS hiện là rule probe nghiên cứu chưa được xác nhận đầy đủ; exact 30 mm và các quy tắc O-RADS/IOTA cần phê duyệt chuyên môn.
- Endpoint PDF báo cáo lâm sàng và research bundle đang fail-closed bằng HTTP 501. Không bật hoặc mô tả chúng như chức năng xuất bản chính thức.

## Hướng dẫn nạp dữ liệu

`dataset_mapping_ai_training.md` quy định `resolve_dataset_path`, Unicode I/O, SHA-256 trên mask đã threshold trước khi ưu tiên `*_binary.PNG`, kiểm tra pixel nguồn và chuẩn hóa `{0, 1}`. Trainer full-cohort dùng `load_verified_mask`; synthetic tests bao phủ cặp mask tương đương/không tương đương, giá trị sai và ưu tiên binary 2D. Loader augmentation hiện chỉ dùng HorizontalFlip và brightness/contrast; không dùng biến đổi hình học. Dataset thật chưa được đọc và chưa chạy training.

## Rủi ro cần giữ hiển thị

- `backend/services/facility_service.py` có nhánh bỏ qua kiểm tra tenant cho object mang thuộc tính `dependency`; cần khắc phục và kiểm thử negative case.
- Facility và Visit còn nullable ở một số model; không tự gán cơ sở hay sửa dữ liệu cũ khi chưa có migration policy.
- Lưu file upload chưa chứng minh được atomic rename và crash recovery.
- Đo mm hiện dùng scalar spacing; hỗ trợ per-axis calibration cần quyết định và kiểm thử riêng.
- Không có tuyên bố độc lập theo bệnh nhân, clinical validation, tamper-proof audit hoặc export đã được bật.
