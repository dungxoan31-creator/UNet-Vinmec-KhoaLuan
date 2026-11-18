# BÁO CÁO RED-TEAM AUDIT — SYSTEM_SPECIFICATION.md

**Đối tượng:** hệ thống hỗ trợ phân đoạn và đánh giá siêu âm buồng trứng Human-in-the-Loop, nghiên cứu RUO.  **Ngày rà soát:** 08/11/2026. **Nguồn nội bộ:** chỉ `SYSTEM_SPECIFICATION.md` (2.136 dòng, 26 bảng, 124 API) và chỉ thị audit người dùng. **Nguồn bên ngoài được phân biệt:** ACR O-RADS US v2022 và HHS HIPAA Guidance.

**Phương pháp:** đối chiếu liên chương có ghi số dòng, rà mã/luồng, kiểm tra consistency và khả năng kiểm thử; **KHÔNG** chạy app, không đọc repository nguồn, không xác minh thật các file `tests/`, không sửa mã nguồn hoặc đặc tả gốc. Vì vậy mọi finding là lỗi/thiếu sót *trong tài liệu*, không được tự coi là bug đã tái hiện trong code.

## SECTION 1 — EXECUTIVE RED-TEAM SUMMARY

**Tổng số phát hiện:** **88** khi đếm từng DEF một lần, gồm **BLOCKER 12**, **HIGH 57**, **MEDIUM 17**, **LOW 2**. Phân loại theo rủi ro thiết kế/đặc tả, chưa xác minh khai thác trên ứng dụng.

**Verdict:** `NOT SIGN-OFF / NOT PRODUCTION-READY`. Hai Actor `DOCTOR` + `ADMIN` là kiến trúc khả thi nếu toàn bộ intake/upload/calibration/review/re-upload/CDSS thuộc DOCTOR, quản trị/cấu hình/backup thuộc ADMIN; nhân viên, hội đồng thẩm định, AI engine là stakeholder hoặc service, không phải vai trò đăng nhập thứ ba. `TECHNICIAN` không được còn trong enum role, RBAC, assignment, UI, API, DB, notifications, sequence, RTM hay mẫu dữ liệu. Không nên tiếp tục đưa logic theo 3 Actor vào triển khai.

**Lỗ hổng trọng tâm:** deadlock khi bỏ vai trò Technician; lệch enum trạng thái và API; dữ liệu định danh/địa chỉ tệp; đo mm nếu spacing không phù hợp; CDSS O-RADS hạ nguy cơ theo một dấu hiệu; stale risk assessment; CaseLease thiếu atomic CAS; sao lưu chưa đủ dữ liệu; tuyên bố kiểm thử PASS mà không có chứng cứ.

**Kết quả kiểm đếm tĩnh:** 124 mã API-001..API-124 đều có một dòng catalog (không thiếu ID); 26 DB-001..DB-026 đều có mục Data Dictionary; 12 SCR-001..SCR-012 và 20 ERR-001..ERR-020 đều có dòng mô tả. Sự hiện diện trong spec không chứng minh endpoints/tests/schema tồn tại trong code.

### Ngưỡng phê duyệt sau khi sửa

Không còn role ngoài DOCTOR/ADMIN ở bất kỳ path nghiệp vụ; 0 transition không có actor; 0 cross-facility read/write; thông số đo không bị đoán khi thiếu calibration; CDSS thiếu thông tin không tự chốt phân tầng; 124 API có hợp đồng và test IDs được đối chiếu; 26 bảng có FK/unique/check/index/deletion policy; dữ liệu nghiên cứu khử PHI; RUO và endpoint PDF lock được kiểm chứng server-side; RTM có bằng chứng tái lập; các BLOCKER/HIGH được triệt tiêu và clinical sign-off thực tế được ghi nhận.

## SECTION 2 — TECHNICIAN REMOVAL & STRICT TWO-ACTOR BLUEPRINT

### 2.1 Impact matrix (tập trung vào các điểm chịu tác động)

| Hạng mục | Vị trí | Quyết định thay đổi |
|---|---|---|

| Actors / mô tả | §1 L48; §3.1.4 L139; §3.2.1 L175 | Xóa TECHNICIAN; DOCTOR chịu toàn bộ tác nghiệp chuyên môn. |

| RBAC matrix | §3.2.3 L193-219 | Xóa cột TECHNICIAN; DOCTOR được C/R/U danh sách, intake, upload, calibration; ADMIN chỉ quản trị. |

| Feature inventory | FEAT-004/005/006/017/028 L237-261 | Gán Doctor; loại bỏ phân công đến KTV, thông báo bàn giao. |

| FN specs | FN-002/003 L299-362 | Actor DOCTOR; bổ sung tiền điều kiện và upload/replace có lease. |

| Use cases / Mermaid | UC-001/003/004/012 L557-629 | Xóa actor Tech và các cạnh Tech; UC-012 đổi nội bộ hoặc loại bỏ. |

| Sequence intake | §3.6.1 L682-710 | Actor Doctor, thêm lỗi upload, idempotency, lease và logout. |

| State machine | §3.7.2 L788-807 | Bỏ CORRECTION_REQUESTED; dùng cờ ảnh cần bổ sung trong IN_PROGRESS. |

| Screens | SCR-005/008/007 L820-857 | Intake Doctor-only; approval gộp thành worklist; CTA bổ sung ảnh. |

| Database | DB-022 L1280-1294 | Bỏ technician_id hoặc loại bỏ correction_requests, migration giữ audit history. |

| Notifications | DB-021 L1270; EVT-01..04 L1800-1803 | Không gửi TECHNICIAN; sự kiện bên nhận DOCTOR/ADMIN. |

| APIs | API-049/050/114/115/116 L1510-1514 | Loại bỏ -114; hợp nhất các route corrections hoặc đóng nghiệp vụ. |

| API examples | API-043 L1667; API-089 L1692 | Bỏ operator_name/KTV calibration; metadata actor suy ra từ token. |

| Security & error copy | L1425,L1872,L1916,L1995 | Xóa mô tả KTV trong 403, privacy, audit, caliper lỗi. |

| RTM / assumptions / checklist | L2068,L2080-2082,L2123 | Viết test Doctor self-service, bỏ phụ thuộc KTV, cập nhật trạng thái audit. |

### 2.2 Phân quyền chuẩn sau hội tụ

| Hành vi | DOCTOR | ADMIN | Kiểm soát bổ sung |
|---|:---:|:---:|---|

| Đăng nhập/đổi mật khẩu | ✓ | ✓ | JWT role+facility+token_version |

| Tạo/sửa danh sách bệnh nhân | C/R/U | C/R/U* | Cùng facility; không hard-delete |

| Tạo visit/study, upload/replace ảnh | C/R/U | R* | Chỉ DOCTOR; lease/revision theo bước |

| Gán ca hoặc nhận ca | U | U* | Không vượt facility |

| Phân đoạn, caliper, HITL, CDSS | E/C/U | — | Doctor confirmation, active lease |

| Xem worklist/preview RUO | R | R* | Least-privilege, no official PDF |

| Quản lý users, facilities, departments | — | C/R/U | Global admin chỉ khi cờ được server xác nhận |

| Model registry, settings, audit, backup/export | — | E | Privilege elevated, audit, approval |

`*` ADMIN chỉ truy cập metadata/dữ liệu cho mục đích quản trị theo chính sách nội bộ; không sửa đánh giá lâm sàng thay bác sĩ. `DELETE` nghiệp vụ là vô hiệu hóa hoặc quy trình xóa có kiểm toán; không ngầm cấp xóa cứng thông tin y tế.

### 2.3 Quy trình hai Actor mới

1. `DOCTOR` xác thực, chọn cơ sở theo quyền server, tìm/tạo patient directory và liên kết Visit (không tự sinh bệnh nhân giả).
2. DOCTOR tạo Study với `Idempotency-Key`, kiểm tra `ovary_side` và trạng thái bên đối diện, giữ study trong PENDING.
3. DOCTOR tải ảnh đầu vào. Server kiểm tra nội dung thật của DICOM/PNG/JPEG, dung lượng, metadata, laterality, PHI flag, giải mã; chỉ tiếp tục nếu ảnh hợp lệ.
4. Khi DOCTOR mở Workstation, server cấp CaseLease atomic. Khi ảnh không đạt, bác sĩ đánh dấu `NEEDS_REUPLOAD`, nhập lý do, nạp ảnh thay thế trên chính ca. Ảnh cũ không bị xóa không thể phục hồi nếu đang nằm trong lịch sử rà soát.
5. AI phân đoạn hoặc bác sĩ vẽ tay; DOCTOR hiệu chuẩn/đo theo ảnh nguồn, rà từng region, xác nhận morphology và CDSS đầy đủ.
6. Khi lưu, backend kiểm tra role+facility+study+image+lease+revision+mask hash, commit atomic và xác nhận.
7. DOCTOR xem trước kết quả RUO. Xuất PDF phiếu chẩn đoán chính thức bị khóa ở server; ADMIN mới có thể xuất nghiên cứu sau kiểm định khử định danh.

### 2.4 Drop-in replacement: state machine

```mermaid
stateDiagram-v2
    [*] --> PENDING: DOCTOR tạo Study
    PENDING --> IN_PROGRESS: DOCTOR tải ảnh hợp lệ
    IN_PROGRESS --> IN_PROGRESS: Đánh dấu NEEDS_REUPLOAD trên ảnh
    IN_PROGRESS --> IN_PROGRESS: DOCTOR nạp ảnh thay thế
    IN_PROGRESS --> REVIEWED: DOCTOR xác nhận đầy đủ và lưu revision
    REVIEWED --> IN_PROGRESS: DOCTOR mở phiên rà soát mới được phép
    REVIEWED --> LOCKED: DOCTOR hoàn tất ca theo quy tắc
    LOCKED --> [*]
```

**Nguyên tắc thay thế tại §3.7:** `NEEDS_REUPLOAD` là trạng thái chất lượng ảnh, **không** phải `studies.status` và không cần kỹ thuật viên giải phóng. `REVIEWED→IN_PROGRESS` chỉ khi ca chưa LOCKED và người sửa có lease; mọi revision cũ bất biến.

### 2.5 Drop-in replacement: API và lưu trữ corrections

**Phương án khuyến nghị (giữ lịch sử, không giữ role):** Retire `GET /api/workspace/cases/{id}/correction-technicians` (API-114); deprecate API-115/116 nếu là alias của API-049/050. Chuẩn hóa API mới: `POST /api/cases/{study_id}/images/{image_id}/reupload-requests` (DOCTOR, 201), `POST /api/cases/{study_id}/images/{image_id}/replacements` (DOCTOR, 201, lease); không nhận `technician_id`. Nếu cần giữ backward compatibility, alias vẫn phải có authorization và không chấp nhận role cũ.

```sql
-- Đề xuất DDL mục tiêu (không phải migration chạy ngay trên DB hiện hữu)
CREATE TABLE image_quality_requests (
  id TEXT PRIMARY KEY,
  study_id TEXT NOT NULL REFERENCES studies(id) ON DELETE RESTRICT,
  source_image_id TEXT NOT NULL REFERENCES images(id) ON DELETE RESTRICT,
  created_by_doctor_id TEXT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  resolved_by_doctor_id TEXT REFERENCES users(id) ON DELETE RESTRICT,
  replacement_image_id TEXT REFERENCES images(id) ON DELETE RESTRICT,
  status TEXT NOT NULL CHECK(status IN ('OPEN','RESOLVED','CANCELLED')),
  reason TEXT NOT NULL CHECK(length(trim(reason)) > 0),
  expected_review_revision INTEGER NOT NULL CHECK(expected_review_revision >= 0),
  created_at TEXT NOT NULL,
  resolved_at TEXT
);
CREATE INDEX ix_image_quality_requests_study_status ON image_quality_requests(study_id,status);
```

**Migration:** Không xóa ngay lịch sử `correction_requests`; map các record có KTV sang `legacy_assignee_id` chỉ trong migration log bảo vệ, không expose trên sản phẩm; loại bỏ quyền TECHNICIAN khỏi users sau khi đối chiếu tài khoản, FK và dữ liệu. Không thay hàng loạt bảng khi chưa có database dump và migration/reversibility test.

### 2.6 Drop-in replacement: data contract Pydantic (minh họa chuẩn hóa)

```python
from datetime import date
from enum import Enum
from uuid import UUID
from pydantic import BaseModel, Field, model_validator

class SystemRole(str, Enum):
    DOCTOR = "DOCTOR"
    ADMIN = "ADMIN"

class StudyStatus(str, Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    REVIEWED = "REVIEWED"
    LOCKED = "LOCKED"

class OvarySide(str, Enum):
    LEFT = "LEFT"
    RIGHT = "RIGHT"
    BILATERAL = "BILATERAL"
    UNKNOWN = "UNKNOWN"

class CaseCreateRequest(BaseModel):
    patient_directory_id: UUID | None = None
    patient_name: str | None = Field(default=None, min_length=1, max_length=120)
    birth_year: int | None = Field(default=None, ge=1900)
    study_date: date
    ovary_side: OvarySide
    clinical_indication: str | None = Field(default=None, max_length=2000)
    device_vendor: str | None = Field(default=None, max_length=50)

    @model_validator(mode="after")
    def require_patient_ref_or_name(self):
        if self.patient_directory_id is None and not self.patient_name:
            raise ValueError("Patient directory ID or new patient name is required")
        return self

# NOTE: role, facility_id, doctor_id, operator_name,
# study status and visit_no are trusted server-derived fields.
# Tenant verification, consent, birth-year upper bound, and
# PHI separation require service-level checks, not only Pydantic.
```

**Lưu ý:** Schema trên là gợi ý contract tương thích nội dung FN-002, không được coi là schema thực tế của codebase. `patient_name` chỉ được cho phép trong lớp dữ liệu hành chính sau khi chính sách PHI được phê duyệt; nghiên cứu không nhận trường này. Khi cần patient_age, định nghĩa một field chính thức và quy tắc kiểm tra nhất quán.

### 2.7 Drop-in replacement: transaction, lease, error headers

```http
POST /api/cases HTTP/1.1
Authorization: Bearer <access-token>
Idempotency-Key: <uuidv4>
Content-Type: application/json

# 201 Created khi khởi tạo, replay cùng khóa/payload trả
# cùng resource identity, khóa khác payload -> 409.

POST /api/review HTTP/1.1
Authorization: Bearer <access-token>
X-Case-Lease-Token: <server-issued-token>
X-Case-Page-Instance-Id: <uuidv4>
Idempotency-Key: <uuidv4>
Content-Type: application/json

# Body: study_id, image_id, review_revision_expected,
# mask_rle_source_coordinates, mask_sha256, doctor_action,
# region_assignment_version, calibration_version, clinician_confirmed.
# 409: lease/revision conflict; 422: invalid bounds/zero-length.
```

**Lease renewal:** heartbeat 60s chỉ là hoạt động client. Server kiểm tra lease owner+tab+page+expiry+expected revision trong cùng transaction khi ghi; nếu khởi tạo cùng lúc, chỉ một transaction thắng; khi app thoát đột ngột, TTL bảo đảm cuối cùng có thể acquire lại. HTTP 401 cho token sai/hết hạn, 403 cho role sai, 404 cho cross-facility masked, 409 cho lease/revision conflict.

## SECTION 3 — DEFECT & ANOMALY CATALOG

Mỗi bản ghi trình bày đủ schema yêu cầu: ID, phân loại, vị trí, mức độ, góc nhìn, nguyên nhân và **đoạn thay thế để chèn vào tài liệu**, không mặc nhiên là mã nguồn đã được sửa.

### DEF-001 — [BLOCKER] RBAC & Actor Model

- **Document Reference:** §1 L48; §3.1.4 L137-141; §3.2.1 L170-179
- **Perspective Impacted:** PO, BA, Dev
- **Root Cause & Description:** Đặc tả vẫn định nghĩa ba Actor và ghi cả TECHNICIAN dưới ACT-02; sai ràng buộc kiến trúc hai vai trò.
- **Proposed Correction / Drop-in Replacement:**

> Hệ thống chỉ có hai vai trò được cấp quyền: `DOCTOR` và `ADMIN`. Các đối tượng nghiên cứu, mô hình AI và dịch vụ không phải Actor có thể đăng nhập; mọi tài khoản TECHNICIAN cũ bị vô hiệu hóa hoặc chuyển DOCTOR theo phê duyệt của ADMIN.


### DEF-002 — [BLOCKER] RBAC & Actor Model

- **Document Reference:** §3.2.3 L193-219; FEAT-006 L239
- **Perspective Impacted:** PO, BA, Dev
- **Root Cause & Description:** Bác sĩ cần tự tiếp nhận nhưng bảng quyền chỉ cấp READ danh sách; người dùng bị chặn ngay bước tạo hồ sơ bệnh nhân.
- **Proposed Correction / Drop-in Replacement:**

> `DOCTOR`: `patient_directory` có quyền C/R/U trong cùng cơ sở, không có quyền xóa cứng; `ADMIN`: C/R/U và vô hiệu hóa theo phạm vi; mọi write phải kiểm tra `facility_id` phía server.


### DEF-003 — [HIGH] RBAC & Actor Model

- **Document Reference:** §3.2.3 L195; §3.3 L235; API-036 L1449
- **Perspective Impacted:** Security, PO, Dev
- **Root Cause & Description:** Đăng ký công khai nhưng tài liệu ma trận trình bày Admin có quyền tạo đăng ký; không chỉ rõ cơ chế chống người dùng tự cấp ADMIN hoặc giả danh bác sĩ.
- **Proposed Correction / Drop-in Replacement:**

> `POST /api/auth/register` chỉ có thể tạo `DOCTOR` ở trạng thái `PENDING_APPROVAL`, không chấp nhận `role`, `facility_id` hoặc `is_global_admin` từ client; `ADMIN` được tạo qua kênh quản trị bảo vệ.


### DEF-004 — [HIGH] RBAC & Actor Model

- **Document Reference:** §3.2.3 L199-219; FN-005 L395; MOD-AI L205
- **Perspective Impacted:** BA, Dev, Security
- **Root Cause & Description:** ADMIN được cấp chạy AI, đánh giá CDSS và Caliper dù đó là quyết định chuyên môn của DOCTOR; quyền này có thể vi phạm separation of duties.
- **Proposed Correction / Drop-in Replacement:**

> `ADMIN` quản trị cấu hình và xem metadata theo phạm vi, không tạo/sửa đánh giá lâm sàng; chỉ `DOCTOR` có thể chạy inference, hiệu chuẩn, duyệt mask và đánh giá CDSS trên ca được phân quyền.


### DEF-005 — [BLOCKER] RBAC & Actor Model

- **Document Reference:** §3.2.2 L183-188; DB-005 L969; DB-002 L904
- **Perspective Impacted:** Security, Dev
- **Root Cause & Description:** Bảng `studies`, `visits` cho phép `facility_id=NULL`, trong khi quyền cách ly phụ thuộc so sánh facility; thiếu chính sách cho bản ghi mồ côi và chuyển cơ sở.
- **Proposed Correction / Drop-in Replacement:**

> Với dữ liệu ca thật: `studies.facility_id`, `visits.facility_id`, `patients.facility_id` phải có giá trị; backend xác thực facility của quan hệ cha/con và từ chối cross-facility kể cả với ID hợp lệ.


### DEF-006 — [HIGH] RBAC & Actor Model

- **Document Reference:** §3.5.1 L555-574; §3.5.2 L576-633
- **Perspective Impacted:** BA, PO
- **Root Cause & Description:** Ma trận UC-001/003/004/012, nút `Tech` trong Mermaid và các cạnh kết nối vẫn tồn tại; sơ đồ không phản ánh hai Actor.
- **Proposed Correction / Drop-in Replacement:**

> UC-001/003/004 chỉ gắn `DOCTOR` (UC-001 gắn thêm ADMIN); UC-012 loại bỏ hoặc chuyển thành thao tác đánh dấu `NEEDS_REUPLOAD` của DOCTOR; xóa actor `Tech` khỏi sơ đồ.


### DEF-007 — [HIGH] RBAC & Actor Model

- **Document Reference:** §3.6.1 L682-710; §3.16 ASM-004 L2082
- **Perspective Impacted:** BA, Tester
- **Root Cause & Description:** Sequence intake dùng `Tech` làm actor; giả định đào tạo còn KTV; không có kiểm tra bác sĩ tự làm từ đầu đến cuối.
- **Proposed Correction / Drop-in Replacement:**

> Trong mọi sơ đồ sequence và giả định vận hành, actor tác nghiệp là `Doctor`; kiểm thử E2E bắt đầu từ DOCTOR đăng nhập rồi tạo bệnh nhân, lượt khám, ca và nạp ảnh.


### DEF-008 — [BLOCKER] State Machine Deadlock

- **Document Reference:** §3.7.2 L785-807; DB-005 L961
- **Perspective Impacted:** BA, Dev, Tester
- **Root Cause & Description:** Máy trạng thái chứa `CORRECTION_REQUESTED` nhưng enum cột `studies.status` chỉ liệt kê PENDING/IN_PROGRESS/REVIEWED/LOCKED; không có TECHNICIAN để giải phóng.
- **Proposed Correction / Drop-in Replacement:**

> Loại bỏ `CORRECTION_REQUESTED` khỏi `studies.status`. Khi ảnh thiếu/sai, giữ ca `IN_PROGRESS` và đặt `images.quality_status='NEEDS_REUPLOAD'`; DOCTOR thay ảnh, yêu cầu được kết thúc khi ảnh mới được kiểm tra thành công.


### DEF-009 — [HIGH] Functional Logic

- **Document Reference:** FEAT-017 L250; UC-012 L568; API-049/050/115/116 L1510-1514
- **Perspective Impacted:** PO, BA
- **Root Cause & Description:** Cùng một thao tác yêu cầu chụp lại có hai nhóm endpoint và hai đường đi song song; vai trò nhận không còn.
- **Proposed Correction / Drop-in Replacement:**

> Chỉ giữ một hành vi nội bộ do DOCTOR sở hữu: tạo cờ thiếu ảnh, lý do và ảnh nguồn cần thay. Không tạo assignment tới TECHNICIAN, không phát thông báo tới vai trò đã xóa.


### DEF-010 — [HIGH] DB Schema & Integrity

- **Document Reference:** DB-022 L1280-1294; §3.9.3 L1364
- **Perspective Impacted:** DBA, Dev
- **Root Cause & Description:** `correction_requests.technician_id` là FK chết; trạng thái PENDING/IN_PROGRESS/RESOLVED/REJECTED dựa vào hai người xử lý.
- **Proposed Correction / Drop-in Replacement:**

> Nếu giữ lịch sử, chuyển thành `image_quality_requests` có `created_by_doctor_id`, `resolved_by_doctor_id`, `source_image_id`, `replacement_image_id`, `reason NOT NULL`, `status CHECK(status IN ('OPEN','RESOLVED','CANCELLED'))`.


### DEF-011 — [HIGH] UI-UX Micro-Flow

- **Document Reference:** SCR-005/SCR-008 L820-823; SCR-007 L857
- **Perspective Impacted:** User, PO
- **Root Cause & Description:** Màn hình tiếp nhận và hàng đợi duyệt vẫn gắn TECHNICIAN; nút Yêu Cầu Chụp Lại gửi tới người không tồn tại.
- **Proposed Correction / Drop-in Replacement:**

> SCR-005 chỉ DOCTOR; SCR-008 đổi thành danh sách cá nhân `Ca cần bổ sung ảnh` hoặc gộp vào SCR-006; thay CTA bằng `Đánh dấu ảnh cần bổ sung` và `Tải ảnh thay thế`.


### DEF-012 — [HIGH] Functional Logic

- **Document Reference:** EVT-NOTIF-01..04 L1800-1803; DB-021 L1270
- **Perspective Impacted:** BA, Dev
- **Root Cause & Description:** Bốn loại thông báo còn ngữ nghĩa kỹ thuật viên/bàn giao; phát tới người nhận không còn trong bảng users.
- **Proposed Correction / Drop-in Replacement:**

> Định tuyến chỉ tới DOCTOR được phân công hoặc ADMIN theo sự kiện quản trị: `STUDY_CREATED`, `CASE_ASSIGNED`, `IMAGE_REUPLOAD_NEEDED`, `IMAGE_REUPLOADED`, `LEASE_EXPIRING`.


### DEF-013 — [HIGH] Functional Logic

- **Document Reference:** FN-002 L299-332; DB-002 L902-909; DB-005 L957-968
- **Perspective Impacted:** BA, Dev
- **Root Cause & Description:** Tên feature khởi tạo Visit/Study nhưng luồng chỉ ghi `studies`; `visit_no` 6 số và `visit_code` VIS-YYYYMMDD-HEX tồn tại song song, không chỉ rõ tương quan.
- **Proposed Correction / Drop-in Replacement:**

> Đặc tả một giao dịch tạo hoặc liên kết `visit`, tạo `study`, trả `visit_id`, `visit_code`, `visit_no`, chỉ rõ chu kỳ/phạm vi duy nhất của từng mã; nếu không dùng mã kép, bỏ một mã.


### DEF-014 — [HIGH] DB Schema & Integrity

- **Document Reference:** FN-002 L306-323; DB-003 L918-927; DB-004 L936-943
- **Perspective Impacted:** Security, BA
- **Root Cause & Description:** Intake chỉ bắt buộc tên và không khai báo PID nguồn, nhưng lại yêu cầu tạo `anonymized_pid=HMAC(source_PID)`; không thể sinh định danh ổn định có căn cứ.
- **Proposed Correction / Drop-in Replacement:**

> Nếu không có mã định danh nguồn được phép, cấp UUID ngẫu nhiên cho hồ sơ nghiên cứu; chỉ tạo HMAC khi thật sự có mã nguồn hợp lệ theo quy trình tách định danh và quản lý khóa.


### DEF-015 — [BLOCKER] NFR & Security

- **Document Reference:** FN-002 L306-313; API-043 L1660-1682; BR-002 L758-760
- **Perspective Impacted:** Security, PO
- **Root Cause & Description:** Yêu cầu không lưu PHI đối lập với payload `patient_name`, `notes`, danh sách `display_name` và phần xem trước API. Tài liệu chưa phân định dữ liệu hành chính với dữ liệu nghiên cứu.
- **Proposed Correction / Drop-in Replacement:**

> Chia `clinical_identity_store` và `research_store` theo mục đích, quyền, thời hạn; nghiên cứu/exports không chứa tên, ghi chú chưa làm sạch PHI, tài nguyên định danh hoặc liên kết tái nhận dạng.


### DEF-016 — [BLOCKER] NFR & Security

- **Document Reference:** ASM-002 L2080; FN-003 L350-353; §3.12.2 L1864-1875
- **Perspective Impacted:** Security, User
- **Root Cause & Description:** Ẩn danh dựa vào giả định KTV đã che thông tin burned-in; khi bỏ KTV, bước bảo vệ duy nhất biến mất; DICOM và PNG có thể mang PHI.
- **Proposed Correction / Drop-in Replacement:**

> Trước khi tạo dữ liệu nghiên cứu/exports: áp dụng kiểm tra bắt buộc metadata DICOM, overlay, burned-in text và cơ chế xác nhận đã khử định danh; ảnh chưa an toàn phải bị chặn export, không tự tuyên bố OCR đã xử lý.


### DEF-017 — [HIGH] NFR & Security

- **Document Reference:** §3.12.2 L1865-1869; NFR-014 L1943
- **Perspective Impacted:** Security, PO
- **Root Cause & Description:** HMAC một trường không làm toàn bộ hồ sơ thành ẩn danh; mô tả `ngăn chặn hoàn toàn` trái với rủi ro PHI từ ảnh, notes và metadata.
- **Proposed Correction / Drop-in Replacement:**

> Thay khẳng định bằng: `HMAC hỗ trợ giả danh hóa mã định danh; việc khử định danh tổng thể chỉ được kết luận sau đánh giá ảnh, metadata, văn bản, tập dữ liệu và khả năng liên kết lại`.


### DEF-018 — [HIGH] NFR & Security

- **Document Reference:** FN-001 L285-286; §3.12.3 L1881-1891
- **Perspective Impacted:** Security, Dev
- **Root Cause & Description:** JWT lưu `localStorage` với CSP cho phép `unsafe-inline`; lỗ hổng XSS có thể dẫn tới lộ token; chưa có chiến lược lưu trữ/thu hồi an toàn.
- **Proposed Correction / Drop-in Replacement:**

> Ưu tiên session an toàn trong bộ nhớ hoặc cookie HttpOnly/SameSite tùy kiến trúc; bỏ inline script không cần thiết, chống XSS theo ngữ cảnh output, kiểm tra CSRF nếu dùng cookie.


### DEF-019 — [HIGH] NFR & Security

- **Document Reference:** §3.12.4 L1895-1897; DEC-008 L2098
- **Perspective Impacted:** Security, DBA
- **Root Cause & Description:** SQLite file-level cho tiến trình có quyền ghi, `không có API DELETE` không tạo WORM bất biến trước quản trị hệ điều hành hoặc sửa file.
- **Proposed Correction / Drop-in Replacement:**

> Diễn đạt `append-only ở tầng ứng dụng`; bổ sung hash chain ký, xuất mốc kiểm toán ra nơi độc lập, quyền tệp hệ điều hành, kiểm thử phát hiện sửa trái phép; không tuyên bố WORM tuyệt đối.


### DEF-020 — [HIGH] NFR & Security

- **Document Reference:** FN-001 L293-295; API-033 L1628-1632
- **Perspective Impacted:** Security, QA
- **Root Cause & Description:** Tài liệu chứa ví dụ mật khẩu demo cố định và một số payload đăng nhập; có nguy cơ bị sao chép vào môi trường thực tế.
- **Proposed Correction / Drop-in Replacement:**

> Xóa credential mẫu có thể đăng nhập; dùng `<test-password-from-secret-store>` trong test fixture, test tài khoản không tồn tại trong dữ liệu thật và đổi secret nếu đã sử dụng.


### DEF-021 — [HIGH] API Contract

- **Document Reference:** FN-001 L283; FEAT-001 L234; §3.12.1 L1851-1853; API-033 L1639
- **Perspective Impacted:** Dev, QA
- **Root Cause & Description:** Ba thời hạn JWT mâu thuẫn: 8 giờ trong FN/feature, 60 phút trong bảo mật, 3600 giây ở response.
- **Proposed Correction / Drop-in Replacement:**

> Chốt `access_token_ttl=3600s`, `refresh_token_ttl=7d` hoặc giá trị khác được phê duyệt; sửa đồng nhất FN-001, FEAT-001, API-033, §3.12 và test.


### DEF-022 — [HIGH] API Contract

- **Document Reference:** FN-001 L278-291; API-033 L1652-1654; §3.12.3 L1886-1888
- **Perspective Impacted:** Dev, QA
- **Root Cause & Description:** Ngưỡng đăng nhập sai là 30 lần không có cửa sổ rõ ở FN-001, nhưng hợp đồng API và bảo mật quy định 5 lần/15 phút.
- **Proposed Correction / Drop-in Replacement:**

> Thống nhất `5 lần thất bại trong cửa sổ 15 phút, khóa 15 phút`, 429 kèm `Retry-After`; đo và khóa theo cấu hình đã duyệt, không tiết lộ tồn tại username.


### DEF-023 — [HIGH] API Contract

- **Document Reference:** API-033 L1446; API-035 L1448; §3.12.1 L1851-1857
- **Perspective Impacted:** Security, Dev
- **Root Cause & Description:** Refresh Token 7 ngày nhưng endpoint `/refresh` yêu cầu `Authorization` không mô tả bearer nào; logout tăng token_version của cả người dùng, chưa nêu revoke từng thiết bị.
- **Proposed Correction / Drop-in Replacement:**

> Mô tả rõ refresh-token rotation, lưu hash `jti`, reuse detection, thu hồi cấp phiên/cấp tài khoản và chính xác body/cookie của API-035; không dựa vào access token đã hết hạn.


### DEF-024 — [HIGH] API Contract

- **Document Reference:** FN-003 L344; ERR-012 L1988; NFR-008 L1937
- **Perspective Impacted:** BA, QA
- **Root Cause & Description:** FN-003 tối đa 25MB; ERR-012/NFR-008 ghi 50MB; UI hoặc máy chủ sẽ hành xử không nhất quán.
- **Proposed Correction / Drop-in Replacement:**

> Chốt `MAX_UPLOAD_BYTES=26214400` (25 MiB) cho mọi mô tả và lỗi `413`; nêu rõ giới hạn tổng lô nếu có upload nhiều ảnh.


### DEF-025 — [HIGH] Functional Logic

- **Document Reference:** FN-003 L350-355; DB-008 L1011
- **Perspective Impacted:** DBA, Dev
- **Root Cause & Description:** FN-003 chống trùng `(study_id, hash)` nhưng Data Dictionary đánh dấu `source_content_sha256` UQ toàn cục; upload một ảnh hợp lệ vào hai ca bị chặn.
- **Proposed Correction / Drop-in Replacement:**

> Thay unique đơn cột bằng `UNIQUE(study_id, source_content_sha256)`; chỉ tính hash trên byte và lưu theo transaction/idempotency nhất quán.


### DEF-026 — [HIGH] API Contract

- **Document Reference:** FN-002 L314-324; API-043 L1459; API-043 L1656-1682
- **Perspective Impacted:** BA, Dev
- **Root Cause & Description:** `Idempotency-Key` tùy chọn ở FN-002 nhưng hợp đồng yêu cầu; 201 trong FN-002 nhưng 200 trong catalog và ví dụ.
- **Proposed Correction / Drop-in Replacement:**

> `POST /api/cases`: bắt buộc `Idempotency-Key`, trả `201 Created` khi mới tạo và trả lại cùng kết quả nếu retry cùng khóa/payload; cùng khóa khác payload trả 409.


### DEF-027 — [HIGH] API Contract

- **Document Reference:** FN-002 L305-314; API-043 L1660-1680
- **Perspective Impacted:** BA, Dev
- **Root Cause & Description:** FN-002 dùng `patient_age`,`ovary_side`,`study_date`, `patient_directory_id`; ví dụ API-043 thay bằng `age`,`menopause_status`,`notes`,`operator_name`, thiếu trường bắt buộc.
- **Proposed Correction / Drop-in Replacement:**

> API-043 sử dụng duy nhất schema `CaseCreateRequest` phù hợp FN-002; bỏ `operator_name`, thêm `ovary_side`, `study_date`, `patient_directory_id`, quy định khóa bí mật do server cấp.


### DEF-028 — [BLOCKER] State Machine Deadlock

- **Document Reference:** FN-002 L322; §3.7.2 L788-807; API-043 L1678; API-090 L1757
- **Perspective Impacted:** BA, Dev, QA
- **Root Cause & Description:** API ví dụ trả `INTAKE`/`ACCEPTED`; trạng thái chính thức là `PENDING`/`IN_PROGRESS`/`REVIEWED`/`LOCKED`; DB check chưa phản ánh enum và có trạng thái không thể truy cập.
- **Proposed Correction / Drop-in Replacement:**

> Chuẩn hóa StudyStatus: `PENDING`, `IN_PROGRESS`, `REVIEWED`, `LOCKED`; `review_action` độc lập: `ACCEPTED_RAW`, `MODIFIED`, `REJECTED_ALL`; API trả các enum này nhất quán.


### DEF-029 — [MEDIUM] Functional Logic

- **Document Reference:** FN-002 L319-327; BR-001 L755-757
- **Perspective Impacted:** BA, Dev
- **Root Cause & Description:** Sau 999999 lượt, tài liệu trả 500 Internal Server Error, nhưng đó là tình huống công suất nghiệp vụ dự kiến; chuỗi singleton thiếu chính sách mở rộng.
- **Proposed Correction / Drop-in Replacement:**

> Khi hết không gian 6 số, trả `409 VISIT_NUMBER_EXHAUSTED` và không tạo ca; nêu cách quay vòng theo năm/cơ sở hoặc mở rộng mã sau khi phê duyệt.


### DEF-030 — [MEDIUM] DB Schema & Integrity

- **Document Reference:** §3.9.1 L870-873; DB-007 L990; DB-011 L1070; DB-014 L1125
- **Perspective Impacted:** DBA
- **Root Cause & Description:** Quy ước PK luôn `id UUID` mâu thuẫn bảng `case_leases.study_id`, `active_learning_queue.review_id`, các bảng region khóa `request_id`.
- **Proposed Correction / Drop-in Replacement:**

> Sửa quy ước: PK dùng UUID hoặc khóa nghiệp vụ có ghi rõ ngoại lệ cho bảng lease/queue/event/sequence; mô tả ràng buộc tại từng bảng.


### DEF-031 — [HIGH] API Contract

- **Document Reference:** FN-004 L373-384; API-118 L1474
- **Perspective Impacted:** Dev, QA
- **Root Cause & Description:** Lease đầu vào có `tab_id`,`page_instance_id`, nhưng catalog chỉ nêu generic body, không có request/response schema, token hashing/scope, chính sách takeover.
- **Proposed Correction / Drop-in Replacement:**

> Đặc tả `LeaseAcquireRequest(tab_id,page_instance_id)`, `LeaseResponse(lease_token,expires_at,owner_display)` và server validate tab+page+user+study cho mọi ghi; không cho client tự chọn lease token.


### DEF-032 — [BLOCKER] DB Schema & Integrity

- **Document Reference:** DB-007 L985-996; FN-004 L376-382
- **Perspective Impacted:** DBA, Dev, QA
- **Root Cause & Description:** Chưa có thuật toán CAS (compare-and-swap) khi hai request cùng lấy lease; WAL không tự bảo đảm một lần so sánh rồi ghi trong các transaction tách.
- **Proposed Correction / Drop-in Replacement:**

> Trong một transaction `BEGIN IMMEDIATE`, dùng `INSERT ... ON CONFLICT ... DO UPDATE ... WHERE expires_at<=now OR exact_same_owner_tab_and_token`; kiểm tra `rowcount`, cấp token mới khi takeover; rollback khi thất bại.


### DEF-033 — [HIGH] State Machine Deadlock

- **Document Reference:** FN-004 L378-384; UC-011 L674-676; API-089 L1720
- **Perspective Impacted:** BA, Dev
- **Root Cause & Description:** Lease bị mất trả 403 ở FN và BR-004, nhưng UC-011/API-089 mô tả 409; người dùng bị mất bản nháp không rõ hành vi tiếp tục.
- **Proposed Correction / Drop-in Replacement:**

> Thống nhất `409 CASE_LEASE_CONFLICT` khi lease mất/khác phiên, `403` cho sai role; khóa nút ghi nhưng bảo toàn bản nháp, không tự replay khi chưa có lease/revision mới.


### DEF-034 — [HIGH] Functional Logic

- **Document Reference:** FN-003 L340-355; API-095 L1488; §3.10.1 L1416
- **Perspective Impacted:** Dev, QA
- **Root Cause & Description:** Upload được thực hiện ngay sau intake, trước khi mở Workstation lấy lease; API-095 lại yêu cầu lease mọi lần upload, tạo vòng phụ thuộc.
- **Proposed Correction / Drop-in Replacement:**

> Chốt hai luồng: upload ban đầu của DOCTOR vào `PENDING` theo quyền sở hữu và revision hoặc cấp lease ngay từ intake; mọi thay thế sau đó phải có lease; mô tả ở tất cả API/sequence.


### DEF-035 — [HIGH] Functional Logic

- **Document Reference:** FN-004 L381-382; §3.14.3 L2008
- **Perspective Impacted:** Dev, QA
- **Root Cause & Description:** Sử dụng giải phóng khi đóng tab làm nguồn sự thật; browser unload/network không bảo đảm gửi DELETE, UI lại nói có lắng nghe tức thời dù chỉ polling.
- **Proposed Correction / Drop-in Replacement:**

> Lease dựa trên TTL ở server, `DELETE` best effort; khi mất kết nối polling lại/subscribe có giao thức cụ thể; không hứa thông báo ngay nếu không có kênh sự kiện.


### DEF-036 — [HIGH] Functional Logic

- **Document Reference:** UC-011 L643-676; §3.14.3 L2005-2008
- **Perspective Impacted:** User, Dev
- **Root Cause & Description:** Tự động retry bản nháp từ localStorage sau lỗi mạng có thể gửi kết quả trên revision cũ hoặc ca đã chuyển sở hữu; thiếu xử lý refresh, xóa dữ liệu PHI khi logout.
- **Proposed Correction / Drop-in Replacement:**

> Chỉ retry sau khi xác thực mới lease, `expected_review_revision` và idempotency trùng payload; giữ draft mã hóa theo thời hạn và user, xóa khi logout/đổi tài khoản; cho phép xuất bản nháp cục bộ an toàn.


### DEF-037 — [HIGH] DB Schema & Integrity

- **Document Reference:** DB-008 L1005-1019; FN-003 L350-355
- **Perspective Impacted:** DBA, Dev
- **Root Cause & Description:** Ghi file trước rồi ghi DB không được mô tả bù trừ nếu database commit lỗi, mất điện hay file move lỗi; cơ chế dọn rác chỉ nói sau xóa ca.
- **Proposed Correction / Drop-in Replacement:**

> Ghi file tạm nằm trong vùng an toàn, fsync theo yêu cầu, commit metadata và atomic rename theo state máy; nếu lỗi thì cleanup qua durable queue; kiểm thử crash ở từng điểm.


### DEF-038 — [BLOCKER] Functional Logic

- **Document Reference:** FN-003 L350-352; FN-006 L430-438; DB-008 L1015
- **Perspective Impacted:** Doctor, Dev
- **Root Cause & Description:** Đo mm áp dụng một scalar `pixel_spacing_mm` cho cả trục X/Y, bỏ qua spacing bất đẳng hướng và trường US Regions; có thể làm sai kích thước tổn thương.
- **Proposed Correction / Drop-in Replacement:**

> Lưu `row_spacing_mm`, `column_spacing_mm`, `calibration_region_id`, nguồn/độ tin cậy; đo khoảng cách trong hệ tọa độ vật lý của đúng region; nếu thiếu/không đáng tin thì chỉ hiển thị px, không phân tầng theo mm.


### DEF-039 — [HIGH] Functional Logic

- **Document Reference:** FN-005 L404-413; FN-007 L448-460; BR-005 L767-769
- **Perspective Impacted:** Doctor, Dev
- **Root Cause & Description:** FN-007 lưu mask `512×512` trên Canvas trong khi FN-005 đã inverse letterbox về ảnh gốc; không mô tả chuẩn serialize, offset/scale/rounding của cạnh/brush.
- **Proposed Correction / Drop-in Replacement:**

> Mọi RLE/Caliper lưu trong tọa độ ảnh nguồn (`IMAGE_SOURCE_PIXELS`), kèm `source_width`,`source_height`,`preprocess_transform`; Canvas chỉ là viewport tương tác với affine inverse rõ ràng.


### DEF-040 — [HIGH] UI-UX Micro-Flow

- **Document Reference:** SCR-007 L837-851; FN-007 L451-456
- **Perspective Impacted:** User, Dev, QA
- **Root Cause & Description:** Thiếu công thức zoom/pan, CSS-to-backing-pixel/devicePixelRatio, clamp brush trên biên, pointercancel, drag ngoài canvas và undo/redo memory budget.
- **Proposed Correction / Drop-in Replacement:**

> Nêu phép ánh xạ client-pixel↔image-source, min/max zoom, pan clamp, pointer capture, DPI reflow và snapshot/delta stack hạn chế RAM; kiểm thử 100%-300% OS scaling, nhiều màn hình.


### DEF-041 — [MEDIUM] UI-UX Micro-Flow

- **Document Reference:** SCR-007 L845-855; NFR-017 L1946
- **Perspective Impacted:** User, QA
- **Root Cause & Description:** Phím tắt `Z` hoàn tác theo NFR nhưng SCR-007 `Ctrl+Z`; `Enter` lưu có nguy cơ lưu nhầm khi điền form; không mô tả focus/confirm.
- **Proposed Correction / Drop-in Replacement:**

> `Ctrl+Z` undo, `Ctrl+Y` redo; `B/E` chỉ hoạt động khi canvas được focus và không có ô nhập; `Ctrl+Enter` mở xác nhận Lưu, không tự submit khi gõ Enter trong textarea.


### DEF-042 — [HIGH] Functional Logic

- **Document Reference:** FN-007 L458-466; BR-008 L775-779; DB-008 L1017
- **Perspective Impacted:** Doctor, BA
- **Root Cause & Description:** `REJECTED_ALL` được suy ra từ mask trống, nhưng mask rỗng cũng có thể là mới mở chưa vẽ, segment không phát hiện được, xóa nhầm hoặc chưa đánh giá.
- **Proposed Correction / Drop-in Replacement:**

> Bác sĩ chọn tường minh `KHÔNG PHÁT HIỆN TỔN THƯƠNG` và xác nhận; mặt nạ rỗng chưa xác nhận là `UNREVIEWED`, không tự đồng nhất với kết quả bình thường.


### DEF-043 — [HIGH] DB Schema & Integrity

- **Document Reference:** DB-010 L1048-1060; FN-006 L434
- **Perspective Impacted:** DBA, Doctor
- **Root Cause & Description:** Các trường D1/D2 mm có NOT NULL default 0, khi ảnh thiếu calibration vẫn lưu 0 mm như phép đo hợp lệ; `lesion_type` mặc định có tên bệnh học không tương xứng chứng cứ siêu âm.
- **Proposed Correction / Drop-in Replacement:**

> D1/D2/area theo mm có thể NULL khi chưa hiệu chuẩn hoặc không có mask; thêm `measurement_status` và cấm dùng 0 như dữ liệu thiếu; `lesion_morphology` tách khỏi chẩn đoán mô bệnh học.


### DEF-044 — [HIGH] DB Schema & Integrity

- **Document Reference:** DB-010 L1048-1050; DB-012 L1088; DB-015 L1161; DB-020 L1253
- **Perspective Impacted:** Security, DBA
- **Root Cause & Description:** `doctor_id`, `actor_id`, `user_id` một số bảng lưu username/free text, không khóa ngoại ổn định; đổi tên account có thể mất traceability.
- **Proposed Correction / Drop-in Replacement:**

> Các trường actor tham chiếu `users.id` bất biến (FK khi thích hợp) và lưu snapshot tên hiển thị riêng; loại bỏ default `UNVERIFIED`, không cho client tự khai actor_id.


### DEF-045 — [HIGH] DB Schema & Integrity

- **Document Reference:** DB-014 L1125-1133; DB-015 L1143-1163; DB-016 L1173-1186
- **Perspective Impacted:** DBA, Dev
- **Root Cause & Description:** `region_id` chỉ nằm trong JSON vùng, các bảng measure/CDSS không có FK trực tiếp; không có unique khóa (assignment, region, label, revision) để tránh ghép sai.
- **Proposed Correction / Drop-in Replacement:**

> Cấp `region_identity` ổn định hoặc bảng con `regions` có FK; kiểm tra trong transaction cùng study/image/review/revision/mask_hash, tạo unique composite hợp lệ cho thứ tự đo.


### DEF-046 — [BLOCKER] Functional Logic

- **Document Reference:** DB-016 L1173-1184; API-054/056 L1496-1498
- **Perspective Impacted:** Doctor, Dev
- **Root Cause & Description:** CDSS có thể tham chiếu caliper/mask/review đã lỗi thời sau khi bác sĩ sửa mask hoặc hiệu chuẩn; không chỉ rõ invalidation và replay.
- **Proposed Correction / Drop-in Replacement:**

> Mọi đánh giá region phải gắn `mask_sha256`, `review_revision`, `calibration_version`, `rule_version` và trạng thái `STALE` nếu nguồn thay đổi; không cho lưu/hiển thị kết luận cũ như kết quả hiện hành.


### DEF-047 — [BLOCKER] Functional Logic

- **Document Reference:** §3.1.6 L159-161; BR-006/007 L770-774; FN-008 L475-491
- **Perspective Impacted:** Doctor, PO
- **Root Cause & Description:** Luật `có bóng cản âm → O-RADS 2` và các nhánh O-RADS viết tắt có thể tự động hạ bậc tổn thương đáng ngờ; thiếu kết hợp solid/CS/morphology.
- **Proposed Correction / Drop-in Replacement:**

> Đối chiếu từng tổn thương với toàn bộ descriptor trên bảng ACR O-RADS US v2022, không áp dụng một dấu hiệu độc lập làm override; khi thiếu thông tin chọn `INCOMPLETE/UNDETERMINED`, không suy diễn O-RADS thấp.


### DEF-048 — [HIGH] Functional Logic

- **Document Reference:** BR-006 L770-772; FN-008 L475-478; ISS-001 L2107
- **Perspective Impacted:** Doctor, BA
- **Root Cause & Description:** Ranh giới 30mm ghi `<30` là O-RADS1 nhưng ACR mô tả follicle `≤3cm`, làm chính xác 30mm bị xếp khác; đề tài vẫn để câu hỏi mở về mãn kinh.
- **Proposed Correction / Drop-in Replacement:**

> Ghi rõ `≤30 mm` cho follicle tiền mãn kinh khi đủ dấu hiệu sinh lý và không áp dụng tự động cho sau mãn kinh; cho bảng quy tắc được bác sĩ duyệt và test tại 29.9/30/30.1mm.


### DEF-049 — [HIGH] Functional Logic

- **Document Reference:** FEAT-018/019 L251-253; SCR-007 L854-855; FN-008 L470-495
- **Perspective Impacted:** Doctor, PO
- **Root Cause & Description:** Tài liệu nói AI suy luận hình thái/chồi nhú/Doppler, trong khi mô hình được mô tả chỉ phân đoạn mask từ ảnh tĩnh; không có mô hình đã kiểm chứng cho các đặc trưng này.
- **Proposed Correction / Drop-in Replacement:**

> Mặc định tất cả feature IOTA/O-RADS cần bác sĩ xác nhận; AI chỉ gợi ý những field được model card và test evidence chứng minh; không tự lấp dấu hiệu Doppler hoặc khẳng định chẩn đoán.


### DEF-050 — [HIGH] Functional Logic

- **Document Reference:** FN-009 L499-523; FEAT-020 L253; §3.10.3 L1763
- **Perspective Impacted:** Doctor, BA
- **Root Cause & Description:** IOTA ADNEX được tuyên bố tính 5 nguy cơ nhưng không mô tả input đầy đủ, hệ số mô hình, điều kiện CA-125, missing-data và external validation.
- **Proposed Correction / Drop-in Replacement:**

> Tách IOTA Simple Rules khỏi ADNEX; chỉ cho phép ADNEX khi xác định chính xác version/covariates/missingness và input bác sĩ xác nhận; nếu chưa có bằng chứng gán `[OPEN]` và ẩn kết quả phần trăm.


### DEF-051 — [HIGH] Functional Logic

- **Document Reference:** FN-008 L472-495; API-097 L1781-1788
- **Perspective Impacted:** Doctor, QA
- **Root Cause & Description:** API trả `malignancy_risk` và gợi ý theo dõi cụ thể từ descriptor thiếu/không được thẩm định; dễ bị hiểu là chỉ định chuyên môn.
- **Proposed Correction / Drop-in Replacement:**

> Gắn `rule_version`, `input_completeness`, `clinician_confirmed`, `reason_codes`; phân biệt risk band theo bảng với xác suất bệnh nhân cá thể; RUO không xuất khuyến cáo điều trị tự động.


### DEF-052 — [HIGH] API Contract

- **Document Reference:** BR-009 L780-781; API-067 L1503; ERR-016 L1992
- **Perspective Impacted:** Dev, QA
- **Root Cause & Description:** Danh mục API-067 ghi 200/422 dù đặc tả bắt buộc 501; tạo đường bỏ qua khóa pháp lý.
- **Proposed Correction / Drop-in Replacement:**

> API-067 phải nêu rõ `501` cho mọi người dùng tại RUO, response có mã `ERR_REPORT_GEN_NOT_ALLOWED`; UI không hiển thị hành động xuất phiếu chính thức như đang hoạt động.


### DEF-053 — [BLOCKER] NFR & Security

- **Document Reference:** FEAT-021 L254; API-061 L1502; API-015/016 L1573-1574
- **Perspective Impacted:** Security, PO
- **Root Cause & Description:** Research export không có field allowlist, điều kiện loại bỏ PHI và xác nhận mục đích; danh mục bệnh nhân có định danh rõ nên nguy cơ rò rỉ khi đóng gói.
- **Proposed Correction / Drop-in Replacement:**

> Xuất nghiên cứu chỉ cho `ADMIN` đủ quyền, có allowlist dữ liệu, bước khử định danh và kiểm duyệt, manifest hashes, audit log, không xuất raw DICOM/notes chứa PHI chưa kiểm chứng.


### DEF-054 — [HIGH] API Contract

- **Document Reference:** §3.10.2 L1436-1618; §3.10.3 L1622-1790
- **Perspective Impacted:** BA, QA
- **Root Cause & Description:** 124 route liệt kê nhưng chỉ có 5 hợp đồng chi tiết; phần lớn thiếu response schema, quyền, failure matrix, content-type, test links; cột 200/422 lặp máy móc.
- **Proposed Correction / Drop-in Replacement:**

> Mỗi route có method/path, actor/tenant scope, headers, validation, request/response schema, status matrix, idempotency/lease, side effects và RTM test ID; đánh dấu `[OPEN]` nếu chưa đối chứng mã nguồn.


### DEF-055 — [HIGH] API Contract

- **Document Reference:** API-039 L1452; §3.2.3 L193-219
- **Perspective Impacted:** Security, QA
- **Root Cause & Description:** `GET /api/auth/users` trả danh sách người dùng chỉ với Authorization, không chỉ rõ giới hạn ADMIN hoặc ẩn email/thông tin cơ sở.
- **Proposed Correction / Drop-in Replacement:**

> Chỉ ADMIN được liệt kê users và chỉ trong phạm vi cơ sở; các trường email/mã nội bộ được giới hạn theo nhu cầu; mọi truy cập chéo trả 404 hoặc 403 theo policy cố định.


### DEF-056 — [HIGH] API Contract

- **Document Reference:** API-041 L1607; API-068..070 L1608-1610; §3.10.1 L1414
- **Perspective Impacted:** Security, Dev
- **Root Cause & Description:** Capabilities/health công khai mà không có allowlist thông tin; `Metrics` được miễn xác thực trong nguyên tắc nhưng /api/stats lại yêu cầu token.
- **Proposed Correction / Drop-in Replacement:**

> Public health trả trạng thái tối thiểu không có đường dẫn, model key/hash, cấu hình nội bộ; metrics chi tiết chỉ ADMIN; sửa danh sách ngoại lệ Authentication thống nhất.


### DEF-057 — [MEDIUM] API Contract

- **Document Reference:** API-045/011/012/026/027 L1461,L1569-1570,L1584-1585
- **Perspective Impacted:** BA, Dev
- **Root Cause & Description:** Các POST tạo tài nguyên trả 200, DELETE trả 200/422 không phân biệt xóa mềm, xóa cứng, idempotency; khó viết client nhất quán.
- **Proposed Correction / Drop-in Replacement:**

> Quy chuẩn `201 + Location` cho create; `204` cho delete thành công không body; nếu soft-delete trả `200` với trạng thái mới; 403/404/409/422 đúng ngữ nghĩa từng route.


### DEF-058 — [HIGH] DB Schema & Integrity

- **Document Reference:** DB-005 L957-970; DB-008 L1005-1012
- **Perspective Impacted:** DBA, Dev
- **Root Cause & Description:** Idempotency digest UQ không scope user/facility/action, `upload_idempotency_key_digest` UQ toàn cục; trùng khóa ở ca khác gây xung đột sai, không có TTL/response snapshot.
- **Proposed Correction / Drop-in Replacement:**

> Ràng buộc unique theo `(actor_id, operation, facility_id, key_digest)` hoặc theo study cho upload; lưu `request_digest`, `response_snapshot`, `expires_at`, kiểm tra reuse cùng payload.


### DEF-059 — [HIGH] DB Schema & Integrity

- **Document Reference:** DB-008 L1018; §3.1.2 L128; §3.15 L2040-2049
- **Perspective Impacted:** QA, Security
- **Root Cause & Description:** `dataset_split` mặc định `TRAIN` cho ảnh người dùng upload, trong khi thẩm định chỉ image-level; không có cơ chế tránh trộn ảnh kiểm nghiệm lặp bệnh nhân.
- **Proposed Correction / Drop-in Replacement:**

> Mặc định `dataset_split='UNASSIGNED'`; chỉ pipeline nghiên cứu được kiểm soát mới gán TRAIN/VAL/TEST sau dedup và nhóm bệnh nhân/cơ sở phù hợp, ghi provenance của quyết định.


### DEF-060 — [HIGH] DB Schema & Integrity

- **Document Reference:** DB-023 L1303-1305; JOB-001 L1838
- **Perspective Impacted:** DBA, Dev
- **Root Cause & Description:** JOB-001 tăng `retry_count` và dừng sau 5 lần nhưng DB-023 không có retry_count/status/last_error/next_attempt_at.
- **Proposed Correction / Drop-in Replacement:**

> Bổ sung `status`, `retry_count DEFAULT 0`, `next_attempt_at`, `last_error`, `completed_at`; job phải safe-path delete và retry có backoff, không xóa ngoài thư mục quản lý.


### DEF-061 — [HIGH] DB Schema & Integrity

- **Document Reference:** DB-011 L1070-1075; JOB-003 L1840
- **Perspective Impacted:** DBA, Dev
- **Root Cause & Description:** JOB-003 lọc `exported=false` rồi đánh dấu true nhưng DB-011 không có trường exported hoặc trạng thái export.
- **Proposed Correction / Drop-in Replacement:**

> Thêm `export_status CHECK(IN ('PENDING','EXPORTED','FAILED'))`, `export_batch_id`, `exported_at`, `last_error`; chỉ cập nhật EXPORTED sau khi artefact ghi và kiểm tra integrity.


### DEF-062 — [HIGH] DB Schema & Integrity

- **Document Reference:** DB-021 L1267-1275; §3.11.2 L1811
- **Perspective Impacted:** DBA, Dev
- **Root Cause & Description:** `notifications.dedup_key` UQ toàn cục có thể ngăn 2 bác sĩ cùng nhận một thông báo; spec lại cho phép cập nhật `created_at` của bản cũ, sai nghĩa audit.
- **Proposed Correction / Drop-in Replacement:**

> Sử dụng `UNIQUE(recipient_id,dedup_key)` hoặc dựng key chứa recipient, không ghi đè created_at; nếu lặp, cập nhật `last_seen_at` và `repeat_count` theo policy.


### DEF-063 — [MEDIUM] Functional Logic

- **Document Reference:** EVT-NOTIF-05 L1804; DB-021 L1270; §3.11.2 L1809
- **Perspective Impacted:** User, Dev
- **Root Cause & Description:** Các event code `NEW_STUDY_INTAKE`,`CASE_ASSIGNED`,`LEASE_EXPIRING_WARNING` không trùng các ví dụ `NEW_STUDY`,`CORRECTION_DONE`,`ASSIGNED`; thiếu retry/TTL và ack.
- **Proposed Correction / Drop-in Replacement:**

> Dùng một enum NotificationEvent xuyên DB/Job/API/UI, cố định dedup/window, kiểm thử polling 30s và hiển thị unread/mark-read idempotent.


### DEF-064 — [HIGH] NFR & Security

- **Document Reference:** §3.11.3 L1839-1841; DEC-002 L2092
- **Perspective Impacted:** Security, DBA
- **Root Cause & Description:** Backup chỉ sao chép SQLite, trong khi ảnh, model manifest, mã khóa HMAC/JWT và files nằm ngoài DB; restore có thể không khôi phục đầy đủ ca bệnh.
- **Proposed Correction / Drop-in Replacement:**

> Backup phải có SQLite online snapshot, ảnh/tệp đính kèm, manifests, cấu hình cần thiết và quy trình lưu khóa bảo mật tách rời; định nghĩa RPO/RTO, mã hóa, kiểm thử restore checksum.


### DEF-065 — [HIGH] Functional Logic

- **Document Reference:** §3.7 BR-010 L782-783; DB-016 L1181-1184
- **Perspective Impacted:** Dev, QA
- **Root Cause & Description:** BR-010 nói batch atomically lưu mask, caliper, CDSS nhưng module DB chứa nhiều record event bất biến; API batch không mô tả transaction/rollback và chống replay ngoài DB.
- **Proposed Correction / Drop-in Replacement:**

> Định nghĩa transaction tất cả các row thuộc batch; các file phụ trợ dùng staging/compensation; nếu bất kỳ region invalid, rollback toàn bộ, không phát notify/export trước commit.


### DEF-066 — [HIGH] NFR & Security

- **Document Reference:** FN-010 L533-548; API-019 L1577
- **Perspective Impacted:** Security, Dev
- **Root Cause & Description:** ADMIN nhập đường dẫn checkpoint tùy ý và nạp nóng tệp PyTorch; hash chỉ chứng minh file khớp hash client chứ không bảo đảm nguồn tin cậy hay an toàn deserialization.
- **Proposed Correction / Drop-in Replacement:**

> Chỉ nhận checkpoint từ allowlisted managed storage có đường dẫn chuẩn hóa; kiểm tra chữ ký/manifest từ nguồn tin cậy, format an toàn, load vào staging, health check rồi atomic swap có rollback.


### DEF-067 — [MEDIUM] NFR & Security

- **Document Reference:** NFR-007 L1936; NFR-020 L1949; DEC-002 L2092
- **Perspective Impacted:** Dev, PO
- **Root Cause & Description:** `10 phiên đọc ghi không khóa` và `chuyển PostgreSQL chỉ sửa URL` vượt quá bằng chứng SQLite WAL; WAL vẫn giới hạn một writer và khác dialect/migration.
- **Proposed Correction / Drop-in Replacement:**

> Ghi NFR-007 là ngân sách contention có retry và đo p95; PostgreSQL là ROADMAP yêu cầu migration, driver, test tương thích, không tuyên bố chuyển bằng một cấu hình.


### DEF-068 — [MEDIUM] NFR & Security

- **Document Reference:** NFR-001..005 L1930-1934; FN-005 L418
- **Perspective Impacted:** QA, PO
- **Root Cause & Description:** Các SLA 200ms/500ms/1500ms/60FPS thiếu dữ liệu benchmark, số mẫu, cold-start/warm-run, đo pipeline hay model-only; CPU test trỏ GPU soak.
- **Proposed Correction / Drop-in Replacement:**

> Định nghĩa hardware fixture, dataset, p50/p95, 50 runs warm, 5 cold, giới hạn thời gian xử lý từng stage và phương pháp lấy bằng chứng; chưa có log thì `[TARGET][UNVERIFIED]`.


### DEF-069 — [HIGH] NFR & Security

- **Document Reference:** §3.12.3 L1881-1891; §3.10.2 L1616-1618
- **Perspective Impacted:** Security, Dev
- **Root Cause & Description:** `/admin` là trang HTML public; CSP có unsafe-inline; kiểm soát route chỉ dựa FE sẽ không ngăn gọi API admin; `/slides` có thể hiển thị dữ liệu nhạy cảm.
- **Proposed Correction / Drop-in Replacement:**

> Backend xác thực ADMIN ở API và bảo vệ assets/page nhạy cảm; HTML public không được nhúng secrets/PHI; hạn chế inline script và thêm test truy cập trái quyền.


### DEF-070 — [MEDIUM] API Contract

- **Document Reference:** §3.14.1 L1955-1967; ERR-007 L1983; §3.2.4 L225
- **Perspective Impacted:** QA, Security
- **Root Cause & Description:** Lỗi JSON custom `detail` được gọi RFC7807 nhưng không có `type/title/status`; cross-facility khi thì 404 khi thì 403; có thể tiết lộ tên người giữ lease.
- **Proposed Correction / Drop-in Replacement:**

> Chọn một định dạng error (`application/problem+json` thật hoặc JSON custom); thống nhất 404 cho tài nguyên ngoài facility và thông báo lease chỉ định danh tối thiểu.


### DEF-071 — [MEDIUM] Functional Logic

- **Document Reference:** §3.14.2 L1977-1996; API-089 L1719-1721
- **Perspective Impacted:** QA, Dev
- **Root Cause & Description:** ERR-018 mô tả response 503 đồng thời UI báo đã fallback CPU; không rõ inference có thành công hay không; 503 bao gồm quá tải và timeout.
- **Proposed Correction / Drop-in Replacement:**

> Chỉ trả 200 khi CPU fallback thực hiện thành công và có provenance; nếu thất bại, 503 với remediation. Phân biệt `QUEUE_FULL`, `INFERENCE_TIMEOUT`, `GPU_OOM` và `Retry-After`.


### DEF-072 — [HIGH] UI-UX Micro-Flow

- **Document Reference:** SCR-007 L832-858; BR-003 L761-763
- **Perspective Impacted:** Doctor, QA
- **Root Cause & Description:** Không có UX xác nhận đủ trái/phải và vùng nghi ngờ, hình ảnh trước/sau mask, cảnh báo thiếu hiệu chuẩn, trạng thái region khi nhiều khối; dễ bỏ sót tổn thương/nhầm bên.
- **Proposed Correction / Drop-in Replacement:**

> SCR-007 phải có danh sách ảnh phân trái/phải, thumbnails bản gốc/AI mask cạnh nhau, region selector, hiển thị số đo theo region, trạng thái `chưa rà soát/chưa hiệu chuẩn` và chặn hoàn tất khi thiếu thông tin bắt buộc.


### DEF-073 — [HIGH] Functional Logic

- **Document Reference:** BR-003 L761-763; FN-003 L345
- **Perspective Impacted:** Doctor, BA
- **Root Cause & Description:** `laterality` cho phép NULL khi upload nhưng BR-003 bắt buộc hai bên có ảnh L/R; không định nghĩa buồng trứng đã cắt, không thấy được hoặc không đủ ảnh.
- **Proposed Correction / Drop-in Replacement:**

> Trong BILATERAL, cho DOCTOR ghi `LEFT/RIGHT` hoặc lý do `NOT_VISUALIZED/RESECTED/IMAGE_MISSING`; chỉ hiển thị đủ hai bên khi dữ liệu thực sự có; không giả tạo ảnh/bệnh lý bên thiếu.


### DEF-074 — [MEDIUM] DB Schema & Integrity

- **Document Reference:** DB-005 L965; BR-003 L761-763
- **Perspective Impacted:** Doctor, BA
- **Root Cause & Description:** `contralateral_status` NOT NULL chỉ có NORMAL/RESECTED/ABNORMAL, không biểu diễn UNKNOWN/NOT_VISUALIZED; dễ buộc bác sĩ suy đoán bình thường.
- **Proposed Correction / Drop-in Replacement:**

> Thêm `UNKNOWN`, `NOT_VISUALIZED`, `NOT_ASSESSED`, lưu status cho từng bên thay vì chỉ 'bên đối diện' khi BILATERAL/UNKNOWN.


### DEF-075 — [MEDIUM] DB Schema & Integrity

- **Document Reference:** §3.9.3 L1347-1384; §3.17 L2130
- **Perspective Impacted:** DBA, BA
- **Root Cause & Description:** ERD tuyên bố toàn diện 26 bảng nhưng chỉ vẽ một tập con; thiếu `pending_file_deletions`, các bảng auth challenges, `ui_events`, `visit_number_sequences` và nhiều quan hệ.
- **Proposed Correction / Drop-in Replacement:**

> Sửa nhãn thành `ERD nghiệp vụ trọng tâm` hoặc vẽ đủ 26 bảng, cardinality/optional rõ và khớp FK Data Dictionary; không khẳng định full nếu thiếu.


### DEF-076 — [HIGH] NFR & Security

- **Document Reference:** §3.15.1 L2015-2033; §3.15.3 L2055-2070
- **Perspective Impacted:** QA, PO
- **Root Cause & Description:** RTM tự ghi PASS và timings nhưng người audit chỉ có tài liệu, không có test files, log, môi trường; các tuyên bố 100% hoàn thành không có bằng chứng kiểm toán.
- **Proposed Correction / Drop-in Replacement:**

> Mọi PASS phải gắn `commit SHA`, test node ID, lệnh chạy, OS/GPU, timestamp, stdout/report path và artifact hash; khi thiếu evidence dùng `UNVERIFIED` thay cho PASS.


### DEF-077 — [HIGH] Functional Logic

- **Document Reference:** §3.15.3 L2065-2070; FN-009 L499-523
- **Perspective Impacted:** BA, QA
- **Root Cause & Description:** RTM gán FN-009 là quản lý người dùng trong khi §3.4 FN-009 là IOTA; FN-012/015/017 không có đặc tả FN tương ứng; thiếu mapping cho yêu cầu khác.
- **Proposed Correction / Drop-in Replacement:**

> Đối chiếu ID theo một danh mục chuẩn; gán FN-009 cho IOTA, tạo mã riêng có định nghĩa hoặc bỏ FN-012/015/017 khỏi RTM nếu ngoài phạm vi; test ID thật mới được đánh dấu Verified.


### DEF-078 — [HIGH] NFR & Security

- **Document Reference:** §3.17 L2118-2136
- **Perspective Impacted:** PO, QA
- **Root Cause & Description:** Checklist 12/12 ĐẠT(100%) và production-grade trái với mâu thuẫn RBAC, state, schema, API và bằng chứng; tự xác nhận gây hiểu nhầm khi ký duyệt.
- **Proposed Correction / Drop-in Replacement:**

> Chuyển checklist thành cột `PASS/BLOCKED/OPEN/NOT VERIFIED` có bằng chứng; trạng thái toàn tài liệu là `BLOCKED - requires remediation`, không sử dụng chữ 100% trước khi audit độc lập.


### DEF-079 — [MEDIUM] Functional Logic

- **Document Reference:** §3.16 L2107-2112; BR-006/007 L770-774
- **Perspective Impacted:** Doctor, PO
- **Root Cause & Description:** ISS-001 về ngưỡng O-RADS chưa chốt nhưng BR-006 đã viết như luật tuyệt đối; chưa có version sign-off lâm sàng.
- **Proposed Correction / Drop-in Replacement:**

> Gắn trạng thái `[OPEN: CLINICAL APPROVAL]` cho quyết định phân tầng còn tranh luận, yêu cầu bác sĩ chịu trách nhiệm chuyên môn phê duyệt bộ quy tắc/version trước khi coi là ACTIVE.


### DEF-080 — [HIGH] NFR & Security

- **Document Reference:** §3.1.2 L124-128; §3.15 L2040-2049
- **Perspective Impacted:** Doctor, PO
- **Root Cause & Description:** Có Dice/IoU image-level nhưng kết luận hỗ trợ chẩn đoán không có independent patient-level validation; không thể suy từ accuracy mask ra clinical utility.
- **Proposed Correction / Drop-in Replacement:**

> Nêu phạm vi bằng chứng image-level, test set nguồn/độc lập và giới hạn RUO; không đưa ra claim lâm sàng cá thể hay đa cơ sở cho đến khi có protocol và thẩm định chuyên khoa.


### DEF-081 — [MEDIUM] UI-UX Micro-Flow

- **Document Reference:** §3.8 L829-858; NFR-016/018 L1945-1947
- **Perspective Impacted:** User, QA
- **Root Cause & Description:** UI không xác định độ tương phản của annotation trên ảnh, tooltip cho shortcut, keyboard-only access, màn hình nhỏ/multimonitor DPI.
- **Proposed Correction / Drop-in Replacement:**

> Chỉ tiêu khả dụng phải test 1366×768/FHD/4K, DPI100/125/150/200%, contrast của nhãn và annotation, focus ring, touch/stylus, text zoom 200% và không che ROI.


### DEF-082 — [HIGH] NFR & Security

- **Document Reference:** DB-010 L1060; DB-011 L1065-1075; JOB-003 L1840
- **Perspective Impacted:** Security, Doctor
- **Root Cause & Description:** Một lượt doctor modified tự động thành dữ liệu huấn luyện và flag `is_official_ground_truth` có thể được set không có quy trình duyệt độc lập; nguy cơ contamination và sai tính hợp pháp.
- **Proposed Correction / Drop-in Replacement:**

> Không tự gọi review đơn bác sĩ là ground truth vàng; cần `eligible_for_research`, consent/governance, QC double-check và provenance; job export tách khỏi quy trình cứu chữa ca thực.


### DEF-083 — [LOW] Functional Logic

- **Document Reference:** §3.9 L1026-1038; §3.10 L1481
- **Perspective Impacted:** BA
- **Root Cause & Description:** Endpoint `/api/images/{id}/classify` và tên `lesion_type` có thể bị hiểu là phân loại bệnh lý đã xác thực, nhưng model chính chỉ phân đoạn; mô tả mơ hồ.
- **Proposed Correction / Drop-in Replacement:**

> Gắn `RESEARCH/UNVALIDATED` cho classify, ghi rõ loại dữ liệu xuất ra là nghiên cứu, và không đưa vào kết luận như chẩn đoán mô bệnh học.


### DEF-084 — [MEDIUM] NFR & Security

- **Document Reference:** §3.11 L1838-1841; §3.9.2 DB-023 L1298-1305
- **Perspective Impacted:** Dev, Security
- **Root Cause & Description:** Tác vụ xóa tệp nhận relative_path nhưng chưa có đường dẫn chuẩn hóa/symlink check/giới hạn nguồn; sai path có thể làm xóa dữ liệu ngoài ứng dụng.
- **Proposed Correction / Drop-in Replacement:**

> Chỉ xóa tệp nằm dưới storage root đã xác thực bằng canonical path và manifest DB; cấm symlink/`..`, có tombstone và audit trước khi thực thi.


### DEF-085 — [MEDIUM] Functional Logic

- **Document Reference:** §3.1.3 L131-135; §3.2 L183-188; NFR-009 L1938
- **Perspective Impacted:** PO, Dev
- **Root Cause & Description:** Ứng dụng gọi localhost standalone nhưng mô tả nhiều bác sĩ trên máy khác và đa cơ sở; chưa phân biệt 1 máy, nhiều tab, LAN hay sync từ các hệ thống.
- **Proposed Correction / Drop-in Replacement:**

> Chốt kiến trúc mặc định: một máy Windows `127.0.0.1` và nhiều tab trong cùng máy; truy cập qua LAN/đa máy là out-of-scope trừ khi có thiết kế bảo mật triển khai riêng.


### DEF-086 — [MEDIUM] API Contract

- **Document Reference:** FN-003 L355; API-095 L1488; API-089 L1487
- **Perspective Impacted:** Dev, QA
- **Root Cause & Description:** Upload tạo Image mới nhưng trả 200, inference tạo prediction mới cũng trả 200; chưa rõ đồng bộ/chạy nền, retry hoặc jobId; dễ tạo vòng đợi vô hạn khi quá tải.
- **Proposed Correction / Drop-in Replacement:**

> Chọn 201 cho upload tạo mới; 200 cho inference trả kết quả ngay hoặc 202+job_id khi async; retry dùng idempotency và cơ chế kiểm tra trạng thái xác định.


### DEF-087 — [MEDIUM] DB Schema & Integrity

- **Document Reference:** DB-002 L904-905; DB-005 L953-969; DB-021 L1267-1269
- **Perspective Impacted:** DBA, Security
- **Root Cause & Description:** Nhiều FK nullable/thiếu rõ `ON DELETE`, index hoặc tenant composite; `recipient_id` có thể trỏ user cơ sở khác; xoá ca có thể để orphan hoặc mất audit.
- **Proposed Correction / Drop-in Replacement:**

> Với từng FK, ghi ON DELETE CASCADE/RESTRICT/SET NULL, quy tắc tenant-scope, composite index theo truy vấn worklist, và kiểm thử xóa user/study/visit khi còn review/notification.


### DEF-088 — [LOW] NFR & Security

- **Document Reference:** §3.16 DEC-001/004/007 L2091-2097
- **Perspective Impacted:** PO
- **Root Cause & Description:** Các từ `100% tài nguyên hao phí`, `độ chính xác hình học tuyệt đối`, `tốc độ tức thì` là những khẳng định kỹ thuật tuyệt đối không có đo kiểm.
- **Proposed Correction / Drop-in Replacement:**

> Thay bằng mô tả giới hạn/ưu nhược điểm có thể đo và điều kiện triển khai, không định lượng phần trăm khi chưa có benchmark.


## SECTION 4 — UNRESOLVED CLINICAL & SYSTEM EDGE CASES

| ID | Kịch bản | Kết quả kiểm thử cần đạt |
|---|---|---|

| E-01 | Hai bên nhiều khối (L1,L2,R1,R2) | Không chỉ có mask toàn ảnh; region_id/laterality và CDSS/risk từng vùng, tổng hợp ca nhưng không dùng max-score mù quáng. |

| E-02 | Một bên đã phẫu thuật hoặc không quan sát thấy | Tình trạng `RESECTED`, `NOT_VISUALIZED`, `UNKNOWN` không thể biến thành NORMAL hoặc ảnh giả để hoàn thành. |

| E-03 | Bóng cản che ranh giới hoặc ảnh có thiết bị/caliper cũ | Đặt trạng thái không chắc chắn, không tự chốt khối lành; kiểm tra sau inpainting vì có thể gây artefact. |

| E-04 | Khối nhỏ đúng 30mm, 100mm; pre/postmenopause | Kiểm tra chính xác dấu `≤`/`<`, thông tin mãn kinh, phân loại theo mô tả ACR đầy đủ. |

| E-05 | Không có PixelSpacing hoặc spacing anisotropic | Mọi mm/risk dựa mm phải bị khóa hoặc đánh dấu chưa xác nhận; hỗ trợ region-specific spacing. |

| E-06 | Mask rỗng khi AI không phát hiện hoặc bác sĩ xóa nhầm | Không tự kết luận không tổn thương khi chưa có explicit clinician confirmation. |

| E-07 | Bác sĩ chỉnh mask sau khi đã lưu CDSS | Đánh dấu CDSS/Caliper stale, yêu cầu đo/đánh giá lại trước khi lưu cuối. |

| E-08 | Lease hết hạn giữa lúc POST /review thực hiện | Kiểm chứng server trong cùng DB transaction, trả 409 và bảo toàn bản nháp chưa commit. |

| E-09 | Hai tab đồng thời acquire lease sau khi hết hạn | BEGIN IMMEDIATE + conditional update, không cấp hai token hợp lệ. |

| E-10 | Mất điện khi ghi ảnh hoặc dự đoán | Không tạo DB row trỏ file thiếu hoặc file không DB; startup reconciliation để phục hồi. |

| E-11 | GPU OOM, worker timeout, request hủy giữa suy luận | Phân biệt queued/running/completed/failed; không nhân đôi prediction khi client retry; fallback manual không mạo nhận AI. |

| E-12 | Mất mạng/browser refresh/offline draft | Không replay auto vào case khác hoặc khác facility/user, version check + lease check trước khi commit. |

| E-13 | DICOM có nhiều US Region tags, multiframe, compressed transfer syntax | Chỉ single-frame đúng scope, chọn region và pixel aspect source hợp lệ; báo unsupported thay vì suy đoán. |

| E-14 | PNG/JPEG có text tên bệnh nhân và EXIF/DICOM PHI | Chặn research export cho đến khi đạt de-identification policy theo loại dữ liệu. |

| E-15 | Thay đổi DPI giữa hai monitor 100%↔200% | Rerender backing canvas không thay source coordinates, brush không lệch, text/annotation đúng. |

| E-16 | Case khóa nhưng admin export hay xóa user | Giữ lịch sử bác sĩ/audit, chặn chỉnh sửa lâm sàng, có retention và legal hold. |

| E-17 | Hai cơ sở có cùng bệnh nhân/ảnh hash/Idempotency Key | Tenant-scoped lookup, unique constraint đúng phạm vi, tránh dò sự tồn tại PHI. |

| E-18 | Backup khôi phục thiếu ảnh, checkpoint, HMAC secret | Thử restore end-to-end và đối chiếu hashes trước công nhận RTO. |

| E-19 | IOTA B và M đồng thời, thiếu Doppler/CA125 | INCONCLUSIVE hoặc unavailable; không tự sinh giá trị để điền input. |

| E-20 | Nhà nghiên cứu mở mẫu được dùng trong train/test | Bảo đảm split provenance và chính sách ngăn rò rỉ giữa ảnh/cơ sở/bệnh nhân khi có evidence. |

| E-21 | Chỉ có 1 mút Caliper, 2 mút trùng nhau, tọa độ NaN/âm/ngoài ảnh | Trả 422 field-level, không lưu đường đo 0mm hay giá trị không hữu hạn. |

| E-22 | Brush/Undo trên viền ảnh, thiết bị stylus bị ngắt giữa stroke | Pointer-capture/cancel, clamp và snapshot recover, test không tràn RAM. |

| E-23 | Backup hoặc model hot-swap đồng thời với inference/save | Snapshot isolation và per-prediction model SHA, tránh trộn 2 version trong một kết quả. |

| E-24 | Doctor mở case read-only, lease owner cùng account ở tab khác | Che thông tin cá nhân không cần thiết, không ghi đè, chặn toolbar và không đánh dấu saved. |

### 4.1 Kiểm toán 10 chức năng, 10 BR, 12 SCR, 26 DB — coverage matrix

**FN-001..FN-010:** Đối chiếu chi tiết trong bảng dưới; xem các DEF riêng theo vị trí dòng nguồn. Tên chức năng được giữ đúng từ §3.4, không chấp nhận việc RTM gán lại ý nghĩa FN-009 hoặc sử dụng mã FN chưa được định nghĩa.

| Thành phần | Kết quả tài liệu | Sửa tối thiểu |
|---|---|---|

| FN-001 | Lỗi token TTL/rate limit/credential | Một hợp đồng token và negative tests |

| FN-002 | Intake mismatch field, visit, idempotency, Doctor permission | Schema duy nhất + transaction |

| FN-003 | 25/50MB, file/DICOM spacing, image metadata và dedup | Đặt limit, check source+tenant, safe file-write |

| FN-004 | Lease thiếu atomic CAS, revision và draft recovery | Lease state/transaction/token/TTL |

| FN-005 | Inference timing và model provenance chưa đủ | Target and error/fallback coverage |

| FN-006 | Caliper không xử lý anisotropic/zero-area | tọa độ nguồn, NULL khi chưa calibrate |

| FN-007 | Mask storage 512 khác ảnh gốc, empty mask semantic | explicit review status + image source coordinate |

| FN-008 | O-RADS dạng rút gọn có sai nhánh shadow | rule engine đầy đủ versioned, incomplete path |

| FN-009 | ADNEX thiếu specification/validation | schema, covariate, version và abstain |

| FN-010 | Model checkpoint arbitrary path/unsafe load | allowlist + signed manifest + rollback |

**BR-001..010:** BR-001 giới hạn visit_no chưa có xử lý capacity; BR-002 HMAC chưa đầy đủ PHI; BR-003 bilateral/unknown không có đường thiếu ảnh; BR-004 status HTTP lease mâu thuẫn; BR-005 transform chưa chuẩn; BR-006 boundary 30mm và menopause; BR-007 shadowing override sai; BR-008 empty mask sai nghĩa; BR-009 501 catalog sai; BR-010 atomicity chỉ nói DB, thiếu file side effects.

**SCR-001..012:** SCR-001 login có lock/refresh chưa rõ; SCR-002 register có nguy cơ self-grant; SCR-003 OTP lưu digest/chống brute force; SCR-004 dashboard thiếu phân biệt nghiên cứu với lâm sàng; SCR-005 phải Doctor-only; SCR-006 worklist lọc theo tenant/status; SCR-007 Canvas thiếu DPI/math và stale alerts; SCR-008 loại Tech/gộp sửa ảnh; SCR-009 ruO preview không có official export; SCR-010 Admin không được sửa clinical; SCR-011 notifications đổi người nhận; SCR-012 đổi mật khẩu phải revoke token và drafts.

| DB | Bảng | Kết quả audit sơ bộ theo Data Dictionary |
|---|---|---|

| DB-001 | `facilities` | Cần policy on-delete và bất biến facility_code |

| DB-002 | `visits` | facility_id nullable, visit_code khác visit_no; policy lock/duplicate |

| DB-003 | `patients` | HMAC/source provenance + nullable facility và reassociation |

| DB-004 | `patient_directory` | Tên bệnh nhân rõ cần PHI governance, version optimistic |

| DB-005 | `studies` | status mismatches; facility NULL; idempotency; side unknown |

| DB-006 | `visit_number_sequences` | capacity và atomic singleton increment |

| DB-007 | `case_leases` | CAS BEGIN IMMEDIATE, acquire/release semantics |

| DB-008 | `images` | global UQ hash sai; spacing scalar; default TRAIN |

| DB-009 | `predictions` | version/hash/mask coordinate provenance chưa bắt buộc |

| DB-010 | `reviews` | doctor_id text, mm defaults 0, ground truth flag |

| DB-011 | `active_learning_queue` | exported column thiếu và kiểm duyệt nghiên cứu |

| DB-012 | `audit_logs` | không chứng minh WORM, thiếu tamper-evidence |

| DB-013 | `users` | role CHECK DOCTOR/ADMIN; tenant/admin constraint |

| DB-014 | `region_assignment_batches` | region identity trong JSON, FK/stale check |

| DB-015 | `region_caliper_events` | label/revision unique, bounds mm/px checks |

| DB-016 | `region_cdss_assessments` | links rule_version+calibration & source caliper |

| DB-017 | `review_batches` | idempotency/actor FK/study revision |

| DB-018 | `hitl_sessions` | participant_role technical_tester không được nhầm login Actor |

| DB-019 | `hitl_events` | uniqueness(session_id,seq), payload PHI scrub |

| DB-020 | `ui_events` | actor FK, event retention/privacy, nullable case |

| DB-021 | `notifications` | dedup recipient scope, 2-role events |

| DB-022 | `correction_requests` | technician_id và workflow phải thay thế |

| DB-023 | `pending_file_deletions` | thiếu retry_count/status/next_attempt |

| DB-024 | `email_verification_challenges` | OTP digest SHA đơn thuần dễ brute-force offline; cần keyed hash và TTL |

| DB-025 | `consumed_password_reset_tokens` | chỉ có token_id và username; reset nonce/expiry/race policy |

| DB-026 | `auth_rate_limits` | cửa sổ 5/30 mismatch; atomic increments và IP scope |

**FK/Index/Delete policy cần nêu rõ:** `ON DELETE RESTRICT` cho dữ liệu lịch sử lâm sàng/audit, `CASCADE` khi child thật sự chỉ có nghĩa sống cùng parent, `SET NULL` cho liên kết tùy chọn theo yêu cầu pháp lý; index `(facility_id,status,created_at)` cho Worklist, `(study_id,laterality,created_at)` cho images, `(recipient_id,is_read,created_at)` cho notifications, `(study_id,expires_at)` cho lease theo query thực tế. Đây là đề xuất cần benchmark, không khẳng định index hiện tại đã tồn tại.

### 4.2 API audit — kiểm đếm 124 endpoint và nhóm lỗi hợp đồng

Mỗi hàng dưới đây là **đánh giá static documentation** (có ID để không bỏ sót endpoint), không phải kết quả chạy thử. `REVISE` nghĩa là đã phát hiện mâu thuẫn/thiếu đặc tả đáng kể; `VERIFY` nghĩa là chưa có chứng cứ mã nguồn và cần xác minh method/schema/status/role/tenant/negative tests.

| API ID | Method | Path | Ref | Audit status / điểm cần đối chiếu |
|---|---|---|---|---|

| API-001 | `GET` | `/` | L1616 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-002 | `GET` | `/admin` | L1617 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-003 | `GET` | `/api/admin/analytics/summary` | L1561 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-004 | `GET` | `/api/admin/audit-events` | L1562 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-005 | `GET` | `/api/admin/audit-events/export` | L1563 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-006 | `GET` | `/api/admin/audit-logs` | L1564 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-007 | `POST` | `/api/admin/backups/create` | L1565 | REVISE — Full backup assets/keys |

| API-008 | `GET` | `/api/admin/backups/list` | L1566 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-009 | `GET` | `/api/admin/cases` | L1567 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-010 | `GET` | `/api/admin/departments` | L1568 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-011 | `POST` | `/api/admin/departments` | L1569 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-012 | `DELETE` | `/api/admin/departments/{dept_id}` | L1570 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-013 | `PATCH` | `/api/admin/departments/{dept_id}` | L1571 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-014 | `GET` | `/api/admin/doctor-stats` | L1572 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-015 | `GET` | `/api/admin/export-dataset` | L1573 | REVISE — Research export governance |

| API-016 | `GET` | `/api/admin/export-ground-truth` | L1574 | REVISE — Research export governance |

| API-017 | `GET` | `/api/admin/metadata` | L1575 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-018 | `GET` | `/api/admin/models` | L1576 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-019 | `POST` | `/api/admin/models/register` | L1577 | REVISE — Untrusted checkpoint file path |

| API-020 | `DELETE` | `/api/admin/models/{model_id}` | L1578 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-021 | `GET` | `/api/admin/reports/cases` | L1579 | REVISE — Role/tenant filters |

| API-022 | `GET` | `/api/admin/reports/cases/export-csv` | L1580 | REVISE — CSV injection and PHI |

| API-023 | `GET` | `/api/admin/reports/doctor-productivity/export-csv` | L1581 | REVISE — CSV injection and privacy |

| API-024 | `GET` | `/api/admin/settings` | L1582 | REVISE — Tenant admin settings |

| API-025 | `PUT` | `/api/admin/settings` | L1583 | REVISE — Tenant admin settings |

| API-026 | `POST` | `/api/admin/users` | L1584 | REVISE — 201 admin user create |

| API-027 | `DELETE` | `/api/admin/users/{user_id}` | L1585 | REVISE — Delete/disable integrity |

| API-028 | `PATCH` | `/api/admin/users/{user_id}` | L1586 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-029 | `POST` | `/api/admin/users/{user_id}/reset-password` | L1587 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-030 | `POST` | `/api/auth/change-password` | L1443 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-031 | `GET` | `/api/auth/current-user` | L1444 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-032 | `POST` | `/api/auth/forgot-password` | L1445 | REVISE — Avoid enumeration |

| API-033 | `POST` | `/api/auth/login` | L1446 | REVISE — Auth response TTL/rate inconsistency |

| API-034 | `POST` | `/api/auth/logout` | L1447 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-035 | `POST` | `/api/auth/refresh` | L1448 | REVISE — Refresh token schema missing |

| API-036 | `POST` | `/api/auth/register` | L1449 | REVISE — Restrict public DOCTOR registration |

| API-037 | `POST` | `/api/auth/resend-verification` | L1450 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-038 | `POST` | `/api/auth/reset-password` | L1451 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-039 | `GET` | `/api/auth/users` | L1452 | REVISE — Permission & privacy missing |

| API-040 | `POST` | `/api/auth/verify-email` | L1453 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-041 | `GET` | `/api/capabilities` | L1607 | REVISE — Limit public capabilities |

| API-042 | `GET` | `/api/cases` | L1458 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-043 | `POST` | `/api/cases` | L1459 | REVISE — 201 + unified CaseCreate schema |

| API-044 | `POST` | `/api/cases/search` | L1460 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-045 | `DELETE` | `/api/cases/{study_id}` | L1461 | REVISE — DELETE semantic & retention |

| API-046 | `GET` | `/api/cases/{study_id}` | L1462 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-047 | `POST` | `/api/cases/{study_id}/assign` | L1463 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-048 | `POST` | `/api/cases/{study_id}/claim` | L1464 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-049 | `POST` | `/api/cases/{study_id}/corrections` | L1510 | REVISE — Merge/internal reupload |

| API-050 | `PUT` | `/api/cases/{study_id}/corrections` | L1511 | REVISE — Merge/internal reupload |

| API-051 | `GET` | `/api/cases/{study_id}/images/{image_id}` | L1465 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-052 | `GET` | `/api/cases/{study_id}/images/{image_id}/region-assignments` | L1494 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-053 | `GET` | `/api/cases/{study_id}/images/{image_id}/regions/{region_id}/calipers` | L1495 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-054 | `POST` | `/api/cases/{study_id}/images/{image_id}/regions/{region_id}/calipers` | L1496 | REVISE — Lease/revision/region consistency |

| API-055 | `GET` | `/api/cases/{study_id}/images/{image_id}/regions/{region_id}/cdss-assessments` | L1497 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-056 | `POST` | `/api/cases/{study_id}/images/{image_id}/regions/{region_id}/cdss-assessments` | L1498 | REVISE — CDSS stale source & missing actor/lease |

| API-057 | `POST` | `/api/cases/{study_id}/images/{image_id}/reviews/{review_id}/region-assignments` | L1499 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-058 | `GET` | `/api/cases/{study_id}/images/{image_id}/reviews/{review_id}/region-candidates` | L1500 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-059 | `GET` | `/api/cases/{study_id}/images/{image_id}/reviews/{review_id}/region-proposals` | L1501 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-060 | `PUT` | `/api/cases/{study_id}/intake-sides` | L1466 | REVISE — Upload/intake lease ordering |

| API-061 | `POST` | `/api/cases/{study_id}/research-export` | L1502 | REVISE — RUO export PHI allowlist |

| API-062 | `GET` | `/api/evaluation/metrics` | L1592 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-063 | `GET` | `/api/evaluation/samples` | L1593 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-064 | `GET` | `/api/evaluation/samples/{case_id}/download/{artifact_type}` | L1594 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-065 | `GET` | `/api/evaluation/samples/{case_id}/workstation-bundle` | L1595 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-066 | `POST` | `/api/feedback` | L1600 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-067 | `POST` | `/api/generate-report` | L1503 | REVISE — Fixed 501, not 200 |

| API-068 | `GET` | `/api/health` | L1608 | REVISE — Public health minimal info |

| API-069 | `GET` | `/api/health/live` | L1609 | REVISE — Public health minimal info |

| API-070 | `GET` | `/api/health/ready` | L1610 | REVISE — Public readiness minimal info |

| API-071 | `POST` | `/api/hitl/events` | L1519 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-072 | `POST` | `/api/hitl/sessions` | L1520 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-073 | `GET` | `/api/hitl/sessions/{session_id}` | L1521 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-074 | `POST` | `/api/hitl/sessions/{session_id}/events` | L1522 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-075 | `POST` | `/api/images/{image_id}/calibrate` | L1480 | REVISE — Physical spacing from source region |

| API-076 | `POST` | `/api/images/{image_id}/classify` | L1481 | REVISE — RESEARCH only classification claims |

| API-077 | `GET` | `/api/images/{image_id}/mask.png` | L1482 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-078 | `POST` | `/api/images/{image_id}/measurements` | L1483 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-079 | `GET` | `/api/images/{image_id}/source.png` | L1484 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-080 | `GET` | `/api/images/{image_id}/viewer-source` | L1485 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-081 | `POST` | `/api/intake/extract-metadata` | L1486 | REVISE — DICOM metadata PHI path |

| API-082 | `GET` | `/api/notifications` | L1601 | REVISE — Recipient-only notification |

| API-083 | `POST` | `/api/notifications/read` | L1602 | REVISE — Idempotent mark read |

| API-084 | `GET` | `/api/patient-directory` | L1538 | REVISE — Doctor C/R/U policy |

| API-085 | `POST` | `/api/patient-directory` | L1539 | REVISE — 201 identity store privacy |

| API-086 | `DELETE` | `/api/patient-directory/{patient_id}` | L1540 | REVISE — Soft-delete and version check |

| API-087 | `GET` | `/api/patient-directory/{patient_id}` | L1541 | REVISE — Tenant scope |

| API-088 | `PUT` | `/api/patient-directory/{patient_id}` | L1542 | REVISE — Optimistic locking 409 |

| API-089 | `POST` | `/api/predict/{image_id}` | L1487 | REVISE — Idempotency + model provenance |

| API-090 | `POST` | `/api/review` | L1504 | REVISE — Action enum/lease/revision mismatch |

| API-091 | `POST` | `/api/reviews/batch` | L1505 | REVISE — Atomic multi-image + rollback |

| API-092 | `GET` | `/api/samples` | L1467 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-093 | `GET` | `/api/samples/{sample_id}/image` | L1468 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-094 | `GET` | `/api/stats` | L1611 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-095 | `POST` | `/api/upload` | L1488 | REVISE — 25MB + upload lease + 201 |

| API-096 | `POST` | `/api/v1/cases/confirm` | L1527 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-097 | `POST` | `/api/v1/cdss/evaluate` | L1528 | REVISE — Full clinical descriptors; avoid unsafe risk |

| API-098 | `POST` | `/api/v1/cdss/evaluate-multi` | L1529 | REVISE — Source-regions/risk aggregator |

| API-099 | `GET` | `/api/v1/clinical-templates` | L1530 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-100 | `POST` | `/api/v1/clinical-templates/apply` | L1531 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-101 | `GET` | `/api/v1/facilities` | L1547 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-102 | `POST` | `/api/v1/facilities` | L1548 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-103 | `POST` | `/api/v1/segment` | L1532 | REVISE — Actor & segmentation source schema |

| API-104 | `POST` | `/api/v1/segment/candidate` | L1533 | REVISE — Incomplete research policy |

| API-105 | `GET` | `/api/v1/visits` | L1549 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-106 | `POST` | `/api/v1/visits` | L1550 | REVISE — Visit linkage/ID ambiguity |

| API-107 | `GET` | `/api/v1/visits/{visit_code}` | L1551 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-108 | `POST` | `/api/v1/visits/{visit_code}/lock` | L1552 | REVISE — Visit locking authority |

| API-109 | `POST` | `/api/validate-image` | L1489 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-110 | `GET` | `/api/workspace/cases` | L1469 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-111 | `POST` | `/api/workspace/cases/search` | L1470 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-112 | `POST` | `/api/workspace/cases/{study_id}/assign` | L1471 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-113 | `POST` | `/api/workspace/cases/{study_id}/claim` | L1472 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-114 | `GET` | `/api/workspace/cases/{study_id}/correction-technicians` | L1512 | REVISE — REMOVE technician list |

| API-115 | `POST` | `/api/workspace/cases/{study_id}/corrections` | L1513 | REVISE — DEPRECATE duplicate corrections route |

| API-116 | `PUT` | `/api/workspace/cases/{study_id}/corrections` | L1514 | REVISE — DEPRECATE duplicate corrections route |

| API-117 | `DELETE` | `/api/workspace/cases/{study_id}/lease` | L1473 | REVISE — Lease release token tab ownership |

| API-118 | `POST` | `/api/workspace/cases/{study_id}/lease` | L1474 | REVISE — Atomic lease CAS |

| API-119 | `GET` | `/api/workspace/dashboard/summary` | L1475 | REVISE — Auth tenant scope |

| API-120 | `GET` | `/slides` | L1618 | VERIFY — auth, scope, request/response, HTTP errors, test ID |

| API-121 | `GET` | `/visits` | L1553 | REVISE — Confirm alias access control |

| API-122 | `POST` | `/visits` | L1554 | REVISE — Confirm alias access control |

| API-123 | `GET` | `/visits/{visit_code}` | L1555 | REVISE — Confirm alias access control |

| API-124 | `POST` | `/visits/{visit_code}/lock` | L1556 | REVISE — Confirm alias access control |

**Khuyến nghị RTM:** Tối thiểu một positive, một invalid input, một unauthorized/forbidden, một tenant isolation case và một idempotency/concurrency case nếu endpoint có side effect; RTM phải dùng tên test thực, không tạo tên kiểm thử giả. API-067 cần test 501 trong RUO; API-114 cần test 404/410 sau retire nếu policy đã phê duyệt.

### 4.3 Kiểm toán 20 ERR, 4 jobs và các NFR

| Nhóm | Finding | Chính sách sửa |
|---|---|---|

| ERR-001/002 | 400 invalid header và duplicate hash | 422 validation field-level hoặc 409 duplicate có link existing image theo quyền |

| ERR-003..006 | 401/403 auth và role | 401 Bearer; 403 role; token expiration + deny tests |

| ERR-007..011 | Cross-facility 403/404; lease 409; visit collision | thống nhất 404 tenant, lease 409, capacity controlled |

| ERR-012..014 | 413 50MB khác 25MB; 429 5/30 attempts | đồng bộ constants và Retry-After |

| ERR-015/016 | DB retry, RUO 501 | bounded backoff, error 501 fixed route |

| ERR-017/018 | 503 timeout/OOM nhưng CPU fallback status không rõ | 200 only on successful fallback, else 503 |

| ERR-019/020 | Caliper invalid và revision mismatch | 422 field error for invalid; 409 stale record |

| JOB-001 | missing retry_count column | schema retry state + safe path + backoff |

| JOB-002 | lease GC can race refresh | server-side TTL + CAS, GC not authoritative |

| JOB-003 | missing exported column | write artifact then update durable export status |

| JOB-004 | backup DB only | whole workspace backup/restore with keys and manifest |

| NFR-001..008 | performance numbers unsupported; upload size conflict | baseline fixtures and p95 benchmarks, single upload limit |

| NFR-009..014 | availability, zero PHI, 100% ACID and integrity overclaimed | risk-based testable criteria and evidence |

| NFR-015..020 | RUO global, UI shortcut mismatch, SQLite portability false | consistent UX spec and realistic migration roadmap |

## SECTION 5 — MASTER SPECIFICATION ACTION ITEM LIST

**P0 / SIGN-OFF BLOCKERS:**

1. Phê duyệt roster hai Actor, migrate/disable tất cả TECHNICIAN; xóa sơ đồ/quyền/các thông báo và route phụ thuộc.

2. Khóa chính sách dữ liệu PHI (lâm sàng vs nghiên cứu), review burned-in metadata/DICOM và export allowlist với chứng cứ.

3. Chuẩn hóa StudyStatus + image-quality reupload, tránh deadlock và mô hình 3 trạng thái mâu thuẫn.

4. Kiểm soát CaseLease atomic CAS + expected revision cho mọi ghi liên quan ca, fail-safe draft.

5. Xây rule table O-RADS US v2022 từ nguồn chính thức với approval của bác sĩ; không hạ nguy cơ chỉ vì shadowing.

6. Chuẩn hóa PixelSpacing per-axis/US-region và chính sách mm không hợp lệ; chặn CDSS phụ thuộc mm khi chưa hiệu chuẩn.

7. Liên kết region–mask–Caliper–CDSS–review revision và invalidation để không lưu kết quả stale.

8. Chứng minh RUO 501 server side và research export de-identification; không thể lách bằng UI/alias API.

9. Khắc phục backup toàn vẹn, file writes atomic, lệch jobs schema, bảo vệ model registry.

10. Đổi toàn bộ PASS/100%/production grade không được đối chứng sang UNVERIFIED/BLOCKED; bổ sung artifacts kiểm thử.

**P1 / CONSISTENCY:**

11. Đối chiếu đầy đủ 124 endpoint với OpenAPI thực tế và từng permission/status/schema, sửa login/create/upload/review examples.

12. Chốt chuẩn nội bộ FN-001..FN-010, ID các FN khác và RTM names; fix mismatch FN-009.

13. Chốt chính sách visit_number/coding/directory, tenant constraints, deletion/restrict và legacy migrations.

14. Cập nhật canvas transform, DPI, keyboard focus, undo/redo, both-ovary UX và multi-region workflow.

15. Quy hoạch job retry/backoff và notification enum/dedup per recipient; test restart/power loss.

16. Thiết lập benchmarks NFR tái lập; bỏ các claim không có bằng chứng: 100%, tuyệt đối, 0 bug.

**P2 / COMPLETENESS:**

17. Thiết lập versioned glossary, schema constraints, ERD đủ 26 bảng hoặc nhãn ERD trọng tâm.

18. Xem xét ADR/ISS còn mở và ký bởi PO, bác sĩ phụ trách lâm sàng, Security, QA.

19. Thực hiện regression matrix cho Windows 11, Chrome/Edge, DPI đa màn hình, offline, CPU/GPU fallback, restore.

### Mẫu tuyên bố thay thế cho trang ký duyệt

> **Trạng thái đặc tả:** BLOCKED FOR SIGN-OFF. Đã có danh mục 26 bảng dữ liệu và 124 API trong bản mô tả. Các tuyên bố hiện thực hóa, đáp ứng mục tiêu hiệu năng, an toàn RUO, tính tương thích và PASS kiểm thử chưa được kiểm chứng độc lập bằng codebase/migration/OpenAPI/test logs. Tài liệu chỉ được ký duyệt khi các lỗi BLOCKER/HIGH được giải quyết, các đầu mối clinical/PO/security/QA chấp thuận và có bằng chứng tái lập.

## PHỤ LỤC A — Exhaustive literal sweep cho TECHNICIAN/KTV và luồng Correction

Danh sách dưới đây được quét trực tiếp trên 2.136 dòng của đặc tả gốc. Đây là **chỉ mục sửa tài liệu**, không phải số lượng bug độc lập; một dòng có thể được nêu ở cả hai bảng. Các tên `technical_tester` trong telemetry là loại tham gia nghiên cứu, không tự động là actor có thể đăng nhập; vẫn phải tách khái niệm.

**Kiểm đếm:** 53 dòng có từ khóa vai trò KTV/TECHNICIAN hoặc vết `operator_name`, `technical_tester`; 29 dòng có Correction/Chụp lại; tổng 68 dòng duy nhất trên hai truy vấn này. Những chỗ không dùng đúng từ khóa nhưng lệ thuộc nghiệp vụ được phát hiện thêm qua sơ đồ, bảng và defects.

| Line | Context (rút gọn) | Quyết định xử lý |
|---|---|---|

| L48 | * **Đối tượng sử dụng**: Bác sĩ Chẩn đoán Hình ảnh, Bác sĩ Sản Phụ khoa, Kỹ thuật viên siêu âm và Quản trị viên hệ thống bệnh viện/viện nghiên cứ | REMOVE ROLE / merge responsibility into DOCTOR |

| L139 | 2. **Kỹ thuật viên Chẩn đoán Hình ảnh (TECHNICIAN)**: Phụ trách nạp ảnh, nhập thông tin hành chính, nhận các yêu cầu chụp lại/bổ sung ảnh (\`Corre | REMOVE ROLE / merge responsibility into DOCTOR |

| L175 | 2. **ACT-02: Kỹ thuật viên Siêu âm (Technician - \`role: "TECHNICIAN"\`)**: | REMOVE ROLE / merge responsibility into DOCTOR |

| L193 | \| Mã Module \| Chức năng / Hành động \| Bác sĩ (\`DOCTOR\`) \| Kỹ thuật viên (\`TECHNICIAN\`) \| Quản trị viên (\`ADMIN\`) \| Nguồn Xác thực \| | REMOVE ROLE / merge responsibility into DOCTOR |

| L237 | \| **MOD-002** \| Quản lý Ca khám & Lượt khám \| **FEAT-004** \| Tiếp nhận Ca khám (Intake) \| Tạo lượt khám (\`Visit\`) và ca siêu âm (\`Study\`), định d | REMOVE ROLE / merge responsibility into DOCTOR |

| L238 | \| \| \| **FEAT-005** \| Tải ảnh Siêu âm & DICOM \| Upload ảnh 2D (DICOM/PNG/JPG), trích xuất thẻ kỹ thuật DICOM \`PixelSpacing\`. \| Tech, Doctor \| P0 \| | REMOVE ROLE / merge responsibility into DOCTOR |

| L239 | \| \| \| **FEAT-006** \| Quản lý Danh sách Bệnh nhân \| Lưu trữ định danh hành chính bệnh nhân cơ sở, đối chiếu lịch sử khám lặp. \| Tech, Doctor \| P1 \|  | REMOVE ROLE / merge responsibility into DOCTOR |

| L250 | \| \| \| **FEAT-017** \| Yêu cầu Chỉnh sửa (Correction) \| Bác sĩ gửi yêu cầu chụp lại ảnh kèm lý do đến kỹ thuật viên phụ trách. \| Doctor, Tech \| P1  | REMOVE ROLE / merge responsibility into DOCTOR |

| L261 | \| **MOD-008** \| Thông báo & Tương tác \| **FEAT-028** \| Thông báo Lâm sàng Thời gian thực\| Nhận thông báo khi có ca mới, ca bàn giao, hoặc yêu cầu | REMOVE ROLE / merge responsibility into DOCTOR |

| L302 | * **Actor & Quyền**: \`DOCTOR\`, \`TECHNICIAN\`, \`ADMIN\`. | REMOVE ROLE / merge responsibility into DOCTOR |

| L339 | * **Actor & Quyền**: \`DOCTOR\`, \`TECHNICIAN\`. | REMOVE ROLE / merge responsibility into DOCTOR |

| L557 | \| **UC-001** \| Đăng nhập hệ thống \| Doctor, Tech, Admin \| Hệ thống xác thực \| MOD-001 \| P0 (Bắt buộc) \| | REMOVE ROLE / merge responsibility into DOCTOR |

| L559 | \| **UC-003** \| Khởi tạo ca siêu âm và lượt khám \| Doctor, Tech \| Database \| MOD-002 \| P0 (Bắt buộc) \| | REMOVE ROLE / merge responsibility into DOCTOR |

| L560 | \| **UC-004** \| Tải ảnh siêu âm & trích xuất DICOM \| Doctor, Tech \| Pydicom, OpenCV \| MOD-002 \| P0 (Bắt buộc) \| | REMOVE ROLE / merge responsibility into DOCTOR |

| L568 | \| **UC-012** \| Gửi yêu cầu chụp lại ảnh (Correction) \| Doctor \| Technician \| MOD-004 \| P1 (Quan trọng)\| | REMOVE ROLE / merge responsibility into DOCTOR |

| L581 | Tech["Kỹ thuật viên<br/>(TECHNICIAN)"] | REMOVE ROLE / merge responsibility into DOCTOR |

| L624 | Tech --> UC01 | REMOVE ROLE / merge responsibility into DOCTOR |

| L625 | Tech --> UC03 | REMOVE ROLE / merge responsibility into DOCTOR |

| L626 | Tech --> UC04 | REMOVE ROLE / merge responsibility into DOCTOR |

| L686 | actor Tech as Kỹ thuật viên / Bác sĩ | REMOVE ROLE / merge responsibility into DOCTOR |

| L692 | Tech->>UI: Mở màn hình #intake | REMOVE ROLE / merge responsibility into DOCTOR |

| L693 | Tech->>UI: Nhập tên bệnh nhân, tuổi, chọn bên buồng trứng (L/R) | REMOVE ROLE / merge responsibility into DOCTOR |

| L694 | Tech->>UI: Kéo thả tệp ảnh (DICOM / PNG) | REMOVE ROLE / merge responsibility into DOCTOR |

| L695 | Tech->>UI: Bấm "Tạo ca khám & Nạp ảnh" | REMOVE ROLE / merge responsibility into DOCTOR |

| L710 | UI->>Tech: Điều hướng sang Workstation Viewer | REMOVE ROLE / merge responsibility into DOCTOR |

| L794 | CORRECTION_REQUESTED --> IN_PROGRESS: Kỹ thuật viên bổ sung ảnh mới | REMOVE ROLE / merge responsibility into DOCTOR |

| L802 | \| \`PENDING\` \| Nạp ảnh siêu âm \| Ảnh tải lên hợp lệ, sinh xong bản ghi \`ImageModel\` \| \`IN_PROGRESS\` \| Tech / Doctor \| Sinh tác vụ AI inference ngầ | REMOVE ROLE / merge responsibility into DOCTOR |

| L804 | \| \`IN_PROGRESS\` \| Yêu cầu chụp lại ảnh \| Ảnh mờ, mất góc, không đúng quy cách siêu âm \| \`CORRECTION_REQUESTED\` \| Doctor \| Tạo bản ghi \`correction | REMOVE ROLE / merge responsibility into DOCTOR |

| L805 | \| \`CORRECTION_REQUESTED\` \| Kỹ thuật viên nạp lại ảnh \| Ảnh mới được tải lên liên kết với ca bệnh \| \`IN_PROGRESS\` \| Technician \| Chuyển trạng thái | REMOVE ROLE / merge responsibility into DOCTOR |

| L820 | \| **SCR-005** \| Màn hình Tiếp nhận Ca mới \| \`/#intake\` \| Tạo lượt khám mới, nhập demographic tối thiểu, kéo thả ảnh \| DOCTOR, TECHNICIAN \| | REMOVE ROLE / merge responsibility into DOCTOR |

| L823 | \| **SCR-008** \| Hàng đợi Duyệt & Sửa đổi \| \`/#approval\` \| Quản lý danh sách ca cần duyệt lại và các yêu cầu chỉnh sửa \| DOCTOR, TECHNICIAN \| | REMOVE ROLE / merge responsibility into DOCTOR |

| L857 | * Nút **"Yêu Cầu Chụp Lại"** (màu hổ phách): Gửi yêu cầu chỉnh sửa đến kỹ thuật viên. | REMOVE ROLE / merge responsibility into DOCTOR |

| L932 | * **Mục đích**: Bảng tra cứu hành chính nhẹ tại cơ sở giúp kỹ thuật viên tiếp nhận nhanh bệnh nhân cũ. | REMOVE ROLE / merge responsibility into DOCTOR |

| L1214 | \| \`participant_role\`\| VARCHAR(30)\| NOT NULL\| - \| - \| Vai trò: \`clinician\` (Bác sĩ), \`technical_tester\` \| \`"clinician"\` \| | REVIEW: research participant type ≠ actor login |

| L1281 | * **Mục đích**: Theo dõi tiến trình yêu cầu kỹ thuật viên chụp lại hoặc nạp lại ảnh siêu âm khi ảnh bị lỗi góc chụp, bóng cản không đạt hoặc mờ n | REMOVE ROLE / merge responsibility into DOCTOR |

| L1288 | \| \`technician_id\`\| VARCHAR(36) \| NULL \| FK \| NULL \| Tham chiếu \`users.id\` (Kỹ thuật viên tiếp nhận) \| \`"usr-tech-nam"\` \| | REMOVE ROLE / merge responsibility into DOCTOR |

| L1294 | \| \`updated_at\` \| DATETIME \| NOT NULL \| - \| UTC NOW \| Thời điểm kỹ thuật viên xử lý \| \`"2026-11-07T09:24:00Z"\` \| | REMOVE ROLE / merge responsibility into DOCTOR |

| L1400 | \| **FN-012** \| Yêu cầu chụp lại ảnh \| \`studies\`, \`users\` \| \`correction_requests\`, \`notifications\`, \`studies\`\| Chuyển trạng thái ca sang \`CORRECTI | REMOVE ROLE / merge responsibility into DOCTOR |

| L1425 | - \`403 Forbidden\`: Người dùng không có vai trò phù hợp (VD: Kỹ thuật viên truy cập API Admin, Bác sĩ chưa được cấp quyền xem dữ liệu cơ sở khác). | REMOVE ROLE / merge responsibility into DOCTOR |

| L1510 | \| **API-049** \| \`POST\` \| \`/api/cases/{study_id}/corrections\` \| Tạo yêu cầu chụp lại ảnh gửi tới Kỹ thuật viên \| \`study_id, Authorization\` \| \`Corr | REMOVE ROLE / merge responsibility into DOCTOR |

| L1512 | \| **API-114** \| \`GET\` \| \`/api/workspace/cases/{study_id}/correction-technicians\` \| Danh sách KTV phụ trách chụp ca để gửi yêu cầu \| \`study_id, Au | REMOVE ROLE / merge responsibility into DOCTOR |

| L1667 | "operator_name": "KTV. Lê Văn Cường", | REMOVE ROLE / merge responsibility into DOCTOR |

| L1692 | - \`pixel_spacing_mm\`: \`0.15\` (Khoảng cách điểm ảnh do kỹ thuật viên hiệu chuẩn). | REMOVE ROLE / merge responsibility into DOCTOR |

| L1796 | Hệ thống quản lý thông báo nội bộ tập trung thông qua bảng \`notifications\`, tự động phân phối thông báo cho các bác sĩ và kỹ thuật viên liên quan | REMOVE ROLE / merge responsibility into DOCTOR |

| L1800 | \| **EVT-NOTIF-01** \| \`NEW_STUDY_INTAKE\` \| Kỹ thuật viên \| Bác sĩ phụ trách / Trực phòng \| *"Ca khám mới [Mã BN: Lan.T] đã được chuyển tới hàng đợ | REMOVE ROLE / merge responsibility into DOCTOR |

| L1802 | \| **EVT-NOTIF-03** \| \`CORRECTION_REQUESTED\` \| Bác sĩ chẩn đoán \| Kỹ thuật viên chụp ảnh \| *"Bác sĩ yêu cầu chụp lại ảnh cho ca [Mã BN: Lan.T]: Cắ | REMOVE ROLE / merge responsibility into DOCTOR |

| L1803 | \| **EVT-NOTIF-04** \| \`CORRECTION_COMPLETED\` \| Kỹ thuật viên \| Bác sĩ chẩn đoán \| *"Kỹ thuật viên đã bổ sung ảnh chụp lại cho ca khám [Mã BN: Lan. | REMOVE ROLE / merge responsibility into DOCTOR |

| L1872 | - Bác sĩ và Kỹ thuật viên chỉ có quyền truy vấn các ca khám thuộc cơ sở mình đang công tác. Chỉ tài khoản Quản trị viên cấp cao (\`ADMIN\`) mới có  | REMOVE ROLE / merge responsibility into DOCTOR |

| L1916 | \| \`CORRECTION_REQUEST\` \| Luồng Hiệu chỉnh \| Bác sĩ gửi yêu cầu chụp lại ảnh tới KTV \| Quan trọng (NOTICE) \| | REMOVE ROLE / merge responsibility into DOCTOR |

| L1995 | \| **ERR-019** \| \`400\` \| \`ERR_CALIPER_NEGATIVE_VALUE\`\| Kỹ thuật viên hoặc bác sĩ nhập khoảng cách thước đo Caliper là số âm hoặc bằng 0. \| *"Khoản | REMOVE ROLE / merge responsibility into DOCTOR |

| L2080 | \| **ASM-002** \| Dữ liệu ảnh siêu âm đầu vào đã được kỹ thuật viên loại bỏ thông tin định danh trực quan trên góc ảnh (Burned-in PII). \| Quy trình | REMOVE ROLE / merge responsibility into DOCTOR |

| L2082 | \| **ASM-004** \| Người dùng hệ thống (Bác sĩ, KTV, Quản trị viên) đã được đào tạo cơ bản về chuẩn thuật ngữ IOTA và phân loại O-RADS v2022. \| Đối  | REMOVE ROLE / merge responsibility into DOCTOR |

| L2123 | \| 2 \| **Actor & Phân quyền (RBAC)** \| Liệt kê đầy đủ vai trò DOCTOR, TECHNICIAN, ADMIN; ma trận quyền hạn chi tiết và xử lý trái phép. \| **ĐẠT (1 | REMOVE ROLE / merge responsibility into DOCTOR |

**Correction-affinity sweep** — các dòng phụ thuộc workflow hoặc state cũ:

| Line | Context (rút gọn) | Quyết định xử lý |
|---|---|---|

| L139 | 2. **Kỹ thuật viên Chẩn đoán Hình ảnh (TECHNICIAN)**: Phụ trách nạp ảnh, nhập thông tin hành chính, nhận các yêu cầu chụp lại/bổ sung ảnh (\`Corre | REPLACE with in-study image quality/reupload |

| L176 | - Mục đích: Nạp bệnh nhân, tải ảnh siêu âm thô, hiệu chỉnh tỉ lệ Caliper ban đầu và xử lý các yêu cầu chụp lại ảnh (\`CorrectionRequest\`). | REPLACE with in-study image quality/reupload |

| L211 | \| \| Tạo yêu cầu sửa đổi hình ảnh (\`CorrectionRequest\`) \| C \| - \| U \| \`backend/app/routers/corrections.py\` \| | REPLACE with in-study image quality/reupload |

| L250 | \| \| \| **FEAT-017** \| Yêu cầu Chỉnh sửa (Correction) \| Bác sĩ gửi yêu cầu chụp lại ảnh kèm lý do đến kỹ thuật viên phụ trách. \| Doctor, Tech \| P1  | REPLACE with in-study image quality/reupload |

| L568 | \| **UC-012** \| Gửi yêu cầu chụp lại ảnh (Correction) \| Doctor \| Technician \| MOD-004 \| P1 (Quan trọng)\| | REPLACE with in-study image quality/reupload |

| L601 | UC12["UC-012: Yêu Cầu Chụp Lại (Correction)"] | REPLACE with in-study image quality/reupload |

| L793 | IN_PROGRESS --> CORRECTION_REQUESTED: Bác sĩ yêu cầu chụp lại | REPLACE with in-study image quality/reupload |

| L794 | CORRECTION_REQUESTED --> IN_PROGRESS: Kỹ thuật viên bổ sung ảnh mới | REPLACE with in-study image quality/reupload |

| L804 | \| \`IN_PROGRESS\` \| Yêu cầu chụp lại ảnh \| Ảnh mờ, mất góc, không đúng quy cách siêu âm \| \`CORRECTION_REQUESTED\` \| Doctor \| Tạo bản ghi \`correction | REPLACE with in-study image quality/reupload |

| L805 | \| \`CORRECTION_REQUESTED\` \| Kỹ thuật viên nạp lại ảnh \| Ảnh mới được tải lên liên kết với ca bệnh \| \`IN_PROGRESS\` \| Technician \| Chuyển trạng thái | REPLACE with in-study image quality/reupload |

| L857 | * Nút **"Yêu Cầu Chụp Lại"** (màu hổ phách): Gửi yêu cầu chỉnh sửa đến kỹ thuật viên. | REPLACE with in-study image quality/reupload |

| L1270 | \| \`event_type\` \| VARCHAR(64) \| NOT NULL \| - \| - \| Loại thông báo: \`NEW_STUDY\`, \`CORRECTION_DONE\`, \`ASSIGNED\`\| \`"NEW_STUDY"\` \| | REPLACE with in-study image quality/reupload |

| L1280 | #### DB-022: Bảng \`correction_requests\` (Yêu cầu Sửa đổi & Chụp lại Ảnh) | REPLACE with in-study image quality/reupload |

| L1281 | * **Mục đích**: Theo dõi tiến trình yêu cầu kỹ thuật viên chụp lại hoặc nạp lại ảnh siêu âm khi ảnh bị lỗi góc chụp, bóng cản không đạt hoặc mờ n | REPLACE with in-study image quality/reupload |

| L1286 | \| \`study_id\` \| VARCHAR(36) \| NOT NULL \| FK, IX \| - \| Tham chiếu \`studies.id\` cần chụp lại \| \`"stu-1102-88ef"\` \| | REPLACE with in-study image quality/reupload |

| L1291 | \| \`reason\` \| TEXT \| NULL \| - \| - \| Lý do yêu cầu chụp lại ảnh cụ thể \| \`"Ảnh bị lóa sáng vùng ranh giới u nang"\`\| | REPLACE with in-study image quality/reupload |

| L1364 | users \|\|--o{ correction_requests : "tạo hoặc nhận" | REPLACE with in-study image quality/reupload |

| L1370 | studies \|\|--o{ correction_requests : "yêu cầu sửa" | REPLACE with in-study image quality/reupload |

| L1400 | \| **FN-012** \| Yêu cầu chụp lại ảnh \| \`studies\`, \`users\` \| \`correction_requests\`, \`notifications\`, \`studies\`\| Chuyển trạng thái ca sang \`CORRECTI | REPLACE with in-study image quality/reupload |

| L1507 | #### Bảng 3.10.2.5: Nhóm 5 - Luồng Yêu cầu Chụp lại & Hiệu chỉnh (Correction Workflow - 5 APIs) | REPLACE with in-study image quality/reupload |

| L1510 | \| **API-049** \| \`POST\` \| \`/api/cases/{study_id}/corrections\` \| Tạo yêu cầu chụp lại ảnh gửi tới Kỹ thuật viên \| \`study_id, Authorization\` \| \`Corr | REPLACE with in-study image quality/reupload |

| L1511 | \| **API-050** \| \`PUT\` \| \`/api/cases/{study_id}/corrections\` \| Lưu bản nháp yêu cầu chụp lại ảnh \| \`study_id, Authorization\` \| \`CorrectionDraftReq | REPLACE with in-study image quality/reupload |

| L1512 | \| **API-114** \| \`GET\` \| \`/api/workspace/cases/{study_id}/correction-technicians\` \| Danh sách KTV phụ trách chụp ca để gửi yêu cầu \| \`study_id, Au | REPLACE with in-study image quality/reupload |

| L1513 | \| **API-115** \| \`POST\` \| \`/api/workspace/cases/{study_id}/corrections\` \| Tạo yêu cầu chụp lại ảnh từ giao diện Workstation \| \`study_id, Authoriza | REPLACE with in-study image quality/reupload |

| L1514 | \| **API-116** \| \`PUT\` \| \`/api/workspace/cases/{study_id}/corrections\` \| Cập nhật bản nháp chụp lại từ Workstation \| \`study_id, Authorization\` \| \` | REPLACE with in-study image quality/reupload |

| L1802 | \| **EVT-NOTIF-03** \| \`CORRECTION_REQUESTED\` \| Bác sĩ chẩn đoán \| Kỹ thuật viên chụp ảnh \| *"Bác sĩ yêu cầu chụp lại ảnh cho ca [Mã BN: Lan.T]: Cắ | REPLACE with in-study image quality/reupload |

| L1803 | \| **EVT-NOTIF-04** \| \`CORRECTION_COMPLETED\` \| Kỹ thuật viên \| Bác sĩ chẩn đoán \| *"Kỹ thuật viên đã bổ sung ảnh chụp lại cho ca khám [Mã BN: Lan. | REPLACE with in-study image quality/reupload |

| L1916 | \| \`CORRECTION_REQUEST\` \| Luồng Hiệu chỉnh \| Bác sĩ gửi yêu cầu chụp lại ảnh tới KTV \| Quan trọng (NOTICE) \| | REPLACE with in-study image quality/reupload |

| L2068 | \| **FN-012** \| Yêu cầu chụp lại ảnh \| \`tests/test_vinmec_api_smoke.py\` \| \`test_correction_workflow_lifecycle\`, \`test_notif_dispatch\` \| **PASS (Xa | REPLACE with in-study image quality/reupload |

**Done condition:** Chạy lại grep có phân loại ngoại lệ tài liệu lịch sử: không còn `TECHNICIAN`, `KTV`, `Tech` như actor, route nhận TECHNICIAN, `technician_id`, `operator_name` trong active schema, notification fan-out tới TECHNICIAN, state chờ kỹ thuật viên. Chỉ giữ từ khóa trong changelog/migration/audit lịch sử có nhãn deprecated hoặc provenance được bảo vệ.

### Nguồn tham chiếu ngoài tài liệu (không dùng để khẳng định code đã đúng/sai)

- ACR, **O-RADS US v2022 — Assessment Categories**, phát hành tháng 11/2022: https://cs.acr.org/-/media/ACR/Files/RADS/O-RADS/US-v2022/O-RADS--US-v2022-Assessment-Categories.pdf. Lưu ý bảng nêu follicle `≤3 cm`, và khối đặc có shadowing còn phân tầng theo color score/hình thái; **không có quy tắc shadowing→O-RADS2 cho mọi tổn thương**.

- HHS, **Guidance Regarding Methods for De-identification of Protected Health Information under HIPAA**: https://www.hhs.gov/hipaa/for-professionals/special-topics/de-identification/index.html. Phân biệt pseudonymization một trường với de-identification của toàn bộ dữ liệu; quy trình không đảm bảo rủi ro bằng không.

**Giới hạn cuối cùng:** Không có full source, migrations, môi trường và mẫu ảnh nên audit chưa thể xác nhận 124 route thực thi thật, 26 bảng hiện hữu thật, tính pháp lý chuyên biệt tại Việt Nam, hoặc mức độ chính xác lâm sàng; đây là audit đặc tả có bằng chứng văn bản và khuyến nghị cụ thể, không phải kiểm thử phần mềm đang chạy.
