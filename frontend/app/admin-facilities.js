import { request } from "./api.js";
import { empty, esc } from "./ui.js";

const facilityGroups = [
  { type: "HOSPITAL", title: "Bệnh viện đa khoa quốc tế" },
  { type: "CLINIC", title: "Phòng khám đa khoa quốc tế" },
  { type: "OTHER", title: "Cơ sở khác" },
];

export async function renderFacilities(target) {
  const facilities = await request("/api/v1/facilities");
  if (!facilities.length) {
    target.innerHTML = empty("Chưa có cơ sở hoạt động");
    return;
  }

  target.innerHTML = `<div class="grid-2">${facilityGroups
    .map(({ type, title }) => {
      const group = facilities.filter((facility) =>
        type === "OTHER"
          ? !["HOSPITAL", "CLINIC"].includes(facility.facility_type)
          : facility.facility_type === type,
      );
      return `<section class="panel"><div class="panel-head"><div><h2>${title}</h2><p class="muted small">${group.length} cơ sở</p></div></div><div class="panel-body">${
        group.length
          ? group
              .map(
                (facility) =>
                  `<div class="list-row"><div><strong>${esc(facility.name)}</strong><p class="muted small">Mã ${esc(facility.facility_code)}</p><p>${esc(facility.address || "Chưa cập nhật địa chỉ")}</p></div></div>`,
              )
              .join("")
          : empty("Không có cơ sở trong nhóm này")
      }</div></section>`;
    })
    .join("")}</div>`;
}
