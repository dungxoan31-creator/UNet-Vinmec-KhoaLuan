import { getCasesPage } from "./cases.js";
import { renderComparison } from "./patient-compare.js";
import { $, $$, badge, esc, pageHead, loading, errorBox, empty } from "./ui.js";
import { nhanBanGhiBenhNhan } from "./patient-labels.js";
export async function hienThiDanhSachBenhNhan(root, pid, { directoryId } = {}) {
  const directoryHistory = Boolean(directoryId);
  root.innerHTML =
    (directoryHistory
      ? pageHead("Lịch sử khám", "", '<a class="btn" href="#intake">Về tiếp nhận</a>')
      : pageHead(
      pid ? "Lịch sử khám" : "Tra cứu bệnh nhân",
      "Mã nghiên cứu là mã giả danh. Có thể tìm bằng mã hồ sơ của cơ sở đã được phân quyền; hệ thống so sánh bằng dấu HMAC và không lưu mã nguồn dạng văn bản. DICOM chưa được khử định danh đầy đủ: máy chủ lọc một số metadata và thay UID nguồn, nhưng không làm sạch pixel ảnh.",
    )) +
    (directoryHistory ? "" : '<input id="pidSearch" type="search" placeholder="Mã hồ sơ cơ sở hoặc mã nghiên cứu" aria-label="Tìm hồ sơ" style="margin-bottom:20px">') +
    '<div id="patientData">' +
    loading() +
    "</div>";
  const cleanups = [];
  const pageSize = 50;
  let timer, page = 1, serial = 0, controller;

  const load = async () => {
    if (!root.isConnected) return;
    const requestId = ++serial;
    controller?.abort();
    controller = new AbortController();
    const q = ($("#pidSearch", root)?.value || "").trim();
    cleanups.splice(0).forEach((fn) => fn?.());
    try {
      const search = q || "";
      const { items: rows, total } = await getCasesPage(
        directoryHistory
          ? { patient_directory_id: directoryId }
          : pid && !search
          ? { patient_id: pid }
          : search
            ? { search }
            : {},
        {
          signal: controller.signal,
          limit: pageSize,
          offset: (page - 1) * pageSize,
        },
      );
      if (!root.isConnected || requestId !== serial) return;
      const grouped = rows.reduce((map, c) => {
        const key = c.patient_directory_id
          ? `directory:${c.patient_directory_id}`
          : c.patient_id
            ? `research:${c.patient_id}`
            : `study:${c.study_id}`;
        const entry = map.get(key) || { label: nhanBanGhiBenhNhan(c), items: [], needsIdentityNotice: false };
        entry.needsIdentityNotice ||= Boolean(
          c.patient_linked && !c.patient_directory_id && !c.patient_id && !c.patient_name,
        );
        entry.items.push(c);
        map.set(key, entry);
        return map;
      }, new Map());
      const entries = [...grouped.values()];
      $("#patientData", root).innerHTML = rows.length
        ? entries
            .map(
              ({ label: nhan, items, needsIdentityNotice }, index) =>
                `<section class="panel" style="margin-bottom:20px"><div class="panel-head"><h2>${esc(nhan)}</h2><span class="badge">${items.length} lượt trên trang</span></div><div class="panel-body">${needsIdentityNotice ? '<p class="muted">Mã định danh chưa thể hiển thị; lịch sử chưa được gộp tự động.</p>' : ""}<ol class="timeline">${items.map((c) => `<li><div class="timeline-item"><div class="timeline-meta"><strong>${esc(c.visit_no || "Chưa cấp")}</strong><small>${esc(c.study_date)}</small>${badge(c.exam_status)}</div><div class="actions">${c.exam_status === "COMPLETED" ? `<a class="btn small" href="#report/${c.study_id}">Xem phiếu</a>` : ""}<a class="btn small" href="#viewer/${c.study_id}">Mở ảnh</a></div></div></li>`).join("")}</ol>${items.length >= 2 ? `<details data-comparison="${index}"><summary>So sánh hai lần khám</summary><div class="comparison-content" style="margin-top:20px"></div></details>` : '<p class="muted">Cần ít nhất hai lần khám để so sánh.</p>'}</div></section>`,
            )
            .join("")
        : empty("Chưa có ca khám phù hợp", directoryHistory ? "" : "Thử mã hồ sơ cơ sở hoặc mã nghiên cứu khác.");
      if (total > pageSize) {
        $("#patientData", root).insertAdjacentHTML(
          "beforeend",
          `<div class="pagination"><span>${total} lượt khám · Trang ${page}/${Math.ceil(total / pageSize)}</span><div class="actions"><button class="btn" id="patientPrev" ${page <= 1 ? "disabled" : ""}>Trước</button><button class="btn" id="patientNext" ${page * pageSize >= total ? "disabled" : ""}>Sau</button></div></div>`,
        );
        $("#patientPrev", root).onclick = () => {
          page--;
          load();
        };
        $("#patientNext", root).onclick = () => {
          page++;
          load();
        };
      }
      $$("[data-comparison]", root).forEach((detail) =>
        detail.addEventListener("toggle", async () => {
          if (!detail.open || detail.dataset.loaded) return;
          detail.dataset.loaded = "true";
          const cleanup = await renderComparison(
            detail.querySelector(".comparison-content"),
            entries[Number(detail.dataset.comparison)].items,
          );
          if (detail.isConnected) {
            if (cleanup) cleanups.push(cleanup);
          } else cleanup?.();
        }),
      );
    } catch (e) {
      if (e.name === "AbortError" || requestId !== serial) return;
      if (root.isConnected) {
        $("#patientData", root).innerHTML = errorBox(e.message);
        $("[data-action=retry]", root).onclick = () => load();
      }
    }
  };

  const searchInput = $("#pidSearch", root);
  if (searchInput) searchInput.oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      page = 1;
      load();
    }, 250);
  };
  await load();

  return () => {
    clearTimeout(timer);
    controller?.abort();
    cleanups.splice(0).forEach((fn) => fn?.());
  };
}
