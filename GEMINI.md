# QUY TẮC BẮT BUỘC VĨNH VIỄN CHO WORKSPACE (ANTIGRAVITY / GEMINI)
> Dự án: Hệ thống Hỗ trợ Chẩn đoán Siêu âm Buồng trứng Human-in-the-Loop (Localhost Standalone)

## 1. MÔ HÌNH VAI TRÒ CHỈ CÓ 2 ACTOR (2-ACTOR MODEL)
- Chỉ có 2 vai trò: **`DOCTOR`** và **`ADMIN`**.
- Loại bỏ hoàn toàn vai trò `TECHNICIAN`. Mọi thao tác tải ảnh, tiếp nhận ca, chạy AI, sửa mask và kết luận đều do `DOCTOR` thực hiện.

## 2. CHỐT CHẶN CƠ HỌC BẮT BUỘC TRƯỚC KHI BÀN GIAO MÃ NGUỒN
Mọi chỉnh sửa mã nguồn Python bắt buộc phải chạy và vượt qua 3 lệnh sau:
1. `.\.venv\Scripts\python.exe -m ruff check --fix .` (Linter & Auto-formatter)
2. `.\.venv\Scripts\python.exe -m pyright` (Type Checker)
3. `.\.venv\Scripts\python.exe -m pytest <test_files>` (Unit/Regression Tests)

## 3. RÀNG BUỘC KỸ THUẬT & LÂM SÀNG CỐT LÕI
- **Mô hình**: U-Net++ ResNet34 scSE + Letterbox Resize 512×512 (Aspect Ratio Padding).
- **Cơ sở dữ liệu**: SQLite WAL Mode (`PRAGMA journal_mode=WAL; PRAGMA busy_timeout=10000;`).
- **Môi trường**: Windows Localhost máy trạm độc lập, không Docker.
- **An toàn Dữ liệu**: Không sinh Patient ID giả. Băm định danh một chiều HMAC-SHA256.
- **Tuân thủ RUO**: Chặn HTTP 501 trên chức năng xuất kết quả lâm sàng chính thức.
