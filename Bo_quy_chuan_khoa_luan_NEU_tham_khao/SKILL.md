---
name: khoa-luan-medical-ai-neu-style
description: Chuẩn mực viết, biên tập, trình bày và vẽ sơ đồ khóa luận tốt nghiệp 3 chương chuẩn NEU cho đề tài AI y tế, phân đoạn u buồng trứng U-Net++ ResNet34 scSE và trạm làm việc HITL.
---

# Kỹ năng chuẩn hóa khóa luận tốt nghiệp 3 chương (AI Y tế & MIS – NEU)

## 1. Khi áp dụng
Sử dụng khi được yêu cầu:
- Lập dàn ý, viết, biên tập, rà soát hoặc sửa đổi báo cáo khóa luận tốt nghiệp theo cấu trúc **3 Chương chuẩn NEU**.
- Vẽ và thiết kế hệ thống sơ đồ kỹ thuật: Use Case, Sequence, Activity, Architecture, ERD, AI Pipeline, Cây quyết định O-RADS, giải thuật Caliper $D_1/D_2$, cơ chế Human-in-the-Loop.
- Chuẩn hóa tài liệu Word (DOCX) về phông chữ, lề, bảng thiết kế CSDL, kịch bản kiểm thử (Test Cases) và danh mục tài liệu tham khảo.

## 2. Quy tắc nghiệp vụ và codebase cốt lõi
1. **Mô hình 2 Actor tuyệt đối**: Chỉ có `DOCTOR` và `ADMIN`. Tuyệt đối không tạo hay sử dụng vai trò `TECHNICIAN`.
2. **Tuân thủ an toàn RUO (Research Use Only)**: `POST /api/generate-report` bị khóa mã HTTP 501 Not Implemented; kết quả AI chỉ mang tính tham khảo hỗ trợ (Second Reader); Bác sĩ là người quyết định và chịu trách nhiệm chuyên môn cuối cùng.
3. **Quy tắc y khoa O-RADS/IOTA**: Nang noãn có kích thước $< 30\text{ mm}$ là nang sinh lý bình thường (O-RADS 1).
4. **Mô hình AI**: U-Net++ ResNet-34 kết hợp module chú ý scSE, hàm mất mát Combo Loss ($L_{\text{Dice}} + L_{\text{BCE}}$), tiền xử lý Letterbox $512\times 512$ bảo toàn tỷ lệ khung hình; cấm `VerticalFlip` và méo hình học.
5. **Cơ sở dữ liệu & Môi trường**: SQLite WAL (`busy_timeout=10000`), Python 3.12, FastAPI, React, bảo mật mã bệnh nhân bằng HMAC-SHA256 (`APP_PATIENT_PID_HMAC_SECRET`), Append-Only Audit Log; trigger SQLite/PostgreSQL chặn UPDATE/DELETE.

## 3. Quy trình thực hiện
1. **Rà soát mạch 3 chương**:
   - Chương 1: Bối cảnh, hiện trạng khám siêu âm, khó khăn, mục tiêu và phạm vi nghiên cứu.
   - Chương 2: Tiêu chuẩn y khoa (O-RADS/IOTA), lý thuyết Deep Learning (U-Net++, scSE, Caliper, HITL).
   - Chương 3: Phân tích yêu cầu, thiết kế kiến trúc phần mềm, CSDL ERD, hiện thực hóa FastAPI/React, kết quả thực nghiệm và kiểm thử.
2. **Soát xét sơ đồ**: Vẽ đúng ký pháp, nền trắng, nét đen/xám rõ nét, nhãn tiếng Việt, không chồng chéo, lưu bản chỉnh sửa được `.drawio`.
3. **Đối chiếu thực tế**: Kiểm tra mọi thực thể trong ERD và bảng kiểm thử phải khớp 100% với mã nguồn trong `backend/db/database.py` và các router FastAPI.
