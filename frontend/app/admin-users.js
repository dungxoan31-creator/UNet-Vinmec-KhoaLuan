import { state, role } from "./state.js";
import { request } from "./api.js";
import {
  $,
  $$,
  esc,
  button,
  empty,
  loading,
  modal,
  toast,
  xacNhanHanhDong,
} from "./ui.js";

export async function hienThiDanhSachNguoiDung(target) {
  let pendingLinks;
  let pendingUserIds = new Set();
  let refreshingPendingLinks = false;
  const approvingLinks = new Set();
  const [, danhSachCoSo, phanHoiKhoaPhong] = await Promise.all([
    fetchPendingLinks(),
    request("/api/v1/facilities").catch(() => []),
    request("/api/admin/departments").catch(() => []),
  ]);

  const departments = Array.isArray(phanHoiKhoaPhong) ? phanHoiKhoaPhong : (phanHoiKhoaPhong?.items || []);
  const facilityNames = new Map(danhSachCoSo.map((coSo) => [coSo.id, coSo.name]));
  const isGlobalAdmin = state.user?.is_global_admin === true;
  const reload = () => window.dispatchEvent(new CustomEvent("ova:rerender"));

  async function fetchPendingLinks() {
    try {
      pendingLinks = await request("/api/admin/google/links");
      pendingUserIds = new Set(pendingLinks.map((link) => String(link.user_id)));
    } catch {
      pendingLinks = null;
    }
  }

  function departmentNames(facilityId) {
    return [...new Set(departments
      .filter((department) => !facilityId || department.facility_id === facilityId)
      .map((department) => department.name).filter(Boolean))];
  }

  function bindDepartmentField(dialog, facilityId, current = "") {
    const department = $('select[name="department"]', dialog);
    const facility = $('[name="facility_id"]', dialog);
    const populate = (id, selected) => {
      const names = id ? departmentNames(id) : [];
      const placeholder = id && !names.length ? "Cơ sở chưa có khoa / phòng ban" : "Chọn khoa / phòng ban";
      department.innerHTML = `<option value="">${placeholder}</option>` +
        names.map((name) => `<option value="${esc(name)}">${esc(name)}</option>`).join("");
      department.value = departments.find((item) =>
        item.facility_id === id && [item.name, item.code, item.id].includes(selected)
      )?.name || "";
      department.disabled = !id;
    };
    populate(facility?.value || facilityId, current);
    if (facility?.tagName === "SELECT") facility.onchange = () => populate(facility.value, "");
  }

  const departmentField = '<label class="field">Khoa / Phòng ban<select name="department"></select></label>';

  // Pagination & Filter state
  let query = "";
  let filterDept = "";
  let filterFacility = "";
  let filterRole = "";
  let filterStatus = "";
  let sortBy = "created_at";
  let sortOrder = "desc";
  let page = 1;
  let pageSize = 10;
  let total = 0;
  let totalPages = 1;
  let rows = [];
  let isFetching = false;
  let searchTimer = null;

  function sortIcon(field) {
    if (sortBy !== field) return '<span style="opacity:0.3; font-size:10px;">▲▼</span>';
    return sortOrder === "asc" ? '<span style="color:var(--primary); font-size:11px;">▲</span>' : '<span style="color:var(--primary); font-size:11px;">▼</span>';
  }

  async function fetchUsers() {
    isFetching = true;
    try {
      const params = new URLSearchParams({
        page: String(page),
        page_size: String(pageSize),
        sort_by: sortBy,
        sort_order: sortOrder,
      });
      if (query.trim()) params.set("q", query.trim());
      if (filterDept) params.set("department", filterDept);
      if (filterFacility) params.set("facility_id", filterFacility);
      if (filterRole) params.set("role", filterRole);
      if (filterStatus) params.set("status", filterStatus);

      const res = await request(`/api/auth/users?${params.toString()}`);
      if (Array.isArray(res)) {
        rows = res;
        total = res.length;
        totalPages = Math.max(1, Math.ceil(total / pageSize));
      } else {
        rows = res.items || [];
        total = res.total || 0;
        totalPages = res.total_pages || Math.max(1, Math.ceil(total / pageSize));
        page = res.page || page;
      }
    } catch (err) {
      toast(err.message || "Không thể tải danh sách tài khoản", true);
      rows = [];
      total = 0;
      totalPages = 1;
    } finally {
      isFetching = false;
    }
  }

  function renderTableRows() {
    if (isFetching) {
      return `<tr><td colspan="8" style="text-align:center; padding: 24px;">${loading()}</td></tr>`;
    }
    if (!rows.length) {
      return `<tr><td colspan="8" style="text-align:center; padding: 24px;">${empty("Không tìm thấy tài khoản phù hợp")}</td></tr>`;
    }

    return rows
      .map((nguoiDung) => {
        const roleText = role(nguoiDung) || "Chưa xác định";
        const pendingLink = pendingUserIds.has(String(nguoiDung.id));
        const accountStatus = !nguoiDung.is_active
          ? "Đã khóa"
          : nguoiDung.email_verified
            ? "Hoạt động"
            : "Chưa kích hoạt";
        const statusBadgeClass = !nguoiDung.is_active ? "danger" : nguoiDung.email_verified ? "success" : "warning";
        const accountReason = pendingLink ? "Yêu cầu liên kết Google đang chờ duyệt" :
          !nguoiDung.email_verified ? "Chưa xác minh email" : "";
        const googleStatus = nguoiDung.google_linked ? "Đã liên kết" : "Chưa liên kết";
        const facilityDisplay = facilityNames.get(nguoiDung.facility_id) || nguoiDung.facility_id || "Toàn hệ thống";

        return `<tr data-user-row="${esc(nguoiDung.id)}">
          <td><strong style="color:var(--text);">${esc(nguoiDung.email || "—")}</strong></td>
          <td>${esc(nguoiDung.full_name || "—")}</td>
          <td><span class="badge">${esc(roleText)}</span></td>
          <td>${esc(nguoiDung.department || "Chưa phân khoa")}</td>
          <td>${esc(facilityDisplay)}</td>
          <td><span class="badge ${statusBadgeClass}" title="${esc(accountReason)}">${esc(accountStatus)}</span></td>
          <td><span class="badge ${nguoiDung.google_linked ? "success" : "secondary"}">${esc(googleStatus)}</span></td>
          <td>
            <div class="actions" style="display:flex; gap:4px; flex-wrap:nowrap;">
              <button class="btn small" data-edit="${esc(nguoiDung.id)}">Sửa</button>
              <button class="btn small" data-lock="${esc(nguoiDung.id)}">${nguoiDung.is_active ? "Khóa" : "Mở khóa"}</button>
              ${nguoiDung.id !== state.user?.id ? `<button class="btn small danger" data-delete="${esc(nguoiDung.id)}">Xóa</button>` : ""}
            </div>
          </td>
        </tr>`;
      })
      .join("");
  }

  function renderPendingLinks() {
    let content;
    if (!pendingLinks) {
      content = '<p class="banner danger" role="alert">Không tải được yêu cầu đăng nhập.</p>';
    } else if (!pendingLinks.length) {
      content = '<p class="muted" role="status">Không có yêu cầu chờ duyệt.</p>';
    } else {
      content = `<p role="status">${pendingLinks.length} yêu cầu chờ duyệt</p>
        <div class="table-wrap" role="region" aria-label="Danh sách yêu cầu chờ duyệt" tabindex="0">
          <table><thead><tr><th>Họ tên</th><th>Email Google</th><th>Thời điểm gửi</th><th>Thao tác</th></tr></thead><tbody>
            ${pendingLinks.map((link) => `<tr>
              <td>${esc(link.full_name || "—")}</td><td>${esc(link.email)}</td><td>${esc(link.created_at || "—")}</td>
              <td>${link.requires_provisioning
                ? `<button type="button" class="btn small primary" data-provision-link="${esc(link.id)}">Duyệt</button>`
                : `<button type="button" class="btn small primary" data-approve-link="${esc(link.id)}"${approvingLinks.has(String(link.id)) ? " disabled" : ""}>Duyệt</button>`}</td>
            </tr>`).join("")}
          </tbody></table>
        </div>`;
    }
    return `<section class="panel" aria-labelledby="firstLoginRequestsTitle" style="margin-bottom:12px;">
      <div class="panel-head">
        <h2 id="firstLoginRequestsTitle">Duyệt yêu cầu đăng nhập lần đầu</h2>
        <button type="button" class="btn small" data-refresh-pending-links aria-disabled="${refreshingPendingLinks}">Làm mới</button>
      </div>
      <div class="panel-body">${content}</div>
    </section>`;
  }

  function draw() {
    target.innerHTML = `
      ${renderPendingLinks()}
      <div class="filters admin-users-filters" style="display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-bottom:12px;">
        <input id="userSearch" type="search" value="${esc(query)}" placeholder="Tìm theo email hoặc họ tên" aria-label="Tìm tài khoản" style="min-width:200px; flex:1;">
        <select id="userDeptFilter" aria-label="Lọc theo khoa" style="max-width:180px;">
          <option value="">Tất cả khoa</option>
          ${departmentNames(filterFacility).map((name) => `<option value="${esc(name)}"${name === filterDept ? " selected" : ""}>${esc(name)}</option>`).join("")}
        </select>
        <select id="userFacilityFilter" aria-label="Lọc theo cơ sở" style="max-width:170px;">
          <option value="">Tất cả cơ sở</option>
          ${danhSachCoSo.map((f) => `<option value="${esc(f.id)}"${f.id === filterFacility ? " selected" : ""}>${esc(f.name)}</option>`).join("")}
        </select>
        <select id="userRoleFilter" aria-label="Lọc theo vai trò" style="max-width:140px;">
          <option value="">Tất cả vai trò</option>
          <option value="DOCTOR"${filterRole === "DOCTOR" ? " selected" : ""}>Bác sĩ</option>
          <option value="ADMIN"${filterRole === "ADMIN" ? " selected" : ""}>Quản trị viên</option>
        </select>
        <select id="userStatusFilter" aria-label="Lọc theo trạng thái" style="max-width:160px;">
          <option value="">Tất cả trạng thái</option>
          <option value="ACTIVE"${filterStatus === "ACTIVE" ? " selected" : ""}>Hoạt động</option>
          <option value="LOCKED"${filterStatus === "LOCKED" ? " selected" : ""}>Đã khóa</option>
          <option value="INACTIVE"${filterStatus === "INACTIVE" ? " selected" : ""}>Chưa kích hoạt</option>
        </select>
        <button id="userResetFilters" class="btn" type="button" title="Đặt lại bộ lọc">Đặt lại</button>
        ${button("Cấp tài khoản bác sĩ", "add-user", "primary")}
      </div>

      <div class="banner info" role="note">Nhấn Sửa thông tin để cập nhật họ tên và khoa. Chỉ quản trị viên toàn cục được thay đổi cơ sở của tài khoản.</div>

      <section class="panel">
        <p class="admin-users-scroll-hint" id="adminUsersScrollHint">Cuộn ngang để xem trạng thái và thao tác.</p>
        <div class="table-wrap admin-users-table" role="region" aria-label="Danh sách người dùng" aria-describedby="adminUsersScrollHint" tabindex="0">
          <table>
            <thead>
              <tr>
                <th class="sortable" data-sort="email" style="cursor:pointer;" title="Nhấn để sắp xếp theo Email">Email ${sortIcon("email")}</th>
                <th class="sortable" data-sort="full_name" style="cursor:pointer;" title="Nhấn để sắp xếp theo Họ tên">Họ tên ${sortIcon("full_name")}</th>
                <th class="sortable" data-sort="role" style="cursor:pointer;" title="Nhấn để sắp xếp theo Vai trò">Vai trò ${sortIcon("role")}</th>
                <th class="sortable" data-sort="department" style="cursor:pointer;" title="Nhấn để sắp xếp theo Khoa">Khoa ${sortIcon("department")}</th>
                <th class="sortable" data-sort="facility_id" style="cursor:pointer;" title="Nhấn để sắp xếp theo Cơ sở">Cơ sở ${sortIcon("facility_id")}</th>
                <th class="sortable" data-sort="status" style="cursor:pointer;" title="Nhấn để sắp xếp theo Trạng thái">Trạng thái ${sortIcon("status")}</th>
                <th>Liên kết Google</th>
                <th>Thao tác</th>
              </tr>
            </thead>
            <tbody id="userTableBody">
              ${renderTableRows()}
            </tbody>
          </table>
        </div>

        <div class="pagination admin-users-pagination" style="display:flex; justify-content:space-between; align-items:center; padding:12px 16px; border-top:1px solid var(--border); flex-wrap:wrap; gap:8px;">
          <div class="pagination-info" style="font-size:13px; color:var(--muted);">
            <span>Hiển thị ${total === 0 ? 0 : (page - 1) * pageSize + 1}–${Math.min(page * pageSize, total)} trong tổng số <strong>${total.toLocaleString("vi-VN")}</strong> tài khoản</span>
            <span style="margin-left:16px;">
              Dòng/trang:
              <select id="userPageSize" aria-label="Số dòng mỗi trang" style="margin-left:4px; padding:2px 6px;">
                <option value="10"${pageSize === 10 ? " selected" : ""}>10</option>
                <option value="25"${pageSize === 25 ? " selected" : ""}>25</option>
                <option value="50"${pageSize === 50 ? " selected" : ""}>50</option>
                <option value="100"${pageSize === 100 ? " selected" : ""}>100</option>
              </select>
            </span>
          </div>
          <div class="actions" style="display:flex; gap:4px; align-items:center;">
            <button id="userFirstPage" class="btn small" ${page <= 1 ? "disabled" : ""} title="Trang đầu">« Đầu</button>
            <button id="userPrevPage" class="btn small" ${page <= 1 ? "disabled" : ""} title="Trang trước">‹ Trước</button>
            <span style="font-size:13px; font-weight:600; margin:0 6px;">Trang ${page} / ${Math.max(1, totalPages)}</span>
            <button id="userNextPage" class="btn small" ${page >= totalPages ? "disabled" : ""} title="Trang sau">Sau ›</button>
            <button id="userLastPage" class="btn small" ${page >= totalPages ? "disabled" : ""} title="Trang cuối">Cuối »</button>
          </div>
        </div>
      </section>
    `;

    bindEvents();
  }

  function bindEvents() {
    // Search input (debounced)
    const searchInput = $("#userSearch", target);
    if (searchInput) {
      searchInput.oninput = (event) => {
        query = event.target.value;
        clearTimeout(searchTimer);
        searchTimer = setTimeout(async () => {
          page = 1;
          await fetchUsers();
          draw();
          const freshInput = $("#userSearch", target);
          if (freshInput) {
            freshInput.focus();
            freshInput.setSelectionRange(query.length, query.length);
          }
        }, 250);
      };
    }

    // Dropdown filters
    const deptSelect = $("#userDeptFilter", target);
    if (deptSelect) {
      deptSelect.onchange = async (e) => {
        filterDept = e.target.value;
        page = 1;
        await fetchUsers();
        draw();
      };
    }

    const facSelect = $("#userFacilityFilter", target);
    if (facSelect) {
      facSelect.onchange = async (e) => {
        filterFacility = e.target.value;
        if (!departmentNames(filterFacility).includes(filterDept)) filterDept = "";
        page = 1;
        await fetchUsers();
        draw();
      };
    }

    const roleSelect = $("#userRoleFilter", target);
    if (roleSelect) {
      roleSelect.onchange = async (e) => {
        filterRole = e.target.value;
        page = 1;
        await fetchUsers();
        draw();
      };
    }

    const statusSelect = $("#userStatusFilter", target);
    if (statusSelect) {
      statusSelect.onchange = async (e) => {
        filterStatus = e.target.value;
        page = 1;
        await fetchUsers();
        draw();
      };
    }

    const resetBtn = $("#userResetFilters", target);
    if (resetBtn) {
      resetBtn.onclick = async () => {
        query = "";
        filterDept = "";
        filterFacility = "";
        filterRole = "";
        filterStatus = "";
        sortBy = "created_at";
        sortOrder = "desc";
        page = 1;
        await fetchUsers();
        draw();
      };
    }

    // Table Header Sorting
    $$("th.sortable", target).forEach((th) => {
      th.onclick = async () => {
        const field = th.dataset.sort;
        if (sortBy === field) {
          sortOrder = sortOrder === "asc" ? "desc" : "asc";
        } else {
          sortBy = field;
          sortOrder = "asc";
        }
        page = 1;
        await fetchUsers();
        draw();
      };
    });

    // Pagination controls
    const pageSizeSelect = $("#userPageSize", target);
    if (pageSizeSelect) {
      pageSizeSelect.onchange = async (e) => {
        pageSize = parseInt(e.target.value, 10) || 10;
        page = 1;
        await fetchUsers();
        draw();
      };
    }

    const firstBtn = $("#userFirstPage", target);
    if (firstBtn) {
      firstBtn.onclick = async () => {
        if (page > 1) {
          page = 1;
          await fetchUsers();
          draw();
        }
      };
    }

    const prevBtn = $("#userPrevPage", target);
    if (prevBtn) {
      prevBtn.onclick = async () => {
        if (page > 1) {
          page--;
          await fetchUsers();
          draw();
        }
      };
    }

    const nextBtn = $("#userNextPage", target);
    if (nextBtn) {
      nextBtn.onclick = async () => {
        if (page < totalPages) {
          page++;
          await fetchUsers();
          draw();
        }
      };
    }

    const lastBtn = $("#userLastPage", target);
    if (lastBtn) {
      lastBtn.onclick = async () => {
        if (page < totalPages) {
          page = totalPages;
          await fetchUsers();
          draw();
        }
      };
    }

    // Action buttons
    const addUserBtn = $("[data-action=add-user]", target);
    if (addUserBtn) addUserBtn.onclick = () => addUser();

    $$("[data-edit]", target).forEach((node) => {
      node.onclick = () => editUser(rows.find((user) => String(user.id) === node.dataset.edit));
    });

    const refreshLinks = $("[data-refresh-pending-links]", target);
    refreshLinks.onclick = async () => {
      if (refreshingPendingLinks) return;
      refreshingPendingLinks = true;
      refreshLinks.setAttribute("aria-disabled", "true");
      await fetchPendingLinks();
      refreshingPendingLinks = false;
      const restoreFocus = document.activeElement?.hasAttribute("data-refresh-pending-links");
      draw();
      if (restoreFocus) $("[data-refresh-pending-links]", target).focus();
    };

    $$("[data-approve-link]", target).forEach((node) => {
      node.onclick = () => approveLink(node);
    });
    $$("[data-provision-link]", target).forEach((node) => {
      node.onclick = () => {
        const link = pendingLinks?.find((entry) => String(entry.id) === node.dataset.provisionLink);
        if (link) addUser(link);
      };
    });

    $$("[data-lock]", target).forEach((node) => {
      node.onclick = () =>
        changeUser(
          node,
          rows.find((nguoiDung) => String(nguoiDung.id) === node.dataset.lock),
          "lock",
        );
    });

    $$("[data-delete]", target).forEach((node) => {
      node.onclick = () =>
        changeUser(
          node,
          rows.find((nguoiDung) => String(nguoiDung.id) === node.dataset.delete),
          "delete",
        );
    });
  }

  function editUser(user) {
    if (!user) return;
    const canChangeFacility = isGlobalAdmin;
    const facilities = danhSachCoSo.filter((facility) => facility.is_active !== false);
    const facilityField = canChangeFacility
      ? `<label class="field"><span>Cơ sở${user.is_global_admin ? "" : ' <span class="required-mark" aria-hidden="true">*</span>'}</span><select name="facility_id" ${user.is_global_admin ? "" : "required"}><option value="">${user.is_global_admin ? "Toàn hệ thống" : "Chọn cơ sở"}</option>${facilities.map((facility) => `<option value="${esc(facility.id)}" ${facility.id === user.facility_id ? "selected" : ""}>${esc(facility.name)}</option>`).join("")}</select></label><p class="small muted">${user.is_global_admin ? "Chọn cơ sở công tác. Tài khoản vẫn giữ quyền quản trị toàn hệ thống." : "Khi chuyển cơ sở, người dùng cần đăng nhập lại. Dữ liệu ca khám vẫn thuộc cơ sở ban đầu."}</p>`
      : `<label class="field"><span>Cơ sở</span><input value="${esc(facilityNames.get(user.facility_id) || user.facility_id || "Toàn hệ thống")}" readonly></label><p class="small muted">${user.is_global_admin ? "Quản trị viên toàn cục giữ phạm vi toàn hệ thống." : "Chỉ quản trị viên toàn cục được thay đổi cơ sở."}</p>`;

    const dialog = modal(
      "Sửa thông tin người dùng",
      `<p class="small muted">${esc(user.email || user.id)}</p><label class="field"><span>Họ và tên <span class="required-mark" aria-hidden="true">*</span></span><input name="full_name" value="${esc(user.full_name || "")}" required maxlength="100" autocomplete="name"></label>${facilityField}${departmentField}<div class="actions"><button class="btn" type="button" value="cancel">Hủy</button><button class="btn primary" type="submit">Lưu thay đổi</button></div>`,
      async (event, dialog) => {
        const submit = event.submitter;
        if (submit.disabled) return;
        submit.disabled = true;
        try {
          const body = Object.fromEntries(new FormData(event.target));
          for (const key of Object.keys(body)) body[key] = body[key].trim();
          if (!body.full_name || (canChangeFacility && !user.is_global_admin && !body.facility_id))
            throw Error("Nhập họ tên và chọn cơ sở.");
          if (canChangeFacility && !body.facility_id) body.facility_id = null;
          if (body.facility_id === (user.facility_id || null)) delete body.facility_id;
          if (body.department === (user.department || "")) delete body.department;
          await request(`/api/admin/users/${encodeURIComponent(user.id)}`, { method: "PATCH", body });
          if (user.id === state.user?.id) Object.assign(state.user, body);
          dialog.close();
          toast("Đã cập nhật thông tin người dùng.");
          await fetchUsers();
          draw();
        } catch (error) {
          toast(error.message, true);
        } finally {
          submit.disabled = false;
        }
      },
    );
    bindDepartmentField(dialog, user.facility_id, user.department);
  }

  function addUser(link = null) {
    const email = link?.email || "";
    const facilityField = isGlobalAdmin
      ? `<label class="field"><span>Cơ sở <span class="required-mark" aria-hidden="true">*</span></span><select name="facility_id" required>${danhSachCoSo.map((coSo) => `<option value="${esc(coSo.id)}">${esc(coSo.name)} · ${esc(coSo.facility_code)}</option>`).join("")}</select></label>`
      : `<input type="hidden" name="facility_id" value="${esc(state.user?.facility_id || "")}"><p class="small muted">Tài khoản sẽ thuộc cơ sở hiện tại.</p>`;

    const dialog = modal(
      link ? "Duyệt yêu cầu đăng nhập" : "Cấp tài khoản bác sĩ",
      `<label class="field"><span>Email công tác <span class="required-mark" aria-hidden="true">*</span></span><input name="email" type="email" autocomplete="email" value="${esc(email)}" ${link ? "readonly" : ""} required maxlength="255"></label><label class="field"><span>Họ và tên <span class="required-mark" aria-hidden="true">*</span></span><input name="full_name" autocomplete="name" required maxlength="100"></label>${facilityField}${departmentField}
      ${link ? "" : '<p class="small muted">Lần đăng nhập Google đầu tiên cần được quản trị viên duyệt.</p>'}
      <button class="btn primary" type="submit" ${isGlobalAdmin && !danhSachCoSo.length ? "disabled" : ""}>${link ? "Duyệt" : "Cấp tài khoản"}</button>`,
      async (event, currentDialog) => {
        const submit = event.submitter;
        if (submit.disabled) return;
        submit.disabled = true;
        try {
          const body = Object.fromEntries(new FormData(event.target));
          for (const key of Object.keys(body)) body[key] = body[key].trim();
          if (!body.email || !body.full_name || !body.department || !body.facility_id)
            throw Error("Nhập email, họ tên, khoa và cơ sở.");
          if (link) body.pending_google_link_id = link.id;
          await request("/api/admin/users", { method: "POST", body });
          currentDialog.close();
          toast(link ? "Đã cấp tài khoản và duyệt yêu cầu đăng nhập." : "Đã cấp tài khoản bác sĩ.");
          await Promise.all([fetchUsers(), fetchPendingLinks()]);
          draw();
        } catch (error) {
          toast(error.message, true);
        } finally {
          submit.disabled = false;
        }
      },
    );
    bindDepartmentField(dialog, state.user?.facility_id);
    $('select[name="department"]', dialog).required = true;
    return dialog;
  }

  async function approveLink(node) {
    const id = node.dataset.approveLink;
    const link = pendingLinks?.find((entry) => String(entry.id) === id);
    if (!link || approvingLinks.has(id)) return;
    approvingLinks.add(id);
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
      approvingLinks.delete(id);
      const currentButton = $$("[data-approve-link]", target).find((button) => button.dataset.approveLink === id);
      if (currentButton) currentButton.disabled = false;
    }
  }

  async function changeUser(node, nguoiDung, action) {
    if (!nguoiDung) return;
    if (nguoiDung.id === state.user?.id)
      return toast("Không thể khóa hoặc xóa tài khoản đang sử dụng.", true);
    const message = action === "delete" ? "Xóa người dùng?" : "Thay đổi trạng thái tài khoản?";
    const details = action === "delete"
      ? "Tài khoản có lịch sử hoặc dữ liệu liên quan có thể bị từ chối xóa."
      : nguoiDung.email;
    if (!(await xacNhanHanhDong(message, details))) return;
    node.disabled = true;
    try {
      await request(
        `/api/admin/users/${encodeURIComponent(nguoiDung.id)}`,
        action === "delete"
          ? { method: "DELETE" }
          : { method: "PATCH", body: { is_active: !nguoiDung.is_active } },
      );
      toast("Đã cập nhật tài khoản.");
      await fetchUsers();
      draw();
    } catch (error) {
      toast(error.message, true);
      node.disabled = false;
    }
  }

  // Initial load
  await fetchUsers();
  draw();
}
