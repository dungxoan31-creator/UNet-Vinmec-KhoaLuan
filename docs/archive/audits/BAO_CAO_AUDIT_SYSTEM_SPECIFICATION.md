# BÁO CÁO AUDIT ĐẶC TẢ — `SYSTEM_SPECIFICATION.md` v2.2.0
**Hệ thống hỗ trợ chẩn đoán siêu âm buồng trứng HITL (RUO) — Rà soát Red-Team 6 vai trò, hội tụ mô hình 2-Actor**
*Ngày rà soát: 08/11/2026 · Phạm vi: toàn bộ 2.136 dòng, 17 mục (§3.1–§3.17), bắt đầu từ chức năng nhỏ nhất (đăng ký, đăng nhập, quên mật khẩu, phiên).*

---

# SECTION 1: TÓM TẮT RED-TEAM

## 1.1. Chẩn đoán mức độ trưởng thành
Tài liệu **dày nhưng chưa sẵn sàng cho hiện thực hóa**. Các bảng (DB, API, lỗi) đồ sộ, nhưng ba vấn đề cấu trúc làm tài liệu không thể dùng làm hợp đồng:

1. **Không nhất quán nội tại**: cùng một thông số có 2–3 giá trị (TTL token 8 giờ / 60 phút; ngưỡng khóa 30 / 5 lần; giới hạn tệp 25 / 50 MB; mã lỗi lease 403 / 409; trạng thái `PENDING` / `INTAKE`; số endpoint 77 / 124). Tài liệu tự chấm "ĐẠT 100 %" ở §3.17 trong khi RTM sai mã FN.
2. **Chức năng nền bị bỏ lửng**: chỉ đăng nhập có FN. Đăng ký, OTP, quên/đặt lại/đổi mật khẩu, đăng xuất, refresh, duyệt tài khoản **không có luồng, không có màn hình (quên mật khẩu), không có Given-When-Then**; có đường tự đăng ký có thể tạo `ADMIN`.
3. **Mô hình vai trò chưa khép kín**: `TECHNICIAN` còn trong ≈ 55 dòng (RBAC, FEAT, FN, UC, sequence, state machine, SCR, DB `technician_id`, 5 API, 3 thông báo, audit, ERR, ASM, checklist). Gỡ nó không đơn thuần là xóa chữ — nó **làm `CORRECTION_REQUESTED` thành trạng thái ngõ cụt** và khiến trách nhiệm xóa PII ảnh (ASM-002) không còn chủ.

## 1.2. Số lượng lỗi theo mức độ

| Mức độ | Số lượng | Ý nghĩa | Các defect |
|:---|:---:|:---|:---|
| `[BLOCKER]` | **5** | Phá hệ thống / tuân thủ | DEF-006, 010, 023, 026, 033 |
| `[HIGH]` | **33** | Hỏng dữ liệu hoặc luồng làm việc | xem Section 3 |
| `[MEDIUM]` | **20** | Mơ hồ logic / kém hiệu quả | |
| `[LOW]` | **6** | Đặt tên / hình thức | |
| **Tổng** | **64** | | DEF-001 … DEF-064 |

Phân bổ theo khu vực: **Xác thực/đăng ký/quên mật khẩu/phiên: 22** (DEF-001…022) · RBAC/chức năng/state machine/lease: 14 (023…036) · UI/Canvas: 3 · CSDL: 7 · API: 7 · Thông báo/Job/Lỗi/NFR/RTM/CDSS/Bảo mật khác: 11. Thêm **18 tình huống biên** (Section 4) và **22 hạng mục hành động** (Section 5).

**Năm BLOCKER:**
- **DEF-006** Đăng ký công khai cho phép (trên ma trận) cả `ADMIN`/`TECHNICIAN` tự tạo, không có duyệt, không chọn cơ sở.
- **DEF-010** Quên mật khẩu không có màn hình, không có FN, không TTL token, không thu hồi phiên sau reset.
- **DEF-023** "Localhost 127.0.0.1" mâu thuẫn "bác sĩ B mở ca trên máy khác" (đáy của cơ chế lease).
- **DEF-026** Ba bộ từ vựng trạng thái; `CORRECTION_REQUESTED` không nằm trong `CHECK` của `studies.status` ⇒ lệnh ghi sẽ lỗi.
- **DEF-033** DICOM lưu nguyên bản (mang PatientName/PatientID/OperatorsName), `filename` gốc, `audit.details` — vi phạm BR-002/NFR-014.

## 1.3. Phán quyết kiến trúc: thu gọn về 2-Actor có khả thi không?
**Khả thi — và đơn giản hóa hệ thống** — với ba điều kiện:

1. **ADMIN không chạm dữ liệu lâm sàng** (không tạo ca, không predict, không đọc ảnh/mask). Spec hiện cho ADMIN quyền `E` trên predict/CDSS (DEF-024); nếu giữ, phân tách nhiệm vụ bị phá.
2. **"Chụp lại" thành cờ trực giao `rescan_flags`**, không phải trạng thái chờ người khác (Mục 2.3). Gỡ 5 API (049, 050, 114, 115, 116), bảng `correction_requests` (cột `technician_id`), 3 sự kiện thông báo, SCR-008.
3. **Bù các trách nhiệm KTV đang gánh ngầm**: khử PII ảnh (DEF-033), hiệu chuẩn thước, xóa/thay ảnh nạp sai (DEF-048 — chưa có API), hủy ca tạo nhầm (DEF-025). Nếu không, bác sĩ phải làm mà **hệ thống không cho phép** hoặc **không an toàn**.

Rủi ro lớn nhất khi hội tụ: **tải thao tác hành chính dồn lên bác sĩ** (nhập liệu, nạp ảnh) ⇒ cần UI intake một màn hình, mặc định thông minh (cơ sở, ngày, bên), và bước xác nhận PII một lần chạm.

## 1.4. Giới hạn của lần rà soát này
- Rà soát **tài liệu**, không có mã nguồn: các khẳng định "đã `[CONFIRMED]` bằng code/test" không được kiểm chứng; nhiều defect dạng "spec không nói" có thể đã đúng trong code.
- Phần O-RADS/IOTA (DEF-061) đối chiếu với tóm tắt công khai của Radiopaedia, **chưa** với tài liệu ACR v2022 gốc (liên kết ACR trả về chuyển hướng không đọc được) ⇒ cần bác sĩ CĐHA xác nhận.
- Các ngưỡng số đề xuất (TTL, kích thước tối thiểu…) là **đề xuất khởi điểm**, cần Hội đồng/PO chốt.

---

# SECTION 2: BLUEPRINT GỠ `TECHNICIAN` & HỘI TỤ MÔ HÌNH 2-ACTOR

## 2.1. Ma trận tác động (Impact Matrix)

Quét toàn văn: **≈ 55 dòng** nhắc Kỹ thuật viên/`TECHNICIAN`/`Tech`/`KTV`/`operator_name`/`technician_id` (số dòng theo file `SYSTEM_SPECIFICATION.md` v2.2.0). Gom thành 38 mục tác động `T-01 … T-38`.

| # | Lớp | Vị trí (dòng) | Nội dung hiện tại | Hành động | Cách xử lý cụ thể |
|:--|:---|:---|:---|:---:|:---|
| T-01 | Tài liệu / Meta | §1 (48) | "Đối tượng sử dụng: … Kỹ thuật viên siêu âm …" | SỬA | Chỉ còn: Bác sĩ CĐHA/Sản phụ khoa và Quản trị viên. |
| T-02 | Stakeholder | §3.1.4 (139) | Mục 2 "Kỹ thuật viên … (TECHNICIAN)" | XÓA | Xóa mục; đánh lại số 3→2, 4→3. Ghi chú: "Bác sĩ tự thực hiện nạp ảnh". |
| T-03 | Actor | §3.2.1 (175-176) | `ACT-02: Technician` | XÓA | Xóa ACT-02; đổi `ACT-03 ADMIN` → `ACT-02`. Câu mở đầu §3.2.1 "3 nhóm tác nhân" → "2 nhóm". |
| T-04 | RBAC | §3.2.3 (193) | Cột `Kỹ thuật viên (TECHNICIAN)` | XÓA CỘT | Ma trận còn 2 cột — xem 2.2. |
| T-05 | RBAC | §3.2.3 (195-198) | Technician có C/E/U trên đăng ký, login, đổi MK, quên MK | XÓA | Các hàng này chỉ còn DOCTOR/ADMIN. |
| T-06 | RBAC | §3.2.3 (199-202) | Tech: tạo ca (C), xem worklist (R), xem chi tiết (R); `claim/assign`: "-" | XÓA | Quyền chuyển hết cho DOCTOR. |
| T-07 | RBAC | §3.2.3 (205-207, 210) | Tech: validate-image (E), measurements (E), hitl/sessions (C) | XÓA | `measurements` và `validate-image` là thao tác lâm sàng → chỉ DOCTOR. `hitl/sessions` chỉ DOCTOR (xem DEF-024, DEF-033). |
| T-08 | RBAC | §3.2.3 (215) | Tech: `patient_directory` C,R,U | XÓA | DOCTOR nhận C,R,U; ADMIN chỉ R (đã khử định danh) hoặc `-` — xem DEF-024, DEF-033. |
| T-09 | Feature | §3.3 FEAT-004/005/006 (237-239) | Actor `Tech, Doctor` | SỬA | Actor = `Doctor`. |
| T-10 | Feature | §3.3 FEAT-017 (250) | "Bác sĩ gửi yêu cầu chụp lại … đến kỹ thuật viên phụ trách" | ĐỔI TÊN + THIẾT KẾ LẠI | "FEAT-017: Gắn cờ Cần chụp lại / Bổ sung ảnh" — bác sĩ tự gắn cờ, không gửi cho ai. |
| T-11 | Feature | §3.3 FEAT-028 (261) | Actor `Doctor, Tech`; "yêu cầu chỉnh sửa hoàn tất" | SỬA | Chỉ Doctor; bỏ "yêu cầu chỉnh sửa hoàn tất". |
| T-12 | FN | FN-002 (302) | Actor `DOCTOR, TECHNICIAN, ADMIN` | SỬA | `DOCTOR` (ADMIN bị loại khỏi tạo ca — xem DEF-024). |
| T-13 | FN | FN-003 (339) | Actor `DOCTOR, TECHNICIAN` | SỬA | `DOCTOR`. |
| T-14 | UC | §3.5.1 (557-560) | UC-001/003/004 có `Tech` | SỬA | Bỏ Tech. |
| T-15 | UC | §3.5.1 (568) | UC-012 Secondary Actor `Technician` | THIẾT KẾ LẠI | Đổi thành "Gắn cờ chụp lại / Thêm ảnh bổ sung", không có Secondary Actor. |
| T-16 | UC diagram | §3.5.2 (581, 624-626) | Node `Tech` + 3 mũi tên | XÓA | Xóa node `Tech` và 3 edge. |
| T-17 | Sequence | §3.6.1 (686, 692-695, 710) | `actor Tech as Kỹ thuật viên / Bác sĩ` | SỬA | `actor Doc as Bác sĩ`. Thay mọi `Tech->>UI` bằng `Doc->>UI`. |
| T-18 | State machine | §3.7.2 (794) | `CORRECTION_REQUESTED --> IN_PROGRESS: Kỹ thuật viên bổ sung ảnh mới` | THIẾT KẾ LẠI | Xem 2.3 (state `RESCAN_NEEDED`, tự chuyển bởi Doctor). |
| T-19 | State table | §3.7.2 (802) | `PENDING → IN_PROGRESS` Actor `Tech / Doctor` | SỬA | `Doctor`. |
| T-20 | State table | §3.7.2 (804) | "Tạo `correction_requests`, gửi thông báo đến KTV" | SỬA | "Ghi `rescan_flag`, không gửi thông báo". |
| T-21 | State table | §3.7.2 (805) | `CORRECTION_REQUESTED → IN_PROGRESS`, Actor `Technician` | SỬA | Actor `Doctor`; điều kiện: tải ≥1 ảnh mới. |
| T-22 | UI | SCR-005 (820) | Quyền `DOCTOR, TECHNICIAN` | SỬA | `DOCTOR`. |
| T-23 | UI | SCR-008 (823) | "Hàng đợi Duyệt & Sửa đổi" quyền `DOCTOR, TECHNICIAN` | GỠ/GỘP | Màn hình chết (không còn hàng đợi liên vai trò) → gộp vào SCR-006 làm filter "Cần chụp lại". Xem 2.4. |
| T-24 | UI | SCR-007 Action Bar (857) | Nút "Yêu Cầu Chụp Lại" → "gửi … đến kỹ thuật viên" | ĐỔI | Nút "Đánh dấu Cần chụp lại" (mở dialog lý do, không chọn người nhận). |
| T-25 | DB | DB-022 `correction_requests` (1280-1294) | Cột `technician_id`; `doctor_id`; status `PENDING/IN_PROGRESS/RESOLVED/REJECTED` | THIẾT KẾ LẠI | Đổi tên `rescan_flags`, bỏ `technician_id`, status `OPEN/RESOLVED/CANCELLED`. DDL ở 2.3. |
| T-26 | DB | DB-013 `users.role` (1105) | Mô tả `DOCTOR`, `ADMIN` nhưng **không có CHECK constraint** | THÊM | `CHECK (role IN ('DOCTOR','ADMIN'))` (DEF-060). |
| T-27 | DB | §3.9.4 (1400) | FN-012 "gửi thông báo KTV" | SỬA | Theo T-20. |
| T-28 | API | §3.10.1 (1425) | Ví dụ 403: "Kỹ thuật viên truy cập API Admin" | SỬA | "Bác sĩ truy cập API Admin". |
| T-29 | API | API-049, API-050 (1510-1511) | `POST/PUT /api/cases/{id}/corrections` | GỠ/GỘP | Gộp thành `POST /api/workspace/cases/{id}/rescan-flags` + `DELETE`. |
| T-30 | API | API-114 (1512) | `GET /api/workspace/cases/{id}/correction-technicians` | **XÓA** | Endpoint không còn mục đích. |
| T-31 | API | API-115, API-116 (1513-1514) | Alias trùng API-049/050 | **XÓA** | Trùng lặp + lỗi thiết kế (xem DEF về alias). |
| T-32 | API payload | §3.10.3 API-043 (1667) | `"operator_name": "KTV. Lê Văn Cường"` | **XÓA** | Trường không có cột DB tương ứng (DB-005 không có `operator_name`) → vừa dead field vừa PII. |
| T-33 | API text | §3.10.3 API-089 (1692) | "pixel_spacing_mm … do kỹ thuật viên hiệu chuẩn" | SỬA | "do bác sĩ hiệu chuẩn thủ công". |
| T-34 | Notification | EVT-NOTIF-01 (1800) | Trigger `Kỹ thuật viên` → nhận `Bác sĩ phụ trách` | XÓA/ĐỔI | Không còn người gửi khác vai trò. Chỉ giữ nếu có bàn giao ca giữa 2 bác sĩ (trùng EVT-02). Khuyến nghị **xóa**. |
| T-35 | Notification | EVT-NOTIF-03, -04 (1802-1803) | `CORRECTION_REQUESTED/COMPLETED` giữa Doctor↔KTV | **XÓA** | Bác sĩ tự thao tác → không cần thông báo. |
| T-36 | Security text | §3.12.2 (1872) | "Bác sĩ và Kỹ thuật viên chỉ có quyền truy vấn … cơ sở mình" | SỬA | Chỉ Bác sĩ. Đồng thời sửa nhầm "ADMIN cấp cao" → `is_global_admin`. |
| T-37 | Audit | §3.12.4 (1916) | `CORRECTION_REQUEST` "gửi yêu cầu … tới KTV" | ĐỔI | `RESCAN_FLAG_SET` / `RESCAN_FLAG_RESOLVED`. |
| T-38 | Error / ASM / Checklist | ERR-019 (1995), ASM-004 (2080-2082), §3.17 mục 2 (2123), §3.15.3 FN-012 (2068) | "Kỹ thuật viên hoặc bác sĩ nhập Caliper âm", "Người dùng (Bác sĩ, KTV, QTV)", "DOCTOR, TECHNICIAN, ADMIN", RTM `test_correction_workflow_lifecycle` | SỬA | Xóa chữ KTV; đổi test thành `test_rescan_flag_lifecycle`; checklist đổi thành "DOCTOR, ADMIN". |

> **Còn sót ngoài danh sách của bạn:** ASM-002 (dòng 2080) giả định "kỹ thuật viên đã loại bỏ thông tin định danh trên ảnh" — khi bỏ vai trò, trách nhiệm xóa PII góc ảnh (burned-in) **rơi xuống bác sĩ hoặc không ai** → phải thành một bước kiểm tra bắt buộc trong UI (xem DEF liên quan).

## 2.2. Ma trận phân quyền 2 vai trò — bản thay thế (drop-in cho §3.2.3)

Ký hiệu: C/R/U/D/E như spec; thêm **S** = chỉ trong cơ sở của mình (facility-scoped), **G** = cần `is_global_admin`.

| Mã Module | Chức năng / Hành động | `DOCTOR` | `ADMIN` | Ghi chú |
|:---|:---|:---:|:---:|:---|
| **MOD-AUTH** | Đăng nhập (`/api/auth/login`) | E | E | |
| | Tự đăng ký (`/api/auth/register`) | C (role cố định `DOCTOR`, `is_active=false` đến khi Admin duyệt) | - | `ADMIN` chỉ được tạo bởi Admin hiện hữu |
| | Xác minh email / gửi lại OTP | E | - | ADMIN do Admin tạo nên không qua OTP |
| | Đổi mật khẩu cá nhân | U | U | |
| | Quên / đặt lại mật khẩu (tự phục vụ) | E | E | ADMIN: bắt buộc kênh ngoài-băng (xem DEF-024) |
| | Đăng xuất / làm mới token | E | E | |
| **MOD-CASE** | Tạo ca/lượt khám (`POST /api/cases`) | C,S | - | ADMIN không tạo dữ liệu lâm sàng |
| | Tải ảnh (`/api/upload`) | C,S | - | Yêu cầu `CaseLease` |
| | Xem Worklist / chi tiết ca | R,S | R (siêu dữ liệu, không ảnh/PHI) | |
| | Nhận/giao ca (`claim`/`assign`) | U,S | - | `assign` chỉ giữa các bác sĩ cùng cơ sở |
| | Xóa ca | D (ca do mình tạo, **trước** `REVIEWED`) | D (mọi ca, cần lý do, ghi audit CRITICAL) | Hiện spec chỉ cho ADMIN xóa — xem DEF |
| | Lấy lease | E | - | |
| **MOD-AI** | Predict / validate-image / measurements / calibrate | E | - | ADMIN không chạy suy luận trên ca thật (spec cũ cho ADMIN = lỗ hổng phân tách nhiệm vụ) |
| **MOD-HITL** | Review / batch / telemetry / gắn cờ chụp lại | C,U | - | |
| **MOD-CDSS** | evaluate / evaluate-multi / ADNEX | E | - | |
| **MOD-DIR** | Danh sách bệnh nhân | C,R,U,S | R (chỉ trường đã khử định danh) | `DELETE` = vô hiệu hóa (soft) |
| **MOD-ADM** | Người dùng, cơ sở, khoa, cấu hình | - | C,R,U,D | Không tự khóa/xóa chính mình; luôn còn ≥1 Admin hoạt động |
| | Mô hình AI | - | C,R,D | |
| | Audit log | - | R | |
| | Export dataset / ground truth | - | E (G) | Có lý do + audit CRITICAL |
| | Sao lưu / khôi phục | - | C (G) | |

## 2.3. Thiết kế lại luồng "Chụp lại" khi không có Technician

**Vấn đề gốc.** `CORRECTION_REQUESTED` là trạng thái chờ *một vai trò khác* hành động. Khi chỉ còn Bác sĩ, người gửi = người nhận → trạng thái thành **ổ chết (deadlock tự thân)**: ca nằm ở đó, không ai "được giao", không thông báo nào có ý nghĩa, và bảng chuyển trạng thái (§3.7.2) chỉ cho `Technician` thoát ra.

**Quyết định đề xuất (Option A — khuyến nghị):** Không dùng state thứ 3 tách khỏi `IN_PROGRESS`; thay bằng **cờ (flag) trực giao** để không phá máy trạng thái:

- Bỏ `CORRECTION_REQUESTED` khỏi `studies.status`.
- Thêm bảng `rescan_flags` (thay DB-022) — bác sĩ ghi "ảnh cần chụp lại/bổ sung", lý do, vùng nghi ngờ.
- Ca vẫn `IN_PROGRESS`; Worklist hiển thị huy hiệu "Cần chụp lại" và có filter.
- Cờ tự `RESOLVED` khi có ảnh mới (SHA-256 khác) được tải vào cùng `study_id`, hoặc bác sĩ bấm "Hủy cờ" (kèm lý do) hoặc khi review lưu thành công (tùy BR).

```sql
-- DDL thay thế DB-022
CREATE TABLE rescan_flags (
  id            VARCHAR(36) PRIMARY KEY,
  study_id      VARCHAR(36) NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
  image_id      VARCHAR(36)     NULL REFERENCES images(id)  ON DELETE SET NULL,
  raised_by     VARCHAR(36) NOT NULL REFERENCES users(id)   ON DELETE RESTRICT,
  status        VARCHAR(16) NOT NULL DEFAULT 'OPEN',
  reason_code   VARCHAR(32) NOT NULL,            -- BLUR|GLARE|SHADOW|WRONG_VIEW|OTHER
  reason_text   VARCHAR(500)    NULL,
  roi_json      JSON            NULL,            -- {"x":..,"y":..,"w":..,"h":..} theo IMAGE_SOURCE_PIXELS
  review_revision INTEGER   NOT NULL DEFAULT 0,
  resolved_by_image_id VARCHAR(36) NULL REFERENCES images(id) ON DELETE SET NULL,
  resolved_at   DATETIME        NULL,
  created_at    DATETIME    NOT NULL,
  updated_at    DATETIME    NOT NULL,
  CONSTRAINT ck_rescan_flags_status CHECK (status IN ('OPEN','RESOLVED','CANCELLED'))
);
CREATE INDEX ix_rescan_flags_study_status ON rescan_flags(study_id, status);
CREATE UNIQUE INDEX uq_rescan_one_open_per_image
  ON rescan_flags(study_id, COALESCE(image_id,'*')) WHERE status='OPEN';
```

```mermaid
stateDiagram-v2
    [*] --> PENDING: Bác sĩ tạo ca (Intake)
    PENDING --> IN_PROGRESS: Tải ≥1 ảnh hợp lệ
    IN_PROGRESS --> IN_PROGRESS: Gắn cờ chụp lại / tải ảnh bổ sung (rescan_flags OPEN→RESOLVED)
    IN_PROGRESS --> REVIEWED: Lưu rà soát (mọi ảnh đã review hoặc is_empty_mask)
    REVIEWED --> IN_PROGRESS: Mở lại có lý do (reopen, tăng review_revision)
    REVIEWED --> LOCKED: Khóa lượt khám
    LOCKED --> [*]
```

**Option B (nếu muốn giữ khái niệm):** đổi tên thành `AWAITING_RESCAN` và gán `assignee_id = doctor` — **không khuyến nghị** vì vẫn tạo state chờ không có tác nhân, cần thêm timeout/escape.

## 2.4. Các bước refactor theo thứ tự (cho BA/Dev)

1. **Chốt quyết định**: ADMIN **không** thao tác dữ liệu lâm sàng (tạo ca, predict, review). Ghi vào DEC-009.
2. **Sửa tài liệu**: áp dụng T-01 … T-38; xóa 5 API (049, 050, 114, 115, 116) → còn **119** endpoint (rồi cộng/trừ theo DEF alias/refresh ở Section 3); cập nhật mọi con số "124".
3. **DB migration**: (a) `UPDATE users SET is_active=0, must_change_password=1 WHERE role='TECHNICIAN'` — **không tự chuyển sang DOCTOR** (tránh cấp quyền chẩn đoán cho người không có chức danh); Admin rà soát từng tài khoản; (b) thêm `CHECK` role; (c) tạo `rescan_flags`, chép dữ liệu từ `correction_requests` rồi drop; (d) rà soát `audit_logs.actor_id` cũ giữ nguyên (WORM — không sửa).
4. **Backend**: gỡ router `corrections.py` và nhánh role `TECHNICIAN` trong `require_roles`; thêm 2 route `rescan-flags`; auto-resolve trong `/api/upload`.
5. **Frontend**: bỏ `approval.js` (SCR-008) hoặc thu nhỏ thành filter; ẩn mọi UI chọn "kỹ thuật viên phụ trách"; đổi nhãn nút.
6. **Intake cho Doctor**: SCR-005 phải có thêm bước *bắt buộc* xác nhận "ảnh không chứa PII burned-in" (thay vai trò kiểm tra của KTV).
7. **Test**: thay `test_correction_workflow_lifecycle`, `test_notif_dispatch` ; thêm test "đăng ký không thể tự chọn role ADMIN".

---

# SECTION 3: DANH MỤC LỖI & BẤT THƯỜNG (DEFECT CATALOG)

## 3.0. Rà soát từ chức năng nhỏ nhất: Đăng ký – Đăng nhập – Quên mật khẩu – Phiên (theo yêu cầu bổ sung)

**Kết luận ngắn:** Spec **có nhắc** các chức năng này (FEAT-001..003, FN-001, API-030..040, DB-024..026, SCR-001..003, SCR-012) nhưng **chỉ FN-001 (đăng nhập) được đặc tả thành FN**. Đăng ký, OTP, quên/đặt lại mật khẩu, đổi mật khẩu, đăng xuất, refresh token **không có FN riêng**, không có luồng, không có Given-When-Then, và nhiều con số mâu thuẫn nhau. Bảng dưới là danh sách "cần bổ sung":

| # | Chức năng nền | Hiện trạng trong spec | Cần bổ sung | Defect |
|:--|:---|:---|:---|:---|
| A1 | Đăng nhập | Có FN-001 nhưng sai lệch với §3.12/API-033 | Thống nhất TTL, ngưỡng khóa, mã lỗi, chặn email chưa xác minh | DEF-001..005 |
| A2 | Đăng ký | Chỉ có dòng ma trận + API-036 + UC-002 (không có luồng) | FN-011 đầy đủ: trường, chính sách mật khẩu, chọn cơ sở, **phê duyệt của Admin**, chống tự cấp ADMIN | DEF-006..008 |
| A3 | Xác minh email OTP | DB-024 + API-037/040, không FN, không mã lỗi OTP | FN-012: sinh/gửi/hết hạn/sai quá số lần, mã lỗi, cấu hình SMTP & chế độ offline | DEF-009 |
| A4 | Quên mật khẩu | API-032/038, DB-025; **không có màn hình** | FN-013 + SCR mới, token TTL/một lần, chống dò email, thu hồi phiên sau reset | DEF-010..011 |
| A5 | Đổi mật khẩu | API-030, SCR-012 | FN-014: mật khẩu cũ, chính sách, không trùng N lần gần nhất, thu hồi phiên | DEF-012 |
| A6 | Đổi mật khẩu bắt buộc lần đầu (`#first`) | Nhắc trong FN-001 (dòng 288) nhưng **không có SCR** | SCR mới `#first-login`; token hạn chế (scope) | DEF-013 |
| A7 | Đăng xuất / Refresh / Phiên | API-034/035 không luồng; logout = đăng xuất mọi thiết bị | FN-015: phiên theo thiết bị (`session_id`), xoay vòng refresh token | DEF-014..015 |
| A8 | Khóa/mở tài khoản, tài khoản Admin đầu tiên | `is_active` có; không có luồng bootstrap | Seed Admin đầu tiên, "luôn còn ≥1 Admin", không tự khóa mình | DEF-016 |
| A9 | Hồ sơ cá nhân (SCR-012) | Có màn hình, **không có API cập nhật hồ sơ/avatar** | `PATCH /api/auth/me`, quy tắc avatar | DEF-017 |
| A10 | Lưu token ở client | `localStorage` + CSP cho phép `unsafe-inline` | Chuyển cookie HttpOnly hoặc siết CSP | DEF-018 |
| A11 | Đa người dùng trên cùng trình duyệt | Token chung `localStorage` giữa các tab | Tách theo tab (sessionStorage) / chặn đăng nhập chéo | DEF-019 |
| A12 | Audit cho vòng đời tài khoản | Thiếu 9+ loại sự kiện | Bổ sung catalog | DEF-020 |
| A13 | Chính sách mật khẩu, băm, lưu vết | "PBKDF2/Argon2/Bcrypt" mơ hồ; không độ dài tối thiểu | Chốt thuật toán + tham số + policy | DEF-021 |
| A14 | Danh sách người dùng `GET /api/auth/users` | Không nêu phân quyền | Giới hạn theo vai trò/cơ sở, che email | DEF-022 |

### Đề xuất FN bổ sung (drop-in thêm vào §3.4)

| Mã mới | Tên | Actor | Ghi chú tóm tắt |
|:---|:---|:---|:---|
| **FN-011** | Đăng ký tài khoản bác sĩ | Khách (chưa đăng nhập) | Tạo `users` với `role=DOCTOR`, `is_active=false`, `approval_status=PENDING`; gửi OTP |
| **FN-012** | Xác minh email OTP | Khách | 6 số, TTL 10 phút, sai tối đa 5, gửi lại tối đa 3 (cách nhau ≥60 s) |
| **FN-013** | Quên & đặt lại mật khẩu | Khách | Phản hồi trung tính; token một lần TTL 30 phút; thu hồi mọi phiên |
| **FN-014** | Đổi mật khẩu | Doctor/Admin | Cần mật khẩu hiện tại; policy; thu hồi phiên khác |
| **FN-015** | Phiên: đăng xuất & làm mới token | Doctor/Admin | Phiên theo `session_id`; refresh xoay vòng, phát hiện tái sử dụng |
| **FN-016** | Duyệt/khóa/mở tài khoản & reset do Admin | Admin | Duyệt đăng ký, gán cơ sở, mật khẩu tạm dùng một lần |
> Lưu ý đánh số: RTM hiện đã dùng nhãn `FN-012`, `FN-015`, `FN-017` cho nội dung khác (xem DEF-059). Phải **đánh số lại RTM** cùng lúc.

---

## 3.1. Nhóm A — Xác thực, đăng ký, quên mật khẩu, phiên

### DEF-001 — TTL của token mâu thuẫn ba nơi
- **Category**: NFR & Security · **Ref**: FEAT-001 (dòng 234), FN-001 bước 6 & AC (283, 295) ↔ API-033 (1639) ↔ §3.12.1 (1852-1853) · **Severity**: `[HIGH]` · **Perspective**: Dev, QA, BA
- **Mô tả**: FN-001: JWT sống **8 giờ**, không nhắc refresh token. API-033: `expires_in: 3600` kèm `refresh_token`. §3.12.1: access **60 phút**, refresh **7 ngày**. QA không thể viết test; Dev không biết cấp bao nhiêu.
- **Sửa**: Chốt một bộ số (đề xuất cho workstation lâm sàng): access 30 phút, idle timeout 15 phút, refresh 8 giờ (hết ca) trượt, tuyệt đối 12 giờ. Thay FN-001 bước 6-8 và AC:
  > *Then*: HTTP 200, `access_token` (`exp` = +30 phút), `refresh_token` (+8 giờ, xoay vòng), `user.role = DOCTOR`, audit `AUTH_LOGIN_SUCCESS`.

### DEF-002 — Ngưỡng khóa đăng nhập: 30 lần vs 5 lần
- **Category**: NFR & Security · **Ref**: FN-001 bước 2 (279) ↔ §3.12.3 (1888), API-033 (1654), ERR-014 (1990) · **Severity**: `[HIGH]` · **Perspective**: Dev, QA, Security
- **Mô tả**: FN-001 nói quá **30** lần → 429; ba nơi còn lại nói **5 lần/15 phút**. Test `test_auth_brute_force_lock` không có ngưỡng chuẩn. Ngoài ra "cửa sổ thời gian" của FN-001 không có giá trị.
- **Sửa**: FN-001 bước 2:
  > Hệ thống tra `auth_rate_limits` theo `subject_key`. Nếu `attempt_count ≥ 5` trong cửa sổ trượt 15 phút → `429` (`ERR_RATE_LIMIT_EXCEEDED`) + header `Retry-After: <giây còn lại>`; **không** kiểm tra mật khẩu trong thời gian khóa.

### DEF-003 — Khóa theo `IP + Username` trên localhost = khóa nhầm / tấn công từ chối dịch vụ
- **Category**: NFR & Security · **Ref**: DB-026 (1341), §3.12.3 (1887-1888) · **Severity**: `[HIGH]` · **Perspective**: Security, User
- **Mô tả**: Server bind `127.0.0.1` (§3.1.3) nên IP luôn là loopback ⇒ khóa chỉ còn theo username. Bất kỳ ai ngồi tại máy gõ sai 5 lần với username `admin` là **khóa mọi người khỏi tài khoản admin** 15 phút (bác sĩ đồng nghiệp bị chặn cả khi gõ đúng). Spec còn nói "khóa địa chỉ IP **và** tài khoản" nhưng bảng chỉ có một khóa băm.
- **Sửa**: Hai bộ đếm tách biệt: (a) theo `username` — khóa **lũy tiến** (1, 5, 15 phút) nhưng vẫn cho đăng nhập bằng mật khẩu đúng sau CAPTCHA-lite/độ trễ; (b) theo `(client_fingerprint)`. DDL:
  ```sql
  ALTER TABLE auth_rate_limits ADD COLUMN scope VARCHAR(10) NOT NULL DEFAULT 'USER'; -- USER|CLIENT
  ALTER TABLE auth_rate_limits ADD COLUMN locked_until DATETIME NULL;
  CREATE INDEX ix_auth_rl_locked ON auth_rate_limits(locked_until);
  ```
  Thêm job dọn bản ghi cũ (DEF-055).

### DEF-004 — Đăng nhập bằng email nhưng ràng buộc `username` ≤ 50 ký tự, không khoảng trắng, phân biệt hoa/thường
- **Category**: Functional Logic · **Ref**: FN-001 đầu vào (275) & bước 3 (280), DB-013 (1100-1101) · **Severity**: `[MEDIUM]` · **Perspective**: BA, QA, User
- **Mô tả**: Bước 3 cho phép khớp `username` **hoặc email**, nhưng trường nhập giới hạn 50 ký tự (email tới 254, DB-013) ⇒ email dài bị 422 trước khi tới logic. "Phân biệt hoa thường" cho username nhưng không nêu cho email ⇒ `Dung@x.vn` vs `dung@x.vn` tạo hai tài khoản hoặc bị từ chối ngẫu nhiên; `Bs.Huong` và `bs.huong` là hai tài khoản gây nhầm lẫn trong audit lâm sàng.
- **Sửa**: Đổi trường thành `identifier` (3–254). Chuẩn hóa `lower()`+NFC khi lưu & so khớp; unique index trên cột chuẩn hóa:
  ```sql
  ALTER TABLE users ADD COLUMN username_norm VARCHAR(50) NOT NULL;
  ALTER TABLE users ADD COLUMN email_norm    VARCHAR(254) NULL;
  CREATE UNIQUE INDEX uq_users_username_norm ON users(username_norm);
  CREATE UNIQUE INDEX uq_users_email_norm    ON users(email_norm) WHERE email_norm IS NOT NULL;
  ```

### DEF-005 — Luồng ngoại lệ đăng nhập mâu thuẫn mã lỗi; lộ trạng thái tài khoản; thiếu nhánh "email chưa xác minh/chờ duyệt"
- **Category**: API Contract · **Ref**: FN-001 (272, 291) ↔ API-033 (1653) ↔ ERR-005/006 · **Severity**: `[HIGH]` · **Perspective**: Dev, QA, Security
- **Mô tả**: FN-001: tài khoản khóa → **403** + thông điệp riêng; API-033: sai mật khẩu **hoặc** tài khoản khóa → **401**. Tiền điều kiện FN-001 nói `email_verified=True` nhưng **không có bước nào kiểm tra** và không có mã lỗi cho "chưa xác minh" hoặc "chờ Admin duyệt". Thứ tự kiểm tra (mật khẩu trước, `is_active` sau) cho phép người biết mật khẩu cũ dò được trạng thái khóa; đồng thời bước ghi `attempt_count` khi sai không nêu có reset khi đúng.
- **Sửa**: Thêm bước & mã lỗi:
  | Điều kiện (sau khi mật khẩu **đúng**) | HTTP | Business code |
  |:---|:---:|:---|
  | `email_verified = false` | 403 | `ERR_EMAIL_NOT_VERIFIED` (kèm gợi ý resend) |
  | `approval_status = PENDING` | 403 | `ERR_ACCOUNT_PENDING_APPROVAL` |
  | `is_active = false` | 403 | `ERR_ACCOUNT_DISABLED` |
  | Sai danh tính / mật khẩu (kể cả user không tồn tại) | 401 | `ERR_AUTH_CREDENTIALS_FAILED` (thời gian phản hồi hằng định, vẫn chạy băm giả) |
  Bước cuối đăng nhập thành công: `attempt_count = 0`, ghi `last_login_at`.

### DEF-006 — Đăng ký công khai: ma trận cho phép cả `ADMIN`/`TECHNICIAN` tự đăng ký; không có phê duyệt, không chọn cơ sở
- **Category**: RBAC & Actor Model · **Ref**: §3.2.3 (195), FEAT-002 (235), UC-002 (558), SCR-002 (817), API-036 (1449), DB-013 · **Severity**: `[BLOCKER]` · **Perspective**: Security, PO, BA
- **Mô tả**: (1) Hàng "Đăng ký tài khoản công khai" có **C cho cả ba vai trò** — tức đường dẫn tự đăng ký có thể tạo `ADMIN`. (2) `RegisterRequest` không được định nghĩa: không rõ có trường `role` (mass-assignment) hay không. (3) Người tự đăng ký xác minh email xong là **được xem dữ liệu bệnh nhân** của một cơ sở nào đó — nhưng `users.facility_id` nullable và form không có trường cơ sở ⇒ hoặc bác sĩ lạ thấy mọi ca, hoặc không thấy gì (404 toàn bộ). (4) Không có bước Admin xác nhận chứng chỉ hành nghề. Với ứng dụng y tế đây là vi phạm kiểm soát truy cập cơ bản.
- **Sửa** (thay FEAT-002 + thêm FN-011):
  - `RegisterRequest` (Pydantic, `extra='forbid'`):
    ```python
    class RegisterRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")
        username: constr(pattern=r"^[a-z0-9._-]{3,50}$")
        email: EmailStr
        password: SecretStr            # policy DEF-021
        full_name: constr(min_length=2, max_length=100)
        facility_code: constr(min_length=1, max_length=32)   # phải tồn tại & is_active
        department: constr(max_length=100) | None = None
        license_no: constr(max_length=40) | None = None      # số CCHN, lưu như dữ liệu nghề nghiệp, không phải PHI bệnh nhân
        accept_ruo_notice: Literal[True]                    # xác nhận hiểu phạm vi RUO
    ```
  - Server **ép** `role='DOCTOR'`, `is_global_admin=false`, `approval_status='PENDING'`, `is_active=false`.
  - Luồng: Đăng ký → 202 → OTP → email xác minh → Admin của đúng cơ sở duyệt (`FN-016`) → `is_active=true` → thông báo.
  - Ma trận §3.2.3 hàng đăng ký: DOCTOR = "C (khách)", ADMIN = `-`.
  - DDL: `ALTER TABLE users ADD COLUMN approval_status VARCHAR(12) NOT NULL DEFAULT 'APPROVED' CHECK (approval_status IN ('PENDING','APPROVED','REJECTED')), ADD approved_by VARCHAR(36), ADD approved_at DATETIME, ADD license_no VARCHAR(40);`
  - Trong môi trường **không có SMTP** (xem DEF-009), cho phép cấu hình `APP_SELF_REGISTRATION=off` → chỉ Admin tạo tài khoản.

### DEF-007 — Chống liệt kê tài khoản & đăng ký trùng
- **Category**: NFR & Security · **Ref**: API-036 (202), API-037, DB-013 (`username`/`email` UQ), DB-024 (`email` UQ) · **Severity**: `[MEDIUM]` · **Perspective**: Security, QA
- **Mô tả**: Không nêu phản hồi khi username/email đã tồn tại. Mặc định (409) cho phép dò email nào đã đăng ký. `email_verification_challenges.email` UNIQUE nghĩa là đăng ký lại sau khi hết hạn OTP hoặc khi có bản ghi cũ sẽ vi phạm unique ⇒ 500.
- **Sửa**: Email trùng → vẫn trả `202` với nội dung trung tính ("Nếu email hợp lệ, bạn sẽ nhận hướng dẫn"), gửi mail "đã có tài khoản" cho chủ email. Username trùng → `409 ERR_USERNAME_TAKEN` (chấp nhận, vì username không bí mật). DB-024: dùng `UPSERT` (`ON CONFLICT(email) DO UPDATE`) và đặt `user_id` thay `email` làm khóa tự nhiên:
  ```sql
  ALTER TABLE email_verification_challenges ADD COLUMN user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE;
  ```

### DEF-008 — Đăng ký tạo tài khoản "ma": không dọn tài khoản chưa xác minh
- **Category**: DB Schema & Integrity · **Ref**: DB-013 `email_verified`, DB-024, §3.11.3 (không có job) · **Severity**: `[LOW]` · **Perspective**: Dev, DBA
- **Mô tả**: Không có job xóa tài khoản `email_verified=false` quá hạn ⇒ chiếm `username`, rác bảng `users`, tấn công chiếm tên (squatting) `bs.huong`.
- **Sửa**: Thêm `JOB-005 UNVERIFIED_ACCOUNT_PURGE` (hằng ngày, xóa bản ghi chưa xác minh > 48 giờ) và `JOB-006 AUTH_TABLE_CLEANUP` (xóa `auth_rate_limits` quá cửa sổ, `consumed_password_reset_tokens` quá TTL token, `email_verification_challenges` hết hạn).

### DEF-009 — OTP email: không có cấu hình SMTP trong hệ thống "Localhost Standalone"; OTP băm không muối; thiếu mã lỗi
- **Category**: NFR & Security / Functional Logic · **Ref**: FEAT-002, DB-024 (1312-1321), §3.1.3, §3.14.2 · **Severity**: `[HIGH]` · **Perspective**: Dev, QA, Security, PO
- **Mô tả**:
  1. Kiến trúc là hệ thống cục bộ không Docker, không dịch vụ ngoài; **không có cấu hình SMTP, mẫu thư, hàng đợi gửi, cách xử lý khi mất mạng**. Máy phòng đọc ảnh bệnh viện thường chặn SMTP ra ngoài ⇒ OTP không bao giờ tới ⇒ không ai đăng ký được.
  2. `code_digest = SHA-256(mã 6 số)`: chỉ 10⁶ khả năng, ai có bản sao DB brute-force trong giây lát.
  3. Quy tắc "sai tối đa 5", "gửi lại tối đa 3" có trong DB nhưng **không có hành vi khi vượt** và **không có mã lỗi** (`ERR-001..020` không có OTP sai/hết hạn/vượt số lần).
  4. `last_sent_at` có nhưng không có khoảng chờ tối thiểu giữa hai lần gửi lại.
- **Sửa**:
  - Thêm §3.12.5 "Cấu hình thư": `APP_SMTP_HOST/PORT/TLS/USER/PASSWORD`, `APP_MAIL_FROM`; kiểm tra khi khởi động; nếu không có → tự động `APP_SELF_REGISTRATION=off` và UI SCR-002 hiển thị "Liên hệ quản trị viên".
  - `code_digest = HMAC-SHA256(APP_OTP_PEPPER, user_id || code)`; so sánh `hmac.compare_digest`.
  - Mã lỗi mới: `ERR_OTP_INVALID` (400, còn `{remaining}` lần), `ERR_OTP_EXPIRED` (410), `ERR_OTP_ATTEMPTS_EXCEEDED` (429 — khóa challenge 15 phút), `ERR_OTP_RESEND_TOO_SOON` (429, `Retry-After`), `ERR_OTP_RESEND_LIMIT` (429).
  - Ràng buộc: TTL **10 phút** (spec hiện 15), gửi lại cách ≥ 60 s; vượt giới hạn → vô hiệu challenge, người dùng phải bắt đầu lại.

### DEF-010 — Quên mật khẩu: không có màn hình, không có luồng, không phản hồi trung tính, không TTL token
- **Category**: Functional Logic / NFR & Security · **Ref**: §3.2.3 (198), FEAT-003 (236), API-032 & API-038 (1445, 1451), DB-025 (1325-1332), §3.8.1 (816-827) · **Severity**: `[BLOCKER]` · **Perspective**: User, BA, Dev, Security
- **Mô tả**: (1) **SCR-001..012 không có màn hình Quên mật khẩu hoặc Đặt lại mật khẩu** ⇒ chức năng không thể dùng được trên UI. (2) Không có FN: không nêu định dạng token (DB-025 có `token_id` ⇒ ngầm là JWT, nhưng `FEAT-003` nói "mã token xác thực an toàn"), TTL, kênh gửi (email, nhưng xem DEF-009), phản hồi khi email không tồn tại (`API-032` trả 200 nhưng không nói gì thêm — tốt nếu trung tính, nhưng không được cam kết), giới hạn tần suất yêu cầu (spam email/khóa tài khoản người khác). (3) `consumed_password_reset_tokens` lưu `username` thay vì `user_id` và **không có `expires_at`** ⇒ không dọn được, và không biết giữ bao lâu. (4) Sau `reset-password`, §3.12.1 chỉ bump `token_version` ở **logout / change-password / khóa** — **không liệt kê reset-password** ⇒ kẻ chiếm phiên cũ vẫn còn token hợp lệ sau khi nạn nhân đặt lại mật khẩu. (5) Tài khoản `ADMIN` có thể bị chiếm qua email bị lộ.
- **Sửa**: Thêm **FN-013** và 2 màn hình mới:

  | Screen | Route | Quyền |
  |:---|:---|:---:|
  | **SCR-013** Quên mật khẩu | `/#forgot-password` | Public |
  | **SCR-014** Đặt lại mật khẩu | `/#reset-password` (token trong **fragment**, không trong query/log) | Public |

  **FN-013 (rút gọn)**:
  1. `POST /api/auth/forgot-password {identifier}` → **luôn 202** với cùng nội dung & cùng thời gian phản hồi; nếu tồn tại tài khoản `is_active` có email đã xác minh thì tạo token.
  2. Token: ngẫu nhiên 256-bit (`secrets.token_urlsafe(32)`), lưu **digest**, TTL **30 phút**, **dùng một lần**, tối đa 3 yêu cầu/giờ/tài khoản.
  3. `POST /api/auth/reset-password {token, new_password}` → kiểm policy → cập nhật `password_hash` → `token_version += 1` (thu hồi mọi phiên) → `must_change_password=false` → xóa `auth_rate_limits` của tài khoản → audit `AUTH_PASSWORD_RESET` → gửi mail thông báo "mật khẩu vừa được đổi".
  4. Tài khoản `ADMIN`: **không** cho reset qua email; chỉ Admin khác (hoặc thao tác tại máy chủ bằng CLI `reset-admin`) — ghi vào spec.

  DDL thay DB-025:
  ```sql
  CREATE TABLE password_reset_tokens (
    id          VARCHAR(36) PRIMARY KEY,
    user_id     VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_digest VARCHAR(64) NOT NULL UNIQUE,   -- HMAC-SHA256
    expires_at  DATETIME NOT NULL,
    consumed_at DATETIME NULL,
    requested_ip VARCHAR(45) NULL,
    created_at  DATETIME NOT NULL
  );
  CREATE INDEX ix_prt_user ON password_reset_tokens(user_id, created_at);
  CREATE INDEX ix_prt_exp  ON password_reset_tokens(expires_at);
  ```
  Given-When-Then: *Given* token hợp lệ chưa dùng; *When* gửi `reset-password` hai lần liên tiếp; *Then* lần 1 → 200 và mọi JWT cũ → 401; lần 2 → 400 `ERR_RESET_TOKEN_INVALID`.

### DEF-011 — Admin đặt lại mật khẩu (API-029): thiếu quy tắc mật khẩu tạm
- **Category**: Functional Logic · **Ref**: API-029 (1587), FEAT-023 (256), DB-013 `must_change_password` · **Severity**: `[MEDIUM]` · **Perspective**: Security, BA
- **Mô tả**: Không nêu: Admin tự nhập mật khẩu hay hệ thống sinh; Admin có thấy được mật khẩu không; mật khẩu tạm có hạn không; có thu hồi phiên của người bị reset không; Admin có được reset mật khẩu của Admin khác không.
- **Sửa**: Hệ thống sinh mật khẩu tạm 14 ký tự, **hiển thị một lần**, TTL 24 giờ (`temp_password_expires_at`), set `must_change_password=true`, `token_version += 1`, audit `AUTH_PASSWORD_ADMIN_RESET` (ghi `target_user_id`, **không** ghi mật khẩu). Admin không reset được chính mình qua API này (dùng change-password).

### DEF-012 — Đổi mật khẩu cá nhân: thiếu mật khẩu cũ, policy, tác động lên phiên hiện tại
- **Category**: Functional Logic · **Ref**: API-030 (1443), FEAT-003, §3.12.1 (1856) · **Severity**: `[MEDIUM]` · **Perspective**: Dev, QA
- **Mô tả**: `ChangePasswordRequest` không được định nghĩa. §3.12.1 nói đổi mật khẩu tăng `token_version` ⇒ **chính token đang dùng bị vô hiệu ngay**, người dùng bị văng ra giữa lúc đổi và **mất công việc chưa lưu (lease, mask đang vẽ)**. Không nói có cấp token mới trong response không.
- **Sửa**:
  ```python
  class ChangePasswordRequest(BaseModel):
      model_config = ConfigDict(extra="forbid")
      current_password: SecretStr
      new_password: SecretStr   # policy; != current; không nằm trong 5 mật khẩu gần nhất
  ```
  Response 200 trả **cặp token mới** (đã bump version) để phiên hiện tại tiếp tục; các phiên khác bị thu hồi. Client phải gọi `flush draft` (lưu bản nháp offline) trước khi đổi.

### DEF-013 — Màn hình `#first` (đổi mật khẩu bắt buộc) tồn tại trong luồng nhưng không có trong SCR; "token tạm thời" không định nghĩa
- **Category**: UI-UX Micro-Flow / API Contract · **Ref**: FN-001 (288), §3.8.1 · **Severity**: `[HIGH]` · **Perspective**: Dev, QA, Security
- **Mô tả**: FN-001 nói cấp "token tạm thời" rồi chuyển tới `#first`, nhưng (a) không có SCR, (b) "token tạm" không có `scope`/TTL ⇒ nếu giống token thường, người dùng có thể **bỏ qua `#first` bằng cách gọi API trực tiếp** (frontend-only enforcement).
- **Sửa**: Thêm **SCR-015** `/#first-login`. Token có claim `scope: "password_change_only"`, TTL 10 phút; middleware trả `403 ERR_PASSWORD_CHANGE_REQUIRED` cho **mọi** endpoint ngoài `change-password`, `logout`, `current-user`.

### DEF-014 — "Stateless JWT" nhưng kiểm DB mỗi request; logout = đăng xuất mọi thiết bị/tab
- **Category**: NFR & Security / Functional Logic · **Ref**: §3.12.1 (1849, 1855-1857), API-034 · **Severity**: `[HIGH]` · **Perspective**: Dev, User, Architect
- **Mô tả**: (1) So sánh `token_version` với `users` buộc đọc DB mỗi request ⇒ không còn là stateless (mô tả sai, ảnh hưởng NFR-005 p95 ≤ 100 ms nếu không cache). (2) `token_version` là **một số cho cả user**: đăng xuất ở tab/máy A làm vô hiệu phiên ở tab B của chính bác sĩ đó, hoặc khi Admin khóa; bác sĩ đang vẽ mask dở ở tab B bị 401 giữa lúc "Lưu Rà Soát" ⇒ **mất công việc lâm sàng**. (3) So sánh `payload.iat < tokens_revoked_at` có độ phân giải giây ⇒ token cấp cùng giây với thời điểm thu hồi có thể bị từ chối nhầm hoặc lọt.
- **Sửa**: Đổi tên mô hình thành "JWT + kiểm tra thu hồi" và dùng **phiên theo thiết bị**:
  ```sql
  CREATE TABLE auth_sessions (
    id            VARCHAR(36) PRIMARY KEY,           -- = claim `sid`
    user_id       VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    refresh_digest VARCHAR(64) NOT NULL UNIQUE,
    created_at    DATETIME NOT NULL,
    last_seen_at  DATETIME NOT NULL,
    expires_at    DATETIME NOT NULL,
    revoked_at    DATETIME NULL,
    user_agent    VARCHAR(200) NULL
  );
  CREATE INDEX ix_sessions_user ON auth_sessions(user_id, revoked_at);
  ```
  Logout thu hồi **một** `sid`; đổi mật khẩu/reset/khóa mới tăng `token_version` (thu hồi tất cả). Cache `token_version` trong bộ nhớ 5 giây (có invalidation khi bump). Có nút "Đăng xuất mọi thiết bị" ở SCR-012.

### DEF-015 — Refresh token: không có hợp đồng
- **Category**: API Contract · **Ref**: API-035 (1448), API-033 response (1640) · **Severity**: `[HIGH]` · **Perspective**: Dev, Security
- **Mô tả**: `POST /api/auth/refresh` có tham số `Authorization` và **không có body**: không rõ gửi *refresh token* trong header Bearer hay access token đã hết hạn. Không nêu xoay vòng (rotation), phát hiện tái sử dụng (reuse detection), nơi lưu refresh token ở client. Refresh 7 ngày lưu `localStorage` = rủi ro cao.
- **Sửa**: Hợp đồng đề xuất:
  - Request: `POST /api/auth/refresh` body `{ "refresh_token": "..." }` (hoặc cookie HttpOnly — DEF-018).
  - Response 200: cặp token mới; refresh cũ bị đánh dấu đã dùng. Nếu refresh cũ bị gửi lại ⇒ thu hồi **toàn bộ** `auth_sessions` của user, audit `AUTH_REFRESH_REUSE_DETECTED` (WARNING).
  - Lỗi: `401 ERR_AUTH_INVALID_TOKEN` (phiên đã thu hồi/hết hạn).

### DEF-016 — Không có quy trình tạo Admin đầu tiên, không bảo vệ "Admin cuối cùng"
- **Category**: RBAC & Actor Model · **Ref**: FN-001 AC (293: tài khoản `demo.doctor` / `DemoDoctor@2026!`), §3.2.1 ACT-03, API-026/027/028 · **Severity**: `[HIGH]` · **Perspective**: Security, Dev, PO
- **Mô tả**: Spec chỉ nêu tài khoản demo với **mật khẩu cố định ghi trong tài liệu**. Không có: cách tạo Admin đầu tiên khi cài mới (hệ thống chỉ cho Admin tạo user, nhưng chưa có Admin), bắt buộc đổi mật khẩu mặc định, quy tắc "không xóa/hạ quyền/khóa Admin cuối cùng", Admin tự khóa mình.
- **Sửa**: (1) CLI `python -m app.cli create-admin` chạy tại máy chủ, sinh mật khẩu ngẫu nhiên in một lần, `must_change_password=true`. (2) Dữ liệu demo chỉ nạp khi `APP_ENV=demo`; không viết mật khẩu thật trong AC (dùng `<DEMO_PASSWORD_FROM_ENV>`). (3) Quy tắc BR-011: *Mọi thao tác `DELETE/PATCH role/is_active=false` lên user phải bị từ chối `409 ERR_LAST_ADMIN` nếu sau thao tác không còn Admin `is_active`.* (4) Đổi `DELETE /api/admin/users/{id}` thành **vô hiệu hóa mềm** (xem DEF-040).

### DEF-017 — SCR-012 "Hồ sơ cá nhân" không có API cập nhật hồ sơ/avatar
- **Category**: API Contract / UI-UX Micro-Flow · **Ref**: SCR-012 (827), DB-013 `avatar`, `title`, `department` · **Severity**: `[MEDIUM]` · **Perspective**: Dev, QA
- **Mô tả**: Chỉ có `GET /api/auth/current-user` và `change-password`. Không có `PATCH /api/auth/me`, không có upload avatar nhưng DB có `avatar VARCHAR(255)` (đường dẫn) ⇒ nếu sau này làm, đây là điểm path traversal/stored XSS (tên tệp). Thông tin chuyên khoa (SCR-012) không sửa được.
- **Sửa**: Thêm `PATCH /api/auth/me` (chỉ `full_name`, `title`, `department`, `phone`, `avatar_id`); avatar lưu theo UUID, whitelist PNG/JPEG ≤ 512 KB, không dùng tên tệp người dùng. Quyền đổi `role`, `facility_id`, `email` (cần xác minh lại) **không** nằm ở đây.

### DEF-018 — Token lưu `localStorage` trong khi CSP cho phép `script-src 'unsafe-inline'`
- **Category**: NFR & Security · **Ref**: §3.2.4 mục 1 (223), FN-001 bước 9 (286), §3.12.3 CSP (1882) · **Severity**: `[HIGH]` · **Perspective**: Security
- **Mô tả**: Bất kỳ XSS nào (ghi chú lâm sàng, tên bệnh nhân hiển thị lại, tên tệp) đọc được `localStorage` và lấy cả access lẫn refresh token. CSP `'unsafe-inline'` vô hiệu hóa lớp phòng thủ chính. Mục 3.12.3-3 nói "làm sạch thẻ HTML" ở Pydantic — **làm sạch lúc ghi** không thay thế mã hóa đầu ra lúc hiển thị.
- **Sửa**: (a) Refresh token → cookie `HttpOnly; SameSite=Strict; Path=/api/auth`; access token chỉ giữ trong bộ nhớ JS. (b) CSP: bỏ `'unsafe-inline'` cho `script-src`, dùng nonce/hash; thêm `object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'`. (c) Quy tắc UI: chỉ dùng `textContent`, cấm `innerHTML` với dữ liệu người dùng (thêm vào NFR-013 và test tĩnh ESLint).

### DEF-019 — Hai bác sĩ trên cùng trình duyệt ghi đè token của nhau (localStorage dùng chung giữa các tab)
- **Category**: UI-UX Micro-Flow / Security · **Ref**: FN-001 bước 9, FN-004 AC (386-388: "Bác sĩ B mở ca trên máy khác" — xem DEF-023), BR-004 · **Severity**: `[HIGH]` · **Perspective**: User, QA, Security
- **Mô tả**: Hệ thống dùng chung (phòng đọc ảnh): BS A đăng nhập tab 1; BS B mở tab 2 và đăng nhập ⇒ `localStorage.token` bị ghi đè ⇒ tab 1 (đang có lease của A) từ lúc đó gửi request **bằng danh tính B** với `X-Case-Lease-Token` của A. Server thấy `owner_user_id ≠ B` → lỗi, hoặc tệ hơn nếu BS B mở cùng ca, B bị coi là "cùng người dùng" khi so khớp theo token. Audit ghi sai người ký duyệt (`reviews.doctor_id`) — **hậu quả pháp lý y khoa**.
- **Sửa**: Token lưu `sessionStorage` (theo tab) + sự kiện `storage`/`BroadcastChannel` cảnh báo khi phát hiện đăng nhập khác trong cùng origin; ghi `sid` vào mỗi request và server từ chối khi `sid` ≠ `sid` của lease (`ERR_SESSION_MISMATCH`). Thêm cột `case_leases.session_id`.

### DEF-020 — Catalog audit thiếu toàn bộ vòng đời tài khoản; tên hành động không khớp giữa các mục
- **Category**: NFR & Security · **Ref**: §3.12.4 (1898-1919) ↔ FN-002 bước 4 (`CREATE_STUDY`) ↔ DB-012 (`LOGIN/CREATE/UPDATE/DELETE`, `SAVE_REVIEW`) ↔ §3.2.4 mục 3 (cảnh báo an ninh) · **Severity**: `[MEDIUM]` · **Perspective**: BA, Security, QA
- **Mô tả**: Tiêu đề "18 hành động bắt buộc" nhưng **thiếu**: `AUTH_REGISTER`, `AUTH_EMAIL_VERIFY`, `AUTH_PASSWORD_RESET_REQUEST/COMPLETE/ADMIN_RESET`, `AUTH_TOKEN_REFRESH_REUSE`, `USER_CREATE/UPDATE/DISABLE/ROLE_CHANGE`, `USER_APPROVE`, `MODEL_REGISTER/ACTIVATE/DELETE`, `BACKUP_CREATE`, `CASE_LEASE_RELEASE/EXPIRED/STOLEN`, `ACCESS_DENIED_CROSS_FACILITY` (mà §3.2.4 yêu cầu ghi), `RESCAN_FLAG_*`, `CASE_LOCK/UNLOCK`. FN-002 dùng `CREATE_STUDY` còn catalog là `CASE_CREATE`; DB-012 ví dụ `SAVE_REVIEW` còn catalog `REVIEW_SUBMISSION`.
- **Sửa**: Một bảng enum duy nhất `AuditAction` làm nguồn chân lý; thêm `CHECK (action_type IN (...))` hoặc bảng tham chiếu; FN/DB chỉ trích dẫn tên trong enum. Thêm cột `severity`, `request_id`, `session_id`, `facility_id` vào `audit_logs`.

### DEF-021 — Chính sách mật khẩu & thuật toán băm không được chốt
- **Category**: NFR & Security · **Ref**: FN-001 bước 4 (281: "PBKDF2 / Argon2 / Bcrypt"), API-033 (1625: bcrypt), DB-013 (`password_hash` 255; ví dụ `$2b$12$`), FN-001 `password` 1–256 · **Severity**: `[HIGH]` · **Perspective**: Security, Dev, QA
- **Mô tả**: Ba thuật toán "hoặc" ⇒ không kiểm thử được. bcrypt **cắt ở 72 byte** nhưng form nhận tới 256 ký tự ⇒ hai mật khẩu dài khác nhau có thể trùng hash. Không có: độ dài tối thiểu, độ phức tạp, danh sách mật khẩu phổ biến, chống dùng lại, hết hạn định kỳ (FEAT-003 nói "đổi định kỳ" nhưng DB-013 không có `password_changed_at`). Ràng buộc đăng nhập `password` 1–256 cho phép tạo mật khẩu 1 ký tự nếu dùng chung schema.
- **Sửa**: Chốt **Argon2id** (`time_cost=3, memory_cost=64MiB, parallelism=1`), tự động *rehash* khi đăng nhập nếu tham số cũ. Policy: ≥ 12 ký tự, ≤ 128, không nằm trong top-10k mật khẩu phổ biến, không chứa username/email, không trùng 5 mật khẩu gần nhất (bảng `password_history`), hết hạn 180 ngày (`password_changed_at`). Login chỉ giới hạn độ dài (≤ 128) chứ không áp policy.
  ```sql
  ALTER TABLE users ADD COLUMN password_changed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP;
  CREATE TABLE password_history(user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    password_hash VARCHAR(255) NOT NULL, created_at DATETIME NOT NULL);
  ```

### DEF-022 — `GET /api/auth/users` không có phân quyền: lộ danh sách người dùng mọi cơ sở
- **Category**: RBAC & Actor Model · **Ref**: API-039 (1452) ↔ API-026..029 (nhóm admin) · **Severity**: `[HIGH]` · **Perspective**: Security, BA
- **Mô tả**: Endpoint nằm ở nhóm *Authentication*, chỉ ghi `Authorization`; hàm `require_roles` không được nêu. Nếu bất kỳ người dùng đã đăng nhập đều gọi được ⇒ lộ username, email, `role`, `facility_id` của mọi người (thông tin để phishing/dò mật khẩu). Cũng trùng chức năng với danh sách người dùng của Admin (không có `GET /api/admin/users`!).
- **Sửa**: Chuyển thành `GET /api/admin/users` (ADMIN, lọc theo cơ sở trừ global admin). Với bác sĩ cần chọn người nhận bàn giao (`assign`), cung cấp `GET /api/directory/colleagues` chỉ trả `{id, full_name, title}` cùng cơ sở, `is_active=true`.

---

## 3.2. Nhóm B — Actor/RBAC, chức năng, luồng, state machine

### DEF-023 — Mâu thuẫn kiến trúc: "Localhost 127.0.0.1" nhưng "Bác sĩ B mở ca trên máy khác"
- **Category**: RBAC & Actor Model / State Machine Deadlock · **Ref**: §3.1.3 (133), §1 (49), FN-004 AC (386-388), UC-005, ASM-001 ("mạng nội bộ"), DEC-006 ("Distributed Lock"), NFR-007 · **Severity**: `[BLOCKER]` · **Perspective**: PO, Architect, QA
- **Mô tả**: Uvicorn bind `127.0.0.1:8000` + SQLite file cục bộ ⇒ chỉ người ngồi tại máy đó (nhiều tab/nhiều tài khoản) truy cập được. Tuy nhiên spec dùng "Distributed Case Lease", "bác sĩ B trên máy khác", "mạng nội bộ ổn định". Hai mô hình không cùng tồn tại: nếu đa máy ⇒ phải bind LAN + TLS + CORS + SQLite qua chia sẻ mạng (**không an toàn với WAL**: WAL không hỗ trợ network filesystem). Ảnh hưởng toàn bộ bảo mật (§3.12.3), NFR-009, FN-004.
- **Sửa**: Chốt **DEC-009**: *"Một hệ thống – một tiến trình – nhiều tab/nhiều tài khoản luân phiên. Không truy cập qua mạng."* Sửa FN-004 AC thành: *Given* BS A giữ lease ca 000012 ở tab 1; *When* BS B đăng nhập (cùng máy, phiên khác) và mở ca 000012; *Then* B ở chế độ chỉ đọc… Đổi tên "Distributed" → "Exclusive Case Lease". Thêm ràng buộc khởi động: nếu `APP_HOST ≠ 127.0.0.1` thì từ chối chạy trừ khi `APP_ALLOW_LAN=true` kèm TLS bắt buộc.

### DEF-024 — `ADMIN` được cấp quyền lâm sàng (tạo ca, predict, CDSS, đo, nhận/giao ca) — vi phạm phân tách nhiệm vụ
- **Category**: RBAC & Actor Model · **Ref**: §3.2.3 (199, 202, 205, 207, 211-213), FN-002 (302), FN-005 (395) ↔ chỉ thị 2-Actor ("ADMIN quản trị, không chẩn đoán") · **Severity**: `[HIGH]` · **Perspective**: PO, Security, Clinical
- **Mô tả**: Ma trận cho ADMIN `C` tạo ca, `E` predict, `E` CDSS, `U` tạo yêu cầu sửa (dòng 211 — vô nghĩa). Đồng thời `REVIEW` và `lease` chỉ DOCTOR ⇒ Admin có thể sinh dự đoán AI và đánh giá O-RADS **không để lại người chịu trách nhiệm lâm sàng** và đọc được ảnh (PHI). Chỉ thị dự án: ADMIN không tham gia luồng chẩn đoán.
- **Sửa**: Áp dụng 2.2 (Admin: chỉ siêu dữ liệu, thống kê, cấu hình). Admin xem được `studies` **không kèm ảnh/mask/tên**; `GET /api/images/{id}/source.png` & `mask.png` → `403` cho ADMIN. Sửa `require_roles` tương ứng. Test: `test_admin_cannot_read_image_pixels`.

### DEF-025 — Xóa ca: bác sĩ không tự xóa được ca nhập nhầm; xóa cascade phá chuỗi bằng chứng
- **Category**: Functional Logic / DB Schema & Integrity · **Ref**: §3.2.3 (203), API-045 (1461), §3.9.4 (1401), DB-007..017 `ON DELETE CASCADE`, DB-012 WORM, §3.15.3 FN-017 · **Severity**: `[HIGH]` · **Perspective**: User, Clinical, Security
- **Mô tả**: (1) Khi gộp Technician vào Doctor, người tạo nhầm ca (sai bên, sai bệnh nhân) không có đường sửa — chỉ Admin xóa, mà Admin lại không được xem nội dung (DEF-024). (2) `DELETE` cascade xóa `reviews`, `region_*`, `active_learning_queue` (ground truth đã dùng huấn luyện) — trong khi `region_*` được mô tả là "bất biến" (DB-014..016) và audit "WORM": **bất biến trên giấy nhưng bị cascade xóa**. (3) Trả `200` cho DELETE (nên 204), không nêu điều kiện (ca đã `REVIEWED`/`LOCKED`?).
- **Sửa**: Quy tắc **BR-012**: ca ở `PENDING/IN_PROGRESS` chưa có `reviews` → Doctor tạo ca được **hủy** (soft-delete `deleted_at`, `deleted_by`, `delete_reason`); ca có review → chỉ **void** (đánh dấu `VOIDED`, giữ dữ liệu) bởi Admin kèm lý do; `LOCKED` không xóa. Đổi cascade của bảng bất biến thành `ON DELETE RESTRICT`. Trả `204`.

### DEF-026 — Bộ trạng thái ca khám không thống nhất giữa FN, DB, API và state machine
- **Category**: State Machine Deadlock / DB Schema & Integrity · **Ref**: §3.7.2 (`PENDING, IN_PROGRESS, REVIEWED, CORRECTION_REQUESTED, LOCKED`) ↔ DB-005 `status` (`PENDING, IN_PROGRESS, REVIEWED, LOCKED` — **thiếu `CORRECTION_REQUESTED`**) ↔ API-043 response (`"status":"INTAKE"`, `"review_status":"PENDING"`) ↔ API-090 response (`"status":"ACCEPTED"`, `action:"ACCEPT_WITH_EDIT"`) ↔ FN-007 (`ACCEPTED_RAW/MODIFIED/REJECTED_ALL`) ↔ FN-002 (`PENDING`) · **Severity**: `[BLOCKER]` · **Perspective**: Dev, QA, BA
- **Mô tả**: Ít nhất **3 từ vựng trạng thái** cùng tồn tại (`INTAKE/…`, `PENDING/…`, `ACCEPTED/REJECTED`) và **2 từ vựng hành động** (`ACCEPT_WITH_EDIT` vs `MODIFIED`). `ck_studies_status` (DB-005) không cho phép giá trị mà state machine ghi (`CORRECTION_REQUESTED`) ⇒ INSERT/UPDATE sẽ vi phạm CHECK ngay khi bác sĩ gửi yêu cầu chụp lại. `review_status` xuất hiện ở API nhưng không có cột.
- **Sửa**: Chốt enum duy nhất và dùng ở mọi nơi:
  - `studies.status ∈ {PENDING, IN_PROGRESS, REVIEWED, LOCKED, VOIDED}`
  - `reviews.doctor_action ∈ {ACCEPTED_RAW, MODIFIED, REJECTED_ALL}`
  - Response API-043: `"status":"PENDING"`; API-090: `"doctor_action":"MODIFIED","study_status":"IN_PROGRESS"`; xóa `review_status` và `ACCEPT_WITH_EDIT`.
  - Thêm bảng tham chiếu enum trong §3.9.1 và test hợp đồng JSON-Schema sinh từ Pydantic.

### DEF-027 — Các ngõ cụt (deadlock) của vòng đời ca
- **Category**: State Machine Deadlock · **Ref**: §3.7.2 (785-807), BR-003, BR-010, API-108 · **Severity**: `[HIGH]` · **Perspective**: BA, Clinical, QA
- **Mô tả**: Liệt kê các trạng thái không thoát được:
  1. `LOCKED` là **trạng thái cuối không có `unlock`/`amend`**: một review sai sau khi khóa là vĩnh viễn; không có đường sửa lâm sàng hợp pháp (addendum).
  2. `REVIEWED` chỉ ra được `LOCKED`; không có `reopen` khi bác sĩ phát hiện lỗi.
  3. `PENDING` không có đường **hủy**; ca tạo nhầm không ảnh nằm vĩnh viễn trong worklist.
  4. `Khóa lượt khám` yêu cầu *"toàn bộ các ca trong lượt khám đều đã REVIEWED"*; một ca đang chờ chụp lại (cờ rescan mở) **chặn khóa vĩnh viễn** nếu bệnh nhân không quay lại.
  5. "REVIEWED" xảy ra khi nào trong ca nhiều ảnh? Điều kiện "Có mặt nạ hợp lệ" không nói *tất cả ảnh* hay *ít nhất một*; `BILATERAL` (BR-003) cần cả L và R nhưng không có kiểm tra khi chuyển `REVIEWED`.
  6. Hai khái niệm khóa: `visits.is_locked` (DB-002) và status `LOCKED` của study (DB-005), bảng chuyển trạng thái viết `is_locked = True` cho study nhưng `studies` **không có cột `is_locked`**.
  7. Mất lease khi `IN_PROGRESS` và chủ lease đã nghỉ việc/bị khóa tài khoản ⇒ ca "mồ côi" (`assignee_id` trỏ user bị vô hiệu).
- **Sửa**: Bảng chuyển trạng thái thay thế:

| Từ | Sự kiện | Guard | Đến | Actor | Ghi chú |
|:---|:---|:---|:---|:---:|:---|
| `PENDING` | Tải ảnh hợp lệ đầu tiên | lease hợp lệ | `IN_PROGRESS` | Doctor | |
| `PENDING` | Hủy ca | chưa có ảnh | `VOIDED` | Doctor (người tạo) | `delete_reason` bắt buộc |
| `IN_PROGRESS` | Lưu rà soát | mọi ảnh `active` có review hoặc `is_empty_mask`; nếu `BILATERAL` có đủ L và R | `REVIEWED` | Doctor | |
| `REVIEWED` | Mở lại | lý do ≥ 10 ký tự | `IN_PROGRESS` | Doctor (người duyệt) | `review_revision += 1`, audit `CASE_REOPEN` |
| `REVIEWED` | Khóa lượt khám | mọi ca `REVIEWED`/`VOIDED`; cho phép **bỏ qua** ca có cờ rescan bằng `waive_rescan=true` + lý do | `LOCKED` | Doctor | |
| `LOCKED` | Phụ lục (addendum) | — | `LOCKED` | Doctor | ghi `addenda` mới, không sửa review cũ |
| `LOCKED` | Mở khóa khẩn | `is_global_admin` + lý do | `REVIEWED` | Admin | audit CRITICAL |
| mọi | Chủ ca bị vô hiệu | job `ORPHAN_CASE_REASSIGN` | giữ nguyên, `assignee_id = NULL` | Hệ thống | thông báo nhóm bác sĩ |

### DEF-028 — Logic xác định `doctor_action` thiếu trường hợp biên; phía Client hay Server quyết định?
- **Category**: Functional Logic · **Ref**: FN-007 (459), UC-011 (662-665), BR-008 (775-779), DB-010, DB-011 · **Severity**: `[HIGH]` · **Perspective**: BA, QA, Clinical, AI/Data
- **Mô tả**: (1) FN-007 bước 5: *bác sĩ* "xác định hành động"; UC-011/BR-008: *máy chủ* tự so sánh. Hai nguồn sự thật. (2) Không định nghĩa các biên: mask rỗng **và** AI không dự đoán gì (hoặc chế độ Manual Contouring do AI offline — ERR-017) ⇒ `REJECTED_ALL`? `ACCEPTED_RAW`? Rule chỉ nói "AI có dự đoán". (3) "Khớp 100%" so từng pixel — sai khác **1 pixel** → `MODIFIED` → tràn `active_learning_queue`; không có ngưỡng nhiễu (`mask_diff_ratio` có trong ví dụ DB-011 nhưng không có quy tắc). (4) Chỉ `MODIFIED` vào hàng đợi học; `REJECTED_ALL` (dương tính giả — mẫu giá trị nhất) bị bỏ qua. (5) Với `REJECTED_ALL`, `max_diameter_mm` … là `NOT NULL DEFAULT 0.0` ⇒ giá trị `0.0` lẫn với "không đo". (6) Mask bác sĩ vẽ trong không gian canvas 512×512 nhưng AI mask ở pixel gốc (FN-005 bước 5): so khớp ở không gian nào?
- **Sửa**: Server là nguồn duy nhất. So khớp trên **không gian ảnh gốc**, bằng `mask_sha256` và `dice`:
  ```
  if no_prediction_available:      action = MODIFIED if mask.area>0 else REJECTED_ALL(manual_empty)   # ghi cờ source=MANUAL
  elif mask.area == 0:             action = REJECTED_ALL
  elif dice(mask, ai) >= 0.999:    action = ACCEPTED_RAW            # sai số làm tròn RLE
  else:                            action = MODIFIED
  ```
  Hàng đợi học nhận `MODIFIED` nếu `1-dice ≥ 0.02` **và** `REJECTED_ALL`. Đổi `max_diameter_mm/ortho_diameter_mm/total_area_cm2` thành `NULL` khi mask rỗng; thêm `CHECK (doctor_action='REJECTED_ALL' OR max_diameter_mm IS NOT NULL)`.

### DEF-029 — Mã lỗi/tiêu đề lease mâu thuẫn (403 vs 409, `X-Lease-Token` vs `X-Case-Lease-Token`), API-090 thiếu header
- **Category**: API Contract · **Ref**: FN-004 ngoại lệ (384: 403), BR-004 (766: 403) ↔ UC-011 (675: 409; header `X-Lease-Token` dòng 659), API-089 (1720: 409), ERR-010 (409) ↔ §3.10.1 (`X-Case-Lease-Token`, `X-Case-Page-Instance-Id`) ↔ API-090/091 (1504-1505: chỉ `Authorization`) ↔ API-054/056/057 (không header lease) · **Severity**: `[HIGH]` · **Perspective**: Dev, QA
- **Mô tả**: Cùng một tình huống (thiếu/hết hạn lease) có thể trả **403 hoặc 409**; tên header khác nhau ở hai chỗ; các endpoint **ghi** quan trọng nhất (`review`, `reviews/batch`, `region caliper/cdss`) lại không khai báo header lease trong bảng ⇒ kẻ viết client có thể bỏ qua, server có thể quên kiểm tra.
- **Sửa**: Quy ước: *thiếu header* → `428 Precondition Required` (`ERR_LEASE_TOKEN_REQUIRED`); *token sai/hết hạn/bị chiếm* → `409` (`ERR_CASE_LEASE_CONFLICT` / `ERR_CASE_LEASE_EXPIRED`); *người dùng không phải bác sĩ* → `403`. Thống nhất `X-Case-Lease-Token`. Bảng API: mọi `POST/PUT/PATCH/DELETE` trên `/cases/{id}/**`, `/images/{id}/**`, `/predict`, `/review*`, `/upload`, `/hitl/**` bắt buộc cột `X-Case-Lease-Token` + `X-Case-Page-Instance-Id`.

### DEF-030 — Lease: heartbeat giữ khóa vô hạn, không rõ "cùng người – tab khác", lease hết hạn giữa lúc lưu, tính nguyên tử SQLite
- **Category**: State Machine Deadlock / Functional Logic · **Ref**: FN-004 (378-381), BR-004 (765), DB-007, JOB-002, EVT-NOTIF-05 · **Severity**: `[HIGH]` · **Perspective**: Architect, QA, User
- **Mô tả**:
  1. **Heartbeat 60 s tự gia hạn** ⇒ tab bị bỏ quên/ trình duyệt treo vẫn giữ lease mãi (BR-004 lại nói "gia hạn khi có tương tác người dùng" — hai cơ chế khác nhau). Ca bị khóa vĩnh viễn trong thực tế.
  2. Trường hợp "cùng người dùng, **tab khác**" (cùng `owner_user_id`, `tab_id` khác) không có trong 3 trường hợp của FN-004. Được cướp lease hay bị từ chối? `X-Case-Page-Instance-Id` ngụ ý từ chối nhưng không nêu.
  3. Lease hết hạn **giữa lúc** request `POST /api/review` đang xử lý (kiểm tra ở đầu request, commit sau vài trăm ms) ⇒ ghi đè sau khi người khác đã nhận lease (TOCTOU).
  4. Acquire = đọc-rồi-ghi; SQLite WAL chỉ có **một writer** nhưng hai transaction `DEFERRED` cùng đọc "không có lease" rồi cùng ghi ⇒ một bên `SQLITE_BUSY`/lỗi unique ⇒ trả 500 thay vì 409.
  5. `EVT-NOTIF-05` (cảnh báo sắp hết hạn 2 phút) không có job nào phát ra; heartbeat 60 s khiến lease **không bao giờ** sắp hết hạn.
  6. JOB-002 chạy 60 s/lần nên lease hết hạn vẫn "còn" tới 60 s nếu logic acquire dựa vào sự tồn tại bản ghi thay vì so `expires_at`.
- **Sửa**: (a) Gia hạn chỉ khi có **tương tác thực** (client gửi heartbeat kèm `last_input_at`; server từ chối gia hạn nếu `now - last_input_at > 5 phút`; trần tuyệt đối 60 phút/lần). (b) Cùng người–tab khác: **từ chối** (409 `ERR_LEASE_OTHER_TAB`) trừ khi người dùng bấm "Chiếm quyền" (ghi audit `CASE_LEASE_STOLEN`, tab cũ nhận 409 và chuyển chỉ đọc, bản nháp lưu offline). (c) Mọi endpoint ghi chạy `BEGIN IMMEDIATE`, kiểm lease và `expires_at > now` **trong cùng transaction** với ghi dữ liệu. (d) Acquire dùng `INSERT … ON CONFLICT(study_id) DO UPDATE … WHERE expires_at <= :now OR owner_user_id = :uid AND tab_id = :tab RETURNING *`; 0 dòng ⇒ 409. (e) Cảnh báo hết hạn do **client** tính từ `expires_at` (không cần job); xóa dòng "phát bởi hệ thống" của EVT-05 hoặc chuyển thành sự kiện UI-only.

### DEF-031 — Idempotency-Key chỉ được lưu cho 2/4 thao tác; hành vi khi trùng khóa khác payload không rõ
- **Category**: API Contract · **Ref**: §3.10.1 (1415: "Bắt buộc **hoặc** khuyến nghị"), DB-005 (digest), DB-008 (`upload_idempotency_key_digest` UNIQUE toàn cục), không có cột cho `predict`, `review` · **Severity**: `[MEDIUM]` · **Perspective**: Dev, QA
- **Mô tả**: Header được yêu cầu trên `predict` và `review` nhưng không có nơi lưu kết quả đã xử lý ⇒ gửi lặp `review` do mạng chập chờn tạo **review thứ hai và tăng `review_revision` hai lần**. UNIQUE toàn cục trên digest upload cho phép bác sĩ khác trùng key ngẫu nhiên (xác suất thấp) hoặc dò. Không nêu TTL khóa, không nêu mã khi cùng key khác payload.
- **Sửa**: Bảng chung `idempotency_keys(key_digest PK, user_id, route, request_hash, response_status, response_body, created_at, expires_at)`; cùng key + khác `request_hash` → `422 ERR_IDEMPOTENCY_KEY_REUSED`; cùng key + cùng hash → trả lại phản hồi cũ (kèm header `Idempotent-Replayed: true`). TTL 24 giờ + dọn bởi JOB-006. Khóa phạm vi `(user_id, route, key)`.

### DEF-032 — Upload: giới hạn dung lượng, đường dẫn lưu, mã HTTP, tính trùng lặp không nhất quán
- **Category**: API Contract / DB Schema & Integrity · **Ref**: §3.1.6 (164: 25 MB), FN-003 (344, 358), BR… ↔ NFR-008 (1937: 50 MB, 20 ảnh/lần), ERR-012 (50 MB) ↔ DB-008 `source_content_sha256` **UQ** (1011) vs FN-003 bước 3 (`uq_study_source_content_sha256` — ràng buộc **theo ca**) ↔ FN-003 bước 5 (`data/uploads/<study_id>/<file_hash>.<ext>`), §3.12.2 (`data/images/<study_id>/<image_id>.png`), DB-008 `raw_path` · **Severity**: `[MEDIUM]` · **Perspective**: Dev, QA, BA
- **Mô tả**: 25 MB vs 50 MB; UNIQUE toàn cục chặn hợp lệ việc cùng một ảnh nằm ở hai ca (chụp lại, ca mẫu) và để lộ "ảnh này đã tồn tại ở ca khác" (ERR-002 theo ca nhưng DB toàn cục); hai quy ước đường dẫn; FN-003 nói 200 còn tạo mới nên là `201`; API-095 mô tả `Multipart/JSON` (không thể); NFR-008 "20 ảnh/lần" nhưng API nhận **một** `file`. Quy trình **ngoài phạm vi 16 MP** trả 400 hay 413 không nêu.
- **Sửa**: Chốt `MAX_UPLOAD_BYTES = 26 214 400` (25 MB) — sửa NFR-008, ERR-012. Chỉ mục `UNIQUE(study_id, source_content_sha256)`. Đường dẫn: `data/images/<study_id>/<image_id>.<ext>` (duy nhất một quy ước). `POST /api/upload` → `201` + `Location`. Nếu cần lô 20 ảnh: `POST /api/cases/{id}/images:batch` trả `207 Multi-Status` kèm kết quả từng tệp. Mã: >25 MB → 413 `ERR_FILE_TOO_LARGE`; >16 MP hoặc header hỏng → 400 `ERR_IMAGE_CORRUPTED`/`ERR_IMAGE_TOO_LARGE_PIXELS`; sai MIME/đuôi → 415 `ERR_UNSUPPORTED_MEDIA_TYPE`.

### DEF-033 — Rò PHI qua tệp DICOM gốc, tên tệp, đường dẫn, log
- **Category**: NFR & Security · **Ref**: FN-003 bước 4-5 (lưu tệp DICOM nguyên bản), DB-008 `filename` (ví dụ `ovary_right_01.dcm`), DB-012 `details` ("IP, User-Agent, giá trị trước/sau"), ASM-002 (2080), BR-002, NFR-014 · **Severity**: `[BLOCKER]` · **Perspective**: Security, Compliance, Clinical
- **Mô tả**: (1) DICOM được lưu **nguyên vẹn** (`.dcm`) ⇒ giữ nguyên các thẻ `(0010,0010) PatientName`, `(0010,0020) PatientID`, `(0010,0030) BirthDate`, `(0008,0080) InstitutionName`, `(0008,1070) OperatorsName` … **ngay trên đĩa** — trực tiếp mâu thuẫn BR-002/NFR-014 ("không PHI trên đĩa"). `OperatorsName` còn là chỗ tên KTV bị rò (liên quan chỉ thị gỡ Technician). (2) `images.filename` lưu **tên tệp gốc người dùng** — thường chứa họ tên/mã bệnh án ("NGUYEN_VAN_A_BN123.dcm") và được trả lại qua API + nhật ký. (3) `audit_logs.details` ghi "giá trị trước/sau" có thể chứa `clinical_notes`, tên. (4) ASM-002 giao trách nhiệm xóa burned-in PII cho **kỹ thuật viên** — vai trò bị gỡ ⇒ không còn người chịu trách nhiệm. (5) Lỗi giải mã (ERR-001) có thể ghi tên tệp/stack trace vào log.
- **Sửa**: Đưa vào FN-003 bước "**Khử định danh khi nạp**": (a) chỉ giữ pixel + các thẻ whitelist (`PixelSpacing`, `Rows`, `Columns`, `Modality`, `TransducerType`, `Manufacturer`, `SeriesDescription` đã lọc); xuất **PNG 8-bit + sidecar JSON**, không lưu `.dcm` gốc (hoặc lưu `.dcm` đã scrub theo DICOM PS3.15 Annex E Basic Profile). (b) `images.filename` → `original_filename_hash` (SHA-256) hoặc bỏ; UI hiển thị `Ảnh #n`. (c) Bước UI bắt buộc ở SCR-005: hộp tích "Tôi xác nhận ảnh không chứa thông tin định danh ở góc ảnh" + công cụ che vùng (rectangle mask) trước khi lưu; ghi `images.pii_attested_by/at`. (d) `audit_logs.details` chỉ chứa **trường đã thay đổi (tên trường)** và băm giá trị, không chứa văn bản tự do. (e) Bộ lọc log (`PiiRedactingFilter`) loại tên tệp và `detail` chứa `patient_name`.

### DEF-034 — Mô hình dữ liệu tiếp nhận (Intake) mâu thuẫn: tên bệnh nhân lưu ở đâu? PID đầu vào đâu? `visit` hay `study`?
- **Category**: Functional Logic / DB Schema & Integrity · **Ref**: FN-002 (305-314, bước 3), API-043 (1661-1669), DB-002/003/004/005, BR-001, BR-002, FEAT-004 · **Severity**: `[HIGH]` · **Perspective**: BA, Dev, Compliance
- **Mô tả**:
  1. **Tên bệnh nhân**: API-043 nhận và trả `patient_name` ("Trần Thị Lan" đầy đủ) nhưng `studies` **không có cột** tên; `patient_directory.display_name` "tên viết tắt" (DB-004). Nếu lưu đầy đủ ⇒ vi phạm BR-002; nếu không lưu ⇒ API trả `patient_name` từ đâu? Hai cách dùng mâu thuẫn, ví dụ đầy đủ tên thật trong spec.
  2. **Sinh `anonymized_pid`** (FN-002 bước 3) "bằng HMAC-SHA256" nhưng form **không có ô nhập PID/MRN** ⇒ HMAC của cái gì? Nếu băm tên ⇒ yếu (từ điển tên). Chỉ thị "không bịa PID" yêu cầu rõ ràng: PID đầu vào là gì, ai nhập.
  3. `patients` (ẩn danh) và `patient_directory` (danh sách hành chính) không có khóa liên kết ⇒ "đối chiếu lịch sử khám lặp" (FEAT-006) và "so sánh dọc" (FEAT-022) **không thực hiện được** (FEAT-022 cần `patient_id`).
  4. `visit_no` (6 số, **toàn cục**, trên `studies`) và `visit_code` (`VIS-YYYYMMDD-HEX`, trên `visits`) là hai định danh lượt khám; FN-002 không tạo bản ghi `visits`; `studies.visit_id` nullable ⇒ ca "mồ côi lượt khám". `visit_no` đếm chung mọi cơ sở (một bộ đếm singleton) và giới hạn 999 999 ⇒ khi hết ném HTTP 500 (không có chiến lược tiếp theo).
  5. `menopause_status` — đầu vào **quyết định** O-RADS (BR-006) — không có trong danh sách trường FN-002 (chỉ có trong API-043 và `patients`). `contralateral_status` (DB-005) cũng không có trong FN-002.
  6. FN-002 tiền điều kiện "chọn đúng cơ sở" nhưng form không có trường cơ sở; `X-Facility-ID` chỉ dành Global Admin (§3.2.2).
- **Sửa**: Thay "Dữ liệu đầu vào" của FN-002:
  | Trường | Kiểu | Bắt buộc | Ghi chú |
  |:---|:---|:---:|:---|
  | `patient_directory_id` **hoặc** `new_patient{display_initials, birth_year, source_pid}` | | ✓ | `source_pid` (MRN do bác sĩ nhập, tối đa 32) chỉ dùng tính HMAC, **không lưu**, xóa khỏi bộ nhớ |
  | `menopause_status` | `PRE\|POST\|UNKNOWN` | ✓ | UNKNOWN ⇒ CDSS cảnh báo "độ tin cậy giảm" |
  | `ovary_side`, `contralateral_status` | enum | ✓ | |
  | `study_date` | date ≤ hôm nay | ✓ | |
  | `clinical_indication` | ≤ 2000 | ✗ | |
  Server tự: `facility_id` từ user; tạo/gắn `visits` (một `visit` mở/ngày/bệnh nhân/cơ sở); sinh `visit_no`; bỏ `patient_name` & `operator_name` khỏi hợp đồng. Thêm `patients.directory_id` FK + `UNIQUE(facility_id, source_pid_hmac)`. Bộ đếm `visit_no` theo cơ sở (`visit_number_sequences(facility_id PK, next_value)`), cảnh báo khi > 900 000.

### DEF-035 — FN-006 (Caliper): biên "mask rỗng", "một điểm", "nhiều vùng", sai số, hai đơn vị
- **Category**: Functional Logic · **Ref**: FN-006 (422-438), DB-015, ERR-019, API-078 · **Severity**: `[MEDIUM]` · **Perspective**: QA, Clinical, Dev
- **Mô tả**: Không nêu: mask rỗng (D1/D2 = ?), mask một pixel/đường mảnh (PCA suy biến; hộp bao diện tích 0), mask **nhiều thành phần liên thông** (đo trên toàn bộ hay từng vùng? FN-006 đo "toàn bộ đường viền" trong khi FEAT-014 tách vùng), caliper thủ công với **hai điểm trùng nhau** (độ dài 0 ⇒ ERR-019 chỉ nói "âm hoặc 0 mm" cho *khoảng cách nhập tay*), điểm nằm ngoài ảnh, `pixel_spacing` không đẳng hướng (`[0.12, 0.15]` — DICOM cho hai số; công thức dùng một số) , làm tròn (1 chữ số thập phân?), diện tích dùng `PixelSpacing²/100` sai khi spacing không đẳng hướng. **D2 "trực giao lớn nhất"**: mô tả dùng PCA nhưng AC gọi "hộp bao tối thiểu" — hai thuật toán cho kết quả khác nhau; chưa nói thuật toán nào là chuẩn. Dung sai AC ±0.5 mm không tính tới ảnh đã bị letterbox (BR-005).
- **Sửa**: Bổ sung bảng biên:
  | Trường hợp | Kết quả | Hành vi UI |
  |:---|:---|:---|
  | mask rỗng | `d1=d2=area=NULL`, `measurement_status='EMPTY'` | ẩn thước, hiện "Không có tổn thương" |
  | area < 4 px hoặc < 1 mm² | `TOO_SMALL`, không tính D2 | cảnh báo |
  | nhiều thành phần | đo **từng vùng** (`region_id`); tổng diện tích = tổng vùng | |
  | caliper thủ công 2 điểm trùng/ngoài ảnh | `400 ERR_CALIPER_DEGENERATE` | giữ điểm cuối hợp lệ |
  | spacing `[sy, sx]` khác nhau | quy đổi theo vector (`dx*sx, dy*sy`) | hiện "spacing không đẳng hướng" |
  Chốt thuật toán chuẩn: **D1 = đường kính Feret lớn nhất; D2 = Feret lớn nhất vuông góc D1** (cả ISUOG lẫn O-RADS đo theo cách này); PCA chỉ dùng khởi tạo.

### DEF-036 — FN-005 (AI): hàng đợi, timeout, tự suy luận khi mở ảnh, tái suy luận, không có "WebSocket/worker timeout" xử lý
- **Category**: Functional Logic / NFR & Security · **Ref**: FN-005 (392-418), §3.1.6 (163), ERR-017/018, NFR-001/002/006/010, §3.6.2 · **Severity**: `[MEDIUM]` · **Perspective**: Dev, QA, User
- **Mô tả**: (1) "Chờ tối đa 10 giây" là thời gian **xếp hàng**, nhưng ERR-017 diễn giải "tiến trình suy luận vượt quá 10 s" — hai nghĩa; **không có timeout cho bản thân lần chạy** (CPU treo/driver CUDA hang ⇒ request treo vô hạn giữ lease). (2) Giới hạn `running=1, waiting=2` ⇒ 4 bác sĩ mở ca đồng thời nhận 503; spec không nói client **retry tự động** hay không (`Retry-After: 2` có nhưng không có hành vi UI ngoài chuyển sang manual). (3) "Tự động suy luận khi tải ảnh vào Workstation" làm *mỗi lần mở ca* tạo `predictions` mới ⇒ rác + tốn GPU; không nêu cache theo `(image_id, model_sha256, params_hash)`. (4) Kích hoạt lại (re-run) với `denoise_method` khác: bản ghi cũ giữ hay thay? Reviews trỏ `prediction_id` nào? (5) ERR-018 "tự động fallback CPU" nhưng NFR-002 chỉ cam kết ≤ 1.5 s trên i7/Ryzen 7 và FN-005 không nêu **trạng thái `provenance_json.device`** thể hiện cho bác sĩ. (6) Sự cố **mất điện/crash giữa lúc suy luận hoặc giữa lúc ghi** `predictions`: không có dọn "dự đoán dở dang". (7) NFR-001 đo ≤ 500 ms "ảnh 512×512" nhưng FN-005 AC dùng ảnh 640×480 và cộng thêm RLE, Caliper, entropy PNG.
- **Sửa**: Thêm FN-005 mục *Timeout & Hủy*: `INFERENCE_RUN_TIMEOUT=30s` (CPU) / `10s` (GPU); hết hạn ⇒ `504 ERR_AI_INFERENCE_TIMEOUT`, huỷ tác vụ, giải phóng slot. Cache `predictions` theo `params_hash`, giữ tối đa 3 bản/ảnh (`is_current`). `reviews.prediction_id` bắt buộc trỏ bản đã dùng. Chỉ chạy tự động nếu `ui.auto_predict=true` và chưa có prediction hợp lệ. UI hiển thị thiết bị (`CPU fallback`) và thời gian. Tách **ERR-017** thành `ERR_AI_QUEUE_FULL` (503) và `ERR_AI_INFERENCE_TIMEOUT` (504).

---

## 3.3. Nhóm C — Giao diện & Canvas

### DEF-037 — SCR-007: toán học Canvas (zoom/pan/DPI), không gian tọa độ cọ, snapping caliper không được đặc tả
- **Category**: UI-UX Micro-Flow · **Ref**: §3.8.2 (829-858), FN-007 (448-457), FN-006, BR-005 · **Severity**: `[MEDIUM]` · **Perspective**: Dev, QA, Clinical
- **Mô tả**: (1) FN-007: mask là `Uint8Array(512*512)` trên "không gian canvas 512×512", trong khi FN-005/BR-005 yêu cầu mask ở **pixel ảnh gốc** (inverse letterbox). Bác sĩ vẽ ở không gian nào? Vẽ trên 512 rồi nội suy lên 1920×1080 làm biên lệch tới ~3.75 px (≈ 0.5 mm với spacing 0.145). (2) Không có công thức biến đổi `screen ↔ viewport ↔ image` khi Zoom/Pan; không nêu giới hạn zoom (0.25×–16×), neo zoom (con trỏ), `devicePixelRatio` (màn 4K/125% Windows ⇒ nét cọ lệch 1–2 px), `ResizeObserver`, nhiều màn hình DPI khác nhau (kéo cửa sổ giữa hai màn hình). (3) "Bán kính 1–50 px" — pixel màn hình, canvas hay ảnh? Zoom 8× thì 50 px phủ gần như không đáng kể. (4) Bresenham "nối thành các đường tròn" mô tả sai kỹ thuật (Bresenham là đường thẳng; cần *stamp tròn dọc đoạn thẳng*). (5) **Caliper magnet-snapping**: không có một dòng đặc tả (đầu vào "kéo thủ công" có hút vào biên mask, hút vào mút D1/D2 không? bán kính hút?). (6) Undo "30 bước" cho `Uint8Array` full-size: ảnh 16 MP × 30 = 480 MB ⇒ vượt RAM trình duyệt; không nêu nén delta. (7) Sự kiện: chỉ `mousedown/move/up`; thiếu **Pointer Events** (bút cảm ứng, áp lực), `pointercancel`, `mouseleave` ngoài canvas giữa nét vẽ (nét treo, snapshot không tạo), `visibilitychange`. (8) Bộ lọc hình thái ("Làm mịn", "Điền lỗ", "Xóa cụm nhiễu") không có tham số (kernel, ngưỡng diện tích tối thiểu).
- **Sửa**: Thêm §3.8.3 "Mô hình tọa độ Canvas": ① **mọi mask & caliper lưu trong `IMAGE_SOURCE_PIXELS`** (khớp DB-015); canvas 512 chỉ là *bản xem trước* của AI. ② `imgPt = inv(M)·(screenPt·dpr)`, `M = T(pan)·S(zoom)·S(fit)`; zoom ∈ [0.25, 16], neo tại con trỏ; vẽ cọ theo **pixel ảnh** (`radius_img = radius_screen / zoom / fit`), min 1 px ảnh. ③ Dùng `PointerEvent` + `setPointerCapture`; nét kết thúc khi `pointerup/pointercancel/blur`. ④ Snap: bán kính 8 px màn hình, ưu tiên (a) mút D1/D2 hiện có, (b) điểm gần nhất trên biên mask; giữ `Alt` để tắt. ⑤ Undo lưu **delta nén RLE** của vùng bị ảnh hưởng (bounding box), tối đa 30 bước **và** 64 MB. ⑥ Morph: smooth = open/close kernel 3×3 elliptical; fill-hole = lấp lỗ < 5% diện tích vùng; remove-noise = xóa thành phần < 0.5% diện tích ảnh (cấu hình được). ⑦ AC: *Given* màn hình 4K 150% DPI, zoom 4×; *When* vẽ một nét 100 px màn hình; *Then* mask thay đổi đúng vùng dưới con trỏ (sai số ≤ 1 px ảnh).

### DEF-038 — Phím tắt mâu thuẫn; `Enter` = Lưu có thể gây lưu ngoài ý muốn
- **Category**: UI-UX Micro-Flow · **Ref**: SCR-007 (851: `Ctrl+Z`/`Ctrl+Y`) ↔ NFR-017 (1946: `Z`: Hoàn tác, `Enter`: Lưu) · **Severity**: `[LOW]` · **Perspective**: User, QA
- **Mô tả**: Hai bộ phím tắt khác nhau cho cùng thao tác. Gán `Enter` cho "Lưu rà soát" — thao tác **ký duyệt lâm sàng** — dễ bị kích hoạt khi bác sĩ bấm Enter trong ô ghi chú.
- **Sửa**: Chốt `Ctrl+Z/Ctrl+Shift+Z`; `Ctrl+Enter` mới là Lưu, chỉ khi focus **không** nằm trong `<textarea>`; Lưu luôn qua hộp xác nhận tóm tắt (action, D1/D2, O-RADS) hoặc "Hoàn tác trong 10 giây".

### DEF-039 — Kho màn hình: có màn hình chết sau khi gỡ KTV, thiếu màn hình cho tính năng đã khai báo
- **Category**: UI-UX Micro-Flow · **Ref**: §3.8.1 (816-827), FEAT-006/022/026/027, FEAT-029 · **Severity**: `[MEDIUM]` · **Perspective**: PO, BA, QA
- **Mô tả**: **Chết/dư**: SCR-008 (Hàng đợi duyệt & sửa đổi — chỉ phục vụ luồng bác sĩ↔KTV), một phần SCR-011 (EVT-01/03/04). **Thiếu**: màn hình *Quên mật khẩu* (SCR-013), *Đặt lại mật khẩu* (SCR-014), *Đổi MK lần đầu* (SCR-015) — DEF-010/013; *Danh sách bệnh nhân* (FEAT-006), *So sánh dọc* (FEAT-022, có `patient-compare.js`), *Mẫu mô tả lâm sàng* (API-099/100), *Ca mẫu/đánh giá mô hình* (API-062..065, 092..093), *Phản hồi* (FEAT-029), các tab con của SCR-010 (người dùng, cơ sở, khoa, mô hình, audit, backup, export) mà `admin.html` thực tế có. Quyền SCR-007 chỉ `DOCTOR` nhưng `SCR-009` (báo cáo) cũng chỉ DOCTOR trong khi ADMIN có `POST /cases/{id}/research-export`.
- **Sửa**: Cập nhật bảng thành 17 màn hình: giữ SCR-001..007, 009..012; **xóa SCR-008**; thêm SCR-013 (quên MK), SCR-014 (reset), SCR-015 (first-login), SCR-016 (Danh sách BN), SCR-017 (So sánh dọc); chia SCR-010 thành `SCR-010a..g`. Với mỗi màn hình bổ sung cột "Trạng thái rỗng/lỗi/tải" và "Phản hồi khi mất lease".

---

## 3.4. Nhóm D — CSDL

### DEF-040 — Thiếu quy tắc `ON DELETE` cho hầu hết khóa ngoại; xóa người dùng/ảnh/ca có hành vi không xác định
- **Category**: DB Schema & Integrity · **Ref**: DB-002..005, 008..010, 013, 018..022; API-027 (xóa user), API-045 · **Severity**: `[HIGH]` · **Perspective**: Dev, DBA, QA
- **Mô tả**: Chỉ `case_leases`, `active_learning_queue`, `region_*` ghi `ON DELETE CASCADE`. Các FK còn lại (`studies.patient_id`, `studies.assignee_id`, `studies.visit_id`, `images.study_id`, `predictions.image_id`, `reviews.image_id/prediction_id`, `notifications.*`, `hitl_*`, `users.facility_id`, `correction_requests.doctor_id`) **không nêu** ⇒ với `PRAGMA foreign_keys=ON` mặc định là `NO ACTION` (lỗi khi xóa) — nên `DELETE /api/admin/users/{id}` sẽ **500** nếu user từng được giao ca; `DELETE /api/cases` mô tả "cascade" (§3.9.4 dòng 1401) nhưng `images`→`predictions`→`reviews` không có cascade ⇒ xóa thất bại hoặc để mồ côi. Ngược lại `region_*` (được nói là bất biến) lại cascade (DEF-025).
- **Sửa**: Bảng chính sách (đưa vào §3.9.1):

| FK | Chính sách |
|:---|:---|
| `images.study_id`, `predictions.image_id`, `hitl_events.session_id`, `notifications.recipient_id` | `CASCADE` (dữ liệu dẫn xuất) |
| `reviews.image_id`, `reviews.prediction_id`, `region_*.*`, `active_learning_queue.*` | `RESTRICT` (chứng cứ lâm sàng; chỉ void qua `studies.status='VOIDED'`) |
| `studies.assignee_id`, `studies.patient_id`, `visits.patient_id`, `users.facility_id`, `case_leases.owner_user_id` | `SET NULL` / `RESTRICT` (user không xóa cứng — dùng `is_active=false`) |
| `studies.facility_id` | `RESTRICT` |

### DEF-041 — Người ký duyệt lưu dạng chuỗi tự do và mặc định `"UNVERIFIED"`
- **Category**: DB Schema & Integrity / NFR & Security · **Ref**: DB-010 `doctor_id VARCHAR(64) NOT NULL DEFAULT 'UNVERIFIED'` (1050), `actor_id VARCHAR(64)` ở DB-012/014/015/016/017/018/019 vs `users.id VARCHAR(36)` · **Severity**: `[HIGH]` · **Perspective**: Security, Clinical, DBA
- **Mô tả**: (1) Một review **có thể được lưu bởi "UNVERIFIED"** nếu server không gán — không có cơ chế buộc. Trong HITL lâm sàng, mỗi bản ghi duyệt phải truy được về một tài khoản. (2) `actor_id` là *username* (ví dụ `demo.doctor`); nếu username đổi (cho phép PATCH user) hoặc bị xóa/tái sử dụng ⇒ **mất khả năng truy vết**, hoặc người mới trùng username kế thừa lịch sử người cũ. (3) Kiểu không nhất quán (36 vs 64) khiến không thể khai báo FK.
- **Sửa**: `reviews.doctor_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE RESTRICT` (bỏ default); thêm `doctor_username_snapshot`, `doctor_full_name_snapshot` để giữ nguyên chữ ký tại thời điểm duyệt. Tất cả `actor_id` → `actor_user_id VARCHAR(36) REFERENCES users(id)` + `actor_username_snapshot`. `username` **bất biến** sau khi tạo; không tái sử dụng.

### DEF-042 — `facility_id` NULL phá vỡ cô lập đa cơ sở
- **Category**: DB Schema & Integrity / RBAC & Actor Model · **Ref**: DB-002/003/005/013 (`facility_id` NULL), §3.2.2 (183: `user.facility_id == study.facility_id`), §3.12.2 · **Severity**: `[HIGH]` · **Perspective**: Security, Dev
- **Mô tả**: Cột `facility_id` nullable ở `users`, `studies`, `visits`, `patients`. Phép so sánh `user.facility_id == study.facility_id` trong Python cho `None == None → True` ⇒ **người dùng không gán cơ sở thấy mọi ca không gán cơ sở** (và ngược lại ai cũng có thể sinh ca `NULL`). Trong SQL, `NULL = NULL` là NULL (không khớp) ⇒ cùng một quy tắc cho kết quả khác nhau giữa lớp ORM và truy vấn thô. Đăng ký công khai (DEF-006) càng dễ tạo user `facility_id NULL`.
- **Sửa**: `facility_id NOT NULL` cho `studies`, `visits`, `patients`, `patient_directory`, và cho `users` khi `is_global_admin=false`: `CHECK (is_global_admin = 1 OR facility_id IS NOT NULL)`. Mọi truy vấn qua một hàm `scoped(query, user)` duy nhất; test "ma trận cô lập" 3 cơ sở × 2 vai trò.

### DEF-043 — `dataset_split` mặc định `TRAIN`, khử trùng lặp chỉ theo ca ⇒ rò rỉ dữ liệu giữa TRAIN/TEST
- **Category**: DB Schema & Integrity / Functional Logic · **Ref**: DB-008 `dataset_split DEFAULT 'TRAIN'` (1018), `source_content_sha256` (1011), FN-003 bước 3, chỉ thị "image-level split + SHA-256 dedupe", JOB-003, DB-010 `is_official_ground_truth` · **Severity**: `[HIGH]` · **Perspective**: AI/Data, PO, QA
- **Mô tả**: (1) Ảnh lâm sàng mới nạp tự động là `TRAIN` ⇒ mọi ảnh bác sĩ chỉnh sửa tiến vào hàng đợi học mà **không ai quyết định split**. (2) Chống trùng chỉ **trong cùng ca** (FN-003; hoặc toàn cục theo DB-008 — DEF-032) nên cùng một ảnh nạp ở hai ca có thể bị gán `TRAIN` ở ca này và `TEST` ở ca kia ⇒ **rò rỉ dữ liệu** làm phồng Dice/IoU (NFR/Acceptance 3.15.2). (3) Không có quy tắc xác định split (hash-based), không có audit khi đổi split, không khóa split sau khi dùng cho đánh giá.
- **Sửa**: Thêm `content_group_id` = SHA-256 của pixel đã chuẩn hóa (không phải byte tệp) có **chỉ mục toàn cục không unique**; `dataset_split` mặc định `UNASSIGNED`; gán **xác định**: `split = f(sha256(pixels)) mod 100` → `<70 TRAIN, <85 VAL, else TEST`, chốt tại thời điểm `is_official_ground_truth=true`, bất biến (trigger chặn UPDATE), ghi `audit_logs` `DATASET_SPLIT_ASSIGN`. Export dataset phải loại ảnh có cùng `content_group_id` khỏi mọi split khác.

### DEF-044 — Thiếu cơ chế khóa lạc quan & "fencing token" cho ghi rà soát
- **Category**: DB Schema & Integrity / API Contract · **Ref**: ERR-020 (1996), API-086/088 (`expected_version`), `studies.review_revision` (DB-005), API-090 · **Severity**: `[HIGH]` · **Perspective**: Architect, QA
- **Mô tả**: ERR-020 (409 version conflict) chỉ áp dụng cho `patient_directory`. `POST /api/review` **không nhận `expected_review_revision`**; nếu lease bị cướp rồi trả lại (hoặc lease cũ chưa hết hạn ở tab cũ), hai bản review ghi chồng lên nhau và `review_revision` tăng 2 lần. `case_leases` không có số *epoch* tăng đơn điệu nên tab cũ với token hợp lệ trước đó vẫn qua được kiểm tra nếu token không bị xoay.
- **Sửa**: `case_leases.epoch INTEGER NOT NULL` (tăng mỗi lần đổi chủ/chiếm quyền) nhúng vào `lease_token`; `POST /api/review` và `/reviews/batch` bắt buộc `expected_review_revision` (khác ⇒ `409 ERR_CONCURRENT_DATA_MODIFY` kèm bản mới nhất); `UPDATE studies SET review_revision = review_revision + 1 WHERE id=:id AND review_revision=:expected` trong cùng transaction.

### DEF-045 — Chỉ mục thiếu cho truy vấn nóng; bảng telemetry không có chính sách lưu giữ
- **Category**: DB Schema & Integrity · **Ref**: DB-005/010/012/019/020/021, API-004/009/042 (tìm kiếm `q`, `search`, lọc) · **Severity**: `[MEDIUM]` · **Perspective**: Dev, DBA, QA
- **Mô tả**: Không có chỉ mục tổ hợp cho worklist (`facility_id, status, created_at DESC`), `assignee_id`; `audit_logs` chỉ có `timestamp` — các truy vấn `actor`, `action`, `entity` (API-004/005) full scan; `notifications(recipient_id,is_read,created_at)`; `hitl_events(session_id, seq)` phải UNIQUE để đảm bảo thứ tự; `patient_directory(facility_id, display_name)` cho tìm kiếm; `region_*(study_id,image_id,review_id)`. `hitl_events` và `ui_events` ghi theo từng nét/click ⇒ hàng triệu dòng/năm trên SQLite, **không có TTL/lưu trữ**, ảnh hưởng NFR-005 và dung lượng sao lưu. `uncertainty_map_png LARGEBINARY` trong bảng `predictions` làm phình trang DB (nên lưu tệp).
- **Sửa**: Thêm DDL chỉ mục như trên; `JOB-007 TELEMETRY_ROLLUP` (gộp `hitl_events` > 90 ngày thành thống kê theo phiên, xóa chi tiết), `ui_events` giữ 30 ngày; chuyển `uncertainty_map_png` ra `data/derived/<prediction_id>.png` (lưu băm trong DB).

### DEF-046 — Kiểu dữ liệu & CHECK không nhất quán
- **Category**: DB Schema & Integrity · **Ref**: DB-005 `study_date VARCHAR(20)`, `patient_age VARCHAR(20)`; DB-009/010 JSON NOT NULL không ràng buộc; §3.9.1 (nêu các `ck_*` nhưng bảng không liệt kê); `images.laterality VARCHAR(1)` ↔ `studies.ovary_side` (`LEFT/RIGHT`); `dedup_key` · **Severity**: `[LOW]` · **Perspective**: DBA, QA
- **Mô tả**: Ngày lưu chuỗi ⇒ sắp xếp/lọc sai múi giờ; tuổi chuỗi ⇒ không validate; hai bộ mã bên (`L/R` vs `LEFT/RIGHT`); `ck_*` được nhắc trong quy ước nhưng không có định nghĩa; JSON mask không giới hạn kích thước.
- **Sửa**: `study_date DATE`, `patient_age_years SMALLINT CHECK (BETWEEN 0 AND 120)`; thống nhất `laterality ∈ {LEFT,RIGHT}`; thêm cột "CHECK" vào mọi bảng; giới hạn `verified_mask_rle` ≤ 2 MB (kiểm ở Pydantic).

---

## 3.5. Nhóm E — API

### DEF-047 — Endpoint trùng lặp/alias và hai "đường" cho cùng chức năng
- **Category**: API Contract · **Ref**: §3.10.2 — `/api/cases*` ↔ `/api/workspace/cases*` (API-042/110, 044/111, 047/112, 048/113, +49/50 ↔ 115/116); `/visits*` (121-124) ↔ `/api/v1/visits*` (105-108); `/api/predict` (089) ↔ `/api/v1/segment` (103); `/api/review` (090) ↔ `/api/v1/cases/confirm` (096); `/admin/audit-events` (004) ↔ `/admin/audit-logs` (006); `/admin/export-dataset` ↔ `/export-ground-truth` · **Severity**: `[MEDIUM]` · **Perspective**: Dev, QA, Security
- **Mô tả**: ~**19 endpoint trùng chức năng** ⇒ gấp đôi bề mặt tấn công & kiểm thử; quan trọng là các alias ngoài `/api` (`/visits`) có thể **thoát khỏi middleware auth/CORS/rate limit** áp cho `/api/*`. Không nêu endpoint nào là chuẩn, lộ trình ngừng (deprecation). API-067 `/api/generate-report` được liệt kê với mã `200, 422` thay vì `501`.
- **Sửa**: Chọn họ `/api/v1/**` làm chuẩn; alias phải `Deprecation: true` + `Sunset`; không còn route ngoài `/api` trừ tĩnh (`/`, `/admin`, `/slides`); gộp `/api/workspace/**` vào `/api/v1/cases/**`; `predict` ≡ `segment` (một route); `review` ≡ `confirm`. Mục tiêu sau dọn: ≈ **100 endpoint** (cập nhật mọi chỗ ghi "124").

### DEF-048 — Thiếu endpoint cho các thao tác đã được đặc tả/cần thiết khi bác sĩ làm cả intake
- **Category**: API Contract · **Ref**: §3.10.2 · **Severity**: `[HIGH]` · **Perspective**: Dev, User, BA
- **Mô tả**: Không có: (1) **xóa/thay ảnh đã nạp sai** (`DELETE /api/cases/{id}/images/{image_id}`) — rất cần khi KTV biến mất; (2) **khóa/mở khóa/mở lại ca** (`/cases/{id}/lock|reopen`), chỉ có lock *lượt khám*; (3) **heartbeat lease** riêng (hiện chỉ `POST lease` gia hạn); (4) **cờ chụp lại** (`rescan-flags`); (5) `GET /api/admin/users` (danh sách người dùng cho Admin — hiện nằm nhầm ở `auth/users`); (6) **duyệt tài khoản đăng ký** (`POST /api/admin/users/{id}/approve`); (7) **khôi phục sao lưu / tải sao lưu** (chỉ có create/list ⇒ sao lưu không phục hồi được); (8) **kích hoạt/rollback mô hình** (register ⇒ ACTIVE ngay, không có `activate`, không canary, không quay lại phiên bản trước); (9) `DELETE /api/notifications`/`read-all`; (10) **đăng xuất tất cả thiết bị**; (11) `GET /api/metrics` được nhắc ở §3.10.1 (1414) nhưng không có trong danh mục.
- **Sửa**: Thêm 11 endpoint trên (mã đề xuất `API-125…135`) với bảng header/response/mã lỗi đầy đủ.

### DEF-049 — Mã phản hồi sai/thiếu, không nhất quán với §3.10.1
- **Category**: API Contract · **Ref**: §3.10.1 (1419-1432) ↔ cột "Mã Phản hồi" (hầu hết chỉ `200, 422`), API-043 (200), API-095 (200), API-026 (200), API-011 (200), API-045/012/027/020 DELETE (200 ↔ API-086 204) · **Severity**: `[MEDIUM]` · **Perspective**: Dev, QA
- **Mô tả**: Quy ước nói tạo mới ⇒ `201`, xóa ⇒ `204`; bảng lại ghi `200` cho tạo ca, upload, tạo user, tạo khoa, đăng ký model; DELETE trả `200`. Cột mã phản hồi không liệt kê **401/403/404/409/413/423/428/429/503** — toàn bộ lỗi đã mô tả ở ERR-xxx — nên không dùng được làm hợp đồng kiểm thử.
- **Sửa**: Bảng "Chuẩn phản hồi": `POST create → 201 + Location`, `PUT/PATCH → 200`, `DELETE → 204`, hành động (`claim`, `lease`, `predict`) → `200`. Bổ sung cột "Lỗi có thể" cho từng API (tối thiểu 401, 403, 404; + 409/423/428/429/503 theo ngữ cảnh).

### DEF-050 — Lược đồ lỗi tự xưng RFC 7807 nhưng không phải; thiếu chi tiết mức trường
- **Category**: API Contract · **Ref**: §3.14.1 (1955-1967), ERR-013 · **Severity**: `[MEDIUM]` · **Perspective**: Dev, QA, User
- **Mô tả**: RFC 7807 yêu cầu `type, title, status, detail, instance` và `Content-Type: application/problem+json`; ví dụ dùng `detail` là *object* (trong khi FastAPI/Pydantic mặc định `detail` là *mảng* lỗi 422) ⇒ client không biết đọc dạng nào. `field` là **một chuỗi** ⇒ form có 5 trường sai chỉ báo được một. Không có `errors[]`, không mã i18n (`message_key`).
- **Sửa**:
  ```json
  {
    "type": "https://ovarian.local/errors/validation",
    "title": "Dữ liệu không hợp lệ",
    "status": 422,
    "code": "ERR_VALIDATION_SCHEMA",
    "detail": "Có 2 trường không hợp lệ.",
    "request_id": "req_…", "timestamp": "2026-11-08T08:00:00Z",
    "errors": [{"field": "study_date", "code": "date_in_future", "message": "Ngày khám không được ở tương lai"}],
    "remediation": "Kiểm tra các trường được đánh dấu."
  }
  ```
  Đăng ký exception handler cho `RequestValidationError`, `HTTPException`, và `Exception` để **mọi** lỗi đều ra cùng lược đồ; `Content-Type: application/problem+json`.

### DEF-051 — Quản trị người dùng/cấu hình: leo thang đặc quyền và vượt phạm vi cơ sở
- **Category**: RBAC & Actor Model · **Ref**: API-026/028 (`AdminUserCreateRequest`/`AdminUserUpdateRequest` chưa định nghĩa), API-017/024/025 (`facility_id` là tham số), §3.2.2 · **Severity**: `[HIGH]` · **Perspective**: Security, Dev
- **Mô tả**: Không nêu schema ⇒ nếu `AdminUserUpdateRequest` có `role`, `is_global_admin`, `facility_id`, một Admin **thường** có thể tự nâng mình hoặc người khác thành `is_global_admin=true`, hoặc sửa người dùng/cấu hình của cơ sở khác bằng cách truyền `facility_id`. Cũng không có quy tắc "Admin cơ sở A không quản lý user cơ sở B".
- **Sửa**: Chỉ `is_global_admin` mới được đặt `is_global_admin`, `facility_id` khác cơ sở mình, và thao tác trên Admin khác. Schema `extra='forbid'`; `facility_id` của Admin thường **luôn lấy từ token**, bỏ qua tham số. Mọi thay đổi `role/is_global_admin/is_active` ghi audit (CRITICAL) và bump `token_version` của người bị đổi.

### DEF-052 — `pixel_spacing_mm` do client ép qua query; hiệu chuẩn lại làm lệch số đo đã duyệt
- **Category**: API Contract / Functional Logic · **Ref**: API-089 (1692), API-075 (1480), API-078, DB-008 (`pixel_spacing_mm` sửa được), DB-015 · **Severity**: `[MEDIUM]` · **Perspective**: Clinical, Dev, QA
- **Mô tả**: Client truyền `pixel_spacing_mm` vào `predict`/`measurements`, **ghi đè** giá trị DICOM mà không audit; `calibrate` đổi `images.pixel_spacing_mm` tại chỗ ⇒ D1/D2 trong `reviews` (mm) của ảnh đã duyệt không còn khớp `pixel_spacing`. Tất cả các tham số của `calibrate` ở dạng query/không body với thao tác ghi. Không giới hạn hợp lý (0.01–1.0 mm/px) ⇒ nhập 100 mm/px cho ra đường kính 100× lớn ⇒ O-RADS sai.
- **Sửa**: `calibrate` là **thao tác versioned**: tạo bản ghi `image_calibrations(image_id, version, spacing_mm, source, distance_mm, distance_px, actor, created_at)`, `images.current_calibration_id`; review lưu `calibration_id`. Ràng buộc `0.01 ≤ spacing ≤ 1.0`, từ chối hiệu chuẩn lại nếu ảnh đã thuộc review `REVIEWED/LOCKED` (phải `reopen`). Body JSON thay query. `calibration_source=DICOM` **không** được ghi đè bằng `predict`.

### DEF-053 — Endpoint không xác thực lộ thông tin hệ thống
- **Category**: NFR & Security · **Ref**: §3.10.1 (1414), API-041 `/api/capabilities`, API-068..070 `/api/health*` · **Severity**: `[LOW]` · **Perspective**: Security
- **Mô tả**: `capabilities` trả loại backend AI/mô hình, `health/ready` lộ tình trạng DB/mô hình cho bất kỳ ai truy cập cổng cục bộ; endpoint `metrics` được liệt vào danh sách ngoại lệ xác thực nhưng không tồn tại.
- **Sửa**: Chỉ `GET /api/health/live` công khai (trả `{"status":"ok"}`); `ready`, `capabilities` yêu cầu đăng nhập hoặc chỉ loopback; bỏ chữ "Metrics" khỏi §3.10.1 hoặc thêm API.

---

## 3.6. Nhóm F — Thông báo, tác vụ nền, lỗi, NFR, kiểm thử

### DEF-054 — Thông báo: `dedup_key` UNIQUE phá việc gửi nhiều người nhận; tên sự kiện lệch; PHI trong nội dung; nhận bởi vai trò không còn
- **Category**: DB Schema & Integrity / Functional Logic · **Ref**: §3.11.1 (1800-1804), §3.11.2 (1811), DB-021 (1270, 1275) · **Severity**: `[HIGH]` · **Perspective**: Dev, QA, Security
- **Mô tả**: (1) `dedup_key` là **UNIQUE toàn bảng** nhưng key `new_study_{study_id}` không chứa người nhận ⇒ phát cho ≥2 bác sĩ chỉ chèn được **một** bản ghi (người sau bị lỗi unique/bị nuốt). (2) Quy tắc "chỉ cập nhật `created_at` nếu cùng key chưa đọc trong 24 giờ" mâu thuẫn UNIQUE vĩnh viễn: sau 24 giờ hoặc sau khi đã đọc, cùng key sẽ vi phạm unique thay vì tạo mới. (3) `event_type` danh mục (`NEW_STUDY_INTAKE`, `CASE_ASSIGNED`, …) ≠ ví dụ DB (`NEW_STUDY`, `CORRECTION_DONE`, `ASSIGNED`). (4) Nội dung mẫu chứa "Mã BN: Lan.T" — **một phần tên bệnh nhân** trong thông báo (PHI thấp nhưng phát tán, và còn lưu ở DB); (5) EVT-01/03/04 gửi tới/đến **Technician** (gỡ theo T-34/T-35); EVT-02 vẫn nói "Bác sĩ / Điều phối viên" — **Điều phối viên không phải actor**; (6) thiếu sự kiện: tài khoản chờ duyệt (→ Admin), tài khoản được duyệt (→ user), mật khẩu vừa đổi/reset, lease bị chiếm (→ chủ cũ), backup thất bại (→ Admin), JOB-001 quá 5 lần lỗi (→ Admin).
- **Sửa**: `UNIQUE(recipient_id, dedup_key)` **không** dùng làm cơ chế khử trùng 24 h; dùng `UPSERT ... WHERE is_read=0 AND created_at > now-24h`. Chuẩn hóa enum `NotificationType` một nơi. Nội dung dùng `Lượt khám 000085` (không tên). Danh mục mới:

| Mã | Sự kiện | Gửi bởi | Nhận |
|:---|:---|:---|:---|
| EVT-NOTIF-01 | `CASE_ASSIGNED` | Bác sĩ | Bác sĩ được giao |
| EVT-NOTIF-02 | `CASE_LEASE_STOLEN` | Bác sĩ | Chủ lease cũ |
| EVT-NOTIF-03 | `ACCOUNT_PENDING_APPROVAL` | Hệ thống | Admin cơ sở |
| EVT-NOTIF-04 | `ACCOUNT_APPROVED/REJECTED` | Admin | Người đăng ký (email) |
| EVT-NOTIF-05 | `SYSTEM_JOB_FAILED` | Hệ thống | Admin |
(`LEASE_EXPIRING_WARNING` → UI cục bộ, DEF-030.)

### DEF-055 — Tác vụ nền: tham chiếu cột không tồn tại, không có ngân sách retry/backoff, bỏ lỡ lịch, sao lưu thiếu ảnh
- **Category**: NFR & Security / DB Schema & Integrity · **Ref**: §3.11.3 JOB-001..004 (1838-1841), DB-023 (chỉ `id, relative_path, created_at`), DB-011 (không có cột `exported`), NFR-007 · **Severity**: `[HIGH]` · **Perspective**: Dev, DBA, QA
- **Mô tả**:
  1. JOB-001 dùng `retry_count` — **DB-023 không có cột này** (và không có `last_error`, `next_attempt_at`).
  2. JOB-003 "quét `active_learning_queue` với cờ `exported=false`" — **DB-011 không có cột `exported`**; thư mục đích ghi 2 tên (`active_learning/` ở sơ đồ, `dataset/retrain/` ở bảng).
  3. Không nơi nào nêu **backoff**, hạn mức `busy_timeout` cho job (NFR-007: 10 000 ms) hay giới hạn transaction ⇒ job chạy dài giữ write lock khiến request người dùng **chờ tới 10 s** (vi phạm NFR-005 p95 ≤ 100 ms). JOB-002 chỉ nói "tự phục hồi chu kỳ sau".
  4. JOB-003 02:00 và JOB-004 00:00 trên **hệ thống lâm sàng bị tắt ban đêm** ⇒ không bao giờ chạy; không có cơ chế *catch-up* khi khởi động.
  5. JOB-004: hai quy tắc giữ lại xung đột ("tối đa 30 bản" và "xóa > 30 ngày"); **chỉ sao lưu `.db`, không sao lưu `data/images`** ⇒ khôi phục DB mà thiếu ảnh (hoặc ngược lại) — dữ liệu mồ côi; không `PRAGMA integrity_check`/kiểm băm sau sao lưu; tệp sao lưu chứa dữ liệu lâm sàng nhưng **không mã hóa**; API restore không tồn tại (DEF-048).
  6. Không nêu bộ chạy (APScheduler/asyncio), cách tránh chạy đôi nếu hai tiến trình uvicorn.
- **Sửa**: DDL & quy tắc:
  ```sql
  ALTER TABLE pending_file_deletions ADD COLUMN retry_count INTEGER NOT NULL DEFAULT 0,
        ADD COLUMN last_error VARCHAR(300), ADD COLUMN next_attempt_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP;
  ALTER TABLE active_learning_queue ADD COLUMN exported_at DATETIME NULL, ADD COLUMN export_batch_id VARCHAR(36);
  ```
  Backoff: `delay = min(2^n · 30 s, 1 h)`, tối đa 5 lần → `FAILED` + EVT-NOTIF-05. Mọi job: transaction ≤ 200 ms, xử lý theo lô 100 dòng, `busy_timeout=2000` riêng cho job. Khi khởi động chạy *catch-up* mọi job quá hạn. JOB-004: sao lưu `.db` + manifest băm các tệp ảnh (hoặc `tar` có `images/`), mã hóa AES-GCM bằng khóa `APP_BACKUP_KEY`, giữ **30 bản gần nhất** (bỏ quy tắc 30 ngày), kiểm `integrity_check` + thử mở. Khóa chạy đôi bằng bảng `job_locks`.

### DEF-056 — Danh mục lỗi: mâu thuẫn 403/404, thiếu mã quan trọng, thông điệp chưa hành động được
- **Category**: API Contract / UI-UX Micro-Flow · **Ref**: §3.2.4 mục 3 (404) ↔ ERR-007 (403); §3.7.2 (807: "403 Ca khám đã bị khóa"); ERR-004/014/015/017/019 · **Severity**: `[MEDIUM]` · **Perspective**: QA, Dev, User
- **Mô tả**: Truy cập chéo cơ sở: §3.2.4 nói **404** (che giấu), ERR-007 nói **403** (lộ sự tồn tại). Ca bị khóa trả 403 trùng với "sai vai trò" ⇒ UI không phân biệt. ERR-004 gộp token hết hạn/sai chữ ký/bị thu hồi thành một câu ⇒ UI không biết có nên thử `refresh`. ERR-014 thiếu `Retry-After`. ERR-015 (500) "tự động thử lại" nhưng thao tác ghi không idempotent. ERR-019 nhắc "Kỹ thuật viên". **Thiếu**: `ERR_CASE_LOCKED` (423), `ERR_LEASE_TOKEN_REQUIRED` (428), `ERR_LEASE_EXPIRED` (409), `ERR_UNSUPPORTED_MEDIA_TYPE` (415), `ERR_EMAIL_NOT_VERIFIED`, `ERR_ACCOUNT_*`, `ERR_OTP_*`, `ERR_RESET_TOKEN_INVALID`, `ERR_LAST_ADMIN`, `ERR_PASSWORD_POLICY` (422), `ERR_CALIPER_DEGENERATE`, `ERR_AI_INFERENCE_TIMEOUT` (504), `ERR_IDEMPOTENCY_KEY_REUSED`, `ERR_SESSION_MISMATCH`, `ERR_PASSWORD_CHANGE_REQUIRED`.
- **Sửa**: Chốt: truy cập chéo cơ sở → **404 `ERR_CASE_NOT_FOUND`** (bỏ ERR-007 hoặc dành cho Admin có audit); ca khóa → **423**; tách ERR-004 thành `ERR_TOKEN_EXPIRED` (UI tự `refresh`) và `ERR_TOKEN_REVOKED` (UI về login). Mở rộng bảng từ 20 → ~38 mã và sinh từ **một enum** dùng chung backend/frontend/test.

### DEF-057 — NFR không kiểm thử được hoặc phi thực tế cho một hệ thống đơn
- **Category**: NFR & Security · **Ref**: NFR-001..020 (1930-1949) · **Severity**: `[MEDIUM]` · **Perspective**: QA, PO, Architect
- **Mô tả**: NFR-001/002 không nêu **phân vị** (trung bình? p95?) hay ảnh/ cấu hình chuẩn; NFR-004 "**luôn** ≥ 60 FPS" ở 4K là tuyệt đối không bảo đảm; NFR-005 p95 ≤ 100 ms nhưng `busy_timeout=10 s` (DEF-055); NFR-007 "10 phiên đọc ghi đồng thời" — SQLite WAL **một writer**, nên phải định nghĩa "đồng thời" (10 client giữ vòng lặp ghi?); NFR-009 uptime 99.9 % ≈ 8.8 giờ downtime/năm cho **một PC Windows** không có giám sát thực tế; NFR-016 yêu cầu WCAG AAA 7:1 nhưng dải RUO vàng sẫm & màu cảnh báo O-RADS (cam/vàng) khó đạt; NFR-018 "hoạt động tối ưu" mơ hồ; NFR-020 chuyển PostgreSQL "chỉ bằng đổi `DATABASE_URL`" trong khi spec dùng `PRAGMA`, `LARGEBINARY`, JSON, chỉ mục từng phần ⇒ không đảm bảo. **Thiếu hẳn**: RPO/RTO sao lưu, thời gian khởi động, bộ nhớ tối đa, thời gian hết phiên idle, lưu giữ log, múi giờ hiển thị (lưu UTC nhưng bác sĩ Việt Nam đọc `Asia/Ho_Chi_Minh`), phục hồi sau mất điện giữa lúc suy luận/ghi, tính toàn vẹn audit, khả năng truy cập bàn phím, i18n.
- **Sửa**: Viết lại theo mẫu `[Chỉ số] [phân vị] [điều kiện chuẩn] [công cụ đo] [ngưỡng đạt/rớt]`, ví dụ: *NFR-001: p95 suy luận ≤ 500 ms (RTX 3060 12 GB, ảnh 640×480, bao gồm tiền xử lý+RLE+caliper, 50 lần liên tiếp sau 5 lần khởi động nóng); đo bằng `processing_time_ms`.* NFR-004: p95 frame-time ≤ 16.7 ms ở 1080p, ≥ 30 FPS ở 4K. NFR-009 → "RTO ≤ 15 phút, RPO ≤ 24 giờ; không mất dữ liệu đã commit khi mất điện (WAL `synchronous=FULL`)". Thêm NFR-021..030 cho các mục thiếu.

### DEF-058 — Công thức hiển thị hỏng (ký tự TAB thay cho `\t`) trong NFR và tiêu chí nghiệm thu
- **Category**: NFR & Security (chất lượng tài liệu) · **Ref**: dòng 1930-1934, 1937, 1947 (NFR-001..005, 008, 018), 2043-2044 · **Severity**: `[LOW]` · **Perspective**: BA, QA
- **Mô tả**: Chuỗi `$\le 500\text{ ms}$` bị biến thành `$\le 500<TAB>ext{ ms}$` vì `\t` được hiểu là tab ⇒ hiển thị `ext{ ms}` rác; `\times` thành `<TAB>imes`.
- **Sửa**: Thay `\t` + `ext` → `\text`, `\t` + `imes` → `\times` (sed: `s/\x09ext{/\\text{/g; s/\x09imes/\\times/g`).

### DEF-059 — RTM (Ma trận truy vết) sai mã FN, mã tệp kiểm thử dùng chung, không phủ BR/UC/NFR/ERR
- **Category**: NFR & Security (Testing) · **Ref**: §3.15.3 (2056-2070), §3.15.1, §3.17 · **Severity**: `[HIGH]` · **Perspective**: QA, BA, PO
- **Mô tả**:
  1. **FN-009 trong RTM = "Quản lý người dùng"**, nhưng §3.4.9 FN-009 = **IOTA/ADNEX**. IOTA không có test nào.
  2. `FN-012`, `FN-015`, `FN-017` xuất hiện trong RTM và §3.9.4 nhưng **không có trong §3.4** (chỉ FN-001..010) ⇒ yêu cầu không có đặc tả mà có "PASS".
  3. Chín FN đều ánh xạ vào **một** tệp `test_vinmec_api_smoke.py` — tệp "smoke" không thể chứa 20+ ca kiểm thử biên; `FN-005` ánh xạ `test_gpu_soak_benchmark.py` (benchmark ≠ unit).
  4. Cột "PASS (Xanh)" là khẳng định không kèm bằng chứng (ngày chạy, commit, báo cáo CI); `FN-012` (sắp bị gỡ) vẫn "PASS".
  5. Kim tự tháp nói 23 + 16 + 6 = **45** ca; RTM liệt kê ~**26** tên; tầng E2E **không có số lượng**.
  6. Không có hàng cho **BR-001..010, UC, NFR, ERR, API**; không có test âm/biên (mask rỗng, lease hết hạn lúc lưu, DICOM hỏng header, caliper 1 điểm).
  7. §3.17 tự chấm "ĐẠT 100 %" cho mọi hạng mục (kể cả "Actor… TECHNICIAN") — chữ ký nghiệm thu tự khẳng định.
- **Sửa**: Dựng lại RTM theo hàng `Yêu cầu (FN/BR/NFR/ERR) → Test ID → Loại (unit/int/e2e) → Tệp::hàm → Kết quả (commit, ngày, link CI)`; thêm cột "Test âm/biên". Bộ test tối thiểu cho mỗi FN: 1 happy + ≥2 negative + ≥1 boundary. Đổi §3.17 thành danh sách kiểm có `Chưa/Đạt/Không áp dụng` kèm người ký.

### DEF-060 — Số liệu & định danh siêu dữ liệu mâu thuẫn
- **Category**: RBAC & Actor Model / Functional Logic (tài liệu) · **Ref**: SRC-03 (76: "**77** REST endpoints") ↔ §3.10.2 (**124**); SRC-02 "70 schemas", SRC-05 "60 modules"; §3.2.1 (174, 179: mã `DOCTOR` hoặc `BS`; `ADMIN` hoặc `QT`); §3.2.2 vs §3.12.2 ("ADMIN cấp cao"); §3.15.1 "Test pass 100 %" vs RTM · **Severity**: `[LOW]` · **Perspective**: BA, Dev
- **Mô tả**: 77 vs 124 endpoint; hai giá trị `role` thay thế (`BS`, `QT`) — nếu JWT chứa `BS` thì `require_roles([DOCTOR])` từ chối, trong khi DB-013 chỉ `DOCTOR/ADMIN`; "Quản trị viên cấp cao (`ADMIN`)" lẫn với `is_global_admin`.
- **Sửa**: Một giá trị `role` duy nhất; `BS/QT` chỉ là *nhãn hiển thị*. Cập nhật SRC-03 theo số endpoint sau dọn; "cấp cao" → `is_global_admin`.

### DEF-061 — CDSS: lệch so với phân tầng O-RADS US công bố; thiếu hẳn xử lý hậu mãn kinh, ADNEX không đặc tả đầu vào
- **Category**: Functional Logic (lâm sàng) · **Ref**: FN-008 (474-491), BR-006, BR-007, FN-009 (503-523), FN-009 ADNEX, API-097, ISS-001 · **Severity**: `[HIGH]` · **Perspective**: Clinical, QA, PO
- **Mô tả** (đối chiếu với tóm tắt O-RADS công khai trên [Radiopaedia](https://radiopaedia.org/articles/ovarian-adnexal-reporting-and-data-system-ultrasound-o-rads-us); **cần Hội đồng chuyên môn xác nhận lại với tài liệu ACR O-RADS US v2022 gốc**):
  1. **Mãn kinh bị bỏ qua trong luật**: BR-006 chỉ áp cho tiền mãn kinh; O-RADS phân biệt tiền/hậu mãn kinh (đặc biệt phần theo dõi và ngưỡng 3 cm) nhưng FN-008 không có nhánh hậu mãn kinh. `menopause_status` không có trong FN-002 (DEF-034) và API-097 chỉ có `PRE` — thiếu `POST/UNKNOWN`.
  2. **BR-007/FN-008 khái quát hóa "bóng cản âm ⇒ O-RADS 2 / IOTA B3"**. Theo phân tầng công bố, bóng cản chỉ liên quan tới khối **đặc** bờ nhẵn (O-RADS 3 khi CS 2-3 có bóng cản) và các tổn thương đặc trưng cổ điển (u bì…) < 10 cm; không phải mọi tổn thương có bóng cản. Ví dụ "u sợi/thecoma **bất kể kích thước**" không phải O-RADS 2.
  3. **Thiếu các nhánh**: khối đặc bờ nhẵn CS1 → O-RADS 3; CS4 bờ nhẵn → 5; nang đơn thùy không đơn thuần/ nang hai thùy; nang đa thùy **có** thành phần đặc (CS 1-2 → 4; CS 3-4 → 5); thành/vách không đều; nang xuất huyết/lạc nội mạc/u bì điển hình ≥ 10 cm → 3. Luật "đa thùy <100 mm, **Doppler 1-2** → O-RADS 3" lệch (công bố: CS 1-3).
  4. **Ngữ nghĩa thứ tự ưu tiên** khi nhiều đặc trưng kích hoạt nhiều mức (lấy **max**?) không được nêu; **O-RADS 0** không có điều kiện kích hoạt (spec chỉ nói "chưa đủ thông tin").
  5. **Ca đa tổn thương** (`evaluate-multi`, API-098): O-RADS của ca = max các vùng? ADNEX chọn tổn thương nào (ADNEX chỉ cho **tổn thương nghi ngờ nhất**)? Bên đối diện có tổn thương (`contralateral_status`) có làm thay đổi không?
  6. **IOTA Simple Rules**: B1–B5/M1–M5 khớp quy tắc công bố; **thiếu** nhánh kết quả "không thể phân loại ⇒ dùng đánh giá chủ quan/ADNEX" và quy tắc "áp dụng được cho ~76 % khối".
  7. **ADNEX**: không liệt kê 9 đầu vào (tuổi, CA-125 tùy chọn, trung tâm ung thư Y/N, đường kính lớn nhất, tỷ lệ đặc, >10 thùy, số chồi nhú 0-3, bóng cản, cổ trướng), không nêu **nguồn hệ số** & kiểm tra tính đúng (test so với bảng/ ứng dụng chính thức), và tính ở **client JS** (`adnex.js`) trong khi chuẩn tất định CDSS ở server — hai nơi tính, có thể lệch.
  8. Dòng "nguy cơ ác tính" (`<1%`) hiển thị tự động có thể bị đọc như **chẩn đoán**; cần nhãn RUO cạnh kết quả.
- **Sửa**: Bổ sung **bảng quyết định O-RADS đầy đủ** (đầu vào → mức → % nguy cơ → khuyến nghị) làm phụ lục A, kèm **bộ test vàng ≥ 40 trường hợp** do bác sĩ CĐHA ký; đưa `menopause_status ∈ {PRE,POST,UNKNOWN}` vào hợp đồng (UNKNOWN ⇒ cảnh báo); thêm tham số `schema_version`, `rules_version` vào kết quả CDSS; ADNEX tính ở **server** (cùng mã với test) hoặc có test đối chiếu client↔server; ghi rõ "ca đa tổn thương: mức ca = mức cao nhất, tổn thương chỉ số = vùng có O-RADS cao nhất".

### DEF-062 — Bản nháp ngoại tuyến lưu `localStorage` chứa dữ liệu lâm sàng, không mã hóa, không xóa khi đăng xuất
- **Category**: NFR & Security · **Ref**: UC-011 Exception (676) · **Severity**: `[HIGH]` · **Perspective**: Security, Compliance, User
- **Mô tả**: Khi mạng lỗi, client lưu mask RLE, ghi chú lâm sàng, tên/ID ca vào `localStorage` **không giới hạn thời gian, không mã hóa, dùng chung giữa các tài khoản trên cùng trình duyệt** (DEF-019); sau khi đăng xuất người sau vẫn đọc được. "Tự động thử lưu lại khi có mạng" có thể ghi bằng **danh tính người đăng nhập sau**.
- **Sửa**: Lưu bản nháp trong IndexedDB, khóa theo `user_id + study_id + review_revision`, mã hóa AES-GCM bằng khóa suy ra từ phiên (mất khi logout), TTL 24 giờ, xóa khi logout; tự gửi lại **chỉ** nếu `user_id`, `lease_epoch` khớp; nếu `review_revision` đã đổi → hiện hộp "Hợp nhất/Hủy".

### DEF-063 — "WORM" cho `audit_logs` không thể thực thi bằng "không cấp quyền UPDATE/DELETE" trên SQLite
- **Category**: NFR & Security · **Ref**: §3.12.4 (1897), DEC-008, DB-012 · **Severity**: `[HIGH]` · **Perspective**: Security, Compliance, Dev
- **Mô tả**: SQLite **không có người dùng/GRANT**; bất kỳ tiến trình nào mở được tệp `.db` đều `UPDATE/DELETE` được, kể cả Admin hệ điều hành. Câu "kể cả Quản trị viên" không có cơ chế. Audit không có chuỗi băm ⇒ không phát hiện sửa/xóa. `DELETE` cascade từ ca không tác động `audit_logs` (đúng) nhưng `entity_id` mồ côi. Rủi ro **làm đầy** audit bằng sự kiện giả (`ui_events`).
- **Sửa**: (a) Trigger `BEFORE UPDATE/DELETE ON audit_logs` → `RAISE(ABORT,'audit_logs is append-only')`. (b) Thêm cột `prev_hash`, `row_hash = SHA256(prev_hash || canonical_json(row))` ⇒ chuỗi băm; job `AUDIT_VERIFY` hằng ngày so khớp, lệch ⇒ `SYSTEM_JOB_FAILED` CRITICAL. (c) Neo `row_hash` mới nhất ra tệp ngoài (`data/audit_anchor.log`) mỗi giờ và đưa vào sao lưu. (d) Ghi rõ trong spec: *bảo vệ chống kẻ có quyền truy cập tệp máy chủ chỉ ở mức phát hiện, không phải ngăn chặn.*

### DEF-064 — Đặc tả luồng chỉ có "happy path": thiếu sơ đồ ngoại lệ (mất kết nối, timeout worker, tab đồng thời), cơ chế "lắng nghe giải phóng lease" không tồn tại
- **Category**: State Machine Deadlock / UI-UX Micro-Flow · **Ref**: §3.6.1, §3.6.2 (680-748), §3.14.3 mục 2 (2008) · **Severity**: `[MEDIUM]` · **Perspective**: QA, Dev, BA
- **Mô tả**: Hai sequence diagram **không có `alt/opt`** cho 401/409/413/422/503/504. §3.6.1 tạo ca rồi upload **không có bước lấy lease** (mà upload cần `X-Case-Lease-Token` theo API-095) và không có `Idempotency-Key`, không xử lý "tạo ca thành công, upload thất bại" (ca `PENDING` mồ côi). §3.6.2 không có nhánh AI `503` → Manual Contouring, nhánh `lease heartbeat` hay `lease bị cướp`. §3.14.3 nói người thứ hai "được thông báo khi bác sĩ đầu giải phóng khóa" nhưng **không có WebSocket/SSE**, thông báo chỉ **polling 30 s** (§3.11.2) — cơ chế "lắng nghe" không được đặc tả.
- **Sửa**: Thêm 4 sequence: (1) Intake + upload thất bại một phần (rollback hoặc "resume upload"), (2) Predict timeout → Manual Mode, (3) Lease bị cướp/hết hạn khi `POST /review` (kèm lưu nháp), (4) Hai tab cùng người. Đặc tả cơ chế lắng nghe: `GET /api/v1/cases/{id}/lease/status` polling 5 s khi ở chế độ chỉ đọc (hoặc SSE `text/event-stream`), dừng khi tab ẩn.

---

# SECTION 4: CÁC TÌNH HUỐNG BIÊN LÂM SÀNG & HỆ THỐNG CHƯA ĐƯỢC XỬ LÝ

| # | Tình huống | Vì sao spec chưa xử lý | Hành vi đề xuất | Liên quan |
|:--|:---|:---|:---|:---|
| E-01 | **U nang phức tạp hai bên** (`BILATERAL`, mỗi bên một tổn thương O-RADS khác nhau) | `evaluate-multi` không nói mức của ca; BR-003 chỉ đòi 2 ảnh | Hiển thị **mức theo từng bên** + mức ca = cao nhất; ADNEX chạy cho tổn thương nghi ngờ nhất; bắt buộc nhập `contralateral_status` | DEF-061, DEF-027 |
| E-02 | **Bóng cản âm che đường viền sau** của tổn thương | AI có thể bắt thiếu biên sau; không có cờ "biên không xác định" | Cho phép bác sĩ đánh dấu cung biên "không xác định" (`boundary_uncertain=true`); D1/D2 hiển thị kèm "≥"; CDSS không tự suy ra B3 | DEF-035, DEF-061 |
| E-03 | **Mất điện/crash giữa lúc suy luận hoặc giữa lúc `POST /review`** | Không nói dọn `predictions` dở dang; SQLite WAL vẫn cần `synchronous` chuẩn | `PRAGMA synchronous=FULL` cho DB lâm sàng; `predictions.status = RUNNING/DONE`, quét khi khởi động đánh `ABORTED`; bản nháp IndexedDB (DEF-062) | DEF-036, DEF-057 |
| E-04 | **Màn hình đa DPI** (kéo cửa sổ từ 1080p 100 % sang 4K 150 %) | Canvas không nghe `devicePixelRatio`/`matchMedia` | Lắng nghe `resolution` media query, tính lại backing store, giữ nguyên `imgPt` | DEF-037 |
| E-05 | **Ảnh siêu âm có đo caliper/chữ burned-in của máy** | Chỉ có `enable_caliper_removal` (API-089), không nêu hậu quả khi xóa sai (che mất biên) | Hiển thị lớp xóa như overlay có thể bật/tắt, lưu `inpaint_mask`; không dùng ảnh đã inpaint cho huấn luyện | DEF-033 |
| E-06 | **DICOM nhiều khung hình (cine) / nén JPEG2000 / không có PixelSpacing** | Spec chỉ nói "đơn khung hình"; không nêu từ chối | `422 ERR_DICOM_MULTIFRAME` hoặc lấy khung đại diện có xác nhận; transfer syntax không hỗ trợ ⇒ 415; thiếu spacing ⇒ chế độ `px` + chặn CDSS theo mm (bắt hiệu chuẩn) | DEF-032, DEF-035 |
| E-07 | **Bác sĩ nạp ảnh bên Phải nhưng gán `LEFT`** | Không có kiểm tra chéo `ovary_side` ↔ `laterality` ↔ nhãn hình | Cảnh báo không chặn: nếu `ovary_side=RIGHT` mà ảnh gắn `L` ⇒ xác nhận | DEF-034 |
| E-08 | **Hai bác sĩ trên cùng PC (đổi ca trực) khi lease còn hiệu lực** | Token chung `localStorage` | Đăng xuất bắt buộc giải phóng lease & xóa bản nháp; đăng nhập mới thấy cảnh báo | DEF-019 |
| E-09 | **Bệnh nhân chụp lần hai cùng ngày** | `visit` theo ngày? Một bệnh nhân nhiều `visit`/ngày? | Quy tắc: tái sử dụng `visit` mở trong ngày cùng cơ sở, `visit_no` theo ca | DEF-034 |
| E-10 | **Mask rỗng hợp lệ** (buồng trứng bình thường) vs "AI chưa chạy" | `is_empty_mask` (DB-008) và `REJECTED_ALL` có thể giao nhau | `is_empty_mask=true` chỉ đặt khi bác sĩ xác nhận hộp "Không có tổn thương"; đo = `NULL` | DEF-028, DEF-035 |
| E-11 | **Tổn thương chạm biên ảnh / cắt cụt** | Đo D1/D2 sai thấp | Cờ `touches_border`; cảnh báo "đo có thể thấp hơn thực tế" | DEF-035 |
| E-12 | **Thay đổi giờ/ múi giờ** (UTC lưu, hiển thị VN, DST không có) | NFR không có yêu cầu hiển thị | Hiển thị `Asia/Ho_Chi_Minh`, tooltip UTC; so sánh lease dùng UTC | DEF-057 |
| E-13 | **Hết dung lượng đĩa** khi upload/backup | Không có kiểm tra | Kiểm tra `free ≥ 2 × size` trước khi ghi; cảnh báo Admin khi < 10 % | DEF-055 |
| E-14 | **Đổi mô hình AI giữa lúc có ca đang `IN_PROGRESS`** | Hot reload (FN-010) không cách ly | Mô hình mới chỉ áp cho prediction **mới**; reviews giữ `model_sha256`; không đổi giữa phiên bác sĩ | DEF-048 |
| E-15 | **Đồng hồ hệ thống bị chỉnh lùi** (lease/OTP/JWT dựa `now`) | Không đề cập | So `now` với monotonic + chặn khi lệch > 5 phút so với lần ghi cuối | DEF-001 |
| E-16 | **Người dùng bị khóa/xóa khi đang giữ lease & đang vẽ** | Chỉ bump `token_version` | Giải phóng lease ngay (`CASE_LEASE_RELEASED_BY_ADMIN`), tab nhận 401, bản nháp giữ trong IndexedDB cho Admin/ bác sĩ khác xuất | DEF-014, DEF-027 |
| E-17 | **Dữ liệu demo/thật trộn** | `data_origin` chỉ ở HITL | Cột `data_origin` ở `studies`; xuất dataset loại `demo` | DEF-043 |
| E-18 | **Tên tệp Unicode/đường dẫn dài Windows (>260)** | `cv2_imread_unicode` nhắc nhưng chưa nêu giới hạn | Lưu theo UUID; bật long path hoặc giới hạn độ sâu | DEF-032 |

---

# SECTION 5: DANH SÁCH HÀNH ĐỘNG CHÍNH CHO BA/PO (ƯU TIÊN)

### Giai đoạn P0 — Chặn ký duyệt (làm trước khi viết một dòng code)
1. **Chốt DEC-009**: hệ thống đơn, không truy cập LAN; sửa FN-004 AC (DEF-023).
2. **Chốt mô hình 2-actor**: áp dụng T-01…T-38; ADMIN không thao tác lâm sàng (DEF-024); thay ma trận §3.2.3 bằng bản ở 2.2.
3. **Thiết kế lại luồng "Chụp lại"** thành `rescan_flags` + state machine mới (Mục 2.3, DEF-026, DEF-027).
4. **Thống nhất enum trạng thái/hành động/mã lỗi** ở một bảng nguồn (DEF-026, DEF-056).
5. **Khử định danh PHI khi nạp** (DICOM, tên tệp, audit, thông báo) (DEF-033, DEF-034, DEF-054).
6. **Đăng ký công khai**: chặn tự cấp ADMIN, phê duyệt Admin, chọn cơ sở (DEF-006); **thêm FN-011..016**, SCR-013..015 (mục 3.0, DEF-010, DEF-013).
7. **Chốt chính sách phiên & mật khẩu** (TTL, ngưỡng khóa, Argon2id, policy) và sửa mọi chỗ mâu thuẫn (DEF-001, 002, 021).
8. **Bảng quyết định CDSS đầy đủ + bộ test vàng** do bác sĩ CĐHA ký (DEF-061).

### Giai đoạn P1 — Trước khi bắt đầu phát triển tính năng
9. Mô hình phiên theo thiết bị `auth_sessions`, refresh xoay vòng, token trong cookie HttpOnly, CSP không `unsafe-inline` (DEF-014, 015, 018, 019).
10. `ON DELETE`/`RESTRICT`, `facility_id NOT NULL`, `doctor_id` FK bắt buộc (DEF-040, 041, 042).
11. Lease: heartbeat có điều kiện, `epoch`, `BEGIN IMMEDIATE`, `expected_review_revision` (DEF-029, 030, 044).
12. `dataset_split` xác định, `content_group_id` (DEF-043).
13. Chuẩn hóa API: dọn alias, 201/204, bảng lỗi theo API, lược đồ lỗi problem+json (DEF-047, 049, 050); bổ sung 11 endpoint còn thiếu (DEF-048).
14. Intake: mô hình dữ liệu, PID nguồn, `menopause_status`, `visit` (DEF-034).
15. Chính sách WORM thực thi bằng trigger + chuỗi băm (DEF-063).

### Giai đoạn P2 — Hoàn thiện tài liệu
16. Viết lại NFR theo mẫu đo được + thêm NFR-021..030 (DEF-057); sửa lỗi TAB (DEF-058).
17. Đặc tả canvas (§3.8.3), phím tắt, kho màn hình 17 mục (DEF-037, 038, 039).
18. Job: thêm cột, backoff, catch-up, sao lưu kèm ảnh + mã hóa; JOB-005..007 (DEF-008, 045, 055).
19. Thông báo: bảng sự kiện mới, `dedup` đúng (DEF-054).
20. Sequence ngoại lệ (4 sơ đồ) và cơ chế lắng nghe lease (DEF-064); bản nháp offline an toàn (DEF-062).
21. **Dựng lại RTM**, bỏ khẳng định "PASS/100 %" không có bằng chứng; thêm test âm/biên (DEF-059); cập nhật số liệu SRC (DEF-060).
22. Phụ lục: Glossary mới (rescan flag, lease epoch, content group), và ADR DEC-009..DEC-014 (2 actor; không LAN; phiên theo thiết bị; xóa mềm/void; split xác định; WORM bằng chuỗi băm).

### Tiêu chí "sẵn sàng ký duyệt"
- Không còn chuỗi `TECHNICIAN|KTV|operator_name|technician_id|correction-technicians` (kiểm bằng `grep -riE`).
- Mọi số liệu (số endpoint, số lỗi, số bảng) sinh tự động từ nguồn (script) thay vì viết tay.
- 100 % FN/BR/ERR có ít nhất một test ID thật, kèm kết quả CI.
