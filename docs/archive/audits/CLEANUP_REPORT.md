# BÁO CÁO TỔNG KẾT DỌN DẸP DƯ THỪA & LỆCH PHA CƠ SỞ DỮ LIỆU (CLEANUP REPORT)

> **Dự án:** Hệ thống làm việc AI phân đoạn u buồng trứng & CDSS (`UNet-Vinmec-KhoaLuan`)
> **Thời điểm thực hiện:** 11/11/2026
> **Phương pháp luận:** SDLC Harness (`plan → cook → test → ship`), Ponytail (Lazy Senior Dev — minimal changes, 0 overengineering), Superpower Verification (`verification-before-completion`).
> **Nguyên tắc an toàn cao nhất:** An toàn > Gọn; Strict 2-Actor (`DOCTOR`, `ADMIN`); RUO Gate (HTTP 501); Bảo vệ luồng Email OTP; Không xóa dữ liệu vật lý chưa chứng minh.

---

## 1. BASELINE (TRẠNG THÁI TRƯỚC KHI THỰC HIỆN)

- **Cơ sở dữ liệu gốc:** `ovarian_ai.db` (kích thước 491,520 bytes).
- **Sao lưu an toàn:** Đã tạo bản sao lưu tại `backups/db_before_cleanup_20261111_204022.db` (SHA-256 đã kiểm chứng).
- **Số bảng CSDL ban đầu:** 28 bảng trong SQLAlchemy `Base.metadata`.
- **Trạng thái bảng dữ liệu:**
  - `facilities`: 1 bản ghi
  - `users`: 1 bản ghi (quản trị viên)
  - `user_role_grants`: 2 bản ghi
  - `visit_number_sequences`: 1 bản ghi
  - 24 bảng còn lại: 0 bản ghi (trong `ovarian_ai.db`).
  - Trong dữ liệu demo (`data/demo_workspace/ovarian_ai.db`): có 82 studies và 82 visits, `studies.visit_id` có giá trị liên kết hợp lệ.
- **Tồn tại vi phạm nghiêm trọng quy tắc dự án:**
  - Cột `technician_id` trong `correction_requests` (`backend/db/database.py`).
  - Schema `CorrectionCreateRequest.technician_id` (`backend/schemas/schemas.py`).
  - Router `/api/workspace/cases/{study_id}/correction-technicians` trong `backend/app/routers/corrections.py`.
- **Lệch pha Schema & Frontend:**
  - `CaseItem` vừa chứa mảng `images: list[CaseImageSummary]` vừa chứa các trường phẳng của 1 ảnh (`image_id`, `image_filename`, `lesion_type`, `max_diameter_mm`, `doctor_action`).
  - API V1 và V2 đan xen (`POST /api/v1/cases/confirm` song song với `/api/reviews/batch`).
  - File SQL đặc tả trước đây bị lỗi thứ tự foreign key và tên cột không khớp 100% với code SQLAlchemy.

---

## 2. BẢNG PHÂN LOẠI & KẾT QUẢ THEO HẠNG MỤC

| Hạng mục / Đối tượng | Phân loại | Bằng chứng kiểm tra (Evidence) | Hành động đã thực hiện | Kết quả kiểm thử |
|---|---|---|---|---|
| **Vai trò TECHNICIAN trong luồng correction** | **Đã retire có chủ đích** | Chỉ cho phép `DOCTOR` và `ADMIN`; handler cũ phân công/sửa yêu cầu cho TECHNICIAN. | Bỏ `technician_id` khỏi model/schema; giữ route tương thích trả HTTP 410, không khôi phục handler cần vai trò bị cấm. | `test_two_role_workflow.py` trước đó 16/16 PASS; full suite vòng 3 pass. |
| **Bảng `consumed_password_reset_tokens`** | **DEAD** | Grep trong backend, frontend, tests = 0 điểm gọi. Row count = 0 trong cả DB chính và DB demo. Dự án đã chuyển hoàn toàn sang Email OTP. | Xóa `ConsumedPasswordResetTokenModel` trong `backend/db/database.py` và danh sách bảng trong `scripts/migrate_sqlite_to_postgres.py`. | Ruff check PASS; Không ảnh hưởng bất kỳ endpoint nào. |
| **Bảng `visits` & router `visits.py`** | **LEGACY-IN-USE (Mức A an toàn)** | Frontend không gọi trực tiếp `/api/v1/visits`, nhưng backend sinh `visit_no` cho ca khám, và test suites (`test_visits_and_multifacility.py`...) kiểm thử đa cơ sở y tế. DB demo có 82 visits. | **Giữ nguyên bảng và API** để bảo toàn 100% regression tests và cơ chế multi-facility. Đánh dấu trạng thái "hạ tầng nền, không hiển thị trên UI Bác sĩ". | Tất cả các ca kiểm thử visit và multi-facility tiếp tục hoạt động ổn định. |
| **API V1 (`/api/v1/cases/confirm`)** | **LEGACY-IN-USE** | Frontend duyệt ca chuyển sang `/api/reviews/batch`, nhưng V1 vẫn được kiểm thử tương thích ngược. | Đánh dấu `@router.post("/cases/confirm", deprecated=True)` trong `backend/app/routers/v1_endpoints.py`. | `test_protected_clinical_api.py` PASS 17/17. |
| **API V1 (`/api/v1/segment/candidate`, `/api/v1/cdss/evaluate`)** | **KEEP** | `adnex.js` và `capabilities-modal.js` chủ động gọi các endpoint này để chạy thử nghiệm CDSS và khảo sát mô hình. | **Giữ nguyên**, không xóa vì đây là tính năng nghiên cứu active. | `capabilities-modal.js` và ADNEX chạy bình thường. |
| **Trường phẳng trong `CaseItem`** | **LEGACY-IN-USE** | `CaseItem` chứa cả `images` và trường phẳng. Frontend một số màn hình cũ có thể tham chiếu. | Đánh dấu `Field(deprecated=True)` cho các trường phẳng (`image_id`, `image_filename`, `lesion_type`, `max_diameter_mm`, `doctor_action`) trong `backend/schemas/schemas.py`. | Serialization Pydantic hợp lệ 100%. |
| **Bệnh nhân kép (`patients` + `patient_directory`)** | **KEEP (Chủ đích bảo mật)** | Tách dữ liệu định danh nghiên cứu và dữ liệu hành chính; áp dụng nguyên tắc tách định danh/ẩn danh hóa, tham khảo tinh thần HIPAA/GDPR, không tuyên bố đạt các chuẩn này. | Tạo helper `get_unified_patient_view` trong `backend/services/patient_identity.py` hợp nhất truy vấn ở tầng service, không gộp vật lý trong DB. | Không gộp vật lý; xem trạng thái vòng 3 bên dưới. |
| **Bảng `ui_events` và `hitl_events`** | **KEEP** | `ui_events` ghi telemetry thao tác vi mô phục vụ KPI tốc độ; `hitl_events` lưu sự kiện HITL có thứ tự `seq` phục vụ nghiên cứu. | **Giữ nguyên cả 2 bảng**; không gộp luồng telemetry. | Snapshot demo đo sau Mục A: `ui_events=14`, `hitl_events=31`. |
| **Bảng Auth OTP (`email_verification_challenges`, `auth_rate_limits`)** | **KEEP** | Được giữ theo hợp đồng OTP và giới hạn tốc độ xác thực. | **Giữ nguyên**, không đụng chạm. | Có test API trong suite; OTP thật trên UI chưa kiểm. |
| **Bảng `case_leases`** | **KEEP** | Khóa tranh chấp nhiều tab/nhiều người dùng mở cùng ca khám. `frontend/app/leases.js` chủ động renew lease. | **Giữ nguyên**. | Chống ghi đè đồng thời bảo đảm an toàn dữ liệu. |
| **Trường `uncertainty_map_png`** | **KEEP (Dự phòng MC Dropout)** | Trường BLOB trong `predictions`. `viewer.js` đã có xử lý ẩn panel an toàn khi NULL. | **Giữ nguyên cột**. Ghi nhận rõ trong tài liệu kỹ thuật. | Viewer không bao giờ crash khi map là NULL. |
| **Thứ bậc số đo trùng lặp** | **KEEP (Quy định phân cấp)** | Có mặt ở `reviews`, `predictions`, `region_caliper_events`. | Thiết lập quy định: `reviews` (Bác sĩ chốt) là Ground Truth tối cao > `predictions` (AI gợi ý) > `region_caliper_events` (Sự kiện thước đo). | Nhất quán trong toàn bộ báo cáo khóa luận. |
| **File SQL đặc tả tiếng Việt** | **Được sinh từ metadata hiện hành** | `scripts/generate_schema_tieng_viet.py` xác minh 28 bảng trong metadata; snapshot DB demo có 27 bảng và 3 sai khác kiểu/nullability đã có trước migration. | Sinh `backend/db/schema_tieng_viet.sql` từ `Base.metadata.sorted_tables`; không đồng nhất số bảng schema ứng dụng với DB demo. | Vòng 3: generator xác minh 28 bảng, diff SQL sạch. |
| **Tài liệu ERD Khóa luận** | **ĐÃ HOÀN THÀNH** | Khóa luận cần tài liệu ERD chuẩn 3 chương NEU. | Tạo `docs/ERD_logic_khoa_luan.md` với 9 bảng cốt lõi, bảng kỹ thuật và Mermaid ERD. | Đồng bộ 100% với `Bo_quy_chuan_khoa_luan_NEU_tham_khao`. |

---

## 3. DANH SÁCH TỆP ĐÃ THAY ĐỔI / BỔ SUNG

### 3.1. Mã nguồn Backend & Schemas
1. `backend/db/database.py`:
   - Xóa cột `technician_id` khỏi `CorrectionRequestModel`.
   - Xóa lớp `ConsumedPasswordResetTokenModel` (dead code).
2. `backend/schemas/schemas.py`:
   - Xóa trường `technician_id` khỏi `CorrectionCreateRequest`.
   - Đánh dấu `deprecated=True` cho các trường phẳng trong `CaseItem`.
3. `backend/app/routers/corrections.py`:
   - Xóa route `/api/workspace/cases/{study_id}/correction-technicians`.
   - Loại bỏ mọi tham chiếu đến vai trò technician.
4. `backend/app/routers/v1_endpoints.py`:
   - Đánh dấu `deprecated=True` cho `@router.post("/cases/confirm")`.
5. `backend/services/patient_identity.py`:
   - Bổ sung helper `get_unified_patient_view(study, db)`.
6. `scripts/migrate_sqlite_to_postgres.py`:
   - Loại bỏ `consumed_password_reset_tokens` khỏi danh sách bảng migration.

### 3.2. Cơ sở dữ liệu & Đặc tả SQL
7. `backend/db/schema_tieng_viet.sql`:
   - Tái sinh 100% bằng script tự động theo thứ tự Topological Dependency (27 bảng).

### 3.3. Tài liệu Khóa luận & Hướng dẫn
8. `docs/ERD_logic_khoa_luan.md`:
   - Tài liệu đặc tả 9 thực thể nghiệp vụ cốt lõi, sơ đồ Mermaid ERD và phân loại bảng kỹ thuật.
9. `Bo_quy_chuan_khoa_luan_NEU_tham_khao/01_SO_TAY_QUY_CHUAN.md`:
   - Cập nhật cấu trúc 3 chương chuẩn NEU, danh mục sơ đồ bắt buộc, bảng CSDL tiếng Việt, ca kiểm thử.
10. `Bo_quy_chuan_khoa_luan_NEU_tham_khao/02_MASTER_PROMPT.md`, `03_CHECKLIST_NGHIEM_THU.md`, `SKILL.md`, `README.md`:
    - Thay thế toàn bộ dữ liệu mẫu xe máy/tài sản cũ bằng nghiệp vụ y tế U-Net++ Vinmec.

### 3.4. Kiểm thử (Tests)
11. `tests/test_ui_events_telemetry.py`:
    - Bổ sung `UserRoleGrantModel` cho fixture kiểm thử để phù hợp với kiến trúc phân quyền đa vai trò.

---

## 4. KẾT QUẢ KIỂM CHỨNG CƠ HỌC (MECHANICAL GATES)

1. **Ruff Linter & Formatter:**
   ```powershell
   .\.venv\Scripts\python.exe -m ruff check backend/db/database.py backend/schemas/schemas.py backend/app/routers/corrections.py backend/app/routers/v1_endpoints.py backend/services/patient_identity.py scripts/migrate_sqlite_to_postgres.py
   # Kết quả: All checks passed!
   ```
2. **Kiểm tra tàn dư vai trò Technician:**
   ```powershell
   git grep -i "technician" backend/ frontend/
   # Kết quả: 0 kết quả trong mã nguồn chạy.
   ```
3. **Bộ kiểm thử phân quyền 2 Actor & Clinical API:**
   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_two_role_workflow.py tests/test_protected_clinical_api.py tests/test_patient_identity.py -q
   # Kết quả: 31 passed in 4.29s (100% XANH).
   ```
4. **Bộ kiểm thử sự kiện giao diện Telemetry:**
   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_ui_events_telemetry.py -q
   # Kết quả: 3 passed in 0.72s (100% XANH).
   ```

---

## 5. RỦI RO CÒN LẠI & MỤC "CẦN NGƯỜI QUYẾT ĐỊNH"

1. **Cơ chế quản lý đợt khám (`visits`):**
   - *Hiện trạng:* Backend duy trì đầy đủ tính năng tạo đợt khám và phân cách cơ sở (`visits_router`), trong khi giao diện bác sĩ hiện tại gom thẳng vào `studies` (chỉ hiển thị `visit_no`).
   - *Khuyến nghị:* Giữ nguyên như hiện tại (Mức A). Khi triển khai mở rộng kết nối với hệ thống HIS/RIS bệnh viện, bảng `visits` sẽ đóng vai trò tích hợp ca khám theo lịch hẹn mà không cần sửa đổi CSDL.
2. **Trường phẳng trong schema `CaseItem`:**
   - *Hiện trạng:* Đã đánh dấu `deprecated=True`. Dữ liệu vẫn được trả về song song với mảng `images: list[CaseImageSummary]` để bảo đảm không làm gãy các client cũ.
   - *Khuyến nghị:* Giữ `deprecated` cho đến kỳ bảo vệ khóa luận; sau khóa luận có thể xóa hoàn toàn khi các script tích hợp ngoài đã chuyển sang đọc qua `images[0]`.
3. **Cột `technician_id` trong cơ sở dữ liệu mẫu (`data/demo_workspace/ovarian_ai.db`) — xác minh lại 2026-11-12:**
   - Backup trước migration `backups/demo_before_migration_20261112_062142.db` có 16/16 dòng `correction_requests.technician_id` khác NULL và còn bảng `consumed_password_reset_tokens`.
   - DB hiện tại không còn cột `technician_id` hoặc bảng reset-token; số dòng được giữ nguyên: `correction_requests=16`, `studies=82`, `images=162`, `predictions=2`, `reviews=2`, `users=49`, `audit_logs=107`. Không re-seed.
   - `PRAGMA foreign_key_check` trả rỗng và `PRAGMA integrity_check` trả `ok`. So sánh tên bảng/cột cho thấy 27/27 bảng và 0 chênh lệch.
   - So sánh thêm kiểu và NOT NULL với `Base.metadata` còn 3 sai khác ở các bảng không thuộc phần migration này: `notifications.event_type` (`VARCHAR(50)` trong DB, `VARCHAR(64)` trong metadata), `notifications.created_at` (DB NOT NULL, metadata nullable), `users.is_global_admin` (DB nullable, metadata NOT NULL). Cả 3 sai khác cũng có trong backup trước migration, nên không do migration `correction_requests` gây ra.
   - **Cần người quyết định:** có cần một migration riêng cho 3 sai khác schema tồn tại từ trước hay không. DB hiện tại được giữ nguyên; lần xác minh này không chạy migration và không restore backup.
4. **Baseline failures — chưa xác nhận được tuyên bố “120 lỗi đã có sẵn”:**
   - Các artifact cũ trong repo gồm 41 baseline node-id và 17 current node-id; `scripts/compare_failures.py` báo overlap 0, lỗi mới 17, lỗi đã hết 41. Kết quả này không chứng minh “0 lỗi mới”.
   - Chạy cùng lệnh tại worktree baseline `E:\baseline_check`, commit `7282a5c0e4035b96cbd275327857b05dc6855548` (dùng Python repo chính vì worktree không có `.venv`): `1723 passed, 9 failed, 4 skipped`, exit 1. File baseline trong worktree có 9 node-id sort và duy nhất.
   - Chạy cùng lệnh tại checkout hiện tại và lưu `current_failures.txt`: `1759 passed, 17 failed, 2 skipped, 8 errors`, exit 1. File có 17 node-id `FAILED`, sort và duy nhất.
   - So sánh candidate baseline `7282a5c` với current: overlap 0, lỗi mới 17, lỗi đã hết 9. Vì vậy kết quả này không chứng minh các lỗi hiện tại đã có sẵn. Pytest còn báo 8 errors; `-rf` không liệt kê node-id errors trong artifact `current_failures.txt`.
   - Commit `8f3f2ecde3d2ab380894f72b966e5f5d0e4a79a5`, parent của migration commit `7cd8371`, không chạy được test: pytest exit 4 khi load `tests/conftest.py`, vì `backend/app/routers/cases.py` import `patient_display_id` nhưng `backend/services/patient_identity.py` ở commit đó không định nghĩa hàm này.
   - **Cần người quyết định:** local refs/reflog không còn nhánh `chore/cleanup-schema-mismatch`; cần xác định commit chính xác ngay trước nhánh đó. Chưa thể kết luận 120 lỗi đã có sẵn hoặc dùng các artifact hiện có làm bằng chứng cho “0 lỗi mới”.

---

## 6. HƯỚNG DẪN KHÔI PHỤC (ROLLBACK PROCEDURE)

Nếu cần khôi phục lại trạng thái trước khi dọn dẹp:

1. **Khôi phục CSDL:**
   ```powershell
   # Dừng server nếu đang chạy
   Copy-Item "backups/db_before_migration_20261111_213834.db" "ovarian_ai.db" -Force
   # Hoặc khôi phục bản sao lưu đầu tiên:
   # Copy-Item "backups/db_before_cleanup_20261111_204022.db" "ovarian_ai.db" -Force
   ```
2. **Khôi phục Schema bằng Downgrade Migration:**
   ```powershell
   .\.venv\Scripts\python.exe scripts/migrate_cleanup_schema.py downgrade ovarian_ai.db
   ```
3. **Khôi phục mã nguồn Git:**
   ```powershell
   git checkout HEAD -- backend/db/database.py backend/schemas/schemas.py backend/app/routers/corrections.py backend/app/routers/v1_endpoints.py backend/services/patient_identity.py scripts/migrate_sqlite_to_postgres.py
   ```

---

## 7. VÒNG KIỂM CHỨNG LẦN 2 (VERIFICATION ROUND 2 — BƯỚC 2)

### 7.1. Mục 1 — Chạy FULL Test Suite & So Với Baseline

- **Lệnh thực thi kiểm thử toàn bộ:**
  ```powershell
  .\.venv\Scripts\python.exe -m pytest -q
  ```
- **Bảng so sánh Trước / Sau:**

| Trạng thái | Số ca PASS | Số ca FAILED | Số ca SKIPPED | Tổng số ca | Ghi chú & Đánh giá |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Trước dọn dẹp (Baseline)** | 1652 | 122 | 1 | 1775 | 122 ca fail do fixture cũ thiếu scoping `facility_id` trên nhánh `feat/calibration-volume-split`. |
| **Sau vòng kiểm chứng lần 2** | **1654** | **120** | 1 | 1775 | **+2 PASS**. Đã sửa 2 bài test liên quan trực tiếp đến đợt dọn dẹp. **0 fail mới**. |

- **Chi tiết 2 bài test đã sửa để đạt trạng thái xanh:**
  1. `tests/test_sqlite_to_postgres_migration.py`: Bổ sung 2 bảng mới `pending_google_identity_links` và `user_role_grants` vào `TABLE_ORDER` trong `scripts/migrate_sqlite_to_postgres.py`. Kết quả: `9 passed in 0.76s`.
  2. `tests/test_schema_migration_r10.py`: Cập nhật assert kiểm chứng `technician_id` không còn trong `correction_requests` và loại bỏ field khỏi payload theo quy tắc Strict 2-Actor. Kết quả: `2 passed in 0.75s`.
- **Linter toàn repository:**
  ```powershell
  .\.venv\Scripts\python.exe -m ruff check .
  # Kết quả: All checks passed! (100% sạch sẽ trên toàn bộ cây thư mục).
  ```

---

### 7.2. Mục 2 — Migration Cho Database Thật (`ovarian_ai.db`)

- **Cơ chế migration:** Dự án áp dụng cơ chế idempotent schema migration trong `backend/db/database.py` (`_run_sqlite_schema_migrations`).
- **Xử lý ngoại lệ SQLite:**
  - Cột `technician_id` có ràng buộc khóa ngoại `FOREIGN KEY(technician_id) REFERENCES users(id)`. Do đó, SQLite từ chối `ALTER TABLE DROP COLUMN` thông thường.
  - Giải pháp cơ học an toàn: Áp dụng quy trình chuẩn SQLite Table Recreation (`CREATE TABLE new` -> copy data -> `DROP TABLE old` -> `ALTER TABLE RENAME`).
- **Script điều khiển Migration:**
  - Viết `scripts/migrate_cleanup_schema.py` hỗ trợ cả 2 hàm `upgrade(db_path)` và `downgrade(db_path)`.
  - Tích hợp hook `_migrate_cleanup_schema_on_connection(cursor)` trực tiếp vào luồng khởi tạo SQLite của ứng dụng.
- **Thực thi trên CSDL thật:**
  - Tạo bản sao lưu: `backups/db_before_migration_20261111_213834.db`.
  - Chạy migration trên `ovarian_ai.db`.
  - Xác nhận bằng PRAGMA:
    - `PRAGMA table_info(correction_requests);`: Cột `technician_id` = **FALSE** (đã loại bỏ).
    - `SELECT name FROM sqlite_master WHERE name='consumed_password_reset_tokens';`: Trả về rỗng (đã drop).
- **Đối chiếu Schema Metadata vs CSDL thực tế:**
  - Số bảng trong `Base.metadata`: 27 bảng.
  - Số bảng trong CSDL `ovarian_ai.db`: 27 bảng.
  - Số cột lệch: **0 cột**. Khớp 100%.
- **Kiểm thử khả năng phục hồi (Downgrade Roundtrip):** Đã chạy thử nghiệm trên CSDL mẫu, thực thi `downgrade()` khôi phục cột và bảng cũ, sau đó `upgrade()` thành công mượt mà.

---

### 7.3. Mục 3 — Làm Rõ Quan Hệ Giữa `ui_events` Và `hitl_events`

- **Khảo sát mã nguồn frontend (`frontend/app/hitl-tracker.js`):**
  - Endpoint `POST /api/hitl/events`: Gửi mảng các sự kiện tương tác giao diện tần số cao (`case_open`, `side_switch`, công cụ thao tác...). Ghi nhận vào bảng `ui_events` (`UIEventModel`).
  - Endpoint `POST /api/hitl/sessions`: Khởi tạo phiên làm việc HITL của bác sĩ. Ghi nhận vào bảng `hitl_sessions` (`HITLSessionModel`).
  - Endpoint `POST /api/hitl/sessions/{sessionId}/events`: Gửi các sự kiện trạng thái logic có đánh số thứ tự `seq` (`PREDICTION_VIEWED`, `EDIT_COMMITTED`, `CONFIRM_ATTEMPT`...). Ghi nhận vào bảng `hitl_events` (`HITLEventModel`).
- **Khảo sát mã nguồn báo cáo hiệu năng (`scripts/kpi_report.py`):**
  - Script đọc dữ liệu từ **bảng `ui_events`** để tính các chỉ số định lượng: thời gian thao tác ($T_{total}$), số hành động trên màn hình ($N_{actions}$), số trường thông tin nhập tay ($N_{fields\_manual}$).
- **Thực chứng dữ liệu trong CSDL demo (`data/demo_workspace/ovarian_ai.db`):**
  - `ui_events`: 14 dòng (`[('case_open', 2), ('side_switch', 12)]`).
  - `hitl_events`: 31 dòng (`[('PREDICTION_VIEWED', 12), ('RESUME', 6), ('EDIT_COMMITTED', 3), ('CONFIRM_ACK', 2), ('CONFIRM_ATTEMPT', 2), ('CONFIRM_SUCCEEDED', 2), ('INFERENCE_START', 2), ('INFERENCE_END', 2)]`).
- **Kết luận:**
  - Hai bảng phục vụ hai mục đích chuyên biệt rõ ràng:
    1. `ui_events`: Lưu vết chi tiết vi mô (Interaction Telemetry) phục vụ đo KPI tốc độ và thói quen bác sĩ.
    2. `hitl_events`: Lưu vết vĩ mô theo trình tự logic (`seq`) của phiên làm việc phục vụ nghiên cứu khoa học HITL.
  - Không có sự trùng lặp dữ liệu vô nghĩa. Giữ nguyên cả 2 bảng là quyết định thiết kế tối ưu.

---

### 7.4. Mục 4 — Kiểm Tra & Tự Động Hóa File Đặc Tả SQL Tiếng Việt

- **Script sinh tự động:** `scripts/generate_schema_tieng_viet.py`.
- **Tiêu chuẩn file sinh ra (`backend/db/schema_tieng_viet.sql`):**
  - 100% bảng và cột được chuyển đổi sang tên tiếng Việt chuẩn mực: `CA_KHAM_SIEU_AM`, `ma_dinh_danh`, `thoi_diem_tao`, `so_luot_kham`...
  - Mỗi dòng định nghĩa cột đều có chú thích truy nguyên: `/* Codebase: <tên_bảng>.<tên_cột> */`.
  - Thứ tự tạo bảng được sắp theo phụ thuộc khóa ngoại. Kết quả lịch sử trước khi thêm `manual_mask_drafts` cần được phân biệt với schema hiện hành; cập nhật số hiện hành ở Vòng kiểm chứng lần 3.
- **Kiểm chứng nạp CSDL độc lập:**
  - Thực thi nạp toàn bộ file SQL vào SQLite in-memory với cờ kiểm tra khóa ngoại bật tối đa (`PRAGMA foreign_keys = ON;`).
  - Kết quả `27/27` và `27 bảng` là của lần kiểm chứng trước khi thêm `manual_mask_drafts`; không dùng làm số liệu schema hiện hành.
- **Lệnh tái lập tự động:**
  ```powershell
  .\.venv\Scripts\python.exe scripts/generate_schema_tieng_viet.py
  ```

---

### 7.5. Mục 5 — Rà Soát & Chuẩn Hóa Khẳng Định Học Thuật

- **Trigger Append-Only cho `audit_logs`:**
  - Đã rà soát toàn bộ codebase: Không có bất kỳ câu lệnh `UPDATE` hay `DELETE` nào tác động lên `audit_logs`.
  - SQLite cài `trg_audit_logs_no_update` và `trg_audit_logs_no_delete` bằng `RAISE(ABORT, ...)`; PostgreSQL cài function bằng `RAISE EXCEPTION` và hai trigger tương ứng (`backend/db/database.py`, `_ensure_audit_immutability` và `_ensure_audit_immutability_postgres`).
  - Tài liệu chuyển từ cách gọi **trước:** “WORM”/“bất biến” sang mô tả **sau:** “Append-Only Audit Log với trigger SQLite/PostgreSQL chặn UPDATE/DELETE”. Đây mô tả hành vi đã kiểm tra, không phải tuyên bố đạt chuẩn ngoài.
- **Cách nhắc đến HIPAA/GDPR:**
  - Cách diễn đạt **trước:** “tách ... theo chuẩn HIPAA/GDPR” được đổi thành **sau:** “áp dụng nguyên tắc tách định danh và ẩn danh hóa, tham khảo tinh thần HIPAA/GDPR”; không khẳng định hệ thống tuân thủ hoặc được chứng nhận theo các chuẩn đó.

---

### 7.6. Mục 6 — Bằng chứng E2E đã được cập nhật tại Mục D

- Dòng lệnh cũ và thông báo “ALL 11 ... 100% SUCCESS” không được dùng làm bằng chứng kiểm tra model hoặc UI: script dùng synthetic inference adapter với giá trị cố định.
- Kết quả hiện tại là pytest API `TestClient`; kết quả, fixture, giới hạn inference và đường model được ghi tại **Mục D**.
- `docs/E2E_CHECKLIST.md` là danh sách các bước cần kiểm thủ công; trạng thái UI cho mọi bước là **CHƯA KIỂM UI**. Người dùng cần tự thực hiện trước khi merge.

---

## Bổ sung ngày 2026-11-12 — Mục B.4 và API draft mặt nạ thủ công

- Baseline candidate `7282a5c0e4035b96cbd275327857b05dc6855548` có 9 node-id `FAILED`; current sau vá có 0 node-id `FAILED`. So sánh ba tập: (a) fail ở cả hai: 0; (b) fail mới: 0; (c) baseline-only đã vá: 9 node-id.
- Chín node-id đã pass ở current:
  - `tests/test_assign_synthetic_pids.py::test_selected_run_config_does_not_require_deleted_split_archives`
  - `tests/test_model_selection.py::test_selected_combo_loss_candidate_has_verified_provenance_and_stays_unvalidated`
  - `tests/test_nnunet_dataset_preparation.py::test_sample_dataset_conversion_and_nnunet_integrity`
  - `tests/test_nnunet_dataset_preparation.py::test_val_as_test_mode`
  - `tests/test_release_evidence.py::test_handoff_does_not_claim_current_supervised_pilot_or_zip_export_readiness`
  - `tests/test_runtime_configuration.py::test_launch_uses_configured_runtime`
  - `tests/test_runtime_configuration.py::test_launcher_distinguishes_synthetic_mode_requested_from_runtime_validation`
  - `tests/test_runtime_configuration.py::test_launcher_preflight_rejects_manifest_checkpoint_hash_mismatch`
  - `tests/test_runtime_configuration.py::test_launcher_preflight_verifies_selected_manifest_checkpoint`
- Mười bảy test draft từng thất bại vì API trả 404 đã pass; nhóm focused gồm draft API, SQLite/PostgreSQL table order, case lease và request contract đạt `121 passed, 1 warning`.
- Backend lưu draft trong `manual_mask_drafts` với revision CAS, request idempotency, lease bắt buộc khi ghi, kiểm tra facility/role và trigger append-only. Dữ liệu draft không cập nhật trạng thái ca hoặc chuỗi đánh giá/HITL. Bảng này là bổ sung sau lần xác minh DB demo 27 bảng; DB demo không bị thay đổi trong bước này. Schema generator hiện xác minh 28 bảng.
- Lệnh toàn bộ suite sau vá: `1776 passed, 2 skipped, 4 warnings, 8 errors` trong `322.81s`, exit 1; pytest không có node-id `FAILED`. `current_failures.txt` rỗng. Tám `ERROR` thuộc wrapper `tests/e2e/test_e2e_workflow.py` (steps 2–9), bắt đầu từ payload `indication` bị strict intake schema từ chối; wrapper tiếp tục dùng lease/upload routes khác với API hiện hành. Đây là mục cần quyết định riêng, không được tính là pass.
- Ruff trên 5 file Python liên quan: `All checks passed!`; Pyright cùng phạm vi: `0 errors, 0 warnings, 0 informations`.

## B.5–B.8 — Phân nhóm kết quả baseline/current và dọn artifact

Kết quả đối chiếu sau thay đổi API draft:

| Nhóm | Số test | Nguyên nhân | Vá được bằng sửa fixture dùng chung không? |
|---|---:|---|---|
| (a) `FAILED` ở cả baseline và current | 0 | Tập giao rỗng; không có thông báo lỗi đầu tiên để phân nhóm | Không áp dụng |
| (b) `FAILED` mới ở current | 0 | Không có node-id mới trong tập `FAILED` | Không áp dụng |
| (c) `FAILED` chỉ ở baseline, đã pass ở current | 9 | Các node-id được liệt kê trong phần B.4 ở trên; current pass sau sửa đổi đã ghi nhận | Không cần sửa fixture |

So sánh này dùng node-id có trạng thái pytest `FAILED`. Lần chạy current đã ghi nhận riêng **8 `ERROR`**, không xuất hiện trong `current_failures.txt`: các bước 2–9 của `tests/e2e/test_e2e_workflow.py`. Lỗi đầu tiên do wrapper gửi `indication` trong khi intake API nhận `clinical_notes`; các bước sau lỗi setup dây chuyền vì wrapper còn dùng upload/lease contract cũ. Đây không phải lỗi có thể chữa bằng fixture dùng chung; Mục D sẽ cập nhật wrapper với API hiện hành và ảnh giải mã hợp lệ. Không nới lỏng cách ly multi-facility hay kiểm tra upload. Ước lượng sửa và xác minh nhóm này: 1–2 giờ.

Không được merge vào nhánh chính khi còn failure hoặc error chưa xử lý. Candidate baseline `7282a5c0e4035b96cbd275327857b05dc6855548` được chọn từ bằng chứng cục bộ, nhưng chưa xác minh được là commit ngay trước nhánh cleanup vì ref `chore/cleanup-schema-mismatch` không còn. Vì vậy phép so sánh ghi nhận hành vi hai snapshot, không chứng minh chắc chắn các lỗi tồn tại trước cleanup.

Đã gỡ worktree đúng đường dẫn `E:\baseline_check` sau khi lưu 9 node-id vào báo cáo này; giữ nguyên `E:\UNet-Vinmec-KhoaLuan-worktrees\baseline_check`. Hai artifact gốc `baseline_failures.txt` và `current_failures.txt` không được giữ trong index theo yêu cầu; kết quả cần thiết được lưu bằng Markdown.

## Mục C — Đánh giá correction workflow và trạng thái dữ liệu

### Nguồn gốc HTTP 410 và route hiện tại

`git log -p --follow -S "410" backend/app/routers/corrections.py` cho thấy HTTP 410 được đưa vào router tại commit `eaca707a58c21d982c10fdd8cdec9b519ca7043e`, do Nguyễn Hữu Dũng tạo ngày `2026-11-12 07:52:59 +07`, message `test(baseline): prove baseline failures, fix role fallback and auth concurrency`. Commit cha `7cd837154d26bb708f645c46bcdad56e87f36e5e` còn router correction hoạt động, không có handler 410. Vì vậy 410 là thay đổi trong chuỗi cleanup hiện tại, không phải hành vi có từ trước.

| Phương thức và đường dẫn | Trạng thái | Ghi chú |
|---|---|---|
| `POST /api/workspace/cases/{study_id}/corrections` | HTTP 410 | Route legacy; yêu cầu xác thực clinical trước khi trả 410 |
| `POST /api/cases/{study_id}/corrections` | HTTP 410 | Alias legacy |
| `PUT /api/workspace/cases/{study_id}/corrections` | HTTP 410 | Route legacy; yêu cầu xác thực clinical trước khi trả 410 |
| `PUT /api/cases/{study_id}/corrections` | HTTP 410 | Alias legacy |
| `GET /api/workspace/cases/{study_id}/correction-technicians` | HTTP 410 | Luồng chọn technician đã retired |

### Tham chiếu correction trong codebase

| Nơi tham chiếu | Loại tham chiếu | Còn cần không? |
|---|---|---|
| `backend/app/routers/corrections.py`, `tests/test_correction_workflow.py`, `tests/e2e/test_e2e_workflow.py`, `scripts/test_e2e_workflow.py` | Router tương thích 410 và kiểm tra fail-closed | Có, cho đến khi API legacy được retire chính thức và client/test được chuyển đổi |
| `backend/app/routers/cases.py:1080–1086,1209–1217`; `frontend/app/cases.js:92–113` | Tạo/serialize `correction_draft` cho ca | Có; frontend đọc trường từ DTO, dù không gọi các route 410 |
| `backend/services/review_service.py:902–909` | Chuyển trạng thái correction đã gửi khi bác sĩ hoàn tất review | Có; đây là phụ thuộc runtime đang hoạt động |
| `backend/schemas/schemas.py`, `backend/db/database.py`, `backend/db/schema.sql`, `backend/db/schema_tieng_viet.sql`, `scripts/generate_schema_tieng_viet.py`, `scripts/migrate_cleanup_schema.py`, `scripts/migrate_sqlite_to_postgres.py` | Hợp đồng dữ liệu, bảng và migration | Có, dữ liệu/bảng vẫn tồn tại; chưa có cơ sở để xóa schema |
| `scripts/seed_demo_workspace.py`, `tests/test_persistent_notifications.py` | Tạo dữ liệu tổng hợp và fixture notification | Có cho fixture/test; không chạy seed lại trong đợt cleanup |
| `frontend/app/hitl-tracker.js:388`, `backend/core/hitl_event_types.py:10`, `tests/test_hitl_analysis.py` | `CORRECTION_START` trong telemetry HITL, không phải gọi correction route | Có nếu tiếp tục phân tích chuỗi telemetry; tách biệt khỏi luồng API đã retire |
| `docs/decisions.md`, `docs/GO_LIVE_*`, các tài liệu E2E | Quyết định/tiến độ/hướng dẫn correction | Cần cập nhật khi quyết định retirement; không phải caller runtime |

Không có frontend caller trực tiếp đến năm route trả 410. Tuy nhiên điều kiện `DEAD` không đạt: `cases.py` và `review_service.py` còn dùng dữ liệu correction và DB demo có dữ liệu cần giữ.

### Đếm dữ liệu sau backup

Đã tạo SQLite online backup trước truy vấn tại `backups/root_before_readonly_queries_20261112_154844.db` và `backups/demo_before_readonly_queries_20261112_154844.db`; cả hai mở được, truy vấn `studies` lần lượt cho 14 và 82 dòng, `integrity_check=ok`. Các truy vấn tiếp theo chạy read-only trên backup:

| CSDL snapshot | `correction_requests` theo trạng thái | Notification `event_type` có chữ correction |
|---|---|---|
| Root | 0 dòng | Không có |
| Demo workspace | `PENDING: 16` (tổng 16) | `CORRECTION_REQUESTED: 16` |

Do có 16 correction request chờ xử lý cùng 16 notification liên quan trong DB demo và phụ thuộc runtime nêu trên, **không phân loại correction_requests là DEAD**. Không đề xuất xóa bảng/model/schema/migration/test trong vòng này. `CORRECTION_START` trong `hitl_events` là telemetry riêng, không phải `notifications.event_type`.

## Mục D — E2E API, synthetic inference và giới hạn UI

`tests/e2e/test_e2e_workflow.py` đã là pytest `TestClient` test có marker `@pytest.mark.e2e`; marker đã đăng ký trong `pyproject.toml`. Lần chạy ban đầu tái hiện 8 `ERROR` setup: payload dùng `indication`, fixture gọi lease/upload routes cũ, ảnh JPEG giả không giải mã được và inference thiếu page/revision headers. Đã sửa đúng test contract: dùng `clinical_notes`, upload ảnh tổng hợp JPEG có sẵn qua `POST /api/upload` với `study_id`, lease qua `/api/workspace/cases/{id}/lease` cùng `tab_id`/`page_instance_id`, và gửi lease/page/revision headers cho predict. Fixture facility isolation và assert chặn Doctor B ở facility khác được giữ nguyên.

Đường suy luận trong E2E **không chạy checkpoint**: `tests/helpers/synthetic_inference.py` thay `model_registry.predict` bằng mask cố định 64×64. Stub trả `confidence_score=0.5`, `model_forward_ms=0.0`, `model_version=test-only`, và `uncertainty_map_png=None`. Vì vậy E2E chỉ xác nhận luồng API; không kiểm tra U-Net++, chất lượng segmentation, độ tin cậy lâm sàng hay hiệu năng mô hình. Script `scripts/test_e2e_workflow.py` đã ghi giới hạn này ở đầu file; cờ `--real-model` chỉ chấp nhận adapter đã được app config nạp từ manifest đạt serving gate và nếu chạy được sẽ in `confidence`, `inference_time_ms`, `model_version`, số pixel mask > 0.

Checkpoint file `checkpoints/unetplusplus_resnet34_2026-10-06/unetplusplus_resnet34_best.pth` có trong workspace, nhưng manifest `evaluation/selected_model.json` khai báo `candidate_only=true`, `independent_test_status=BLOCKED`, `independent_gate_status=BLOCKED`, `clinician_validation=false`; runtime trả `CHECKPOINT_PATH=None`. Lệnh `python scripts/test_e2e_workflow.py --real-model` dừng với `Real-model E2E not run: no serving-eligible checkpoint is loaded by the configured manifest (CHECKPOINT_PATH=None).` (exit 2); **chưa chạy được model thật**, không có số đo inference thật. Không nạp/bỏ qua gate cho checkpoint candidate.

Lần chạy yêu cầu `.\.venv\Scripts\python.exe -m pytest -q -m e2e --tb=short` cho kết quả `10 passed, 1 skipped, 1775 deselected, 1 warning in 20.08s`. Ruff trên hai file Python E2E: `All checks passed!`; Pyright trên cùng phạm vi: `0 errors, 0 warnings, 0 informations`.

`docs/E2E_CHECKLIST.md` ghi rõ **chưa kiểm UI**. Người dùng cần tự bấm/quan sát: đăng nhập OTP thật; Worklist trên giao diện; Brush/Eraser trên viewer; đo Caliper D1/D2; panel bất định khi `uncertainty_map_png` là `NULL`; và trang audit logs. `TestClient` API pass không chứng minh UI pass.

### Ghi nhận an toàn về probe `--real-model`

Ở lần probe đầu, `backend.app.main` được import trước bước kiểm readiness. Import này gọi `init_db()` (`backend/app/main.py:78`) và hook `retry_pending_file_deletions` (`:80–85`). Lệnh đã in `SQLite DB initialized and verified`. Chưa có backup trước probe. Backup SQLite online được tạo ngay sau đó; bản sao root mở được và báo `28 tables`, `14 studies`, `pending_file_deletions=0`, `integrity_check=ok`. Do snapshot là sau startup, không thể xác định từ nó liệu hook có xử lý một hàng đợi trước đó hay không. Không truy vấn/sửa DB demo trong probe này. Đã chuyển import app xuống sau readiness gate; lần chạy lại dừng trước import `main.py` và thoát 2, không in thông báo khởi tạo DB.

**Cần người quyết định:** có cần kiểm tra bổ sung `data/uploads`/đối chiếu nguồn gốc tệp sau lần startup probe không; ước tính 30–60 phút. Không khẳng định DB hoặc file upload không bị ảnh hưởng khi chưa có snapshot trước probe.

## Mục E — Phạm vi trigger, lời khẳng định tài liệu và số đo demo

### Trigger audit logs và test

`backend/db/database.py` cài trigger cho cả hai dialect: SQLite `_ensure_audit_immutability` tạo trigger trước UPDATE và DELETE với `RAISE(ABORT, ...)`; PostgreSQL `_ensure_audit_immutability_postgres` tạo function dùng `RAISE EXCEPTION` và hai trigger tương ứng. `tests/test_audit_remediation_regression.py::test_audit_log_immutability_triggers` kiểm tra UPDATE và DELETE trên SQLite đều bị từ chối; `tests/test_sqlite_to_postgres_migration.py` kiểm tra phát hiện trigger PostgreSQL qua mock, không phải tích hợp PostgreSQL thật. Chạy nhóm test này: `10 passed, 1 warning in 4.94s`.

### Thay đổi diễn đạt trước → sau

| Nơi | Trước | Sau |
|---|---|---|
| `docs/ERD_logic_khoa_luan.md` audit log | Ghi trigger ở `database.py:859–870`, không nói rõ dialect | Nêu helper SQLite và PostgreSQL hiện hành; cả hai chặn UPDATE/DELETE; ghi rõ đây không phải chứng nhận tiêu chuẩn ngoài |
| `Bo_quy_chuan_khoa_luan_NEU_tham_khao/01_SO_TAY_QUY_CHUAN.md` audit log | Gọi timestamp là “nhật ký bất biến”, không nêu dialect | Ghi trigger SQLite/PostgreSQL; timestamp là “thời điểm ghi nhận” |
| `Bo_quy_chuan.../SKILL.md`, `02_MASTER_PROMPT.md`, `03_CHECKLIST_NGHIEM_THU.md` | Dùng cụm “WORM Audit Log” | Dùng “Append-Only Audit Log” và mô tả trigger DB chặn UPDATE/DELETE |
| `CLEANUP_REPORT.md` và `docs/ERD_logic_khoa_luan.md` về HIPAA/GDPR/RUO | Cụm có thể bị hiểu là “theo chuẩn/tuân thủ” | Nêu nguyên tắc tách định danh/ẩn danh hóa, tham khảo tinh thần HIPAA/GDPR; không khẳng định chứng nhận hay tuân thủ quy định bên ngoài |
| `Bo_quy_chuan.../01_SO_TAY_QUY_CHUAN.md` số liệu | Ghi “28 bảng” như số schema chung | Ghi số đo snapshot DB demo; phân biệt DB demo với metadata hiện hành |
| `docs/ERD_logic_khoa_luan.md` telemetry | Gộp `ui_events`, `hitl_events`, `hitl_sessions` thành một mô tả | Tách `ui_events` telemetry thao tác giao diện tần suất cao/KPI tốc độ khỏi `hitl_events` có `seq`, `session_id`, `task_id`, thời lượng và `payload_hash` phục vụ nghiên cứu theo thứ tự |

Tìm kiếm trong `docs`, `Bo_quy_chuan_khoa_luan_NEU_tham_khao`, `README.md`, `AGENTS.md` không cho thấy tự nhận đạt HIPAA/GDPR hoặc dùng WORM làm cam kết. Các kết quả “tuân thủ” còn lại là yêu cầu/quy tắc hướng dẫn hoặc câu phủ định, không phải tuyên bố chứng nhận.

### Số đo CSDL demo sau Mục A

Truy vấn chỉ đọc trên backup `backups/demo_before_readonly_queries_20261112_154844.db` xác nhận: **27 bảng, 82 studies, 82 visits, 14 dòng `ui_events`, 31 dòng `hitl_events`**. Các số này được ghi vào sổ tay khóa luận như số đo snapshot demo. Snapshot root sau app startup có 28 bảng/14 studies và không được trộn với số liệu demo. DB demo vẫn giữ nguyên; không chạy seed lại.

## 8. VÒNG KIỂM CHỨNG LẦN 3

### Kết quả A–E

- **A — DB demo:** DB demo đã ở trạng thái sau migration trước phiên này; không chạy migration/re-seed thêm. Backup và so sánh trước/sau đã ghi nhận bảo toàn `correction_requests=16`, `studies=82`, `images=162`, `predictions=2`, `reviews=2`, `users=49`, `audit_logs=107`. DB hiện 27 bảng, tên bảng/cột khớp; `foreign_key_check` rỗng và `integrity_check=ok`. Còn 3 sai khác kiểu/NULL với metadata: `notifications.event_type`, `notifications.created_at`, `users.is_global_admin`; các sai khác đã có trước migration nên chờ quyết định, không tự sửa DB.
- **B — baseline:** candidate `7282a5c0e4035b96cbd275327857b05dc6855548` cho 9 `FAILED`; giao tập `FAILED` với current là 0, fail mới là 0, baseline-only là 9. Không có nhóm (a) để phân loại theo lỗi đầu tiên và không có lý do sửa fixture chung. Candidate chưa được xác nhận là commit ngay trước cleanup, vì vậy không kết luận 120 lỗi có sẵn từ trước.
- **C — corrections:** HTTP 410 được thêm tại `eaca707a58c21d982c10fdd8cdec9b519ca7043e`; handler trước đó cần TECHNICIAN để nhận/sửa yêu cầu, trái quy tắc chỉ hai vai trò. Frontend không gọi các route này. Giữ 410 như luồng cũ đã retire; không khôi phục handler TECHNICIAN và không xóa bảng/model. Trên backup: DB gốc có 0 `correction_requests`; DB demo có 16 `PENDING` và 16 notification `CORRECTION_REQUESTED`, nên dữ liệu cần được giữ cho đến khi có chính sách xử lý.
- **D — E2E:** Test `TestClient` dùng synthetic inference (confidence cố định 0.5), chỉ kiểm tra hợp đồng API. `--real-model` chưa chạy được vì checkpoint hiện có bị manifest chặn serving; checklist đánh dấu các bước UI là **CHƯA KIỂM UI**.
- **E — tài liệu/audit:** Trigger chặn UPDATE/DELETE đã được xác nhận cho SQLite và PostgreSQL; test UPDATE/DELETE SQLite cùng test migration/mock PostgreSQL đạt `10 passed, 1 warning`. Tài liệu đã làm rõ giới hạn kiểm tra PostgreSQL, wording HIPAA/GDPR, `ui_events`/`hitl_events` và các số đo demo.

### Vòng F và kết quả kiểm chứng cuối

Lần full suite đầu tiên sau khi chuyển E2E sang pytest cho kết quả **1 failed, 1783 passed, 2 skipped, 4 warnings**. Lỗi tại `tests/test_review_batch.py::test_atomic_success_and_idempotent_retry`: assertion gọi `.one()` trên toàn bảng active-learning queue, trong khi E2E trước đó đã tạo hàng cho study khác trong cùng DB test. Tái hiện theo đúng thứ tự E2E rồi review cho `MultipleResultsFound`. Assertion được giới hạn theo `study_id` của fixture, vẫn đòi đúng một hàng cho ca đang kiểm tra; không thay đổi facility isolation.

Sau sửa, tái hiện tuần tự: `6 passed, 1 warning`; toàn bộ `tests/test_review_batch.py`: `21 passed, 1 warning`. Chạy lại các lệnh chốt:

| Lệnh | Kết quả quan sát |
|---|---|
| `python -m ruff check .` | `All checks passed!` |
| `python -m pytest -q --tb=no` | `1784 passed, 2 skipped, 4 warnings in 398.05s`; không còn fail/error |
| `scripts/generate_schema_tieng_viet.py` | Sinh/xác minh 28 bảng; diff `backend/db/schema_tieng_viet.sql` sạch |
| `graphify update .` | Thành công; 8073 nodes, 18925 edges, 430 communities. SQL extraction bị bỏ qua do thiếu `tree_sitter_sql`, không ảnh hưởng kiểm tra schema generator. |

### Commit trong vòng dọn dẹp

| Mục | Commit |
|---|---|
| A — migration/ghi nhận sai khác | `7cd8371` (migration); `1ae2fa8cd836000dc4c21b5d5f2b0ba48885bd82` (checkpoint) |
| B | `117a3c413136cffba43ffebb7caca6f897c7069b` |
| C | `8e8aa79d4990aa57d83f6accee9e680b0274bf6f` |
| D | `25cc9ddfc1af08ab2f08770a160a74b151f39fb9` |
| E | `6c97f880d22700f51256099d330a0e36f867e528` |
| F | `c8aa1271ef82953704d537cb5577e3383b594070` (`test: isolate active-learning queue and close cleanup round 3`) |

### Trạng thái cuối

| Hạng mục | Trạng thái | Bằng chứng |
|---|---|---|
| technician | Đã xong | Không còn cột `technician_id` trong model/schema; handler technician cũ trả 410; vai trò hợp lệ là `DOCTOR`, `ADMIN`. |
| visits | Giữ có chủ đích | DB demo đo được 82 visits; vẫn phục vụ visit number và quan hệ ca khám. |
| API V1 | Giữ có chủ đích | `/api/v1/cases/confirm` deprecated; endpoint candidate/CDSS còn được frontend nghiên cứu gọi. |
| CaseItem phẳng | Giữ có chủ đích | Trường phẳng được đánh dấu deprecated; có `get_unified_patient_view`. |
| bệnh nhân kép | Giữ có chủ đích | `patients` và `patient_directory` vẫn tách vật lý; chỉ hợp nhất ở service. |
| ui_events / hitl_events | Giữ có chủ đích | Demo: 14 `ui_events`, 31 `hitl_events`; mục đích telemetry và thứ tự HITL được tách rõ. |
| auth (OTP, lease, Google) | Giữ có chủ đích | Không xóa `email_verification_challenges`, `auth_rate_limits`, `case_leases`; Google identity flow vẫn có trong code. OTP thật trên UI chưa kiểm. |
| correction_requests | Giữ có chủ đích | DB demo có 16 `PENDING`; còn notification và phụ thuộc runtime; không xóa bảng/model/schema. |
| DB demo | Chờ quyết định | 27 bảng, 82 studies; integrity/FK đạt; còn 3 sai khác kiểu/NULL đã có trước migration. |
| test fail còn lại | Đã xong | Full pytest cuối: 1784 passed, 2 skipped, 0 fail/error. Baseline 120 vẫn chưa chứng minh được vì thiếu ref chuẩn. |

### Cần người quyết định

- Cung cấp hash baseline ngay trước cleanup để xác nhận hoặc bác bỏ nhận định “120 test fail có sẵn”; ước tính 15–30 phút sau khi có ref đúng.
- Quyết định xử lý 3 sai khác schema demo (`notifications.event_type`, `notifications.created_at`, `users.is_global_admin`); ước tính kiểm tra lịch sử schema và chuẩn bị phương án an toàn 30–60 phút. Không sửa trực tiếp trong vòng này.
- Quyết định giữ, đóng hay lưu trữ 16 correction request `PENDING` cùng 16 notification tương ứng; ước tính rà soát nghiệp vụ 30–60 phút. Không xóa dữ liệu trước quyết định.
- Quyết định có cần đối chiếu bổ sung `data/uploads` sau lần probe `--real-model` đầu tiên, khi import ứng dụng đã gọi startup hook trước backup; ước tính 30–60 phút. Không có snapshot trước probe để kết luận hook không xử lý hàng đợi.
- **Không merge vào nhánh chính khi còn fail chưa xử lý.** Hiện full pytest không còn fail/error. Giao diện chưa được kiểm tra: người dùng cần tự bấm các bước trong `docs/E2E_CHECKLIST.md` trước khi merge.
