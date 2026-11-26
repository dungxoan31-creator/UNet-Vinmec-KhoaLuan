import { state } from "./state.js";
import { request } from "./api.js";

import {
  $,
  $$,
  esc,
  button,
  field,
  empty,
  modal,
  toast,
  xacNhanHanhDong,
} from "./ui.js";
export async function hienThiDanhSachKhoaPhong(target) {
  const isGlobalAdmin = state.user?.is_global_admin === true;
  const facilities = await request("/api/v1/facilities");
  if (!target.isConnected) return;

  const ownFacility = facilities.find((facility) => facility.id === state.user?.facility_id);
  let facilityId = ownFacility?.id || (isGlobalAdmin ? facilities[0]?.id : "");
  if (!facilityId) {
    target.innerHTML = empty("Chưa có cơ sở", "Cần một cơ sở đang hoạt động để quản lý khoa và phòng ban.");
    return;
  }

  let version = 0;
  async function load() {
    const requestVersion = ++version;
    const scope = "?facility_id=" + encodeURIComponent(facilityId);
    const rows = await request("/api/admin/departments" + scope);
    if (!target.isConnected || requestVersion !== version) return;

    const location = isGlobalAdmin
      ? `<label class="field">Bệnh viện / Cơ sở<select data-department-facility>${facilities.map((facility) => `<option value="${esc(facility.id)}"${facility.id === facilityId ? " selected" : ""}>${esc(facility.name)}</option>`).join("")}</select></label>`
      : `<p class="muted">${esc(ownFacility.name)}</p>`;
    target.innerHTML = location +
      button("Thêm khoa / phòng", "add-dept", "primary") +
      `<section class="panel" style="margin-top:20px;overflow:visible">${rows.map((d) => `<div class="list-row"><div><strong>${esc(d.name)}</strong><p class="muted">Mã ${esc(d.id)} · ${d.members ?? "—"} thành viên</p></div><div class="actions"><button class="btn small" data-edit-dept="${esc(d.id)}">Chỉnh sửa</button><details class="dropdown" name="admin-dept-actions"><summary class="btn small quiet" title="Thao tác khác" aria-haspopup="menu">⋯</summary><div class="dropdown-menu" role="menu"><button class="btn small danger" role="menuitem" data-delete-dept="${esc(d.id)}" ${d.members ? "disabled" : ""}>Xóa khoa</button></div></details></div></div>`).join("") || empty()}</section>`;

    const closeAllDropdowns = (except) => {
      $$("details.dropdown[open]", target).forEach((details) => {
        if (details !== except) details.removeAttribute("open");
      });
    };

    $$("details.dropdown", target).forEach((details) => {
      details.addEventListener("toggle", () => {
        if (details.open) closeAllDropdowns(details);
      });
    });

    const onDocumentClick = (event) => {
      if (!target.isConnected) {
        document.removeEventListener("click", onDocumentClick);
        return;
      }
      if (!event.target.closest("details.dropdown")) {
        closeAllDropdowns();
      }
    };
    document.addEventListener("click", onDocumentClick);

    const selector = $("[data-department-facility]", target);
    if (selector) selector.onchange = () => {
      facilityId = selector.value;
      $$("[data-action=add-dept], [data-edit-dept], [data-delete-dept]", target).forEach((control) => {
        control.disabled = true;
      });
      load().catch((error) => toast(error.message, true));
    };

    const edit = (d) =>
      modal(
        d ? "Chỉnh sửa khoa" : "Thêm khoa / phòng",
        field("Mã khoa", "id", "text", d?.id || "", d ? "readonly" : "required") +
          field("Tên khoa", "name", "text", d?.name || "", "required") +
          '<button class="btn primary" type="submit">Lưu</button>',
        async (event, dialog) => {
          try {
            const body = Object.fromEntries(new FormData(event.target));
            const suffix = d ? "/" + encodeURIComponent(d.id) : "";
            await request("/api/admin/departments" + suffix + scope, { method: d ? "PATCH" : "POST", body });
            dialog.close();
            await load();
          } catch (error) {
            toast(error.message, true);
          }
        },
      );

    $("[data-action=add-dept]", target).onclick = () => edit(null);
    $$("[data-edit-dept]", target).forEach((control) => {
      control.onclick = () => edit(rows.find((d) => d.id === control.dataset.editDept));
    });
    $$("[data-delete-dept]", target).forEach((control) => {
      control.onclick = async () => {
        control.closest("details")?.removeAttribute("open");
        const d = rows.find((item) => item.id === control.dataset.deleteDept);
        if (!d) return;
        if (!(await xacNhanHanhDong("Xóa khoa / phòng?", d.name))) return;
        try {
          await request("/api/admin/departments/" + encodeURIComponent(d.id) + scope, { method: "DELETE" });
          await load();
        } catch (error) {
          toast(error.message, true);
        }
      };
    });
  }

  await load();
}
