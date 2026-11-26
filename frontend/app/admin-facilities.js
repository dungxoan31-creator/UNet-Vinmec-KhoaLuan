import { request } from "./api.js";
import { state } from "./state.js";
import { $, button, empty, esc, field, modal, toast } from "./ui.js";

const facilityGroups = [
  { type: "HOSPITAL", title: "Bệnh viện" },
  { type: "CLINIC", title: "Phòng khám" },
];
const facilitiesUrl = "/api/v1/facilities";

export async function hienThiDanhSachCoSo(target) {
  const facilities = await request(facilitiesUrl);
  if (!target.isConnected) return;

  target.innerHTML = (state.user?.is_global_admin === true
    ? `<div class="actions" style="margin-bottom:16px">${button("Thêm cơ sở y tế", "add-facility", "primary", "plus")}</div>`
    : "") + '<div data-facility-list></div>';
  const list = $("[data-facility-list]", target);
  const addButton = $("[data-action=add-facility]", target);
  list.innerHTML = renderFacilities(facilities);

  if (addButton) addButton.onclick = () => openFacilityForm((facility) => {
    if (!target.isConnected) return;
    facilities.push(facility);
    facilities.sort((a, b) => a.facility_code.localeCompare(b.facility_code));
    list.innerHTML = renderFacilities(facilities);
    toast("Đã thêm cơ sở y tế.");
  });
}

function renderFacilities(facilities) {
  if (!facilities.length) {
    return empty("Chưa có cơ sở hoạt động");
  }

  const groups = facilityGroups.map(({ type, title }) => ({
    title,
    rows: facilities.filter((facility) => facility.facility_type === type),
  }));
  const unclassified = facilities.filter(
    (facility) => !facilityGroups.some(({ type }) => facility.facility_type === type),
  );
  if (unclassified.length) groups.push({ title: "Cơ sở khác", rows: unclassified });

  return `<div class="grid-2">${groups
    .map(({ title, rows }) => {
      return `<section class="panel"><div class="panel-head"><div><h2>${title}</h2><p class="muted small">${rows.length} cơ sở</p></div></div><div class="panel-body">${
        rows.length
          ? rows
              .map(
                (facility) =>
                  `<div class="list-row"><div><strong>${esc(facility.name)}</strong><p class="muted small">Mã ${esc(facility.facility_code)}</p><p>${esc(facility.address || "Chưa cập nhật địa chỉ")}</p>${facility.phone ? `<p>${esc(facility.phone)}</p>` : ""}</div></div>`,
              )
              .join("")
          : empty("Không có cơ sở trong nhóm này")
      }</div></section>`;
    })
    .join("")}</div>`;
}

function openFacilityForm(onCreated) {
  modal(
    "Thêm cơ sở y tế",
    field("Mã cơ sở", "facility_code", "text", "", "required minlength=\"2\" maxlength=\"32\"") +
      field("Tên cơ sở", "name", "text", "", "required minlength=\"2\" maxlength=\"128\"", true) +
      `<label class="field">Loại cơ sở<select name="facility_type" required>
        <option value="">Chọn loại cơ sở</option>
        ${facilityGroups.map(({ type, title }) => `<option value="${type}">${title}</option>`).join("")}
      </select></label>` +
      field("Địa chỉ (không bắt buộc)", "address") +
      '<p class="form-error" role="alert"></p>' +
      '<div class="actions"><button class="btn" value="cancel">Hủy</button><button class="btn primary" type="submit">Lưu cơ sở</button></div>',
    async (event, dialog) => {
      const form = event.currentTarget;
      const submit = $('button[type="submit"]', form);
      if (submit.disabled) return;
      const errorMessage = $(".form-error", form);
      const { facility_code, name, facility_type, address } = Object.fromEntries(new FormData(form));
      errorMessage.textContent = "";
      submit.disabled = true;
      let facility;
      try {
        facility = await request(facilitiesUrl, {
          method: "POST",
          body: {
            facility_code: facility_code.trim(),
            name: name.trim(),
            config: { directory: { facility_type, address: address.trim() || null } },
          },
        });
      } catch (error) {
        if (error.name !== "AbortError") errorMessage.textContent = error.message;
        return;
      } finally {
        submit.disabled = false;
      }
      if (form.isConnected && dialog.open) dialog.close();
      onCreated(facility);
    },
  );
}
