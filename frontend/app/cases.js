import { state, activeContext, restoreDraft, hasRole } from "./state.js";
import { request } from "./api.js";

import { decode } from "./coordinates.js";
import {
  $,
  $$,
  esc,
  button,
  badge,
  pageHead,
  empty,
  loading,
  modal,
  errorBox,
  toast,
  xacNhanHanhDong,
  csv,
  download,
  field,
} from "./ui.js";
import { nhanBanGhiBenhNhan, researchIdentifierLabel } from "./patient-labels.js";

export const hasCaseWriteAccess = (study) =>
  hasRole("DOCTOR") && (study.assignee_id === state.user?.id || hasRole("ADMIN"));

export const isReportFinal = (study) =>
  ["SIGNED_PRELIM", "APPROVED", "LOCKED"].includes(study.report_status);

export function hasCompletedImageReviews(study) {
  return Array.isArray(study?.images) && study.images.length > 0 && study.images.every((image) => {
    const review = image?.review;
    return Boolean(
      review?.review_id &&
      review.doctor_id &&
      review.doctor_id !== "UNVERIFIED_REVIEWER" &&
      (review.review_status || review.hitl_feedback?.review_status) !== "DRAFT" &&
      (review.disposition !== "EXCLUDED" || Boolean(review.exclusion_reason?.trim())),
    );
  });
}

export function canApproveReport(study) {
  return Boolean(
    study &&
    hasCaseWriteAccess(study) &&
    ["REVIEWED", "SIGNED_PRELIM"].includes(study.report_status) &&
    hasCompletedImageReviews(study),
  );
}

export function canLockReport(study) {
  return Boolean(
    study &&
    hasCaseWriteAccess(study) &&
    study.exam_status === "COMPLETED" &&
    ["REVIEWED", "SIGNED_PRELIM", "APPROVED"].includes(study.report_status) &&
    hasCompletedImageReviews(study),
  );
}

export function defaultSignOffSummary(study) {
  const images = Array.isArray(study?.images) ? study.images : [];
  const notes = [];
  let oradsCategory = "";
  for (const image of images) {
    const review = image?.review;
    if (!review || review.disposition === "EXCLUDED") continue;
    const sideLabel = image.laterality === "L" ? "Buồng trứng trái" : image.laterality === "R" ? "Buồng trứng phải" : "";
    const text = String(review.clinical_notes || image.notes || "").trim();
    if (text) notes.push(sideLabel && !text.toLowerCase().startsWith(sideLabel.toLowerCase()) ? `${sideLabel}: ${text}` : text);
    const orads = String(review.orads || review.orads_score || image.orads || "").trim();
    if (orads && !oradsCategory) oradsCategory = orads;
  }
  return {
    conclusion: notes.join(" "),
    oradsCategory,
  };
}

export async function submitCaseSignOff(study, { conclusion, recommendations = "", oradsCategory = "" } = {}) {
  const cleanConclusion = String(conclusion || "").trim();
  if (!cleanConclusion) throw new Error("Cần nhập kết luận chuyên môn trước khi phê duyệt.");
  const cleanRecommendations = String(recommendations || "").trim();
  const cleanOrads = String(oradsCategory || "").trim();
  return request(`/api/cases/${encodeURIComponent(study.study_id)}/sign-off`, {
    method: "POST",
    body: {
      expected_revision: study.review_revision,
      conclusion: cleanConclusion,
      ...(cleanRecommendations ? { recommendations: cleanRecommendations } : {}),
      ...(cleanOrads ? { orads_category: cleanOrads } : {}),
      final_status: "APPROVED",
    },
  });
}

export async function submitCaseLock(study) {
  return request(`/api/cases/${encodeURIComponent(study.study_id)}/lock`, {
    method: "POST",
  });
}

export function openSignOffModal(study, { defaultConclusion, defaultOrads, onSuccess } = {}) {
  const defaults = defaultSignOffSummary(study);
  const initialConclusion = (defaultConclusion ?? defaults.conclusion) || "";
  const initialOrads = (defaultOrads ?? defaults.oradsCategory) || "";
  modal(
    "Phê duyệt phiếu kết quả",
    `<p class="muted small">Xác nhận ký duyệt phiên bản rà soát <strong>${esc(study.review_revision ?? 0)}</strong>. Sau khi phê duyệt, phiếu chuyển sang trạng thái <strong>Đã duyệt (APPROVED)</strong>.</p>` +
    `<label class="field"><span>Kết luận chuyên môn <span class="required-mark" aria-hidden="true">*</span></span><textarea name="conclusion" rows="3" maxlength="2000" required>${esc(initialConclusion)}</textarea></label>` +
    `<label class="field"><span>Đề nghị theo dõi / xử trí</span><textarea name="recommendations" rows="2" maxlength="1000" placeholder="Ví dụ: Theo dõi định kỳ hoặc khám chuyên khoa theo chỉ định..."></textarea></label>` +
    `<p class="form-error" role="alert" hidden></p>` +
    `<div class="actions"><button class="btn" value="cancel">Hủy</button><button class="btn primary" type="submit">Xác nhận phê duyệt</button></div>`,
    async (event, dialog) => {
      const errNode = dialog.querySelector("[role=alert]");
      const submitBtn = event.submitter;
      const formData = new FormData(event.target);
      submitBtn.disabled = true;
      errNode.hidden = true;
      try {
        const result = await submitCaseSignOff(study, {
          conclusion: formData.get("conclusion"),
          recommendations: formData.get("recommendations"),
          oradsCategory: initialOrads,
        });
        if (dialog.open) dialog.close("approved");
        toast("Đã phê duyệt phiếu kết quả.");
        onSuccess?.(result);
      } catch (error) {
        errNode.textContent = error.message;
        errNode.hidden = false;
      } finally {
        submitBtn.disabled = false;
      }
    },
  );
}

export async function openLockCaseModal(study, { onSuccess } = {}) {
  const confirmed = await xacNhanHanhDong(
    "Khóa hồ sơ lâm sàng",
    "Sau khi khóa (LOCKED), toàn bộ hình ảnh, đường viền và rà soát của ca khám sẽ chuyển sang chế độ chỉ đọc vĩnh viễn và không thể chỉnh sửa hay ký duyệt lại. Bạn có chắc chắn muốn khóa hồ sơ?",
  );
  if (!confirmed) return;
  const result = await submitCaseLock(study);
  toast("Ca khám đã được khóa hồ sơ lâm sàng.");
  onSuccess?.(result);
}

export function reportGovernanceActions(study) {
  return [
    canApproveReport(study) ? button("Phê duyệt phiếu", "approve-report", "secondary") : "",
    canLockReport(study) ? button("Khóa hồ sơ", "lock-case", "secondary") : "",
  ].filter(Boolean).join("");
}

export function bindReportGovernanceActions(container, study, onSuccess, { defaultConclusion, defaultOrads } = {}) {
  const approveBtn = container.querySelector("[data-action=approve-report]");
  if (approveBtn) {
    approveBtn.onclick = () => openSignOffModal(study, {
      defaultConclusion,
      defaultOrads,
      onSuccess: (result) => onSuccess?.("approve", result),
    });
  }
  const lockBtn = container.querySelector("[data-action=lock-case]");
  if (lockBtn) {
    lockBtn.onclick = () => {
      lockBtn.disabled = true;
      void openLockCaseModal(study, {
        onSuccess: (result) => onSuccess?.("lock", result),
      }).catch((error) => toast(error.message, true))
        .finally(() => { if (lockBtn.isConnected) lockBtn.disabled = false; });
    };
  }
}

export async function changeExamStatus(study, action, { reason, headers } = {}) {
  const result = await request(`/api/cases/${encodeURIComponent(study.study_id)}/exam-status`, {
    method: "POST",
    headers,
    body: { action, expected_revision: study.review_revision, ...(reason ? { reason } : {}) },
  });
  Object.assign(study, result);
  return result;
}

export function caseActions(study, { inViewer = false } = {}) {
  const id = encodeURIComponent(study.study_id);
  const canWrite = hasCaseWriteAccess(study);
  const isAssignee = study.assignee_id === state.user?.id;
  const finalReport = isReportFinal(study);
  if (study.exam_status === "WAITING" && canWrite && isAssignee && !finalReport) {
    if (!inViewer && Array.isArray(study.images) && !study.images.length)
      return `<a class="btn small primary" href="#viewer/${id}">Mở ca khám</a>`;
    return button("Mở ca khám", "exam-start", "small primary");
  }
  if (study.exam_status === "IN_PROGRESS") {
    const open = inViewer ? "" : `<a class="btn small" href="#viewer/${id}">${canWrite && isAssignee && !finalReport ? "Tiếp tục khám" : "Xem ca"}</a>`;
    return open + (inViewer && canWrite && study.report_status === "REVIEWED" ? button("Hoàn tất khám", "exam-complete", "small") : "");
  }
  if (study.exam_status === "COMPLETED") {
    const view = inViewer ? "" : `<a class="btn small" href="#viewer/${id}">Xem kết quả</a>`;
    return view + (canWrite && hasRole("ADMIN") && !finalReport ? button("Mở lại ca khám", "exam-reopen", "small") : "");
  }
  return inViewer ? "" : `<a class="btn small" href="#case/${id}">Xem hồ sơ</a>`;
}

export function bindExamActions(container, study, onChange, { headers, beforeComplete } = {}) {
  for (const action of ["start", "complete", "reopen"]) {
    const trigger = container.querySelector(`[data-action=exam-${action}]`);
    if (!trigger) continue;
    const submit = async (reason) => {
      trigger.disabled = true;
      try {
        await changeExamStatus(study, action, { reason, headers });
      } finally {
        trigger.disabled = false;
      }
    };
    trigger.onclick = () => {
      if (action === "reopen") {
        modal("Mở lại ca khám",
          '<label class="field"><span>Lý do <span class="required-mark" aria-hidden="true">*</span></span><textarea name="reason" required maxlength="500"></textarea></label>' +
          '<p class="form-error" role="alert" hidden></p><div class="actions"><button class="btn" value="cancel">Hủy</button><button class="btn primary" type="submit">Mở lại ca khám</button></div>',
          async (event, dialog) => {
            const errorBox = dialog.querySelector("[role=alert]");
            const submitButton = event.submitter;
            submitButton.disabled = true;
            try {
              await submit(new FormData(event.target).get("reason").trim());
              if (dialog.open) dialog.close();
              onChange(action);
            } catch (error) {
              errorBox.textContent = error.message;
              errorBox.hidden = false;
            } finally {
              submitButton.disabled = false;
            }
          });
        return;
      }
      if (action === "complete" && beforeComplete && !beforeComplete()) return;
      void submit().then(() => onChange(action)).catch(error => toast(error.message, true));
    };
  }
}

function chuanHoaCaBenh(c) {
  return {
    ...c,
    study_id: c.study_id || c.id,

    images: Array.isArray(c.images)
      ? c.images.map((anh) => ({
          ...anh,
          image_id: anh.image_id || anh.id,
        }))
      : c.image_id
        ? [{ id: c.image_id, image_id: c.image_id, laterality: null }]
        : [],
  };
}

export async function layTrangCaBenh(
  params = {},
  { signal, limit = 10, offset = 0, sort = "priority", direction = "desc" } = {},
) {
  const raw = await request("/api/workspace/cases/search", {
    method: "POST",
    body: {
      search: params.search || params.q || null,
      patient_id: params.patient_id || null,
      ...(params.patient_directory_id ? { patient_directory_id: params.patient_directory_id } : {}),
      ...(params.status === "OPEN"
        ? { exam_statuses: ["WAITING", "IN_PROGRESS"], exam_status: null }
        : {
            exam_status: params.status && params.status !== "ALL" ? params.status : null,
            ...(params.exam_statuses ? { exam_statuses: params.exam_statuses } : {}),
          }),
      statuses: params.statuses || null,
      ...(params.report_status ? { report_status: params.report_status } : {}),
      ...(params.intake_unfinished ? { intake_unfinished: true } : {}),
      date: params.date || null,
      limit,
      offset,
      sort,
      direction,
    },
    signal,
  });
  if (
    !Array.isArray(raw?.items) ||
    !Number.isInteger(raw.total) ||
    raw.total < 0 ||
    raw.items.length > limit
  )
    throw Error("Danh sách ca trả về không đúng hợp đồng phân trang.");
  return { items: raw.items.map(chuanHoaCaBenh), total: raw.total };
}

export const getCasesPage = layTrangCaBenh;

export async function layCaBenh(id) {
  const c = await request("/api/cases/" + encodeURIComponent(id));
  for (const anh of c.images) {
    anh.mask = decode(
      anh.review?.verified_mask_rle ||
        anh.prediction?.rle_mask || {
          shape: [512, 512],
          first_val: 0,
          counts: [262144],
        },
    );
    anh.aiMask = decode(
      anh.prediction?.rle_mask || {
        shape: [512, 512],
        first_val: 0,
        counts: [262144],
      },
    );
    anh.notes = anh.review?.clinical_notes ?? "";
    anh.morphology = anh.review?.lesion_type ?? "";
    anh.morphologyDesc = anh.review?.morphology_description || anh.review?.hitl_feedback?.morphologyDesc || "";
    anh.orads = anh.review?.orads || anh.review?.orads_score || anh.review?.hitl_feedback?.orads || "";
    anh.manualReview = anh.review?.result_source === "MANUAL" || !anh.prediction?.prediction_id;
    anh.disposition = anh.review?.disposition || "INCLUDED";
    anh.exclusionReason = anh.review?.exclusion_reason || "";
    anh.manualCalipers = anh.review?.hitl_feedback?.manual_calipers || [];
    anh.manualFollicles = anh.review?.hitl_feedback?.follicle_review?.marks ?? null;
    anh.confirmFollicles = anh.review?.hitl_feedback?.follicle_review?.confirmed === true;
    anh.history = [];
    anh.redo = [];
  }
  return c;
}
let yeuCauCaBenh = 0;
export async function moCaBenh(id) {
  const identity = state.user?.id;
  const requestId = ++yeuCauCaBenh;
  const c = await layCaBenh(id);
  if (requestId !== yeuCauCaBenh || identity !== state.user?.id)
    throw new DOMException("Đã chuyển ca hoặc phiên", "AbortError");
  state.case = c;
  state.dirty = restoreDraft(c);
  let side = "L";
  try {
    const key = "ova.side." + (identity || "") + "." + (c.study_id || id);
    const saved = sessionStorage.getItem(key);
    if (saved === "L" || saved === "R") side = saved;
  } catch {}
  state.side = side;
  return c;
}
function bangCaBenh(rows) {
  if (!rows.length)
    return empty("Không có ca phù hợp", hasRole("DOCTOR") && !hasRole("ADMIN")
      ? "Hiện tại bạn chưa được phân công ca bệnh nào. Vui lòng liên hệ Trưởng khoa/Quản trị viên điều phối hoặc tạo ca mới."
      : "Thử thay đổi bộ lọc hoặc tạo ca mới.");
  return `<div class="table-wrap"><table><thead><tr><th>Mã ca khám</th><th>Hai bên</th><th>Trạng thái</th><th>Ngày khám</th><th></th></tr></thead><tbody>${rows.map((c) => `<tr data-exam-row="${esc(c.study_id)}"><td><a href="#case/${encodeURIComponent(c.study_id)}"><strong>${esc(c.visit_no || "Chưa cấp")}</strong></a><small>${esc(nhanBanGhiBenhNhan(c))}</small></td><td><span class="badge">T ${c.images?.some((i) => i.laterality === "L") ? "✓" : "—"}</span> <span class="badge">P ${c.images?.some((i) => i.laterality === "R") ? "✓" : "—"}</span></td><td>${badge(c.exam_status || c.status)}</td><td>${esc(c.study_date)}</td><td><div class="actions">${caseActions(c)}</div></td></tr>`).join("")}</tbody></table></div>`;
}
export async function hienThiDanhSachCaBenh(root) {
  return (await import("./worklist.js")).renderWorklist(root);
}

export function adminDashboardMetricsMarkup(summary, health, errors = {}) {
  const metric = (nhan, value, unit = "") =>
    `<div class="metric"><span>${nhan}</span><strong>${typeof value === "number" && Number.isFinite(value) ? `${value}${unit}` : "Chưa có số liệu"}</strong></div>`;
  const statusLabel = health?.status === "healthy"
    ? "Hoạt động"
    : health?.status === "degraded"
      ? "Suy giảm"
      : "Chưa rõ trạng thái";
  const summaryMetrics = summary
    ? `${metric("Tổng ca khám", summary.total_cases)}${metric("Đang chờ khám", summary.waiting_cases)}${metric("Đang khám", summary.in_progress_cases)}${metric("Đã khám", summary.completed_cases)}${metric("Đồng thuận AI", summary.overall_consensus_rate_pct, "%")}${metric("Điểm IQA trung bình", summary.avg_iqa_score)}${metric("Ảnh đạt ngưỡng IQA", summary.iqa_pass_rate_pct, "%")}`
    : `<div class="metric dashboard-metric-error" role="alert"><span>Thống kê quản trị</span><strong>Không tải được</strong><small>${esc(errors.summary || "Máy chủ chưa trả số liệu.")}</small><button class="btn small" type="button" data-action="retry-summary">Thử lại</button></div>`;
  const healthMetric = health
    ? `<div class="metric"><span>Tình trạng kỹ thuật máy chủ</span><strong>${statusLabel}</strong><small>Trạng thái kỹ thuật không xác nhận mức sẵn sàng lâm sàng.</small></div>` +
      // HTTP "healthy" only covers the database; AI readiness is reported separately and unknown means not ready.
      `<div class="metric"><span>AI phân đoạn</span><strong>${health.model_ready === true ? "Sẵn sàng" : "Chưa sẵn sàng"}</strong>${health.model_ready === true ? "" : `<small>${esc(health.model_unavailability_reason || "Máy chủ không xác nhận mô hình đã nạp.")}</small>`}</div>`
    : `<div class="metric dashboard-metric-error" role="alert"><span>Tình trạng kỹ thuật máy chủ</span><strong>Không tải được</strong><small>${esc(errors.health || "Chưa nhận được trạng thái máy chủ.")}</small><button class="btn small" type="button" data-action="retry-health">Thử lại</button></div>`;
  return `<div class="metrics">${summaryMetrics}${healthMetric}</div>`;
}

export async function renderDashboard(root) {
  const context = activeContext();
  if (context === "admin") {
    location.hash = "#admin";
    return;
  }
  root.innerHTML =
    pageHead(
      "Tổng quan",
      "",
      state.capabilities.synthetic_demo_mode
        ? '<a class="btn primary" href="#intake">Tiếp nhận</a>'
        : button("Bắt đầu khám", "start-exam", "primary"),
    ) + `<div id="dashData">${loading()}</div>`;
  const start = $("[data-action=start-exam]", root);
  let closeIntake;
  if (start) start.onclick = async () => {
    const identity = state.user?.id;
    const active = () => start.isConnected && state.user?.id === identity;
    const { openExamIntakeWindow } = await import("./intake.js");
    if (active() && !document.querySelector("dialog[open]")) closeIntake = openExamIntakeWindow({ active });
  };
  try {
    const localToday = (() => {
      const d = new Date();
      return [
        d.getFullYear(),
        String(d.getMonth() + 1).padStart(2, "0"),
        String(d.getDate()).padStart(2, "0"),
      ].join("-");
    })();
    const summary = await request(
      "/api/workspace/dashboard/summary?" +
        new URLSearchParams({ date: localToday, queue: "doctor" }),
    );
    const { counts, items } = summary;
    const current = items.find(study => study.assignee_id === state.user?.id &&
      study.exam_status === "IN_PROGRESS" && !isReportFinal(study));
    const resume = current ? `<section class="banner info actions" aria-label="Ca đang khám">
      <div><strong>Ca đang khám</strong><div>${esc(current.patient_name || nhanBanGhiBenhNhan(current))} · ${esc(current.visit_no || "Chưa cấp")}</div></div>
      <a class="btn primary" href="#viewer/${encodeURIComponent(current.study_id)}">Tiếp tục khám ngay</a>
    </section>` : "";
    $("#dashData").innerHTML = `${resume}<div class="metrics">${[
      [
        "Ca hôm nay",
        counts.today,
        "Theo ngày khám",
      ],
      ["Đang chờ khám", counts.waiting || 0, ""],
      ["Đang khám", counts.in_progress || 0, ""],
      ["Khám xong", counts.completed, ""],
    ]
      .map(
        (m) =>
          `<div class="metric"><span>${m[0]}</span><strong>${m[1]}</strong><small>${m[2]}</small></div>`,
      )
      .join(
        "",
      )}</div><section class="panel"><div class="panel-head"><h2>Tiếp tục công việc</h2><a href="#cases">Xem tất cả</a></div>${bangCaBenh(items.slice(0, 5))}</section>`;
    const byId = new Map(items.map(study => [study.study_id, study]));
    $$("[data-exam-row]", root).forEach(row => {
      const study = byId.get(row.dataset.examRow);
      bindExamActions(row, study, (action) => {
        if (!row.isConnected) return;
        if (action === "start" || action === "reopen") location.hash = `#viewer/${encodeURIComponent(study.study_id)}`;
        else void renderDashboard(root);
      });
    });
  } catch (e) {
    $("#dashData").innerHTML = errorBox(e.message);
    $("[data-action=retry]").onclick = () => renderDashboard(root);
  }
  return () => closeIntake?.();
}
const caseHistoryLabels = {
  CASE_CREATED: "Tiếp nhận ca",
  VISIT_CREATED: "Tiếp nhận ca",
  VISIT_PATIENT_LINKED: "Liên kết hồ sơ bệnh nhân",
  CASE_REASSIGNED: "Cập nhật phân công",
  INTAKE_SIDES_UPDATED: "Cập nhật bên siêu âm",
  REVIEW_SAVED: "Lưu rà soát",
  CLINICAL_CASE_SIGNOFF: "Ký duyệt",
  SIGNED_PRELIM: "Ký sơ bộ",
  APPROVED: "Phê duyệt",
  CASE_LOCKED: "Khóa hồ sơ",
  EXAM_STARTED: "Bắt đầu khám",
  EXAM_WORKSPACE_OPENED: "Mở bàn làm việc",
  EXAM_COMPLETED: "Hoàn tất khám",
  EXAM_REOPENED: "Mở lại ca khám",
};

const formatCaseHistoryTime = (value) => new Date(value).toLocaleString("vi-VN");

export async function renderCaseDetail(root, id) {
  root.innerHTML = loading();
  try {
    const c = await moCaBenh(id);
    const patientSummary = c.patient_name
      ? `Hồ sơ tại cơ sở: ${c.patient_name} · ${researchIdentifierLabel(c.patient_id)}`
      : researchIdentifierLabel(c.patient_id);
    const timeline = (c.timeline || []).map((entry) => {
      const metadata = [entry.actor, formatCaseHistoryTime(entry.at), entry.reason].filter(Boolean).join(" · ");
      return `<li><strong>${esc(caseHistoryLabels[entry.action] || entry.action)}</strong><small>${esc(metadata)}</small></li>`;
    }).join("");
    const versions = (c.versions || []).map((entry) =>
      `<p>Phiên bản ${esc(entry.version)} · ${esc(formatCaseHistoryTime(entry.at))} · ${esc(entry.image_count)} ảnh</p>`,
    ).join("");
    root.innerHTML =
      `<div class="breadcrumb"><a href="#cases">Danh sách ca</a> / ${esc(c.visit_no || "Chưa cấp")}</div>` +
      pageHead(
        c.visit_no || "Chưa cấp",
        patientSummary,
        `<div class="actions">${c.images.length ? `<a class="btn" href="#report/${encodeURIComponent(c.study_id)}">Phiếu kết quả</a>` : ""}${reportGovernanceActions(c)}${caseActions(c)}</div>`,
      ) +
      `<div class="two-col"><section class="panel"><div class="panel-head"><h2>Thông tin khám</h2><div class="actions">${badge(c.exam_status)}${badge(c.report_status)}</div></div><div class="panel-body"><div class="grid-2"><div><p class="muted">Hồ sơ tại cơ sở</p><h2>${esc(c.patient_name || "Không gắn hồ sơ")}</h2></div><div><p class="muted">Mã nghiên cứu (giả danh)</p><h2>${esc(c.patient_id || "Chưa cấp")}</h2></div><div><p class="muted">Ngày khám</p><h2>${esc(c.study_date)}</h2></div><div><p class="muted">Tuổi đã ghi nhận</p><h2>${esc(c.patient_age || "Chưa ghi nhận")}</h2></div><div><p class="muted">Tình trạng mãn kinh</p><h2>${esc({ PRE: "Tiền mãn kinh", POST: "Sau mãn kinh" }[c.menopausal_status] || "Chưa rõ")}</h2></div></div><p>${esc(c.clinical_indication || "Chưa ghi nhận lý do")}</p><p>Phiên bản ${c.review_revision ?? 0}</p>${c.reason ? `<div class="banner warning">${esc(c.reason)}</div>` : ""}</div></section><section class="panel"><div class="panel-head"><h2>Dòng thời gian</h2></div><div class="panel-body"><ol class="timeline">${timeline || "<li>Chưa có mốc thời gian.</li>"}</ol></div></section></div><section class="panel" style="margin-top:24px"><div class="panel-head"><h2>Lịch sử phiên bản rà soát</h2></div><div class="panel-body">${versions || empty("Chưa lưu phiên bản rà soát")}</div></section>`;
    bindExamActions(root, c, (action) => {
      if (!root.isConnected) return;
      if (action === "start" || action === "reopen") location.hash = `#viewer/${encodeURIComponent(c.study_id)}`;
      else void renderCaseDetail(root, id);
    });
    bindReportGovernanceActions(root, c, () => {
      if (root.isConnected) void renderCaseDetail(root, id);
    });
  } catch (e) {
    root.innerHTML = errorBox(e.message);
    $("[data-action=retry]").onclick = () => renderCaseDetail(root, id);
  }
}

export const hienThiBangDieuKhien = renderDashboard;
export const hienThiChiTietCaBenh = renderCaseDetail;
