import { request } from "./api.js";
import {
  $,
  $$,
  esc,
  button,
  loading,
  errorBox,
  empty,
  csv,
  download,
  toast,
} from "./ui.js";

export const KNOWN_ACTOR_NAMES = {
  admin: "Quản trị viên",
  "demo.admin": "Quản trị viên hệ thống",
  "local-owner-request": "Quản trị viên",
  "ai-inference-engine": "Hệ thống AI (Suy luận U-Net++)",
  system_ai_engine: "Hệ thống AI (Tự động)",
  "demo-seed": "Dữ liệu mẫu",
  "demo-seeder": "Dữ liệu mẫu",
  "clinical-admissions": "Bộ phận Tiếp nhận",
  doctor: "Bác sĩ phụ trách",
  "demo.tk01": "Kỹ thuật viên phòng khám",
  "doctor-9e4927460cb04007": "BS. Nguyễn Hữu Dũng",
  "af54b161-dc4c-4ade-837d-553311ed0f8d": "BS. Nguyễn Hữu Dũng",
  "4feb3aa8-9fff-40a1-a3b9-420c7b0a449d": "Quản trị viên",
  "b3e10001-dc4c-4ade-837d-553311ed0001": "BSCKII. Trần Thị Thanh Vân",
  "doctor-van-tran": "BSCKII. Trần Thị Thanh Vân",
  "b3e10002-dc4c-4ade-837d-553311ed0002": "ThS.BS. Lê Hoàng Yến",
  "doctor-yen-le": "ThS.BS. Lê Hoàng Yến",
  "b3e10003-dc4c-4ade-837d-553311ed0003": "BSCKI. Vũ Thị Thu Trang",
  "doctor-trang-vu": "BSCKI. Vũ Thị Thu Trang",
  "b3e10004-dc4c-4ade-837d-553311ed0004": "BSCKI. Phạm Quốc Huy",
  "doctor-huy-pham": "BSCKI. Phạm Quốc Huy",
  "b3e10005-dc4c-4ade-837d-553311ed0005": "ThS.BS. Đỗ Thùy Linh",
  "doctor-linh-do": "ThS.BS. Đỗ Thùy Linh",
  "b3e10006-dc4c-4ade-837d-553311ed0006": "PGS.TS.BS. Hoàng Đức Minh",
  "doctor-minh-hoang": "PGS.TS.BS. Hoàng Đức Minh",
  "b3e10007-dc4c-4ade-837d-553311ed0007": "ThS.BS. Phan Thu Hà",
  "doctor-ha-phan": "ThS.BS. Phan Thu Hà",
  "b3e10008-dc4c-4ade-837d-553311ed0008": "BSCKII. Đặng Quốc Cường",
  "doctor-cuong-dang": "BSCKII. Đặng Quốc Cường",
  "b3e10009-dc4c-4ade-837d-553311ed0009": "BSCKI. Bùi Ngọc Diệp",
  "doctor-diep-bui": "BSCKI. Bùi Ngọc Diệp",
  "b3e10010-dc4c-4ade-837d-553311ed0010": "ThS.BS. Trịnh Hoài Nam",
  "doctor-nam-trinh": "ThS.BS. Trịnh Hoài Nam",
  "b3e10011-dc4c-4ade-837d-553311ed0011": "BSCKI. Dương Mai Lan",
  "doctor-lan-duong": "BSCKI. Dương Mai Lan",
  "b3e10012-dc4c-4ade-837d-553311ed0012": "BSCKII. Mai Quốc Tuấn",
  "doctor-tuan-mai": "BSCKII. Mai Quốc Tuấn",
};

export const AUDIT_EVENT_MAP = {
  // Xác thực & Đăng nhập
  GOOGLE_LOGIN_SUCCESS: {
    label: "Đăng nhập bằng Google",
    category: "auth",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Mã định danh",
  },
  LOGIN_SUCCESS: {
    label: "Đăng nhập hệ thống",
    category: "auth",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Tài khoản",
  },
  LOGIN: {
    label: "Đăng nhập hệ thống",
    category: "auth",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Tài khoản",
  },
  LOGIN_FAILED: {
    label: "Đăng nhập thất bại",
    category: "auth",
    defaultOutcome: { text: "Thất bại", type: "danger" },
    entityLabel: "Tài khoản",
  },
  LOGOUT: {
    label: "Đăng xuất",
    category: "auth",
    defaultOutcome: { text: "Thành công", type: "neutral" },
    entityLabel: "Tài khoản",
  },
  GOOGLE_IDENTITY_LINK_APPROVE: {
    label: "Phê duyệt liên kết Google",
    category: "auth",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Người dùng",
  },

  // Hình ảnh siêu âm & Phân tích AI
  CLINICAL_IMAGE_READ: {
    label: "Xem ảnh siêu âm",
    category: "image",
    groupLabel: (count) => `Xem ${count} ảnh siêu âm`,
    entityLabel: "Ảnh siêu âm",
  },
  CLINICAL_MASK_READ: {
    label: "Xem mặt nạ phân đoạn",
    category: "image",
    groupLabel: (count) => `Xem ${count} mặt nạ phân đoạn`,
    entityLabel: "Mặt nạ",
  },
  CLINICAL_FOLLICLE_BUNDLE_READ: {
    label: "Xem dữ liệu nang noãn",
    category: "image",
    groupLabel: (count) => `Xem ${count} gói dữ liệu nang noãn`,
    entityLabel: "Dữ liệu nang",
  },
  UPLOAD_IMAGE: {
    label: "Tải lên ảnh siêu âm",
    category: "image",
    groupLabel: (count) => `Tải lên ${count} ảnh siêu âm`,
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ảnh siêu âm",
  },
  VALIDATE_IQA: {
    label: "Kiểm tra chất lượng ảnh (IQA)",
    category: "image",
    entityLabel: "Ảnh siêu âm",
  },
  IMAGE_QUALITY_UPDATED: {
    label: "Cập nhật đánh giá chất lượng ảnh",
    category: "image",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ảnh siêu âm",
  },
  IMAGE_IQA_WARNING_OVERRIDE: {
    label: "Bỏ qua cảnh báo chất lượng ảnh",
    category: "image",
    defaultOutcome: { text: "Thành công", type: "warning" },
    entityLabel: "Ảnh siêu âm",
  },
  IMAGE_CALIBRATE_MANUAL: {
    label: "Hiệu chỉnh thước đo thủ công",
    category: "image",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ảnh siêu âm",
  },
  CALIBRATE_SPACING: {
    label: "Cập nhật hiệu chuẩn khoảng cách",
    category: "image",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ảnh siêu âm",
  },
  RUN_PREDICTION: {
    label: "Chạy phân tích AI",
    category: "image",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ảnh siêu âm",
  },
  INFERENCE_RUN: {
    label: "Chạy phân tích AI",
    category: "image",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ảnh siêu âm",
  },
  DOCTOR_ACCEPTED_RAW: {
    label: "Bác sĩ chấp thuận kết quả AI",
    category: "image",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Đánh giá",
  },
  DOCTOR_MODIFIED: {
    label: "Bác sĩ chỉnh sửa thước đo / mặt nạ",
    category: "image",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Đánh giá",
  },
  DOCTOR_REJECTED_ALL: {
    label: "Bác sĩ bác bỏ kết quả AI",
    category: "image",
    defaultOutcome: { text: "Bác bỏ", type: "warning" },
    entityLabel: "Đánh giá",
  },
  MASK_EDIT: {
    label: "Chỉnh sửa mặt nạ tổn thương",
    category: "image",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Mặt nạ",
  },
  GROUND_TRUTH_CONFIRMED: {
    label: "Xác nhận nhãn chuẩn (Ground Truth)",
    category: "image",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ảnh siêu âm",
  },
  CONFIRM: {
    label: "Xác nhận vùng tổn thương",
    category: "image",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Vùng tổn thương",
  },
  SAVE: {
    label: "Lưu thông tin vùng tổn thương",
    category: "image",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Vùng tổn thương",
  },
  REVIEW_SAVED: {
    label: "Lưu kết quả rà soát",
    category: "image",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Đánh giá",
  },

  // Ca khám & Lượt khám
  CLINICAL_CASE_READ: {
    label: "Xem hồ sơ ca khám",
    category: "case",
    entityLabel: "Ca khám",
  },
  CLINICAL_CASE_SIGNOFF: {
    label: "Ký duyệt kết luận ca khám",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ca khám",
  },
  CLINICAL_CASE_ACCESS_DENIED: {
    label: "Truy cập ca khám bị từ chối",
    category: "case",
    defaultOutcome: { text: "Bị từ chối", type: "danger" },
    entityLabel: "Ca khám",
  },
  CLINICAL_API_ACCESS_DENIED: {
    label: "Truy cập API bị từ chối",
    category: "other",
    defaultOutcome: { text: "Bị từ chối", type: "danger" },
    entityLabel: "Đường dẫn",
  },
  ACCESS_DENIED: {
    label: "Truy cập bị từ chối",
    category: "other",
    defaultOutcome: { text: "Bị từ chối", type: "danger" },
    entityLabel: "Tài nguyên",
  },
  CLINICAL_CASE_DELETE: {
    label: "Xóa ca khám",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "warning" },
    entityLabel: "Ca khám",
  },
  CASE_LOCKED: {
    label: "Khóa ca khám",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "neutral" },
    entityLabel: "Ca khám",
  },
  CASE_REASSIGNED: {
    label: "Chuyển giao người phụ trách ca",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ca khám",
  },
  INTAKE_SIDES_UPDATED: {
    label: "Cập nhật bên chụp buồng trứng",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ca khám",
  },
  VISIT_CREATED: {
    label: "Tạo lượt tiếp nhận",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Lượt khám",
  },
  VISIT_PATIENT_LINKED: {
    label: "Liên kết bệnh nhân với lượt khám",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Lượt khám",
  },
  EXAM_WORKSPACE_OPENED: {
    label: "Mở bàn làm việc",
    category: "case",
    entityLabel: "Lượt khám",
  },
  EXAM_STARTED: {
    label: "Bắt đầu ca khám",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ca khám",
  },
  EXAM_COMPLETED: {
    label: "Hoàn thành ca khám",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ca khám",
  },
  SIGN_PRELIM: {
    label: "Ký sơ bộ kết luận",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ca khám",
  },
  APPROVE: {
    label: "Phê duyệt ca khám",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ca khám",
  },
  REJECT: {
    label: "Từ chối duyệt ca khám",
    category: "case",
    defaultOutcome: { text: "Từ chối", type: "warning" },
    entityLabel: "Ca khám",
  },
  LOCK: {
    label: "Khóa dữ liệu",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "neutral" },
    entityLabel: "Dữ liệu",
  },
  UNLOCK: {
    label: "Mở khóa dữ liệu",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "neutral" },
    entityLabel: "Dữ liệu",
  },
  CASE_CREATED: {
    label: "Tạo ca khám",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ca khám",
  },
  CASE_UPDATED: {
    label: "Cập nhật ca khám",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ca khám",
  },

  // Báo cáo
  CLINICAL_REPORT_PREVIEW: {
    label: "Xem trước báo cáo",
    category: "report",
    entityLabel: "Báo cáo",
  },
  CLINICAL_REPORT_EXPORT: {
    label: "Xuất báo cáo ca bệnh",
    category: "report",
    entityLabel: "Báo cáo",
  },
  EXPORT_REPORT: {
    label: "Xuất báo cáo kết quả",
    category: "report",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Báo cáo",
  },
  REPORT_EXPORTED: {
    label: "Xuất báo cáo",
    category: "report",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Báo cáo",
  },
  DEMO_CLINICAL_REVIEW: {
    label: "Rà soát kết quả lâm sàng",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Đánh giá",
  },
  AI_INFERENCE_COMPLETED: {
    label: "Suy luận mô hình AI",
    category: "image",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ca khám",
  },
  DEMO_CASE_INTAKE: {
    label: "Tiếp nhận ca khám",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ca khám",
  },
  DEMO_CASE_SEEDED: {
    label: "Khởi tạo dữ liệu mẫu",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "neutral" },
    entityLabel: "Ca khám",
  },
  CASE_ASSIGNED: {
    label: "Phân công bác sĩ phụ trách",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ca khám",
  },
  PATIENT_DIRECTORY_CREATED: {
    label: "Tạo danh bạ bệnh nhân",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Danh bạ",
  },
  PATIENT_DIRECTORY_UPDATED: {
    label: "Cập nhật danh bạ bệnh nhân",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Danh bạ",
  },
  RUN_PREDICTION: {
    label: "Phân tích AI U-Net++",
    category: "image",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ảnh siêu âm",
  },
  VALIDATE_IQA: {
    label: "Kiểm định chất lượng ảnh (IQA)",
    category: "image",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Ảnh siêu âm",
  },
  ADMIN_EMAIL_MIGRATED: {
    label: "Cập nhật email quản trị",
    category: "other",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Quản trị viên",
  },

  // Quản trị & Hệ thống
  ADMIN_USER_CREATE: {
    label: "Tạo tài khoản người dùng",
    category: "other",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Người dùng",
  },
  ADMIN_USER_UPDATE: {
    label: "Cập nhật tài khoản người dùng",
    category: "other",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Người dùng",
  },
  ADMIN_USER_DELETE: {
    label: "Xóa tài khoản người dùng",
    category: "other",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Người dùng",
  },
  ROLE_CHANGE: {
    label: "Thay đổi phân quyền vai trò",
    category: "other",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Người dùng",
  },
  SETTINGS_UPDATED: {
    label: "Cập nhật cấu hình hệ thống",
    category: "other",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Cấu hình",
  },
  BACKUP_CREATED: {
    label: "Tạo bản sao lưu dữ liệu",
    category: "other",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Sao lưu",
  },
  FACILITY_CREATED: {
    label: "Tạo cơ sở y tế mới",
    category: "other",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Cơ sở",
  },
  REGISTER_CANDIDATE_MODEL: {
    label: "Đăng ký mô hình AI ứng viên",
    category: "other",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Mô hình",
  },
  REMOVE_CANDIDATE_MODEL: {
    label: "Gỡ bỏ mô hình AI ứng viên",
    category: "other",
    defaultOutcome: { text: "Thành công", type: "warning" },
    entityLabel: "Mô hình",
  },
  USER_FEEDBACK: {
    label: "Phản hồi người dùng",
    category: "other",
    defaultOutcome: { text: "Thành công", type: "neutral" },
    entityLabel: "Ý kiến",
  },
  PATIENT_CREATE: {
    label: "Tạo hồ sơ bệnh nhân",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Bệnh nhân",
  },
  PATIENT_UPDATE: {
    label: "Cập nhật hồ sơ bệnh nhân",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "success" },
    entityLabel: "Bệnh nhân",
  },
  PATIENT_DELETE: {
    label: "Xóa hồ sơ bệnh nhân",
    category: "case",
    defaultOutcome: { text: "Thành công", type: "warning" },
    entityLabel: "Bệnh nhân",
  },
};

export const auditDetails = (entry) =>
  entry.details
    ? Object.entries(entry.details)
        .map(([key, value]) => `${key}: ${value}`)
        .join(" · ")
    : "";

export function resolveAuditEvent(entry) {
  const actionType = String(entry?.action_type || "");
  const mapping = AUDIT_EVENT_MAP[actionType];
  let label = mapping?.label;
  if (!label) {
    const raw = actionType || "SỰ KIỆN";
    const spaced = raw.replace(/_/g, " ").toLowerCase();
    label = spaced.charAt(0).toUpperCase() + spaced.slice(1);
  }

  let outcome = { text: "Thành công", type: "success" };
  const details = entry?.details || {};
  if (details.outcome) {
    if (details.outcome === "ALLOWED") {
      outcome = { text: "Thành công", type: "success" };
    } else if (details.outcome === "DENIED") {
      outcome = { text: "Bị từ chối", type: "danger" };
    } else {
      outcome = { text: String(details.outcome), type: "neutral" };
    }
  } else if (mapping?.defaultOutcome) {
    outcome = mapping.defaultOutcome;
  } else if (
    actionType.includes("DENIED") ||
    actionType.includes("FAILED")
  ) {
    outcome = { text: "Thất bại", type: "danger" };
  } else if (actionType.includes("REJECT")) {
    outcome = { text: "Từ chối", type: "warning" };
  }

  const entityLabel = mapping?.entityLabel || entry?.entity_name || "Đối tượng";

  return { label, outcome, entityLabel, mapping };
}

function parseTimestampDiffSec(ts1, ts2) {
  if (!ts1 || !ts2) return 999999;
  const parse = (ts) => {
    const m = String(ts).match(/^(\d{2})\/(\d{2})\/(\d{4}) (\d{2}):(\d{2}):(\d{2})$/);
    if (!m) return null;
    return new Date(`${m[3]}-${m[2]}-${m[1]}T${m[4]}:${m[5]}:${m[6]}Z`).getTime();
  };
  const t1 = parse(ts1);
  const t2 = parse(ts2);
  if (t1 === null || t2 === null) return 999999;
  return Math.abs(t1 - t2) / 1000;
}

export function groupAuditEntries(rows, enabled = true) {
  if (!enabled || !Array.isArray(rows) || rows.length <= 1) {
    return (rows || []).map((r) => ({ isGroup: false, ...r, rawEvents: [r] }));
  }

  const result = [];
  let currentGroup = null;

  const GROUPABLE_ACTIONS = new Set([
    "CLINICAL_IMAGE_READ",
    "CLINICAL_MASK_READ",
    "CLINICAL_FOLLICLE_BUNDLE_READ",
    "UPLOAD_IMAGE",
  ]);

  for (const row of rows) {
    const { outcome } = resolveAuditEvent(row);
    const canGroup =
      GROUPABLE_ACTIONS.has(row.action_type) && outcome.type !== "danger";

    if (!canGroup) {
      if (currentGroup) {
        result.push(finishGroup(currentGroup));
        currentGroup = null;
      }
      result.push({ isGroup: false, ...row, rawEvents: [row] });
      continue;
    }

    if (currentGroup) {
      const sameActor = currentGroup.actor_id === row.actor_id;
      const sameAction = currentGroup.action_type === row.action_type;
      const sameOutcome = currentGroup.outcome.text === outcome.text;
      const currentStudy = currentGroup.details?.study_id;
      const rowStudy = row.details?.study_id;
      const sameContext = !currentStudy || !rowStudy || currentStudy === rowStudy;
      const timeDiffSec = parseTimestampDiffSec(currentGroup.latestTimestamp, row.timestamp);
      const withinWindow = timeDiffSec <= 60;

      if (sameActor && sameAction && sameOutcome && sameContext && withinWindow) {
        currentGroup.rawEvents.push(row);
        currentGroup.count++;
        continue;
      } else {
        result.push(finishGroup(currentGroup));
        currentGroup = null;
      }
    }

    currentGroup = {
      isGroup: true,
      ...row,
      count: 1,
      outcome,
      latestTimestamp: row.timestamp,
      rawEvents: [row],
    };
  }

  if (currentGroup) {
    result.push(finishGroup(currentGroup));
  }

  return result;
}

function finishGroup(group) {
  if (group.count === 1) {
    return { ...group, isGroup: false };
  }
  const mapping = AUDIT_EVENT_MAP[group.action_type];
  const groupLabel = mapping?.groupLabel
    ? mapping.groupLabel(group.count)
    : `${mapping?.label || group.action_type} (${group.count})`;
  return {
    ...group,
    isGroup: true,
    displayLabel: groupLabel,
  };
}

export function formatAuditTime(ts) {
  if (!ts) return "—";
  const m = String(ts).match(/^(\d{2}\/\d{2}\/\d{4}) (\d{2}:\d{2}):(\d{2})$/);
  if (m) {
    return `<span class="audit-time-val"><span class="audit-time-date">${m[1]}</span> <span class="audit-time-clock">${m[2]}<span class="audit-time-sec">:${m[3]}</span></span></span>`;
  }
  return `<span class="audit-time-val">${esc(ts)}</span>`;
}

export function getActorDisplayName(r, userMap = null) {
  let name = (r.actor_name || "").trim();
  if (!name && userMap) {
    name = (userMap.get(r.actor_id) || "").trim();
  }
  if (!name) {
    name = KNOWN_ACTOR_NAMES[r.actor_id] || "";
  }
  if (!name) {
    if (r.actor_id === "admin") {
      name = "Quản trị viên";
    } else if (r.actor_id?.startsWith("admin-") || r.actor_id?.startsWith("admin_")) {
      name = "Quản trị viên";
    } else {
      // Safe fallback: use actual username or recorded identifier; never fabricate names
      name = r.actor_id || "Chưa xác định";
    }
  }
  return name;
}

export function getObjectDisplayName(item) {
  if (item.object_name && item.object_name.trim()) {
    return item.object_name.trim();
  }
  const { entityLabel } = resolveAuditEvent(item);
  const side = item.details?.laterality;
  if (item.entity_name === "image" || item.action_type?.includes("IMAGE") || item.action_type?.includes("MASK")) {
    const sideText = side === "L" ? "buồng trứng Trái" : (side === "R" ? "buồng trứng Phải" : "siêu âm");
    if (item.entity_id?.startsWith("demo-img-")) {
      return `Ảnh ${sideText} (${item.entity_id})`;
    }
    return `Ảnh ${sideText}`;
  }
  if (item.entity_name === "study" || item.action_type?.includes("CASE") || item.action_type?.includes("VISIT")) {
    if (item.entity_id?.startsWith("demo-study-") || item.entity_id?.startsWith("syn-study-")) {
      return `Ca khám ${item.entity_id}`;
    }
    return `Ca khám`;
  }
  if (item.entity_name === "doctor_reviews") {
    if (item.entity_id?.endsWith("-L")) return "Đánh giá buồng trứng Trái";
    if (item.entity_id?.endsWith("-R")) return "Đánh giá buồng trứng Phải";
    return "Đánh giá của bác sĩ";
  }
  if (item.entity_name === "backup") {
    return `Bản sao lưu (${item.entity_id})`;
  }
  if (item.entity_name === "auth") {
    return "Phiên xác thực";
  }
  return entityLabel;
}

export function formatActorDisplay(r, userMap = null) {
  const displayName = getActorDisplayName(r, userMap);
  return `<strong class="audit-actor-name" title="Mã tài khoản: ${esc(r.actor_id)}">${esc(displayName)}</strong>`;
}

function renderStatusBadge(outcome) {
  return `<span class="audit-status ${esc(outcome.type)}"><span class="audit-dot"></span>${esc(outcome.text)}</span>`;
}

function renderDetailsCard(item, userMap = null) {
  const actorName = getActorDisplayName(item, userMap);

  if (item.isGroup) {
    return `<div class="audit-detail-card audit-group-card">
      <div class="audit-detail-header">
        <div>
          <strong>Danh sách ${item.rawEvents.length} sự kiện trong nhóm liên tiếp</strong>
          <p class="muted small" style="margin:2px 0 0 0;">Người thực hiện: <strong>${esc(actorName)}</strong> <span class="mono muted">(${esc(item.actor_id)})</span></p>
        </div>
      </div>
      <div class="audit-subtable-wrap">
        <table class="audit-subtable">
          <thead>
            <tr>
              <th style="width:160px;">Thời gian</th>
              <th style="width:120px;">Loại đối tượng</th>
              <th style="min-width:220px;">Tên đối tượng</th>
              <th>Mã kỹ thuật (UUID)</th>
              <th>Chi tiết</th>
            </tr>
          </thead>
          <tbody>
            ${item.rawEvents
              .map((e) => {
                const { entityLabel } = resolveAuditEvent(e);
                const objName = getObjectDisplayName(e);
                const detailsStr = auditDetails(e);
                return `<tr>
                  <td class="mono small audit-time-cell">${esc(e.timestamp)}</td>
                  <td>${esc(entityLabel)}</td>
                  <td><strong class="audit-object-name">${esc(objName)}</strong></td>
                  <td class="mono id-with-copy">
                    <span class="id-text" title="${esc(e.entity_id)}">${esc(e.entity_id)}</span>
                    <button type="button" class="btn-copy" data-copy="${esc(e.entity_id)}" title="Sao chép mã đối tượng">Sao chép</button>
                  </td>
                  <td class="small muted">${esc(detailsStr) || "—"}</td>
                </tr>`;
              })
              .join("")}
          </tbody>
        </table>
      </div>
    </div>`;
  }

  const { label, outcome, entityLabel } = resolveAuditEvent(item);
  const objectName = getObjectDisplayName(item);
  const details = item.details || {};
  const detailKeys = Object.keys(details);

  return `<div class="audit-detail-card">
    <div class="audit-detail-header">
      <strong>Chi tiết hoạt động #${esc(item.id)}</strong>
      <span class="mono small muted">${esc(item.timestamp)}</span>
    </div>
    <div class="audit-detail-grid">
      <div class="audit-detail-item">
        <span class="label">Người thực hiện</span>
        <div class="val audit-detail-value">
          <strong>${esc(actorName)}</strong>
          <small class="mono muted audit-detail-meta">Tài khoản: ${esc(item.actor_id)}</small>
        </div>
      </div>
      <div class="audit-detail-item">
        <span class="label">Hành động</span>
        <div class="val audit-detail-value">
          <span>${esc(label)}</span>
          <small class="mono muted audit-detail-meta">${esc(item.action_type)}</small>
        </div>
      </div>
      <div class="audit-detail-item">
        <span class="label">Đối tượng (${esc(entityLabel)})</span>
        <div class="val audit-detail-value">
          <strong class="audit-object-name">${esc(objectName)}</strong>
          <div class="mono id-with-copy">
            <span class="id-text" title="${esc(item.entity_id)}">${esc(item.entity_id)}</span>
            <button type="button" class="btn-copy" data-copy="${esc(item.entity_id)}" title="Sao chép mã đối tượng">Sao chép</button>
          </div>
        </div>
      </div>
      <div class="audit-detail-item">
        <span class="label">Kết quả thực hiện</span>
        <span class="val">${renderStatusBadge(outcome)}</span>
      </div>
      ${
        detailKeys.length
          ? `<div class="audit-detail-item">
              <span class="label">Thông tin bổ sung</span>
              <div class="val audit-tags">
                ${detailKeys
                  .map((k) => `<span class="audit-tag"><strong>${esc(k)}:</strong> ${esc(details[k])}</span>`)
                  .join("")}
              </div>
            </div>`
          : ""
      }
    </div>
  </div>`;
}

export async function hienThiKiemToan(target) {
  target.innerHTML = `
    <div class="banner info">Nhật ký hoạt động hệ thống (WORM). Dữ liệu chỉ đọc và phục vụ mục đích kiểm toán tuân thủ.</div>
    <div class="filters audit-toolbar">
      <input name="q" type="search" aria-label="Tìm kiếm nhật ký" placeholder="Tìm người thực hiện, hành vi, mã đối tượng...">
      <select name="category" aria-label="Danh mục hoạt động">
        <option value="">Tất cả hoạt động</option>
        <option value="auth">Đăng nhập &amp; Xác thực</option>
        <option value="case">Ca khám &amp; Tiếp nhận</option>
        <option value="image">Hình ảnh &amp; Phân tích AI</option>
        <option value="report">Báo cáo &amp; Xuất dữ liệu</option>
        <option value="other">Hệ thống &amp; Khác</option>
      </select>
      <select name="result" aria-label="Kết quả">
        <option value="">Tất cả kết quả</option>
        <option value="success">Thành công</option>
        <option value="failure">Thất bại / Bị từ chối</option>
      </select>
      <label class="small">Từ <input name="from" type="date" aria-label="Từ ngày"></label>
      <label class="small">Đến <input name="to" type="date" aria-label="Đến ngày"></label>
      <label class="audit-group-toggle" title="Gộp các hoạt động xem ảnh liên tiếp cùng người thực hiện">
        <input type="checkbox" name="group_events">
        <span>Gộp lặp</span>
      </label>
      <div class="toolbar-actions">
        ${button("Xuất CSV", "audit-export", "secondary", "file")}
      </div>
    </div>
    <section class="panel" id="auditRows">${loading()}</section>
  `;

  let page = 1;
  let pageSize = 15;
  let total = 0;
  let rows = [];
  let version = 0;
  let groupEnabled = false;
  const expandedRowIds = new Set();
  const userMap = new Map();

  // Prefill known actors
  for (const [k, v] of Object.entries(KNOWN_ACTOR_NAMES)) {
    userMap.set(k, v);
  }

  // Load system users in background to dynamically resolve any new doctor/admin accounts
  request("/api/auth/users")
    .then((data) => {
      const list = Array.isArray(data) ? data : data?.items || [];
      for (const u of list) {
        if (u.full_name && u.id) {
          userMap.set(u.id, u.full_name);
        }
      }
      renderTable();
    })
    .catch(() => {});

  const filters = () => ({
    q: $(`[name=q]`, target)?.value.trim() || "",
    category: $(`[name=category]`, target)?.value || "",
    result: $(`[name=result]`, target)?.value || "",
    from: $(`[name=from]`, target)?.value || "",
    to: $(`[name=to]`, target)?.value || "",
  });

  const renderTable = () => {
    const box = $("#auditRows", target);
    if (!box) return;

    if (!rows.length) {
      box.innerHTML = empty(
        "Không tìm thấy nhật ký phù hợp",
        "Vui lòng thử điều chỉnh từ khóa tìm kiếm hoặc các tiêu chí bộ lọc."
      );
      return;
    }

    const processedRows = groupAuditEntries(rows, groupEnabled);
    const totalPages = Math.max(1, Math.ceil(total / pageSize));
    const startRecord = total === 0 ? 0 : (page - 1) * pageSize + 1;
    const endRecord = Math.min(page * pageSize, total);

    const rowsMarkup = processedRows
      .map((item, idx) => {
        const rowId = item.isGroup ? `group-${page}-${idx}` : `item-${item.id}`;
        const isExpanded = expandedRowIds.has(rowId);
        const { label, outcome } = resolveAuditEvent(item);
        const displayLabel = item.isGroup ? item.displayLabel : label;
        const actorName = getActorDisplayName(item, userMap);
        const objectName = getObjectDisplayName(item);

        let rowHtml = `
          <tr class="audit-row${item.isGroup ? " is-group" : ""}${isExpanded ? " expanded" : ""}" data-row-id="${esc(rowId)}" tabindex="0" role="button" aria-expanded="${isExpanded ? "true" : "false"}">
            <td class="mono col-time audit-time-cell">${formatAuditTime(item.timestamp)}</td>
            <td class="col-actor"><div class="audit-actor-cell"><strong class="audit-actor-name">${esc(actorName)}</strong></div></td>
            <td class="col-activity">
              <div class="audit-activity-cell">
                <div class="audit-activity-content">
                  <div class="audit-activity-line">
                    <span class="audit-activity-label">${esc(displayLabel)}</span>
                    ${!item.isGroup && objectName && objectName !== label ? `<span class="audit-object-tag">${esc(objectName)}</span>` : ""}
                    ${item.isGroup ? `<span class="badge audit-group-pill" title="Nhấn để xem ${item.count} sự kiện">${item.count} sự kiện</span>` : ""}
                  </div>
                </div>
                <span class="audit-expand-icon" aria-hidden="true">›</span>
              </div>
            </td>
            <td class="col-result">${renderStatusBadge(outcome)}</td>
          </tr>
        `;

        if (isExpanded) {
          rowHtml += `
            <tr class="audit-detail-row" data-for="${esc(rowId)}">
              <td colspan="4">${renderDetailsCard(item, userMap)}</td>
            </tr>
          `;
        }

        return rowHtml;
      })
      .join("");

    box.innerHTML = `
      <div class="table-wrap">
        <table class="audit-table">
          <thead>
            <tr>
              <th class="col-time">Thời gian</th>
              <th class="col-actor">Người thực hiện</th>
              <th class="col-activity">Hoạt động</th>
              <th class="col-result">Kết quả</th>
            </tr>
          </thead>
          <tbody>
            ${rowsMarkup}
          </tbody>
        </table>
      </div>
      <div class="pagination audit-pagination">
        <div class="pagination-info">
          <span>Hiển thị <strong>${startRecord}–${endRecord}</strong> / <strong>${total.toLocaleString("vi-VN")}</strong> hoạt động</span>
          <span class="page-size-selector">
            <label for="auditPageSize">Số dòng:</label>
            <select id="auditPageSize" aria-label="Số bản ghi mỗi trang">
              <option value="15"${pageSize === 15 ? " selected" : ""}>15</option>
              <option value="30"${pageSize === 30 ? " selected" : ""}>30</option>
              <option value="50"${pageSize === 50 ? " selected" : ""}>50</option>
            </select>
          </span>
        </div>
        <div class="actions">
          <button id="auditPrev" class="btn" ${page <= 1 ? "disabled" : ""}>Trước</button>
          <span class="page-current">Trang ${page} / ${totalPages}</span>
          <button id="auditNext" class="btn" ${page >= totalPages ? "disabled" : ""}>Sau</button>
        </div>
      </div>
    `;

    // Bind pagination buttons
    const prevBtn = $("#auditPrev", target);
    if (prevBtn) {
      prevBtn.onclick = () => {
        if (page > 1) {
          page--;
          load();
        }
      };
    }
    const nextBtn = $("#auditNext", target);
    if (nextBtn) {
      nextBtn.onclick = () => {
        if (page < totalPages) {
          page++;
          load();
        }
      };
    }
    const pageSizeSelect = $("#auditPageSize", target);
    if (pageSizeSelect) {
      pageSizeSelect.onchange = (e) => {
        pageSize = parseInt(e.target.value, 10) || 15;
        page = 1;
        load();
      };
    }
  };

  const load = async () => {
    const gen = ++version;
    const box = $("#auditRows", target);
    if (!box) return;
    box.innerHTML = loading();
    try {
      const activeFilters = filters();
      const params = new URLSearchParams({
        page: String(page),
        page_size: String(pageSize),
      });
      for (const [k, v] of Object.entries(activeFilters)) {
        if (v) params.set(k, v);
      }

      const data = await request("/api/admin/audit-events?" + params.toString());
      if (!Array.isArray(data.items) || !Number.isInteger(data.total)) {
        throw Error("Nhật ký trả về không đúng contract phân trang.");
      }

      rows = data.items;
      total = data.total;

      if (!target.isConnected || gen !== version) return;
      renderTable();
    } catch (e) {
      if (target.isConnected && gen === version) {
        box.innerHTML = errorBox(e.message);
        const retryBtn = $("[data-action=retry]", box);
        if (retryBtn) retryBtn.onclick = load;
      }
    }
  };

  // Delegated events on target
  target.addEventListener("click", (e) => {
    const copyBtn = e.target.closest(".btn-copy");
    if (copyBtn) {
      e.stopPropagation();
      const text = copyBtn.getAttribute("data-copy") || "";
      if (text) {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard
            .writeText(text)
            .then(() => {
              copyBtn.classList.add("copied");
              copyBtn.textContent = "Đã chép";
              setTimeout(() => {
                copyBtn.classList.remove("copied");
                copyBtn.textContent = "Sao chép";
              }, 1500);
            })
            .catch(() => {
              toast(`Mã: ${text}`);
            });
        } else {
          toast(`Mã: ${text}`);
        }
      }
      return;
    }

    const row = e.target.closest(".audit-row");
    if (row) {
      const rowId = row.getAttribute("data-row-id");
      if (rowId) {
        if (expandedRowIds.has(rowId)) {
          expandedRowIds.delete(rowId);
        } else {
          expandedRowIds.add(rowId);
        }
        renderTable();
      }
    }
  });

  // Group events checkbox
  const groupToggle = $('input[name="group_events"]', target);
  if (groupToggle) {
    groupToggle.onchange = (e) => {
      groupEnabled = e.target.checked;
      renderTable();
    };
  }

  // Filter input listeners (debounced)
  let timer;
  $$('input[type="search"], select[name="category"], select[name="result"], input[type="date"]', target).forEach(
    (el) => {
      const handler = () => {
        clearTimeout(timer);
        timer = setTimeout(() => {
          page = 1;
          load();
        }, 220);
      };
      el.oninput = handler;
      el.onchange = handler;
    }
  );

  // CSV Export button
  const exportBtn = $("[data-action=audit-export]", target);
  if (exportBtn) {
    exportBtn.onclick = async () => {
      try {
        const activeFilters = filters();
        const params = new URLSearchParams();
        for (const [k, v] of Object.entries(activeFilters)) {
          if (v) params.set(k, v);
        }
        const data = (
          await request("/api/admin/audit-events/export?" + params.toString())
        ).items;

        download(
          "nhat-ky-hoat-dong.csv",
          csv([
            [
              "Thời gian",
              "Người thực hiện",
              "Mã tài khoản",
              "Hoạt động",
              "Mã kỹ thuật",
              "Loại đối tượng",
              "Tên đối tượng",
              "Mã đối tượng",
              "Kết quả",
              "Chi tiết",
            ],
            ...data.map((r) => {
              const { label, outcome, entityLabel } = resolveAuditEvent(r);
              const actorName = getActorDisplayName(r, userMap);
              const objectName = getObjectDisplayName(r);
              return [
                r.timestamp,
                actorName,
                r.actor_id,
                label,
                r.action_type,
                entityLabel,
                objectName,
                r.entity_id,
                outcome.text,
                auditDetails(r),
              ];
            }),
          ])
        );
      } catch (e) {
        toast(e.message, true);
      }
    };
  }

  await load();
  return () => clearTimeout(timer);
}
