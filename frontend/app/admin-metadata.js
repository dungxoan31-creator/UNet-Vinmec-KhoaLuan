import { openCaseAssignment } from "./case-assignment.js";
import { request } from "./api.js";

import { $, esc, badge, loading, errorBox, empty, button } from "./ui.js";

const aiReviewLabels = [
  ["ACCEPTED_RAW", "Chấp thuận nguyên bản", "success"],
  ["MODIFIED", "Đã chỉnh sửa", "warning"],
  ["REJECTED_ALL", "Từ chối", "danger"],
  ["PENDING", "Chờ rà soát", ""],
  ["EXCLUDED", "Loại khỏi rà soát", ""],
];

function aiReviewBadges(summary = {}) {
  return aiReviewLabels
    .filter(([key]) => summary[key] > 0)
    .map(([key, label, tone]) => `<span class="badge ${tone}">${label} · ${esc(summary[key])} ảnh</span>`)
    .join(" ") || '<span class="muted">Chưa có kết quả AI</span>';
}

export async function hienThiDuLieuMoTa(target) {
  target.innerHTML =
    '<div class="banner info">Quản trị xem thông tin vận hành, mở hồ sơ và phân công bác sĩ trong phạm vi được cấp.</div><div class="filters"><input id="metadataQuery" aria-label="Tìm mã Visit" placeholder="Tìm mã Visit khám"></div><section class="panel" id="metadataRows"></section>';
  let page = 1,
    timer;
  const size = 20;
  async function load() {
    const panel = $("#metadataRows", target);
    panel.innerHTML = loading();
    try {
      const q = $("#metadataQuery", target).value;
      const result = await request(
        "/api/admin/cases?" + new URLSearchParams({ q, page, page_size: size }),
      );
      if (!Array.isArray(result.items) || !Number.isFinite(result.total))
        throw Error("Metadata chưa đúng contract phân trang.");
      panel.innerHTML = result.items.length
        ? `<div class="table-wrap"><table><thead><tr><th>Mã Visit</th><th>Trạng thái</th><th title="Quyết định của bác sĩ đối với phân đoạn AI mới nhất">Phê duyệt AI</th><th>Khoa</th><th>Thời gian tạo</th><th>Phiên bản</th><th>Thao tác</th></tr></thead><tbody>${result.items.map((c) => `<tr><td class="mono">${esc(c.visit_no || "Chưa cấp")}</td><td>${badge(c.status)}</td><td>${aiReviewBadges(c.ai_review_summary)}</td><td>${esc(c.department || "Chưa được cung cấp")}</td><td>${esc(c.created_at || c.study_date)}</td><td>${esc(c.version ?? "Chưa được cung cấp")}</td><td><div class="actions"><a class="btn small" href="#viewer/${encodeURIComponent(c.study_id)}">Xem hồ sơ</a><button class="btn small" type="button" data-assign-case="${esc(c.study_id)}">Sửa</button></div></td></tr>`).join("")}</tbody></table></div><div class="pagination"><span>${result.total} ca · trang ${page}</span><div class="actions">${button("Trước", "meta-prev")}${button("Sau", "meta-next")}</div></div>`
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
  await load();
  return () => clearTimeout(timer);
}
