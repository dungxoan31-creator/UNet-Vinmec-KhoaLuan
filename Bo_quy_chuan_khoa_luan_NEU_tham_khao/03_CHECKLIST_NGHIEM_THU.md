# CHECKLIST NGHIỆM THU KHÓA LUẬN 3 CHƯƠNG (AI & WORKSTATION Y TẾ)

Dùng để in ra và đánh dấu kiểm tra từng tiêu chí trước khi in đóng quyển và nộp cho Hội đồng chấm khóa luận tốt nghiệp NEU.

---

## A. CẤU TRÚC 3 CHƯƠNG VÀ TÍNH TRUY VẾT
- [ ] Đúng tên đề tài: Xây dựng trạm làm việc (Workstation) hỗ trợ phân đoạn u buồng trứng và phân loại nguy cơ O-RADS/IOTA từ ảnh siêu âm ứng dụng mô hình Deep Learning U-Net++ ResNet-34 scSE và cơ chế Human-in-the-Loop.
- [ ] Bố cục đúng chuẩn **3 Chương**:
  - Chương 1: Tổng quan về bài toán và bối cảnh nghiên cứu.
  - Chương 2: Cơ sở lý thuyết y khoa và Phương pháp Deep Learning.
  - Chương 3: Phân tích, Thiết kế, Xây dựng trạm làm việc và Đánh giá thực nghiệm.
- [ ] Chương 1 nêu rõ tính cấp thiết, bối cảnh khám siêu âm u buồng trứng tại Vinmec, các điểm nghẽn của quy trình thủ công hiện tại.
- [ ] Chương 2 giải thích đầy đủ: tiêu chuẩn O-RADS US v2022, IOTA Simple Rules/ADNEX, quy tắc nang sinh lý $< 30\text{ mm}$, kiến trúc U-Net++ ResNet-34, cơ chế chú ý scSE, Combo Loss, tiền xử lý Letterbox $512\times 512$, nguyên lý Caliper $D_1/D_2$, cơ chế Human-in-the-Loop.
- [ ] Chương 3 có đủ: Use Case, Activity, Sequence, System Architecture, ERD CSDL, Class Diagram, kết quả thực nghiệm huấn luyện, so sánh mô hình, sai số Caliper, kịch bản kiểm thử ca bệnh và bảo mật.

---

## B. QUY TẮC Y KHOA & RÀNG BUỘC CODEBASE (BẮT BUỘC)
- [ ] **Chỉ có đúng 2 Actor**: Mọi sơ đồ Use Case, Activity, Sequence và mô tả chỉ xuất hiện `DOCTOR` và `ADMIN`. Tuyệt đối không có `TECHNICIAN`.
- [ ] **Tuân thủ quy chuẩn RUO**: Nêu rõ hệ thống là trạm làm việc nghiên cứu (Research Use Only); tính năng xuất phiếu chính thức `POST /api/generate-report` bị khóa mã **HTTP 501 Not Implemented**.
- [ ] **Bảo vệ quyền quyết định của Bác sĩ (HITL)**: Khẳng định AI chỉ đóng vai trò trợ lý hỗ trợ phân đoạn; Bác sĩ là người rà soát, sửa mask cọ/tẩy, chỉnh Caliper và xác nhận kết luận cuối cùng.
- [ ] **Quy tắc nang sinh lý**: Nang noãn có kích thước $< 30\text{ mm}$ được phân loại là nang sinh lý (O-RADS 1), không gán nhãn u ác tính hay bệnh lý.
- [ ] **Bảo mật dữ liệu bệnh nhân**: Mã bệnh nhân được băm bằng HMAC-SHA256 (`APP_PATIENT_PID_HMAC_SECRET`), không sinh Patient ID giả, không để lộ thông tin định danh cá nhân trên ảnh và giao diện.
- [ ] **Toàn vẹn tiền xử lý ảnh**: Nêu rõ kỹ thuật Letterbox $512\times 512$ đệm đen giữ nguyên tỷ lệ khung hình; ghi rõ cấm `VerticalFlip` và biến dạng méo hình học.

---

## C. HỆ THỐNG SƠ ĐỒ VÀ BẢNG BIỂU (DIAGRAMS & TABLES)
- [ ] Đủ danh mục các sơ đồ cốt lõi theo từng chương:
  - [ ] Hình 1.1: Quy trình thăm khám và hội chẩn siêu âm hiện trạng.
  - [ ] Hình 2.1: Sơ đồ cây quyết định phân loại O-RADS US v2022.
  - [ ] Hình 2.2: Sơ đồ AI Pipeline tổng thể (Letterbox $\rightarrow$ Train $\rightarrow$ Inference).
  - [ ] Hình 2.3: Kiến trúc mạng U-Net++ ResNet-34.
  - [ ] Hình 2.4: Chi tiết khối Attention scSE.
  - [ ] Hình 2.5: Lưu đồ giải thuật đo Caliper $D_1/D_2$ tự động.
  - [ ] Hình 2.6: Sơ đồ nguyên lý tương tác Human-in-the-Loop.
  - [ ] Hình 3.1: Sơ đồ ca sử dụng Use Case (2 Actor).
  - [ ] Hình 3.2: Sơ đồ hoạt động Activity Diagram (Phiên làm việc của Bác sĩ).
  - [ ] Hình 3.3: Sơ đồ kiến trúc hệ thống 3 tầng (FastAPI / React / PyTorch / SQLite WAL).
  - [ ] Hình 3.4: Sơ đồ tuần tự suy luận AI (Sequence Diagram).
  - [ ] Hình 3.5: Sơ đồ tuần tự hiệu chỉnh mask cọ/tẩy và ghi Append-Only Audit Log; trigger SQLite/PostgreSQL chặn UPDATE/DELETE.
  - [ ] Hình 3.6: Sơ đồ tuần tự cổng khóa an toàn RUO (HTTP 501 Gate).
  - [ ] Hình 3.7: Sơ đồ Thực thể Liên kết (ERD) - 7 thực thể chuẩn CSDL.
  - [ ] Hình 3.8: Sơ đồ triển khai phần mềm (Deployment Diagram).
  - [ ] Các đồ thị thực nghiệm: Loss/Dice Curve, So sánh mô hình, Sai số Caliper, Ma trận nhầm lẫn.
- [ ] Mọi sơ đồ có file `.drawio` hoặc file mã nguồn có thể chỉnh sửa; ảnh chèn trong Word có độ phân giải cao, chữ đọc rõ ràng ở khổ giấy A4.
- [ ] Tiêu đề sơ đồ đặt **phía dưới** hình dạng: *Hình X.Y: Tên sơ đồ*.
- [ ] Tiêu đề bảng đặt **phía trên** bảng dạng: *Bảng X.Y: Tên bảng*.
- [ ] Mọi hình vẽ và bảng biểu đều có **câu dẫn chiếu trực tiếp** trong nội dung bài viết.

---

## D. ĐỊNH DẠNG VÀ TRÌNH BÀY WORD (DOCX THEO CHUẨN NEU)
- [ ] Cỡ giấy A4 (21 cm $\times$ 29.7 cm). Lề trang: Trên 2.0 cm, Dưới 2.0 cm, Trái 3.0 – 3.5 cm (để đóng gáy), Phải 2.0 – 2.5 cm.
- [ ] Phông chữ: Times New Roman, cỡ chữ văn bản 13 pt, căn đều hai lề (Justify), giãn dòng 1.3 – 1.4 lines.
- [ ] Tiêu đề chương (Heading 1): Cỡ 16 pt, Đậm, Căn giữa, bắt đầu ở trang mới (Page Break).
- [ ] Tiểu mục (Heading 2, 3, 4): Đánh số tự động (1.1, 1.1.1...), không trùng lặp số thứ tự mục.
- [ ] Đánh số trang: Phần đầu (Mục lục, Danh mục) dùng số La Mã thường (i, ii, iii...); Phần nội dung từ Lời mở đầu dùng số Ả Rập (1, 2, 3...).
- [ ] Bảng biểu không bị tràn lề giấy; nếu bảng kéo dài sang trang 2 phải có lặp lại dòng tiêu đề (Repeat Header Rows).
- [ ] Đã cập nhật lại toàn bộ Mục lục (Table of Contents), Danh mục bảng biểu và Danh mục hình vẽ trước khi xuất PDF/in ấn.

---

## E. KIỂM THỬ VÀ TÍNH CHÂN THỰC HỌC THUẬT
- [ ] Có bảng kịch bản kiểm thử (Test Cases) rõ ràng: ID, chức năng, điều kiện tiên quyết, bước thực hiện, dữ liệu test, kết quả mong đợi, kết quả thực tế, trạng thái PASS.
- [ ] Kết quả thực nghiệm mô hình (Dice Score, IoU, Precision, Recall) phản ánh số liệu thực tế từ quá trình huấn luyện trên codebase `ai_training/`.
- [ ] Tài liệu tham khảo được trích dẫn đầy đủ theo chuẩn học thuật (IEEE hoặc Harvard), trích dẫn 2 chiều khớp nhau (mọi nguồn trong danh mục đều xuất hiện trong nội dung và ngược lại).
- [ ] Không có lỗi chính tả, không dùng từ ngữ quảng cáo ("tuyệt đối hoàn hảo", "tối ưu nhất thế giới"), giữ giọng văn phân tích khoa học, khách quan.
