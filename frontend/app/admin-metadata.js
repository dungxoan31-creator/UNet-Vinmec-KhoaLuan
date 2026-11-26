import { openCaseAssignment } from "./case-assignment.js";
import { request } from "./api.js";
import { examStatusLabels } from "./i18n.js";

import { $, esc, badge, loading, errorBox, empty, button } from "./ui.js";

const aiReviewLabels = {
  ACCEPTED_RAW: ["Chấp nhận", "success"],
  MODIFIED: ["Đã chỉnh sửa", "warning"],
  REJECTED_ALL: ["Từ chối", "danger"],
  PENDING: ["Chờ đánh giá", "secondary"],
};

function aiReviewDetails(summary = {}, details = []) {
  const reviewed = (summary.ACCEPTED_RAW || 0) + (summary.MODIFIED || 0) + (summary.REJECTED_ALL || 0);
  const total = reviewed + (summary.PENDING || 0);
  if (!total && !summary.EXCLUDED) return '<span class="muted">Chưa có kết quả AI</span>';
  const heading = total ? `Đã đánh giá ${reviewed}/${total} ảnh` : "Ảnh được loại trừ khỏi thống kê";
  const items = details.map(({ laterality, decision }, index) => {
    const side = { L: " (trái)", R: " (phải)" }[laterality] || "";
    const [label, tone] = aiReviewLabels[decision] ?? ["Loại khỏi thống kê", "secondary"];
    return `<li>Ảnh ${index + 1}${side} <span class="badge ${tone}">${label}</span></li>`;
  });
  return `<details><summary>${heading}</summary><ul>${items.join("")}</ul></details>`;
}

export async function hienThiDuLieuMoTa(target) {
  target.innerHTML =
    '<div class="banner info">Quản trị xem thông tin vận hành và phân công bác sĩ trong phạm vi được cấp.</div><div class="filters"><input id="metadataQuery" aria-label="Tìm mã Visit" placeholder="Tìm mã Visit khám">' +
    `<select id="metadataStatus" aria-label="Trạng thái"><option value="">Tất cả</option>${Object.entries(examStatusLabels).map(([value, label]) => `<option value="${value}">${label}</option>`).join("")}</select></div><section class="panel" id="metadataRows"></section>`;
  let page = 1,
    timer;
  const size = 20;
  async function load() {
    const panel = $("#metadataRows", target);
    panel.innerHTML = loading();
    try {
      const q = $("#metadataQuery", target).value;
      const status = $("#metadataStatus", target).value;
      const result = await request(
        "/api/admin/cases?" + new URLSearchParams({ q, page, page_size: size, include_ai_details: true, ...(status ? { exam_status: status } : {}) }),
      );
      if (!Array.isArray(result.items) || !Number.isFinite(result.total))
        throw Error("Metadata chưa đúng contract phân trang.");
      panel.innerHTML = result.items.length
        ? `<div class="table-wrap"><table><thead><tr><th>Mã ca khám</th><th>Bác sĩ phụ trách</th><th>Trạng thái</th><th title="Quyết định của bác sĩ đối với phân đoạn AI mới nhất">Đánh giá kết quả AI</th><th>Khoa</th><th>Thời gian tạo</th><th>Phiên bản</th><th>Thao tác</th></tr></thead><tbody>${result.items.map((c) => `<tr><td class="mono">${esc(c.visit_no || "Chưa cấp")}</td><td>${esc(c.assigned_physician_name || "Chưa phân công")}</td><td>${badge(c.exam_status)}</td><td>${aiReviewDetails(c.ai_review_summary, c.ai_review_details)}</td><td>${esc(c.department || "Chưa được cung cấp")}</td><td>${esc(c.created_at || c.study_date)}</td><td>${esc(c.version ?? "Chưa được cung cấp")}</td><td><div class="actions"><button class="btn small" type="button" data-assign-case="${esc(c.study_id)}">Đổi bác sĩ</button></div></td></tr>`).join("")}</tbody></table></div><div class="pagination"><span>${result.total} ca · trang ${page}</span><div class="actions">${button("Trước", "meta-prev")}${button("Sau", "meta-next")}</div></div>`
        : empty("Không có metadata phù hợp");
      panel.querySelectorAll('[data-assign-case]').forEach(element => {
        element.onclick = () => openCaseAssignment(element.dataset.assignCase, {
          active: () => target.isConnected, onSaved: load, onConflict: load,
        });
      });
      const prev = $("[data-action=meta-prev]", target),
        next = $("[data-action=meta-next]", target);
      if (prev) {
        prev.disabled = page === 1;
        prev.onclick = () => {
          page--;
          load();
        };
        next.disabled = page * size >= result.total;
        next.onclick = () => {
          page++;
          load();
        };
      }
    } catch (e) {
      if (panel.isConnected) {
        panel.innerHTML = errorBox(e.message);
        $("[data-action=retry]", panel).onclick = load;
      }
    }
  }
  $("#metadataQuery", target).oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      page = 1;
      load();
    }, 250);
  };
  $("#metadataStatus", target).onchange = () => {
    clearTimeout(timer);
    page = 1;
    void load();
  };
  await load();
  return () => clearTimeout(timer);
}
