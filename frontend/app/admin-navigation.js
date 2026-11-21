import { icon } from "./ui.js";

export const adminSections = {
  reports: "Báo cáo quản trị",
  users: "Người dùng",
  facilities: "Cơ sở y tế",
  departments: "Khoa và phòng ban",
  models: "Mô hình AI",
  audit: "Nhật ký hoạt động",
  cases: "Thông tin ca khám",
};

// null means the user is viewing a page outside administration.
export function renderAdminNavigation(section) {
  const current = section === null ? null : Object.hasOwn(adminSections, section) ? section : "reports";
  const link = (key, ico) =>
    `<a href="#admin/${key}" title="${adminSections[key]}" class="${current === key ? "active" : ""}"${current === key ? ' aria-current="page"' : ""}>${icon(ico)}<span>${adminSections[key]}</span></a>`;

  return link("reports", "chart") +
    link("users", "users") +
    link("facilities", "hospital") +
    link("departments", "list") +
    link("models", "chip") +
    link("cases", "file") +
    link("audit", "history");
}
