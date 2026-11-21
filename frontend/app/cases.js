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
  csv,
  download,
  field,
} from "./ui.js";
import { nhanBanGhiBenhNhan, researchIdentifierLabel } from "./patient-labels.js";

export const hasCaseWriteAccess = (study) =>
  hasRole("DOCTOR") && (study.assignee_id === state.user?.id || hasRole("ADMIN"));

export const isReportFinal = (study) =>
  ["SIGNED_PRELIM", "APPROVED", "LOCKED"].includes(study.report_status);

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
  if (study.exam_status === "WAITING" && canWrite && isAssignee && !finalReport)
    return button("Bắt đầu khám", "exam-start", "small primary");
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
          '<label class="field">Lý do<textarea name="reason" required maxlength="500"></textarea></label>' +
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

export async function layDanhSachCaBenh(params = {}, options = {}) {
  if (state.capabilities?.case_workflow === false) {
    const raw = await request("/api/cases", options);
    const list = Array.isArray(raw) ? raw : (raw?.items || []);
    return list.map((c) => ({
      ...c,
      study_id: c.study_id || c.id,

      owner_id: c.owner_id || null,
      images: Array.isArray(c.images)
        ? c.images.map((anh) => ({ ...anh, laterality: anh.laterality || null }))
        : [],
    }));
  }
  const page = await getCasesPage(params, options);
  return page.items;
}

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
export function bangCaBenh(rows, { select = false, action } = {}) {
  if (!rows.length)
    return empty("Không có ca phù hợp", hasRole("DOCTOR") && !hasRole("ADMIN")
      ? "Hiện tại bạn chưa được phân công ca bệnh nào. Vui lòng liên hệ Trưởng khoa/Quản trị viên điều phối hoặc tạo ca mới."
      : "Thử thay đổi bộ lọc hoặc tạo ca mới.");
  return `<div class="table-wrap"><table><thead><tr>${select ? '<th><input id="selectAll" type="checkbox" aria-label="Chọn tất cả ca trên trang"></th>' : ""}<th>Mã Visit</th><th>Hai bên</th><th>Trạng thái</th><th>Ngày khám</th><th></th></tr></thead><tbody>${rows.map((c) => `<tr data-exam-row="${esc(c.study_id)}">${select ? `<td><input type="checkbox" class="case-select" value="${esc(c.study_id)}" aria-label="Chọn ${esc(c.visit_no || "Chưa cấp")}"></td>` : ""}<td><a href="#case/${encodeURIComponent(c.study_id)}"><strong>${esc(c.visit_no || "Chưa cấp")}</strong></a><small>${esc(nhanBanGhiBenhNhan(c))}</small></td><td><span class="badge">T ${c.images?.some((i) => i.laterality === "L") ? "✓" : "—"}</span> <span class="badge">P ${c.images?.some((i) => i.laterality === "R") ? "✓" : "—"}</span></td><td>${badge(action === "approval" ? c.report_status : c.exam_status)}</td><td>${esc(c.study_date)}</td><td>${action === "approval" ? `<a class="btn small" href="#viewer/${encodeURIComponent(c.study_id)}">Mở ca</a>` : `<div class="actions">${caseActions(c)}</div>`}</td></tr>`).join("")}</tbody></table></div>`;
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
      '<a class="btn primary" href="#intake">Tiếp nhận</a>',
    ) + `<div id="dashData">${loading()}</div>`;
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
    $("#dashData").innerHTML = `<div class="metrics">${[
      [
        "Ca hôm nay",
        counts.today,
        "Theo ngày khám",
      ],
      ["Đang chờ khám", (counts.waiting || 0) + (counts.in_progress || 0), ""],
      ["Đã khám", counts.completed, ""],
    ]
      .map(
        (m) =>
          `<div class="metric"><span>${m[0]}</span><strong>${m[1]}</strong><small>${m[2]}</small></div>`,
      )
      .join(
        "",
      )}</div><div class="two-col"><section class="panel"><div class="panel-head"><h2>Tiếp tục công việc</h2><a href="#cases">Xem tất cả</a></div>${bangCaBenh(items.slice(0, 5))}</section><section class="panel"><div class="panel-head"><h2>Quy trình rà soát</h2></div><div class="panel-body"><ol class="timeline"><li><strong>Hai ảnh, hai bên</strong><small>Kiểm tra rõ nhãn Trái / Phải.</small></li><li><strong>Quan sát trước khi xác nhận</strong><small>Đối chiếu đường biên với ảnh gốc.</small></li><li><strong>Kiểm tra hiệu chuẩn</strong><small>Thiếu spacing chỉ hiển thị pixel.</small></li><li><strong>Lưu kết quả đánh giá</strong><small>Lưu vết thao tác và xác nhận của bác sĩ.</small></li></ol></div></section></div>`;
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
        `<div class="actions">${c.images.length ? `<a class="btn" href="#report/${encodeURIComponent(c.study_id)}">Phiếu kết quả</a>` : ""}${caseActions(c)}</div>`,
      ) +
      `<div class="two-col"><section class="panel"><div class="panel-head"><h2>Thông tin khám</h2>${badge(c.exam_status)}</div><div class="panel-body"><div class="grid-2"><div><p class="muted">Hồ sơ tại cơ sở</p><h2>${esc(c.patient_name || "Không gắn hồ sơ")}</h2></div><div><p class="muted">Mã nghiên cứu (giả danh)</p><h2>${esc(c.patient_id || "Chưa cấp")}</h2></div><div><p class="muted">Ngày khám</p><h2>${esc(c.study_date)}</h2></div><div><p class="muted">Tuổi đã ghi nhận</p><h2>${esc(c.patient_age || "Chưa ghi nhận")}</h2></div><div><p class="muted">Tình trạng mãn kinh</p><h2>${esc({ PRE: "Tiền mãn kinh", POST: "Sau mãn kinh" }[c.menopausal_status] || "Chưa rõ")}</h2></div></div><p>${esc(c.clinical_indication || "Chưa ghi nhận lý do")}</p><p>Phiên bản ${c.review_revision ?? 0}</p>${c.reason ? `<div class="banner warning">${esc(c.reason)}</div>` : ""}</div></section><section class="panel"><div class="panel-head"><h2>Dòng thời gian</h2></div><div class="panel-body"><ol class="timeline">${timeline || "<li>Chưa có mốc thời gian.</li>"}</ol></div></section></div><section class="panel" style="margin-top:24px"><div class="panel-head"><h2>Lịch sử phiên bản rà soát</h2></div><div class="panel-body">${versions || empty("Chưa lưu phiên bản rà soát")}</div></section>`;
    bindExamActions(root, c, (action) => {
      if (!root.isConnected) return;
      if (action === "start" || action === "reopen") location.hash = `#viewer/${encodeURIComponent(c.study_id)}`;
      else void renderCaseDetail(root, id);
    });
  } catch (e) {
    root.innerHTML = errorBox(e.message);
    $("[data-action=retry]").onclick = () => renderCaseDetail(root, id);
  }
}

export const chiSoBangDieuKhienQuanTri = adminDashboardMetricsMarkup;
export const hienThiBangDieuKhien = renderDashboard;
export const hienThiChiTietCaBenh = renderCaseDetail;
