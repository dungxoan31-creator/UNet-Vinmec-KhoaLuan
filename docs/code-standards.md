# Code Standards

## Languages & conventions

- Backend và pipeline dữ liệu dùng Python; giao diện dùng JavaScript ES modules, HTML và CSS.
- `pyproject.toml` cấu hình Ruff line length 120, Python target 3.12 và pytest. Giữ module hóa theo API, services, core, persistence, frontend và training.
- Không đoán schema hoặc API: đọc model/schema/router thực tế trước khi thay đổi.

## Project layout

- `backend/app/`: cấu hình FastAPI, security và routers.
- `backend/services/`, `backend/core/`, `backend/db/`: nghiệp vụ, tiện ích cốt lõi và persistence.
- `frontend/app/`: logic giao diện và viewer/HITL.
- `ai_training/`, `scripts/`: data loader, training, split và evaluation tooling.
- `tests/`: unit/integration tests; các bài kiểm tra trình duyệt nằm trong cấu trúc frontend/test hiện hành.
- `docs/`: tài liệu dự án; tài liệu implementation và kế hoạch nằm trong `plans/`.

## Testing

- Viết test trước implementation theo red → green; bổ sung test cho negative authorization, tenant isolation, replay/idempotency, stale revision, clinical boundary và provenance phù hợp với phần sửa.
- Chạy các test liên quan bằng `pytest <test_files>`; toàn bộ test liên quan phải pass trước khi báo hoàn tất.
- Với thay đổi Python, mechanical gate của `.agents/rules/strict_medical_ai.md` yêu cầu:
  - `\.venv\Scripts\python.exe -m ruff check --fix .`
  - `\.venv\Scripts\python.exe -m pyright`
  - `\.venv\Scripts\python.exe -m pytest <test_files>`
- Không ghi nhận “pass” nếu chưa có log thực tế. Dùng quy trình SDLC `plan → cook → test → ship`; phê duyệt người dùng là gate riêng trước hành động ship.

## Error handling & logging

- API trả lỗi HTTP có mã và thông điệp phù hợp; không gửi stack trace hoặc dữ liệu nhạy cảm về client.
- Giữ request correlation và audit trail cho thao tác bảo mật/lâm sàng; không mô tả audit hiện tại là WORM hay tamper-proof khi chưa có bằng chứng.
- Thao tác file/DB phải có rollback và kiểm soát file sót; crash consistency cần test riêng.

## Security & secrets

- Chỉ `DOCTOR` và `ADMIN` là role đăng nhập mục tiêu. Không nhận role, facility scope hay cờ đặc quyền do client tự gán.
- Kiểm tra quyền ở backend trên mọi route đọc/ghi; tenant check fail-closed. Không chuyển tiếp role legacy.
- Patient identifier nguồn không bắt buộc; không sinh patient ID giả. Dùng HMAC-SHA256 riêng cho source ID hợp lệ và được phép; không lưu source identifier thô ngoài policy cho phép.
- Theo [dataset_mapping_ai_training.md](../dataset_mapping_ai_training.md) làm nguồn chuẩn cho path, Unicode I/O, kiểm tra mask bằng SHA-256 và nhãn `{0,1}`. Augmentation hiện hành chỉ dùng HorizontalFlip và RandomBrightnessContrast; cấm VerticalFlip, xoay, crop, Affine và biến dạng hình học khác. Giữ transform ảnh-mask đồng bộ và kiểm tra `ai_training/dataset_loader.py` cùng `tests/test_training_augmentation_policy.py` trước khi đổi pipeline.
- Giữ SHA-256 image dedup và image-level split. Luôn nêu rằng patient-level independence chưa được xác minh.
- Bảo toàn Letterbox 512×512, Combo Loss Dice+BCE và review HITL. Không thay đổi ngưỡng/rule O-RADS/IOTA nếu chưa có clinical sign-off. Report PDF và research export phải giữ fail-closed/HTTP 501.

## Commits & review

- Thay đổi đáng kể cần plan có phạm vi, file, acceptance criteria, risk, rollback và verification artifact trước khi triển khai.
- Review phải kiểm tra authorization, PHI, migration/data integrity, clinical claim và test coverage; chạy Ruff, Pyright cùng test liên quan.
- Dùng Conventional Commit khi tạo commit theo quy trình `hs-git`. Không tự commit, push, merge hoặc phát hành nếu chưa được yêu cầu.
