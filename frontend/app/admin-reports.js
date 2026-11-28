import { request } from "./api.js";
import { state as appState } from "./state.js";
import { $, esc, errorBox, loading, toast } from "./ui.js";
import {
  renderBarList,
  renderColumnChart,
  renderDonutChart,
  renderLollipop,
  renderStackedBar,
  renderTableView,
  renderTrendChart,
  renderUnrecordedNote,
} from "./admin-charts.js";

// Snapshot screen styles so print media queries cannot rearrange the dashboard.
export async function printAdminDashboard(target) {
  document.querySelector('iframe[data-admin-report-print]')?.remove();
  await document.fonts.ready;
  const snapshot = target.cloneNode(true);
  const originals = [target, ...target.querySelectorAll('*')];
  const copies = [snapshot, ...snapshot.querySelectorAll('*')];
  originals.forEach((original, index) => {
    const copy = copies[index];
    const style = getComputedStyle(original);
    for (const property of style) {
      copy.style.setProperty(property, style.getPropertyValue(property));
    }
    if (original instanceof HTMLInputElement) {
      copy.value = original.value;
      copy.setAttribute('value', original.value);
    }
    if (original instanceof HTMLSelectElement) {
      copy.value = original.value;
      Array.from(copy.options).forEach((option, optionIndex) => {
        option.selected = original.options[optionIndex].selected;
        option.toggleAttribute('selected', option.selected);
      });
    }
  });
  snapshot.style.margin = '0';
  snapshot.style.height = 'auto';
  snapshot.style.overflow = 'visible';

  const frame = document.createElement('iframe');
  frame.dataset.adminReportPrint = '';
  frame.title = 'Báo cáo quản trị — A4 ngang';
  frame.setAttribute('aria-hidden', 'true');
  frame.style.cssText = 'position:fixed;left:-100000px;top:0;border:0;pointer-events:none;';
  document.body.appendChild(frame);
  try {
    const doc = frame.contentDocument;
    doc.documentElement.lang = 'vi';
    doc.title = 'Báo cáo quản trị';
    const style = doc.createElement('style');
    // 297mm paper width minus two 10mm margins, converted to CSS pixels.
    const scale = Math.min(1, (277 * 96 / 25.4) / target.getBoundingClientRect().width);
    style.textContent = `
      @page { size: A4 landscape; margin: 10mm; }
      html, body { margin: 0; padding: 0; background: #fff; }
      body { zoom: ${scale}; }
      *, *::before, *::after {
        print-color-adjust: exact !important;
        -webkit-print-color-adjust: exact !important;
        animation: none !important;
        transition: none !important;
      }
      .panel, .metrics, #chartsContainer > *, tr { break-inside: avoid; }
      thead { display: table-header-group; }
    `;
    doc.head.appendChild(style);
    document.fonts.forEach(font => doc.fonts.add(font));
    doc.body.appendChild(snapshot);
    await doc.fonts.ready;
    await new Promise(resolve => frame.contentWindow.requestAnimationFrame(resolve));
    frame.contentWindow.addEventListener('afterprint', () => frame.remove(), { once: true });
    frame.contentWindow.focus();
    frame.contentWindow.print();
  } catch (error) {
    frame.remove();
    throw error;
  }
}

export function formatAdminMetric(value, unit = "") {
  return typeof value === "number" && Number.isFinite(value)
    ? `${value}${unit}`
    : "Chưa có số liệu";
}

export function analyticsShare(count, total) {
  if (!Number.isFinite(count) || !Number.isFinite(total) || total <= 0) return null;
  return Math.round((count / total) * 100);
}

// AI agreement lives in chart 4; total images/inferences sit under the IQA card they qualify.
export function renderExecutiveMetrics(summary) {
  return `
    <div class="metrics">
      <div class="metric">
        <span>Tổng ca khám</span>
        <strong>${summary.total_cases}</strong>
        <small>Chờ khám ${summary.waiting_cases ?? 0} · Đang khám ${summary.in_progress_cases ?? 0} · Đã khám ${summary.completed_cases}</small>
      </div>
      <div class="metric">
        <span>Điểm IQA trung bình</span>
        <strong>${formatAdminMetric(summary.avg_iqa_score)}</strong>
        <small>${summary.iqa_scored_count ?? 0}/${summary.total_predictions ?? 0} lượt suy luận có điểm · ${summary.total_images ?? 0} ảnh</small>
      </div>
      <div class="metric">
        <span>Thời gian rà soát TB</span>
        <strong>${formatAdminMetric(summary.avg_review_seconds, "s")}</strong>
        <small>${summary.review_duration_count ?? 0} lượt có thời lượng ghi nhận</small>
      </div>
    </div>
  `;
}

function renderChartPanel(title, subtitle, body, table = "") {
  return `
    <section class="panel">
      <div class="panel-head">
        <div>
          <h3 style="margin:0; font-size:14px; font-weight:700;">${title}</h3>
          <small class="muted">${subtitle}</small>
        </div>
      </div>
      <div class="panel-body">
        ${body}
        ${table}
      </div>
    </section>
  `;
}

export async function hienThiDanhSachBaoCao(target) {
  target.innerHTML = loading();

  try {
    // 1. Initial metadata fetch for doctors list
    const [initialDoctors, facilities] = await Promise.all([
      request("/api/admin/doctor-stats"),
      request("/api/v1/facilities"),
    ]);
    const availableFacilities = appState.user?.is_global_admin
      ? facilities
      : facilities.filter(f => f.id === appState.user?.facility_id);

    // Tones map to --chart-* tokens; ordered scales use one validated hue ramp.
    const oradsMeta = {
      "O-RADS 0": { tick: "0", tone: "none", label: "Đánh giá chưa đầy đủ do yếu tố kỹ thuật" },
      "O-RADS 1": { tick: "1", tone: "o1", label: "Sinh lý / Bình thường" },
      "O-RADS 2": { tick: "2", tone: "o2", label: "Lành tính cao (<1%)" },
      "O-RADS 3": { tick: "3", tone: "o3", label: "Nguy cơ thấp (1–<10%)" },
      "O-RADS 4": { tick: "4", tone: "o4", label: "Nguy cơ trung bình (10–<50%)" },
      "O-RADS 5": { tick: "5", tone: "o5", label: "Nguy cơ cao (≥50%)" },
      "Chưa ghi nhận": { tick: "Chưa có", tone: "none", label: "Chưa rà soát hoặc chưa chọn O-RADS" },
    };

    const actionMeta = {
      ACCEPTED_RAW: { key: "Chấp nhận", tone: "good" },
      MODIFIED: { key: "Tinh chỉnh mask / caliper", tone: "warn" },
      REJECTED_ALL: { key: "Từ chối kết quả AI", tone: "crit" },
    };

    // Score bins only; the app's image acceptance rule is the IQA checklist, not these cut-offs.
    const iqaMeta = {
      "Cần chú ý (< 0.5)": { key: "Điểm < 0,5", tone: "q1" },
      "Đạt chuẩn (0.5 - 0.8)": { key: "Điểm 0,5 – <0,8", tone: "q2" },
      "Xuất sắc (≥ 0.8)": { key: "Điểm ≥ 0,8", tone: "q3" },
    };

    // State
    const state = {
      start_date: "",
      end_date: "",
      status: "",
      doctor_id: "",
      facility_id: "",
    };
    let doctorRows = initialDoctors;

    // Build Base Layout
    target.innerHTML = `
      <!-- TOP BANNER -->
      <div class="banner info" style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:14px;">
        <div>
          <strong style="font-size:15px; letter-spacing:0.02em;">BÁO CÁO QUẢN TRỊ & SỐ LIỆU TỔNG HỢP</strong>
          <p class="small muted" style="margin:2px 0 0 0;" id="lastUpdateText">Đang tải số liệu mới nhất từ máy chủ...</p>
        </div>
        <div class="actions" style="display:flex; align-items:center; gap:8px;">
          <a class="btn small" href="/api/admin/reports/doctor-productivity/export-csv" download="doctor_productivity.csv">Xuất CSV Năng suất</a>
          <button class="btn small primary" type="button" data-action="print-report">In báo cáo / Lưu PDF</button>
          <button class="btn small quiet" type="button" data-action="refresh-reports">Làm mới</button>
        </div>
      </div>

      <section class="panel admin-report-filters" aria-labelledby="adminFilterTitle">
        <div class="admin-report-filters__head">
          <div>
            <h2 id="adminFilterTitle">Bộ lọc quản trị</h2>
            <p>Chọn khoảng ngày, trạng thái ca, cơ sở và bác sĩ để xem số liệu tổng hợp.</p>
          </div>
          <button class="btn small quiet" id="resetFiltersBtn" type="button">Đặt lại bộ lọc</button>
        </div>
        <div class="admin-report-filters__grid">
          <label class="admin-report-filter admin-report-filter--date" for="filterStartDate">
            <span>Ngày bắt đầu</span>
            <input id="filterStartDate" type="date" aria-describedby="adminDateHint adminDateError" />
          </label>
          <label class="admin-report-filter admin-report-filter--date" for="filterEndDate">
            <span>Ngày kết thúc</span>
            <input id="filterEndDate" type="date" aria-describedby="adminDateHint adminDateError" />
          </label>
          <label class="admin-report-filter admin-report-filter--status" for="filterStatus">
            <span>Trạng thái ca</span>
            <select id="filterStatus" title="Tất cả trạng thái">
              <option value="">Tất cả trạng thái</option>
              <option value="NOT_COMPLETED">Chưa hoàn tất</option>
              <option value="COMPLETED">Đã hoàn tất</option>
            </select>
          </label>
          <label class="admin-report-filter admin-report-filter--facility" for="filterFacility">
            <span id="filterFacilityLabel">Cơ sở</span>
            <select id="filterFacility" aria-labelledby="filterFacilityLabel" title="Tất cả cơ sở">
              <option value="">Tất cả cơ sở</option>
              ${availableFacilities.map(f => `<option value="${esc(f.id)}" title="${esc(f.name)}">${esc(f.name)}</option>`).join("")}
            </select>
          </label>
          <label class="admin-report-filter admin-report-filter--doctor" for="filterDoctor">
            <span>Bác sĩ</span>
            <select id="filterDoctor" title="Tất cả bác sĩ">
              <option value="">Tất cả bác sĩ</option>
              ${initialDoctors.map(d => `<option value="${esc(d.doctor_id)}" title="${esc(d.doctor_name)}">${esc(d.doctor_name)}</option>`).join("")}
            </select>
          </label>
        </div>
        <p id="adminDateHint" class="admin-report-filters__hint">Để trống ngày để xem toàn bộ thời gian. Khoảng ngày tính theo ngày tạo ca, giờ Việt Nam.</p>
        <p id="adminDateError" class="admin-report-filters__error" role="alert" hidden></p>
      </section>

      <!-- 1. TOP EXECUTIVE KPI METRICS CONTAINER -->
      <div id="metricsContainer">
        ${loading()}
      </div>

      <!-- 2. KPI CHARTS GRID -->
      <div id="chartsContainer" style="display:grid; grid-template-columns: repeat(auto-fit, minmax(min(350px, 100%), 1fr)); gap:16px; margin-top:16px;">
        ${loading()}
      </div>

      <!-- 3. DOCTOR PRODUCTIVITY & CONSENSUS TABLE -->
      <section class="panel" style="margin-top:20px;">
        <div class="panel-head" style="display:flex; justify-content:space-between; align-items:center;">
          <div>
            <h2 style="margin:0;">Báo cáo Năng suất Bác sĩ & Tỷ lệ Đồng thuận AI</h2>
            <small class="muted">Lượt rà soát trên ảnh của các ca khớp bộ lọc ngày, trạng thái và cơ sở. Đồng thuận = chấp nhận / (chấp nhận + chỉnh sửa + từ chối).</small>
          </div>
          <span class="badge" style="background:#e0f2fe; color:#0369a1; padding:4px 8px; border-radius:4px; font-weight:600; font-size:12px;" id="doctorCountBadge">
            ${initialDoctors.length} Bác sĩ
          </span>
        </div>
        <div class="table-responsive-box" id="doctorsTableContainer">
          ${renderDoctorTable(initialDoctors)}
        </div>
      </section>
    `;

    // Helper: Render Doctor Productivity Table HTML
    function renderDoctorTable(docs) {
      if (!docs || !docs.length) {
        return `<div style="text-align:center; padding:24px;" class="muted">Chưa có dữ liệu bác sĩ nào.</div>`;
      }
      return `
        <table class="medical-data-table" style="width:100%; border-collapse:collapse;">
          <thead>
            <tr style="border-bottom:2px solid var(--vm-border, #e2e8f0); text-align:left;">
              <th style="padding:10px 12px;">Bác sĩ</th>
              <th style="padding:10px 12px;">Khoa / Đơn vị</th>
              <th style="padding:10px 12px; text-align:center;">Lượt rà soát</th>
              <th style="padding:10px 12px; text-align:center;">Chấp nhận</th>
              <th style="padding:10px 12px; text-align:center;">Chỉnh sửa</th>
              <th style="padding:10px 12px; text-align:center;">Từ chối</th>
              <th style="padding:10px 12px;">Tỷ lệ đồng thuận AI</th>
              <th style="padding:10px 12px; text-align:right;">Hoạt động cuối</th>
            </tr>
          </thead>
          <tbody>
            ${docs.map(d => `
              <tr style="border-bottom:1px solid var(--vm-border, #f1f5f9);">
                <td style="padding:10px 12px; font-weight:600;">${esc(d.doctor_name)}</td>
                <td style="padding:10px 12px;">${d.department ? esc(d.department) : '<span class="muted">Chưa ghi nhận</span>'}</td>
                <td style="padding:10px 12px; text-align:center; font-weight:700;">${d.signed_count}</td>
                <td style="padding:10px 12px; text-align:center; color:#10b981;">${d.raw_accepted_count}</td>
                <td style="padding:10px 12px; text-align:center; color:#f59e0b;">${d.modified_count}</td>
                <td style="padding:10px 12px; text-align:center; color:#ef4444;">${d.rejected_count}</td>
                <td style="padding:10px 12px;">
                  <div style="display:flex; align-items:center; gap:8px;">
                    <div style="flex:1; background:#e2e8f0; height:8px; border-radius:4px; overflow:hidden;">
                      <div style="width:${Math.min(100, d.consensus_rate_pct ?? 0)}%; background:#0284c7; height:100%;"></div>
                    </div>
                    <span style="font-weight:600; font-size:12px; min-width:40px;">${formatAdminMetric(d.consensus_rate_pct, "%")}</span>
                  </div>
                </td>
                <td style="padding:10px 12px; text-align:right; font-size:12px;" class="muted">${esc(d.last_active)}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      `;
    }

    const reportQuery = ({ withDoctor = true } = {}) => {
      const params = new URLSearchParams();
      for (const key of ["start_date", "end_date", "status", "facility_id"]) {
        if (state[key]) params.set(key, state[key]);
      }
      if (withDoctor && state.doctor_id) params.set("doctor_id", state.doctor_id);
      const qs = params.toString();
      return qs ? `?${qs}` : "";
    };

    // Same rows as the table (ignores the doctor filter so the ranking stays visible); % = share of all sign-offs.
    const renderTopDoctors = () => {
      if (doctorRows === null) return '<div id="topDoctorsPanel"></div>';
      const active = doctorRows.filter(d => d.signed_count > 0);
      const total = active.reduce((sum, d) => sum + d.signed_count, 0);
      const top = [...active].sort((a, b) => b.signed_count - a.signed_count).slice(0, 10)
        .map(d => ({ key: d.doctor_name, count: d.signed_count }));
      return `<div id="topDoctorsPanel">${renderChartPanel(
        "6. Top 10 Bác sĩ theo Lượt rà soát",
        `Xếp hạng tất cả bác sĩ theo cơ sở, thời gian và trạng thái đã chọn. Tỷ trọng tính trên ${total} lượt rà soát, kể cả khi chọn riêng một bác sĩ.`,
        renderLollipop(top, total, "lượt"),
        renderTableView(["Hạng", "Bác sĩ", "Lượt rà soát"], top.map((d, i) => [i + 1, d.key, d.count])),
      )}</div>`;
    };

    const renderDoctorRows = () => {
      const topPanel = $("#topDoctorsPanel", target);
      if (topPanel) topPanel.outerHTML = renderTopDoctors();
      const table = $("#doctorsTableContainer", target);
      const badge = $("#doctorCountBadge", target);
      if (!table || !badge) return;
      const rows = state.doctor_id ? doctorRows.filter(d => d.doctor_id === state.doctor_id) : doctorRows;
      table.innerHTML = renderDoctorTable(rows);
      badge.textContent = `${rows.length} Bác sĩ`;
      $('a[download="doctor_productivity.csv"]', target).href = `/api/admin/reports/doctor-productivity/export-csv${reportQuery()}`;
    };

    let doctorStatsRequestId = 0;
    const refreshDoctorStats = async () => {
      const requestId = ++doctorStatsRequestId;
      doctorRows = null;
      $("#filterDoctor", target).disabled = true;
      $('a[download="doctor_productivity.csv"]', target).removeAttribute("href");
      $("#doctorCountBadge", target).textContent = "";
      const topPanel = $("#topDoctorsPanel", target);
      if (topPanel) topPanel.outerHTML = renderTopDoctors();
      if (state.start_date && state.end_date && state.start_date > state.end_date) {
        $("#doctorsTableContainer", target).textContent = "";
        return;
      }
      $("#doctorsTableContainer", target).innerHTML = loading();
      let danhSachBacSi;
      try {
        danhSachBacSi = await request(`/api/admin/doctor-stats${reportQuery({ withDoctor: false })}`);
        if (requestId !== doctorStatsRequestId) return;
      } catch (error) {
        if (requestId !== doctorStatsRequestId) return;
        const table = $("#doctorsTableContainer", target);
        const badge = $("#doctorCountBadge", target);
        if (table) {
          table.innerHTML = errorBox(`Không thể tải báo cáo năng suất: ${error.message}`);
          $("[data-action=retry]", table).onclick = () => refreshDoctorStats();
        }
        if (badge) badge.textContent = "Không tải được";
        const doctorFilter = $("#filterDoctor", target);
        doctorFilter.innerHTML = '<option value="">Không tải được danh sách bác sĩ</option>';
        doctorFilter.disabled = true;
        throw error;
      }
      doctorRows = danhSachBacSi;

      const doctorFilter = $("#filterDoctor", target);
      if (!doctorFilter) return;

      const doctorsInFacility = state.facility_id
        ? danhSachBacSi.filter(bacSi => bacSi.facility_id === state.facility_id)
        : danhSachBacSi;
      doctorFilter.innerHTML = `<option value="" title="${doctorsInFacility.length ? 'Tất cả bác sĩ' : 'Chưa có bác sĩ'}">${doctorsInFacility.length ? 'Tất cả bác sĩ' : 'Chưa có bác sĩ'}</option>${doctorsInFacility
        .map((bacSi) => `<option value="${esc(bacSi.doctor_id)}" title="${esc(bacSi.doctor_name)}">${esc(bacSi.doctor_name)}</option>`)
        .join("")}`;
      doctorFilter.value = state.doctor_id;
      doctorFilter.disabled = doctorsInFacility.length === 0;
      doctorFilter.title = doctorFilter.options[doctorFilter.selectedIndex]?.text || "";
      renderDoctorRows();
    };

    // Function: Refresh Dashboard with current filters
    let dashboardRequestId = 0;
    const refreshDashboard = async () => {
      const startInput = $("#filterStartDate", target);
      const endInput = $("#filterEndDate", target);
      const invalidRange = startInput.value && endInput.value && startInput.value > endInput.value;
      const dateError = $("#adminDateError", target);
      dateError.hidden = !invalidRange;
      dateError.textContent = invalidRange ? "Ngày kết thúc phải bằng hoặc sau ngày bắt đầu." : "";
      startInput.setAttribute("aria-invalid", String(Boolean(invalidRange)));
      endInput.setAttribute("aria-invalid", String(Boolean(invalidRange)));
      const requestId = ++dashboardRequestId;
      const metricsContainer = $("#metricsContainer", target);
      const chartsContainer = $("#chartsContainer", target);
      const lastUpdateText = $("#lastUpdateText", target);
      if (invalidRange) {
        metricsContainer.textContent = "";
        chartsContainer.textContent = "";
        lastUpdateText.textContent = "";
        return;
      }

      metricsContainer.innerHTML = loading();
      chartsContainer.innerHTML = loading();

      try {
        const summary = await request(`/api/admin/analytics/summary${reportQuery()}`);
        if (requestId !== dashboardRequestId) return;
        const generatedAt = summary.generated_at;
        lastUpdateText.textContent = `Cập nhật lúc: ${generatedAt ? esc(generatedAt) : "máy chủ chưa ghi nhận thời điểm"}.`;

        metricsContainer.innerHTML = renderExecutiveMetrics(summary);

        const trend = summary.timeline_trend || [];
        const orads = Object.entries(summary.orads_distribution || {})
          .map(([key, count]) => ({ key, count, ...(oradsMeta[key] || { tick: key, tone: "none", label: "" }) }));
        const lesionEntries = Object.entries(summary.lesion_distribution || {});
        const lesionTotal = lesionEntries.reduce((sum, [, count]) => sum + count, 0);
        const lesionOther = summary.lesion_distribution?.["Khác / Chưa ghi nhận"] ?? 0;
        const lesions = lesionEntries
          .filter(([key, count]) => count && key !== "Khác / Chưa ghi nhận")
          .map(([key, count]) => ({ key, count, tone: "s1" }))
          .sort((a, b) => b.count - a.count);
        const oradsMissing = summary.orads_distribution?.["Chưa ghi nhận"] ?? 0;
        const actions = Object.entries(actionMeta)
          .map(([code, meta]) => ({ ...meta, count: summary.action_distribution?.[code] ?? 0 }));
        const iqa = Object.entries(iqaMeta)
          .map(([code, meta]) => ({ ...meta, count: summary.iqa_tiers?.[code] ?? 0 }));
        const aiCount = summary.ai_review_count ?? 0;

        chartsContainer.innerHTML = [
          renderChartPanel(
            "1. Phân tầng Nguy cơ O-RADS",
            "Theo lần rà soát mới nhất của mỗi ca trong phạm vi bộ lọc.",
            renderColumnChart(orads.filter(o => o.key !== "Chưa ghi nhận"), "ca", "Mức O-RADS")
              + renderUnrecordedNote(oradsMissing, summary.total_cases, "ca", "chưa rà soát hoặc chưa chọn O-RADS"),
            renderTableView(["Mức", "Ý nghĩa", "Số ca"], orads.map(o => [o.key, o.label, o.count])),
          ),
          renderChartPanel(
            "2. Cơ cấu Mặt bệnh & Loại tổn thương",
            "Loại tổn thương do bác sĩ ghi ở lần rà soát mới nhất của mỗi ca.",
            renderBarList(lesions, "ca", lesionTotal)
              + renderUnrecordedNote(lesionOther, lesionTotal, "ca", "chưa ghi loại tổn thương hoặc thuộc nhóm khác"),
            renderTableView(["Loại tổn thương", "Số ca"], [...lesions.map(l => [l.key, l.count]), ["Khác / Chưa ghi nhận", lesionOther]]),
          ),
          renderChartPanel(
            "3. Xu hướng Tiếp nhận & Hoàn tất Ca",
            "Ca theo ngày tạo (tối đa 14 ngày cuối của khoảng lọc); “hoàn tất” theo trạng thái hiện tại.",
            renderTrendChart(trend),
            renderTableView(["Ngày", "Tiếp nhận", "Hoàn tất"], trend.map(t => [t.date, t.total, t.completed])),
          ),
          renderChartPanel(
            "4. Đồng thuận AI khi bác sĩ rà soát",
            `Trên ${aiCount} lượt rà soát có kết quả AI; tỷ lệ chấp nhận là tỷ lệ đồng thuận AI.`,
            renderDonutChart(actions, aiCount, "đồng thuận", "lượt"),
            renderTableView(["Quyết định", "Số lượt"], actions.map(a => [a.key, a.count])),
          ),
          renderChartPanel(
            "5. Phân bố điểm IQA",
            "Điểm kỹ thuật 0–1 lưu ở mỗi lượt suy luận; khoảng điểm chỉ để thống kê, không phải ngưỡng chấp nhận ảnh.",
            renderStackedBar(iqa, "lượt"),
            renderTableView(["Khoảng điểm", "Số lượt"], iqa.map(q => [q.key, q.count])),
          ),
          renderTopDoctors(),
        ].join("");

      } catch (err) {
        if (requestId !== dashboardRequestId) return;
        metricsContainer.innerHTML = errorBox("Không thể tải chỉ số KPI: " + err.message);
        chartsContainer.innerHTML = "";
        $("[data-action=retry]", metricsContainer).onclick = () => refreshDashboard();
      }
    };

    // Initial Dashboard Render
    await refreshDashboard();

    const refreshReports = () => Promise.allSettled([refreshDashboard(), refreshDoctorStats()]);

    // Event Listeners for Filters
    for (const [id, key] of [["filterStartDate", "start_date"], ["filterEndDate", "end_date"]]) {
      $("#" + id, target).onchange = (e) => {
        state[key] = e.target.value;
        refreshReports();
      };
    }

    $("#filterStatus", target).onchange = (e) => {
      state.status = e.target.value;
      e.target.title = e.target.options[e.target.selectedIndex]?.text || "";
      refreshReports();
    };

    $("#filterDoctor", target).onchange = (e) => {
      state.doctor_id = e.target.value;
      e.target.title = e.target.options[e.target.selectedIndex]?.text || "";
      renderDoctorRows();
      refreshDashboard();
    };

    const updateFacilityReports = () => {
      const doctorFilter = $("#filterDoctor", target);
      doctorFilter.innerHTML = '<option value="">Đang tải bác sĩ…</option>';
      doctorFilter.disabled = true;
      doctorFilter.title = "Đang tải bác sĩ…";
      return refreshReports();
    };
    $("#filterFacility", target).onchange = (e) => {
      state.facility_id = e.target.value;
      state.doctor_id = "";
      e.target.title = e.target.options[e.target.selectedIndex]?.text || "";
      $("#filterDoctor", target).value = "";
      updateFacilityReports();
    };

    // Reset all filters button
    $("#resetFiltersBtn", target).onclick = () => {
      state.start_date = "";
      state.end_date = "";
      state.status = "";
      state.doctor_id = "";
      state.facility_id = "";
      $("#filterStartDate", target).value = "";
      $("#filterEndDate", target).value = "";
      const statusSelect = $("#filterStatus", target);
      statusSelect.value = "";
      statusSelect.title = "Tất cả trạng thái";
      const doctorSelect = $("#filterDoctor", target);
      doctorSelect.value = "";
      doctorSelect.title = "Tất cả bác sĩ";
      const facilitySelect = $("#filterFacility", target);
      facilitySelect.value = "";
      facilitySelect.title = "Tất cả cơ sở";
      updateFacilityReports();
    };

    // Actions
    $("[data-action=refresh-reports]", target).onclick = refreshReports;
    $("[data-action=print-report]", target).onclick = async () => {
      try {
        await printAdminDashboard(target);
      } catch (error) {
        toast("Không thể chuẩn bị bản in báo cáo: " + error.message, true);
      }
    };

  } catch (err) {
    target.innerHTML = errorBox("Không thể khởi tạo màn hình báo cáo quản trị: " + err.message);
  }
}
