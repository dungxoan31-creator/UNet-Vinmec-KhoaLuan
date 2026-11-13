import { state } from "./state.js";
import { request } from "./api.js";
import {
  $,
  $$,
  esc,
  button,
  empty,
  modal,
  toast,
  confirmAction,
} from "./ui.js";

const roleLabels = { DOCTOR: "Bác sĩ", ADMIN: "Quản trị viên" };

export async function renderUsers(target) {
  const [phanHoiNguoiDung, pendingLinks, danhSachCoSo] = await Promise.all([
    request("/api/auth/users"),
    request("/api/admin/google/links"),
    request("/api/v1/facilities").catch(() => []),
  ]);
  const rows = Array.isArray(phanHoiNguoiDung) ? phanHoiNguoiDung : phanHoiNguoiDung.items;
  const facilityNames = new Map(danhSachCoSo.map((coSo) => [coSo.id, coSo.name]));
  const pendingUserIds = new Set(pendingLinks.map((link) => String(link.user_id)));
  const isGlobalAdmin = state.user?.is_global_admin === true && !state.user?.facility_id;
  const reload = () => window.dispatchEvent(new CustomEvent("ova:rerender"));
  let query = "";

  function draw() {
    const visibleUsers = rows.filter((nguoiDung) =>
      `${nguoiDung.email || ""} ${nguoiDung.full_name || ""}`.toLowerCase().includes(query.toLowerCase()),
    );
    target.innerHTML = `<div class="filters"><input id="userSearch" type="search" value="${esc(query)}" placeholder="Tìm theo email hoặc họ tên" aria-label="Tìm tài khoản"> ${button("Cấp tài khoản bác sĩ", "add-user", "primary")}</div>
      <div class="banner info" role="note">Vai trò và cơ sở hiện chưa thể thay đổi tại đây. Màn hình hỗ trợ cấp tài khoản bác sĩ, duyệt liên kết Google và quản lý trạng thái tài khoản.</div>
      <section class="panel"><div class="panel-head"><h2>Yêu cầu liên kết Google đang chờ</h2></div><div class="panel-body">
        ${pendingLinks.length ? `<div class="table-wrap"><table><thead><tr><th>Bác sĩ</th><th>Email Google</th><th>Ngày yêu cầu</th><th></th></tr></thead><tbody>${pendingLinks.map((link) => `<tr><td>${esc(link.full_name || "Bác sĩ")}</td><td>${esc(link.email)}</td><td>${esc(link.created_at || "—")}</td><td><button class="btn small primary" data-approve-link="${esc(link.id)}">Duyệt liên kết</button></td></tr>`).join("")}</tbody></table></div>` : empty("Không có yêu cầu chờ duyệt")}
      </div></section>
      <section class="panel"><p class="admin-users-scroll-hint" id="adminUsersScrollHint">Cuộn ngang để xem trạng thái và thao tác.</p><div class="table-wrap admin-users-table" role="region" aria-label="Danh sách người dùng" aria-describedby="adminUsersScrollHint" tabindex="0"><table><thead><tr><th>Email</th><th>Họ tên</th><th>Vai trò</th><th>Khoa</th><th>Cơ sở</th><th>Trạng thái</th><th>Liên kết Google</th><th>Thao tác</th></tr></thead><tbody>${visibleUsers
        .map((nguoiDung) => {
          const assignedRoles = Array.isArray(nguoiDung.roles) ? nguoiDung.roles : [nguoiDung.role];
          const roleText = assignedRoles.map((value) => roleLabels[value]).filter(Boolean).join(" · ") || "Chưa xác định";
          const pendingLink = pendingUserIds.has(String(nguoiDung.id));
          const accountStatus = !nguoiDung.is_active
            ? "Đã khóa"
            : pendingLink
              ? "Chờ duyệt Google"
              : nguoiDung.email_verified
                ? "Đang hoạt động"
                : "Chưa xác minh email";
          const googleStatus = nguoiDung.google_linked ? "Đã liên kết" : pendingLink ? "Chờ duyệt" : "Chưa liên kết";
          return `<tr><td>${esc(nguoiDung.email || "—")}</td><td>${esc(nguoiDung.full_name || "—")}</td><td>${esc(roleText)}</td><td>${esc(nguoiDung.department || "Chưa phân khoa")}</td><td>${esc(facilityNames.get(nguoiDung.facility_id) || nguoiDung.facility_id || "Toàn hệ thống")}</td><td>${accountStatus}</td><td>${googleStatus}</td><td><div class="actions"><button class="btn small" data-lock="${esc(nguoiDung.id)}">${nguoiDung.is_active ? "Khóa" : "Mở khóa"}</button>${nguoiDung.id !== state.user.id ? `<button class="btn small danger" data-delete="${esc(nguoiDung.id)}">Xóa</button>` : ""}</div></td></tr>`;
        })
        .join("")}</tbody></table></div>${rows.length ? "" : empty("Chưa có tài khoản")}</section>`;

    $("#userSearch", target).oninput = (event) => {
      query = event.target.value;
      const start = event.target.selectionStart;
      draw();
      const input = $("#userSearch", target);
      input.focus();
      input.setSelectionRange(start, start);
    };
    $("[data-action=add-user]", target).onclick = () => addUser();
    $$('[data-approve-link]', target).forEach((node) => {
      node.onclick = () => approveLink(node);
    });
    $$('[data-lock]', target).forEach((node) => {
      node.onclick = () => changeUser(node, rows.find((nguoiDung) => String(nguoiDung.id) === node.dataset.lock), "lock");
    });
    $$('[data-delete]', target).forEach((node) => {
      node.onclick = () => changeUser(node, rows.find((nguoiDung) => String(nguoiDung.id) === node.dataset.delete), "delete");
    });
  }

  function addUser() {
    const facilityField = isGlobalAdmin
      ? `<label class="field">Cơ sở<select name="facility_id" required>${danhSachCoSo.map((coSo) => `<option value="${esc(coSo.id)}">${esc(coSo.name)} · ${esc(coSo.facility_code)}</option>`).join("")}</select></label>`
      : `<input type="hidden" name="facility_id" value="${esc(state.user?.facility_id || "")}"><p class="small muted">Tài khoản sẽ thuộc cơ sở hiện tại.</p>`;
    const dialog = modal(
      "Cấp tài khoản bác sĩ",
      `<label class="field">Email công tác<input name="email" type="email" autocomplete="email" required maxlength="255"></label><label class="field">Họ và tên<input name="full_name" autocomplete="name" required maxlength="100"></label><label class="field">Khoa / Phòng ban<input name="department" value="Khoa Chẩn đoán Hình ảnh &amp; Sản Phụ khoa" required maxlength="100"></label>${facilityField}<p class="small muted">Bác sĩ đăng nhập bằng Google với email đã được cấp. Tài khoản không có mật khẩu.</p><button class="btn primary" type="submit" ${isGlobalAdmin && !danhSachCoSo.length ? "disabled" : ""}>Cấp tài khoản</button>`,
      async (event, currentDialog) => {
        const submit = event.submitter;
        if (submit.disabled) return;
        submit.disabled = true;
        try {
          const body = Object.fromEntries(new FormData(event.target));
          for (const key of Object.keys(body)) body[key] = body[key].trim();
          if (!body.email || !body.full_name || !body.department || !body.facility_id)
            throw Error("Nhập email, họ tên, khoa và cơ sở.");
          await request("/api/admin/users", { method: "POST", body });
          currentDialog.close();
          toast("Đã cấp tài khoản bác sĩ. Người dùng có thể đăng nhập bằng Google.");
          reload();
        } catch (error) {
          toast(error.message, true);
        } finally {
          submit.disabled = false;
        }
      },
    );
    return dialog;
  }

  async function approveLink(node) {
    const link = pendingLinks.find((entry) => String(entry.id) === node.dataset.approveLink);
    if (!link) return;
    node.disabled = true;
    try {
      await request(`/api/admin/google/links/${encodeURIComponent(link.id)}/approve`, {
        method: "POST",
        body: { user_id: link.user_id },
      });
      toast("Đã duyệt liên kết Google.");
      reload();
    } catch (error) {
      toast(error.message, true);
      node.disabled = false;
    }
  }

  async function changeUser(node, nguoiDung, action) {
    if (!nguoiDung) return;
    if (nguoiDung.id === state.user.id)
      return toast("Không thể khóa hoặc xóa tài khoản đang sử dụng.", true);
    const message = action === "delete" ? "Xóa người dùng?" : "Thay đổi trạng thái tài khoản?";
    const details = action === "delete"
      ? "Tài khoản có lịch sử hoặc dữ liệu liên quan có thể bị từ chối xóa."
      : nguoiDung.email;
    if (!(await confirmAction(message, details))) return;
    node.disabled = true;
    try {
      await request(
        `/api/admin/users/${encodeURIComponent(nguoiDung.id)}`,
        action === "delete"
          ? { method: "DELETE" }
          : { method: "PATCH", body: { is_active: !nguoiDung.is_active } },
      );
      toast("Đã cập nhật tài khoản.");
      reload();
    } catch (error) {
      toast(error.message, true);
      node.disabled = false;
    }
  }

  draw();
}
