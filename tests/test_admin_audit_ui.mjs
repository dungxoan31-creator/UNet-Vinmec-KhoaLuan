import assert from "node:assert/strict";
import test from "node:test";
import {
  AUDIT_EVENT_MAP,
  resolveAuditEvent,
  groupAuditEntries,
  formatActorDisplay,
  formatAuditTime,
  auditDetails,
  getActorDisplayName,
  getObjectDisplayName,
} from "../frontend/app/admin-audit.js";

test("AUDIT_EVENT_MAP defines Vietnamese human labels for key medical system events", () => {
  assert.equal(AUDIT_EVENT_MAP.GOOGLE_LOGIN_SUCCESS.label, "Đăng nhập bằng Google");
  assert.equal(AUDIT_EVENT_MAP.LOGIN_SUCCESS.label, "Đăng nhập hệ thống");
  assert.equal(AUDIT_EVENT_MAP.LOGIN_FAILED.label, "Đăng nhập thất bại");
  assert.equal(AUDIT_EVENT_MAP.CLINICAL_IMAGE_READ.label, "Xem ảnh siêu âm");
  assert.equal(AUDIT_EVENT_MAP.CLINICAL_CASE_READ.label, "Xem hồ sơ ca khám");
  assert.equal(AUDIT_EVENT_MAP.CLINICAL_CASE_SIGNOFF.label, "Ký duyệt kết luận ca khám");
  assert.equal(AUDIT_EVENT_MAP.CLINICAL_CASE_ACCESS_DENIED.label, "Truy cập ca khám bị từ chối");
  assert.equal(AUDIT_EVENT_MAP.UPLOAD_IMAGE.label, "Tải lên ảnh siêu âm");
  assert.equal(AUDIT_EVENT_MAP.BACKUP_CREATED.label, "Tạo bản sao lưu dữ liệu");
  assert.equal(AUDIT_EVENT_MAP.EXPORT_REPORT.label, "Xuất báo cáo kết quả");
});

test("resolveAuditEvent maps raw events to friendly labels and determines outcomes", () => {
  const allowedImage = resolveAuditEvent({
    action_type: "CLINICAL_IMAGE_READ",
    details: { outcome: "ALLOWED" },
  });
  assert.equal(allowedImage.label, "Xem ảnh siêu âm");
  assert.equal(allowedImage.outcome.text, "Thành công");
  assert.equal(allowedImage.outcome.type, "success");
  assert.equal(allowedImage.entityLabel, "Ảnh siêu âm");

  const deniedImage = resolveAuditEvent({
    action_type: "CLINICAL_IMAGE_READ",
    details: { outcome: "DENIED" },
  });
  assert.equal(deniedImage.outcome.text, "Bị từ chối");
  assert.equal(deniedImage.outcome.type, "danger");

  const loginFailed = resolveAuditEvent({
    action_type: "LOGIN_FAILED",
  });
  assert.equal(loginFailed.label, "Đăng nhập thất bại");
  assert.equal(loginFailed.outcome.text, "Thất bại");
  assert.equal(loginFailed.outcome.type, "danger");
});

test("resolveAuditEvent provides safe fallback for unknown events without crashing", () => {
  const unknown = resolveAuditEvent({
    action_type: "CUSTOM_UNKNOWN_HOOK",
    details: {},
  });
  assert.equal(unknown.label, "Custom unknown hook");
  assert.equal(unknown.outcome.text, "Thành công");
  assert.equal(unknown.entityLabel, "Đối tượng");
});

test("formatActorDisplay shows real human name and never raw ugly code", () => {
  // 1. Known doctor account resolved to full name
  const doctor = formatActorDisplay({
    actor_id: "doctor-9e4927460cb04007",
  });
  assert.match(doctor, /BS\. Nguyễn Hữu Dũng/);
  assert.doesNotMatch(doctor, /doctor-9e4927460cb04007<\/strong>/);

  // 2. Admin account resolved to Quản trị viên
  const admin = formatActorDisplay({
    actor_id: "admin",
  });
  assert.match(admin, /Quản trị viên/);
  assert.doesNotMatch(admin, /<strong>admin<\/strong>/);

  // 3. User with backend actor_name provided
  const withRealName = formatActorDisplay({
    actor_name: "BS. Lê Thị Mai",
    actor_id: "dr_mai_unknown",
  });
  assert.match(withRealName, /BS\. Lê Thị Mai/);

  // 4. Dynamic user map resolution
  const customMap = new Map([["user-xyz-123", "BSCKI. Trần Văn An"]]);
  const mapped = formatActorDisplay({ actor_id: "user-xyz-123" }, customMap);
  assert.match(mapped, /BSCKI\. Trần Văn An/);
});

test("groupAuditEntries condenses consecutive repetitive reads in a short window", () => {
  const events = [
    {
      id: 1,
      timestamp: "21/11/2026 15:22:30",
      actor_id: "doctor-1",
      actor_name: "BS. Hoàng",
      action_type: "CLINICAL_IMAGE_READ",
      entity_id: "demo-img-001",
      details: { outcome: "ALLOWED" },
    },
    {
      id: 2,
      timestamp: "21/11/2026 15:22:30",
      actor_id: "doctor-1",
      actor_name: "BS. Hoàng",
      action_type: "CLINICAL_IMAGE_READ",
      entity_id: "demo-img-002",
      details: { outcome: "ALLOWED" },
    },
    {
      id: 3,
      timestamp: "21/11/2026 15:22:29",
      actor_id: "doctor-1",
      actor_name: "BS. Hoàng",
      action_type: "CLINICAL_IMAGE_READ",
      entity_id: "demo-img-003",
      details: { outcome: "ALLOWED" },
    },
  ];

  const grouped = groupAuditEntries(events, true);
  assert.equal(grouped.length, 1);
  assert.equal(grouped[0].isGroup, true);
  assert.equal(grouped[0].count, 3);
  assert.equal(grouped[0].displayLabel, "Xem 3 ảnh siêu âm");
  assert.equal(grouped[0].rawEvents.length, 3);
  assert.equal(grouped[0].rawEvents[0].entity_id, "demo-img-001");
  assert.equal(grouped[0].rawEvents[2].entity_id, "demo-img-003");
});

test("groupAuditEntries NEVER groups different users", () => {
  const events = [
    {
      id: 1,
      timestamp: "21/11/2026 15:22:30",
      actor_id: "doctor-1",
      action_type: "CLINICAL_IMAGE_READ",
      entity_id: "img-01",
      details: { outcome: "ALLOWED" },
    },
    {
      id: 2,
      timestamp: "21/11/2026 15:22:30",
      actor_id: "doctor-2",
      action_type: "CLINICAL_IMAGE_READ",
      entity_id: "img-02",
      details: { outcome: "ALLOWED" },
    },
  ];

  const grouped = groupAuditEntries(events, true);
  assert.equal(grouped.length, 2);
  assert.equal(grouped[0].isGroup, false);
  assert.equal(grouped[1].isGroup, false);
});

test("groupAuditEntries NEVER groups different outcomes or security denied events", () => {
  const events = [
    {
      id: 1,
      timestamp: "21/11/2026 15:22:30",
      actor_id: "doctor-1",
      action_type: "CLINICAL_CASE_ACCESS_DENIED",
      entity_id: "case-01",
      details: { outcome: "DENIED" },
    },
    {
      id: 2,
      timestamp: "21/11/2026 15:22:30",
      actor_id: "doctor-1",
      action_type: "CLINICAL_CASE_ACCESS_DENIED",
      entity_id: "case-02",
      details: { outcome: "DENIED" },
    },
  ];

  const grouped = groupAuditEntries(events, true);
  assert.equal(grouped.length, 2);
  assert.equal(grouped[0].isGroup, false);
  assert.equal(grouped[1].isGroup, false);
});

test("groupAuditEntries does not group events beyond time threshold", () => {
  const events = [
    {
      id: 1,
      timestamp: "21/11/2026 15:22:30",
      actor_id: "doctor-1",
      action_type: "CLINICAL_IMAGE_READ",
      entity_id: "img-01",
      details: { outcome: "ALLOWED" },
    },
    {
      id: 2,
      timestamp: "21/11/2026 15:10:00", // 12 minutes later
      actor_id: "doctor-1",
      action_type: "CLINICAL_IMAGE_READ",
      entity_id: "img-02",
      details: { outcome: "ALLOWED" },
    },
  ];

  const grouped = groupAuditEntries(events, true);
  assert.equal(grouped.length, 2);
  assert.equal(grouped[0].isGroup, false);
  assert.equal(grouped[1].isGroup, false);
});

test("formatAuditTime separates the date from the clock and preserves seconds", () => {
  const formatted = formatAuditTime("21/11/2026 15:22:53");
  assert.match(formatted, /class="audit-time-date">21\/11\/2026<\/span>/);
  assert.match(formatted, /class="audit-time-clock">15:22<span class="audit-time-sec">:53<\/span>/);

  assert.equal(formatAuditTime(null), "—");
});

test("auditDetails formats key value pairs without leaking undefined", () => {
  const details = auditDetails({
    details: { outcome: "ALLOWED", review_revision: 3 },
  });
  assert.equal(details, "outcome: ALLOWED · review_revision: 3");

  assert.equal(auditDetails({ details: null }), "");
});

test("getActorDisplayName resolves full human names and service actor names correctly", () => {
  // Known doctors
  assert.equal(getActorDisplayName({ actor_id: "doctor-9e4927460cb04007" }), "BS. Nguyễn Hữu Dũng");
  assert.equal(getActorDisplayName({ actor_id: "af54b161-dc4c-4ade-837d-553311ed0f8d" }), "BS. Nguyễn Hữu Dũng");
  assert.equal(getActorDisplayName({ actor_id: "doctor-van-tran" }), "BSCKII. Trần Thị Thanh Vân");
  assert.equal(getActorDisplayName({ actor_id: "doctor-yen-le" }), "ThS.BS. Lê Hoàng Yến");

  // Admin and AI
  assert.equal(getActorDisplayName({ actor_id: "admin" }), "Quản trị viên");
  assert.equal(getActorDisplayName({ actor_id: "ai-inference-engine" }), "Hệ thống AI (Suy luận U-Net++)");
  assert.equal(getActorDisplayName({ actor_id: "system_ai_engine" }), "Hệ thống AI (Tự động)");

  // Prioritizes actor_name from backend when available
  assert.equal(
    getActorDisplayName({ actor_id: "custom_user", actor_name: "BSCKI. Vũ Đình Toàn" }),
    "BSCKI. Vũ Đình Toàn"
  );
});

test("getObjectDisplayName resolves friendly medical object names", () => {
  // Backend pre-resolved object_name
  assert.equal(
    getObjectDisplayName({ object_name: "Ảnh buồng trứng Trái (vinmec_us_001.jpg)" }),
    "Ảnh buồng trứng Trái (vinmec_us_001.jpg)"
  );

  // Fallback for image entity
  assert.equal(
    getObjectDisplayName({ entity_name: "image", entity_id: "demo-img-0001-L", details: { laterality: "L" } }),
    "Ảnh buồng trứng Trái (demo-img-0001-L)"
  );
  assert.equal(
    getObjectDisplayName({ entity_name: "image", entity_id: "demo-img-0001-R", details: { laterality: "R" } }),
    "Ảnh buồng trứng Phải (demo-img-0001-R)"
  );

  // Fallback for study / case entity
  assert.equal(
    getObjectDisplayName({ entity_name: "study", entity_id: "demo-study-001" }),
    "Ca khám demo-study-001"
  );

  // Fallback for doctor reviews
  assert.equal(
    getObjectDisplayName({ entity_name: "doctor_reviews", entity_id: "syn-rev-0489-L" }),
    "Đánh giá buồng trứng Trái"
  );
  assert.equal(
    getObjectDisplayName({ entity_name: "doctor_reviews", entity_id: "syn-rev-0489-R" }),
    "Đánh giá buồng trứng Phải"
  );
});
