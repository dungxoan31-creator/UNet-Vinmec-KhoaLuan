---
trigger: always_on
description: "Vĩnh viễn cưỡng chế quy tắc 2-Actor, kiểm thử và chuẩn y tế cho Antigravity"
---

# BỘ QUY TẮC BẢO CHỨNG VĨNH VIỄN TRONG ANTIGRAVITY (AGY)
> Áp dụng tự động và vĩnh viễn cho mọi tương tác lập trình, phân tích nghiệp vụ và sinh mã nguồn trong workspace `UNet-Vinmec-KhoaLuan`.

## 1. MÔ HÌNH CHỈ CÓ 2 ACTOR (STRICT 2-ACTOR ARCHITECTURE)
- Hệ thống chỉ chấp nhận duy nhất **2 vai trò (Actors)**:
  1. **`DOCTOR`**: Thực hiện toàn bộ quy trình chuyên môn (Tiếp nhận ca, Tải ảnh, Kích hoạt AI U-Net++, Hiệu chỉnh thước Caliper D1/D2, Vẽ cọ/tẩy mặt nạ tổn thương, Đánh giá O-RADS v2022/IOTA, Rà soát và Lưu kết luận, Xuất gói nghiên cứu).
  2. **`ADMIN`**: Quản trị tài khoản, phân quyền khoa phòng/cơ sở, quản lý trọng số mô hình AI, xem nhật ký kiểm toán WORM, sao lưu CSDL.
- **TUYỆT ĐỐI KHÔNG** tạo thêm hoặc tái sử dụng vai trò `TECHNICIAN` hay vai trò trung gian. Mọi thao tác tải ảnh và tiếp nhận thuộc thẩm quyền của `DOCTOR`.

## 2. CHỐT CHẶN CƠ HỌC BẮT BUỘC TRƯỚC KHI BÀN GIAO MÃ NGUỒN (MECHANICAL GATES)
Trước khi tuyên bố hoàn thành bất kỳ tác vụ chỉnh sửa Python nào, Agent BẮT BUỘC phải thực thi:
1. `.\.venv\Scripts\python.exe -m ruff check --fix .`: Sạch 100% lỗi cú pháp và import.
2. `.\.venv\Scripts\python.exe -m pyright`: Sạch 100% lỗi kiểu dữ liệu Type Hint.
3. `.\.venv\Scripts\python.exe -m pytest <test_files>`: 100% ca kiểm thử liên quan phải PASS (Xanh).
Không bao giờ đoán kết quả hoặc bàn giao code chưa được kiểm chứng thực tế trong terminal.

## 3. RÀNG BUỘC KỸ THUẬT & Y KHOA KHÔNG ĐƯỢC PHÉP THAY ĐỔI
- **Mô hình AI**: U-Net++ ResNet34 scSE với Letterbox Resize 512×512 (bảo toàn tỷ lệ khung hình gốc qua đệm viền đen).
- **Hàm mất mát**: Combo Loss ($L_{\text{Dice}} + L_{\text{BCE}}$) hoặc Focal Tversky Loss.
- **Định danh Bệnh nhân**: Tuyệt đối không sinh Patient ID giả mạo. Phải băm HMAC-SHA256 (`APP_PATIENT_PID_HMAC_SECRET`).
- **Môi trường**: Chạy trực tiếp trên Windows Localhost (`uv` / Python 3.12 / SQLite WAL). Tuyệt đối không tự ý thêm cấu hình Docker hay container hóa.
- **Tuân thủ RUO (Research Use Only)**: Tính năng xuất phiếu trả kết quả chính thức (`POST /api/generate-report`) phải bị khóa bằng mã `HTTP 501 Not Implemented` kèm biểu ngữ cảnh báo RUO.
