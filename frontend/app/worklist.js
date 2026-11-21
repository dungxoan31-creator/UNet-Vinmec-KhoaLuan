import { state, hasRole } from "./state.js";
import { protectedImage } from "./api.js";
import { bindExamActions, caseActions, getCasesPage } from "./cases.js";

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
} from "./ui.js";
import { examStatusFilters, examStatusLabels } from "./i18n.js";

export function formatStudyDate(value) {
  if (!value) return "—";
  // Unzoned study values are local wall time; date-only records have no known time.
  const local = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?)?$/.exec(value);
  if (local) {
    const [, year, month, day, hour, minute] = local;
    return `${day}/${month}/${year}${hour ? ` ${hour}:${minute}` : ""}`;
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("en-GB", {
    day: "2-digit", month: "2-digit", year: "numeric",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).format(date).replace(",", "");
}

export async function renderWorklist(root) {
  const isDoctor = hasRole("DOCTOR"),
    identity = state.user.id,
    responsiveView = window.matchMedia("(max-width: 620px)");
  let disposed = false;
  const active = () => !disposed && root.isConnected && identity === state.user?.id;
  let page = 1,
    total = 0,
    rows = [],
    viewMode = responsiveView.matches ? "grid" : "table",
    viewModeChosen = false,
    sort = "priority",
    direction = "desc",
    serial = 0,
    controller = null;
  const known = new Map(),
    thumbnailUrls = new Map(),
    urls = [];
  root.innerHTML =
    pageHead(
      "Danh sách ca",
      hasRole("ADMIN") ? "Danh sách ca khám tại cơ sở." : "Các ca khám được phân công cho bạn.",
      isDoctor ? '<a class="btn primary" href="#intake">Tiếp nhận</a>' : "",
    ) +
    `<div class="filters"><input id="caseSearch" type="search" placeholder="Mã Visit, tên hồ sơ hoặc mã nghiên cứu" aria-label="Tìm ca"><select id="caseStatus" aria-label="Trạng thái">${examStatusFilters
          .map(([key, nhan]) => `<option value="${key}">${nhan}</option>`)
          .join(
            "",
          )}</select><input id="caseDate" type="date" aria-label="Ngày khám">${button("Lưu bộ lọc", "save-filter")}${button("Làm mới", "refresh-cases")}</div>
        <div class="actions bulk-actions"><span class="muted small" data-export-status="disabled">Xuất dữ liệu đang bị khóa trên máy chủ.</span><label class="small"><input id="autoRefresh" type="checkbox" checked> Tự làm mới mỗi phút</label></div>
        <div class="worklist-view-switch" role="group" aria-label="Cách hiển thị danh sách ca"><button class="btn small" id="caseTableView" type="button" aria-pressed="true">Dạng bảng</button><button class="btn small" id="caseGridView" type="button" aria-pressed="false">Dạng lưới</button></div>
        <div class="panel" id="caseResults">${loading()}</div>`;
  const target = $("#caseResults", root);
  const filters = () => ({
    q: $("#caseSearch", root).value.trim(),
    status: $("#caseStatus", root).value,
    date: $("#caseDate", root).value,
  });
  const thumbnail = (c, side) => {
    const i = c.images?.find((v) => v.laterality === side);
    const alt = `Ảnh ${side === "L" ? "trái" : "phải"} của ${c.visit_no || "Chưa cấp"}`;
    return `<span class="case-thumb"><span>${side === "L" ? "T" : "P"}</span>${i ? `<span class="case-thumb-placeholder" data-thumb="${esc(i.image_id)}" data-thumb-alt="${esc(alt)}" aria-hidden="true"></span>` : '<span class="case-thumb-placeholder is-missing" role="img" aria-label="Chưa có ảnh">—</span>'}</span>`;
  };
  const loadThumbnail = (maAnh) => {
    let pending = thumbnailUrls.get(maAnh);
    if (!pending) {
      pending = protectedImage(
        "/api/images/" + encodeURIComponent(maAnh) + "/source.png",
      )
        .then((url) => {
          urls.push(url);
          return url;
        })
        .catch((error) => {
          thumbnailUrls.delete(maAnh);
          throw error;
        });
      thumbnailUrls.set(maAnh, pending);
    }
    return pending;
  };
  const renderTable = () =>
    `<div class="table-wrap"><table class="case-results-table"><colgroup><col class="case-visit-col"><col><col><col class="case-images-col"><col class="case-status-col"><col class="case-date-col"><col class="case-action-col"></colgroup><thead><tr>${[
      ["visit_no", "Mã Visit"],
      ["patient", "Tên bệnh nhân"],
      ["physician", "Bác sĩ phụ trách"],
      ["images", "Ảnh siêu âm"],
      ["status", "Trạng thái"],
      ["study_date", "Ngày khám"],
    ]
      .map(
        ([key, nhan]) =>
          `<th scope="col"${["visit_no", "status", "study_date"].includes(key) ? ` aria-sort="${sort === key ? (direction === "asc" ? "ascending" : "descending") : "none"}"` : ""}>${["visit_no", "status", "study_date"].includes(key) ? `<button type="button" class="sort-button" data-sort="${key}">${nhan}${sort === key ? (direction === "asc" ? " ↑" : " ↓") : ""}</button>` : nhan}</th>`,
      )
      .join("")}<th scope="col">Thao tác</th></tr></thead><tbody>${rows
      .map(
        (c) =>
          `<tr data-exam-row="${esc(c.study_id)}"><td><a href="#case/${encodeURIComponent(c.study_id)}"><strong>${esc(c.visit_no || "Chưa cấp")}</strong></a></td><td><span class="case-name" title="${esc(c.patient_name || "—")}">${esc(c.patient_name || "—")}</span></td><td><span class="case-name" title="${esc(c.assigned_physician_name || "Chưa phân công")}">${esc(c.assigned_physician_name || "Chưa phân công")}</span></td><td><div class="case-thumbs">${thumbnail(c, "L")}${thumbnail(c, "R")}</div></td><td>${badge(c.exam_status)}</td><td>${esc(formatStudyDate(c.study_date))}</td><td><div class="actions case-row-actions">${caseActions(c)}</div></td></tr>`,
      )
      .join("")}</tbody></table></div>`;
  const renderGrid = () =>
    `<div class="worklist-grid" role="list">${rows
      .map((c) => {

        return `<article class="worklist-grid-card" data-worklist-card="${esc(c.study_id)}" data-exam-row="${esc(c.study_id)}" role="listitem"><div class="worklist-grid-card-head"><a href="#case/${encodeURIComponent(c.study_id)}"><strong>${esc(c.visit_no || "Chưa cấp")}</strong></a>${badge(c.exam_status)}</div><dl class="worklist-grid-meta"><div><dt>Tên bệnh nhân</dt><dd>${esc(c.patient_name || "—")}</dd></div><div><dt>Bác sĩ phụ trách</dt><dd>${esc(c.assigned_physician_name || "Chưa phân công")}</dd></div><div><dt>Ngày khám</dt><dd>${esc(formatStudyDate(c.study_date))}</dd></div></dl><div class="case-thumbs">${thumbnail(c, "L")}${thumbnail(c, "R")}</div><div class="actions case-row-actions">${caseActions(c)}</div></article>`;
      })
      .join("")}</div>`;
  const syncViewButtons = () => {
    $("#caseTableView", root).setAttribute(
      "aria-pressed",
      String(viewMode === "table"),
    );
    $("#caseGridView", root).setAttribute(
      "aria-pressed",
      String(viewMode === "grid"),
    );
  };
  const draw = () => {
    target.innerHTML =
      (rows.length
        ? viewMode === "grid"
          ? renderGrid()
          : renderTable()
        : empty(
            "Không có ca phù hợp",
            "Thử bỏ bớt bộ lọc hoặc tải ảnh cho ca mới.",
          )) +
      `<div class="pagination"><span>${total} ca · Trang ${page}/${Math.max(1, Math.ceil(total / 10))}</span><div class="actions"><button class="btn" id="pagePrev" ${page <= 1 ? "disabled" : ""}>Trước</button><button class="btn" id="pageNext" ${page * 10 >= total ? "disabled" : ""}>Sau</button></div></div>`;
    const visibleCases = new Map(rows.map(study => [study.study_id, study]));
    $$("[data-exam-row]", target).forEach(row => {
      const study = visibleCases.get(row.dataset.examRow);
      bindExamActions(row, study, action => {
        if (!active()) return;
        if (action === "start" || action === "reopen") location.hash = "#viewer/" + encodeURIComponent(study.study_id);
        else void load();
      });
    });
    $("#pagePrev", root).onclick = () => {
      page--;
      load();
    };
    $("#pageNext", root).onclick = () => {
      page++;
      load();
    };
    $$("[data-sort]", root).forEach(
      (btn) =>
        (btn.onclick = () => {
          direction =
            sort === btn.dataset.sort && direction === "asc" ? "desc" : "asc";
          sort = btn.dataset.sort;
          page = 1;
          load();
        }),
    );
    {
      $$("[data-thumb]", root).forEach(async (placeholder) => {
        try {
          const url = await loadThumbnail(placeholder.dataset.thumb);
          if (active() && placeholder.isConnected) {
            const anh = document.createElement("img");
            anh.dataset.thumb = placeholder.dataset.thumb;
            anh.alt = placeholder.dataset.thumbAlt;
            anh.loading = "lazy";
            anh.src = url;
            placeholder.replaceWith(anh);
          }
        } catch {
          if (placeholder.isConnected) {
            placeholder.classList.add("is-error");
            placeholder.textContent = "×";
            placeholder.removeAttribute("data-thumb");
            placeholder.removeAttribute("data-thumb-alt");
            placeholder.removeAttribute("aria-hidden");
            placeholder.setAttribute("role", "img");
            placeholder.setAttribute("aria-label", "Chưa tải được ảnh xem trước");
          }
        }
      });
    }
  };
  const updateResponsiveView = () => {
    if (viewModeChosen) return;
    const nextView = responsiveView.matches ? "grid" : "table";
    if (viewMode === nextView) return;
    viewMode = nextView;
    syncViewButtons();
    draw();
  };
  responsiveView.addEventListener("change", updateResponsiveView);
  syncViewButtons();
  $("#caseTableView", root).onclick = () => {
    if (viewMode === "table") return;
    viewModeChosen = true;
    viewMode = "table";
    syncViewButtons();
    draw();
  };
  $("#caseGridView", root).onclick = () => {
    if (viewMode === "grid") return;
    viewModeChosen = true;
    viewMode = "grid";
    syncViewButtons();
    draw();
  };
  const load = async () => {
    const version = ++serial;
    controller?.abort();
    controller = new AbortController();
    target.innerHTML = loading();
    try {
      const f = filters();
      const statusParams = f.status === "OPEN"
        ? { exam_statuses: ["WAITING", "IN_PROGRESS"], status: null }
        : { status: f.status };
      const result = await getCasesPage(
        { search: f.q, ...statusParams, date: f.date },
        {
          signal: controller.signal,
          limit: 10,
          offset: (page - 1) * 10,
          sort,
          direction,
        },
      );
      rows = result.items;
      total = result.total;
      if (!active() || version !== serial) return;
      for (const c of rows) known.set(c.study_id, c);
      state.queue = rows.map((c) => c.study_id);
      draw();
    } catch (e) {
      if (e.name === "AbortError" || !active() || version !== serial) return;
      target.innerHTML = errorBox(e.message);
      const retryBtn = $("[data-action=retry]", target);
      if (retryBtn) retryBtn.onclick = load;
    }
  };
  let filterTimer;
  for (const id of [
    "caseSearch",
    "caseStatus",
    "caseDate",
  ])
    $("#" + id, root).oninput = () => {
      clearTimeout(filterTimer);
      filterTimer = setTimeout(() => {
        page = 1;
        load();
      }, 200);
    };
  $("[data-action=refresh-cases]", root).onclick = load;
  $("[data-action=save-filter]", root).onclick = () => {
    const savedFilters = filters();
    delete savedFilters.q;
    try {
      localStorage.setItem("ova.filter." + identity, JSON.stringify(savedFilters));
    } catch {
      return toast("Không thể lưu bộ lọc trên thiết bị.", true);
    }
    toast("Đã lưu bộ lọc; nội dung tìm kiếm không được lưu.");
  };
  try {
    const filterKey = "ova.filter." + identity;
    let f = JSON.parse(localStorage.getItem(filterKey));
    if (
      f &&
      typeof f === "object" &&
      Object.prototype.hasOwnProperty.call(f, "q")
    ) {
      try {
        localStorage.removeItem(filterKey);
        toast("Đã xóa bộ lọc cũ có nội dung tìm kiếm.");
      } catch {
        toast("Không thể xóa truy vấn tìm kiếm cũ khỏi bộ nhớ trình duyệt.", true);
      }
      f = null;
    }
    if (f)
      for (const [key, id] of [
        ["q", "caseSearch"],
        ["status", "caseStatus"],
        ["date", "caseDate"],
      ]) {
        const input = $("#" + id, root);
        if (input) input.value = f[key] || "";
      }
  } catch {}
  await load();
  const timer = setInterval(() => {
    if (
      active() &&
      $("#autoRefresh", root).checked &&
      document.visibilityState === "visible" &&
      !state.dirty
    )
      load();
  }, 60000);
  return () => {
    disposed = true;
    controller?.abort();
    clearTimeout(filterTimer);
    clearInterval(timer);
    responsiveView.removeEventListener("change", updateResponsiveView);
    urls.forEach(URL.revokeObjectURL);
  };
}
