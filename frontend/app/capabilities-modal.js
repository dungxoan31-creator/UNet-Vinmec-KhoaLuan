// Extensible Multi-Task Architecture & Capability Matrix Modal
// Displays Active, Research, and Roadmap modules with medical and technical citations.

import { request } from "./api.js";
import { modal, esc, icon } from "./ui.js";

export async function showCapabilitiesModal() {
  const loadingModal = modal(
    "Ma trận Năng lực & Kiến trúc Mở rộng",
    `<div style="padding:24px; text-align:center;">
      <p>Đang tải dữ liệu năng lực hệ thống từ Task Router...</p>
    </div>`
  );

  let data;
  try {
    data = await request("/api/v1/system/capabilities");
  } catch (err) {
    try {
      data = await request("/api/system/capabilities");
    } catch {
      data = null;
    }
  }

  if (!data || !data.capabilities) {
    loadingModal.querySelector(".dialog-body").innerHTML = `
      <div style="padding:16px; color:var(--text-danger, #ef4444);">
        <p>Không thể kết nối đến Task Router. Vui lòng kiểm tra trạng thái máy chủ.</p>
      </div>`;
    return;
  }

  const { summary, capabilities, scientific_references } = data;

  const statusBadge = (status) => {
    switch (status) {
      case "ACTIVE":
        return `<span style="display:inline-block; padding:3px 8px; border-radius:12px; font-size:11px; font-weight:700; background:#059669; color:#ffffff;">ACTIVE (Hoạt động)</span>`;
      case "RESEARCH":
        return `<span style="display:inline-block; padding:3px 8px; border-radius:12px; font-size:11px; font-weight:700; background:#d97706; color:#ffffff;">RESEARCH (Nghiên cứu)</span>`;
      case "ROADMAP":
        return `<span style="display:inline-block; padding:3px 8px; border-radius:12px; font-size:11px; font-weight:700; background:#2563eb; color:#ffffff;">ROADMAP (Lộ trình)</span>`;
      default:
        return `<span style="display:inline-block; padding:3px 8px; border-radius:12px; font-size:11px; font-weight:700; background:#6b7280; color:#ffffff;">${esc(status)}</span>`;
    }
  };

  const renderTableRows = (items) => items.map((c) => `
    <tr style="border-bottom: 1px solid var(--border-color, #334155);">
      <td style="padding:12px 8px; vertical-align:top;">
        <strong style="color:var(--text-primary, #f8fafc); display:block; font-size:13px;">${esc(c.name_vi)}</strong>
        <span style="font-size:11px; color:var(--text-muted, #94a3b8);">${esc(c.name)}</span>
      </td>
      <td style="padding:12px 8px; vertical-align:top; text-align:center;">
        ${statusBadge(c.status)}
      </td>
      <td style="padding:12px 8px; vertical-align:top; font-size:12px;">
        <div style="margin-bottom:4px;"><strong>Mô hình:</strong> ${esc(c.model_architecture || "Chưa tích hợp (Quy hoạch tương lai)")}</div>
        <div style="margin-bottom:4px; color:var(--text-muted, #94a3b8);">${esc(c.description)}</div>
        <div style="font-size:11px; color:#eab308; background:rgba(234,179,8,0.1); padding:4px 6px; border-radius:4px; margin-top:4px;">
          ⚠️ <strong>Giới hạn:</strong> ${esc(c.limitations_disclaimer)}
        </div>
      </td>
    </tr>
  `).join("");

  const activeItems = capabilities.filter((c) => c.status === "ACTIVE" || c.status === "RESEARCH");
  const roadmapItems = capabilities.filter((c) => c.status === "ROADMAP");

  const refs = scientific_references.map((r, i) => `
    <li style="margin-bottom:6px; font-size:11px; color:var(--text-muted, #94a3b8); line-height:1.4;">
      <strong>[${i + 1}] ${esc(r.authors)} (${esc(r.year)}).</strong> <em>${esc(r.title)}</em>. ${esc(r.journal || r.source || r.publisher || "")}.
    </li>
  `).join("");

  loadingModal.querySelector(".dialog-body").innerHTML = `
    <div style="max-height:75vh; overflow-y:auto; padding:4px 8px;">
      <!-- Stats summary banner -->
      <div style="display:grid; grid-template-columns:repeat(4, 1fr); gap:10px; margin-bottom:16px;">
        <div style="background:var(--card-bg, #1e293b); padding:10px; border-radius:8px; text-align:center; border:1px solid var(--border-color, #334155);">
          <div style="font-size:18px; font-weight:700; color:var(--text-primary, #f8fafc);">${summary.total_tasks}</div>
          <div style="font-size:11px; color:var(--text-muted, #94a3b8);">Tổng bài toán</div>
        </div>
        <div style="background:rgba(5,150,105,0.15); padding:10px; border-radius:8px; text-align:center; border:1px solid #059669;">
          <div style="font-size:18px; font-weight:700; color:#10b981;">${summary.active_tasks}</div>
          <div style="font-size:11px; color:#10b981;">Đang hoạt động</div>
        </div>
        <div style="background:rgba(217,119,6,0.15); padding:10px; border-radius:8px; text-align:center; border:1px solid #d97706;">
          <div style="font-size:18px; font-weight:700; color:#f59e0b;">${summary.research_tasks}</div>
          <div style="font-size:11px; color:#f59e0b;">Đang nghiên cứu</div>
        </div>
        <div style="background:rgba(37,99,235,0.15); padding:10px; border-radius:8px; text-align:center; border:1px solid #2563eb;">
          <div style="font-size:18px; font-weight:700; color:#60a5fa;">${summary.roadmap_tasks}</div>
          <div style="font-size:11px; color:#60a5fa;">Lộ trình mở rộng</div>
        </div>
      </div>

      <!-- Navigation Tabs: Active vs Roadmap -->
      <div style="display:flex; gap:8px; margin-bottom:12px; border-bottom:1px solid var(--border-color, #334155); padding-bottom:8px;">
        <button type="button" id="tabActiveCapabilities" class="btn" style="background:#059669; color:#ffffff; font-weight:700; font-size:12px; padding:6px 12px; border-radius:6px; border:none; cursor:pointer;">
          Đang hoạt động & Nghiên cứu (${activeItems.length})
        </button>
        <button type="button" id="tabRoadmapCapabilities" class="btn" style="background:var(--card-bg, #1e293b); color:var(--text-muted, #94a3b8); font-weight:600; font-size:12px; padding:6px 12px; border-radius:6px; border:1px solid var(--border-color, #334155); cursor:pointer;">
          Lộ trình mở rộng (${roadmapItems.length})
        </button>
      </div>

      <div id="roadmapNotice" style="display:none; margin-bottom:12px; padding:8px 12px; background:rgba(37,99,235,0.1); border-left:3px solid #2563eb; border-radius:4px; font-size:11px; color:#93c5fd;">
        ℹ️ <strong>Lộ trình nghiên cứu tương lai:</strong> Các mô-đun thuộc nhóm này đang trong giai đoạn nghiên cứu/quy hoạch dữ liệu, chưa khả dụng trong luồng xử lý lâm sàng chính.
      </div>

      <!-- Capabilities Table -->
      <div style="margin-bottom:20px; overflow-x:auto;">
        <table style="width:100%; border-collapse:collapse; font-size:12px;">
          <thead>
            <tr style="border-bottom: 2px solid var(--border-color, #475569); text-align:left;">
              <th style="padding:8px; width:25%;">Bài toán lâm sàng</th>
              <th style="padding:8px; width:20%; text-align:center;">Trạng thái</th>
              <th style="padding:8px; width:55%;">Phương pháp & Giới hạn công bố</th>
            </tr>
          </thead>
          <tbody id="capabilitiesTableBody">
            ${renderTableRows(activeItems)}
          </tbody>
        </table>
      </div>

      <!-- Scientific References -->
      <div style="background:var(--card-bg, #1e293b); padding:12px; border-radius:8px; border:1px solid var(--border-color, #334155); margin-bottom:12px;">
        <h4 style="margin:0 0 8px 0; font-size:12px; font-weight:700; color:var(--text-primary, #f8fafc);">
          Cơ sở Khoa học & Tài liệu Tham khảo Chuẩn Quốc tế:
        </h4>
        <ul style="margin:0; padding-left:16px;">
          ${refs}
        </ul>
      </div>
    </div>
  `;

  // Attach tab switching behavior
  const tabActive = loadingModal.querySelector("#tabActiveCapabilities");
  const tabRoadmap = loadingModal.querySelector("#tabRoadmapCapabilities");
  const tableBody = loadingModal.querySelector("#capabilitiesTableBody");
  const roadmapNotice = loadingModal.querySelector("#roadmapNotice");

  if (tabActive && tabRoadmap && tableBody) {
    tabActive.onclick = () => {
      tabActive.style.background = "#059669";
      tabActive.style.color = "#ffffff";
      tabActive.style.fontWeight = "700";
      tabActive.style.border = "none";

      tabRoadmap.style.background = "var(--card-bg, #1e293b)";
      tabRoadmap.style.color = "var(--text-muted, #94a3b8)";
      tabRoadmap.style.fontWeight = "600";
      tabRoadmap.style.border = "1px solid var(--border-color, #334155)";

      if (roadmapNotice) roadmapNotice.style.display = "none";
      tableBody.innerHTML = renderTableRows(activeItems);
    };

    tabRoadmap.onclick = () => {
      tabRoadmap.style.background = "#2563eb";
      tabRoadmap.style.color = "#ffffff";
      tabRoadmap.style.fontWeight = "700";
      tabRoadmap.style.border = "none";

      tabActive.style.background = "var(--card-bg, #1e293b)";
      tabActive.style.color = "var(--text-muted, #94a3b8)";
      tabActive.style.fontWeight = "600";
      tabActive.style.border = "1px solid var(--border-color, #334155)";

      if (roadmapNotice) roadmapNotice.style.display = "block";
      tableBody.innerHTML = renderTableRows(roadmapItems);
    };
  }
}
