import { hienThiKiemToan } from "./admin-audit.js";
import { hienThiDanhSachKhoaPhong } from "./admin-directory.js";
import { hienThiDanhSachCoSo } from "./admin-facilities.js";
import { hienThiDuLieuMoTa } from "./admin-metadata.js";
import { renderModels } from "./admin-models.js?v=20261102-loaded-models";
import { hienThiDanhSachBaoCao } from "./admin-reports.js";
import { hienThiDanhSachNguoiDung } from "./admin-users.js";
import { adminSections as sections } from "./admin-navigation.js";
import { $, errorBox, loading, pageHead } from "./ui.js";

export async function hienThiQuanTriVien(root, section = "reports") {
  if (!Object.hasOwn(sections, section)) section = "reports";
  root.innerHTML =
    pageHead(
      sections[section],
      "Quản lý vận hành & Báo cáo điều hành; không truy cập ảnh lâm sàng.",
      section === "reports" || section === "models"
        ? '<a class="btn" href="#capabilities">Ma trận năng lực AI</a>'
        : "",
    ) +
    `<div id="adminData">${loading()}</div>`;
  const target = $("#adminData");
  const reload = () => hienThiQuanTriVien(root, section);
  try {
    if (section === "reports") {
      return await hienThiDanhSachBaoCao(target);
    } else if (section === "users") {
      return await hienThiDanhSachNguoiDung(target);
    } else if (section === "facilities") {
      return await hienThiDanhSachCoSo(target);
    } else if (section === "departments") {
      return await hienThiDanhSachKhoaPhong(target);
    } else if (section === "models") {
      return await renderModels(target);
    } else if (section === "audit") {
      return await hienThiKiemToan(target);
    } else if (section === "cases") {
      return await hienThiDuLieuMoTa(target);
    } else {
      return await hienThiDanhSachBaoCao(target);
    }
  } catch (e) {
    target.innerHTML = errorBox(e.message);
    $("[data-action=retry]").onclick = reload;
  }
}

export const renderAdmin = hienThiQuanTriVien;
