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
  errorBox,
  toast,
  csv,
  download,
  field,
} from "./ui.js";
import { danhSachNhanTrangThai } from "./i18n.js";
import { nhanBanGhiBenhNhan, researchIdentifierLabel } from "./patient-labels.js";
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
  { signal, limit = 10, offset = 0, sort = "created_at", direction = "desc" } = {},
) {
  const raw = await request("/api/workspace/cases/search", {
    method: "POST",
    body: {
      search: params.search || params.q || null,
      patient_id: params.patient_id || null,
      ...(params.patient_directory_id ? { patient_directory_id: params.patient_directory_id } : {}),
      status: params.status && params.status !== "ALL" ? params.status : null,
      statuses: params.statuses || null,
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
  const c = await request(
    (state.capabilities.case_workflow === true
      ? "/api/workspace/cases/"
      : "/api/cases/") + encodeURIComponent(id),
  );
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
  state.side = "L";
  return c;
}
export function bangCaBenh(rows, { select = false } = {}) {
  if (!rows.length)
    return empty("Không có ca phù hợp", hasRole("DOCTOR") && !hasRole("ADMIN")
      ? "Hiện tại bạn chưa được phân công ca bệnh nào. Vui lòng liên hệ Trưởng khoa/Quản trị viên điều phối hoặc tạo ca mới."
      : "Thử thay đổi bộ lọc hoặc tạo ca mới.");
  return `<div class="table-wrap"><table><thead><tr>${select ? '<th><input id="selectAll" type="checkbox" aria-label="Chọn tất cả ca trên trang"></th>' : ""}<th>Mã Visit</th><th>Hai bên</th><th>Trạng thái</th><th>Ngày khám</th><th></th></tr></thead><tbody>${rows.map((c) => `<tr>${select ? `<td><input type="checkbox" class="case-select" value="${esc(c.study_id)}" aria-label="Chọn ${esc(c.visit_no || "Chưa cấp")}"></td>` : ""}<td><a href="#case/${encodeURIComponent(c.study_id)}"><strong>${esc(c.visit_no || "Chưa cấp")}</strong></a><small>${esc(nhanBanGhiBenhNhan(c))}</small></td><td><span class="badge">T ${c.images?.some((i) => i.laterality === "L") ? "✓" : "—"}</span> <span class="badge">P ${c.images?.some((i) => i.laterality === "R") ? "✓" : "—"}</span></td><td>${badge(c.status)}</td><td>${esc(c.study_date)}</td><td><a class="btn small" href="#viewer/${encodeURIComponent(c.study_id)}">Mở ca</a></td></tr>`).join("")}</tbody></table></div>`;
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
    ? `${metric("Tổng ca khám", summary.total_cases)}${metric("Hoàn thành", summary.completed_cases)}${metric("Đồng thuận AI", summary.overall_consensus_rate_pct, "%")}${metric("Điểm IQA trung bình", summary.avg_iqa_score)}${metric("Ảnh đạt ngưỡng IQA", summary.iqa_pass_rate_pct, "%")}`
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
  const isAdmin = context === "admin",
    isDoctor = context === "doctor";
  root.innerHTML =
    pageHead(
      "Tổng quan",
      isAdmin && state.user?.is_global_admin === true
        ? "Theo dõi hoạt động tại tất cả cơ sở y tế."
        : "",
      `${isDoctor ? '<a class="btn primary" href="#intake">Tải ảnh mới</a>' : ""}${isAdmin ? '<a class="btn primary" href="#admin/reports">Báo cáo Quản trị</a>' : ""}`,
    ) + `<div id="dashData">${loading()}</div>`;
  try {
    if (isAdmin) {
      const [healthResult, summaryResult] = await Promise.allSettled([
        request("/api/health"),
        request("/api/admin/analytics/summary"),
      ]);
      const health = healthResult.status === "fulfilled" ? healthResult.value : null;
      const summary = summaryResult.status === "fulfilled" ? summaryResult.value : null;
      const errors = {
        health: healthResult.status === "rejected" ? healthResult.reason?.message : "",
        summary: summaryResult.status === "rejected" ? summaryResult.reason?.message : "",
      };
      $("#dashData").innerHTML =
        `${adminDashboardMetricsMarkup(summary, health, errors)}<div class="grid-2"><section class="panel"><div class="panel-head"><h2>Trung tâm Báo cáo Quản trị</h2></div><div class="panel-body"><p>Xem số liệu vận hành tổng hợp về năng suất, phân bố O-RADS, kiểm chuẩn IQA và thời gian quy trình.</p><div class="actions" style="margin-top:12px;"><a class="btn primary" href="#admin/reports">Mở Báo cáo Quản trị</a></div></div></section><section class="panel"><div class="panel-head"><h2>Quản trị Vận hành & Phân quyền</h2></div><div class="panel-body"><p>Quản lý tài khoản, cơ sở và nhật ký hoạt động.</p><div class="actions" style="margin-top:12px; display:flex; gap:8px; flex-wrap:wrap;"><a class="btn" href="#admin/facilities">Cơ sở y tế</a><a class="btn" href="#admin/users">Người dùng</a><a class="btn" href="#admin/audit">Nhật ký hoạt động</a></div></div></section></div>`;
      ["retry-summary", "retry-health"].forEach((action) => {
        const retry = $(`[data-action=${action}]`);
        if (retry) retry.onclick = () => renderDashboard(root);
      });
      return;
    }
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
      ["Chưa hoàn tất rà soát", counts.pending, "Chờ phân đoạn, chờ hoặc đang rà soát"],
    ]
      .map(
        (m) =>
          `<div class="metric"><span>${m[0]}</span><strong>${m[1]}</strong><small>${m[2]}</small></div>`,
      )
      .join(
        "",
      )}</div><div class="two-col"><section class="panel"><div class="panel-head"><h2>Tiếp tục công việc</h2><a href="#cases">Xem tất cả</a></div>${bangCaBenh(items.slice(0, 5))}</section><section class="panel"><div class="panel-head"><h2>Quy trình rà soát</h2></div><div class="panel-body"><ol class="timeline"><li><strong>Hai ảnh, hai bên</strong><small>Kiểm tra rõ nhãn Trái / Phải.</small></li><li><strong>Quan sát trước khi xác nhận</strong><small>Đối chiếu đường biên với ảnh gốc.</small></li><li><strong>Kiểm tra hiệu chuẩn</strong><small>Thiếu spacing chỉ hiển thị pixel.</small></li><li><strong>Lưu kết quả đánh giá</strong><small>Lưu vết thao tác và xác nhận của bác sĩ.</small></li></ol></div></section></div>`;
  } catch (e) {
    $("#dashData").innerHTML = errorBox(e.message);
    $("[data-action=retry]").onclick = () => renderDashboard(root);
  }
}
export async function renderCaseDetail(root, id) {
  root.innerHTML = loading();
  try {
    const c = await moCaBenh(id);
    const patientSummary = c.patient_name
      ? `Hồ sơ tại cơ sở: ${c.patient_name} · ${researchIdentifierLabel(c.patient_id)}`
      : researchIdentifierLabel(c.patient_id);
    root.innerHTML =
      `<div class="breadcrumb"><a href="#cases">Danh sách ca</a> / ${esc(c.visit_no || "Chưa cấp")}</div>` +
      pageHead(
        c.visit_no || "Chưa cấp",
        patientSummary,
        `<a class="btn" href="#report/${id}">Phiếu kết quả</a><a class="btn primary" href="#viewer/${id}">Mở workstation</a>`,
      ) +
      `<div class="two-col"><section class="panel"><div class="panel-head"><h2>Thông tin khám</h2>${badge(c.status)}</div><div class="panel-body"><div class="grid-2"><div><p class="muted">Hồ sơ tại cơ sở</p><h2>${esc(c.patient_name || "Không gắn hồ sơ")}</h2></div><div><p class="muted">Mã nghiên cứu (giả danh)</p><h2>${esc(c.patient_id || "Chưa cấp")}</h2></div><div><p class="muted">Ngày khám</p><h2>${esc(c.study_date)}</h2></div><div><p class="muted">Tuổi đã ghi nhận</p><h2>${esc(c.patient_age || "Chưa ghi nhận")}</h2></div><div><p class="muted">Tình trạng mãn kinh</p><h2>${esc({ PRE: "Tiền mãn kinh", POST: "Sau mãn kinh" }[c.menopausal_status] || "Chưa rõ")}</h2></div></div><p>${esc(c.clinical_indication || "Chưa ghi nhận lý do")}</p><p>Phiên bản ${c.review_revision ?? 0}</p>${c.reason ? `<div class="banner warning">${esc(c.reason)}</div>` : ""}</div></section><section class="panel"><div class="panel-head"><h2>Dòng thời gian</h2></div><div class="panel-body"><ol class="timeline">${(c.timeline || []).map((t) => `<li><strong>${esc(t.action)}</strong><small>${esc(t.actor)} · ${esc(t.at)}</small><p>${esc(t.reason)}</p></li>`).join("") || "<li>Máy chủ chưa cung cấp lịch sử trạng thái.</li>"}</ol></div></section></div><section class="panel" style="margin-top:24px"><div class="panel-head"><h2>Lịch sử phiên bản và bản bổ sung</h2></div><div class="panel-body">${(c.versions || []).map((v) => `<p>Phiên bản ${v.version} · Bản lưu trước bổ sung · ${v.images.length} ảnh</p>`).join("") || empty("Chưa có bản bổ sung", "Phiên bản cũ được giữ khi tạo bản bổ sung sau khóa.")}</div></section>`;
  } catch (e) {
    root.innerHTML = errorBox(e.message);
    $("[data-action=retry]").onclick = () => renderCaseDetail(root, id);
  }
}

export const chiSoBangDieuKhienQuanTri = adminDashboardMetricsMarkup;
export const hienThiBangDieuKhien = renderDashboard;
export const hienThiChiTietCaBenh = renderCaseDetail;
