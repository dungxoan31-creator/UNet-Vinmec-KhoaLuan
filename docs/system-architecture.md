# System Architecture

## Overview

Workstation RUO gồm giao diện web phục vụ từ ứng dụng FastAPI, API nghiệp vụ, dịch vụ model/đo lường/CDSS nghiên cứu, SQLAlchemy với SQLite và các artifact trên filesystem. Mục tiêu là hỗ trợ phân đoạn ảnh siêu âm và bác sĩ rà soát HITL. Các nhánh role cũ, vòng đời upload, lease/revision, identity và calibration vẫn có khoảng cách so với đặc tả; sơ đồ dưới đây mô tả kiến trúc hiện tại ở mức thành phần, không khẳng định mọi hợp đồng đã hoàn tất.

## Components

- `backend/app/main.py`: khởi tạo FastAPI, middleware, router và frontend static assets.
- `backend/app/routers/`: API cho auth, case/Visit, upload/inference, review/HITL và admin.
- `backend/services/`: tiền xử lý, inference, patient identity, lease, phép đo, CDSS và export policy.
- `backend/db/database.py`: SQLAlchemy models và khởi tạo/migration SQLite.
- `backend/core/`: tiện ích ảnh, đường dẫn dữ liệu và HMAC identity.
- `frontend/app/`: luồng intake, worklist, viewer/canvas và HITL ở trình duyệt.
- `ai_training/` cùng `scripts/`: pipeline huấn luyện/đánh giá nghiên cứu; tách khỏi request inference thời gian chạy.

## Data flow

```mermaid
flowchart TD
  Browser["Web workstation"] --> API["FastAPI routes and authorization"]
  API --> Domain["Case, upload, HITL and review services"]
  Domain --> DB["SQLAlchemy and SQLite"]
  Domain --> Files["Image and model artifact filesystem"]
  Domain --> Preprocess["Letterbox and inference services"]
  Preprocess --> Draft["Segmentation draft for clinician review"]
  Browser --> HITL["Doctor review and editing"]
  HITL --> API
  Training["Offline training and split validation"] --> Checkpoint["Model checkpoint and provenance"]
  Checkpoint --> Preprocess
```

Ảnh đầu vào đi qua API kiểm tra quyền, hash/validation và lưu trữ; inference tạo draft mask; bác sĩ rà soát qua HITL. Chi tiết upload staging/crash recovery, mọi write có `expected_revision`, và một giao dịch Visit–Study thống nhất chưa được chứng minh đầy đủ trong source.

## External dependencies

- FastAPI/Starlette và Pydantic cho API, schema và validation; SQLAlchemy cho persistence; SQLite là backend hiện hành.
- PyTorch, OpenCV và Pillow được dùng trong xử lý/huấn luyện ảnh; `requirements.txt` và `requirements-lock.txt` là nguồn dependency Python.
- Giao diện dùng HTML/CSS/JavaScript và Canvas; test Python cấu hình trong `pyproject.toml`.
- Dữ liệu runtime, upload và model artifact được giữ trên filesystem. Môi trường mục tiêu là Windows localhost; không thêm Docker/container theo ràng buộc dự án.

## Boundaries & trust

- Trình duyệt là client không đáng tin cậy; role, facility scope và quyền phải được kiểm tra ở server.
- Role mục tiêu chỉ gồm `DOCTOR` và `ADMIN`; backend và frontend từ chối role khác ở login, token authorization và navigation. Bản ghi account legacy chưa bị xóa.
- Bác sĩ xác nhận input lâm sàng và chịu trách nhiệm review; mask không được dùng thay cho chẩn đoán. HMAC source ID không đồng nghĩa với xóa mọi PHI hoặc loại bỏ nguy cơ tái nhận dạng.
- Report PDF và research bundle chưa được phép phát hành; endpoint tương ứng hiện trả HTTP 501.
- `backend/services/facility_service.py` hiện có nhánh bypass tenant theo thuộc tính `dependency`; kiểm tra cách ly cơ sở chưa thể xem là bảo đảm toàn diện cho đến khi được sửa và xác minh.

## Key decisions

- Giữ Letterbox 512×512, Combo Loss Dice+BCE và HITL.
- Patient identifier nguồn tùy chọn; không tạo mã bệnh nhân giả. HMAC chỉ áp dụng khi source ID hợp lệ/được phép.
- Tách dữ liệu theo ảnh với SHA-256 dedup; độc lập theo bệnh nhân chưa được xác minh.
- CDSS/O-RADS/IOTA là RUO cho đến khi quy tắc, version và phê duyệt lâm sàng được xác lập. Exact 30 mm giữ trạng thái chưa phân loại.

## Constraints & non-goals

- Không đưa ra chẩn đoán bệnh học tự động, khuyến nghị điều trị hay báo cáo lâm sàng chính thức.
- Không bật research export khi chưa có hồ sơ tin cậy về phê duyệt, consent và de-identification.
- Không diễn giải metric image-level như kết quả patient-level hoặc bằng chứng lâm sàng.
- Không tự quyết định chính sách migration cho role cũ, `SYN-*`, facility nullable, Visit code, lease recovery hoặc quy tắc lâm sàng còn mở.
