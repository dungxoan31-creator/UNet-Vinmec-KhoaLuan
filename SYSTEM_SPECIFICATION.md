# TÀI LIỆU ĐẶC TẢ YÊU CẦU VÀ THIẾT KẾ KIẾN TRÚC HỆ THỐNG
## HỆ THỐNG HỖ TRỢ CHẨN ĐOÁN SIÊU ÂM BUỒNG TRỨNG HUMAN-IN-THE-LOOP (RUO RESEARCH WORKSTATION)
> **Dự án**: Khóa luận Tốt nghiệp Đại học Chuyên ngành Hệ thống Thông tin Quản lý (MIS)  
> **Đơn vị đào tạo**: Viện Công nghệ Thông tin & Kinh tế Số – Trường Đại học Kinh tế Quốc dân (NEU)  
> **Tác giả / Nghiên cứu sinh**: Nguyễn Hữu Dũng (MIS 65A - NEU)  
> **Phiên bản tài liệu**: 2.2.0 (Bản dự thảo hiệu chỉnh theo red-team audit ngày 08/11/2026)
> **Ngày phê duyệt**: Chưa phê duyệt
> **Trạng thái đặc tả**: **BLOCKED FOR SIGN-OFF** — các hợp đồng implementation, kiểm thử, an toàn dữ liệu và rule lâm sàng còn cần đối chứng độc lập.
> **Trạng thái sử dụng**: Research Use Only (RUO). Không dùng độc lập để chẩn đoán hoặc quyết định điều trị; endpoint tạo phiếu chẩn đoán chính thức phải bị khóa server-side bằng HTTP 501.

---

## MỤC LỤC
1. [1. Thông tin Dự án](#1-thông-tin-dự-án)
2. [2. Nguyên tắc Phân tích Bắt buộc & Nguồn Tham chiếu](#2-nguyên-tắc-phân-tích-bắt-buộc--nguồn-tham-chiếu)
3. [3.1. Tổng quan Hệ thống](#31-tổng-quan-hệ-thống)
   - [3.1.1. Mục tiêu và Bài toán Nghiệp vụ](#311-mục-tiêu-và-bài-toán-nghiệp-vụ)
   - [3.1.2. Phạm vi trong và ngoài Hệ thống (In-Scope / Out-of-Scope)](#312-phạm-vi-trong-và-ngoài-hệ-thống-in-scope--out-of-scope)
   - [3.1.3. Bối cảnh Vận hành & Hệ sinh thái Kỹ thuật](#313-bối-cảnh-vận-hành--hệ-sinh-thái-kỹ-thuật)
   - [3.1.4. Đối tượng Sử dụng và Stakeholder](#314-đối-tượng-sử-dụng-và-stakeholder)
   - [3.1.5. Thuật ngữ, Định nghĩa và Chữ viết tắt (Glossary)](#315-thuật-ngữ-định-nghĩa-và-chữ-viết-tắt-glossary)
   - [3.1.6. Ràng buộc, Giả định và Phụ thuộc Kỹ thuật](#316-ràng-buộc-giả-định-và-phụ-thuộc-kỹ-thuật)
4. [3.2. Phân tích Actor và Ma trận Phân quyền](#32-phân-tích-actor-và-ma-trận-phân-quyền)
   - [3.2.1. Danh mục Actor và Vai trò](#321-danh-mục-actor-và-vai-trò)
   - [3.2.2. Phạm vi Dữ liệu & Điều kiện Cấp/Thu hồi Quyền](#322-phạm-vi-dữ-liệu--điều-kiện-cấpthu-hồi-quyền)
   - [3.2.3. Ma trận Phân quyền Chi tiết (Role-Permission Matrix)](#323-ma-trận-phân-quyền-chi-tiết-role-permission-matrix)
   - [3.2.4. Quy tắc Xử lý Truy cập Trái phép (Permission-Denied Handling)](#324-quy-tắc-xử-lý-truy-cập-trái-phép-permission-denied-handling)
5. [3.3. Danh mục Module và Feature (Master Inventory)](#33-danh-mục-module-và-feature-master-inventory)
6. [3.4. Đặc tả Chức năng Chi tiết (Functional Requirements)](#34-đặc-tả-chức-năng-chi-tiết-functional-requirements)
7. [3.5. Đặc tả Use Case (Use Case Specification)](#35-đặc-tả-use-case-use-case-specification)
8. [3.6. Đặc tả Luồng Thao tác & Tiến trình Hệ thống (Flows)](#36-đặc-tả-luồng-thao-tác--tiến-trình-hệ-thống-flows)
9. [3.7. Quy tắc Nghiệp vụ & Máy trạng thái (Business Rules & State Machine)](#37-quy-tắc-nghiệp-vụ--máy-trạng-thái-business-rules--state-machine)
10. [3.8. Đặc tả Giao diện & Tương tác Người dùng (UI/UX Specification)](#38-đặc-tả-giao-diện--tương-tác-người-dùng-uiux-specification)
11. [3.9. Đặc tả Cơ sở Dữ liệu Chi tiết (Database Specification)](#39-đặc-tả-cơ-sở-dữ-liệu-chi-tiết-database-specification)
12. [3.10. Đặc tả API & Hợp đồng Tích hợp (API Contracts)](#310-đặc-tả-api--hợp-đồng-tích-hợp-api-contracts)
13. [3.11. Đặc tả Thông báo & Tác vụ Nền (Notifications & Background Jobs)](#311-đặc-tả-thông-báo--tác-vụ-nền-notifications--background-jobs)
14. [3.12. An toàn Bảo mật, Quyền riêng tư & Kiểm toán (Security & Audit)](#312-an-toàn-bảo-mật-quyền-riêng-tư--kiểm-toán-security--audit)
15. [3.13. Yêu cầu Phi chức năng (Non-Functional Requirements - NFR)](#313-yêu-cầu-phi-chức-năng-non-functional-requirements---nfr)
16. [3.14. Quản lý Lỗi & Xử lý Ngoại lệ (Error Handling)](#314-quản-lý-lỗi--xử-lý-ngoại-lệ-error-handling)
17. [3.15. Kiểm thử & Tiêu chuẩn Nghiệm thu (Testing & Acceptance)](#315-kiểm-thử--tiêu-chuẩn-nghiệm-thu-testing--acceptance)
18. [3.16. Nhật ký Quyết định, Giả định & Vấn đề còn Mở (Decision Log & Issues)](#316-nhật-ký-quyết-định-giả-định--vấn-đề-còn-mở-decision-log--issues)
19. [3.17. Bảng Kiểm tra Độ phủ & Tính Hoàn chỉnh (Completeness Checklist)](#317-bảng-kiểm-tra-độ-phủ--tính-hoàn-chỉnh-completeness-checklist)

---

## 1. THÔNG TIN DỰ ÁN
* **Tên sản phẩm/hệ thống**: Hệ thống Hỗ trợ Chẩn đoán Siêu âm Buồng trứng Human-in-the-Loop (Ovarian Ultrasound RUO Research Workstation).
* **Mô tả ngắn**: Mục tiêu là workstation RUO cho segmentation ảnh siêu âm 2D/DICOM, Caliper có hiệu chuẩn, hỗ trợ hiển thị descriptor/risk category theo ACR O-RADS US v2022/IOTA và Doctor review qua HITL. Tên model, hiệu năng và rule implementation cần evidence; không tạo chẩn đoán mô bệnh học hoặc hướng điều trị.
* **Đối tượng sử dụng**: Hai role đăng nhập dự kiến là Bác sĩ (`DOCTOR`) và Quản trị viên (`ADMIN`). Nhà nghiên cứu và hội đồng chuyên môn là stakeholder; kỹ thuật viên không phải role đăng nhập theo quy tắc dự án.
* **Nền tảng triển khai**: Kiến trúc mục tiêu gồm Web Client, FastAPI và SQLite. Mức độ phù hợp với máy trạm cục bộ, Docker và cấu hình thực tế `[UNVERIFIED]` cho đến khi đối chiếu code, cấu hình và quy trình cài đặt.
* **Stack mục tiêu `[UNVERIFIED]`**:
  - Backend: Python 3.12, FastAPI 0.115+, Uvicorn ASGI, PyTorch 2.6.0 (CPU/CUDA), OpenCV-headless, Pillow, pydicom, ReportLab, SQLAlchemy ORM; package/version thực tế cần đối chiếu.
  - Database: SQLite 3; WAL và `PRAGMA foreign_keys=ON` là cấu hình mục tiêu, chưa xác minh trên mọi connection.
  - Frontend: HTML5, CSS, JavaScript Canvas API/ES Modules; Web Workers là hướng triển khai mục tiêu, cần đối chiếu source.
  - Giao thức suy luận theo phạm vi dự án: Letterbox Resize 512×512 bảo toàn tỷ lệ khung hình và mask RLE; transform round-trip cần evidence.
* **Phạm vi tài liệu**: Đặc tả mục tiêu và hợp đồng dự kiến. Việc nội dung khớp với mã nguồn, migration, OpenAPI hoặc test hiện hành chưa được xác minh độc lập trong lần audit ngày 08/11/2026; không xem tài liệu là bằng chứng implementation.

---

## 2. NGUYÊN TẮC PHÂN TÍCH BẮT BUỘC & NGUỒN THAM CHIẾU

### 2.1. Nguyên tắc Tuân thủ Tuyệt đối (Explicit Rules)
1. **Evidence Grounding (Chống Bịa đặt - Zero-Hallucination)**: Mỗi khẳng định implementation phải có bằng chứng trực tiếp từ code, migration, OpenAPI hoặc test log có thể truy nguyên. Tên bảng/API xuất hiện trong đặc tả chỉ là yêu cầu dự kiến cho đến khi được đối chiếu.
2. **Clinical Protocol Preservation**: Dùng đúng phiên bản nguồn lâm sàng có thể truy nguyên; không tự mở rộng hoặc rút gọn luật. Mọi suy luận CDSS là RUO, hiển thị đủ input/reason code, không thay thế đánh giá của bác sĩ và không được ghi thành chẩn đoán mô bệnh học.
3. **Traceability**: Tất cả thực thể, chức năng, ca sử dụng, quy tắc nghiệp vụ và API đều được cấp mã định danh duy nhất (ví dụ: `MOD-xxx`, `FEAT-xxx`, `UC-xxx`, `BR-xxx`, `DB-xxx`, `API-xxx`, `NFR-xxx`, `SCR-xxx`).
4. **Phân loại Trạng thái Tri thức**:
   - `[VERIFIED]`: Nguồn độc lập, chính thức đã được mở và đối chiếu; chỉ áp dụng cho phát biểu được nguồn hỗ trợ.
   - `[PARTIALLY VERIFIED]`: Nguồn hỗ trợ một phần; phạm vi còn lại phải được nêu rõ.
   - `[OBSERVED]`: Được xác minh trực tiếp bằng file/command/test cụ thể trong môi trường hiện tại.
   - `[DERIVED]`: Suy ra từ dữ kiện `[OBSERVED]` và nêu rõ cơ chế suy luận.
   - `[ASSUMED]` / `[PRIOR]`: Giả định chưa kiểm tra / tri thức nền chưa được tái xác minh.
   - `[UNVERIFIED]`: Chưa có bằng chứng đủ để kết luận implementation hoặc benchmark đạt yêu cầu.
   - `[OPEN]`: Cần quyết định hoặc phê duyệt của chủ thể có thẩm quyền.

### 2.2. Danh mục Nguồn Dữ liệu Tham chiếu (Source Traceability)
| Mã Nguồn | Đường dẫn / Tài liệu | Nội dung Trích xuất |
|:---|:---|:---|
| **SRC-01** | `backend/db/database.py` | `[UNVERIFIED]` Số lượng bảng, schema và constraint cần đối chiếu migration/ORM hiện hành. |
| **SRC-02** | `backend/schemas/schemas.py` | `[UNVERIFIED]` Tên/schema thực tế cần đối chiếu file hiện hành và OpenAPI. |
| **SRC-03** | `backend/app/main.py` | `[UNVERIFIED]` Cấu hình middleware và số lượng route chưa được đối chiếu đầy đủ với OpenAPI. |
| **SRC-04** | `backend/app/routers/*.py` | `[UNVERIFIED]` Các route và authorization trong catalog cần đối chiếu từng router. |
| **SRC-05** | `frontend/app/*.js` | `[UNVERIFIED]` Thành phần UI/Canvas cần đối chiếu hiện trạng; không suy ra chức năng chỉ từ tên module. |
| **SRC-06** | `backend/core/*.py` | `[UNVERIFIED]` Thuật toán và transform cần đối chiếu source, config và bằng chứng chạy. |
| **SRC-07** | `evaluation/selected_model.json` | `[UNVERIFIED]` Model/version/hash cần đối chiếu artifact hiện hành và provenance. |
| **SRC-08** | `AGENTS.md` | Ràng buộc dự án do người dùng cung cấp; không phải bằng chứng implementation. |
| **SRC-09** | `MODEL_CARD.md` | `[UNVERIFIED]` Claims về model/dữ liệu/validation cần kiểm tra theo model card và provenance hiện hành. |
| **SRC-10** | ACR, *O-RADS US v2022 — Assessment Categories* (Nov 2022), [official PDF](https://cs.acr.org/-/media/ACR/Files/RADS/O-RADS/US-v2022/O-RADS--US-v2022-Assessment-Categories.pdf) | `[VERIFIED]` Descriptor/category table; checked 2026-11-08. Shadowing is interpreted with morphology and color score, not as a standalone downgrade. |
| **SRC-11** | IOTA Plus, *Simple Rules Risk Calculator* (`https://iotaplus.org/en/simple-rules-risk-calculator`) | `[VERIFIED]` Original Simple Rules B/M-only/inconclusive branches and scope caveat; checked 2026-11-08. This does not verify project implementation or authorize clinical use. |

---

## 3.1. TỔNG QUAN HỆ THỐNG

### 3.1.1. Mục tiêu và Bài toán Nghiệp vụ
Siêu âm là phương thức hình ảnh thường dùng trong đánh giá khối phần phụ; các nhận định về biến thiên giữa người đọc, bỏ sót bệnh hoặc can thiệp không cần thiết cần nguồn y văn phù hợp `[CITATION REQUIRED]` trước sign-off.

Hệ thống **Ovarian Ultrasound RUO Research Workstation** được phát triển nhằm giải quyết các thách thức trên thông qua:
1. **Phân đoạn Tự động Cấp Pixel (Deep Learning Segmentation)**: Model target cần provenance/version rõ; Dice/IoU và hiệu quả trên ảnh nhiễu/độ tương phản thấp chưa được xác minh. AI tạo draft để Doctor review.
2. **Đo lường Caliper**: D1/D2 giữ source-pixel coordinates. Quy đổi mm chỉ từ spacing X/Y đúng frame/US Region hoặc calibration Doctor có provenance; spacing thiếu/không hợp lệ thì mm là NULL. Thuật toán, inverse transform và sai số đo `[UNVERIFIED]`.
3. **Động cơ Hỗ trợ Quyết định (CDSS)**: Target là đối chiếu descriptor do Doctor xác nhận với versioned ACR O-RADS US v2022/IOTA rules và hiển thị category/reason codes. Clinical approval, implementation và performance `[UNVERIFIED]`; không thay quyết định bác sĩ hoặc đưa hướng điều trị.
4. **Cơ chế Cộng tác Người - Máy (Human-in-the-Loop - HITL)**: AI tạo draft; Doctor review và xác nhận outcome. Brush/Eraser/Canvas và telemetry là target; thu thập interaction chỉ theo mục đích nghiên cứu, data minimization, consent/governance và retention policy.

```mermaid
flowchart LR
    A["Bác sĩ Tải ảnh Siêu âm<br/>(2D DICOM / PNG / JPG)"] --> B["Tiền Xử lý Chuẩn hóa<br/>(Letterbox Resize 512x512)"]
    B --> C["Mô hình AI Suy luận<br/>(U-Net++ ResNet34 scSE)"]
    C --> D["Tự động Đo Caliper<br/>(Trục D1, D2 & Diện tích)"]
    D --> E["Bác sĩ Rà soát HITL<br/>(Chỉnh sửa đường viền Mask)"]
    E --> F["Động cơ CDSS Lâm sàng<br/>(O-RADS v2022 & IOTA)"]
    F --> G["Lưu Phiên Đánh giá<br/>(Bản nháp Nghiên cứu RUO)"]
```

### 3.1.2. Phạm vi trong và ngoài Hệ thống (In-Scope / Out-of-Scope)

#### A. Trong phạm vi hệ thống (In-Scope)
- Tiếp nhận ảnh siêu âm buồng trứng 2D đơn khung hình (Single-frame DICOM, PNG, JPG).
- Tiền xử lý chuẩn hóa hình học: Letterbox Resize về $512 \times 512$ pixel bảo toàn tỷ lệ khung hình, chống biến dạng tổn thương.
- Kiểm định chất lượng ảnh đầu vào (Image Quality Assessment - IQA): độ sắc nét (Laplacian variance), độ tương phản và chỉ số tín hiệu.
- Phân đoạn tổn thương tự động trả về mặt nạ nhị phân mã hóa RLE và bản đồ bất định (Uncertainty Heatmap).
- Bộ công cụ tương tác cọ vẽ (Brush), tẩy (Eraser), đảo vùng, làm mịn, điền đầy vùng khuyết trên Canvas y tế chuyên dụng.
- Cơ chế khóa đồng thời (Case Lease) ngăn ngừa xung đột dữ liệu giữa nhiều bác sĩ hoặc nhiều tab trình duyệt.
- Tự động tách biệt và quản lý đa tổn thương (Multifocal / Multi-region Lesions) bằng thuật toán phân rã thành phần liên thông.
- Đo Caliper tự động và cho phép đo thủ công trên tọa độ ảnh gốc.
- Động cơ suy luận quy tắc tất định O-RADS US v2022 và IOTA Simple Rules (10 quy tắc B1-B5, M1-M5).
- ADNEX chưa thuộc active clinical behavior; chỉ xem xét khi clinical lead duyệt covariates, CA-125, missing-data policy, validation và provenance.
- Quản lý ca bệnh theo cấu trúc phân cấp: Cơ sở y tế (`Facility`) $\rightarrow$ Bệnh nhân danh bạ (`Patient Directory`) $\rightarrow$ Lượt khám (`Visit`) $\rightarrow$ Ca khảo sát siêu âm (`Study`) $\rightarrow$ Hình ảnh (`Image`).
- Pseudonymization có kiểm soát: HMAC chỉ với source ID hợp lệ/được phép; không xử lý mọi PHI trong ảnh và không đưa rủi ro tái nhận dạng về không.
- Quản trị tài khoản bác sĩ, phân quyền quản trị viện, kiểm toán chi tiết (Audit Logging) và thu thập phiên tương tác HITL Telemetry.

#### B. Ngoài phạm vi hệ thống (Out-of-Scope)
- **Không hỗ trợ ảnh siêu âm 3D/4D, video siêu âm thời gian thực (Cine Loops)**: Hệ thống chỉ xử lý ảnh tĩnh 2D một khung hình.
- **Không xuất báo cáo PDF pháp lý có chữ ký số điện tử**: RUO target là server-side HTTP 501 trên official report endpoint; route/status/bypass hiện hành `[UNVERIFIED]`.
- **Không kết nối trực tiếp hai chiều với hệ thống PACS/HIS bệnh viện**: Chưa cấu hình các giao thức DICOM C-STORE, C-FIND, C-MOVE; việc nạp ảnh thực hiện qua HTTP Upload.
- **Đơn vị đánh giá**: Split mục tiêu ở cấp ảnh với SHA-256 dedup. Patient-level independence `[UNVERIFIED]`; không diễn giải image-level metric thành patient-independent/clinical performance. Segmentation không phải chẩn đoán mô bệnh học.

### 3.1.3. Bối cảnh Vận hành & Hệ sinh thái Kỹ thuật
Kiến trúc mục tiêu là Client-Server trên workstation cục bộ. Chế độ triển khai, mạng, lifecycle/process supervision và tính độc lập vận hành `[UNVERIFIED]` cho đến khi đối chiếu installer/config và startup path:
* **Deployment mặc định**: Một máy Windows dùng loopback `127.0.0.1`, có thể mở nhiều tab trên cùng máy. Truy cập LAN hoặc nhiều máy trạm không thuộc phạm vi mặc định; cần threat model, TLS, auth/session và tenant review riêng trước khi mở mạng.
* **Web Client**: Chrome/Edge là browser target; phiên bản tối thiểu, Firefox support và DPI matrix `[OPEN]`.
* **Application Server**: FastAPI/Uvicorn và loopback `127.0.0.1:8000` là deployment target; process/config thực tế `[UNVERIFIED]`.
* **Database Engine target**: SQLite local; path, version, PRAGMA, transaction behavior và portability `[UNVERIFIED]`.
* **AI Runtime target**: PyTorch model artifact được nạp từ managed registry; loader, CPU/GPU mode, device selection và performance `[UNVERIFIED]`.

### 3.1.4. Đối tượng Sử dụng và Stakeholder
1. **Bác sĩ (`DOCTOR`) — role đăng nhập**: Thực hiện tác nghiệp chuyên môn trong phạm vi facility được cấp. Tài khoản bác sĩ phải được quản trị viên cấp trước bằng email.
2. **Quản trị viên (`ADMIN`) — role đăng nhập**: Quản lý tài khoản, cơ sở, cấu hình, model registry, audit và governance. Danh tính cấu hình duy nhất `dungxoan31@gmail.com` đồng thời có role `DOCTOR`, `is_global_admin=true` và phạm vi clinical trên mọi facility. Audit vẫn ghi nhận cùng một user ID cho các hành động quản trị và lâm sàng.
3. **Nhà nghiên cứu, hội đồng thẩm định và kiểm toán viên** là stakeholder; AI engine, Google Identity Services và job worker là system/service actor. Các đối tượng này không có role đăng nhập trong hệ thống.

### 3.1.5. Thuật ngữ, Định nghĩa và Chữ viết tắt (Glossary)
| Thuật ngữ | Tên tiếng Anh đầy đủ | Định nghĩa / Giải thích trong Hệ thống |
|:---|:---|:---|
| **RUO** | Research Use Only | Chế độ bản quyền chỉ dùng cho mục đích nghiên cứu, nghiêm cấm sử dụng đơn độc đưa ra quyết định điều trị lâm sàng. |
| **HITL** | Human-in-the-Loop | Cơ chế tương tác người máy trong đó bác sĩ là người đưa ra quyết định cuối cùng, AI chỉ đóng vai trò hỗ trợ gợi ý. |
| **CDSS** | Clinical Decision Support System | Hệ thống hỗ trợ ra quyết định lâm sàng dựa trên luật tất định chuẩn y khoa. |
| **O-RADS** | Ovarian-Adnexal Reporting and Data System | Hệ thống chuẩn hóa báo cáo và dữ liệu siêu âm phần phụ buồng trứng của Hội Điện quang Hoa Kỳ (ACR). |
| **IOTA** | International Ovarian Tumor Analysis | Nhóm nghiên cứu quốc tế về phân tích u buồng trứng, tác giả của bộ 10 luật Simple Rules và mô hình ADNEX. |
| **RLE** | Run-Length Encoding | Thuật toán nén mặt nạ nhị phân không tổn hao dữ liệu, giảm thiểu băng thông truyền tải tọa độ pixel. |
| **Caliper** | Digital Electronic Caliper | Thước đo điện tử kỹ thuật số xác định khoảng cách không gian hai chiều giữa hai điểm trên ảnh y tế. |
| **PCA** | Principal Component Analysis | Thuật toán phân tích thành phần chính dùng để tìm hướng của trục dài nhất tổn thương. |
| **IQA** | Image Quality Assessment | Thuật toán đánh giá chất lượng kỹ thuật ảnh siêu âm trước khi đưa vào mô hình học sâu. |
| **HMAC** | Hash-based Message Authentication Code | Pseudonymization bằng keyed digest cho source identifier được phép; không phải encryption và không bảo đảm de-identification toàn bộ. |
| **Case Lease** | Time-limited Case Lease | Cơ chế cấp quyền thao tác có thời hạn; mọi ghi phải kiểm tra lease và revision ở server. |
| **Patient identifier** | Source patient identifier | Mã nguồn tùy chọn, không bắt buộc. Không sinh mã giả; HMAC chỉ dùng nếu mã nguồn hợp lệ và được phép. |
| **Image quality status** | Image Quality State | Trạng thái chất lượng của một ảnh, tách khỏi `studies.status`; ví dụ `NEEDS_REUPLOAD`. |

### 3.1.6. Ràng buộc, Giả định và Phụ thuộc Kỹ thuật
* **Ràng buộc Y tế (Medical Constraints)**:
  - `[VERIFIED]` Bảng ACR O-RADS US v2022 mô tả follicle tiền mãn kinh `≤3 cm` và corpus luteum thường `≤3 cm`. Quy tắc dự án hiện ghi `<30 mm`; cách xử lý đúng tại chính xác `30 mm` là `[OPEN: CLINICAL APPROVAL]`, không được tự động phân loại cho đến khi chủ thể chuyên môn duyệt quy tắc/version.
  - Bóng cản âm không phải override độc lập để gán O-RADS 2. Phân tầng khối đặc phải kết hợp hình thái, shadowing đủ tiêu chí và Color Score; thiếu descriptor bắt buộc trả `INCOMPLETE/UNDETERMINED`.
  - Phân biệt đặc điểm bất thường với chẩn đoán ác tính; CDSS chỉ trả risk category/reason codes, không khẳng định mô bệnh học hoặc hướng điều trị.
* **Ràng buộc Hệ thống (System Constraints)**:
  - Các giới hạn inference và upload là `[TARGET][UNVERIFIED]` cho đến khi được đối chiếu cấu hình/backend; nếu giữ `MAX_UPLOAD_BYTES=26,214,400`, cách gọi chính xác là 25 MiB.
  - Không suy ra hiệu năng hoặc khả năng chạy đồng thời từ cấu hình tài liệu; NFR phải gắn phương pháp đo và artifact.

---

## 3.2. PHÂN TÍCH ACTOR VÀ MA TRẬN PHÂN QUYỀN

### 3.2.1. Danh mục Actor và Vai trò
Hệ thống chỉ có hai role đăng nhập: `DOCTOR` và `ADMIN`. Người dùng được xác thực bằng Google; role và facility scope được lấy từ hồ sơ/grant trên server. Client không tự chọn role, `facility_id` hoặc cờ đặc quyền.
1. **ACT-01: Bác sĩ (`role: "DOCTOR"`)**: Thực hiện intake, upload/re-upload, đo hiệu chuẩn, AI segmentation, HITL, xác nhận morphology và CDSS trong facility được cấp. Hồ sơ được admin cấp trước bằng email.
2. **ACT-02: Quản trị viên (`role: "ADMIN"`)**: Quản trị tài khoản/cơ sở/cấu hình, kiểm toán, backup và governance. Tài khoản `dungxoan31@gmail.com` có đồng thời `ADMIN` + `DOCTOR`, không gắn facility và được phép dùng các chức năng Doctor ở mọi facility.

Nhà nghiên cứu, hội đồng thẩm định, AI và background workers không phải role đăng nhập. `is_global_admin` là capability đặc quyền được kiểm tra phía server, không phải actor hoặc role thứ ba; thao tác liên cơ sở phải được audit.

### 3.2.2. Phạm vi Dữ liệu & Điều kiện Cấp/Thu hồi Quyền
- **Phạm vi Bác sĩ (`DOCTOR`)**:
  - Chỉ xem và xử lý ca cùng cơ sở; mọi đọc/ghi kiểm tra facility của user, study, visit và các quan hệ cha/con ở server.
  - Bản ghi ca thật phải có `facility_id`; không cho phép orphan hoặc cross-facility relation. Chuyển cơ sở là workflow có audit, không cập nhật trực tiếp qua client.
  - Ghi mask, caliper, CDSS hoặc review yêu cầu lease còn hiệu lực và `expected_revision` khớp.
- **Phạm vi Quản trị viên Toàn cục (`is_global_admin: true`)**:
  - Danh tính `dungxoan31@gmail.com` là tài khoản duy nhất có capability này. Với role `ADMIN`, quản trị liên cơ sở; với role `DOCTOR`, tác nghiệp lâm sàng ở mọi facility. `X-Facility-ID` chỉ là ngữ cảnh yêu cầu, không phải bằng chứng quyền.
- **Định danh bệnh nhân**: Patient ID nguồn là tùy chọn. Không bắt buộc nhập và không tự sinh Patient ID giả; nếu thiếu mã nguồn thì trường pseudonym để trống. Khóa kỹ thuật của hàng DB không được hiển thị hoặc diễn giải thành mã bệnh nhân.

### 3.2.3. Ma trận Phân quyền Chi tiết (Role-Permission Matrix)
Ký hiệu: **C** (Create - Tạo), **R** (Read - Xem), **U** (Update - Cập nhật), **D** (Delete - Xóa), **E** (Execute - Thực thi), **-** (Không có quyền).

| Mã Module | Chức năng / Hành động | Bác sĩ (`DOCTOR`) | Quản trị viên (`ADMIN`) | Kiểm soát bắt buộc |
|:---|:---|:---:|:---:|:---|
| **MOD-AUTH** | Cấp hồ sơ / đăng nhập | - / Google sign-in | Cấp trước hồ sơ DOCTOR / Google sign-in | Không public registration; chỉ user active có identity Google được liên kết mới mở phiên |
| | Đổi hoặc khôi phục mật khẩu | - | - | Ứng dụng không có mật khẩu; khôi phục Google account do Google xử lý |
| **MOD-CASE** | Tạo Visit/Study, xem worklist, upload/re-upload | C/R/U trong facility được cấp | C/R/U cho tài khoản admin kiêm DOCTOR ở mọi facility | Kiểm tra scope và audit phía server; không nhận facility/role từ client |
| | Claim/assign ca | U trong cơ sở | U theo governance | Không vượt facility; lease/revision server-side |
| | Vô hiệu hóa/xóa ca | - | U theo policy | Không hard-delete mặc định; lưu audit và xử lý file an toàn |
| **MOD-AI** | IQA, segmentation, calibration/measurements | E | E qua grant DOCTOR của tài khoản admin duy nhất | mm chỉ khi spacing/region hợp lệ |
| **MOD-HITL** | Sửa mask, review, batch save, telemetry | C/U | C/U qua grant DOCTOR của tài khoản admin duy nhất | Lease + expected revision; actor lấy từ token |
| **MOD-CDSS** | O-RADS/IOTA evaluation | E | E qua grant DOCTOR của tài khoản admin duy nhất | Doctor xác nhận input; versioned rules; thiếu input không tự phân tầng |
| **MOD-DIR** | Danh bạ cơ sở | C/R/U | C/R/U metadata theo policy | Không hard delete; facility enforced tại server |
| **MOD-ADM** | Tài khoản, cơ sở, model registry, audit, backup | - | C/R/U/E | Elevated actions có audit; model/file path allowlist |
| **MOD-RESEARCH** | Xuất gói nghiên cứu | E theo quyền được cấp | E/governance | Không xuất PHI; allowlist, review, provenance và audit; endpoint chính thức vẫn khóa RUO |

`ADMIN` trong bảng áp dụng cho tài khoản duy nhất cấu hình bằng `APP_ADMIN_EMAIL`. Tài khoản này đồng thời có grant `DOCTOR`; các quyền lâm sàng ở mọi cơ sở được thực thi theo grant Doctor và global facility scope.

### 3.2.4. Quy tắc Xử lý Truy cập Trái phép (Permission-Denied Handling)
1. **Thiếu/không hợp lệ token**: Trả `401` và dùng session an toàn; không lưu access token bền vững trong `localStorage`. Lưu trữ cookie chỉ khi thiết kế kèm HttpOnly/SameSite và CSRF controls.
2. **Sai quyền**: Trả `403`; không nhận role/capability/facility từ payload để quyết định quyền.
3. **Ngoài facility**: Dùng policy thống nhất, ưu tiên `404` để không lộ tài nguyên; ghi audit. Response không tiết lộ tên người đang giữ lease.
4. **Lease/revision conflict**: Trả `409 CASE_LEASE_CONFLICT` hoặc `409 REVISION_CONFLICT`; giữ bản nháp cục bộ an toàn, khóa thao tác ghi và không tự replay cho đến khi lease/revision mới được xác nhận.

---

## 3.3. DANH MỤC MODULE VÀ FEATURE (MASTER INVENTORY)

| Module ID | Module | Feature ID | Feature | Mô tả Nghiệp vụ | Actor | Priority | Trạng thái | Nguồn |
|:---|:---|:---|:---|:---|:---:|:---:|:---:|:---|
| **MOD-001** | Xác thực & Quản lý Phiên | **FEAT-001** | Google đăng nhập & Phiên | GIS ID token được xác minh server-side; chỉ mở phiên cho user active đã provisioned/linked. | Doctor, Admin | P0 | `IMPLEMENTED; deployment config required` | `/api/auth/google/config`, `/api/auth/google/callback` |
| | | **FEAT-002** | Cấp tài khoản | Admin cấp hồ sơ Doctor trước bằng email; không có public registration hoặc OTP. | Admin | P1 | `IMPLEMENTED` | `/api/admin/users` |
| | | **FEAT-003** | Đổi & Khôi phục Mật khẩu | Retired; ứng dụng không cung cấp password login, đổi hoặc khôi phục mật khẩu. | Không có | - | `RETIRED` | Khôi phục Google account do Google xử lý |
| **MOD-002** | Quản lý Ca khám & Lượt khám | **FEAT-004** | Tiếp nhận Ca khám | Doctor tạo/liên kết Visit và Study; patient identifier không bắt buộc, không tự sinh mã giả. | Doctor | P0 | `[UNVERIFIED]` | Cần đối chiếu cases/schema |
| | | **FEAT-005** | Tải ảnh Siêu âm & DICOM | Doctor upload ảnh; kiểm tra content, metadata, kích thước và PHI; giữ spacing per-axis/region khi hợp lệ. | Doctor | P0 | `[UNVERIFIED]` | Cần đối chiếu upload/parser |
| | | **FEAT-006** | Danh bạ Bệnh nhân | Danh bạ cơ sở có create/read/update; Patient ID nguồn tùy chọn, không hard-delete mặc định. | Doctor, Admin metadata | P1 | `[UNVERIFIED]` | Cần đối chiếu directory |
| | | **FEAT-007** | Danh sách Ca khám | Worklist lọc theo facility, trạng thái, ngày và laterality; không lộ dữ liệu chéo cơ sở. | Doctor, Admin metadata | P0 | `[UNVERIFIED]` | Cần đối chiếu cases |
| | | **FEAT-008** | Case Lease | Lease atomic, có TTL, actor/tab scope và expected revision cho mọi ghi. | Doctor | P0 | `[UNVERIFIED]` | Cần đối chiếu lease service |
| **MOD-003** | AI Suy luận & Đo lường | **FEAT-009** | Phân đoạn U-Net++ | Letterbox 512×512, mask chuyển ngược về tọa độ ảnh nguồn; Combo Loss `L_Dice + L_BCE`. | Doctor | P0 | `[UNVERIFIED]` | Cần model card/code/provenance |
| | | **FEAT-010** | Bản đồ Bất định | Chỉ hiển thị uncertainty được tạo và kiểm chứng; không gọi là xác suất ác tính. | Doctor | P1 | `[UNVERIFIED]` | Cần model/code evidence |
| | | **FEAT-011** | Đo Caliper D1/D2 | Mỗi region gắn transform; mm chỉ khi spacing/calibration hợp lệ, nếu không chỉ hiển thị px. | Doctor | P0 | `[UNVERIFIED]` | Cần đối chiếu đo lường |
| | | **FEAT-012** | Hiệu chuẩn Caliper | Doctor hiệu chuẩn theo image/region và version; ghi provenance, không dùng scalar giả định cho cả hai trục. | Doctor | P1 | `[UNVERIFIED]` | Cần đối chiếu calibration |
| **MOD-004** | Rà soát Human-in-the-Loop | **FEAT-013** | Canvas HITL | Brush/Eraser/Opacity/Zoom/Pan/Undo/Redo; lưu mask ở tọa độ ảnh nguồn. | Doctor | P0 | `[UNVERIFIED]` | Cần đối chiếu UI/API |
| | | **FEAT-014** | Tách Đa tổn thương | Region identity ổn định, gắn với ảnh, mask và review revision. | Doctor | P0 | `[UNVERIFIED]` | Cần đối chiếu region schema |
| | | **FEAT-015** | Lưu Phiên Rà soát | `doctor_action` ghi `ACCEPTED_RAW`/`MODIFIED`/`REJECTED_ALL`; `review_outcome` ghi rõ `NO_LESION_CONFIRMED` khi Doctor xác nhận. Mask rỗng chưa rà soát không đồng nghĩa bình thường. | Doctor | P0 | `[UNVERIFIED]` | Cần đối chiếu reviews |
| | | **FEAT-016** | Research Candidate Queue | Review không tự trở thành ground truth; yêu cầu governance, provenance và QC độc lập trước training/export. | System | P1 | `[UNVERIFIED]` | Cần đối chiếu data pipeline |
| | | **FEAT-017** | Bổ sung/Thay ảnh | Doctor đánh dấu `NEEDS_REUPLOAD`, nêu lý do và thay ảnh trong cùng Study; giữ lịch sử ảnh. | Doctor | P1 | `[UNVERIFIED]` | Cần đối chiếu image workflow |
| **MOD-005** | Hỗ trợ Ra quyết định (CDSS) | **FEAT-018** | O-RADS US v2022 | Rule versioned dùng đầy đủ descriptor; thiếu input là `INCOMPLETE`, shadowing không tự hạ risk. | Doctor | P0 | `[UNVERIFIED]` | ACR source verified; implementation open |
| | | **FEAT-019** | IOTA Simple Rules | Hiển thị feature/rule outcome; không đổi `abnormal` thành chẩn đoán malignancy. | Doctor | P0 | `[UNVERIFIED]` | Cần clinical/code validation |
| | | **FEAT-020** | IOTA ADNEX | Chỉ bật phần trăm khi version/covariates/missingness/validation được xác định và phê duyệt. | Doctor | P1 | `[OPEN]` | Cần clinical approval/evidence |
| **MOD-006** | Báo cáo & Đánh giá Dọc | **FEAT-021** | Bản nháp RUO | Chỉ hiển thị bản nháp nghiên cứu; số đo phải nêu px/mm cùng provenance hiệu chuẩn hợp lệ; phiếu chẩn đoán chính thức bị khóa server-side. | Doctor | P0 | `[UNVERIFIED]` | Cần đối chiếu API/UI |
| | | **FEAT-022** | So sánh Theo dõi | Chỉ so sánh khi có liên kết dữ liệu hợp lệ; không suy ra patient-level independence từ mã giả. | Doctor | P1 | `[OPEN]` | Quy tắc định danh/governance |
| **MOD-007** | Quản trị Hệ thống | **FEAT-023** | Quản lý Người dùng & Cơ sở | Admin quản lý tài khoản/capability/facility theo server-side policy. | Admin | P0 | `[UNVERIFIED]` | Cần đối chiếu admin API |
| | | **FEAT-024** | Model Registry | Checkpoint từ managed allowlist, xác minh provenance/signature, stage/health-check/rollback trước activate. | Admin | P0 | `[UNVERIFIED]` | Cần đối chiếu registry |
| | | **FEAT-025** | Nhật ký Kiểm toán | Append-only ở tầng ứng dụng; không gọi WORM tuyệt đối nếu chưa có kiểm soát độc lập. | Admin | P0 | `[UNVERIFIED]` | Cần đối chiếu storage/threat model |
| | | **FEAT-026** | Xuất Dữ liệu Nghiên cứu | Chỉ export dữ liệu allowlist đã kiểm duyệt; Doctor được cấp quyền theo policy, Admin quản trị approval/governance. | Doctor, Admin governance | P1 | `[OPEN]` | Cần chốt policy và kiểm tra server-side |
| | | **FEAT-027** | Bảng Điều khiển Phân tích | Thống kê phục vụ quản trị; không lộ PHI và cần role/scope kiểm tra server-side. | Admin | P1 | `[UNVERIFIED]` | Cần đối chiếu API |
| **MOD-008** | Thông báo & Tương tác | **FEAT-028** | Thông báo | Enum/version, dedup theo recipient, retry/ack; chỉ gọi realtime khi có cơ chế tương ứng. | Doctor, Admin | P1 | `[UNVERIFIED]` | Cần đối chiếu notification service |
| | | **FEAT-029** | Ghi nhận Phản hồi | Tiếp nhận phản hồi không chứa PHI không cần thiết. | Doctor | P2 | `[UNVERIFIED]` | Cần đối chiếu API |

---

## 3.4. ĐẶC TẢ CHỨC NĂNG CHI TIẾT (FUNCTIONAL REQUIREMENTS)

### 3.4.1. FN-001: Đăng nhập & Cấp phát Phiên làm việc (Authentication & Session)
* **ID & Tên**: `FN-001: Đăng nhập Google và cấp phiên`.
* **Mục tiêu Nghiệp vụ**: Xác minh Google ID token ở server và chỉ cấp phiên cho hồ sơ nội bộ active đã được cấp trước.
* **Actor & Quyền**: User có grant `DOCTOR` hoặc `ADMIN`; danh tính cấu hình `dungxoan31@gmail.com` có cả hai grant và phạm vi toàn facility.
* **Điều kiện tiên quyết (Preconditions)**: `GOOGLE_CLIENT_ID` và `APP_ADMIN_EMAIL` được cấu hình; hồ sơ tài khoản tồn tại và active.
* **Điểm kích hoạt (Trigger)**: Người dùng chọn nút Google trên màn hình `#login`.
* **Dữ liệu đầu vào**: Google credential ID token cùng `g_csrf_token` trong body/cookie theo double-submit check của GIS redirect flow. Không ghi token vào log hoặc database.
* **Luồng xử lý chính (Main Flow)**:
  1. GIS chuyển credential tới `POST /api/auth/google/callback`; trang lấy client configuration từ `GET /api/auth/google/config`.
  2. Server so sánh CSRF token và xác minh chữ ký, issuer, audience, expiry, `email_verified` bằng verifier Google.
  3. Server tìm hồ sơ đã liên kết bằng Google `sub`; lần liên kết đầu chỉ khớp email đã xác minh trên hồ sơ được cấp trước và chấp nhận Gmail/Google Workspace có hosted-domain khớp email.
  4. Email ngoài miền Google không tự liên kết: tạo trạng thái chờ admin xác minh/link; user chưa active, không có grant đăng nhập hợp lệ hoặc chưa được cấp hồ sơ nhận phản hồi từ chối chung.
  5. Sau khi xác thực tài khoản, server ghi audit event và phát hành phiên cookie. Các grant, user ID và facility scope chỉ lấy từ database.
* **Luồng thay thế (Alternative Flows)**: Google xác thực thành công nhưng email chưa được liên kết an toàn thì chuyển sang bước admin xác minh identity; không mở phiên cho đến khi quy trình quản trị hoàn tất.
* **Luồng ngoại lệ (Exception Flows)**: CSRF/credential sai, token hết hạn hoặc sai client, user không tồn tại/không active, role grant không hợp lệ đều nhận phản hồi từ chối chung. Rate limit được áp dụng; response không cho biết email đã có tài khoản hay chưa.
* **Tiêu chí Nghiệm thu (Acceptance Criteria)**:
  - GIS login cấp phiên cho user active đã liên kết; token sai, email chưa xác minh, CSRF sai hoặc account chưa provisioned không cấp phiên.
  - Không có password login, đăng ký, quên/đặt lại mật khẩu, OTP hay đường đăng nhập dự phòng.
  - Tài khoản cấu hình có đồng thời ADMIN + DOCTOR trên mọi facility; DOCTOR khác vẫn bị giới hạn facility được cấp.

---

### 3.4.2. FN-002: Khởi tạo Ca khám & Đăng ký Lượt khám Siêu âm (Study Intake)
* **ID & Tên**: `FN-002: Tiếp nhận Hồ sơ & Khởi tạo Ca Siêu âm (Intake Workflow)`.
* **Mục tiêu Nghiệp vụ**: Thiết lập phiên làm việc mới cho một lượt khám siêu âm buồng trứng của bệnh nhân, gán mã lượt khám duy nhất theo định dạng 6 chữ số (`VisitNo`), liên kết Cơ sở Y tế và cấu hình khảo sát tổn thương bên Trái/Phải/Hai bên.
* **Actor & Quyền**: `DOCTOR`.
* **Điều kiện tiên quyết**: Đã đăng nhập và chọn đúng cơ sở y tế đang làm việc.
* **Điểm kích hoạt**: Người dùng bấm tab "Tiếp nhận" (`#intake`) từ thanh điều hướng chính.
* **Dữ liệu đầu vào**:
  - `patient_directory_id` (UUID, Tùy chọn): ID chọn từ danh bạ bệnh nhân cơ sở.
  - Thông tin hành chính định danh (ví dụ tên) chỉ lưu trong clinical identity store khi nghiệp vụ/chính sách cho phép; không chép sang research store.
  - `age_bucket` (String, Tùy chọn, chỉ thu thập cho mục đích đã được duyệt; không gửi ngày sinh hoặc tuổi chính xác trong payload Study mặc định).
  - `study_date` (String, Bắt buộc, định dạng YYYY-MM-DD).
  - `ovary_side` (Enum, Bắt buộc, giá trị: `LEFT`, `RIGHT`, `BILATERAL`, `UNKNOWN`).
  - `ovary_status_by_side` (Map tùy chọn, key `LEFT`/`RIGHT`; value `NORMAL`, `ABNORMAL`, `RESECTED`, `NOT_VISUALIZED`, `IMAGE_MISSING`, `NOT_ASSESSED`, `UNKNOWN`). Bên không thấy/thiếu ảnh không được mặc định là bình thường.
  - `device_vendor` (String, Tùy chọn, tối đa 50 ký tự, ví dụ: "GE Healthcare", "Philips").
  - `clinical_indication` (Text, Tùy chọn, tối đa 2000 ký tự).
  - `Idempotency-Key` (Header, Bắt buộc; scope theo actor, operation và facility; cùng key/payload replay cùng resource, khác payload trả 409).
* **Luồng xử lý chính**:
  1. DOCTOR gửi `POST /api/cases` kèm Authorization và Idempotency-Key; không nhận `role`, `facility_id`, `doctor_id` hoặc patient identifier do client tự gán.
  2. Hệ thống kiểm tra khóa Idempotency Key trong bảng `studies`. Nếu đã tồn tại bản ghi khớp mã digest, trả về kết quả đã lưu trước đó.
  3. Mở giao dịch CSDL (Transaction):
     - Lấy giá trị chuỗi số tự tăng singleton từ bảng `visit_number_sequences`.
     - Tạo/liên kết Visit và Study trong cùng transaction; `visit_code`/`visit_no` policy phải được chốt thống nhất trước khi API sign-off. Study thật phải có `visit_id` và `facility_id`; migration dữ liệu cũ cần xử lý orphan trước khi áp constraint.
     - Không sinh patient identifier. Nếu có source PID hợp lệ và được phép, chỉ lưu HMAC trong research store; nếu không có thì trường pseudonym để trống.
     - Tạo Study với `status: "PENDING"`, `review_revision: 0` và facility non-null đã xác minh.
  4. Giao dịch commit thành công; tạo bản ghi `audit_logs` với `action_type: "CREATE_STUDY"`.
  5. Trả HTTP 201 Created kèm `study_id`, `visit_id` và schema đã được đối chiếu; không trả PHI ngoài nhu cầu clinical workflow.
  6. Frontend tự động chuyển hướng người dùng sang giao diện nạp ảnh hoặc Workstation.
* **Luồng ngoại lệ**:
  - *Mã lượt khám cạn không gian*: Trả `409 VISIT_NUMBER_EXHAUSTED`, rollback và không tạo một phần Visit/Study. Quy tắc mở rộng mã là `[OPEN]`.
  - *Vi phạm định dạng ngày khám hoặc bên buồng trứng*: Trả về HTTP 422 Unprocessable Entity kèm mô tả lỗi trường dữ liệu cụ thể.
* **Tiêu chí Nghiệm thu**:
  - *Given*: DOCTOR điền đủ trường bắt buộc và chọn khảo sát bên phải.
  - *When*: Bấm nút "Tạo ca khám".
  - *Then*: Trả HTTP 201, Study `PENDING`, key replay không tạo bản ghi trùng; Patient ID không bắt buộc và không được tự tạo.

---

### 3.4.3. FN-003: Tải ảnh Siêu âm & Trích xuất Siêu dữ liệu Kỹ thuật (Image Upload & DICOM Parsing)
* **ID & Tên**: `FN-003: Nạp Tập tin Hình ảnh & Trích xuất Pixel Spacing`.
* **Mục tiêu Nghiệp vụ**: Tải lên các tệp ảnh siêu âm định dạng chuẩn y tế DICOM (.dcm) hoặc định dạng đồ họa (.png, .jpg), kiểm tra tính toàn vẹn, tính mã băm SHA-256 chống trùng lặp và tự động trích xuất tỉ lệ thước đo vật lý (`PixelSpacing`).
* **Actor & Quyền**: `DOCTOR`.
* **Điều kiện tiên quyết**: Study cùng facility đã được tạo. Upload ảnh đầu tiên trên Study `PENDING` được phép trước khi mở Workstation; mọi thay thế sau đó yêu cầu lease còn hiệu lực và revision khớp.
* **Điểm kích hoạt**: Thao tác Kéo - Thả ảnh hoặc bấm nút "Chọn ảnh từ máy" tại màn hình tiếp nhận hoặc Workstation.
* **Dữ liệu đầu vào**:
  - `study_id` (UUID, Bắt buộc).
  - `file` (Binary Stream, Bắt buộc, định dạng DICOM, PNG, JPG; giới hạn là cấu hình triển khai, chưa đối chiếu. Nếu `MAX_UPLOAD_BYTES=26,214,400` được xác nhận thì ghi `25 MiB` `[UNVERIFIED]`).
  - `laterality` (Enum: `LEFT`, `RIGHT`, `UNKNOWN`; trạng thái không thấy/đã cắt/ảnh thiếu được ghi riêng, không giả định NORMAL).
* **Luồng xử lý chính**:
  1. Client gửi `POST /api/upload` dạng `multipart/form-data`.
  2. Máy chủ đọc luồng dữ liệu byte, tính toán mã băm SHA-256 (`source_content_sha256`).
  3. Kiểm tra tính trùng lặp bằng `UNIQUE(study_id, source_content_sha256)`; cùng nội dung ở hai Study khác nhau không bị unique toàn cục chặn.
  4. Phân tích loại tệp:
      - Nếu là DICOM: kiểm tra parser, transfer syntax, metadata và `Ultrasound Regions`; ánh xạ Pixel Spacing Value 1 sang row/y, Value 2 sang column/x và giữ provenance cùng source image/frame/US Region theo §3.16.5. Thiếu hoặc mơ hồ provenance thì calibration là `UNKNOWN`, không suy ra mm. Không khẳng định OCR đã loại burned-in PHI nếu chưa có bằng chứng.
     - Nếu là PNG/JPG: giải mã an toàn, kiểm tra pixel budget; calibration mặc định `UNKNOWN` trừ khi có hiệu chuẩn được xác nhận.
  5. Lưu file qua staging trong storage root, ghi metadata, atomic rename/cleanup có durable state; canonical path phải nằm dưới storage root và phải từ chối `..`, symlink, junction hoặc reparse-point escape. Fsync/commit ordering và crash recovery là `[OPEN: IMPLEMENTATION EVIDENCE]`.
  6. Tạo image record với source dimensions, hash, region metadata và `quality_status`; spacing không hợp lệ là NULL/UNKNOWN, không đổi thành 0.
  7. Trả HTTP 201 khi tạo ảnh mới; response schema, async status và retry semantics cần đối chiếu OpenAPI.
* **Luồng ngoại lệ**:
  - *Tệp bị hỏng hoặc sai định dạng*: OpenCV/Pydicom không giải mã được $\rightarrow$ Trả về HTTP 400 Bad Request (`{"detail": "Tệp hình ảnh không hợp lệ hoặc bị lỗi cấu trúc dữ liệu."}`).
  - *Trùng SHA-256 trong cùng Study*: Trả `409 ERR_DUPLICATE_IMAGE_HASH`; cùng idempotency key và payload thì replay resource đã tạo.
  - *Kích thước vượt giới hạn đã cấu hình*: target HTTP 413; giá trị byte và thông điệp UI phải khớp cấu hình backend/proxy `[UNVERIFIED]`.
* **Tiêu chí Nghiệm thu**:
  - *Given*: Ảnh DICOM có spacing hợp lệ và region xác định.
  - *When*: DOCTOR tải ảnh lên.
  - *Then*: Trả HTTP 201 khi mới tạo; spacing theo trục/region được lưu kèm provenance. Nếu spacing thiếu/sai, chỉ cho phép đo px cho đến khi hiệu chuẩn.

---

### 3.4.4. FN-004: Quản lý Khóa Thuê Ca Độc quyền (Case Lease Concurrency Guard)
* **ID & Tên**: `FN-004: Kiểm soát Quyền Thao tác Độc quyền (Distributed Case Lease)`.
* **Mục tiêu Nghiệp vụ**: Cấp lease có TTL và kiểm soát optimistic revision để giảm xung đột ghi; không tuyên bố loại bỏ hoàn toàn mọi mất dữ liệu.
* **Actor & Quyền**: `DOCTOR`.
* **Điều kiện tiên quyết**: Bác sĩ mở ca khám tại màn hình Workstation Viewer.
* **Điểm kích hoạt**: Người dùng nhấp mở ca từ Worklist hoặc sự kiện kích hoạt tab trình duyệt.
* **Dữ liệu đầu vào**:
  - `study_id` (UUID trong đường dẫn URL).
  - Payload: `LeaseAcquireRequest(tab_id, page_instance_id)`; hai giá trị chỉ nhận dạng tab/page, không thay thế user identity từ auth context.
* **Response target**: `LeaseResponse(lease_token, expires_at, lease_generation, expected_review_revision, owner_display)`. Token do server sinh, chỉ trả cho owner hiện tại và chỉ lưu dạng hash; thông tin xung đột không nêu tên hoặc dữ liệu định danh người giữ lease.
* **Luồng xử lý chính**:
  1. Khi mở Workstation, Client gửi `POST /api/workspace/cases/{study_id}/lease`.
  2. Máy chủ kiểm tra bảng `case_leases` với khóa chính `study_id`:
     - *Trường hợp 1 (Chưa có lease hoặc lease hết hạn)*: Trong transaction atomic `BEGIN IMMEDIATE`, compare-and-swap theo study/owner/tab/token/expiry; kiểm tra row count. Token do server sinh, client không chọn; chỉ lưu token hash.
     - *Trường hợp 2 (Cùng người dùng gia hạn trên cùng Tab)*: Cập nhật thời hạn `expires_at` thêm 15 phút.
     - *Trường hợp 3 (Lease còn hiệu lực do phiên khác giữ)*: Từ chối HTTP 409 `CASE_LEASE_CONFLICT`; chỉ trả thông tin tối thiểu, không lộ tên đầy đủ.
  3. Client heartbeat theo TTL đã cấu hình. TTL server là nguồn sự thật; unload/DELETE chỉ best effort. Nếu chỉ có polling, UI không hứa thông báo realtime.
  4. Mọi write kèm `lease_token`, `expected_review_revision` và idempotency key. Mất lease trả `409`, draft không bị xóa hoặc replay tự động.
* **Luồng ngoại lệ**:
  - *Sai role*: `403`; *lease hết hạn/phiên khác giữ hoặc revision cũ*: `409 CASE_LEASE_CONFLICT`/`409 REVISION_CONFLICT`.
* **Tiêu chí Nghiệm thu**:
  - *Given*: Bác sĩ A đang mở ca `000012` trên Tab 1.
  - *When*: Bác sĩ B cố tình mở ca `000012` trên máy khác.
  - *Then*: Giao diện chuyển sang Chỉ Đọc, hiển thị thông báo chung rằng lease đang được giữ hoặc revision đã cũ, không tiết lộ danh tính người giữ lease; nút Lưu bị vô hiệu hóa và draft được giữ.

---

### 3.4.5. FN-005: Suy luận Phân đoạn AI & Trích xuất Mặt nạ (Deep Learning Segmentation)
* **ID & Tên**: `FN-005: Phân đoạn Khối U Tự động bằng U-Net++`.
* **Mục tiêu Nghiệp vụ**: Dùng model artifact đã được quản trị `[UNVERIFIED]` để tạo candidate mask RLE cho DOCTOR rà soát; không cam kết độ chính xác. Score/uncertainty chỉ xuất hiện nếu model card định nghĩa và có evidence.
* **Actor & Quyền**: `DOCTOR`.
* **Điều kiện tiên quyết**: Ảnh siêu âm đã được lưu trong CSDL và mô hình AI đã nạp trọng số thành công vào bộ nhớ.
* **Điểm kích hoạt**: Người dùng bấm nút "AI Phân tích" hoặc hệ thống tự động suy luận khi tải ảnh vào Workstation.
* **Dữ liệu đầu vào**:
  - `image_id` (UUID của ảnh trong CSDL).
* **Luồng xử lý chính**:
  1. Client gửi `POST /api/predict/{image_id}`.
  2. Queue policy target là một job running và tối đa hai waiting; ngưỡng, thời gian chờ và `Retry-After` phải khớp config thực tế `[UNVERIFIED]`. Queue full trả `503 QUEUE_FULL` kèm `Retry-After`; timeout trả `503 INFERENCE_TIMEOUT`. Không tạo prediction giả. CPU fallback chỉ được xem là thành công khi inference CPU thực sự hoàn tất với model/version đã pin; khi thành công trả `200` hoặc `202` theo contract và ghi device provenance, nếu thất bại trả `503`.
  3. Nạp ảnh gốc từ đĩa cứng, chuyển qua mô-đun `UltrasoundPreprocessor`:
     - Thực hiện thuật toán Letterbox Resize về kích thước chuẩn $512 \times 512 \times 3$ với tỷ lệ co giãn đồng dạng, bù màu đen đối xứng hai bên.
     - Tính toán chỉ số chất lượng ảnh IQA (Laplacian Variance, Signal-to-Noise Proxy).
  4. Đưa Tensor qua mô hình **U-Net++ (Backbone ResNet34 scSE Attention)**; cấu hình loss huấn luyện mục tiêu là `L_Dice + L_BCE`:
     - Tính toán đầu ra Sigmoid Probability Map kích thước $512 \times 512$.
     - Áp dụng ngưỡng nhị phân $0.5$ để tạo Binary Mask.
     - Trả score/uncertainty chỉ khi model card định nghĩa và có evidence; các giá trị này không phải xác suất ác tính hoặc độ tin cậy lâm sàng.
     - Sinh bản đồ bất định Entropy Map ($H = -p\log p - (1-p)\log(1-p)$) và nén thành ảnh PNG trong suốt.
  5. Đảo ngược phép biến đổi hình học (Inverse Letterbox Transformation) để đưa tọa độ mặt nạ về đúng kích thước pixel gốc của ảnh ban đầu.
  6. Nén mặt nạ thành chuỗi Run-Length Encoding (RLE) chuẩn JSON.
  7. Tính Caliper sơ bộ ở tọa độ ảnh nguồn; quy đổi mm chỉ khi calibration/US region hợp lệ.
  8. Lưu bản ghi vào bảng `predictions`; target trả `200` khi hoàn tất đồng bộ hoặc `202 + job_id` nếu chuyển sang xử lý bất đồng bộ. Chỉ một contract được giữ sau khi reconcile OpenAPI `[OPEN]`.
* **Tiêu chí Nghiệm thu**:
  - *Given*: Một ảnh siêu âm có khối u nang dạng đặc kích thước $640 \times 480$.
  - *When*: Gọi API `/api/predict/{image_id}`.
  - *Then*: Trả kết quả segmentation và measurement provenance. Thời gian 500 ms GPU/1.5 s CPU chỉ là `[TARGET][UNVERIFIED]` cho đến khi có benchmark log và hardware fixture.

---

### 3.4.6. FN-006: Đo lường Caliper Tự động & Thủ công (Caliper Measurements)
* **ID & Tên**: `FN-006: Đo lường Kích thước Tổn thương theo Chuẩn Lâm sàng`.
* **Mục tiêu Nghiệp vụ**: Ước lượng và cho phép DOCTOR rà soát hai đường kính vuông góc D1/D2 trên ảnh nguồn; phương pháp và sai số cần validation trước mọi claim về độ chính xác.
* **Actor & Quyền**: `DOCTOR`.
* **Điều kiện tiên quyết**: Đã có mặt nạ tổn thương (do AI dự đoán hoặc do bác sĩ vẽ).
* **Điểm kích hoạt**: Mặt nạ thay đổi sau thao tác vẽ/tẩy, hoặc bác sĩ kích hoạt chế độ Caliper thủ công trên giao diện.
* **Thuật toán & Quy tắc Tính toán**:
  - **Minimum Area Bounding Box / PCA**: Có thể tạo ước lượng D1/D2 theo px trong tọa độ ảnh nguồn. Nếu báo cáo mm, phải transform contour sang mặt phẳng vật lý theo §3.16.5 trước khi suy ra các trục; không scale một D1/D2 scalar pixel bằng một spacing trung bình hoặc một trục.
  - Mọi mask/caliper được lưu trong hệ `IMAGE_SOURCE_PIXELS`, kèm `source_width`, `source_height` và `preprocess_transform`; Canvas là viewport.
  - Transform preprocessing phải lưu scale/padding/version; pointer hoặc model coordinate được đổi bằng `p_source = T⁻¹(p_view_or_model)`, rồi kiểm tra/clamp trong bounds ảnh nguồn trước khi rasterize hoặc persist.
  - **Quy đổi vật lý**: dùng `row_spacing_mm` (`sy`) và `column_spacing_mm` (`sx`) cùng provenance source image/frame/US Region; công thức cho segment, area, perimeter và mask-derived D1/D2 được quy định tại §3.16.5. Một scalar caliper không tạo cặp spacing.
  - Nếu spacing thiếu/không hợp lệ, provenance không khớp, region mơ hồ hoặc thuật toán chưa hỗ trợ transform theo hai trục, chỉ hiển thị px/`unknown`, giữ mm là NULL và không đánh giá CDSS phụ thuộc mm. Không dùng 0 làm dữ liệu thiếu.
* **Tiêu chí Nghiệm thu**:
  - *Given*: Mặt nạ nằm trong tọa độ ảnh nguồn và calibration per-axis hợp lệ.
  - *When*: Hệ thống thực hiện đo Caliper.
  - *Then*: D1/D2 gắn với image, region, calibration version và review revision; sai số chỉ được công bố sau benchmark có artifact.

---

### 3.4.7. FN-007: Tinh chỉnh Mặt nạ Trực quan Human-in-the-Loop (Interactive Review)
* **ID & Tên**: `FN-007: Thao tác Chỉnh sửa Biên dạng Tổn thương (Canvas Brush & Eraser)`.
* **Mục tiêu Nghiệp vụ**: Cho phép bác sĩ dùng bút vẽ và tẩy để chỉnh sửa mặt nạ AI; quyết định cuối cùng thuộc bác sĩ trong phạm vi thông tin và công cụ hệ thống cung cấp. Tính đầy đủ của công cụ và kiểm soát này `[UNVERIFIED]`.
* **Actor & Quyền**: `DOCTOR` (phải nắm giữ `CaseLease`).
* **Điểm kích hoạt**: Bác sĩ chọn công cụ Brush hoặc Eraser trên thanh công cụ Canvas Workstation.
* **Dữ liệu đầu vào**:
  - Bán kính nét vẽ (`brush_size`: từ 1 đến 50 pixel).
  - Tọa độ pointer được quy đổi từ CSS/device pixels sang `IMAGE_SOURCE_PIXELS` bằng phép biến đổi affine xác định và nghịch đảo đã version hóa.
  - Hành động: `draw` (thêm pixel vào mask), `erase` (loại bỏ pixel khỏi mask).
* **Luồng xử lý chính**:
  1. Client có thể dùng buffer hiển thị; canonical mask/RLE luôn gắn kích thước ảnh nguồn, transform và revision.
  2. Khi bác sĩ nhấn chuột trái và di chuyển:
     - Thuật toán Bresenham nối liền các điểm tọa độ di chuột thành các đường tròn bán kính `R`.
     - Cập nhật trực tiếp vào mảng nhị phân và lớp màu Overlay trên thẻ `<canvas>`.
  3. Dùng Pointer Events với pointer capture; xử lý `pointerup`, `pointercancel`, mất focus và kéo ra ngoài canvas để không làm treo nét vẽ. Zoom giữ điểm neo theo pointer/viewport; pan được clamp để ảnh còn truy cập được. CSS pixels, backing-store pixels và devicePixelRatio phải được quy đổi riêng; undo/redo dùng snapshot hoặc delta có memory budget đã đo.
  4. Mỗi stroke hoàn tất tạo một điểm lịch sử undo (tối đa 30 bước theo target); history không làm thay đổi canonical mask cho đến khi được commit.
  5. Sau khi mask/calibration đổi, UI cần cập nhật số đo theo source-coordinate transform; worker/latency và responsiveness `[UNVERIFIED]`.
  6. Khi hoàn tất, bác sĩ bấm nút **"Lưu Rà Soát"** (`Save Review`):
     - `doctor_action` ghi `ACCEPTED_RAW`, `MODIFIED` hoặc `REJECTED_ALL`; `review_outcome` là `LESION_PRESENT`, `NO_LESION_CONFIRMED` hoặc `INCOMPLETE` do Doctor chọn. Mask rỗng chưa xác nhận là `UNREVIEWED`, không tự suy ra bình thường.
     - Gửi `POST /api/review` kèm dữ liệu RLE mặt nạ đã xác nhận.
     - Hệ thống tăng số hiệu sửa đổi `review_revision` của ca khám, lưu bản ghi vào bảng `reviews`.
     - `MODIFIED` chỉ tạo research candidate; không tự coi là ground truth hoặc đưa vào training trước khi governance, QC, consent và provenance được xác nhận.
* **Tiêu chí Nghiệm thu**:
  - *Given*: Bác sĩ tẩy đi một vùng nhô ra của mặt nạ AI dự đoán sai.
  - *When*: Bấm "Lưu Rà Soát".
  - *Then*: Mặt nạ mới được lưu thành công vào CSDL với `doctor_action = "MODIFIED"`, thước đo D1/D2 được cập nhật lại theo hình dạng mới, phiên rà soát được tạo trong `reviews`.
  - `B`/`E` chỉ hoạt động khi canvas được focus và không có input/textarea/contenteditable đang focus. `Ctrl+Z`/`Ctrl+Y` là undo/redo; Enter đơn lẻ không submit. `Ctrl+Enter` chỉ mở bước xác nhận lưu.

---

### 3.4.8. FN-008: Động cơ Suy luận Phân tầng Nguy cơ O-RADS US v2022 (CDSS Engine)
* **ID & Tên**: `FN-008: Hỗ trợ Ra quyết định Phân loại O-RADS Tất định`.
* **Mục tiêu Nghiệp vụ**: Đối chiếu descriptors đã được DOCTOR xác nhận với bộ quy tắc versioned của ACR O-RADS US v2022 để hiển thị risk category và reason codes. Đây là hỗ trợ RUO, không phải chẩn đoán mô bệnh học hoặc chỉ định xử trí.
* **Actor & Quyền**: `DOCTOR`.
* **Nguồn và trạng thái**: `[VERIFIED]` ACR, *O-RADS US v2022 — Assessment Categories* (Nov 2022), `SRC-10`. Bộ rule triển khai và clinical approval vẫn `[OPEN]` cho đến khi có versioned table, reviewer và regression evidence.
* **Input tối thiểu**: lesion type, morphology/contour, locularity, solid component/papillary projections, size, color score, shadowing descriptor, menopausal context và các dấu hiệu ngoài buồng trứng mà rule yêu cầu. Tất cả input phải có source/revision và trạng thái clinician-confirmed.
* **Quy tắc an toàn**:
  - Thiếu descriptor cần thiết hoặc ảnh không đủ chất lượng: trả `INCOMPLETE/UNDETERMINED`; không tự gán category thấp.
  - ACR ghi follicle tiền mãn kinh `≤3 cm`; quy tắc dự án yêu cầu `<30 mm`. Đúng `30 mm` là `[OPEN: CLINICAL APPROVAL]` và không được tự động phân loại cho đến khi được duyệt.
  - Shadowing một mình không làm thành O-RADS 2. Theo ACR v2022, khối đặc bờ nhẵn, CS 1 (± shadowing) là O-RADS 3; khối đặc bờ nhẵn có shadowing đạt tiêu chí (diffuse/broad, không phải refractive artifact) và CS 2–3 cũng là O-RADS 3; khối đặc bờ nhẵn không có shadowing đạt tiêu chí và CS 2–3 là O-RADS 4; khối đặc bờ nhẵn CS 4 (± shadowing) và khối đặc bờ không đều ở mọi CS là O-RADS 5.
  - Descriptor của nang, tổn thương điển hình lành tính, chồi nhú, ascites và peritoneal nodules phải được đánh giá theo toàn bộ bảng ACR versioned; không dùng luật rút gọn hoặc một dấu hiệu độc lập để override.
  - Kết quả là risk category theo hệ thống phân tầng, không phải xác suất cá thể hay kết luận “lành tính/ác tính” của người bệnh; không tạo khuyến nghị điều trị tự động.
* **Output contract**: `rule_version`, `input_completeness`, `clinician_confirmed`, `reason_codes`, `risk_category` và `assessment_status` (`CURRENT`/`STALE`/`INCOMPLETE`). Kết quả gắn `mask_sha256`, `review_revision`, `calibration_version` nếu có phụ thuộc số đo và stale khi nguồn đổi.
* **Tiêu chí Nghiệm thu**:
  - *Given*: Input thiếu color score hoặc morphology cần thiết.
  - *When*: Đánh giá O-RADS.
  - *Then*: Không trả category thấp; trả trạng thái `INCOMPLETE` và liệt kê field thiếu.

---

### 3.4.9. FN-009: Đánh giá Nguy cơ Ác tính theo IOTA Simple Rules & ADNEX
* **ID & Tên**: `FN-009: Hỗ trợ Ra quyết định Lâm sàng theo Chuẩn IOTA`.
* **Mục tiêu Nghiệp vụ**: Hỗ trợ đối chiếu 10 đặc điểm IOTA Simple Rules và, chỉ khi được phê duyệt/đối chứng, mô hình IOTA ADNEX. Kết quả feature/risk không phải chẩn đoán mô bệnh học hoặc xác suất đã hiệu chỉnh cho người bệnh cụ thể.
* **Actor & Quyền**: `DOCTOR`.
* **Quy tắc IOTA Simple Rules**:
  - `[VERIFIED]` Nguồn IOTA phân biệt B-features only, M-features only và inconclusive; Simple Rules gốc không phải một mô hình phần trăm nguy cơ. Phạm vi nguồn mô tả các khối phần phụ được chọn phẫu thuật; không khái quát sang nhóm khác hoặc dùng nội dung tài liệu này như chẩn đoán.
  - **Tiêu chí Lành tính (Benign - B)**:
    * `B1`: Nang đơn thùy (Unilocular cyst).
    * `B2`: Có thành phần đặc nhưng đường kính lớn nhất $< 7\text{ mm}$.
    * `B3`: Có bóng cản âm (Acoustic shadows).
    * `B4`: U nang đa thùy thành nhẵn, kích thước $< 100\text{ mm}$.
    * `B5`: Không có tín hiệu dòng máu trên siêu âm Doppler màu (Color score 1).
  - **Tiêu chí Ác tính (Malignant - M)**:
    * `M1`: U đặc có bề mặt không đều (Irregular solid tumor).
    * `M2`: Có cổ trướng (Ascites).
    * `M3`: Có ít nhất 4 cấu trúc chồi nhú.
    * `M4`: U nang đa thùy đặc có bờ không đều, kích thước $\ge 100\text{ mm}$.
    * `M5`: Tín hiệu Doppler màu rất mạnh (Color score 4).
  - **Quy tắc Kết luận**:
    * Chỉ có B features (ít nhất 1 B, không có M) $\rightarrow$ hiển thị `B-FEATURES ONLY (IOTA Simple Rules)`; không xác nhận mô bệnh học hoặc loại trừ mọi nguy cơ.
    * Chỉ có M features (ít nhất 1 M, không có B) $\rightarrow$ hiển thị `M-FEATURES ONLY (IOTA Simple Rules)`; không kết luận người bệnh mắc ung thư hoặc khối u ác tính.
    * Có cả B và M hoặc không có cả hai $\rightarrow$ `INCONCLUSIVE`; bác sĩ tiếp tục đánh giá theo quy trình chuyên môn.
  - Bóng cản âm có thể là một feature trong Simple Rules nhưng không tự nó là kết luận O-RADS 2, không khẳng định lành tính và không override các feature khác.
* **ADNEX**: `[OPEN: CLINICAL APPROVAL]` cho đến khi khóa rõ version, covariates, CA-125 policy, missing-data handling, implementation, validation cohort và model provenance. Khi chưa đủ điều kiện, không tính/hiển thị phần trăm; không thay bằng giá trị mặc định.
* **Output contract**: `rule_version`, `input_completeness`, `clinician_confirmed`, feature vector, `reason_codes` và assessment status. Stale khi mask/region/calibration/review revision đầu vào đổi.
* **Tiêu chí Nghiệm thu**:
  - *Given*: Bác sĩ tích chọn B1 và B3, không tích chọn bất kỳ tiêu chí M nào.
  - *When*: Động cơ IOTA xử lý.
  - *Then*: Hiển thị các benign features và rule version; không dùng nhãn như xác nhận mô bệnh học.

---

### 3.4.10. FN-010: Quản lý Danh mục Trọng số Mô hình AI (AI Model Registry)
* **ID & Tên**: `FN-010: Đăng ký & Kiểm soát Phiên bản Mô hình AI`.
* **Mục tiêu Nghiệp vụ**: Cho phép ADMIN quản lý model version có nguồn gốc tin cậy; không coi checksum do cùng client nhập là bằng chứng model an toàn.
* **Actor & Quyền**: `ADMIN` (yêu cầu quyền quản trị).
* **Điểm kích hoạt**: Màn hình quản trị mô hình tại route `#admin/models`.
* **Dữ liệu đầu vào**:
  - `model_name` (String, Bắt buộc, ví dụ: "U-Net++ ResNet34 scSE").
  - `version` (String, Bắt buộc, ví dụ: "v2.1.0").
  - `checkpoint_ref` (reference tới managed allowlist; không nhận path tùy ý).
  - manifest/signature/provenance từ nguồn tin cậy; SHA-256 là integrity check, không thay thế xác thực nguồn hoặc an toàn deserialization.
  - `description` (Text, Tùy chọn).
* **Luồng xử lý chính**:
  1. Admin gửi `POST /api/admin/models/register`.
  2. Server chỉ đọc artifact bên trong managed storage, kiểm tra canonical path, signature/manifest/provenance và format không thực thi unsafe deserialization.
  3. Nạp model vào staging, chạy health check; chỉ chuyển ACTIVE bằng atomic swap và giữ khả năng rollback.
  4. Cập nhật registry/manifest sau khi kiểm tra thành công; log actor, version, source, hash và kết quả.
* **Tiêu chí Nghiệm thu**:
  - *Given*: Quản trị viên khai báo đường dẫn tệp `checkpoints/unetplusplus_best.pth` với mã băm chính xác.
  - *When*: Gửi yêu cầu đăng ký.
  - *Then*: Chỉ activate khi evidence nguồn tin cậy, format an toàn, health check và rollback path đạt; behavior thực tế `[UNVERIFIED]` cho đến khi đối chiếu code/test.

---

## 3.5. ĐẶC TẢ USE CASE (USE CASE SPECIFICATION)

### 3.5.1. Bảng Tổng hợp Ma trận Actor - Use Case
| Mã Use Case | Tên Use Case | Primary Actor | Secondary Actor | Thuộc Module | Mức độ Ưu tiên |
|:---|:---|:---:|:---:|:---|:---:|
| **UC-001** | Đăng nhập Google | Doctor, Admin | Google Identity Services | MOD-001 | P0 (Bắt buộc) |
| **UC-002** | Admin cấp trước hồ sơ bác sĩ | Admin | Database | MOD-001 | P1 (Quan trọng)|
| **UC-003** | Khởi tạo ca siêu âm và lượt khám | Doctor | Database | MOD-002 | P0 (Bắt buộc) |
| **UC-004** | Tải ảnh siêu âm & trích xuất DICOM | Doctor | Pydicom, OpenCV | MOD-002 | P0 (Bắt buộc) |
| **UC-005** | Nhận quyền thuê ca độc quyền (Lease) | Doctor | Case Lease Service| MOD-002 | P0 (Bắt buộc) |
| **UC-006** | Yêu cầu AI phân đoạn tự động | Doctor | AI Inference Engine| MOD-003 | P0 (Bắt buộc) |
| **UC-007** | Xem bản đồ bất định (Uncertainty) | Doctor | Canvas Renderer | MOD-003 | P1 (Quan trọng)|
| **UC-008** | Hiệu chuẩn khoảng cách thước đo Caliper| Doctor | Image Service | MOD-003 | P1 (Quan trọng)|
| **UC-009** | Chỉnh sửa mặt nạ tổn thương bằng Brush/Eraser| Doctor | Mask Tools | MOD-004 | P0 (Bắt buộc) |
| **UC-010** | Tách và gán nhãn đa tổn thương (Regions)| Doctor | Region Review Engine| MOD-004 | P1 (Quan trọng)|
| **UC-011** | Lưu phiên rà soát lâm sàng (Save Review)| Doctor | Active Learning Queue| MOD-004 | P0 (Bắt buộc) |
| **UC-012** | Đánh dấu ảnh cần bổ sung/thay thế | Doctor | Image Quality Service | MOD-004 | P1 (Quan trọng)|
| **UC-013** | Đánh giá nguy cơ O-RADS & IOTA | Doctor | CDSS Rules Engine | MOD-005 | P0 (Bắt buộc) |
| **UC-014** | Xem bản nháp báo cáo nghiên cứu RUO | Doctor | Report Previewer | MOD-006 | P0 (Bắt buộc) |
| **UC-015** | Đối chiếu tiến triển dọc ca bệnh | Doctor | Database | MOD-006 | P1 (Quan trọng)|
| **UC-016** | Quản lý tài khoản & phân quyền người dùng| Admin | Database | MOD-007 | P0 (Bắt buộc) |
| **UC-017** | Đăng ký & nạp nóng trọng số mô hình AI| Admin | Model Registry | MOD-007 | P0 (Bắt buộc) |
| **UC-018** | Xem nhật ký kiểm toán hệ thống | Admin | Audit Subsystem | MOD-007 | P0 (Bắt buộc) |

### 3.5.2. Sơ đồ Use Case Tổng thể Hệ thống (Mermaid Diagram)
```mermaid
flowchart TB
    subgraph Actors["Tác Nhân Hệ Thống"]
        Doc["Bác sĩ Lâm sàng<br/>(DOCTOR)"]
        Adm["Quản trị viên<br/>(ADMIN)"]
    end

    subgraph ModuleAuth["Xác Thực & Phiên"]
        UC01["UC-001: Đăng nhập Google"]
        UC02["UC-002: Admin cấp hồ sơ DOCTOR"]
    end

    subgraph ModuleCases["Quản Lý Ca & Ảnh"]
        UC03["UC-003: Tạo Ca Khám Mới"]
        UC04["UC-004: Tải Ảnh Siêu Âm / DICOM"]
        UC05["UC-005: Khóa Thuê Ca (Case Lease)"]
    end

    subgraph ModuleWorkstation["Workstation Lâm Sàng (HITL)"]
        UC06["UC-006: AI Phân Đoạn U-Net++"]
        UC09["UC-009: Chỉnh Sửa Mask Brush/Eraser"]
        UC10["UC-010: Phân Tách Đa Tổn Thương"]
        UC11["UC-011: Lưu Phiên Rà Soát Review"]
        UC12["UC-012: Đánh dấu ảnh cần bổ sung"]
        UC13["UC-013: Suy Luận O-RADS & IOTA"]
        UC14["UC-014: Xem Bản Nháp Báo Cáo RUO"]
    end

    subgraph ModuleAdmin["Quản Trị Hệ Thống"]
        UC16["UC-016: Quản Lý Người Dùng"]
        UC17["UC-017: Nạp Trọng Số Mô Hình AI"]
        UC18["UC-018: Xem Nhật Ký Kiểm Toán"]
    end

    Doc --> UC01
    Doc --> UC03
    Doc --> UC04
    Doc --> UC05
    Doc --> UC06
    Doc --> UC09
    Doc --> UC10
    Doc --> UC11
    Doc --> UC12
    Doc --> UC13
    Doc --> UC14

    Adm --> UC01
    Adm --> UC02
    Adm --> UC16
    Adm --> UC17
    Adm --> UC18
```

### 3.5.3. Chi tiết các Use Case Trọng yếu

#### UC-011: Lưu Phiên Rà Soát Lâm Sàng (Save Review Workflow)
* **Mã & Tên**: `UC-011: Bác sĩ Lưu Đánh giá và Phê duyệt Mặt nạ Tổn thương`.
* **Primary Actor**: Bác sĩ Lâm sàng (`DOCTOR`).
* **Supporting Actor**: Động cơ Active Learning Queue, Audit Logger.
* **Trigger**: Bác sĩ bấm nút **"Lưu Rà Soát"** (`Save Review`) trên thanh điều khiển Workstation.
* **Preconditions**:
  1. Bác sĩ đã đăng nhập hợp lệ.
  2. Bác sĩ đang nắm giữ quyền thuê ca `CaseLease` còn thời hạn.
  3. Có mask để rà soát hoặc DOCTOR đã chọn và xác nhận rõ `NO_LESION_CONFIRMED`; mask rỗng chưa xác nhận vẫn là `UNREVIEWED`.
* **Postconditions**:
  1. Bản ghi mới được tạo trong bảng `reviews`; đo bằng mm chỉ có khi calibration hợp lệ, nếu không lưu px và để giá trị mm NULL.
  2. Phiên rà soát được liên kết chặt chẽ với ảnh `image_id` và dự đoán `prediction_id`.
  3. Review không tự trở thành ground truth/training data; candidate chỉ tạo sau governance, consent, provenance và QC độc lập.
  4. Trạng thái ca khám chuyển sang `REVIEWED` hoặc tăng `review_revision`.
* **Main Success Scenario**:
  1. Bác sĩ hoàn thành việc kiểm tra đường viền tổn thương, thước đo Caliper và đặc trưng CDSS.
  2. Bác sĩ bấm nút **"Lưu Rà Soát"**.
  3. Hệ thống Client thu thập:
     - Mặt nạ nhị phân hiện tại, mã hóa thành chuỗi RLE.
     - Caliper D1, D2, diện tích theo từng region; giá trị mm chỉ khi spacing/calibration hợp lệ.
     - Morphology do Doctor chọn (`lesion_morphology`) và clinical notes theo policy PHI.
     - Thời gian rà soát thực tế (`time_spent_seconds`).
     - Dữ liệu đánh giá CDSS và Caliper đính kèm.
  4. Client gửi `POST /api/review` với `Authorization`, `X-Case-Lease-Token`, `X-Case-Page-Instance-Id`, `Idempotency-Key` và `expected_review_revision`.
  5. Máy chủ xác thực user/facility/study, owner+tab+page+expiry của lease, idempotency payload và expected revision trong cùng transaction.
  6. Máy chủ mở giao dịch CSDL:
     - Ghi nhận `doctor_action` và `review_outcome` do DOCTOR xác nhận; không suy ra `NO_LESION_CONFIRMED` chỉ từ mask rỗng.
     - Mask rỗng chỉ hợp lệ khi DOCTOR chọn và xác nhận `NO_LESION_CONFIRMED`; nếu chưa xác nhận, giữ `UNREVIEWED` và từ chối hoàn tất.
     - Chèn review và audit event nguyên tử; tăng `review_revision`; đánh dấu region/caliper/CDSS phụ thuộc revision cũ là `STALE`.
     - Chỉ tạo research candidate theo consent, governance, provenance và QC độc lập; không tự đưa review vào training.
  7. Máy chủ commit giao dịch và trả về HTTP 201 Created kèm `ReviewModel`. Cùng key/payload trả lại cùng resource; cùng key với payload khác trả `409`.
  8. Client hiển thị thông báo thành công, vô hiệu hóa nút Lưu và kích hoạt chế độ xem lại (Snapshot View).
* **Alternative Flows**:
  - *Lưu hàng loạt nhiều ảnh trong cùng một ca*: `POST /api/reviews/batch` kiểm tra lease/revision cho tất cả ảnh rồi commit toàn batch trong một transaction; lỗi một region thì rollback toàn bộ, không phát notification/export trước commit.
* **Exception Flows**:
  - *Mất lease hoặc revision cũ*: Trả `409 CASE_LEASE_CONFLICT`/`409 REVISION_CONFLICT`; không nêu tên người giữ lease. Client khóa thao tác ghi và giữ draft.
  - *Lỗi mạng hoặc máy chủ không phản hồi*: Mặc định giữ draft trong bộ nhớ. Nếu bật lưu offline bền vững, chỉ lưu payload tối thiểu đã mã hóa, gắn user/session và TTL, không lưu key cạnh ciphertext; xóa khi logout, hết hạn hoặc đổi tài khoản. Retry chỉ sau khi auth, lease, revision và idempotency payload được xác minh lại; không tự replay draft cũ.

---

## 3.6. ĐẶC TẢ LUỒNG THAO TÁC & TIẾN TRÌNH HỆ THỐNG (FLOWS)

### 3.6.1. Tiến trình Tiếp nhận & Nạp ảnh Siêu âm (Intake & Upload Flow)
```mermaid
sequenceDiagram
    autonumber
    actor Doc as "Bác sĩ (DOCTOR)"
    participant UI as "Giao diện Web (SPA)"
    participant API as "FastAPI Backend"
    participant Storage as "File Storage"
    participant DB as "SQLite CSDL"

    Doc->>UI: "Mở màn hình intake và chọn facility đã được server cấp quyền"
    Doc->>UI: "Nhập dữ liệu clinical tối thiểu; Patient ID nguồn không bắt buộc"
    UI->>API: "POST /api/cases + Idempotency-Key"
    API->>API: "Xác thực Doctor, facility scope và schema"
    API->>DB: "Atomic create/link Visit và Study: PENDING"
    API-->>UI: "201 Created: study_id/visit_id; mã visit policy đang OPEN"
    Doc->>UI: "Chọn ảnh siêu âm nguồn"
    UI->>API: "POST /api/upload (Study PENDING; first image)"
    API->>API: "Kiểm tra content, size, decode, hash và PHI risk"
    alt "DICOM có spacing/region hợp lệ"
        API->>API: "Lưu spacing theo trục và US region với provenance"
    else "Spacing thiếu hoặc không đáng tin"
        API->>API: "Đặt calibration UNKNOWN; chỉ cho phép px"
    end
    API->>Storage: "Stage file dưới storage root; fsync/atomic finalize theo policy"
    API->>DB: "Commit image metadata/hash/quality status"
    API-->>UI: "201 Created; image version và calibration status"
    UI->>Doc: "Mở Workstation; không hiển thị mm nếu chưa hiệu chuẩn"
```

### 3.6.2. Tiến trình Tương tác Rà soát Lâm sàng & Động cơ CDSS (HITL Review & CDSS Flow)
```mermaid
sequenceDiagram
    autonumber
    actor Doc as "Bác sĩ Lâm sàng"
    participant View as "Canvas Workstation"
    participant Worker as "Web Worker Caliper"
    participant API as "FastAPI Backend"
    participant AI as "Mô hình U-Net++"
    participant DB as "SQLite CSDL"

    Doc->>View: "Mở ca khám từ Worklist"
    View->>API: "POST /api/workspace/cases/{id}/lease (Yêu cầu Lease)"
    API->>DB: "Atomic CAS acquire/renew; server TTL"
    API-->>View: "Lease token và revision context"
    View->>API: "POST /api/predict/{image_id} (Kích hoạt AI)"
    API->>AI: "Letterbox 512x512 -> Forward Tensor"
    AI-->>API: "Probability Map -> RLE Binary Mask & Uncertainty Map"
    API-->>View: "Trả về candidate mask RLE và Caliper ban đầu"
    View->>View: "Vẽ lớp phủ Mask lên Canvas y tế"
    Doc->>View: "Dùng cọ Brush / Eraser tinh chỉnh ranh giới"
    View->>Worker: "Gửi mảng nhị phân Mask sau chỉnh sửa"
    Worker->>Worker: "Thuật toán PCA & Min Area Bounding Box"
    Worker-->>View: "D1/D2 theo px hoặc mm khi per-axis/region calibration hợp lệ"
    View->>View: "Cập nhật đường đo Caliper trên màn hình"
    Doc->>View: "Chọn descriptor hình thái (vách, chồi, bóng cản âm)"
    View->>API: "POST /api/v1/cdss/evaluate (Đối chiếu CDSS)"
    API->>API: "Đánh giá theo rule versioned O-RADS v2022/IOTA"
    API-->>View: "Rule version, completeness, reason codes; INCOMPLETE nếu thiếu input"
    Doc->>View: "Bấm Lưu Rà Soát"
    View->>API: "POST /api/review + lease + expected_revision + idempotency"
    API->>DB: "Validate facility, lease, mask hash, region/calibration/rule versions"
    API->>DB: "Atomic commit review; invalidate dependent stale records"
    API->>DB: "Create research candidate only under governance/QC policy"
    API-->>View: "Success after commit; stale lease/revision returns 409 and preserves draft"
    View->>Doc: "Hiển thị kết quả commit hoặc thông báo xung đột"
```

---

## 3.7. QUY TẮC NGHIỆP VỤ & MÁY TRẠNG THÁI (BUSINESS RULES & STATE MACHINE)

### 3.7.1. Danh mục Quy tắc Nghiệp vụ Cốt lõi (Business Rules Catalog)
* **BR-001 (Định dạng Số Lượt khám - Visit Number Format)**:
  - Server là nguồn duy nhất cấp mã Visit. `visit_id`/`study_id` là khóa kỹ thuật; chính sách public `visit_no` hay `visit_code` đang `[OPEN]` vì đặc tả hiện có cả hai. Khi cạn không gian mã, trả `409 VISIT_NUMBER_EXHAUSTED`, không tạo bản ghi một phần.
* **BR-002 (Bảo vệ Danh tính Bệnh nhân - HMAC Pseudonymization)**:
  - Patient ID nguồn không bắt buộc; tuyệt đối không sinh Patient ID giả. Nếu có mã nguồn được phép, HMAC-SHA256 có thể tạo pseudonym; thiếu mã nguồn thì pseudonym là NULL/absent.
  - Tách clinical identity store khỏi research store. HMAC không phải encryption và không chứng minh toàn bộ dữ liệu đã được de-identify.
* **BR-003 (Phân loại Bên Buồng trứng - Ovary Laterality)**:
  - Ghi `LEFT`, `RIGHT`, `BILATERAL` hoặc `UNKNOWN`; trạng thái từng bên có thể là `NOT_VISUALIZED`, `RESECTED`, `IMAGE_MISSING` hoặc `NOT_ASSESSED`.
  - Không tạo ảnh hoặc gán NORMAL cho bên thiếu; BILATERAL không đồng nghĩa luôn có hai ảnh hợp lệ.
* **BR-004 (Độc quyền Quyền Thuê Ca - Single Reviewer Lease)**:
  - Lease có TTL và được cấp bằng transaction atomic/CAS; mọi write kiểm tra lease, owner/tab scope và expected revision.
  - Sai role trả `403`; lease hết hạn, owner conflict hoặc revision stale trả `409`. TTL là nguồn sự thật; client unload chỉ best-effort.
* **BR-005 (Bảo toàn Kích thước Ảnh Siêu âm - Letterbox Constraint)**:
  - Giữ `Letterbox Resize 512×512`; không stretch ảnh. Lưu `preprocess_transform` và chuyển mask/caliper ngược về `IMAGE_SOURCE_PIXELS`.
* **BR-006 (Ngưỡng Nang Sinh lý Buồng trứng - O-RADS Physiological Threshold)**:
  - Quy tắc dự án hiện giữ `<30 mm` cho ngưỡng sinh lý; ACR O-RADS US v2022 ghi follicle tiền mãn kinh `≤3 cm`. Chính sách tại chính xác `30 mm` là `[OPEN: CLINICAL APPROVAL]`; không tự động phân tầng tại ranh giới cho đến khi được duyệt.
  - Không dùng size đơn lẻ để kết luận category; phải đủ descriptors, menopausal context và áp dụng bảng ACR versioned.
* **BR-007 (Chỉ điểm Lành tính Bóng Cản Âm - Acoustic Shadowing Rule)**:
  - Shadowing không tự động đưa tổn thương vào O-RADS 2. Dùng đầy đủ morphology, color score và descriptor theo ACR; IOTA B3 feature không phải chẩn đoán malignancy hoặc override O-RADS.
* **BR-008 (Phân loại Hành động Bác sĩ - Doctor Action Tracking)**:
  - `ACCEPTED_RAW`, `MODIFIED` và `REJECTED_ALL` ghi nhận quan hệ với mask nguồn. `review_outcome=NO_LESION_CONFIRMED` chỉ được lưu khi DOCTOR chọn và xác nhận tường minh; mask rỗng mặc định là `UNREVIEWED`.
* **BR-009 (Khóa Nghiên cứu An toàn RUO - PDF Report Generation Lock)**:
  - Target là chặn server-side `POST /api/generate-report` và alias bằng HTTP 501 khi RUO; implementation/bypass test `[UNVERIFIED]`. Chỉ thay đổi policy sau governance/clinical approval.
* **BR-010 (Tính Nguyên tử của Đợt Rà soát - Review Batch Atomicity)**:
  - Row changes của review batch commit/rollback cùng transaction; file artifacts dùng staging và compensation/durable cleanup. Không phát notify/export trước commit; mọi region gắn cùng study/image/revision/hash.

### 3.7.2. Máy Trạng thái Vòng đời Ca khám (Study State Machine)
Study dùng enum `PENDING`, `IN_PROGRESS`, `REVIEWED`, `LOCKED`. `NEEDS_REUPLOAD` là trạng thái chất lượng của ảnh, không phải StudyStatus.

```mermaid
stateDiagram-v2
    [*] --> PENDING: "DOCTOR tạo Study"
    PENDING --> IN_PROGRESS: "Ảnh hợp lệ được nạp"
    IN_PROGRESS --> IN_PROGRESS: "Ảnh đánh dấu NEEDS_REUPLOAD"
    IN_PROGRESS --> IN_PROGRESS: "DOCTOR nạp ảnh thay thế; giữ image history"
    IN_PROGRESS --> REVIEWED: "DOCTOR lưu review hợp lệ với lease và revision"
    REVIEWED --> IN_PROGRESS: "Mở revision mới theo policy và lease"
    REVIEWED --> LOCKED: "Đóng Visit theo policy"
    LOCKED --> [*]
```

#### Bảng Chuyển Trạng thái Chi tiết (State Transition Table)
| Trạng thái Hiện tại | Sự kiện / Hành vi | Điều kiện Kích hoạt | Trạng thái Kế tiếp | Actor | Tác dụng Phụ (Side Effects) |
|:---|:---|:---|:---|:---:|:---|
| `PENDING` | Nạp ảnh đầu tiên | Ảnh hợp lệ, metadata và file commit thành công | `IN_PROGRESS` | DOCTOR | Tạo image record; inference chỉ khi được yêu cầu |
| `IN_PROGRESS` | Đánh dấu ảnh cần bổ sung | Quality review xác định vấn đề, có reason | `IN_PROGRESS` | DOCTOR | `images.quality_status=NEEDS_REUPLOAD`; giữ ảnh/revision cũ |
| `IN_PROGRESS` | Nạp ảnh thay thế | Lease/revision đúng; file mới qua preflight | `IN_PROGRESS` | DOCTOR | Liên kết replacement; không xóa lịch sử ảnh |
| `IN_PROGRESS` | Lưu review | Input đầy đủ, lease hoạt động, expected revision khớp | `REVIEWED` | DOCTOR | Atomic update; invalidate stale measurements/CDSS |
| `REVIEWED` | Mở revision mới | Study chưa LOCKED; lease và policy hợp lệ | `IN_PROGRESS` | DOCTOR | Tăng revision; lưu lịch sử bất biến |
| `REVIEWED` | Khóa Visit | Điều kiện khóa được xác định và xác minh | `LOCKED` | DOCTOR | Thu hồi quyền ghi theo policy |
| Bất kỳ | Ghi khi LOCKED | Study/Visit đã khóa | Không đổi | DOCTOR (kể cả tài khoản admin kiêm Doctor) | Từ chối; không ghi clinical review khi Visit đã khóa |

---

## 3.8. ĐẶC TẢ GIAO DIỆN & TƯƠNG TÁC NGƯỜI DÙNG (UI/UX SPECIFICATION)

### 3.8.1. Danh mục Màn hình Ứng dụng (Screen Inventory)
| Screen ID | Tên Màn hình | Route URL | Mục tiêu Nghiệp vụ | Quyền Truy cập |
|:---|:---|:---|:---|:---:|
| **SCR-001** | Màn hình Đăng nhập | `/#login` | Đăng nhập bằng nút Google cho hồ sơ nội bộ đã được cấp | Public |
| **SCR-002** | Đăng ký công khai | Retired | Không hỗ trợ; admin cấp hồ sơ bác sĩ trước bằng email | Không có |
| **SCR-003** | Xác thực OTP email | Retired | Không hỗ trợ; Google xác minh identity khi đăng nhập/liên kết | Không có |
| **SCR-004** | Bảng Điều khiển Tổng quan | `/#dashboard` | Thống kê vận hành/RUO tổng hợp; không hiển thị patient-level performance claim | DOCTOR, ADMIN theo policy |
| **SCR-005** | Màn hình Tiếp nhận Ca mới | `/#intake` | Doctor tạo Visit/Study, nhập dữ liệu tối thiểu, kéo thả ảnh | DOCTOR |
| **SCR-006** | Danh sách Ca khám (Worklist)| `/#cases` | Tìm kiếm, lọc theo ngày/cơ sở/trạng thái, nhận ca khám | DOCTOR, ADMIN |
| **SCR-007** | Workstation Siêu âm (Viewer)| `/#viewer?id={id}`| Buồng đọc ảnh chính: Canvas y tế, Brush/Eraser, Caliper, CDSS | DOCTOR |
| **SCR-008** | Hàng đợi Review & Chất lượng Ảnh | `/#approval` | Doctor lọc ca cần review và ảnh cần bổ sung/thay trong cùng Study | DOCTOR |
| **SCR-009** | Bản nháp Báo cáo Kết quả | `/#report?id={id}` | Xem trước bản nháp phiếu kết quả siêu âm nghiên cứu RUO | DOCTOR |
| **SCR-010** | Quản trị Hệ thống (Admin) | `/#admin` | Quản lý người dùng, mô hình AI, phòng ban, nhật ký kiểm toán | ADMIN |
| **SCR-011** | Quản lý Thông báo | `/#notifications`| Thông báo recipient-scoped về ca mới, phân công, review và chất lượng ảnh | DOCTOR, ADMIN theo policy |
| **SCR-012** | Hồ sơ Cá nhân | `/#profile` | Xem hồ sơ tối thiểu; không có chức năng đổi mật khẩu | DOCTOR, ADMIN |

Các màn hình clinical yêu cầu grant `DOCTOR`; tài khoản cấu hình `dungxoan31@gmail.com` có grant này và sử dụng được trên mọi facility. User DOCTOR khác vẫn theo facility được cấp.

### 3.8.2. Đặc tả Chi tiết Màn hình Workstation Siêu âm (SCR-007)
Màn hình Workstation (`SCR-007`) là trung tâm tác nghiệp lâm sàng cốt lõi của hệ thống, được thiết kế theo tiêu chuẩn công thái học phòng đọc ảnh y tế (Dark Mode Neutral Background, tối ưu độ tương phản, chống mỏi mắt cho bác sĩ).

#### Bố cục Giao diện (Layout Blueprint)
1. **Thanh Thông tin Tiêu đề (Top Header Banner)**:
   - Hiển thị dải băng cảnh báo an toàn RUO màu vàng sẫm: `"BẢN NGHIÊN CỨU (RUO) — Chưa được phê duyệt lâm sàng — Không dùng cho quyết định điều trị"`.
   - Thông tin ca bệnh: Visit code nếu được policy cho phép, tuổi/nhóm tuổi chỉ khi cần và được phép, bên đang xem, cùng chỉ định tối thiểu cần thiết.
   - Lease status lấy từ server; trạng thái hết hạn/conflict chuyển màn hình sang read-only và giữ draft.
   - Danh sách ảnh tách LEFT/RIGHT và trạng thái `NOT_VISUALIZED`, `IMAGE_MISSING`, `NOT_ASSESSED`; không tự tạo ảnh hoặc coi bên chưa thấy là bình thường. BILATERAL không đồng nghĩa có đủ ảnh hai bên.
2. **Khung Đọc ảnh Trung tâm (Medical Canvas Viewport)**:
   - Kích thước hiển thị: Tự động co giãn theo tỷ lệ khung hình gốc của ảnh, đặt trên nền đen `#07090E`.
   - Các lớp phủ đồ họa (Multi-layer Canvas):
     * *Layer 0 (Base)*: Ảnh siêu âm thô đã tối ưu hóa độ sáng/độ tương phản (Window Leveling).
     * *Layer 1 (Mask Overlay)*: Lớp phủ mặt nạ màu bán trong suốt (Mặc định màu xanh lục Cyan với độ mờ $45\%$, cho phép kéo thanh trượt Opacity từ $0\%$ đến $100\%$).
     * *Layer 2 (Contour & Caliper)*: Đường viền vector bao quanh tổn thương và hai đoạn thẳng nét đứt thước đo Caliper (D1 màu vàng, D2 màu xanh lơ) kèm nhãn kích thước milimét nổi bật.
     * *Layer 3 (Uncertainty Heatmap)*: Bản đồ bất định AI (nút bật/tắt hiển thị gradient màu từ xanh đến đỏ tại những vùng biên AI không chắc chắn).
3. **Thanh Công cụ Tương tác (Left Vertical Toolbar)**:
   - Công cụ điều hướng: Phóng to (`Zoom`), Thu nhỏ, Di chuyển khung hình (`Pan`), Đặt lại khung hình (`Reset View`).
   - Công cụ vẽ chỉnh sửa mặt nạ:
     * Nút **Brush (Bút vẽ)**: Vẽ bổ sung pixel tổn thương (phím tắt `B`).
     * Nút **Eraser (Cục tẩy)**: Xóa bớt pixel thừa (phím tắt `E`).
     * Thanh trượt kích thước cọ (`Brush Size`): từ 1 đến 50 px (phím tắt `[` và `]`).
     * Các bộ lọc hình thái học nhanh nếu được triển khai phải là preview có undo, được DOCTOR chấp thuận trước commit và ghi provenance.
     * `B`/`E` chỉ hoạt động khi canvas được focus và không có input, textarea hoặc contenteditable focus. Enter đơn lẻ không submit; `Ctrl+Enter` chỉ mở xác nhận lưu.
     * Pointer mapping xử lý capture/cancel, drag ngoài canvas, CSS/backing pixels và `devicePixelRatio`; zoom giữ điểm neo ổn định, pan clamp để ROI luôn truy cập được. History undo/redo phải có memory budget.
     * Nút **Hoàn tác (Undo)** (phím tắt `Ctrl+Z`), Nút **Làm lại (Redo)** (phím tắt `Ctrl+Y`). Phím tắt bị vô hiệu trong field nhập liệu.
   - Thumbnail ảnh nguồn và AI mask hiển thị cạnh nhau theo LEFT/RIGHT; từng `region_id` có selector, laterality, revision và trạng thái `UNREVIEWED`/`NEEDS_REVIEW`/`STALE`. Trạng thái từng bên gồm `NORMAL`, `ABNORMAL`, `RESECTED`, `NOT_VISUALIZED`, `IMAGE_MISSING`, `NOT_ASSESSED`, `UNKNOWN`; bên thiếu không được suy diễn là bình thường. Số mm phải có nhãn chưa hiệu chuẩn khi spacing không hợp lệ.
4. **Bảng Điều khiển Hỗ trợ Quyết định (Right CDSS Panel)**:
  - **Thẻ Kích thước Đo lường (Measurements Card)**: Hiển thị D1/D2 theo từng region với đơn vị và provenance. Đơn vị `mm` chỉ khi calibration theo trục/US Region hợp lệ theo §3.16.5; nếu không chỉ hiển thị `px`/`unknown` và trạng thái chưa hiệu chuẩn.
   - **Thẻ Đánh giá IOTA Simple Rules (IOTA Rules Card)**: Hiển thị B-features/M-features do Doctor xác nhận và outcome rule (`B-features only`, `M-features only`, `inconclusive`). Đây không phải mô bệnh học hoặc chẩn đoán malignancy.
   - **Thẻ Phân tầng Nguy cơ ACR O-RADS (O-RADS Matrix Card)**: Form chọn descriptor đầy đủ theo rule versioned; kết quả thiếu input hiển thị `INCOMPLETE/UNDETERMINED`. Dùng nhãn và chú giải dễ phân biệt; không gọi bảng màu UI là chuẩn lâm sàng.
   - **Trạng thái hoàn tất**: Chặn hoàn tất khi thiếu xác nhận hoặc descriptor/region/laterality bắt buộc. Thiếu calibration chỉ vô hiệu hóa output phụ thuộc mm; vẫn cho phép review thủ công theo px. Hiển thị rõ stale result cần đánh giá lại.
   - **Khu vực Tác vụ (Action Bar)**:
     * Nút **"Ảnh cần bổ sung/thay"** (màu hổ phách): Ghi image quality issue trong Study hiện tại; Doctor có thể upload ảnh thay/bổ sung, giữ image history.
     * Nút **"Lưu Rà Soát"** (màu xanh dương đậm nổi bật): Lưu toàn bộ kết quả phân đoạn và suy luận CDSS vào cơ sở dữ liệu.

---

## 3.9. ĐẶC TẢ CƠ SỞ DỮ LIỆU CHI TIẾT (DATABASE SPECIFICATION)

### 3.9.1. Tổng quan Kiến trúc Dữ liệu & Quy ước Thiết kế (logical target `[UNVERIFIED]`)
* **Hệ Quản trị Cơ sở Dữ liệu target**: SQLite cho workstation. Version, WAL, migrations, transaction isolation và PostgreSQL portability phải được đối chiếu; không coi việc đổi `DATABASE_URL` là đủ.
* **Foreign key target**: Bật/enforce constraints cho mọi connection/migration và xác minh test thực tế; hiện trạng chưa được kiểm tra.
* **Quy ước Đặt tên (Naming Conventions)**:
  - Tên bảng: Chữ thường, số nhiều, snake_case (ví dụ: `facilities`, `studies`, `images`, `reviews`).
  - Tên cột: Chữ thường, snake_case (ví dụ: `study_id`, `created_at`, `pixel_spacing_x_mm`, `pixel_spacing_y_mm`).
  - Khóa chính (PK): UUID `id` là mặc định; ngoại lệ phải được ghi rõ theo bảng. Target hiện có `case_leases.study_id`, `active_learning_queue.review_id`, `region_assignment_batches.request_id`, `region_caliper_events.request_id`, `region_cdss_assessments.request_id` và singleton `visit_number_sequences`. Kiểu/ràng buộc từng bảng cần migration sign-off.
  - Khóa ngoại (FK): Dạng `<tên_thực_thể_số_ít>_id` (ví dụ: `study_id` tham chiếu `studies.id`).
  - Khóa Index: Tiền tố `ix_` cho index đơn/ghép, tiền tố `uq_` cho ràng buộc duy nhất (Unique Index).
  - Ràng buộc Kiểm tra (Check Constraints): Tiền tố `ck_` (ví dụ: `ck_studies_status`, `ck_reviews_doctor_action`).
* **Quy ước Thời gian & Múi giờ**: Mọi trường thời gian (`created_at`, `updated_at`, `expires_at`, `timestamp`) lưu trữ thời gian chuẩn quốc tế UTC (`datetime.now(UTC)`), định dạng ISO 8601 khi tuần tự hóa JSON.
* **Bảo vệ Dữ liệu Nhạy cảm (PHI / Data Privacy)**:
  - Target research store không lưu source Patient ID thô; pseudonym có thể NULL. HMAC không loại bỏ metadata/burned-in PHI hoặc re-identification risk.
  - Google-only authentication: không dùng password credential; `password_hash` là legacy và được xóa sau cutover được kiểm soát.

---

### 3.9.2. Từ điển Dữ liệu Mục tiêu (29 thực thể logic, schema implementation `[UNVERIFIED]`)

Các bảng dưới đây là hợp đồng dữ liệu mục tiêu, không phải khẳng định rằng 29 bảng hoặc các constraint đã tồn tại trong migration/ORM. Mọi quan hệ lâm sàng phải cùng `facility_id` ở server-side; không tạo Patient ID giả. Patient ID nguồn có thể vắng mặt. Tập train/validation/test được tách ở cấp ảnh và khử trùng lặp SHA-256; tính độc lập ở cấp bệnh nhân `[UNVERIFIED]` và không được suy ra từ pseudonym.

**Cross-table policy target:** `RESTRICT`/archive là mặc định cho clinical history, review, audit và research provenance; `CASCADE` chỉ cho child thuần ephemeral sau khi retention/legal-hold policy cho phép; `SET NULL` chỉ cho quan hệ tùy chọn có audit. Mỗi FK phải được ghi rõ `ON DELETE`, tenant scope/composite key và index trong migration contract. Các hàng Data Dictionary chưa nêu hành động cụ thể là `[OPEN: FK SIGN-OFF]`; mặc định không hard-delete khi chưa duyệt. Facility consistency cần composite FK hoặc transaction/service check. Index đề xuất để benchmark: `(facility_id,status,created_at)`, `(study_id,laterality,created_at)`, `(recipient_id,is_read,created_at)`, `(study_id,expires_at)`. Đây là đề xuất schema, chưa xác nhận migration/query plan.

#### DB-001: Bảng `facilities` (Cơ sở Y tế & Bệnh viện)
* **Mục đích**: Quản lý danh mục các bệnh viện, phòng khám hoặc cơ sở nghiên cứu trong hệ sinh thái.
* **Module sở hữu**: `MOD-007 (Admin)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính định danh cơ sở y tế | `"fac-hn-01"` |
| `facility_code` | VARCHAR(32) | NOT NULL | UQ, IX | - | Mã định danh viết tắt của cơ sở y tế | `"VINMEC_TIMES_CITY"` |
| `name` | VARCHAR(128) | NOT NULL | - | - | Tên hiển thị đầy đủ của bệnh viện | `"BV ĐKQT Vinmec Times City"`|
| `is_active` | BOOLEAN | NOT NULL | - | TRUE | Trạng thái hoạt động của cơ sở | `true` |
| `config` | JSON | NULL | - | NULL | Cấu hình chuyên biệt: logo, policy, thông số IQA | `{"iqa_threshold": 25.0}` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm tạo bản ghi cơ sở | `"2026-10-01T08:00:00Z"` |

---

#### DB-002: Bảng `visits` (Lượt khám Bệnh nhân)
* **Mục đích**: Gom nhóm các ca khảo sát siêu âm của một bệnh nhân trong một lần đến khám bệnh.
* **Module sở hữu**: `MOD-002 (Cases)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính định danh lượt khám | `"vis-7b9a-4c21"` |
| `visit_code` | VARCHAR(32) | NOT NULL | IX, UQ scope `[OPEN]` | - | Mã do server cấp; format/uniqueness scope (facility/date) phải được duyệt, không dựa vào random suffix không kiểm tra | `"VIS-20261107-A1B2C3D4"` |
| `facility_id` | VARCHAR(36) | NOT NULL | FK | - | Cơ sở tiếp nhận; bắt buộc với bản ghi thật, kiểm tra tại server | `"fac-hn-01"` |
| `patient_id` | VARCHAR(36) | NULL | FK | - | Tham chiếu bản ghi nội bộ `patients.id` chỉ khi liên kết được cho phép; không phải source Patient ID và không tự tạo hồ sơ giả | `null` |
| `status` | VARCHAR(20) | NOT NULL | - | `"ACTIVE"` | Trạng thái lượt khám: `ACTIVE`, `COMPLETED`, `CLOSED`| `"ACTIVE"` |
| `is_locked` | BOOLEAN | NOT NULL | - | FALSE | Cờ khóa đóng hồ sơ bệnh án (không cho sửa thêm) | `false` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm bắt đầu lượt khám | `"2026-11-07T09:15:00Z"` |
| `updated_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm cập nhật trạng thái gần nhất | `"2026-11-07T10:00:00Z"` |

---

#### DB-003: Bảng `patients` (Bản ghi Pseudonymized Theo Facility)
* **Mục đích**: Lưu research pseudonym/demographic tối thiểu theo facility nếu có mục đích được duyệt; đây không phải dữ liệu đã ẩn danh hoàn toàn.
* **Module sở hữu**: `MOD-002 (Cases)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa kỹ thuật nội bộ; không phải source Patient ID và không hiển thị như mã bệnh nhân | `"550e8400-e29b-41d4-a716-446655440000"` |
| `patient_pseudonym` | VARCHAR(64) | NULL | UQ theo facility/policy | NULL | Chỉ tạo từ source ID hợp lệ/được phép; NULL nếu vắng; không sinh Patient ID giả | `null` |
| `source_pid_hmac` | VARCHAR(64) | NULL | UQ ghép theo facility/key scope | NULL | HMAC-SHA256 pseudonymization của mã nguồn được phép; không phải encryption hoặc bằng chứng ẩn danh toàn bộ | `null` |
| `legacy_source_pid_hmac`| VARCHAR(64) | NULL | - | - | Mã băm HMAC phiên bản cũ phục vụ tương thích | `null` |
| `pid_hmac_key_id` | VARCHAR(64) | NULL | - | - | Định danh phiên bản secret HMAC; cần quy trình rotation/restore được phê duyệt | `null` |
| `pid_hmac_scope_version`| INTEGER | NOT NULL | - | 0 | Chỉ số phiên bản phạm vi giải thuật băm | `0` |
| `facility_id` | VARCHAR(36) | NOT NULL | FK, IX | - | Cơ sở sở hữu pseudonym; không dùng để liên kết chéo cơ sở nếu chưa có governance | `"fac-hn-01"` |
| `age_bucket` | VARCHAR(20) | NULL | - | - | Nhóm tuổi phân đoạn (ví dụ: `"<30"`, `"30-49"`, `">=50"`)| `"30-49"` |
| `menopausal_status` | VARCHAR(20) | NULL | - | - | Trạng thái mãn kinh: `PRE` (Tiền mãn kinh), `POST` | `"PRE"` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm tạo hồ sơ bệnh nhân | `"2026-10-15T14:20:00Z"` |

---

#### DB-004: Bảng `patient_directory` (Danh bạ Bệnh nhân Cơ sở)
* **Mục đích**: Danh bạ hành chính có thể chứa PHI; chỉ Doctor và Admin theo policy được duyệt mới truy cập trong phạm vi cơ sở. Retention, consent/legal basis và hiển thị tối thiểu `[OPEN: PRIVACY GOVERNANCE]`.
* **Module sở hữu**: `MOD-002 (Cases)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính danh bạ bệnh nhân | `"dir-9912-44fa"` |
| `facility_id` | VARCHAR(36) | NOT NULL | FK, IX | - | Tham chiếu `facilities.id`; bắt buộc lọc/kiểm tra phía server | `"fac-hn-01"` |
| `display_name` | VARCHAR(120) | NOT NULL | - | - | Tên hiển thị hành chính PHI; chỉ lưu/truy cập theo governance đã duyệt | `"[redacted example]"` |
| `birth_year` | INTEGER | NULL | - | - | Năm sinh chỉ khi cần và theo privacy governance; không mặc định thu thập ở intake | `null` |
| `version` | INTEGER | NOT NULL | - | 1 | Phiên bản sửa đổi phục vụ Optimistic Locking | `1` |
| `is_active` | BOOLEAN | NOT NULL | - | TRUE | Trạng thái hiệu lực trong danh bạ | `true` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm tạo bản ghi danh bạ | `"2026-10-20T08:30:00Z"` |
| `updated_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm cập nhật thông tin | `"2026-10-20T08:30:00Z"` |

---

#### DB-005: Bảng `studies` (Ca Khảo sát Siêu âm Buồng trứng)
* **Mục đích**: Thực thể trung tâm lưu trữ thông tin lâm sàng của một ca chụp siêu âm buồng trứng.
* **Module sở hữu**: `MOD-002 (Cases)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa kỹ thuật định danh Study; không được trình bày như Patient ID | `"stu-1102-88ef"` |
| `patient_id` | VARCHAR(36) | NULL | FK | - | Tham chiếu bản ghi nội bộ `patients.id` nếu có liên kết được governance cho phép; không phải source Patient ID và không tự tạo hồ sơ giả | `null` |
| `patient_directory_id`| VARCHAR(36) | NULL | FK, IX | - | Tham chiếu `patient_directory.id` | `"dir-9912-44fa"` |
| `age_bucket` | VARCHAR(20) | NULL | - | - | Nhóm tuổi chỉ khi clinical/research purpose và minimization policy được duyệt; không lưu tuổi chính xác mặc định; ADNEX chưa bật | `null` |
| `study_code` | VARCHAR(64) | NULL | - | - | Mã ca khám lâm sàng phụ (nếu có từ máy siêu âm) | `"US-2026-091"` |
| `visit_no` | VARCHAR(6) | NULL | IX, unique scope `[OPEN]` | - | Số thứ tự theo policy Visit; chưa chốt phạm vi facility/ngày; hết dải trả `409`, không âm thầm reset hoặc tái dùng | `"000085"` |
| `idempotency_key_digest`| VARCHAR(64)| NULL | UQ(`created_by_user_id`,`facility_id`,`idempotency_key_digest`) | - | Digest key scoped cho operation `POST /api/cases` theo actor/facility; cùng payload replay resource, payload khác trả 409 | `"a1b2c3d4..."` |
| `idempotency_request_digest`| VARCHAR(64)| NULL | - | - | Digest nội dung request dùng phát hiện reuse key với payload khác | `"f5e4d3c2..."` |
| `idempotency_response_snapshot`| JSON | NULL | - | NULL | Snapshot response tối thiểu để replay cùng kết quả; không chứa PHI dư thừa | `null` |
| `idempotency_expires_at`| DATETIME | NULL | IX | NULL | Hạn lưu idempotency record theo retention policy đã duyệt | `null` |
| `created_by_user_id`| VARCHAR(36)| NOT NULL | FK(`users.id`) | - | Actor từ auth context; không lấy từ client payload | `"[internal user id]"` |
| `study_date` | VARCHAR(20) | NOT NULL | - | - | Ngày thực hiện siêu âm (YYYY-MM-DD) | `"2026-11-07"` |
| `status` | VARCHAR(30) | NOT NULL | IX, CHECK | `"PENDING"` | Study: `PENDING`, `IN_PROGRESS`, `REVIEWED`, `LOCKED`; image quality/re-upload không phải Study status | `"IN_PROGRESS"` |
| `device_vendor` | VARCHAR(50) | NULL | - | - | Hãng sản xuất máy siêu âm (GE, Philips, Samsung) | `"GE Healthcare"` |
| `probe_type` | VARCHAR(50) | NULL | - | - | Loại đầu dò siêu âm (Transvaginal - Ngả âm đạo, Bụng) | `"Transvaginal 6-9MHz"` |
| `ovary_side` | VARCHAR(10) | NOT NULL | - | `"UNKNOWN"` | Bên được khảo sát: `LEFT`, `RIGHT`, `BILATERAL`, `UNKNOWN` | `"RIGHT"` |
| `ovary_status_by_side`| JSON | NOT NULL | CHECK/schema | `{"LEFT":"UNKNOWN","RIGHT":"UNKNOWN"}` | Trạng thái từng bên: `NORMAL`, `ABNORMAL`, `RESECTED`, `NOT_VISUALIZED`, `IMAGE_MISSING`, `NOT_ASSESSED`, `UNKNOWN`; bên thiếu không được suy ra bình thường | `{"LEFT":"NOT_VISUALIZED","RIGHT":"ABNORMAL"}` |
| `clinical_indication`| TEXT | NULL | - | - | Chỉ định lâm sàng/triệu chứng; PHI phải được tối thiểu hóa theo policy | `null` |
| `review_revision` | INTEGER | NOT NULL | - | 0 | Số lần rà soát sửa đổi mặt nạ của ca | `1` |
| `visit_id` | VARCHAR(36) | NOT NULL | FK | - | Tham chiếu `visits.id`; Study thật phải được tạo/liên kết Visit cùng transaction | `"vis-7b9a-4c21"` |
| `facility_id` | VARCHAR(36) | NOT NULL | FK, IX | - | Cơ sở của Study; bắt buộc với dữ liệu thật, xác minh cùng Visit/Patient ở server | `"fac-hn-01"` |
| `assignee_id` | VARCHAR(36) | NULL | FK | - | Tham chiếu `users.id` (Bác sĩ được giao phụ trách ca)| `"usr-doc-dung"` |
| `created_at` | DATETIME | NOT NULL | IX | UTC NOW | Thời điểm khởi tạo ca khám | `"2026-11-07T09:20:00Z"` |

---

#### DB-006: Bảng `visit_number_sequences` (Chuỗi Sinh Số Lượt khám)
* **Mục đích**: Hợp đồng mục tiêu để cấp số Visit trong transaction nguyên tử. Phạm vi sequence (toàn cục/cơ sở/ngày) còn `[OPEN]`; không bảo đảm “không bao giờ trùng” nếu unique scope và concurrent allocation chưa được xác minh.
* **Module sở hữu**: `MOD-002 (Cases)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | INTEGER | NOT NULL | PK | 1 | Luôn luôn bằng 1 (`ck_visit_number_sequence_singleton`)| `1` |
| `next_value` | INTEGER | NOT NULL | CHECK | 1 | Giá trị kế tiếp; khi vượt 999999 API trả `409 VISIT_NUMBER_EXHAUSTED` cho đến khi policy cấp số được duyệt | `86` |

---

#### DB-007: Bảng `case_leases` (Lease chỉnh sửa Study)
* **Mục đích**: Hợp đồng mục tiêu cho lease một chủ sở hữu/Study. Acquire, renew, release và mọi lần ghi phải dùng transaction + conditional update/CAS trên trạng thái còn hạn; SQLite target dùng transaction khóa ghi thích hợp. Bảo vệ không tuyệt đối; xung đột trả `409` và giữ draft chưa commit.
* **Module sở hữu**: `MOD-002 (Cases)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `study_id` | VARCHAR(36) | NOT NULL | PK, FK | - | Khóa chính Study; lease ephemeral có thể cascade sau khi thao tác xóa được duyệt | `"stu-1102-88ef"` |
| `owner_user_id` | VARCHAR(36) | NOT NULL | FK | - | Tham chiếu `users.id` (Bác sĩ đang giữ quyền sửa) | `"usr-doc-dung"` |
| `tab_id` | VARCHAR(128) | NOT NULL | - | - | Định danh Tab trình duyệt đang mở | `"tab_9821_alpha"` |
| `page_instance_id`| VARCHAR(128)| NOT NULL | - | - | Định danh phiên nạp trang Web của Client | `"inst_4431_beta"` |
| `token_hash` | VARCHAR(64) | NOT NULL | UQ | - | Mã băm SHA-256 của token bí mật cấp cho Client | `"7d2c1a8e..."` |
| `acquired_at` | DATETIME | NOT NULL | - | - | Thời điểm bác sĩ nhận lease | `"2026-11-07T09:25:00Z"` |
| `expected_revision` | INTEGER | NOT NULL | - | 0 | Revision mà client đang sửa; phải so khớp trong cùng transaction với lease | `0` |
| `lease_generation` | INTEGER | NOT NULL | - | 1 | Tăng đơn điệu khi lease được cấp lại để từ chối token cũ | `1` |
| `expires_at` | DATETIME | NOT NULL | IX | - | Hạn do server tính; TTL mục tiêu cần được duyệt và đối chiếu config | `"2026-11-07T09:40:00Z"` |

---

#### DB-008: Bảng `images` (Tập tin Hình ảnh Siêu âm)
* **Mục đích**: Quản lý ảnh nguồn, lịch sử thay ảnh, chất lượng ảnh và hiệu chuẩn theo từng trục/US Region. Ghi file theo staging → kiểm tra hash/PHI → atomic finalize; reconciliation phải phát hiện file/row lệch nhau sau lỗi tiến trình.
* **Module sở hữu**: `MOD-002 (Cases)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính định danh ảnh siêu âm | `"img-5541-99ad"` |
| `study_id` | VARCHAR(36) | NOT NULL | FK, IX | - | Tham chiếu `studies.id` chứa ảnh | `"stu-1102-88ef"` |
| `filename` | VARCHAR(255) | NULL | - | NULL | Tên hiển thị đã làm sạch; không giữ filename gốc nếu có thể chứa PHI | `"image-01.dcm"` |
| `laterality` | VARCHAR(1) | NULL | - | - | Bên của buồng trứng trong ảnh: `R`, `L` hoặc NULL | `"R"` |
| `raw_path` | VARCHAR(500) | NOT NULL | - | - | Đường dẫn tương đối dưới storage root đã cấu hình; path traversal bị từ chối | `"uploads/stu-11/hash.png"`|
| `file_hash` | VARCHAR(64) | NULL | - | - | Mã băm SHA-256 của tệp | `"9f83c12a..."` |
| `source_content_sha256`| VARCHAR(64)| NULL | UQ(`study_id`, `source_content_sha256`) | NULL | SHA-256 nội dung nguồn; dedup trong cùng Study, không unique toàn cục | `"9f83c12a..."` |
| `upload_idempotency_key_digest`| VARCHAR(64)| NULL | UQ(`study_id`,`uploaded_by_user_id`,`upload_idempotency_key_digest`) | NULL | Digest key scoped cho operation upload theo Study/actor; cùng payload replay resource, khác payload trả 409 | `"c2d3e4f5..."` |
| `upload_request_digest`| VARCHAR(64)| NULL | - | NULL | Digest file metadata/request dùng kiểm tra key reuse | `null` |
| `upload_response_snapshot`| JSON | NULL | - | NULL | Snapshot tối thiểu cho idempotent replay; không giữ raw PHI | `null` |
| `upload_idempotency_expires_at`| DATETIME | NULL | IX | NULL | Hạn lưu idempotency record theo retention policy | `null` |
| `uploaded_by_user_id`| VARCHAR(36)| NOT NULL | FK(`users.id`) | - | Doctor từ auth context thực hiện upload; không lấy actor từ payload | `"[internal user id]"` |
| `width` | INTEGER | NOT NULL | CHECK > 0 | - | Chiều rộng ảnh nguồn; Letterbox 512×512 là tensor model, không phải kích thước nguồn | `640` |
| `height` | INTEGER | NOT NULL | CHECK > 0 | - | Chiều cao ảnh nguồn | `480` |
| `us_region_id` | VARCHAR(64) | NULL | - | NULL | ID US Region được chọn; calibration còn phải bind đúng source frame; nhiều/không rõ region hoặc frame phải báo unsupported/unknown, không đoán | `"region-01"` |
| `pixel_spacing_x_mm`| FLOAT | NULL | CHECK > 0 | NULL | Spacing source column/x; DICOM lấy Value 2; chỉ hợp lệ với provenance cùng image/frame/US Region, nếu không NULL/UNKNOWN | `0.145` |
| `pixel_spacing_y_mm`| FLOAT | NULL | CHECK > 0 | NULL | Spacing source row/y; DICOM lấy Value 1; chỉ hợp lệ với provenance cùng image/frame/US Region, nếu không NULL/UNKNOWN | `0.160` |
| `calibration_source`| VARCHAR(16)| NULL | - | NULL | `DICOM`, `MANUAL`, `UNKNOWN`; source frame/region, method và version phải có provenance; một scalar không tạo cặp spacing | `"DICOM"` |
| `quality_status` | VARCHAR(24) | NOT NULL | CHECK | `"PENDING_REVIEW"` | `PENDING_REVIEW`, `ACCEPTED`, `NEEDS_REUPLOAD`, `REJECTED`; là trạng thái ảnh, không phải Study status | `"ACCEPTED"` |
| `replaces_image_id` | VARCHAR(36) | NULL | FK | NULL | Ảnh cũ được thay; giữ lịch sử và liên kết assessment/review cũ | `null` |
| `dataset_split` | VARCHAR(20) | NOT NULL | CHECK | `"UNASSIGNED"` | `UNASSIGNED`, `TRAIN`, `VALIDATION`, `TEST`; chỉ pipeline nghiên cứu có manifest versioned, SHA-256 dedup và provenance mới gán split | `"UNASSIGNED"` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm nạp ảnh vào hệ thống | `"2026-11-07T09:21:00Z"` |

---

#### DB-009: Bảng `predictions` (Dự đoán Phân đoạn của AI)
* **Mục đích**: Lưu kết quả AI có provenance. Queue/job phải phân biệt `QUEUED`, `RUNNING`, `COMPLETED`, `FAILED`; retry idempotent không nhân đôi kết quả. Mask được ánh xạ về tọa độ ảnh nguồn; thước đo mm chỉ có khi hiệu chuẩn hợp lệ.
* **Module sở hữu**: `MOD-003 (AI Core)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính bản ghi dự đoán của AI | `"prd-4412-aa77"` |
| `image_id` | VARCHAR(36) | NOT NULL | FK, IX | - | Tham chiếu `images.id` | `"img-5541-99ad"` |
| `model_version` | VARCHAR(100) | NOT NULL | - | - | Version từ model registry, không nhận arbitrary path từ client | `"unetplusplus-resnet34-v2"`|
| `model_sha256` | VARCHAR(64) | NOT NULL | - | - | SHA-256 của checkpoint đã kích hoạt | `"4f5e6d..."` |
| `preprocessing_version` | VARCHAR(64) | NOT NULL | - | - | Version Letterbox 512×512 và transform inverse | `"letterbox-v1"` |
| `source_content_sha256` | VARCHAR(64) | NOT NULL | - | - | Hash ảnh nguồn dùng cho inference | `"9f83c12a..."` |
| `inference_time_ms`| INTEGER | NULL | - | - | Thời gian suy luận của mạng nơ-ron (miligiây) | `42` |
| `confidence_score`| FLOAT | NULL | - | NULL | Nếu được định nghĩa/hiệu chuẩn: điểm segmentation; không phải xác suất ác tính hoặc độ tin cậy lâm sàng | `null` |
| `iqa_score` | FLOAT | NULL | - | - | Điểm số chất lượng ảnh IQA trước khi phân đoạn | `78.5` |
| `raw_mask_rle` | JSON | NOT NULL | - | - | Mặt nạ nhị phân dự đoán nén dạng Run-Length Encoding | `{"counts": [120, 45, ...]}` |
| `measurements` | JSON | NOT NULL | - | - | Tọa độ source-pixel luôn giữ; mm/diện tích là NULL nếu spacing theo trục/region không hợp lệ | `{"d1_px": 42.1, "d1_mm": null}`|
| `provenance_json`| JSON | NULL | - | - | Thông số môi trường: GPU name, PyTorch version | `{"device": "cuda:0"}` |
| `uncertainty_map_png`| LARGEBINARY| NULL | - | - | Dữ liệu byte PNG của bản đồ bất định Entropy Map | `0x89504E47...` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm AI thực hiện suy luận | `"2026-11-07T09:22:00Z"` |

---

#### DB-010: Bảng `reviews` (Phiên Rà soát HITL của Bác sĩ)
* **Mục đích**: Ghi nhận hành động rà soát và mask theo revision. Đây không phải kết quả mô bệnh học; một review đơn lẻ không tự thành gold ground truth.
* **Module sở hữu**: `MOD-004 (HITL Review)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính của phiên rà soát lâm sàng | `"rev-8812-cc33"` |
| `image_id` | VARCHAR(36) | NOT NULL | FK, IX | - | Tham chiếu `images.id` | `"img-5541-99ad"` |
| `prediction_id` | VARCHAR(36) | NULL | FK | - | Tham chiếu `predictions.id` làm căn cứ đối chiếu | `"prd-4412-aa77"` |
| `doctor_id` | VARCHAR(36) | NOT NULL | FK | - | User ID lấy từ token đã xác thực, không lấy từ request body | `"usr-doc-dung"` |
| `doctor_action` | VARCHAR(30) | NOT NULL | CHECK | - | `ACCEPTED_RAW`, `MODIFIED`, `REJECTED_ALL`; `REJECTED_ALL` chỉ dùng sau thao tác/xác nhận tường minh của Doctor | `"MODIFIED"` |
| `review_outcome` | VARCHAR(32) | NOT NULL | CHECK | - | Phải ghi rõ `LESION_PRESENT`, `NO_LESION_CONFIRMED` hoặc `INCOMPLETE`; mask rỗng chưa xác nhận không đồng nghĩa bình thường | `"LESION_PRESENT"` |
| `verified_mask_rle`| JSON | NOT NULL | - | - | Mặt nạ nhị phân cuối cùng do bác sĩ xác nhận | `{"counts": [110, 52, ...]}` |
| `coordinate_space`| VARCHAR(40)| NOT NULL | CHECK | `"IMAGE_SOURCE_PIXELS"` | Canonical mask luôn nằm trong tọa độ ảnh nguồn | `"IMAGE_SOURCE_PIXELS"` |
| `source_width` | INTEGER | NOT NULL | CHECK > 0 | - | Chiều rộng ảnh nguồn của review | `640` |
| `source_height`| INTEGER | NOT NULL | CHECK > 0 | - | Chiều cao ảnh nguồn của review | `480` |
| `preprocess_transform_json`| JSON | NOT NULL | - | - | Letterbox scale, padding và transform version phục vụ inverse mapping | `{"scale": 0.8, "pad_x": 0, "pad_y": 64, "version": "letterbox-v1"}` |
| `max_diameter_mm`| FLOAT | NULL | CHECK > 0 | NULL | D1 sau rà soát; NULL nếu spacing/calibration không đủ | `45.2` |
| `ortho_diameter_mm`| FLOAT | NULL | CHECK > 0 | NULL | D2 theo spacing từng trục; NULL nếu chưa hiệu chuẩn | `30.1` |
| `total_area_cm2` | FLOAT | NULL | CHECK >= 0 | NULL | Diện tích chỉ khi transform/spacing hợp lệ | `10.65` |
| `morphology_summary` | VARCHAR(100) | NULL | - | NULL | Mô tả hình thái siêu âm do bác sĩ chọn; không phải subtype mô bệnh học | `"smooth unilocular"` |
| `clinical_notes` | TEXT | NOT NULL | - | `""` | Nhận xét chi tiết của bác sĩ siêu âm | `"Thành nhẵn, cặn hồi âm mịn"`|
| `time_spent_seconds`| INTEGER | NULL | - | NULL | Thời gian bác sĩ thao tác rà soát trên màn hình (s) | `48` |
| `hitl_feedback` | JSON | NULL | - | NULL | Đánh giá chất lượng gợi ý của AI (1-5 sao, bình luận)| `{"rating": 4, "ease": 5}` |
| `is_official_ground_truth`| BOOLEAN| NOT NULL| - | FALSE | Không được bật chỉ bởi một Doctor; cần pathology/expert consensus, provenance và QC độc lập theo protocol được duyệt | `false` |
| `review_revision` | INTEGER | NOT NULL | - | - | Revision của Study/ảnh mà review xác nhận; thay mask sẽ làm caliper/CDSS phụ thuộc revision stale | `1` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm bác sĩ bấm Lưu Rà Soát | `"2026-11-07T09:30:00Z"` |

---

#### DB-011: Bảng `active_learning_queue` (Ứng viên Nghiên cứu, không tự động huấn luyện)
* **Mục đích**: Quản lý candidate cần governance/QC; không tự xuất dataset, không coi mọi mask Doctor chỉnh là gold và không kích hoạt continuous learning trong phiên lâm sàng.
* **Module sở hữu**: `MOD-004 (HITL Review)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `review_id` | VARCHAR(36) | NOT NULL | PK, FK | - | Tham chiếu `reviews.id`; candidate/provenance không hard-delete mặc định | `"rev-8812-cc33"` |
| `study_id` | VARCHAR(36) | NOT NULL | FK, IX | - | Tham chiếu `studies.id`; retention/legal hold phải được xét trước archive/delete | `"stu-1102-88ef"` |
| `image_id` | VARCHAR(36) | NOT NULL | FK, IX | - | Tham chiếu `images.id`; retention/legal hold phải được xét trước archive/delete | `"img-5541-99ad"` |
| `prediction_id` | VARCHAR(36) | NULL | - | - | Tham chiếu dự đoán gốc của AI | `"prd-4412-aa77"` |
| `sample` | JSON | NOT NULL | - | - | Tham chiếu allowlist và provenance; không nhúng PHI hoặc đường dẫn tùy ý | `{"mask_diff_ratio": 0.08}` |
| `eligibility_status` | VARCHAR(24) | NOT NULL | CHECK | `"PENDING_QC"` | `PENDING_QC`, `APPROVED`, `REJECTED`; cần provenance/consent và QC độc lập | `"PENDING_QC"` |
| `export_status` | VARCHAR(24) | NOT NULL | CHECK | `"PENDING"` | `PENDING`, `EXPORTED`, `FAILED`; chỉ chuyển sang `EXPORTED` sau khi artifact ghi xong và kiểm tra integrity/de-identification/governance | `"PENDING"` |
| `export_batch_id` | VARCHAR(36) | NULL | IX | NULL | ID batch export nghiên cứu có manifest | `null` |
| `exported_at` | DATETIME | NULL | IX | NULL | Thời điểm xác nhận artifact/bundle integrity | `null` |
| `last_error_code` | VARCHAR(64) | NULL | - | NULL | Mã lỗi đã scrub từ lần export gần nhất | `null` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm đẩy vào hàng đợi Active Learning | `"2026-11-07T09:30:01Z"` |

---

#### DB-012: Bảng `audit_logs` (Nhật ký Kiểm toán Hệ thống)
* **Mục đích**: Nhật ký append-only ở tầng ứng dụng theo mục tiêu; không gọi là WORM/immutable hoặc bằng chứng pháp lý nếu chưa có phân quyền lưu trữ độc lập, tamper-evidence, retention và restore kiểm chứng.
* **Module sở hữu**: `MOD-007 (Admin & Security)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | INTEGER | NOT NULL | PK | Auto-inc | Khóa chính tự tăng | `1024` |
| `entity_name` | VARCHAR(50) | NOT NULL | - | - | Tên thực thể bị tác động (`study`, `review`, `user`) | `"review"` |
| `entity_id` | VARCHAR(36) | NOT NULL | - | - | Định danh của thực thể bị tác động | `"rev-8812-cc33"` |
| `action_type` | VARCHAR(50) | NOT NULL | - | - | Loại hành động: `LOGIN`, `CREATE`, `UPDATE`, `DELETE` | `"SAVE_REVIEW"` |
| `actor_id` | VARCHAR(36) | NOT NULL | FK(`users.id`) | - | ID ổn định lấy từ auth context; không lưu username/free text làm actor key | `"[internal user id]"` |
| `details` | JSON | NULL | - | - | Chi tiết đã tối thiểu hóa; không ghi password/token, PID/PHI dư thừa hoặc raw payload | `{"action": "MODIFIED", "d1": 45.2}`|
| `timestamp` | DATETIME | NOT NULL | IX | UTC NOW | Thời điểm chính xác xảy ra hành vi | `"2026-11-07T09:30:02Z"` |

---

#### DB-013: Bảng `users` (Tài khoản Người dùng Hệ thống)
* **Mục đích**: Quản lý thông tin xác thực, vai trò chuyên môn, phòng ban và cơ sở y tế của các bác sĩ và quản trị viên.
* **Module sở hữu**: `MOD-001 (Auth) & MOD-007 (Admin)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính định danh tài khoản người dùng | `"usr-doc-dung"` |
| `username` | VARCHAR(50) | NOT NULL | UQ, IX | - | Khóa tương thích nội bộ; không dùng làm credential đăng nhập | `"[redacted account]"` |
| `email` | VARCHAR(254) | NULL | UQ | - | Email Google đã xác minh, dùng cho cấp trước/đối chiếu liên kết | `"example@example.invalid"` |
| `email_verified`| BOOLEAN | NOT NULL | - | FALSE | Email đã được Google xác minh | `true` |
| `google_subject` | VARCHAR(255) | NULL | UQ khi khác NULL | - | Google `sub` ổn định, duy nhất; không log hoặc hiển thị | `"[redacted Google subject]"` |
| `password_hash` | VARCHAR(255) | NULL | - | NULL sau cutover | Trường legacy; không xác thực mật khẩu. Xóa bằng script cutover sau preflight/backup | `NULL` |
| `full_name` | VARCHAR(100) | NOT NULL | - | - | Tên hiển thị tài khoản; PHI chỉ được truy cập theo governance | `"[redacted account name]"`|
| `role` | VARCHAR(20) | NOT NULL | - | `"DOCTOR"` | Giá trị tương thích legacy; quyền hiệu lực đọc từ role grants `ADMIN`/`DOCTOR` | `"DOCTOR"` |
| `department` | VARCHAR(100) | NOT NULL | - | Mặc định | Tên khoa phòng công tác | `"Khoa Chẩn đoán Hình ảnh"` |
| `title` | VARCHAR(50) | NOT NULL | - | `""` | Chức danh chuyên môn: Bác sĩ điều trị, Trưởng khoa | `"Bác sĩ Siêu âm"` |
| `hospital` | VARCHAR(100) | NOT NULL | - | Mặc định | Tên bệnh viện công tác | `"BV ĐKQT Vinmec"` |
| `facility_id` | VARCHAR(36) | NULL | FK, IX | - | Doctor thường được gán facility; NULL với admin cấu hình toàn cục duy nhất | `"fac-hn-01"` |
| `is_global_admin`| BOOLEAN | NOT NULL | - | FALSE | Capability toàn facility chỉ cấp cho email admin cấu hình | `false` |
| `avatar` | VARCHAR(255) | NOT NULL | - | Mặc định | Đường dẫn ảnh đại diện người dùng | `"doctor_avatar.png"` |
| `is_active` | BOOLEAN | NOT NULL | - | TRUE | Trạng thái cho phép đăng nhập vào hệ thống | `true` |
| `must_change_password`| BOOLEAN| NOT NULL| - | FALSE | Trường legacy; không còn luồng đổi mật khẩu | `false` |
| `token_version` | INTEGER | NOT NULL | - | 1 | Chỉ số phiên token; tăng khi thu hồi session theo policy | `1` |
| `tokens_revoked_at`| DATETIME | NULL | - | NULL | Thời điểm toàn bộ token cũ bị vô hiệu hóa | `null` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm tạo tài khoản | `"2026-10-01T08:00:00Z"` |

#### DB-013A: Bảng `user_role_grants` (Grant Vai trò Người dùng)
* **Mục đích**: Cấp role `DOCTOR`, `ADMIN` hoặc cả hai cho cùng một hồ sơ. Role authority lấy từ bảng grant; cột `users.role` giữ tương thích legacy.
* **Ràng buộc**: Unique `(user_id, role)`; chỉ nhận role canonical; tối đa một grant `ADMIN`, thuộc tài khoản cấu hình `APP_ADMIN_EMAIL`.
* **Phạm vi đặc biệt**: `dungxoan31@gmail.com` có grants `ADMIN` + `DOCTOR`, `is_global_admin=true`, `facility_id=NULL`. Các tài khoản DOCTOR khác vẫn thuộc facility được cấp.

---

#### DB-014: Bảng `region_assignment_batches` (Phiên gán vùng theo revision)
* **Mục đích**: Lưu batch assignment có revision/hash. Danh tính từng region phải nằm ở thực thể `lesion_regions` có FK; không dùng một JSON array làm khóa định danh duy nhất.
* **Module sở hữu**: `MOD-004 (HITL Review)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `request_id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính của đợt phân vùng tổn thương | `"rab-1029-7711"` |
| `study_id` | VARCHAR(36) | NOT NULL | FK, IX | - | Tham chiếu `studies.id`; lịch sử assignment theo retention policy | `"stu-1102-88ef"` |
| `image_id` | VARCHAR(36) | NOT NULL | FK, IX | - | Tham chiếu `images.id`; lịch sử assignment theo retention policy | `"img-5541-99ad"` |
| `review_id` | VARCHAR(36) | NOT NULL | FK | - | Tham chiếu `reviews.id`; không cascade xóa history mặc định | `"rev-8812-cc33"` |
| `actor_id` | VARCHAR(36) | NOT NULL | FK(`users.id`) | - | ID ổn định của Doctor từ auth context | `"[internal user id]"` |
| `request_hash` | VARCHAR(64) | NOT NULL | - | - | Mã băm SHA-256 của yêu cầu để đảm bảo tính bất biến| `"3a4b5c6d..."` |
| `review_revision`| INTEGER | NOT NULL | - | - | Chỉ số sửa đổi rà soát tại thời điểm phân vùng | `1` |
| `response_json` | JSON | NOT NULL | - | - | Danh sách các đối tượng vùng tổn thương sau phân rã | `{"regions": [{"id": "r1"}]}` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm lưu bản ghi phân vùng | `"2026-11-07T09:30:03Z"` |

---

#### DB-015: Bảng `region_caliper_events` (Sự kiện Đo Caliper Bất biến theo Tọa độ Gốc)
* **Mục đích**: Ghi nhận toàn bộ các phép đo Caliper (trục dài D1, trục trực giao D2) được gắn với từng vùng tổn thương cụ thể trên tọa độ pixel gốc của bức ảnh siêu âm.
* **Module sở hữu**: `MOD-003 (AI Core) & MOD-004 (HITL)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `request_id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính sự kiện đo Caliper | `"rce-9921-11aa"` |
| `assignment_request_id`| VARCHAR(36)| NOT NULL| FK | - | Tham chiếu `region_assignment_batches.request_id` | `"rab-1029-7711"` |
| `study_id` | VARCHAR(36) | NOT NULL | FK | - | Tham chiếu `studies.id`; lịch sử caliper theo retention policy | `"stu-1102-88ef"` |
| `image_id` | VARCHAR(36) | NOT NULL | FK | - | Tham chiếu `images.id`; lịch sử caliper theo retention policy | `"img-5541-99ad"` |
| `review_id` | VARCHAR(36) | NOT NULL | FK | - | Tham chiếu `reviews.id`; không cascade xóa history mặc định | `"rev-8812-cc33"` |
| `region_id` | VARCHAR(36) | NOT NULL | FK(`lesion_regions.id`) | - | Mã region ổn định và có ràng buộc ảnh/revision | `"reg-01"` |
| `review_revision`| INTEGER | NOT NULL | - | - | Chỉ số sửa đổi rà soát tương ứng | `1` |
| `mask_sha256` | VARCHAR(64) | NOT NULL | - | - | Mã băm SHA-256 của mặt nạ tổn thương tại thời điểm đo| `"8f7e6d5c..."` |
| `label` | VARCHAR(2) | NOT NULL | UQ(`region_id`,`review_revision`,`label`,`measurement_revision`) | - | Nhãn thước đo: Chỉ chấp nhận `'D1'` hoặc `'D2'`; composite key ngăn ghép nhầm region/revision | `"D1"` |
| `measurement_revision`| INTEGER | NOT NULL | - | - | Lần đo thứ mấy của thước này (tối thiểu là 1) | `1` |
| `coordinate_space`| VARCHAR(40)| NOT NULL | - | - | Không gian tọa độ: `"IMAGE_SOURCE_PIXELS"` | `"IMAGE_SOURCE_PIXELS"`|
| `points_json` | JSON | NOT NULL | - | - | Tọa độ 2 mút điểm: `[{"x": 120, "y": 80}, {"x": 250, "y": 190}]`| `[{"x": 120, ...}]` |
| `source_width` | INTEGER | NOT NULL | - | - | Chiều rộng ảnh gốc tại thời điểm đo | `640` |
| `source_height`| INTEGER | NOT NULL | - | - | Chiều cao ảnh gốc tại thời điểm đo | `480` |
| `diameter_px` | FLOAT | NOT NULL | - | - | Khoảng cách đo lường tính bằng pixel | `168.07` |
| `diameter_mm` | FLOAT | NULL | CHECK > 0 | NULL | Khoảng cách vật lý theo transform hai trục của các điểm nguồn; NULL nếu provenance hoặc thuật toán không đủ để hỗ trợ §3.16.5; không suy từ một scalar px | `24.37` |
| `pixel_spacing_x_mm`| FLOAT | NULL | CHECK > 0 | NULL | Spacing source column/x; DICOM lấy Value 2 và bind đúng frame/US Region | `0.145` |
| `pixel_spacing_y_mm`| FLOAT | NULL | CHECK > 0 | NULL | Spacing source row/y; DICOM lấy Value 1 và bind đúng frame/US Region | `0.160` |
| `calibration_source`| VARCHAR(16)| NOT NULL | - | - | Nguồn `DICOM`, `MANUAL`, `UNKNOWN`; calibration phải có provenance cùng image/frame/region | `"DICOM"` |
| `calibration_hash`| VARCHAR(64)| NULL | - | NULL | Hash/version của snapshot calibration, gồm source frame/region; NULL nếu calibration không hợp lệ hoặc chưa xác minh | `"1a2b3c4d..."` |
| `actor_id` | VARCHAR(36) | NOT NULL | FK(`users.id`) | - | ID ổn định của Doctor từ auth context | `"[internal user id]"` |
| `request_hash` | VARCHAR(64) | NOT NULL | - | - | Mã băm toàn vẹn dữ liệu của bản ghi đo | `"5e6f7a8b..."` |
| `validity_status` | VARCHAR(24) | NOT NULL | CHECK | `"CURRENT"` | `CURRENT`, `STALE`, `INVALID`; mask/revision/calibration đổi phải invalidate phép đo cũ | `"CURRENT"` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm lưu bản ghi thước đo Caliper | `"2026-11-07T09:30:04Z"` |

---

#### DB-016: Bảng `region_cdss_assessments` (Đánh giá Hỗ trợ Quyết định CDSS Bất biến)
* **Mục đích**: Ghi nhận toàn bộ kết quả phân tầng nguy cơ O-RADS và IOTA gắn chặt với từng vùng tổn thương và thước đo Caliper.
* **Module sở hữu**: `MOD-005 (CDSS Engine)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `request_id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính bản ghi đánh giá CDSS | `"rca-8821-33bb"` |
| `assignment_request_id`| VARCHAR(36)| NOT NULL| FK | - | Tham chiếu `region_assignment_batches.request_id` | `"rab-1029-7711"` |
| `study_id` | VARCHAR(36) | NOT NULL | FK | - | Tham chiếu `studies.id`; assessment history theo retention policy | `"stu-1102-88ef"` |
| `image_id` | VARCHAR(36) | NOT NULL | FK | - | Tham chiếu `images.id`; assessment history theo retention policy | `"img-5541-99ad"` |
| `review_id` | VARCHAR(36) | NOT NULL | FK | - | Tham chiếu `reviews.id`; không cascade xóa history mặc định | `"rev-8812-cc33"` |
| `region_id` | VARCHAR(36) | NOT NULL | FK(`lesion_regions.id`) | - | Mã vùng có FK, phải thuộc cùng image/study/revision | `"reg-01"` |
| `review_revision`| INTEGER | NOT NULL | - | - | Revision mask/review được đánh giá | `1` |
| `rule_set` | VARCHAR(32) | NOT NULL | - | - | Bộ quy tắc cụ thể: `ORADS_US`, `IOTA_SIMPLE_RULES`; ADNEX chỉ khi được bật | `"ORADS_US"` |
| `rule_version` | VARCHAR(64) | NOT NULL | - | - | Version của rule table đã phê duyệt | `"O-RADS-US-v2022-local-v1"` |
| `calibration_hash` | VARCHAR(64) | NULL | - | NULL | Hash/version per-axis calibration cùng source frame/region; nếu rule phụ thuộc mm mà thiếu hoặc không khớp thì result là `INCOMPLETE/UNDETERMINED` | `"1a2b3c4d..."` |
| `mask_sha256` | VARCHAR(64) | NOT NULL | - | - | Mã băm SHA-256 của mặt nạ tổn thương | `"8f7e6d5c..."` |
| `assessment_revision`| INTEGER | NOT NULL | UQ(`region_id`,`review_revision`,`rule_set`,`rule_version`,`assessment_revision`) | - | Revision đánh giá trong cùng region/review/rule; ngăn ghép assessment sai | `1` |
| `vision_findings_json`| JSON | NOT NULL | - | - | Đặc trưng thị giác do AI/bác sĩ chọn (bờ, vách, chồi nhú)| `{"papillary_count": 0}` |
| `patient_context_json`| JSON | NOT NULL | - | - | Bối cảnh bệnh nhân: tiền mãn kinh, chỉ định mổ | `{"is_premenopausal": true}`|
| `source_caliper_event_id`| VARCHAR(36)| NULL | FK | NULL | Tham chiếu sự kiện D1/D2 cùng image/region/revision và calibration; bắt buộc khi rule phụ thuộc mm | `"rce-9921-11aa"` |
| `result_json` | JSON | NOT NULL | - | - | Category, descriptor, input snapshot và reason codes; thiếu input là `INCOMPLETE/UNDETERMINED`, không có khuyến nghị điều trị | `{"status": "INCOMPLETE"}`|
| `validity_status` | VARCHAR(24) | NOT NULL | CHECK | `"CURRENT"` | `CURRENT`, `STALE`, `INVALID`; review/mask/caliper/calibration/rule đổi thì kết quả cũ không còn dùng được | `"CURRENT"` |
| `actor_id` | VARCHAR(36) | NOT NULL | FK(`users.id`) | - | ID ổn định của Doctor từ auth context | `"[internal user id]"` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm lưu bản ghi đánh giá lâm sàng | `"2026-11-07T09:30:05Z"` |

---

#### DB-017: Bảng `review_batches` (Gom nhóm Đợt Rà soát Ca khám)
* **Mục đích**: Nhóm các phiên rà soát nhiều ảnh trong cùng một ca siêu âm buồng trứng vào một đợt duyệt thống nhất.
* **Module sở hữu**: `MOD-004 (HITL Review)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính đợt duyệt | `"rvb-4412-11ee"` |
| `request_id` | VARCHAR(36) | NOT NULL | UQ theo facility/study/actor, IX | - | Idempotency key; same key/payload replays same resource, payload mismatch returns 409 | `"req-batch-01"` |
| `actor_id` | VARCHAR(36) | NOT NULL | FK(`users.id`) | - | Doctor lấy từ auth context, không từ client | `"usr-doc-dung"` |
| `study_id` | VARCHAR(36) | NOT NULL | FK | - | Tham chiếu `studies.id` được duyệt | `"stu-1102-88ef"` |
| `request_hash` | VARCHAR(64) | NOT NULL | - | - | Mã băm toàn vẹn nội dung của toàn đợt duyệt | `"4f5e6d7c..."` |
| `expected_revision` | INTEGER | NOT NULL | - | - | Revision kiểm tra trong cùng transaction với lease trước khi commit batch | `1` |
| `response_json`| JSON | NOT NULL | - | - | Tóm tắt kết quả rà soát của toàn bộ ảnh | `{"total_reviewed": 2}` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm hoàn tất đợt duyệt | `"2026-11-07T09:30:06Z"` |

---

#### DB-018: Bảng `hitl_sessions` (Phiên Nghiên cứu Tương tác Người - Máy)
* **Mục đích**: Quản lý vòng đời của một phiên nghiên cứu Human-in-the-Loop thu thập hành vi lâm sàng của bác sĩ.
* **Module sở hữu**: `MOD-004 (HITL Telemetry)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính phiên nghiên cứu HITL | `"ses-7712-44cc"` |
| `study_id` | VARCHAR(36) | NOT NULL | FK, IX | - | Tham chiếu `studies.id` được nghiên cứu | `"stu-1102-88ef"` |
| `actor_id` | VARCHAR(64) | NOT NULL | - | - | ID nghiên cứu participant/actor đã pseudonymize theo governance | `"[internal user id]"` |
| `participant_code`| VARCHAR(64)| NOT NULL| - | - | Mã định danh người tham gia nghiên cứu ẩn danh | `"P_DOC_04"` |
| `participant_role`| VARCHAR(30)| NOT NULL| - | - | Vai trò nghiên cứu: `clinician`, `technical_tester`; không phải login role/RBAC actor | `"clinician"` |
| `data_origin` | VARCHAR(30) | NOT NULL | - | - | Nguồn dữ liệu: `live` (Khám thật), `technical_fixture`, `demo`| `"demo"` |
| `status` | VARCHAR(30) | NOT NULL | - | `"IN_PROGRESS"`| Trạng thái: `IN_PROGRESS`, `COMPLETED`, `ABORTED` | `"COMPLETED"` |
| `review_batch_id`| VARCHAR(36)| NULL | FK | NULL | Tham chiếu `review_batches.id` nếu phiên lưu thành công| `"rvb-4412-11ee"` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm bắt đầu mở phiên Workstation | `"2026-11-07T09:20:00Z"` |
| `completed_at` | DATETIME | NULL | - | NULL | Thời điểm bác sĩ bấm hoàn thành rà soát | `"2026-11-07T09:30:06Z"` |

---

#### DB-019: Bảng `hitl_events` (Chuỗi Sự kiện Vi mô Tương tác HITL)
* **Mục đích**: Ghi nhận chi tiết từng thao tác chuột (nét vẽ, thay đổi cọ, độ trễ, hoàn tác) phục vụ phân tích công thái học y tế.
* **Module sở hữu**: `MOD-004 (HITL Telemetry)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính sự kiện | `"evt-1111-2222"` |
| `event_id` | VARCHAR(36) | NOT NULL | UQ, IX | - | Mã UUID sự kiện sinh từ phía Client | `"client-evt-88"` |
| `session_id` | VARCHAR(36) | NOT NULL | FK, IX | - | Tham chiếu `hitl_sessions.id` | `"ses-7712-44cc"` |
| `task_id` | VARCHAR(36) | NOT NULL | IX | - | Mã tác vụ nhỏ trong phiên | `"task-mask-01"` |
| `image_id` | VARCHAR(36) | NOT NULL | FK | - | Tham chiếu `images.id` | `"img-5541-99ad"` |
| `prediction_id` | VARCHAR(36) | NULL | FK | NULL | Tham chiếu `predictions.id` | `"prd-4412-aa77"` |
| `seq` | INTEGER | NOT NULL | - | - | Số thứ tự tăng dần của sự kiện trong phiên | `1` |
| `event_type` | VARCHAR(50) | NOT NULL | - | - | Loại sự kiện: `brush_stroke`, `undo`, `zoom`, `save`...| `"brush_stroke"` |
| `client_utc` | VARCHAR(50) | NOT NULL | - | - | Dấu thời gian ghi nhận tại đồng hồ trình duyệt | `"2026-11-07T09:25:30.123Z"`|
| `elapsed_ms` | FLOAT | NOT NULL | - | - | Thời gian trôi qua từ sự kiện trước đó (ms) | `145.2` |
| `session_elapsed_ms`| FLOAT | NOT NULL | - | - | Tổng thời gian trôi qua từ lúc bắt đầu phiên (ms) | `330120.5` |
| `payload_hash` | VARCHAR(64) | NOT NULL | - | - | Mã băm SHA-256 của gói dữ liệu sự kiện | `"abc1234..."` |
| `payload` | JSON | NULL | - | - | Payload nghiên cứu đã lọc PHI; tọa độ/interaction cần data minimization và retention policy | `{"stroke_len": 42}` |
| `actor_id` | VARCHAR(36) | NOT NULL | FK(`users.id`) | - | User ID ổn định từ auth context; research participant pseudonym lưu riêng trong protocol | `"[internal user id]"` |
| `received_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm máy chủ tiếp nhận sự kiện | `"2026-11-07T09:25:31Z"` |

---

#### DB-020: Bảng `ui_events` (Nhật ký Sự kiện Giao diện Người dùng)
* **Mục đích**: Thu thập dữ liệu hành vi điều hướng màn hình, các lượt bấm nút, chuyển tab và lỗi hiển thị giao diện.
* **Module sở hữu**: `MOD-007 (Audit & Analytics)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính sự kiện UI | `"uie-3312-77ff"` |
| `case_id` | VARCHAR(36) | NULL | FK, IX | - | Tham chiếu `studies.id` liên quan (nếu có) | `"stu-1102-88ef"` |
| `user_id` | VARCHAR(64) | NOT NULL | IX | - | ID nội bộ người dùng tương tác; telemetry theo minimization policy | `"[internal user id]"` |
| `event_type` | VARCHAR(50) | NOT NULL | IX | - | Loại sự kiện: `NAVIGATE`, `CLICK_TOOL`, `ERROR_TOAST` | `"NAVIGATE"` |
| `payload_json` | JSON | NULL | - | - | Dữ liệu ngữ cảnh đi kèm (route đích, tên nút bấm) | `{"to": "#viewer"}` |
| `t_ms` | FLOAT | NOT NULL | IX | - | Mốc thời gian tương đối tính từ lúc nạp trang | `12450.0` |
| `created_at` | DATETIME | NOT NULL | IX | UTC NOW | Thời điểm ghi nhận sự kiện vào CSDL | `"2026-11-07T09:20:15Z"` |

---

#### DB-021: Bảng `notifications` (Thông báo Lâm sàng & Hệ thống)
* **Mục đích**: Quản lý notification theo recipient/facility với event enum versioned; recipients chỉ là user có role `DOCTOR` hoặc `ADMIN` theo policy.
* **Module sở hữu**: `MOD-008 (Notifications)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính thông báo | `"ntf-8812-33cc"` |
| `recipient_id` | VARCHAR(36) | NOT NULL | FK, IX | - | Tham chiếu `users.id` (Người nhận thông báo) | `"usr-doc-dung"` |
| `facility_id` | VARCHAR(36) | NULL | FK | - | Tham chiếu `facilities.id` phát sinh sự kiện | `"fac-hn-01"` |
| `study_id` | VARCHAR(36) | NULL | FK | - | Tham chiếu `studies.id` liên quan đến thông báo | `"stu-1102-88ef"` |
| `event_type` | VARCHAR(64) | NOT NULL | CHECK | - | Enum dùng thống nhất giữa DB/job/API/UI: `NEW_STUDY_INTAKE`, `CASE_ASSIGNED`, `IMAGE_NEEDS_REUPLOAD`, `IMAGE_REPLACED`, `LEASE_EXPIRING_WARNING` | `"NEW_STUDY_INTAKE"` |
| `title` | VARCHAR(255) | NOT NULL | - | - | Tiêu đề thông báo hiển thị ngắn gọn | `"Có ca siêu âm mới cần duyệt"`|
| `message` | TEXT | NOT NULL | - | - | Nội dung chi tiết thông báo | `"Lượt khám 000085 đã được nạp ảnh"`|
| `is_read` | BOOLEAN | NOT NULL | - | FALSE | Đã đọc thông báo chưa | `false` |
| `read_at` | DATETIME | NULL | - | NULL | Thời điểm người dùng nhấp xem thông báo | `null` |
| `delivery_status` | VARCHAR(16) | NOT NULL | CHECK | `"PENDING"` | `PENDING`, `DELIVERED`, `FAILED`; retry durable theo policy | `"PENDING"` |
| `retry_count` | INTEGER | NOT NULL | CHECK >= 0 | 0 | Số lần retry phân phối | `0` |
| `next_attempt_at` | DATETIME | NULL | IX | NULL | Lịch retry/backoff nếu phân phối thất bại | `null` |
| `dedup_key` | VARCHAR(128) | NULL | UQ(`recipient_id`, `dedup_key`) | NULL | Dedup riêng theo recipient và event scope; retention/expiry cần được chốt | `"study-01:new"` |
| `repeat_count` | INTEGER | NOT NULL | CHECK >= 1 | 1 | Số lần cùng event được gộp; không sửa `created_at` | `1` |
| `last_seen_at` | DATETIME | NULL | - | NULL | Thời điểm event trùng gần nhất; không thay `created_at` | `null` |
| `dedup_expires_at` | DATETIME | NULL | IX | NULL | Hạn áp dụng dedup theo event policy | `null` |
| `created_at` | DATETIME | NOT NULL | IX | UTC NOW | Thời điểm sinh thông báo | `"2026-11-07T09:21:05Z"` |

---

#### DB-022: Bảng `image_quality_requests` (Yêu cầu Bổ sung/Thay ảnh trong Study)
* **Mục đích**: Hợp đồng mục tiêu để Doctor ghi nhận ảnh cần bổ sung/thay trong cùng Study. Đây không phải workflow phân công Technician và không đổi Study sang trạng thái correction; implementation/migration còn `[OPEN: IMPLEMENTATION RECONCILIATION]`.
* **Module sở hữu**: `MOD-004 (HITL Review)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính yêu cầu chất lượng ảnh | `"iqr-7712-44bb"` |
| `study_id` | VARCHAR(36) | NOT NULL | FK, IX | - | Cùng Study; mọi relation phải cùng facility | `"stu-1102-88ef"` |
| `source_image_id` | VARCHAR(36) | NULL | FK(`images.id`) | NULL | Ảnh nguồn bị đánh dấu; NULL nếu cần bổ sung ảnh mới | `"img-5541-99ad"` |
| `requested_by_user_id` | VARCHAR(36) | NOT NULL | FK(`users.id`) | - | Doctor lấy từ auth context, không nhận actor từ client | `"usr-doc-dung"` |
| `resolved_by_user_id` | VARCHAR(36) | NULL | FK(`users.id`) | NULL | Doctor từ auth context xác nhận ảnh mới đạt yêu cầu | `null` |
| `status` | VARCHAR(32) | NOT NULL | CHECK | `"OPEN"` | `OPEN`, `RESOLVED`, `CANCELLED`; không có Technician assignment/status | `"OPEN"` |
| `review_revision`| INTEGER | NOT NULL | - | - | Revision hiện hành khi ghi nhận issue | `1` |
| `reason_code` | VARCHAR(32) | NOT NULL | CHECK | - | Mã lý do chất lượng có allowlist; mô tả tự do phải tránh PHI | `"BLURRED"`|
| `draft_payload`| JSON | NULL | - | NULL | ROI ở source coordinates, giới hạn kích thước; không nhúng PHI | `{"roi": [100, 200, 50, 50]}` |
| `replacement_image_id` | VARCHAR(36) | NULL | FK(`images.id`) | NULL | Ảnh bổ sung/thay trong cùng Study; ảnh cũ vẫn được giữ | `null` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm Doctor tạo yêu cầu | `"2026-11-07T09:24:00Z"` |
| `updated_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm trạng thái yêu cầu thay đổi | `"2026-11-07T09:24:00Z"` |

---

#### DB-023: Bảng `pending_file_deletions` (Hàng đợi Dọn dẹp Tệp Đĩa Cứng Bền vững)
* **Mục đích**: Theo dõi file chỉ được phép xóa sau khi retention/legal hold và tham chiếu dữ liệu đã được kiểm tra; không suy ra việc xóa vật lý từ thao tác archive Study.
* **Module sở hữu**: `MOD-002 (Cases Storage)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính tác vụ xóa tệp | `"pfd-9912-88aa"` |
| `relative_path`| VARCHAR(500) | NOT NULL | IX | - | Đường dẫn canonical dưới storage root; worker từ chối traversal/symlink escape | `"uploads/stu-11/hash.png"`|
| `status` | VARCHAR(24) | NOT NULL | CHECK | `"PENDING"` | `PENDING`, `RETRY`, `DELETED`, `FAILED`; không đánh dấu hoàn tất trước khi xác nhận | `"PENDING"` |
| `retry_count` | INTEGER | NOT NULL | CHECK >= 0 | 0 | Số lần retry bền vững | `0` |
| `next_attempt_at` | DATETIME | NULL | IX | NULL | Backoff schedule; retry tăng dần và cảnh báo khi vượt ngưỡng | `null` |
| `last_error_code` | VARCHAR(64) | NULL | - | NULL | Mã lỗi đã làm sạch, không lưu path/token/PHI trong log | `null` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm đưa vào hàng đợi xóa tệp | `"2026-11-07T09:35:00Z"` |
| `completed_at` | DATETIME | NULL | - | NULL | Thời điểm xác nhận xóa hoặc đóng tác vụ sau retry policy | `null` |

---

#### DB-024: Bảng `email_verification_challenges` (Thử thách Xác minh Email OTP)
* **Trạng thái**: Retired; không dùng sau chuyển đổi Google-only. Schema cũ có thể còn trong database cho đến khi migration dọn dẹp riêng được duyệt.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa chính thử thách OTP | `"evc-1029-44aa"` |
| `email` | VARCHAR(254) | NOT NULL | UQ | - | Địa chỉ email theo privacy policy (duy nhất trong bảng challenge)| `"example@example.invalid"` |
| `code_digest` | VARCHAR(128) | NOT NULL | - | - | HMAC keyed digest hoặc password-hash phù hợp cho OTP entropy thấp; plain SHA-256 không chống offline brute force | `"keyed-digest..."` |
| `expires_at` | DATETIME | NOT NULL | - | - | Thời điểm mã OTP hết hạn (hiệu lực 15 phút) | `"2026-11-07T09:40:00Z"` |
| `attempts` | INTEGER | NOT NULL | CHECK >= 0 | 0 | Tăng nguyên tử; khóa challenge sau policy limit đã duyệt | `0` |
| `resend_count` | INTEGER | NOT NULL | - | 0 | Số lần yêu cầu gửi lại mã (tối đa 3 lần) | `0` |
| `last_sent_at` | DATETIME | NOT NULL | - | - | Thời điểm gửi mã OTP gần nhất (chống spam) | `"2026-11-07T09:25:00Z"` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm tạo thử thách | `"2026-11-07T09:25:00Z"` |
| `consumed_at` | DATETIME | NULL | - | NULL | Consume một lần trong cùng transaction với xác minh | `null` |

---

#### DB-025: Bảng `consumed_password_reset_tokens` (Mã Khôi phục Mật khẩu Đã Tiêu thụ)
* **Trạng thái**: Retired; không có password reset route trong Google-only flow. Schema cũ chỉ được xóa bằng migration được rà soát riêng.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `token_id` | VARCHAR(64) | NOT NULL | PK | - | Digest/JTI của reset token; không lưu bearer token rõ | `"tok-uuid-7712"` |
| `user_id` | VARCHAR(36) | NOT NULL | FK(`users.id`) | - | User mục tiêu; tránh liên kết bằng username có thể đổi | `"usr-doc-dung"` |
| `expires_at` | DATETIME | NOT NULL | IX | - | Hạn reset; token hết hạn không thể consume | `"2026-11-07T10:00:00Z"` |
| `consumed_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm token được sử dụng thành công | `"2026-11-07T09:28:00Z"` |

---

#### DB-026: Bảng `auth_rate_limits` (Giới hạn Tần suất Đăng nhập An toàn)
* **Mục đích**: Giới hạn thử Google sign-in theo IP và account subject digest; không lưu Google credential/token rõ.
* **Module sở hữu**: `MOD-001 (Auth & Security)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `subject_key` | VARCHAR(64) | NOT NULL | PK | - | Keyed digest theo scope account/IP; không lưu IP hoặc username rõ trong bảng | `"sub_hash_9821a"` |
| `window_started_at`| DATETIME | NOT NULL | IX | - | Thời điểm bắt đầu cửa sổ trượt tính toán (Window) | `"2026-11-07T09:20:00Z"` |
| `attempt_count`| INTEGER | NOT NULL | CHECK >= 0 | - | Counter tăng atomically | `3` |
| `window_seconds` | INTEGER | NOT NULL | CHECK > 0 | - | Độ dài cửa sổ cấu hình duy nhất, đồng bộ với auth policy | `900` |
| `locked_until` | DATETIME | NULL | IX | NULL | Cập nhật atomically; khi khóa trả 429 kèm `Retry-After` | `null` |

---

#### DB-027: Bảng `lesion_regions` (Danh tính Vùng Tổn thương)
* **Mục đích**: Danh tính ổn định cho từng region trong một ảnh/revision, để phép đo Caliper và CDSS tham chiếu bằng FK thay vì chỉ dùng ID nằm trong JSON.
* **Module sở hữu**: `MOD-004 (HITL Review)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa ổn định của region | `"reg-01"` |
| `study_id` | VARCHAR(36) | NOT NULL | FK, IX | - | Study thuộc facility đã xác minh | `"stu-1102-88ef"` |
| `image_id` | VARCHAR(36) | NOT NULL | FK, IX | - | Ảnh nguồn chứa region | `"img-5541-99ad"` |
| `assignment_request_id` | VARCHAR(36) | NOT NULL | FK | - | Batch assignment tạo hoặc cập nhật region | `"rab-1029-7711"` |
| `review_id` | VARCHAR(36) | NOT NULL | FK | - | Review snapshot của region | `"rev-8812-cc33"` |
| `review_revision` | INTEGER | NOT NULL | IX | - | Revision mask; region thuộc revision duy nhất này | `1` |
| `region_number` | INTEGER | NOT NULL | UQ(`image_id`,`review_revision`,`region_number`), CHECK > 0 | - | Số thứ tự duy nhất trong ảnh/revision | `1` |
| `laterality` | VARCHAR(8) | NOT NULL | CHECK | - | `LEFT`, `RIGHT`, hoặc `UNKNOWN`; không suy diễn bên không quan sát | `"RIGHT"` |
| `mask_sha256` | VARCHAR(64) | NOT NULL | - | - | Hash mask region ở source coordinates | `"8f7e6d5c..."` |
| `status` | VARCHAR(24) | NOT NULL | CHECK | `"CURRENT"` | `CURRENT`, `STALE`, `REJECTED`; revision mới làm region cũ stale | `"CURRENT"` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm tạo region | `"2026-11-07T09:30:03Z"` |

#### DB-028: Bảng `model_registry` (Danh mục Mô hình Được Quản trị)
* **Mục đích**: Quản lý artifact model qua managed allowlist, signed manifest/provenance, staged validation, activation và rollback; không nạp arbitrary client path.
* **Module sở hữu**: `MOD-007 (Admin Governance)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | Khóa entry model registry | `"mdl-001"` |
| `model_key` | VARCHAR(64) | NOT NULL | UQ | - | Alias trong server-side allowlist | `"ovarian-seg-v1"` |
| `version` | VARCHAR(100) | NOT NULL | UQ(`model_key`, `version`) | - | Version bất biến của artifact | `"1.0.0"` |
| `artifact_ref` | VARCHAR(500) | NOT NULL | - | - | Ref/path dưới managed root; reject path traversal/external arbitrary path | `"models/ovarian-seg-v1/weights.pth"` |
| `artifact_sha256` | VARCHAR(64) | NOT NULL | - | - | Hash kiểm tra checkpoint bytes | `"ce758032..."` |
| `manifest_signature` | VARCHAR(512) | NOT NULL | - | - | Signature/key reference xác minh manifest theo policy | `"[signature reference]"` |
| `provenance_json` | JSON | NOT NULL | - | - | Training data/split manifest hash, code/dependency/preprocessing versions | `{"split_manifest_sha256": "..."}` |
| `status` | VARCHAR(24) | NOT NULL | CHECK | `"STAGED"` | `STAGED`, `VALIDATED`, `ACTIVE`, `REJECTED`, `RETIRED` | `"STAGED"` |
| `activated_at` | DATETIME | NULL | - | NULL | Thời điểm activate; chỉ một active version trên mỗi deployment key | `null` |
| `created_by_user_id` | VARCHAR(36) | NOT NULL | FK(`users.id`) | - | Admin/capability actor được server xác thực | `"usr-admin-01"` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm đăng ký artifact | `"2026-11-07T09:30:03Z"` |

#### DB-029: Bảng `auth_sessions` (Phiên Refresh Token)
* **Mục đích**: Quản lý refresh-token rotation và thu hồi theo từng phiên; không lưu bearer token rõ.
* **Module sở hữu**: `MOD-001 (Auth & Security)`.
| Tên Cột | Kiểu Dữ liệu | Nullable | Khóa / Index | Giá trị Mặc định | Mô tả Nghiệp vụ & Ràng buộc | Ví dụ Dữ liệu |
|:---|:---|:---:|:---:|:---:|:---|:---|
| `id` | VARCHAR(36) | NOT NULL | PK | UUIDv4 | ID phiên do server cấp | `"ses-31f0-402a"` |
| `user_id` | VARCHAR(36) | NOT NULL | FK(`users.id`), IX | - | User lấy từ token đã xác thực | `"[internal user id]"` |
| `token_family_id` | VARCHAR(36) | NOT NULL | IX | - | Nhóm rotation để phát hiện refresh-token reuse | `"fam-0d11-893a"` |
| `refresh_jti_hash` | VARCHAR(64) | NOT NULL | UQ | - | Digest JTI; token rõ chỉ ở HttpOnly cookie | `"[redacted digest]"` |
| `created_at` | DATETIME | NOT NULL | - | UTC NOW | Thời điểm tạo phiên | `"2026-11-07T09:30:00Z"` |
| `expires_at` | DATETIME | NOT NULL | IX | - | Hạn token theo policy đã duyệt | `"2026-11-14T09:30:00Z"` |
| `last_used_at` | DATETIME | NULL | - | NULL | Thời điểm rotation gần nhất | `null` |
| `revoked_at` | DATETIME | NULL | IX | NULL | Thời điểm thu hồi phiên | `null` |
| `revocation_reason` | VARCHAR(32) | NULL | - | NULL | `LOGOUT`, `ROTATED`, `REUSE_DETECTED`, `PASSWORD_RESET`, `USER_DEACTIVATED` | `null` |
| `replaced_by_session_id` | VARCHAR(36) | NULL | FK(`auth_sessions.id`) | NULL | Phiên mới khi rotation | `null` |
| `created_from_session_id` | VARCHAR(36) | NULL | FK(`auth_sessions.id`) | NULL | Phiên trước trong rotation chain | `null` |

### 3.9.3. Sơ đồ Quan hệ Cốt lõi (Mermaid ER Diagram; không biểu diễn đủ 29 thực thể)

```mermaid
erDiagram
    facilities ||--o{ users : "thuộc cơ sở"
    facilities ||--o{ visits : "tiếp nhận"
    facilities ||--o{ patients : "quản lý hồ sơ"
    facilities ||--o{ patient_directory : "lưu danh bạ"
    facilities ||--o{ studies : "thực hiện"

    patients ||--o{ studies : "có các ca"
    patient_directory ||--o{ studies : "đối chiếu"
    visits ||--o{ studies : "chứa các ca"

    users ||--o{ studies : "phụ trách"
    users ||--o{ case_leases : "sở hữu lease"
    users ||--o{ notifications : "nhận thông báo"
    users ||--o{ image_quality_requests : "ghi nhận chất lượng ảnh"

    studies ||--o{ images : "chứa ảnh"
    studies ||--o| case_leases : "được thuê độc quyền"
    studies ||--o{ hitl_sessions : "được nghiên cứu"
    studies ||--o{ review_batches : "gom đợt duyệt"
    studies ||--o{ image_quality_requests : "bổ sung hoặc thay ảnh"

    images ||--o{ predictions : "được AI phân tích"
    model_registry ||--o{ predictions : "cung cấp version đã pin"
    images ||--o{ reviews : "được bác sĩ rà soát"

    predictions ||--o{ reviews : "làm cơ sở rà soát"
    reviews ||--o| active_learning_queue : "ứng viên nghiên cứu qua QC"

    studies ||--o{ region_assignment_batches : "phân vùng tổn thương"
    region_assignment_batches ||--o{ region_caliper_events : "đo kích thước D1/D2"
    region_assignment_batches ||--o{ region_cdss_assessments : "đánh giá O-RADS/IOTA"
    images ||--o{ lesion_regions : "chứa vùng theo revision"
    lesion_regions ||--o{ region_caliper_events : "được đo"
    lesion_regions ||--o{ region_cdss_assessments : "được đánh giá"
    region_caliper_events ||--o| region_cdss_assessments : "cung cấp số đo"

    hitl_sessions ||--o{ hitl_events : "ghi nhận thao tác vi mô"
```

---

### 3.9.4. Bảng Ánh xạ Nghiệp vụ - Cơ sở Dữ liệu (Traceability Mapping)
| Mã Chức năng | Tên Chức năng | Bảng Đọc (Read) | Bảng Ghi (Write) | Quy tắc Giao dịch & Toàn vẹn Dữ liệu |
|:---|:---|:---|:---|:---|
| **FN-001** | Đăng nhập hệ thống | `users`, `auth_sessions`, `auth_rate_limits` | `auth_sessions`, `audit_logs`, `auth_rate_limits` | Refresh rotation/reuse detection, per-session logout và account-wide revocation qua session records. |
| **FN-002** | Khởi tạo ca siêu âm | `patient_directory`, `visit_number_sequences` | `visits`, `studies`, `visit_number_sequences`, `audit_logs` | Patient ID tùy chọn; transaction/idempotency; unique scope Visit còn `[OPEN]`; exhaustion trả 409. |
| **FN-003** | Tải ảnh siêu âm | `studies` | `images`, `audit_logs` | Kiểm tra trùng `source_content_sha256` trong cùng `study_id`. |
| **FN-004** | Nhận quyền thuê ca | `case_leases`, `users`, `studies` | `case_leases` | Conditional update/CAS, TTL server-side, lease + expected revision được kiểm tra trong cùng transaction; conflict 409. |
| **FN-005** | AI suy luận U-Net++ | `images`, `model_registry` | `predictions` | Atomic job/file lifecycle, model/checkpoint hash và preprocessing provenance; số đo mm có thể NULL. |
| **FN-006** | Đo Caliper tự động | `images`, `predictions`, `lesion_regions` | `region_caliper_events` | Source coordinates; spacing X/Y của đúng US Region; thiếu calibration thì chỉ px/NULL mm. |
| **FN-007** | Bác sĩ lưu rà soát | `studies`, `case_leases`, `predictions` | `reviews`, `studies`, `active_learning_queue` | Mở giao dịch: So khớp mask, gán action, tăng `review_revision`. |
| **FN-008** | Suy luận luật O-RADS | `lesion_regions`, `region_caliper_events` | `region_cdss_assessments` | Gắn rule/version, input hash, calibration và review revision; thay đổi đầu vào làm kết quả stale. |
| **FN-009** | IOTA Simple Rules / ADNEX | `lesion_regions`, `region_caliper_events` | `region_cdss_assessments` | ADNEX remains disabled until covariates, missingness, model/version and clinical validation are approved. |
| **FN-010** | Quản lý mô hình AI | `model_registry` | `model_registry`, `audit_logs` | Managed allowlist, signed manifest/provenance, staged health check and rollback; arbitrary client path bị từ chối. |

---

## 3.10. Đặc tả API và Tích hợp (API Contracts)

### 3.10.1. Nguyên tắc Thiết kế API & Chuẩn Giao tiếp
1. **Quy ước API target**: Các path/method/format bên dưới là mục tiêu `[UNVERIFIED]`, không phải bằng chứng tuân thủ hiện hành. JSON (`application/json`) dùng cho payload thông thường; upload/download ảnh và gói export dùng media type phù hợp sau khi đối chiếu OpenAPI.
2. **Quy chuẩn Định tuyến (Routing Conventions)**:
   - Root URL: `http://localhost:8000` (Môi trường máy trạm độc lập Localhost).
   - Base API Prefix target: `/api/...` và `/api/v1/...`; phiên bản route thực tế `[UNVERIFIED]`.
   - Tên danh từ số nhiều cho tài nguyên (`/api/cases`, `/api/images`, `/api/notifications`, `/api/v1/facilities`).
3. **Tiêu đề Yêu cầu Chuẩn hóa (Standard Request Headers)**:
   - `Authorization: Bearer <access_token>`: Bắt buộc trên endpoint yêu cầu xác thực (ngoại trừ Google auth configuration/callback và minimal Health/Liveness/Capabilities đã allowlist). Không có Register, Forgot Password hoặc password-login endpoint. Metrics chi tiết luôn yêu cầu Authorization và role `ADMIN`.
   - `Idempotency-Key: <UUIDv4>`: Bắt buộc theo target cho `POST /api/cases`, `POST /api/upload`, `POST /api/predict/{image_id}`, `POST /api/review` và batch review; cùng key/scope/payload replay cùng resource, payload khác trả 409. API implementation cần reconciliation `[UNVERIFIED]`.
   - `X-Case-Lease-Token: <UUIDv4>`: Bắt buộc trong phiên làm việc của Bác sĩ trên Workstation nhằm chứng thực quyền sở hữu khóa chỉnh sửa độc quyền của ca khám.
   - `X-Case-Page-Instance-Id: <UUIDv4>`: Bắt buộc để nhận diện tab trình duyệt cụ thể đang thực hiện thao tác, ngăn chặn tương tác chéo từ nhiều tab của cùng một tài khoản.
4. **Mã Trạng thái HTTP (HTTP Status Codes)**:
   - `200 OK`: Yêu cầu thực thi thành công, trả về dữ liệu tương ứng.
   - `201 Created` + `Location`: Target khi POST tạo resource; `200` cho thao tác đồng bộ/update trả resource; `202` chỉ cho job bất đồng bộ có `job_id`/status lookup.
   - `202 Accepted`: Target khi một nghiệp vụ bất đồng bộ được xử lý; chỉ giữ khi contract có trạng thái/job lookup.
   - `204 No Content`: Chỉ cho operation không cần response body. Soft-delete/deactivate trả `200` kèm trạng thái mới; hard-delete chỉ khi retention/foreign-key policy cho phép.
   - `400 Bad Request`: Dữ liệu đầu vào sai định dạng nghiệp vụ, tệp ảnh hỏng hoặc tham số không hợp lệ.
   - `401 Unauthorized`: Thiếu hoặc token xác thực không hợp lệ/hết hạn.
   - `403 Forbidden`: Người dùng đã xác thực nhưng thiếu quyền; cross-facility lookup dùng policy thống nhất, có thể trả 404 để tránh resource enumeration.
   - `404 Not Found`: Không tìm thấy tài nguyên theo ID (Ca khám, Ảnh, Người dùng, Thư mục).
   - `409 Conflict`: Lease/revision/idempotency/unique-scope conflict; response không tiết lộ danh tính người giữ lease hoặc tài nguyên ngoài facility.
   - `422 Unprocessable Entity`: Dữ liệu không vượt qua Schema Validation của Pydantic (thiếu trường bắt buộc, sai kiểu dữ liệu).
   - `429 Too Many Requests`: Vượt quá hạn mức tần suất truy cập (Rate Limit trên API Đăng nhập/Xác thực).
   - `500 Internal Server Error`: Lỗi máy chủ chưa được kiểm soát (Exception không bắt được).
   - `501 Not Implemented`: Target cho tính năng bị khóa trong RUO, gồm official report `POST /api/generate-report`; route enforcement và mọi alias `[UNVERIFIED]`.
   - `503 Service Unavailable`: Dịch vụ suy luận AI quá tải (Hàng đợi đã đầy hoặc tiến trình tính toán bị nghẽn).

Các status đang lặp `200/422` trong catalog còn lại là placeholder `[UNVERIFIED]`, không phải contract. Mọi create/delete route cần chốt status, `Location`, soft-delete state, idempotency và side effect trong OpenAPI/source reconciliation (`ISS-011`); không dùng placeholder để triển khai client.

---

### 3.10.2. Danh mục 124 ID Endpoint trong Bản nháp (Master API Catalog `[UNVERIFIED]`)

124 là số ID/dòng được liệt kê trong tài liệu nguồn, không phải số endpoint đã đối chiếu với OpenAPI hoặc router hiện hành. Mỗi method/path/schema/status/role/tenant scope trong các bảng dưới đây là hợp đồng mục tiêu hoặc nội dung cần reconciliation. Không dùng catalog làm bằng chứng runtime.

#### Bảng 3.10.2.1: Nhóm 1 - Xác thực & Quản trị Danh tính (Authentication & RBAC; gồm cả legacy IDs đã retire)
| Mã API | Phương thức | Đường dẫn Endpoint | Tóm tắt Chức năng | Tham số & Tiêu đề | Request Body | Mã Phản hồi |
|:---|:---|:---|:---|:---|:---|:---|
| **API-030** | Retired | `/api/auth/change-password` | Legacy path; không có route đổi mật khẩu | - | - | Không áp dụng |
| **API-031** | `GET` | `/api/auth/current-user` | Lấy thông tin tài khoản hiện tại | `Authorization` | Không | 200, 422 |
| **API-032** | Retired | `/api/auth/forgot-password` | Legacy path; không có chức năng khôi phục password trong ứng dụng | - | - | Không áp dụng |
| **API-033** | `POST` | `/api/auth/google/callback` | Kiểm tra GIS CSRF/ID token, ánh xạ user nội bộ, cấp phiên cookie | `g_csrf_token` cookie/body | GIS credential form | 303, 429 |
| **API-034** | `POST` | `/api/auth/logout` | Đăng xuất và thu hồi phiên cookie hiện tại; deactivation thu hồi session user | HttpOnly refresh cookie | Không | 204, 401 `[TARGET]` |
| **API-035** | `POST` | `/api/auth/refresh` | Rotation refresh cookie; phát hiện reuse và thu hồi token family | HttpOnly refresh cookie; không dựa vào access token hết hạn | Không | 200, 401, 429 `[TARGET]` |
| **API-036** | Retired | `/api/auth/register` | Legacy path; user phải được admin cấp trước | - | - | Không áp dụng |
| **API-037** | Retired | `/api/auth/resend-verification` | Legacy path; không phát hành OTP email | - | - | Không áp dụng |
| **API-038** | Retired | `/api/auth/reset-password` | Legacy path; không có password reset | - | - | Không áp dụng |
| **API-039** | `GET` | `/api/auth/users` | ADMIN liệt kê người dùng trong facility scope; admin cấu hình thấy toàn hệ thống | `Authorization` | Không | 200, 403, 404 `[TARGET]` |
| **API-040** | Retired | `/api/auth/verify-email` | Legacy path; Google xác minh email khi đăng nhập/liên kết | - | - | Không áp dụng |
| **API-041** | `GET` | `/api/auth/google/config` | Trả public Google client ID và callback URI | Không | Không | 200 |

#### Bảng 3.10.2.2: Nhóm 2 - Quản lý Ca khám Lâm sàng (Clinical Cases - 18 APIs)
| Mã API | Phương thức | Đường dẫn Endpoint | Tóm tắt Chức năng | Tham số & Tiêu đề | Request Body | Mã Phản hồi |
|:---|:---|:---|:---|:---|:---|:---|
| **API-042** | `GET` | `/api/cases` | Lấy danh sách ca khám (Lọc, Tìm kiếm, Phân trang) | `search, status, date, limit, offset, Authorization` | Không | 200, 422 |
| **API-043** | `POST` | `/api/cases` | Khởi tạo hồ sơ ca khám siêu âm mới | `Idempotency-Key, Authorization` | `CaseCreateRequest` | 201, 409, 422 `[TARGET]` |
| **API-044** | `POST` | `/api/cases/search` | Tìm kiếm nâng cao ca khám theo tiêu chí | `Authorization` | `CaseSearchRequest` | 200, 422 |
| **API-045** | `DELETE` | `/api/cases/{study_id}` | Legacy catalog operation; target là archive/retention policy, không hard-delete mặc định | `study_id, Authorization` | Không | `[OPEN: retention/legal hold]` |
| **API-046** | `GET` | `/api/cases/{study_id}` | Lấy chi tiết hồ sơ ca khám và danh sách ảnh | `study_id, Authorization` | Không | 200, 422 |
| **API-047** | `POST` | `/api/cases/{study_id}/assign` | Phân công ca khám cho bác sĩ chẩn đoán | `study_id, Authorization` | `AssignCaseRequest` | 200, 422 |
| **API-048** | `POST` | `/api/cases/{study_id}/claim` | Bác sĩ tự nhận ca khám vào danh sách xử lý | `study_id, Authorization` | Không | 200, 422 |
| **API-051** | `GET` | `/api/cases/{study_id}/images/{image_id}` | Lấy metadata chi tiết của ảnh trong ca | `study_id, image_id, Authorization` | Không | 200, 422 |
| **API-060** | `PUT` | `/api/cases/{study_id}/intake-sides` | Cập nhật cấu hình phân bên buồng trứng tiếp nhận | `study_id, X-Case-Lease-Token, X-Case-Page-Instance-Id, Authorization` | `IntakeSidesRequest` | 200, 422 |
| **API-092** | `GET` | `/api/samples` | Danh sách ca mẫu nghiên cứu & kiểm nghiệm | `Authorization` | Không | 200, 422 |
| **API-093** | `GET` | `/api/samples/{sample_id}/image` | Lấy tệp ảnh của ca mẫu nghiên cứu | `sample_id, Authorization` | Không | 200, 422 |
| **API-110** | `GET` | `/api/workspace/cases` | Danh sách ca khám dành riêng cho Workstation | `search, status, date, limit, offset, Authorization` | Không | 200, 422 |
| **API-111** | `POST` | `/api/workspace/cases/search` | Tìm kiếm ca khám trên giao diện Workstation | `Authorization` | `CaseSearchRequest` | 200, 422 |
| **API-112** | `POST` | `/api/workspace/cases/{study_id}/assign` | Phân công ca khám trên Workstation | `study_id, Authorization` | `AssignCaseRequest` | 200, 422 |
| **API-113** | `POST` | `/api/workspace/cases/{study_id}/claim` | Nhận ca khám trên Workstation | `study_id, Authorization` | Không | 200, 422 |
| **API-117** | `DELETE` | `/api/workspace/cases/{study_id}/lease` | Hủy quyền thuê ca khám (Giải phóng khóa) | `study_id, Authorization` | `LeaseReleaseRequest` | 200, 422 |
| **API-118** | `POST` | `/api/workspace/cases/{study_id}/lease` | Acquire/renew lease qua atomic CAS; 15 phút là TTL target cần đối chiếu | `study_id, Authorization` | `LeaseAcquireRequest(tab_id,page_instance_id)` | 200 `LeaseResponse`, 401, 403, 404, 409 `[TARGET]` |
| **API-119** | `GET` | `/api/workspace/dashboard/summary` | Tóm tắt thống kê hàng đợi ca khám Workstation | `date, queue, Authorization` | Không | 200, 422 |

#### Bảng 3.10.2.3: Nhóm 3 - Tiếp nhận Ảnh & AI Suy luận U-Net++ (Image & Inference - 10 APIs)
| Mã API | Phương thức | Đường dẫn Endpoint | Tóm tắt Chức năng | Tham số & Tiêu đề | Request Body | Mã Phản hồi |
|:---|:---|:---|:---|:---|:---|:---|
| **API-075** | `POST` | `/api/images/{image_id}/calibrate` | Hiệu chuẩn theo trục X/Y và đúng ảnh/US Region | `image_id, us_region_id, calibration_x/y, expected_revision, X-Case-Lease-Token, X-Case-Page-Instance-Id, Authorization` | `CalibrationRequest [schema UNVERIFIED]`; server lưu provenance/version, không nhận một scalar spacing dùng cho mọi trục | 200, 409, 422 `[TARGET]` |
| **API-076** | `POST` | `/api/images/{image_id}/classify` | Legacy classification `RESEARCH/UNVALIDATED`; không phải phân loại mô bệnh học hoặc chẩn đoán malignancy | `image_id, Authorization` | `ClassifyRequest [schema UNVERIFIED]` | `[OPEN: reconcile/retire]` |
| **API-077** | `GET` | `/api/images/{image_id}/mask.png` | Xuất tệp mặt nạ phân đoạn nhị phân (PNG) | `image_id, kind, review_id, prediction_id, Authorization` | Không | 200, 422 |
| **API-078** | `POST` | `/api/images/{image_id}/measurements` | Tính toán số đo hình thái học trên mặt nạ gốc | `image_id, Authorization` | `MeasurementRequest` | 200, 422 |
| **API-079** | `GET` | `/api/images/{image_id}/source.png` | Xuất tệp ảnh gốc chuẩn hóa đã giải mã (PNG) | `image_id, Authorization` | Không | 200, 422 |
| **API-080** | `GET` | `/api/images/{image_id}/viewer-source` | Lấy dữ liệu nguồn hiển thị kèm bộ lọc nhiễu/caliper | `image_id, enable_caliper_removal, denoise_method, Authorization` | Không | 200, 422 |
| **API-081** | `POST` | `/api/intake/extract-metadata` | Trích xuất siêu dữ liệu DICOM/EXIF và kiểm tra chất lượng | `validate_quality, Authorization` | `ExtractMetadataRequest` | 200, 422 |
| **API-089** | `POST` | `/api/predict/{image_id}` | Kích hoạt AI phân đoạn theo cấu hình model được quản trị | `image_id, X-Case-Lease-Token, X-Case-Page-Instance-Id, Idempotency-Key, Authorization` | `InferenceRequest [schema UNVERIFIED]`; model version do server resolve qua allowlist; không nhận spacing tùy ý, filesystem path hoặc client-selected preprocessing | 200 hoặc 202, 409, 422, 503 `[TARGET]` |
| **API-095** | `POST` | `/api/upload` | Tải lên tệp ảnh siêu âm vào ca khám | `Idempotency-Key, X-Case-Lease-Token (khi thay ảnh), X-Case-Page-Instance-Id, Authorization` | `ImageUploadRequest (Multipart; schema UNVERIFIED)` | 201, 409, 413, 422 `[TARGET]` |
| **API-109** | `POST` | `/api/validate-image` | Kiểm tra kiểm định chất lượng tệp ảnh | `image_id, X-Case-Lease-Token, X-Case-Page-Instance-Id, Authorization` | Không | 200, 422 |

#### Bảng 3.10.2.4: Nhóm 4 - Rà soát Bác sĩ, Phân vùng & Báo cáo (Doctor Review & Reports - 12 APIs)
| Mã API | Phương thức | Đường dẫn Endpoint | Tóm tắt Chức năng | Tham số & Tiêu đề | Request Body | Mã Phản hồi |
|:---|:---|:---|:---|:---|:---|:---|
| **API-052** | `GET` | `/api/cases/{study_id}/images/{image_id}/region-assignments` | Lấy kết quả phân vùng tổn thương mới nhất | `study_id, image_id, Authorization` | Không | 200, 422 |
| **API-053** | `GET` | `/api/cases/{study_id}/images/{image_id}/regions/{region_id}/calipers` | Đọc dữ liệu thước đo Caliper của vùng tổn thương | `study_id, image_id, region_id, assignment_request_id, review_id, mask_sha256, limit, cursor, Authorization` | Không | 200, 422 |
| **API-054** | `POST` | `/api/cases/{study_id}/images/{image_id}/regions/{region_id}/calipers` | Ghi nhận hoặc chỉnh sửa thước đo Caliper vùng | `study_id, image_id, region_id, Authorization` | `RegionCaliperRequest` | 200, 422 |
| **API-055** | `GET` | `/api/cases/{study_id}/images/{image_id}/regions/{region_id}/cdss-assessments` | Đọc đánh giá lâm sàng CDSS gắn với vùng | `study_id, image_id, region_id, assignment_request_id, review_id, mask_sha256, limit, cursor, Authorization` | Không | 200, 422 |
| **API-056** | `POST` | `/api/cases/{study_id}/images/{image_id}/regions/{region_id}/cdss-assessments` | Lưu đánh giá CDSS (O-RADS/IOTA) cho từng vùng | `study_id, image_id, region_id, Authorization` | `RegionCdssAssessmentRequest` | 200, 422 |
| **API-057** | `POST` | `/api/cases/{study_id}/images/{image_id}/reviews/{review_id}/region-assignments` | Xác nhận phân bổ vùng tổn thương của lượt duyệt | `study_id, image_id, review_id, Authorization` | `ConfirmRegionAssignmentRequest` | 200, 422 |
| **API-058** | `GET` | `/api/cases/{study_id}/images/{image_id}/reviews/{review_id}/region-candidates` | Lấy danh sách vùng tổn thương ứng viên AI đề xuất | `study_id, image_id, review_id, Authorization` | Không | 200, 422 |
| **API-059** | `GET` | `/api/cases/{study_id}/images/{image_id}/reviews/{review_id}/region-proposals` | Lấy các đề xuất tinh chỉnh vùng tổn thương | `study_id, image_id, review_id, Authorization` | Không | 200, 422 |
| **API-061** | `POST` | `/api/cases/{study_id}/research-export` | Xuất gói dữ liệu phục vụ nghiên cứu khoa học | `study_id, Authorization` | `ResearchExportRequest` | 200, 422 |
| **API-067** | `POST` | `/api/generate-report` | Official report phải bị chặn server-side trong RUO; runtime `[UNVERIFIED]` | `Authorization` | Không | 501, 401, 403 `[TARGET]` |
| **API-090** | `POST` | `/api/review` | Tạo review HITL; kiểm tra lease, page, revision, action và idempotency | `Authorization, X-Case-Lease-Token, X-Case-Page-Instance-Id, Idempotency-Key` | `ReviewSubmitRequest [UNVERIFIED]` | 201, 409, 422 `[TARGET]` |
| **API-091** | `POST` | `/api/reviews/batch` | Tạo batch review atomically; một region lỗi thì rollback toàn batch | `Authorization, X-Case-Lease-Token, X-Case-Page-Instance-Id, Idempotency-Key` | `BatchReviewSubmitRequest [UNVERIFIED]` | 201, 409, 422 `[TARGET]` |

#### Bảng 3.10.2.5: Nhóm 5 - Các API correction trong bản nháp cần retire/reconcile (5 IDs)

Nhóm này không thuộc target workflow sau khi bỏ login role `TECHNICIAN`. Source hiện có route correction trong `backend/app/routers/corrections.py` (được quan sát bằng `rg` ngày 08/11/2026; runtime/auth behavior chưa kiểm chứng). Cần deprecate/migrate route và client phụ thuộc trước sign-off. Target là Doctor ghi `image_quality_requests` và upload ảnh bổ sung/thay trong cùng Study; không có actor assignment hoặc correction state.
| Mã API | Phương thức | Đường dẫn Endpoint | Tóm tắt Chức năng | Tham số & Tiêu đề | Request Body | Mã Phản hồi |
|:---|:---|:---|:---|:---|:---|:---|
| **API-049** | `POST` | `/api/cases/{study_id}/corrections` | Legacy route; deprecate, migrate to image-quality contract | `study_id, Authorization` | Legacy schema `[UNVERIFIED]` | `[OPEN]` |
| **API-050** | `PUT` | `/api/cases/{study_id}/corrections` | Legacy route; deprecate, migrate to image-quality contract | `study_id, Authorization` | Legacy schema `[UNVERIFIED]` | `[OPEN]` |
| **API-114** | `GET` | `/api/workspace/cases/{study_id}/correction-technicians` | Legacy route observed in router source; remove from target contract | `study_id, Authorization` | Legacy schema `[UNVERIFIED]` | `[OPEN]` |
| **API-115** | `POST` | `/api/workspace/cases/{study_id}/corrections` | Legacy route; deprecate, migrate to image-quality contract | `study_id, Authorization` | Legacy schema `[UNVERIFIED]` | `[OPEN]` |
| **API-116** | `PUT` | `/api/workspace/cases/{study_id}/corrections` | Legacy route; deprecate, migrate to image-quality contract | `study_id, Authorization` | Legacy schema `[UNVERIFIED]` | `[OPEN]` |

#### Bảng 3.10.2.6: Nhóm 6 - Giám sát Tương tác HITL (HITL Telemetry & Sessions - 4 APIs)
| Mã API | Phương thức | Đường dẫn Endpoint | Tóm tắt Chức năng | Tham số & Tiêu đề | Request Body | Mã Phản hồi |
|:---|:---|:---|:---|:---|:---|:---|
| **API-071** | `POST` | `/api/hitl/events` | Tiếp nhận nhật ký sự kiện giao diện (UI Events) | `Authorization` | `UIEventBatchRequest` | 200, 422 |
| **API-072** | `POST` | `/api/hitl/sessions` | Khởi tạo phiên đo đạc thao tác vi mô HITL | `X-Case-Lease-Token, X-Case-Page-Instance-Id, Authorization` | `HitlSessionCreateRequest` | 200, 422 |
| **API-073** | `GET` | `/api/hitl/sessions/{session_id}` | Lấy chi tiết thông tin và số liệu phiên HITL | `session_id, Authorization` | Không | 200, 422 |
| **API-074** | `POST` | `/api/hitl/sessions/{session_id}/events` | Ghi nhận chuỗi thao tác cọ vẽ/tẩy/zoom vào phiên HITL | `session_id, X-Case-Lease-Token, X-Case-Page-Instance-Id, Authorization` | `HitlEventBatchRequest` | 200, 422 |

#### Bảng 3.10.2.7: Nhóm 7 - Động cơ Lâm sàng CDSS v1 (RESTful Core Endpoints - 7 APIs)
| Mã API | Phương thức | Đường dẫn Endpoint | Tóm tắt Chức năng | Tham số & Tiêu đề | Request Body | Mã Phản hồi |
|:---|:---|:---|:---|:---|:---|:---|
| **API-096** | `POST` | `/api/v1/cases/confirm` | Xác nhận hoàn tất ca chẩn đoán theo chuẩn v1 | `Authorization` | `ConfirmCaseV1Request` | 200, 422 |
| **API-097** | `POST` | `/api/v1/cdss/evaluate` | Suy luận CDSS O-RADS/IOTA cho một tổn thương | `Authorization` | `CdssEvaluateRequest` | 200, 422 |
| **API-098** | `POST` | `/api/v1/cdss/evaluate-multi` | Đánh giá tổng hợp CDSS cho ca đa tổn thương | `Authorization` | `CdssEvaluateMultiRequest` | 200, 422 |
| **API-099** | `GET` | `/api/v1/clinical-templates` | Lấy danh mục mẫu mô tả lâm sàng có sẵn | `Authorization` | Không | 200, 422 |
| **API-100** | `POST` | `/api/v1/clinical-templates/apply` | Áp dụng mẫu mô tả vào kết luận chẩn đoán | `Authorization` | `ApplyTemplateRequest` | 200, 422 |
| **API-103** | `POST` | `/api/v1/segment` | Legacy segmentation contract cần reconcile với API-089 | `image_id, X-Case-Lease-Token, X-Case-Page-Instance-Id, Authorization` | `SegmentV1Request [schema UNVERIFIED]`; không nhận spacing tùy ý hoặc filesystem path | `[OPEN: reconcile/retire]` |
| **API-104** | `POST` | `/api/v1/segment/candidate` | Khởi tạo phân đoạn ứng viên cho bác sĩ chọn | `Authorization` | `CandidateSegmentRequest` | 200, 422 |

#### Bảng 3.10.2.8: Nhóm 8 - Quản lý Thư mục Bệnh nhân (Patient Directory - 5 APIs)
| Mã API | Phương thức | Đường dẫn Endpoint | Tóm tắt Chức năng | Tham số & Tiêu đề | Request Body | Mã Phản hồi |
|:---|:---|:---|:---|:---|:---|:---|
| **API-084** | `GET` | `/api/patient-directory` | Danh sách hồ sơ bệnh nhân trong danh bạ | `limit, offset, search, Authorization` | Không | 200, 422 |
| **API-085** | `POST` | `/api/patient-directory` | Thêm mới hồ sơ bệnh nhân vào danh bạ | `Authorization` | `PatientDirectoryCreate` | 201, 422 |
| **API-086** | `DELETE` | `/api/patient-directory/{patient_id}` | Hủy kích hoạt hồ sơ bệnh nhân; trả trạng thái mới, không hard-delete mặc định | `patient_id, expected_version, Authorization` | Không | 200, 404, 409 `[TARGET]` |
| **API-087** | `GET` | `/api/patient-directory/{patient_id}` | Lấy chi tiết hồ sơ bệnh nhân | `patient_id, Authorization` | Không | 200, 422 |
| **API-088** | `PUT` | `/api/patient-directory/{patient_id}` | Cập nhật thông tin bệnh nhân (Khóa lạc quan) | `patient_id, Authorization` | `PatientDirectoryUpdate` | 200, 422 |

#### Bảng 3.10.2.9: Nhóm 9 - Quản lý Đa cơ sở & Lượt khám (Visits & Multi-Facility - 10 APIs)
| Mã API | Phương thức | Đường dẫn Endpoint | Tóm tắt Chức năng | Tham số & Tiêu đề | Request Body | Mã Phản hồi |
|:---|:---|:---|:---|:---|:---|:---|
| **API-101** | `GET` | `/api/v1/facilities` | Danh sách cơ sở y tế / phòng khám | `Authorization` | Không | 200, 422 |
| **API-102** | `POST` | `/api/v1/facilities` | Thêm mới cơ sở y tế vào hệ thống | `Authorization` | `FacilityCreateRequest` | 201, 422 |
| **API-105** | `GET` | `/api/v1/visits` | Danh sách lượt khám bệnh nhân (Chuẩn v1) | `status, search, facility_id, page, page_size, Authorization` | Không | 200, 422 |
| **API-106** | `POST` | `/api/v1/visits` | Tạo lượt khám mới (Sinh mã VisitCode) | `Authorization` | `VisitCreateRequest` | 201, 422 |
| **API-107** | `GET` | `/api/v1/visits/{visit_code}` | Chi tiết lượt khám theo mã VisitCode | `visit_code, Authorization` | Không | 200, 422 |
| **API-108** | `POST` | `/api/v1/visits/{visit_code}/lock` | Khóa lượt khám sau khi chẩn đoán xong | `visit_code, Authorization` | Không | 200, 422 |
| **API-121** | `GET` | `/visits` | Danh sách lượt khám (Alias tương thích ngược) | `status, search, facility_id, page, page_size, Authorization` | Không | 200, 422 |
| **API-122** | `POST` | `/visits` | Tạo lượt khám (Alias tương thích ngược) | `Authorization` | `VisitCreateRequest` | 201, 422 |
| **API-123** | `GET` | `/visits/{visit_code}` | Chi tiết lượt khám (Alias tương thích ngược) | `visit_code, Authorization` | Không | 200, 422 |
| **API-124** | `POST` | `/visits/{visit_code}/lock` | Khóa lượt khám (Alias tương thích ngược) | `visit_code, Authorization` | Không | 200, 422 |

#### Bảng 3.10.2.10: Nhóm 10 - Quản trị Hệ thống, Mô hình & Phân tích (Admin Governance - 27 APIs)
| Mã API | Phương thức | Đường dẫn Endpoint | Tóm tắt Chức năng | Tham số & Tiêu đề | Request Body | Mã Phản hồi |
|:---|:---|:---|:---|:---|:---|:---|
| **API-003** | `GET` | `/api/admin/analytics/summary` | Tóm tắt chỉ số phân tích quản trị | `days, doctor_id, status, Authorization` | Không | 200, 422 |
| **API-004** | `GET` | `/api/admin/audit-events` | Tra cứu nhật ký kiểm toán hệ thống | `page, page_size, q, actor, action, from, to, limit, offset, Authorization` | Không | 200, 422 |
| **API-005** | `GET` | `/api/admin/audit-events/export` | Xuất nhật ký kiểm toán dạng CSV/JSON | `q, actor, action, from, to, limit, Authorization` | Không | 200, 422 |
| **API-006** | `GET` | `/api/admin/audit-logs` | Lấy danh sách log kiểm toán gần nhất | `limit, Authorization` | Không | 200, 422 |
| **API-007** | `POST` | `/api/admin/backups/create` | Kích hoạt sao lưu nhanh cơ sở dữ liệu | `Authorization` | Không | 200, 422 |
| **API-008** | `GET` | `/api/admin/backups/list` | Danh sách các bản sao lưu hiện có | `Authorization` | Không | 200, 422 |
| **API-009** | `GET` | `/api/admin/cases` | Danh sách ca khám toàn hệ thống cho quản trị | `q, search, status, date, page, page_size, limit, offset, Authorization` | Không | 200, 422 |
| **API-010** | `GET` | `/api/admin/departments` | Danh sách các khoa phòng bệnh viện | `Authorization` | Không | 200, 422 |
| **API-011** | `POST` | `/api/admin/departments` | Tạo mới khoa phòng | `Authorization` | `DepartmentCreate` | 201, 403, 409, 422 `[TARGET]` |
| **API-012** | `DELETE` | `/api/admin/departments/{dept_id}` | Soft-deactivate khoa phòng; giữ history và quan hệ tham chiếu | `dept_id, Authorization` | Không | 200, 403, 404, 409 `[TARGET]` |
| **API-013** | `PATCH` | `/api/admin/departments/{dept_id}` | Cập nhật thông tin khoa phòng | `dept_id, Authorization` | `DepartmentUpdate` | 200, 422 |
| **API-014** | `GET` | `/api/admin/doctor-stats` | Thống kê năng suất làm việc của bác sĩ | `Authorization` | Không | 200, 422 |
| **API-015** | `GET` | `/api/admin/export-dataset` | Catalog entry cần governance/de-identification allowlist trước export | `Authorization` | Không | `[OPEN: SERVER POLICY]` |
| **API-016** | `GET` | `/api/admin/export-ground-truth` | Doctor review đơn lẻ không đủ điều kiện gold export | `Authorization` | Không | `[OPEN: SERVER POLICY]` |
| **API-017** | `GET` | `/api/admin/metadata` | Lấy siêu dữ liệu cấu hình theo cơ sở | `facility_id, Authorization` | Không | 200, 422 |
| **API-018** | `GET` | `/api/admin/models` | Thông tin các phiên bản mô hình AI U-Net++ | `Authorization` | Không | 200, 422 |
| **API-019** | `POST` | `/api/admin/models/register` | Đăng ký model candidate ở trạng thái STAGED | `Authorization` | `ModelRegisterRequest` | 201, 403, 409, 422 `[TARGET]` |
| **API-020** | `DELETE` | `/api/admin/models/{model_id}` | Retire candidate không còn được tham chiếu; không xóa artifact audit đang dùng | `model_id, Authorization` | Không | 200, 403, 404, 409 `[TARGET]` |
| **API-021** | `GET` | `/api/admin/reports/cases` | Báo cáo chi tiết ca khám theo O-RADS/Tổn thương | `orads, lesion_type, doctor_id, days, status, limit, Authorization` | Không | 200, 422 |
| **API-022** | `GET` | `/api/admin/reports/cases/export-csv` | Xuất báo cáo ca khám dạng tệp CSV | `orads, lesion_type, doctor_id, days, status, Authorization` | Không | 200, 422 |
| **API-023** | `GET` | `/api/admin/reports/doctor-productivity/export-csv` | Xuất báo cáo năng suất bác sĩ ra CSV | `Authorization` | Không | 200, 422 |
| **API-024** | `GET` | `/api/admin/settings` | Lấy thiết lập cấu hình quản trị hệ thống | `facility_id, Authorization` | Không | 200, 422 |
| **API-025** | `PUT` | `/api/admin/settings` | Cập nhật tham số cấu hình quản trị | `Authorization` | `SettingsUpdateRequest` | 200, 422 |
| **API-026** | `POST` | `/api/admin/users` | ADMIN tạo hồ sơ DOCTOR theo email; không tạo admin thứ hai | `Authorization` | `AdminUserCreateRequest` | 201, 403, 409, 422 `[TARGET]` |
| **API-027** | `DELETE` | `/api/admin/users/{user_id}` | Deactivate tài khoản, thu hồi session; không hard-delete user history | `user_id, Authorization` | Không | 200, 403, 404, 409 `[TARGET]` |
| **API-028** | `PATCH` | `/api/admin/users/{user_id}` | Cập nhật vai trò / thông tin người dùng | `user_id, Authorization` | `AdminUserUpdateRequest` | 200, 422 |
| **API-029** | Retired | `/api/admin/users/{user_id}/reset-password` | Legacy path; không có chức năng đặt lại mật khẩu | - | - | Không áp dụng |

#### Bảng 3.10.2.11: Nhóm 11 - Đánh giá & Kiểm thử Mô hình (Evaluation - 4 APIs)
| Mã API | Phương thức | Đường dẫn Endpoint | Tóm tắt Chức năng | Tham số & Tiêu đề | Request Body | Mã Phản hồi |
|:---|:---|:---|:---|:---|:---|:---|
| **API-062** | `GET` | `/api/evaluation/metrics` | ADMIN-only metrics; không trả PHI hoặc mẫu test nhạy cảm | `Authorization` | Không | 200, 403, 404 `[TARGET]` |
| **API-063** | `GET` | `/api/evaluation/samples` | Danh sách mẫu kiểm nghiệm độc lập | `category, limit, offset, Authorization` | Không | 200, 422 |
| **API-064** | `GET` | `/api/evaluation/samples/{case_id}/download/{artifact_type}` | Tải tệp kiểm nghiệm (Ảnh gốc, Mask, JSON) | `case_id, artifact_type, Authorization` | Không | 200, 422 |
| **API-065** | `GET` | `/api/evaluation/samples/{case_id}/workstation-bundle` | Tải gói kiểm nghiệm đẩy thẳng vào Workstation | `case_id, Authorization` | Không | 200, 422 |

#### Bảng 3.10.2.12: Nhóm 12 - Thông báo & Góp ý (Notifications & Feedback - 3 APIs)
| Mã API | Phương thức | Đường dẫn Endpoint | Tóm tắt Chức năng | Tham số & Tiêu đề | Request Body | Mã Phản hồi |
|:---|:---|:---|:---|:---|:---|:---|
| **API-066** | `POST` | `/api/feedback` | Tiếp nhận phản hồi đánh giá chất lượng hệ thống | `Authorization` | `FeedbackCreateRequest` | 200, 422 |
| **API-082** | `GET` | `/api/notifications` | Lấy danh sách thông báo của người dùng hiện tại | `Authorization` | Không | 200, 422 |
| **API-083** | `POST` | `/api/notifications/read` | Đánh dấu các thông báo đã đọc | `Authorization` | `NotificationReadRequest` | 200, 422 |

#### Bảng 3.10.2.13: Nhóm 13 - Trạng thái & Đo lường Hệ thống (System Health & Metrics - 5 APIs)
| Mã API | Phương thức | Đường dẫn Endpoint | Tóm tắt Chức năng | Tham số | Request Body | Mã Phản hồi |
|:---|:---|:---|:---|:---|:---|:---|
| **API-041** | `GET` | `/api/capabilities` | Public allowlist tối thiểu; không trả model path/hash, hardware hoặc cấu hình nội bộ | Không | Không | 200 |
| **API-068** | `GET` | `/api/health` | Public health tối thiểu, không lộ thông tin triển khai | Không | Không | 200 |
| **API-069** | `GET` | `/api/health/live` | Liveness tối thiểu chỉ xác nhận process sống | Không | Không | 200 |
| **API-070** | `GET` | `/api/health/ready` | Readiness tối thiểu; không tiết lộ DB/model detail. Metrics chẩn đoán chỉ ADMIN | Không | Không | 200 |
| **API-094** | `GET` | `/api/stats` | ADMIN-only aggregate metrics theo facility; không trả PHI hoặc row-level case data | `Authorization` | Không | 200, 403, 404 `[TARGET]` |

#### Bảng 3.10.2.14: Nhóm 14 - Phân phối Giao diện Web (Web UI & Static - 3 APIs)
| Mã API | Phương thức | Đường dẫn Endpoint | Tóm tắt Chức năng | Tham số | Request Body | Mã Phản hồi |
|:---|:---|:---|:---|:---|:---|:---|
| **API-001** | `GET` | `/` | Trả về trang chủ giao diện lâm sàng chính (`index.html`) | Không | Không | 200 |
| **API-002** | `GET` | `/admin` | Trang quản trị; route/assets và mọi admin API cần backend ADMIN authorization | `Authorization` | Không | 200, 401, 403 `[TARGET]` |
| **API-120** | `GET` | `/slides` | Trang trình diễn; chỉ public nếu không chứa PHI, credential hoặc secrets | Không | Không | 200 |

---

### 3.10.3. Đặc tả Hợp đồng Trọng yếu (Detailed API Contracts)

#### 1. API-033: Google login callback (`POST /api/auth/google/callback`)
- **Trạng thái**: Route GIS callback hiện có trong backend; production OAuth client/origin/redirect/HTTPS configuration vẫn phải được thiết lập.
- **Mục đích**: Kiểm tra CSRF double-submit, xác minh Google ID token ở server, tìm hồ sơ đã provisioned/linked và mở phiên.
- **Request Headers**: `Content-Type: application/x-www-form-urlencoded`; cookie `g_csrf_token`.
- **Request Body**: `credential` và `g_csrf_token` do GIS gửi. Không lưu hoặc ghi credential vào log.
- **Response thành công**: `303 See Other` về ứng dụng cùng HttpOnly auth cookies theo cấu hình session hiện hành.
- **Mã lỗi phát sinh**:
  - Credential/CSRF/user không hợp lệ hoặc user chưa được provisioned: redirect về `/#login?auth_error=signin` với thông báo chung; không tiết lộ email có tài khoản hay không.
  - `429 Too Many Requests`: rate limit authentication; không log Google token.

`GET /api/auth/google/config` cung cấp `client_id` và callback URI cho GIS. OAuth client phải có JavaScript origin và redirect URI khớp chính xác môi trường. Chỉ user active đã liên kết Google `sub` mới mở được phiên; đăng nhập lần đầu bằng email được phép theo chính sách Google managed domain.

#### API-034/035: Logout và Refresh Session
`POST /api/auth/refresh` nhận refresh token chỉ từ HttpOnly cookie, không yêu cầu access-token Authorization; trả access token mới và xoay cookie/token family atomically. Reuse token đã xoay thu hồi token family. `POST /api/auth/logout` thu hồi phiên cookie hiện tại và xóa cookie; account deactivation hoặc reuse detection thu hồi phiên theo policy. Không có password reset/change flow; token/JTI raw không được lưu trong database.

#### 2. API-043: Tạo Ca Khám Mới (`POST /api/cases`)
- **Trạng thái hợp đồng**: Request/response target; schema và status hiện hành `[UNVERIFIED]`.
- **Mục đích**: Doctor khởi tạo Study/Visit trong facility từ auth context. Không nhận actor, role hoặc facility làm nguồn quyền từ client.
- **Request Headers**: `Authorization: Bearer <token>`, `Idempotency-Key: <uuidv4>`
- **Request Body**:
```json
{
  "patient_directory_id": null,
  "age_bucket": null,
  "clinical_indication": null,
  "ovary_side": "RIGHT",
  "ovary_status_by_side": {"LEFT": "UNKNOWN", "RIGHT": "ABNORMAL"},
  "study_date": "2026-11-07"
}
```
- `facility_id`, `doctor_id`, `role` và Study status được suy ra phía server, không nhận từ payload. Patient identifier có thể vắng mặt; không sinh ID giả.
- **Response target `201 Created`** (idempotent replay trả cùng resource identity theo policy):
```json
{
  "study_id": "std_a1b2c3d4-e5f6-7890",
  "visit_id": "vis-7b9a-4c21",
  "patient_directory_id": null,
  "facility_id": "fac-hn-01",
  "status": "PENDING",
  "created_at": "2026-11-07T10:15:30Z"
}
```

#### 3. API-089: Kích hoạt Phân đoạn Tổn thương U-Net++ (`POST /api/predict/{image_id}`)
- **Trạng thái hợp đồng**: Ví dụ target `[UNVERIFIED]`; client không chọn arbitrary model path hoặc ghi đè spacing tin cậy.
- **Mục đích**: Gửi ảnh siêu âm vào mô hình Deep Learning U-Net++ ResNet34 scSE để phân đoạn và đo đạc.
- **Request Headers**:
  - `Authorization: Bearer <token>`
  - `X-Case-Lease-Token: <lease_uuid>`
  - `X-Case-Page-Instance-Id: <page_uuid>`
  - `Idempotency-Key: <uuid>`
- **Input**:
  - `image_id`; model version do server resolve từ managed allowlist và được ghim vào prediction provenance. Spacing/US Region chỉ lấy từ metadata đã xác thực hoặc calibration Doctor có provenance.
  - Không nhận spacing/calibration override, filesystem path hoặc preprocessing option do client chọn. Processing options cần được quản trị và version hóa.
- **Response target `200 OK`**:
```json
{
  "prediction_id": "pred_77f8a9b0",
  "image_id": "img_55e6f7a8",
  "study_id": "std_a1b2c3d4-e5f6-7890",
  "model_version": "[server-derived version]",
  "model_sha256": "[server-derived registry hash]",
  "mask_rle": "[candidate mask RLE]",
  "mask_sha256": "[SHA-256 of candidate mask]",
  "segmentation_score": null,
  "calipers": {
    "d1_px": 311.4,
    "d2_px": 258.0,
    "d1_mm": null,
    "d2_mm": null,
    "calibration_status": "UNAVAILABLE"
  },
  "coordinate_space": "IMAGE_SOURCE_PIXELS",
  "processing_time_ms": null
}
```
Mask output chỉ là candidate do model tạo; mask rỗng không tự đặt `NO_LESION`, và prediction không xác nhận lâm sàng.
- **Response timing**: `200` là target khi suy luận đồng bộ; `202 + job_id` chỉ dùng nếu API được chốt xử lý bất đồng bộ. Chọn một contract sau khi reconcile OpenAPI `[OPEN]`.
- **Mã lỗi phát sinh**:
  - `409 Conflict`: Khóa thuê ca hết hạn hoặc không khớp `X-Case-Lease-Token`.
  - `503 Service Unavailable`: Queue full/timeout theo policy được duyệt; exact wait limit và `Retry-After` `[UNVERIFIED]`.

#### 4. API-090: Lưu Kết quả Rà soát Bác sĩ (`POST /api/review`)
- **Trạng thái hợp đồng**: Target `[UNVERIFIED]`; lease, revision, payload and response need OpenAPI/source reconciliation.
- **Mục đích**: Lưu mask/source coordinates và explicit Doctor review outcome. Nếu assessment/report nhắc D1/D2 theo mm, chỉ dùng measurement event cùng image/frame/region và calibration hash hợp lệ theo §3.16.5; nếu không, ghi px/`unknown`. CDSS assessment được versioned riêng và invalidated khi nguồn đổi.
- **Request Headers**: `Authorization: Bearer <token>`, `X-Case-Lease-Token: <token>`, `X-Case-Page-Instance-Id: <uuid>`, `Idempotency-Key: <uuid>`
- **Request Body**:
```json
{
  "study_id": "std_a1b2c3d4-e5f6-7890",
  "image_id": "img_55e6f7a8",
  "prediction_id": "pred_77f8a9b0",
  "expected_review_revision": 1,
  "doctor_action": "MODIFIED",
  "review_outcome": "LESION_PRESENT",
  "clinician_confirmed": true,
  "coordinate_space": "IMAGE_SOURCE_PIXELS",
  "mask_rle_source_coordinates": "1205 18 1248 26 ...",
  "mask_sha256": "8a7c6b5d4e...",
  "doctor_calipers": {
    "d1_mm": null,
    "d2_mm": null,
    "caliper_event_ids": []
  },
  "cdss_evaluation": {
    "rule_set": "ORADS_US",
    "rule_version": "[approved version]",
    "input_snapshot": {},
    "clinician_confirmed": true
  },
  "notes": "Mô tả hình thái đã được bác sĩ xác nhận."
}
```
- **Response target `201 Created`**:
```json
{
  "review_id": "rev_33c4d5e6",
  "study_id": "std_a1b2c3d4-e5f6-7890",
  "review_revision": 2,
  "review_outcome": "LESION_PRESENT",
  "study_status": "REVIEWED",
  "research_candidate_status": null,
  "saved_at": "2026-11-07T10:24:12Z"
}
```

#### 5. API-097: Động cơ Đánh giá CDSS O-RADS / IOTA (`POST /api/v1/cdss/evaluate`)
- **Trạng thái hợp đồng**: Target `[UNVERIFIED]`; rule table cần source/version/clinical approval. Nếu rule phụ thuộc mm, bắt buộc caliper event và calibration hợp lệ cùng image/frame/region theo §3.16.5; thiếu/mismatch trả `INCOMPLETE/UNDETERMINED` không category. ADNEX vẫn `[OPEN: CLINICAL APPROVAL]` và phải disabled.
- **Mục đích**: Đánh giá descriptor đã được Doctor xác nhận bằng rule version cụ thể; không trả hướng điều trị hoặc chẩn đoán mô bệnh học.
- **Request Body**:
```json
{
  "rule_set": "ORADS_US",
  "rule_version": "[approved version]",
  "region_id": "reg-01",
  "review_revision": 1,
  "source_caliper_event_id": null,
  "descriptors": {
    "lesion_type": null,
    "solid_morphology": null,
    "acoustic_shadowing": null,
    "color_score": null,
    "menopausal_status": null
  }
}
```
- **Response target `200 OK`** khi descriptor đủ; ví dụ thiếu input không suy đoán category:
```json
{
  "status": "INCOMPLETE",
  "rule_set": "ORADS_US",
  "rule_version": "[approved version]",
  "category": null,
  "reason_codes": ["REQUIRED_DESCRIPTOR_MISSING"],
  "clinical_recommendation": null
}
```

---

## 3.11. Đặc tả Thông báo và Tác vụ Nền (Notification & Background Jobs)

### 3.11.1. Danh mục Sự kiện Thông báo (Notification Event Catalog)
Event catalog dưới đây là target `[UNVERIFIED]`. Recipient chỉ là `DOCTOR`/`ADMIN` theo policy và facility scope. Message không chứa tên, patient ID, clinical notes hoặc burned-in metadata; chỉ dùng mã Study nội bộ tối thiểu.

| Mã Sự kiện | Tên Sự kiện Nghiệp vụ | Tác nhân Kích hoạt | Đối tượng Nhận | Nội dung Mẫu Hiển thị | Tiêu chí Khử trùng lặp (`dedup_key`) |
|:---|:---|:---|:---|:---|:---|
| **EVT-NOTIF-01** | `NEW_STUDY_INTAKE` | Doctor tạo Study | Doctor được phân công / hàng đợi cùng facility | *"Study [study_id] đang chờ xử lý."* | `(recipient_id, event_id, study_id)` |
| **EVT-NOTIF-02** | `CASE_ASSIGNED` | Doctor/Admin theo policy | Doctor được phân công | *"Bạn được phân công Study [study_id]."* | `(recipient_id, assignment_id)` |
| **EVT-NOTIF-03** | `IMAGE_NEEDS_REUPLOAD` | Doctor | Doctor phụ trách Study | *"Ảnh trong Study [study_id] cần được thay hoặc bổ sung."* | `(recipient_id, quality_request_id, revision)` |
| **EVT-NOTIF-04** | `IMAGE_REPLACED` | Doctor upload ảnh | Doctor tạo quality request | *"Ảnh bổ sung cho Study [study_id] đã sẵn sàng rà soát."* | `(recipient_id, image_id, revision)` |
| **EVT-NOTIF-05** | `LEASE_EXPIRING_WARNING`| Hệ thống | Doctor đang mở Workstation | *"Lease của Study sắp hết hạn. Hãy lưu draft hoặc gia hạn nếu được phép."* | `(recipient_id, study_id, lease_generation)` |

### 3.11.2. Cơ chế Phân phối & Vòng đời Thông báo
1. **Kênh truyền dẫn (Delivery Channels)**:
   - *In-App Bell Icon*: Biểu tượng chuông thông báo trên thanh điều hướng góc phải, hiển thị huy hiệu (Badge) số lượng thông báo chưa đọc (`unread_count`).
   - *Polling target*: Chu kỳ polling và refresh sau mutation phải được đo/đối chiếu. Không gọi luồng này là realtime nếu chưa có push channel và bằng chứng độ trễ.
2. **Khử trùng lặp & Dọn dẹp**:
   - `event_type` dùng cùng enum trong DB/job/API/UI. Dedup theo `(recipient_id, dedup_key)`; duplicate tăng `repeat_count`/`last_seen_at`, không sửa `created_at`. Retry, acknowledgement và dedup TTL cần được đối chiếu.
   - Polling 30 giây là target cần benchmark; không gọi là realtime. API read phải idempotent và cập nhật `is_read/read_at`.

### 3.11.3. Đặc tả Các Tác vụ Chạy Nền (Background Jobs)

```mermaid
flowchart TD
    subgraph "Hệ thống Tác vụ Nền (Background Job Runners)"
        J1["JOB-001: Durable file deletion/reconciliation
(retention and legal hold checked)"]
        J2["JOB-002: Expired lease cleanup
(CAS still enforced on every write)"]
        J3["JOB-003: Approved research export
(QC, consent, PHI and provenance checks)"]
        J4["JOB-004: Coordinated backup and restore
(DB, images, models, config, protected keys)"]
    end

    J1 -->|"Delete only after policy and reference checks"| DISK[("Managed Storage Root")]
    J2 -->|"Giải phóng quyền truy cập"| DB_LEASE[("Bảng case_leases")]
    J3 -->|"Create signed research package and manifest"| DIR_AL[("Approved Research Export")]
    J4 -->|"Create access-controlled recovery bundle"| DIR_BAK[("Protected Backup Store")]
```

#### Bảng 3.11.3.1: Danh mục Tác vụ Nền Hệ thống
Các tên/chu kỳ dưới đây là target `[UNVERIFIED]`, cần kiểm tra scheduler/process lifecycle, lỗi khởi động lại và các artifact lưu trữ trước sign-off.
| Mã Job | Tên Tác vụ Nền | Chu kỳ / Tần suất | Mục đích Nghiệp vụ & Kỹ thuật | Cơ chế Xử lý Lỗi & Retry |
|:---|:---|:---|:---|:---|
| **JOB-001** | `ORPHAN_FILE_CLEANER` | Chu kỳ `[OPEN]`; chạy startup reconciliation | Chỉ xóa file có tombstone/manifest hợp lệ, qua retention/legal hold, không còn DB reference và canonical path thuộc storage root. Từ chối `..`, symlink/junction/reparse-point escape; không xóa path do client cung cấp. | Durable retry/backoff, `retry_count/status/next_attempt_at`; quarantine sau ngưỡng và audit mã lỗi đã scrub. |
| **JOB-002** | `EXPIRED_LEASE_GC` | Chu kỳ `[TARGET][UNVERIFIED]` | Hết hạn do server tính; ghi thao tác phải vẫn kiểm tra TTL/CAS trong transaction, không phụ thuộc GC để chặn stale writer. | Retry khi DB bận; bảo toàn drafts chưa commit; không cấp hai lease hợp lệ. |
| **JOB-003** | `RESEARCH_EXPORT` | Theo policy được duyệt; không tự chạy theo lịch cho mọi review | Chỉ export candidate `APPROVED` sau consent/legal basis, PHI/de-identification checks, image-level split manifest, hash dedup và provenance; không coi review đơn lẻ là gold. | Atomic package + manifest/hash; failure không đánh dấu exported; log/export access có audit. |
| **JOB-004** | `BACKUP_AND_RESTORE` | RPO/RTO `[OPEN]`; schedule `[UNVERIFIED]` | Backup coordinated database, images, model artifacts/registry, configuration and protected secrets/keys required for restore. Document official export/report gate state. | Encrypted access-controlled backup; restore drill verifies file/model/hash and HMAC key availability. RPO/RTO chỉ công bố sau khi có log restore. |

---

## 3.12. An toàn Bảo mật, Quyền riêng tư và Kiểm toán (Security, Privacy & Audit; controls `[UNVERIFIED]`)

### 3.12.1. Kiến trúc Xác thực & Phân quyền (Authentication & RBAC)
1. **Google identity**: GIS ID token được xác minh tại backend theo chữ ký, issuer, audience và expiry; yêu cầu email đã xác minh. Dùng Google `sub` làm định danh ổn định. Credential, ID token và raw subject không được ghi log; user phải active và đã được provisioned/linked.
2. **Session**: Google callback mở phiên bằng cookie auth hiện có; refresh token chỉ qua HttpOnly cookie, session rotation/reuse detection theo implementation. Logout và deactivation thu hồi phiên theo policy. Không có password login, password change/reset hoặc account recovery trong ứng dụng.
3. **RBAC**: Chỉ `DOCTOR` và `ADMIN` là role đăng nhập. `is_global_admin` là capability server-side; không nhận role/facility/capability từ body/query. `dungxoan31@gmail.com` có grants `ADMIN` + `DOCTOR`, global scope và không gắn facility; Doctor khác theo facility được cấp. Mọi endpoint kiểm tra role, facility, quan hệ parent-child và ownership. Trang `/admin`, admin APIs và clinical APIs đều enforcement server-side.
4. **Rate limit**: Target là 5 lần thất bại trong 15 phút, khóa 15 phút, trả `429` + `Retry-After`; counter atomic theo account/IP, response không tiết lộ username tồn tại. Cấu hình thực tế `[UNVERIFIED]`.

---

### 3.12.2. Bảo vệ Quyền riêng tư Y tế (Data Minimization & De-identification; risk còn mở)
1. **Patient identifier**: Mã nguồn là tùy chọn; không yêu cầu hoặc tự tạo Patient ID giả. Chỉ pseudonymize bằng HMAC khi có mã nguồn hợp lệ, mục đích được duyệt, secret/key lifecycle và facility scope rõ. HMAC là pseudonymization, không phải encryption/de-identification toàn bộ; không bảo đảm rủi ro nhận dạng bằng không.
2. **Ảnh và metadata**: DICOM tags, multiframe/US Region, PNG/JPEG EXIF/text/burned-in annotations cần được kiểm tra theo từng format. PHI chưa được xử lý thì từ chối research export hoặc cách ly ảnh; không mặc định tên file UUID đã loại PHI trong pixel/payload.
3. **PHI governance**: Danh bạ có tên/năm sinh là clinical PHI cần access control, purpose, retention, consent/legal basis, audit và deletion/legal-hold policy được duyệt. HIPAA/GDPR compliance không được khẳng định; quy định áp dụng tại Việt Nam cần Security/Legal review.
4. **Tenant isolation**: Dữ liệu lâm sàng thật phải gắn facility và mọi query/create/update/export kiểm tra cùng facility ở server. Unique/dedup/idempotency key phải có scope phù hợp để tránh cross-facility enumeration. Không khẳng định cô lập đã hoạt động nếu chưa có kiểm thử âm tính.
5. **Storage/export**: File storage root, temp staging, backup và exports cần ACL; tên file ngẫu nhiên giảm lộ metadata nhưng không xóa PHI từ nội dung. Export allowlist, metadata scrub, de-identification QC, manifest/hash và audit là điều kiện trước khi mở research export.

---

### 3.12.3. Phòng thủ Tầng Mạng & Ứng dụng (Application & Network Hardening)
1. **Security headers**: CSP, `X-Content-Type-Options`, `X-Frame-Options`/`frame-ancestors` và `Referrer-Policy` là target cần kiểm tra ở mọi route/error/static response. Chưa có bằng chứng middleware gắn headers trên mọi phản hồi.
   - `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self';`
   - Không cho phép `unsafe-inline` trong `script-src`; inline script bắt buộc phải dùng nonce/hash có kiểm soát. CSP và nonce/hash cần kiểm tra ở page, API error, admin và static response.
   - `X-Content-Type-Options: nosniff`: Giảm một nhóm rủi ro MIME-sniffing; không tự triệt tiêu mọi nguy cơ từ upload.
   - `X-Frame-Options: DENY`: Chống tấn công Clickjacking bằng cách cấm nhúng ứng dụng vào thẻ `<iframe>` của website khác.
   - `Referrer-Policy: strict-origin-when-cross-origin`: Bảo vệ thông tin URL và token khi điều hướng.
2. **Rate limiting**: Dùng keyed subject digest, account/IP scopes, atomic increment, lock expiry và `Retry-After`. Ngưỡng/cửa sổ là policy target `[OPEN]`; không ghi raw credential/IP không cần thiết.
3. **Input/output safety**: Dùng parameter binding cho query; validate schema/length/bounds; encode output theo context và sanitize nơi cần. Không tuyên bố mọi truy vấn dùng ORM hoặc mọi input được làm sạch nếu chưa rà code; lưu raw clinical text chỉ khi có policy.

---

### 3.12.4. Kiểm toán Toàn vẹn (Audit Trail Integrity)
1. **Audit integrity**: Append-only ở tầng ứng dụng là target, không đồng nghĩa WORM. Tamper-evidence, write authorization độc lập, retention, backup/restore, key management và legal adequacy cần threat model/evidence riêng.
2. **Danh mục Hành động Kiểm toán Mục tiêu**:

| Mã Hành động | Danh mục | Ý nghĩa Nghiệp vụ & Kỹ thuật | Mức độ Nghiêm trọng |
|:---|:---|:---|:---|
| `GOOGLE_LOGIN_SUCCESS` | Xác thực | Người dùng đăng nhập Google thành công | Thông tin (INFO) |
| `GOOGLE_LOGIN_FAILED` | Xác thực | Google credential không hợp lệ hoặc tài khoản chưa được phép đăng nhập | Cảnh báo (WARNING) |
| `AUTH_LOGOUT` | Xác thực | Người dùng đăng xuất chủ động | Thông tin (INFO) |
| `AUTH_PASSWORD_CHANGE` | Quản trị tài khoản | Retired; không phát sinh trong Google-only flow | Không áp dụng |
| `CASE_CREATE` | Nghiệp vụ Ca khám | Khởi tạo hồ sơ ca siêu âm mới | Thông tin (INFO) |
| `CASE_DELETE` | Nghiệp vụ Ca khám | Xóa ca khám khỏi hệ thống | Nguy cấp (CRITICAL) |
| `CASE_ASSIGN` | Điều phối | Phân công ca khám cho bác sĩ chẩn đoán | Thông tin (INFO) |
| `CASE_CLAIM` | Điều phối | Bác sĩ tự nhận ca khám từ hàng đợi | Thông tin (INFO) |
| `CASE_LEASE_ACQUIRE` | Điều phối | Bác sĩ nhận khóa độc quyền ca khám (15 phút) | Thông tin (INFO) |
| `IMAGE_UPLOAD` | Xử lý Ảnh | Tải tệp ảnh siêu âm mới lên hệ thống | Thông tin (INFO) |
| `AI_INFERENCE_TRIGGER`| Trí tuệ Nhân tạo | Kích hoạt mô hình U-Net++ phân đoạn tổn thương | Thông tin (INFO) |
| `CALIPER_MODIFY` | Đo đạc Lâm sàng | Bác sĩ hiệu chỉnh hoặc tạo mới thước đo Caliper D1/D2 | Quan trọng (NOTICE) |
| `CDSS_ASSESSMENT_SAVE`| Hỗ trợ Ra quyết định| Lưu đánh giá O-RADS v2022 / IOTA cho vùng | Quan trọng (NOTICE) |
| `REVIEW_SUBMISSION` | Rà soát Chuyên gia | Bác sĩ hoàn tất và lưu kết quả rà soát ca khám | Quan trọng (NOTICE) |
| `IMAGE_QUALITY_REQUEST` | Chất lượng Ảnh | Doctor đánh dấu ảnh cần bổ sung/thay trong cùng Study | Quan trọng (NOTICE) |
| `REPORT_GEN_BLOCKED` | Tuân thủ Pháp lý | Hệ thống chặn yêu cầu xuất kết quả chính thức (501) | Cảnh báo (WARNING) |
| `DATASET_EXPORT` | Nghiên cứu & Quản trị | ADMIN xuất gói nghiên cứu đã qua allowlist, governance, de-identification và QC | Nguy cấp (CRITICAL) |
| `SYSTEM_SETTINGS_EDIT`| Cấu hình Hệ thống | Quản trị viên thay đổi tham số vận hành | Nguy cấp (CRITICAL) |

---

## 3.13. Yêu cầu Phi chức năng (Non-Functional Requirements - NFR)

Tài liệu liệt kê 20 target NFR (`NFR-001` đến `NFR-020`), chưa có baseline hoặc kết quả đo kèm theo. Mọi số liệu dưới đây `[TARGET][UNVERIFIED]`; không được hiểu là SLA/khả năng hiện tại. Benchmark phải cố định dataset, phần cứng, version, concurrency, percentile và lưu artifact tái lập.

### Bảng 3.13.1: Danh mục Yêu cầu Phi chức năng Hệ thống
| Mã NFR | Nhóm Chỉ tiêu | Tên Yêu cầu | Ngưỡng Mục tiêu (chưa xác minh) | Bằng chứng cần có |
|:---|:---|:---|:---|:---|
| **NFR-001** | Hiệu năng | Inference GPU | Target p95 ≤ 500 ms cho ảnh 512×512 trên GPU/reference build được chốt. | 5 cold runs, 50 warm runs; báo cáo p50/p95 riêng cho decode, preprocess, model, postprocess/response; artifact/hardware/dataset `[OPEN]`. |
| **NFR-002** | Hiệu năng | Inference CPU | Target p95 ≤ 1500 ms cho ảnh 512×512 trên CPU/reference build được chốt. | 5 cold runs, 50 warm runs; báo cáo p50/p95 theo stage và ghi hardware/model/version/dataset `[OPEN]`. |
| **NFR-003** | Hiệu năng | Tải và hiển thị ảnh | Target p95 ≤ 200 ms trong điều kiện mạng/cache/workload đã định nghĩa. | Đo riêng network, decode và canvas render; log `[OPEN]`. |
| **NFR-004** | Hiệu năng | Canvas | 60 FPS là target trên thiết bị tham chiếu; không cam kết trên mọi độ phân giải/DPI. | Profile brush/eraser/zoom/pan, mất pointer, undo và monitor DPI `[OPEN]`. |
| **NFR-005** | Hiệu năng | API non-AI | Target p95 ≤ 100 ms cho routes/query được chọn và data volume xác định. | Per-route load test với concurrency và dataset size; results `[OPEN]`. |
| **NFR-006** | Throughput | Admission inference | Target một job running và hai waiting; quá tải phải trả 503/Retry-After hoặc policy được duyệt. | Queue lifecycle test: retry/cancel/timeout/OOM, không nhân đôi prediction `[OPEN]`. |
| **NFR-007** | Throughput | DB concurrency | Concurrency envelope `[OPEN]`; SQLite WAL vẫn chỉ cho một writer tại một thời điểm và timeout không bảo đảm không có database lock. | Test lease/review/upload đồng thời, restart và contention; logs `[OPEN]`. |
| **NFR-008** | Throughput | Upload size | Target 25 MiB/file nếu `26,214,400` byte config được xác nhận; batch count `[OPEN]`. | So khớp app/server cap; test boundary, corrupt file, DICOM/multiframe `[OPEN]`. |
| **NFR-009** | Reliability | Phục hồi | Chưa đặt uptime SLA cho local workstation; RPO/RTO và restart objective `[OPEN]`. | Restore drill, crash recovery, file/DB reconciliation evidence `[OPEN]`. |
| **NFR-010** | Reliability | Graceful degradation | Khi AI lỗi, mục tiêu là manual HITL; CDSS chỉ chạy nếu các input độc lập cần thiết hợp lệ/đủ. | Test GPU OOM/timeout/cancel và manual path; không gán output AI khi lỗi `[OPEN]`. |
| **NFR-011** | Integrity | Atomic writes | Mỗi logical mutation phải nhất quán; DB + filesystem cần staging, finalize và reconciliation. | Fault-injection quanh write/rename/commit/restart `[OPEN]`. |
| **NFR-012** | Integrity | Hash/provenance | SHA-256 giúp phát hiện thay đổi byte; không chứng minh nguồn gốc, de-identification hoặc clinical correctness. | Hash ảnh/mask/model; verify trước dùng/export và giữ provenance `[OPEN]`. |
| **NFR-013** | Security | Vulnerability handling | Không phát hành khi còn unresolved Critical/High theo threat review; trạng thái hiện tại `[UNVERIFIED]`. | Security review, dependency scan, authz negative tests và evidence `[OPEN]`. |
| **NFR-014** | Privacy | Identifier and PHI | Patient ID tùy chọn; HMAC chỉ cho source ID hợp lệ/được phép. Không tuyên bố zero PHI từ pseudonym. | Kiểm tra DB, DICOM/EXIF/burned-in pixels và export allowlist `[OPEN]`. |
| **NFR-015** | RUO | Notice and report gate | RUO notice ở màn hình nghiệp vụ; official report endpoint target server-side 501. | UI/API bypass checks và evidence `[OPEN]`. |
| **NFR-016** | Usability | Contrast | Target contrast ≥ 7:1 cho nội dung được xác định; cần kiểm tra canvas/overlay và màu cảnh báo riêng. | Kiểm tra text, label/annotation trên ảnh, overlay, warning và focus ring ở mọi theme/state `[OPEN]`. |
| **NFR-017** | Usability | Keyboard | Target shortcuts B/E, `Ctrl+Z`/`Ctrl+Y`; Enter không submit; `Ctrl+Enter` chỉ mở xác nhận review. | Keyboard-only flow, focus ring, text fields, undo/redo and accessibility `[OPEN]`. |
| **NFR-018** | Compatibility | Browser/display/DPI | Target Chrome/Edge; test matrix gồm 1366×768, FHD, 4K; OS DPI 100/125/150/200%; text zoom 200% và multi-monitor. | Windows regression, touch/stylus, canvas coordinate/ROI/contrast checks; không gọi tối ưu nếu chưa có log `[OPEN]`. |
| **NFR-019** | Maintainability | Module boundaries | Target tách API, model core, CDSS và canvas theo dependency rules; hiện trạng `[UNVERIFIED]`. | Architecture/code review and dependency map `[OPEN]`. |
| **NFR-020** | Portability | Database migration | PostgreSQL migration không được coi là đổi `DATABASE_URL` đơn thuần; dialect, locking, constraints, migrations and backup cần xử lý. | Migration rehearsal and integration/contract evidence `[OPEN]`. |

---

## 3.14. Quản lý Lỗi và Xử lý Ngoại lệ (Error Handling)

### 3.14.1. Chuẩn Định dạng Phản hồi Lỗi (Uniform Error Schema)
JSON `detail` dưới đây là project error format target `[UNVERIFIED]`; không gọi là RFC 7807 trừ khi triển khai đủ `type`, `title`, `status` và `application/problem+json`. Cần reconcile với exception handlers/OpenAPI. Response phải tránh PHI, usernames và thông tin có thể dò tenant/lease owner; resource ngoài facility dùng cùng `404` như resource không tồn tại:
```json
{
  "detail": {
    "code": "ERR_CASE_LEASE_CONFLICT",
    "message": "Study đang có phiên chỉnh sửa khác hoặc dữ liệu đã thay đổi.",
    "field": "lease_token",
    "request_id": "req_88f9a0b1-2c3d-4e5f",
    "timestamp": "2026-11-07T10:30:15Z",
    "remediation": "Giữ bản nháp và tải lại trạng thái mới nhất trước khi tiếp tục."
  }
}
```

---

### 3.14.2. Danh mục Mã lỗi Hệ thống và Nghiệp vụ (Master Error Catalog)

#### Bảng 3.14.2.1: Danh mục Mã lỗi Chuẩn hóa `ERR-001` đến `ERR-020`
| Mã Lỗi | HTTP Code | Business Error Code | Ý nghĩa Kỹ thuật | Thông báo Hiển thị cho Người dùng | Hành động Khôi phục Khuyến nghị |
|:---|:---|:---|:---|:---|:---|
| **ERR-001** | `400` | `ERR_IMAGE_CORRUPTED` | Tệp tải lên không phải ảnh hợp lệ hoặc bị lỗi giải mã header (PIL/libpng error). | *"Tệp ảnh tải lên bị hỏng hoặc định dạng không hỗ trợ. Vui lòng kiểm tra lại tệp nguồn."* | Kiểm tra tệp gốc trên máy siêu âm, xuất lại định dạng PNG hoặc JPEG chuẩn. |
| **ERR-002** | `409` | `ERR_DUPLICATE_IMAGE_HASH` | Ảnh có mã băm SHA-256 đã tồn tại trong cùng Study. | *"Ảnh này đã được tải lên trước đó trong ca khám. Hệ thống từ chối nạp trùng lặp."* | Kiểm tra danh sách ảnh thumbnail; không tạo image record thứ hai. |
| **ERR-003** | `401` | `ERR_AUTH_MISSING_TOKEN` | Yêu cầu không chứa Header `Authorization: Bearer <token>`. | *"Phiên làm việc đã hết hạn hoặc chưa đăng nhập. Vui lòng đăng nhập lại để tiếp tục."* | Chuyển hướng người dùng về màn hình đăng nhập (`/login`). |
| **ERR-004** | `401` | `ERR_AUTH_INVALID_TOKEN` | Token bị sai chữ ký, hết hạn (expired) hoặc đã bị thu hồi qua `token_version`. | *"Mã xác thực không hợp lệ. Vui lòng đăng nhập lại."* | Xóa token trong bộ nhớ trình duyệt, điều hướng về đăng nhập. |
| **ERR-005** | `401/303` | `ERR_AUTH_GOOGLE_SIGNIN_FAILED` | Google credential/CSRF không hợp lệ hoặc tài khoản chưa được cấp/liên kết; không phân biệt nguyên nhân với client. | *"Không thể đăng nhập bằng Google. Vui lòng thử lại hoặc liên hệ quản trị viên."* | Thử đăng nhập Google lại; liên hệ admin để kiểm tra hồ sơ được cấp trước. Không có khôi phục mật khẩu trong ứng dụng. |
| **ERR-006** | `403` | `ERR_AUTH_INSUFFICIENT_ROLE` | Vai trò người dùng không có thẩm quyền truy cập tài nguyên yêu cầu. | *"Bạn không có quyền thực hiện chức năng này. Vui lòng liên hệ Quản trị viên."* | Kiểm tra phân quyền tài khoản tại màn hình Quản trị. |
| **ERR-007** | `404` | `ERR_RESOURCE_NOT_FOUND` | Dùng cùng response khi resource không tồn tại hoặc nằm ngoài tenant scope để giảm enumeration. | *"Không tìm thấy tài nguyên yêu cầu."* | Kiểm tra quyền/cơ sở qua kênh quản trị được duyệt. |
| **ERR-008** | `404` | `ERR_CASE_NOT_FOUND` | Không tìm thấy mã ca khám `study_id` trong cơ sở dữ liệu. | *"Không tìm thấy thông tin ca khám yêu cầu hoặc ca khám đã bị xóa."* | Quay lại danh sách ca khám và tải lại trang. |
| **ERR-009** | `404` | `ERR_IMAGE_NOT_FOUND` | Không tìm thấy mã ảnh `image_id` thuộc ca khám tương ứng. | *"Không tìm thấy tệp ảnh siêu âm yêu cầu trong hệ thống."* | Kiểm tra lại danh mục ảnh trong ca khám. |
| **ERR-010** | `409` | `ERR_CASE_LEASE_CONFLICT` | Lease/token/generation không còn hợp lệ hoặc revision conflict. | *"Study đang có phiên chỉnh sửa khác hoặc dữ liệu đã thay đổi."* | Giữ draft; tải lại state và acquire lease hợp lệ. Không tiết lộ owner hoặc TTL cụ thể. |
| **ERR-011** | `409` | `ERR_VISIT_CONFLICT` | Idempotency payload mismatch, visit scope conflict hoặc visit number capacity exhausted. | *"Không thể tạo Visit theo policy hiện hành."* | Trả cùng resource khi replay hợp lệ; khác payload/cạn số thì không retry mù. |
| **ERR-012** | `413` | `ERR_FILE_TOO_LARGE` | Tệp vượt giới hạn cấu hình; target tạm thời 25 MiB đang chờ đối chiếu end-to-end. | *"Tệp ảnh vượt giới hạn được cấu hình."* | Kiểm tra giới hạn hiển thị và chọn tệp phù hợp. |
| **ERR-013** | `422` | `ERR_VALIDATION_SCHEMA` | Trường dữ liệu gửi lên không thỏa mãn quy tắc kiểm tra kiểu của Pydantic. | *"Dữ liệu nhập vào không hợp lệ. Vui lòng kiểm tra lại các trường báo đỏ."* | Đánh dấu viền đỏ các trường nhập lỗi trên form giao diện. |
| **ERR-014** | `429` | `ERR_RATE_LIMIT_EXCEEDED` | Target: 5 lần thất bại trong 15 phút, khóa 15 phút; config thực tế `[UNVERIFIED]`. | *"Bạn đã vượt giới hạn yêu cầu. Vui lòng thử lại sau thời gian được nêu."* | Dùng `Retry-After`; không tiết lộ username tồn tại. |
| **ERR-015** | `500` | `ERR_DATABASE_INTERNAL` | Lỗi thao tác cơ sở dữ liệu (I/O disk error, filesystem lock). | *"Đã xảy ra lỗi khi ghi dữ liệu hệ thống. Vui lòng thử lại sau giây lát."* | Tự động thử lại giao dịch (Retry mechanism); ghi log chi tiết. |
| **ERR-016** | `501` | `ERR_REPORT_GEN_NOT_ALLOWED` | Tính năng xuất phiếu trả kết quả chính thức bị chặn vì hệ thống đang ở cờ RUO. | *"Tính năng xuất phiếu kết quả chẩn đoán chính thức bị khóa do hệ thống tuân thủ nghiên cứu RUO."* | Sử dụng tính năng "Xuất gói Dữ liệu Nghiên cứu" (Research Export). |
| **ERR-017** | `503` | `ERR_AI_INFERENCE_TIMEOUT` | Inference timeout; queue full dùng riêng `ERR_AI_QUEUE_FULL`. Hai lỗi có thể trả `Retry-After`; không trả prediction giả. | *"AI hiện không khả dụng. Có thể tiếp tục manual review nếu dữ liệu đầu vào hợp lệ."* | Manual HITL nếu canvas hoạt động; retry chỉ bằng idempotency key. |
| **ERR-018** | `503` | `ERR_GPU_MEMORY_EXHAUSTED` | GPU OOM; CPU fallback chỉ khi inference CPU hoàn tất với model/version đã pin, khi đó trả success code kèm device provenance. Nếu không hoàn tất, giữ AI unavailable. | *"AI hiện không khả dụng. Có thể tiếp tục manual review nếu dữ liệu đầu vào hợp lệ."* | Không báo fallback thành công trước khi có kết quả; không nhân đôi prediction khi retry. |
| **ERR-019** | `422` | `ERR_CALIPER_INVALID_GEOMETRY`| Điểm thiếu/trùng/NaN/âm/ngoài ảnh hoặc khoảng cách không dương. | *"Tọa độ đo không hợp lệ. Vui lòng đặt lại hai mút trên ảnh."* | Không lưu giá trị 0 mm; trả field-level validation. |
| **ERR-020** | `409` | `ERR_CONCURRENT_DATA_MODIFY`| Bản ghi dữ liệu đã bị cập nhật bởi phiên khác trong khi đang thao tác (Version conflict). | *"Dữ liệu hồ sơ đã được cập nhật bởi một phiên khác. Vui lòng tải lại trang để thấy dữ liệu mới."* | Tải lại bản ghi mới nhất từ CSDL và giữ lại bản nháp người dùng. |

---

### 3.14.3. Kịch bản Suy thoái Mềm & Khắc phục Sự cố Lâm sàng (Fallback Strategies)
1. **Sự cố AI Engine Offline / OOM (Ngoại tuyến hoặc Hết bộ nhớ)**:
   - Khi API inference trả về `503`, UI phải báo AI unavailable và giữ ảnh/draft an toàn. Manual HITL là target nếu canvas hoạt động; không giả lập prediction.
   - CDSS chỉ dùng khi Doctor cung cấp đủ descriptor và mọi mm-dependent input có calibration hợp lệ; thiếu input trả `INCOMPLETE/UNDETERMINED`.
2. **Xung đột Khóa Thuê Ca Khám (Concurrent Lease Conflict)**:
   - Khi không có lease hợp lệ, giao diện báo read-only/conflict mà không tiết lộ tên hoặc thông tin người giữ lease.
   - Các nút chức năng *Lưu rà soát*, *Vẽ cọ*, *Chấp nhận AI* tự động bị vô hiệu hóa (disabled).
   - Refresh/polling hoặc reacquire lease theo contract được duyệt; không tiếp tục ghi trước khi server xác nhận lease và expected revision mới.

---

## 3.15. Kiểm thử và Tiêu chuẩn Nghiệm thu (Testing & Acceptance Criteria)

### 3.15.1. Chiến lược và Kim tự tháp Kiểm thử (Testing Strategy)
Đây là kế hoạch kiểm chứng, không phải báo cáo test run. Không có số lượng test, runtime, coverage hoặc trạng thái PASS được xác nhận trong đợt cập nhật tài liệu này.

```mermaid
flowchart TD
    U["Unit: schema, transforms, O-RADS/IOTA rules, masks"] --> I["Integration: authz, tenant, DB transactions, lease/CAS, file lifecycle"]
    I --> E["E2E: intake, upload/re-upload, HITL, review, RUO gates"]
    E --> R["Resilience: retry, restart, offline draft, backup/restore, DPI"]
```

Artifacts phải ghi command, commit/source revision, environment, fixture/data provenance, exit status và log. Test dùng dữ liệu tổng hợp không chứng minh privacy/clinical validity trên dữ liệu thật.

---

### 3.15.2. Tiêu chuẩn Nghiệm thu Nghiệp vụ & Mô hình (Acceptance Criteria)

#### 1. Tiêu chuẩn đánh giá mô hình (target; model `NOT READY`; chưa đạt/được xác minh)
- Dice/IoU/MAE và latency chỉ là ngưỡng mục tiêu cần được chủ sở hữu mô hình và clinical lead duyệt; báo cáo phải nêu cohort, N, label provenance, uncertainty/CI, exclusions, model/preprocessing version và test log.
- Train/validation/test split ở cấp ảnh, loại trùng SHA-256 trước khi chia và giữ manifest có provenance. Patient-level independence `[UNVERIFIED]`; không diễn giải image-level metric thành kết quả độc lập theo bệnh nhân hoặc bằng chứng hiệu quả lâm sàng.
- Training/evaluation ground truth phải có pathology hoặc expert consensus theo protocol đã duyệt; một Doctor review đơn lẻ/Active Learning candidate không tự động là gold label.

#### 2. Tiêu chuẩn nghiệm thu hệ thống
- Các role/authz/tenant negative cases, lease CAS/revision conflicts, rollback, idempotency, upload limits, de-identification/export gates, official report 501, RUO notice, stale result invalidation và recovery phải có log tái lập trước khi đánh dấu PASS.
- Không chốt tỷ lệ PASS, số lỗ hổng, SLA, benchmark, privacy assurance hoặc clinical integrity khi chưa có artifact tương ứng. Trạng thái hiện tại của tiêu chí nghiệm thu là `[UNVERIFIED]`.

---

### 3.15.3. Ma trận Truy vết Yêu cầu - Kiểm thử (Requirement Traceability Matrix - RTM)

Test ID và file path phải lấy từ test suite hiện hành. Bảng này không tái sử dụng các tên test/PASS trong bản cũ vì chưa reconciliation với code và log.

| Mã Chức năng | Tên Chức năng | Bằng chứng cần gắn | Trạng thái |
|:---|:---|:---|:---|
| **FN-001** | Xác thực và session | OpenAPI/auth source; login-negative, refresh rotation/reuse, logout/reset revocation logs | `[UNVERIFIED]` |
| **FN-002** | Intake Study/Visit | Schema/API; no fake patient ID; idempotency replay/mismatch, visit scope/exhaustion logs | `[UNVERIFIED]` |
| **FN-003** | Upload và thay ảnh | Upload/API/schema; format/size/PHI checks; staged file/DB failure and same-study SHA dedup logs | `[UNVERIFIED]` |
| **FN-004** | Case lease | Atomic concurrent acquire, expired-token write, revision mismatch, draft preservation logs | `[UNVERIFIED]` |
| **FN-005** | AI segmentation | Model/preprocessing SHA, letterbox inverse/source-coordinate fixtures, queue retry/OOM logs | `[UNVERIFIED]` |
| **FN-006** | Caliper | Source-coordinate bounds, 1-point/zero-length/nonfinite inputs, anisotropic/unknown spacing cases | `[UNVERIFIED]` |
| **FN-007** | HITL review | Explicit NO_LESION, revision CAS, changed-mask invalidates dependent results, persisted review provenance | `[UNVERIFIED]` |
| **FN-008** | O-RADS US v2022 | Approved/versioned descriptor rule table, boundary cases, incomplete path, clinical review record | `[UNVERIFIED]` |
| **FN-009** | IOTA Simple Rules / ADNEX | Rule/version/covariate/missingness/provenance checks; ADNEX disabled until approval | `[UNVERIFIED]` |
| **FN-010** | Model registry | Managed allowlist/signature/provenance, staged activate/rollback, concurrent inference version pinning | `[UNVERIFIED]` |



## 3.16. Danh mục Vấn đề Còn Mở, Giả định và Nhật ký Quyết định (Open Issues, Assumptions & Decision Log)

### 3.16.1. Bảng Giả định Phân tích (Assumptions Catalog)
| Mã Giả định | Nội dung Giả định Nghiệp vụ & Kỹ thuật | Căn cứ Xác lập | Tác động Hệ thống nếu Giả định Thay đổi |
|:---|:---|:---|:---|
| **ASM-001** | Môi trường sử dụng và thiết bị phòng đọc chưa được khảo sát; workstation có mạng ổn định/Full HD chỉ là giả định thiết kế `[UNVERIFIED]`. | Chưa có khảo sát người dùng hoặc deployment profile được duyệt. | Chốt browser, resolution, DPI, offline behavior và layout với PO/Doctor; kiểm tra multi-monitor trước sign-off. |
| **ASM-002** | Ảnh đầu vào có thể chứa định danh trong DICOM/EXIF, tên tệp hoặc burned-in pixels; chưa có bằng chứng rằng quy trình xuất ảnh đã loại bỏ các trường này. | Không giả định PHI đã được xóa; cần kiểm tra theo định dạng và luồng ingest/export. | Cách ly/từ chối research export khi chưa xử lý và kiểm tra PHI. OCR/masking tự động chỉ được dùng sau validation độc lập và clinical/privacy approval `[OPEN]`. |
| **ASM-003** | U-Net++ ResNet34 scSE là model target trong tài liệu; artifact hiện có, kiến trúc, pretrained status và loader chưa được đối chiếu `[UNVERIFIED]`. | Chưa xác thực model file, manifest, hash hoặc provenance. | Chỉ nạp artifact từ managed allowlist có provenance/signature được duyệt; không cập nhật weights trong phiên; review chỉ tạo research candidate, không tự huấn luyện. |
| **ASM-004** | Doctor dùng CDSS phải được đào tạo theo protocol IOTA/O-RADS được clinical lead duyệt; training completion chưa xác minh. | Role DOCTOR được cấp trước; tài khoản admin cấu hình cũng có DOCTOR trên mọi facility. | Onboarding/training evidence và tooltip content cần clinical review. |

---

### 3.16.2. Nhật ký Quyết định Kiến trúc (Architecture Decision Records - ADR)

#### Bảng 3.16.2.1: Danh mục Quyết định Kiến trúc DEC-001 đến DEC-008
| Mã Quyết định | Tiêu đề Quyết định | Bối cảnh & Nguyên nhân | Quyết định Lựa chọn | Hệ quả & Đánh đổi |
|:---|:---|:---|:---|:---|
| **DEC-001** | Triển khai cục bộ (đề xuất) | Workstation local là deployment target; hiện trạng Windows/container/startup chưa được đối chiếu. | Chọn local SPA + FastAPI + SQLite làm hướng triển khai cho phiên bản RUO. | Giảm dependency dịch vụ ngoài nhưng tăng rủi ro backup, single-host failure và vận hành; benchmark/installer `[UNVERIFIED]`. |
| **DEC-002** | SQLite cho workstation | SQLite có WAL là lựa chọn target cho local; concurrency/backup phải được kiểm tra. | Dùng migration/ORM có thể audit; PostgreSQL là migration riêng với dialect/locking/constraint/restore rehearsal, không chỉ đổi URL. | Cài đặt gọn; scale multi-workstation và portability chưa được xác minh. |
| **DEC-003** | Chặn phiếu chính thức trong RUO | Tài liệu đặt ranh giới RUO; legal/clinical approval và route enforcement cần bằng chứng. | Target là HTTP 501 server-side trên official report endpoint; research export chỉ mở sau governance/de-identification. | Không phát hành phiếu official trong phạm vi này; API/UI/alias bypass checks `[OPEN]`. |
| **DEC-004** | Letterbox Resize 512×512 | Giữ aspect ratio để tránh direct stretch; source image geometry phải được giữ. | Preprocess Letterbox 512×512, lưu transform/version và inverse-map mask về source coordinates. | Geometry round-trip fixtures và edge cases cần kiểm chứng; không khẳng định accuracy tuyệt đối. |
| **DEC-005** | Combo Loss | Core scope yêu cầu Combo Loss không trọng số bổ sung. | `L_Dice + L_BCE` cho training/evaluation pipeline được duyệt. | Không suy ra convergence/metric benefit nếu chưa có training provenance và experiment logs. |
| **DEC-006** | Lease chỉnh sửa Study | Concurrent edits có thể gây mất update; TTL và policy cần clinical workflow approval. | Target là lease + atomic CAS/expected revision trên mọi write liên quan Study. | Giảm conflict; không loại bỏ mọi conflict/loss; TTL `[OPEN]`, draft/recovery cần test. |
| **DEC-007** | Canvas web client | Frontend architecture cần kiểm chứng bằng source/dependency map; hiệu năng chưa được benchmark. | Canvas 2D/ES modules là target; giữ source coordinates qua zoom/pan/DPI. | Profile FPS, memory, pointer capture và browser/DPI matrix `[UNVERIFIED]`. |
| **DEC-008** | Audit event log | Ứng dụng cần lưu audit trail; yêu cầu retention/tamper-evidence và legal adequacy `[OPEN]`. | Append-only ở tầng ứng dụng là target; không gọi WORM nếu chưa có storage controls độc lập. | Có thể hỗ trợ traceability; không tự chứng minh bất biến hoặc tuân thủ pháp lý. |

---

### 3.16.3. Danh mục Vấn đề Còn Mở & Câu hỏi cần Làm rõ (Open Issues & Clarifications)

#### Bảng 3.16.3.1: Các Vấn đề Cần Trao đổi với Các Bên Liên quan
| Mã Vấn đề | Chủ đề Cần Làm rõ | Câu hỏi Trao đổi Cụ thể | Bên Phụ trách Phản hồi | Tác động Kỹ thuật / Nghiệp vụ |
|:---|:---|:---|:---|:---|
| **ISS-001** | Ngưỡng 30 mm/O-RADS | ACR v2022 ghi follicle tiền mãn kinh `≤3 cm`, còn project constraint là `<30 mm`; đề xuất `≤30 mm` ở DEF-048 không được tự áp dụng vì mâu thuẫn constraint dự án. Phê duyệt cách xử lý đúng 30 mm và menopausal context. | Clinical lead | CDSS phải abstain tại boundary cho đến khi rule/version được duyệt. |
| **ISS-002** | Case Lease | Chốt TTL, renew/release semantics, CAS transaction, actor/tab scope và draft recovery. | Clinical lead + Backend owner | Expiry không được dùng thay atomic conflict checks; mọi write cần expected revision. |
| **ISS-003** | DICOM scope/PACS | Chốt single-frame/compressed transfer syntax/US Region support; PACS integration nằm ngoài scope hiện tại. | PACS owner + PO | Unsupported format/region phải báo lỗi, không đoán hoặc dùng sai spacing. |
| **ISS-004** | Ground truth protocol | Chốt pathology/expert consensus, số reviewer, adjudication, consent và versioned label protocol. | Clinical lead + Research PI | Một Doctor review không tự thành gold truth hoặc ground-truth export. |
| **ISS-005** | Retention/restore | Chốt data retention, legal hold, RPO/RTO và restore access cho DB/images/models/HMAC secrets. | Security + Legal + Operations | Không xóa lịch sử/file khi retention/legal hold chưa cho phép. |
| **ISS-006** | Clinical templates/glossary | Chốt clinical content, vocab version, provenance và reviewer; glossary hiện chưa là controlled vocabulary. | Clinical lead | Không hiển thị template như guideline/diagnosis nếu chưa duyệt. |
| **ISS-007** | PHI và directory | Chốt legal basis/consent, data minimization, access, retention và breach handling cho tên/năm sinh/clinical indication. | Security + Legal + PO | Đánh giá DICOM/EXIF/burned-in text và toàn bộ export path; HMAC không đủ. |
| **ISS-008** | RUO/report/export gates | Xác minh server-side 501 mọi official report route/alias và research export allowlist/PHI QC. | Security + PO + QA | UI hide không đủ; source/runtime negative evidence cần được lưu. |
| **ISS-009** | Spacing/calibration | Chốt per-axis/US Region mapping, manual calibration provenance và cách xử lý unknown/invalid spacing. | Clinical lead + Imaging owner | Không suy ra mm hoặc mm-dependent risk khi calibration thiếu/sai. |
| **ISS-010** | Split independence | Duyệt image-level SHA-256 dedup manifest; patient-level independence vẫn `[UNVERIFIED]` nếu không có evidence hợp lệ. | Research PI + QA | Không tạo fake Patient ID và không báo cáo image-level score thành patient-level result. |
| **ISS-011** | API/OpenAPI reconciliation | Đếm route thực tế, schema/status/role/facility/negative cases và map catalog IDs. Legacy correction routes đang có trong router source. | Backend owner + QA | Không sign-off catalog `124` trước khi đối chiếu OpenAPI và deprecation plan. |
| **ISS-012** | Model registry | Chốt signature/trust root, allowlist, artifact path, provenance, staging/rollback và hot-swap behavior. | AI owner + Security | Pin model hash/version cho mỗi prediction; reject unsigned/untrusted artifact. |
| **ISS-013** | Background jobs/backup | Chốt retry/backoff/dedup, coordinated backup content, restore drill, key handling and retention. | Operations + Security | Không công bố backup SLA hoặc xóa queue item khi chưa xác nhận durable result. |
| **ISS-014** | Visit/idempotency policy | Chốt unique scope VisitCode/visit_no, sequence reset/exhaustion, cross-facility key scope và replay behavior. | PO + Backend owner | Conflict/exhaustion trả 409; không retry mù hoặc tiết lộ record chéo cơ sở. |
| **ISS-015** | Clinical review/sign-off | Chốt owner và approval evidence cho O-RADS, IOTA, ADNEX, HITL review, research export và NFR. | PO + Clinical lead + Security + QA | Tài liệu giữ `BLOCKED FOR SIGN-OFF` đến khi có artifact/approval. |

### 3.16.4. Đối chiếu 19 Master Action Items của Red-team Audit

`DOCUMENTED TARGET` nghĩa là yêu cầu đã được phản ánh trong tài liệu; không có hàng nào tuyên bố implementation đã sửa hoặc kiểm thử đã PASS.

| Mã audit | Hành động | Vị trí đã cập nhật trong đặc tả | DEF nguồn | Bằng chứng/duyệt còn mở |
|:---|:---|:---|:---|:---|
| P0-01 | Hội tụ actor thành DOCTOR/ADMIN | §§3.1.4, 3.2–3.8, 3.10–3.11; DB-022 | DEF-001–012 | Legacy role fail-closed, không tự động migration; role/routes/UI reconciliation `[OPEN]` |
| P0-02 | PHI, DICOM/burned-in data và research export | §§3.9, 3.11–3.13; ASM-002; ISS-007/008 | DEF-014–020; DEF-053; DEF-069; DEF-082 | Privacy/legal review, PHI scan và export evidence `[OPEN]` |
| P0-03 | Study lifecycle và re-upload | FN-003/FN-007; BR-008; §3.7.2; DB-005/022 | DEF-008–012; DEF-028; DEF-042 | Enum/source/API transition evidence `[OPEN]` |
| P0-04 | Atomic CaseLease, CAS, revision và draft | FN-004; BR-004; DB-007; ERR-010/020 | DEF-031–037 | Concurrent-write/restart evidence `[OPEN]` |
| P0-05 | Versioned O-RADS, shadowing và incomplete path | FN-008; BR-006/007; ISS-001; SRC-10 | DEF-047–051; DEF-079 | Clinical rule table/reviewer/regression `[OPEN]`; DEF-048 `≤30 mm` proposal deferred because the project keeps `<30 mm`; exact 30 mm remains open for clinical approval. |
| P0-06 | Spacing theo trục/US Region và mm-safe behavior | FN-003/FN-006; DB-008/015; API-075; ISS-009 | DEF-038; DEF-043 | Parser/calibration validation và edge-case evidence `[OPEN]` |
| P0-07 | Liên kết region, mask, Caliper, CDSS và review revision | DB-014–017/027; FN-007/FN-008; API-054/056 | DEF-045; DEF-046; DEF-065 | FK/transaction/stale-invalidation evidence `[OPEN]` |
| P0-08 | RUO report lock và research de-identification | BR-009; API-015/016/067; NFR-015; ISS-008 | DEF-052; DEF-053; DEF-083 | Server-side route/alias bypass và export QC `[OPEN]` |
| P0-09 | File atomicity, jobs, backup và model registry | §§3.11.3, 3.12; DB-023/028; FN-010; ISS-012/013 | DEF-037; DEF-060; DEF-061; DEF-064; DEF-066; DEF-084 | Crash/retry/restore and artifact-signature evidence `[OPEN]` |
| P0-10 | Loại PASS/production claims chưa có chứng cứ | §§3.13–3.15, RTM, §3.17 | DEF-059; DEF-068; DEF-076; DEF-078; DEF-080; DEF-088 | Test logs, benchmarks, threat review và approvals `[OPEN]` |
| P1-11 | Đối chiếu 124 API IDs | §3.10; ISS-011 | DEF-021–027; DEF-031; DEF-033–034; DEF-052; DEF-054–058; DEF-070–071; DEF-086 | OpenAPI/router/auth/status reconciliation `[OPEN]` |
| P1-12 | Chuẩn hóa FN IDs và RTM | §§3.4, 3.9.4, 3.15 | DEF-077 | Test IDs phải lấy từ suite hiện hành `[OPEN]` |
| P1-13 | Visit, tenant, deletion và migration policy | FN-002; BR-001/002; DB-002/005/006; ISS-005/014 | DEF-005; DEF-013; DEF-025–026; DEF-029; DEF-058; DEF-087 | PO/backend policy và reversible migration evidence `[OPEN]` |
| P1-14 | Canvas, DPI, keyboard và hai bên buồng trứng | §3.8; NFR-017/018; BR-003 | DEF-039–041; DEF-072–074; DEF-081 | Doctor UX review và platform regression `[OPEN]` |
| P1-15 | Job retry và notification lifecycle | §3.11; DB-021/023; ISS-013 | DEF-012; DEF-060–063 | Restart, dedup, polling và durable-state evidence `[OPEN]` |
| P1-16 | Benchmarks có thể tái lập | NFR-001–008; DEC-004/007 | DEF-067–068 | Baseline/hardware/dataset/result artifacts `[OPEN]` |
| P2-17 | Glossary, constraints và ERD | §§3.1.5, 3.9; ISS-006 | DEF-030; DEF-044; DEF-075; DEF-087 | Controlled vocabulary review and per-FK sign-off `[OPEN]` |
| P2-18 | PO/clinical/security/QA approvals | ISS-015; DEC-001–008 | DEF-048–050; DEF-079 | Approval records `[OPEN]` |
| P2-19 | Windows/browser/DPI/offline/restore matrix | NFR-009/018/020; ISS-003/013/015 | DEF-040; DEF-064; DEF-068; DEF-081; DEF-085 | Regression and restore-drill logs `[OPEN]` |

### 3.16.5. Quy tắc hiệu chuẩn theo trục và giới hạn đơn vị

DICOM PS3.3 2026d §10.7.1.3 xác định Pixel Spacing Value 1 là row spacing (y) và Value 2 là column spacing (x) ([official DICOM PS3.3 2026d, Part 3](https://dicom.nema.org/medical/dicom/current/output/pdf/part03.pdf)). Vì vậy `sy = value 1` và `sx = value 2`; không đảo trục hoặc lấy trung bình. DICOM xác nhận thứ tự value, nhưng không tự chứng minh provenance của project.

Quy tắc project được chọn yêu cầu cả `sx` và `sy` hữu hạn, dương, gắn với cùng source image, frame và US Region được chọn. Đây là điều kiện provenance/gating của project; không gán điều kiện này cho DICOM. Tọa độ pixel nguồn `(x, y)` dùng `sx` theo cột/x và `sy` theo hàng/y:

- Độ dài một đoạn: `L_mm = sqrt((dx × sx)^2 + (dy × sy)^2)`.
- Diện tích từ mask trên đúng lưới ảnh nguồn: `A_mm² = A_px² × sx × sy`.
- Chu vi: transform từng đoạn theo hai trục rồi cộng độ dài các đoạn.
- D1/D2 hoặc kích thước nang noãn suy ra từ mask chỉ được ghi bằng mm nếu contour/điểm nguồn được transform sang mặt phẳng vật lý trước khi thuật toán đo trục; thuật toán chưa hỗ trợ transform thì không có giá trị mm.

Một scalar caliper length không tạo thành cặp spacing X/Y. Nếu thiếu hoặc sai spacing, thiếu/mơ hồ/mismatch provenance image-frame-region, hoặc phép tính theo trục chưa được hỗ trợ, lưu/hiển thị `mm = NULL` và chỉ dùng `px` hoặc `unknown`; mọi CDSS phụ thuộc mm phải trả `INCOMPLETE/UNDETERMINED` và không đưa category. Không thay đổi ngưỡng hay tiêu chí lâm sàng; đề xuất đúng 30 mm còn mở theo P0-05. O-RADS/IOTA/ADNEX vẫn cần source/version và clinical approval. Quy tắc này không chứng minh parser, phép tính, report hoặc CDSS đã được triển khai; clinical/model readiness vẫn `NOT READY` và sign-off vẫn `BLOCKED FOR SIGN-OFF`.

### 3.16.6. Disposition riêng cho từng finding trong audit snapshot

Mỗi dòng dưới đây giữ pointer tới finding trong snapshot audit và tới dòng action hiện hành của crosswalk §3.16.4. `PARTIALLY VERIFIED` chỉ phản ánh bằng chứng tài liệu trong audit/spec; không xác nhận tình trạng code hoặc việc đã sửa. Các current-spec line dưới đây được tính trực tiếp từ crosswalk hiện hành.

| Finding | Status | Audit snapshot anchor | Current-spec crosswalk anchor | Disposition | Evidence limit |
|:---|:---|:---|:---|:---|:---|
| DEF-001 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:206-213` | `SYSTEM_SPECIFICATION.md:2200 (P0-01)` | Spec target retained under `P0-01`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-002 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:216-223` | `SYSTEM_SPECIFICATION.md:2200 (P0-01)` | Spec target retained under `P0-01`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-003 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:226-233` | `SYSTEM_SPECIFICATION.md:2200 (P0-01)` | Spec target retained under `P0-01`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-004 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:236-243` | `SYSTEM_SPECIFICATION.md:2200 (P0-01)` | Spec target retained under `P0-01`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-005 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:246-253` | `SYSTEM_SPECIFICATION.md:2200 (P0-01)`; `SYSTEM_SPECIFICATION.md:2212 (P1-13)` | Spec target retained under `P0-01`, `P1-13`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-006 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:256-263` | `SYSTEM_SPECIFICATION.md:2200 (P0-01)` | Spec target retained under `P0-01`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-007 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:266-273` | `SYSTEM_SPECIFICATION.md:2200 (P0-01)` | Spec target retained under `P0-01`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-008 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:276-283` | `SYSTEM_SPECIFICATION.md:2200 (P0-01)`; `SYSTEM_SPECIFICATION.md:2202 (P0-03)` | Spec target retained under `P0-01`, `P0-03`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-009 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:286-293` | `SYSTEM_SPECIFICATION.md:2200 (P0-01)`; `SYSTEM_SPECIFICATION.md:2202 (P0-03)` | Spec target retained under `P0-01`, `P0-03`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-010 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:296-303` | `SYSTEM_SPECIFICATION.md:2200 (P0-01)`; `SYSTEM_SPECIFICATION.md:2202 (P0-03)` | Spec target retained under `P0-01`, `P0-03`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-011 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:306-313` | `SYSTEM_SPECIFICATION.md:2200 (P0-01)`; `SYSTEM_SPECIFICATION.md:2202 (P0-03)` | Spec target retained under `P0-01`, `P0-03`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-012 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:316-323` | `SYSTEM_SPECIFICATION.md:2200 (P0-01)`; `SYSTEM_SPECIFICATION.md:2202 (P0-03)`; `SYSTEM_SPECIFICATION.md:2214 (P1-15)` | Spec target retained under `P0-01`, `P0-03`, `P1-15`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-013 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:326-333` | `SYSTEM_SPECIFICATION.md:2212 (P1-13)` | Spec target retained under `P1-13`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-014 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:336-343` | `SYSTEM_SPECIFICATION.md:2201 (P0-02)` | Spec target retained under `P0-02`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-015 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:346-353` | `SYSTEM_SPECIFICATION.md:2201 (P0-02)` | Spec target retained under `P0-02`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-016 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:356-363` | `SYSTEM_SPECIFICATION.md:2201 (P0-02)` | Spec target retained under `P0-02`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-017 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:366-373` | `SYSTEM_SPECIFICATION.md:2201 (P0-02)` | Spec target retained under `P0-02`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-018 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:376-383` | `SYSTEM_SPECIFICATION.md:2201 (P0-02)` | Spec target retained under `P0-02`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-019 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:386-393` | `SYSTEM_SPECIFICATION.md:2201 (P0-02)` | Spec target retained under `P0-02`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-020 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:396-403` | `SYSTEM_SPECIFICATION.md:2201 (P0-02)` | Spec target retained under `P0-02`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-021 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:406-413` | `SYSTEM_SPECIFICATION.md:2210 (P1-11)` | Spec target retained under `P1-11`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-022 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:416-423` | `SYSTEM_SPECIFICATION.md:2210 (P1-11)` | Spec target retained under `P1-11`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-023 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:426-433` | `SYSTEM_SPECIFICATION.md:2210 (P1-11)` | Spec target retained under `P1-11`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-024 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:436-443` | `SYSTEM_SPECIFICATION.md:2210 (P1-11)` | Spec target retained under `P1-11`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-025 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:446-453` | `SYSTEM_SPECIFICATION.md:2210 (P1-11)`; `SYSTEM_SPECIFICATION.md:2212 (P1-13)` | Spec target retained under `P1-11`, `P1-13`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-026 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:456-463` | `SYSTEM_SPECIFICATION.md:2210 (P1-11)`; `SYSTEM_SPECIFICATION.md:2212 (P1-13)` | Spec target retained under `P1-11`, `P1-13`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-027 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:466-473` | `SYSTEM_SPECIFICATION.md:2210 (P1-11)` | Spec target retained under `P1-11`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-028 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:476-483` | `SYSTEM_SPECIFICATION.md:2202 (P0-03)` | Spec target retained under `P0-03`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-029 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:486-493` | `SYSTEM_SPECIFICATION.md:2212 (P1-13)` | Spec target retained under `P1-13`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-030 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:496-503` | `SYSTEM_SPECIFICATION.md:2216 (P2-17)` | Spec target retained under `P2-17`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-031 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:506-513` | `SYSTEM_SPECIFICATION.md:2203 (P0-04)`; `SYSTEM_SPECIFICATION.md:2210 (P1-11)` | Spec target retained under `P0-04`, `P1-11`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-032 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:516-523` | `SYSTEM_SPECIFICATION.md:2203 (P0-04)` | Spec target retained under `P0-04`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-033 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:526-533` | `SYSTEM_SPECIFICATION.md:2203 (P0-04)`; `SYSTEM_SPECIFICATION.md:2210 (P1-11)` | Spec target retained under `P0-04`, `P1-11`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-034 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:536-543` | `SYSTEM_SPECIFICATION.md:2203 (P0-04)`; `SYSTEM_SPECIFICATION.md:2210 (P1-11)` | Spec target retained under `P0-04`, `P1-11`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-035 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:546-553` | `SYSTEM_SPECIFICATION.md:2203 (P0-04)` | Spec target retained under `P0-04`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-036 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:556-563` | `SYSTEM_SPECIFICATION.md:2203 (P0-04)` | Spec target retained under `P0-04`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-037 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:566-573` | `SYSTEM_SPECIFICATION.md:2203 (P0-04)`; `SYSTEM_SPECIFICATION.md:2208 (P0-09)` | Spec target retained under `P0-04`, `P0-09`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-038 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:576-583` | `SYSTEM_SPECIFICATION.md:2205 (P0-06)` | Spec target retained under `P0-06`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-039 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:586-593` | `SYSTEM_SPECIFICATION.md:2213 (P1-14)` | Spec target retained under `P1-14`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-040 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:596-603` | `SYSTEM_SPECIFICATION.md:2213 (P1-14)`; `SYSTEM_SPECIFICATION.md:2218 (P2-19)` | Spec target retained under `P1-14`, `P2-19`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-041 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:606-613` | `SYSTEM_SPECIFICATION.md:2213 (P1-14)` | Spec target retained under `P1-14`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-042 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:616-623` | `SYSTEM_SPECIFICATION.md:2202 (P0-03)` | Spec target retained under `P0-03`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-043 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:626-633` | `SYSTEM_SPECIFICATION.md:2205 (P0-06)` | Spec target retained under `P0-06`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-044 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:636-643` | `SYSTEM_SPECIFICATION.md:2216 (P2-17)` | Spec target retained under `P2-17`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-045 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:646-653` | `SYSTEM_SPECIFICATION.md:2206 (P0-07)` | Spec target retained under `P0-07`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-046 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:656-663` | `SYSTEM_SPECIFICATION.md:2206 (P0-07)` | Spec target retained under `P0-07`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-047 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:666-673` | `SYSTEM_SPECIFICATION.md:2204 (P0-05)` | Spec target retained under `P0-05`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-048 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:676-683` | `SYSTEM_SPECIFICATION.md:2204 (P0-05)`; `SYSTEM_SPECIFICATION.md:2217 (P2-18)` | Spec target retained under `P0-05`, `P2-18`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-049 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:686-693` | `SYSTEM_SPECIFICATION.md:2204 (P0-05)`; `SYSTEM_SPECIFICATION.md:2217 (P2-18)` | Spec target retained under `P0-05`, `P2-18`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-050 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:696-703` | `SYSTEM_SPECIFICATION.md:2204 (P0-05)`; `SYSTEM_SPECIFICATION.md:2217 (P2-18)` | Spec target retained under `P0-05`, `P2-18`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-051 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:706-713` | `SYSTEM_SPECIFICATION.md:2204 (P0-05)` | Spec target retained under `P0-05`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-052 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:716-723` | `SYSTEM_SPECIFICATION.md:2207 (P0-08)`; `SYSTEM_SPECIFICATION.md:2210 (P1-11)` | Spec target retained under `P0-08`, `P1-11`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-053 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:726-733` | `SYSTEM_SPECIFICATION.md:2201 (P0-02)`; `SYSTEM_SPECIFICATION.md:2207 (P0-08)` | Spec target retained under `P0-02`, `P0-08`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-054 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:736-743` | `SYSTEM_SPECIFICATION.md:2210 (P1-11)` | Spec target retained under `P1-11`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-055 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:746-753` | `SYSTEM_SPECIFICATION.md:2210 (P1-11)` | Spec target retained under `P1-11`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-056 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:756-763` | `SYSTEM_SPECIFICATION.md:2210 (P1-11)` | Spec target retained under `P1-11`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-057 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:766-773` | `SYSTEM_SPECIFICATION.md:2210 (P1-11)` | Spec target retained under `P1-11`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-058 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:776-783` | `SYSTEM_SPECIFICATION.md:2210 (P1-11)`; `SYSTEM_SPECIFICATION.md:2212 (P1-13)` | Spec target retained under `P1-11`, `P1-13`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-059 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:786-793` | `SYSTEM_SPECIFICATION.md:2209 (P0-10)` | Spec target retained under `P0-10`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-060 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:796-803` | `SYSTEM_SPECIFICATION.md:2208 (P0-09)`; `SYSTEM_SPECIFICATION.md:2214 (P1-15)` | Spec target retained under `P0-09`, `P1-15`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-061 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:806-813` | `SYSTEM_SPECIFICATION.md:2208 (P0-09)`; `SYSTEM_SPECIFICATION.md:2214 (P1-15)` | Spec target retained under `P0-09`, `P1-15`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-062 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:816-823` | `SYSTEM_SPECIFICATION.md:2214 (P1-15)` | Spec target retained under `P1-15`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-063 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:826-833` | `SYSTEM_SPECIFICATION.md:2214 (P1-15)` | Spec target retained under `P1-15`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-064 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:836-843` | `SYSTEM_SPECIFICATION.md:2208 (P0-09)`; `SYSTEM_SPECIFICATION.md:2218 (P2-19)` | Spec target retained under `P0-09`, `P2-19`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-065 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:846-853` | `SYSTEM_SPECIFICATION.md:2206 (P0-07)` | Spec target retained under `P0-07`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-066 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:856-863` | `SYSTEM_SPECIFICATION.md:2208 (P0-09)` | Spec target retained under `P0-09`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-067 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:866-873` | `SYSTEM_SPECIFICATION.md:2215 (P1-16)` | Spec target retained under `P1-16`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-068 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:876-883` | `SYSTEM_SPECIFICATION.md:2209 (P0-10)`; `SYSTEM_SPECIFICATION.md:2215 (P1-16)`; `SYSTEM_SPECIFICATION.md:2218 (P2-19)` | Spec target retained under `P0-10`, `P1-16`, `P2-19`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-069 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:886-893` | `SYSTEM_SPECIFICATION.md:2201 (P0-02)` | Spec target retained under `P0-02`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-070 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:896-903` | `SYSTEM_SPECIFICATION.md:2210 (P1-11)` | Spec target retained under `P1-11`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-071 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:906-913` | `SYSTEM_SPECIFICATION.md:2210 (P1-11)` | Spec target retained under `P1-11`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-072 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:916-923` | `SYSTEM_SPECIFICATION.md:2213 (P1-14)` | Spec target retained under `P1-14`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-073 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:926-933` | `SYSTEM_SPECIFICATION.md:2213 (P1-14)` | Spec target retained under `P1-14`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-074 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:936-943` | `SYSTEM_SPECIFICATION.md:2213 (P1-14)` | Spec target retained under `P1-14`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-075 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:946-953` | `SYSTEM_SPECIFICATION.md:2216 (P2-17)` | Spec target retained under `P2-17`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-076 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:956-963` | `SYSTEM_SPECIFICATION.md:2209 (P0-10)` | Spec target retained under `P0-10`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-077 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:966-973` | `SYSTEM_SPECIFICATION.md:2211 (P1-12)` | Spec target retained under `P1-12`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-078 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:976-983` | `SYSTEM_SPECIFICATION.md:2209 (P0-10)` | Spec target retained under `P0-10`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-079 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:986-993` | `SYSTEM_SPECIFICATION.md:2204 (P0-05)`; `SYSTEM_SPECIFICATION.md:2217 (P2-18)` | Spec target retained under `P0-05`, `P2-18`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-080 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:996-1003` | `SYSTEM_SPECIFICATION.md:2209 (P0-10)` | Spec target retained under `P0-10`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-081 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:1006-1013` | `SYSTEM_SPECIFICATION.md:2213 (P1-14)`; `SYSTEM_SPECIFICATION.md:2218 (P2-19)` | Spec target retained under `P1-14`, `P2-19`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-082 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:1016-1023` | `SYSTEM_SPECIFICATION.md:2201 (P0-02)` | Spec target retained under `P0-02`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-083 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:1026-1033` | `SYSTEM_SPECIFICATION.md:2207 (P0-08)` | Spec target retained under `P0-08`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-084 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:1036-1043` | `SYSTEM_SPECIFICATION.md:2208 (P0-09)` | Spec target retained under `P0-09`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-085 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:1046-1053` | `SYSTEM_SPECIFICATION.md:2218 (P2-19)` | Spec target retained under `P2-19`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-086 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:1056-1063` | `SYSTEM_SPECIFICATION.md:2210 (P1-11)` | Spec target retained under `P1-11`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-087 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:1066-1073` | `SYSTEM_SPECIFICATION.md:2212 (P1-13)`; `SYSTEM_SPECIFICATION.md:2216 (P2-17)` | Spec target retained under `P1-13`, `P2-17`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |
| DEF-088 | PARTIALLY VERIFIED | `SYSTEM_SPECIFICATION_REDTEAM_AUDIT_2026-11-08.md:1076-1083` | `SYSTEM_SPECIFICATION.md:2209 (P0-10)` | Spec target retained under `P0-10`; implementation status OPEN, no fix claimed. | Audit/spec only; source, migrations, API, runtime, tests, owner and clinical approval not verified. |

---

## 3.17. Bảng Trạng thái Độ phủ và Sign-off

Bảng này theo dõi độ phủ văn bản. `DOCUMENTED TARGET` không xác nhận implementation; không có mục nào được tuyên bố PASS chỉ từ nội dung tài liệu.

| STT | Hạng mục | Trạng thái tài liệu / bằng chứng | Vị trí |
|:---:|:---|:---|:---|
| 1 | Mục tiêu, phạm vi, glossary | `DOCUMENTED TARGET`; source/implementation `[UNVERIFIED]` | §3.1 |
| 2 | Actor/RBAC hai role | `DOCUMENTED TARGET`; còn đối chiếu role/source và tenant negatives | §3.2 |
| 3 | Modules/features | `DOCUMENTED TARGET`; implementation `[UNVERIFIED]` | §3.3 |
| 4 | FN-001..FN-010 | `DOCUMENTED TARGET`; contracts/evidence `[UNVERIFIED]` | §3.4 |
| 5 | Use cases/diagrams | `DOCUMENTED TARGET`; cập nhật mọi luồng khi contract đổi | §3.5 |
| 6 | Workflow/state machine | `DOCUMENTED TARGET`; lifecycle/source `[UNVERIFIED]` | §3.6–3.7 |
| 7 | UI/Canvas | `DOCUMENTED TARGET`; source-coordinate/DPI/browser evidence `[OPEN]` | §3.8 |
| 8 | Data dictionary/ERD | 29 logical entities; ERD cốt lõi, không phải full ERD; per-FK delete/tenant constraints and migrations `[UNVERIFIED]` | §3.9 |
| 9 | API catalog | 124 IDs trong bản nháp; endpoint count/OpenAPI/method/schema/auth `[UNVERIFIED]` | §3.10 |
| 10 | Notifications/jobs/backup | `DOCUMENTED TARGET`; scheduler, retry, export, restore evidence `[OPEN]` | §3.11 |
| 11 | Security/privacy/NFR/errors | Targets ghi nhận; threat review, policy và measured results `[UNVERIFIED]` | §3.12–3.14 |
| 12 | Tests/RTM/ADR | Không có PASS claim; logs, benchmarks, clinical/security sign-off `[OPEN]` | §3.15–3.16 |

> **Trạng thái tài liệu: BLOCKED FOR SIGN-OFF.** Red-team findings đã được phản ánh thành sửa đổi yêu cầu và danh sách reconciliation. Chưa xác nhận implementation, runtime, migration, OpenAPI, test result, clinical approval, privacy/legal compliance hoặc hiệu năng. Chỉ chuyển trạng thái sau khi các blocker được xử lý và có bằng chứng tái lập cùng approval của PO, clinical lead, Security và QA.
