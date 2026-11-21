import {
  state,
  role,
  activeContext,
  availableContexts,
  nhanNguCanh,
  can,
  datNguCanhDangHoatDong,
  preferences,
} from "./state.js";
import { BRAND_NAME, BRAND_CLASS, BRAND_LOGO_SRC, BRAND_ALT } from "./branding.js";
import { t } from "./i18n.js";
import { $, $$, esc, icon, button, modal, toast } from "./ui.js";
import { renderAuth, bindAuth, logout } from "./auth.js?v=20261113-google-button";
import {
  renderDashboard,
  hienThiDanhSachCaBenh,
  renderCaseDetail,
  getCasesPage,
} from "./cases.js";
import { renderIntake } from "./intake.js?v=20261121-intake";
import { hienThiDanhSachBenhNhan } from "./patients.js";
import { renderViewer } from "./viewer.js";
import { renderEvaluation } from "./evaluation.js";
import { hienThiQuanTriVien } from "./admin.js";
import { renderAdminNavigation } from "./admin-navigation.js";
import { renderNotifications } from "./notifications.js";
import { hienThiBaoCao } from "./report-preview.js";
import { renderPersonal } from "./personal.js";
import { showOnboardingPrompt } from "./onboarding.js";
import { nhanBanGhiBenhNhan } from "./patient-labels.js";
import { showCapabilitiesModal } from "./capabilities-modal.js";
import { needsClinicalFacility, renderClinicalFacility, clinicalFacilityHeader, bindClinicalFacilityHeader } from "./clinical-facility.js";
const routes = {
  dashboard: "grid",
  intake: "stethoscope",
  cases: "list",
  admin: "settings",
  notifications: "bell",
  help: "help",
  preferences: "settings",
  profile: "users",
};
const authRoutes = ["login", "expired"];
let generation = 0;
let noticeLayoutBound = false;

export function brandLinkInfo(context = activeContext()) {
  const isAdmin = context === "admin";
  return {
    href: isAdmin ? "#admin" : "#dashboard",
    ariaLabel: isAdmin
      ? `${BRAND_NAME} — Quản trị hệ thống`
      : `${BRAND_NAME} — Siêu âm Buồng trứng — Tổng quan`,
  };
}

export function resolveRoute(hash = (typeof location !== "undefined" ? location.hash : ""), context = activeContext()) {
  const raw = String(hash || "").replace(/^#/, "").split("?")[0];
  let [route = "", id] = raw ? raw.split("/") : ["", undefined];
  if (!route && typeof location !== "undefined" && location.pathname?.endsWith("/admin")) {
    route = "admin";
  }
  if (!route) {
    route = context === "admin" ? "admin" : "dashboard";
  }
  if (route === "dashboard" && context === "admin") {
    route = "admin";
  }
  if (route === "admin" && context !== "admin" && availableContexts().includes("admin")) {
    datNguCanhDangHoatDong("admin");
  }
  return { route, id };
}
function syncNoticeStackHeight() {
  const notices = [
    document.querySelector(".ruo-safety-banner"),
    document.querySelector("#environmentUnknownBanner"),
    document.querySelector("#syntheticDemoBanner"),
  ].filter(Boolean);
  const chieuCao = notices.reduce((total, notice) => {
    if (notice.hidden || getComputedStyle(notice).display === "none") return total;
    return total + notice.getBoundingClientRect().height;
  }, 0);
  document.documentElement.style.setProperty(
    "--notice-stack-height",
    `${Math.ceil(chieuCao)}px`,
  );
}
function bindNoticeStackLayout() {
  if (noticeLayoutBound) return;
  noticeLayoutBound = true;
  const notices = [
    document.querySelector(".ruo-safety-banner"),
    document.querySelector("#environmentUnknownBanner"),
    document.querySelector("#syntheticDemoBanner"),
  ].filter(Boolean);
  if ("ResizeObserver" in window) {
    const resizeObserver = new ResizeObserver(syncNoticeStackHeight);
    notices.forEach((notice) => resizeObserver.observe(notice));
  }
  const mutationObserver = new MutationObserver(syncNoticeStackHeight);
  notices.forEach((notice) =>
    mutationObserver.observe(notice, {
      attributes: true,
      childList: true,
      characterData: true,
      subtree: true,
      attributeFilter: ["class", "hidden", "style"],
    }),
  );
  window.addEventListener("resize", syncNoticeStackHeight, { passive: true });
  syncNoticeStackHeight();
}
export function applyTheme(route) {
  // Viewer styles are dark-only (body.viewer-mode); a light token set there leaves dark text on a dark panel.
  document.documentElement.dataset.theme =
    route === "viewer"
      ? "dark"
      : state.preferences.theme === "system"
        ? "light"
        : state.preferences.theme;
}
function shell(route, section) {
  const language = state.preferences.language;
  document.body.classList.remove("nav-open");
  const isPureAdmin = activeContext() === "admin" && !can("cases");
  const navLinks = Object.entries(routes)
    .filter(
      ([key]) => (activeContext() === "admin" ? key !== "dashboard" : true) && can(key) && !["preferences", "profile"].includes(key),
    )
    .map(
      ([key, ico]) =>
        key === "admin"
          ? renderAdminNavigation(route === "admin" ? section : null)
          : `<a href="#${key}" title="${esc(t(key, language))}" class="${route === key ? "active" : ""}"${route === key ? ' aria-current="page"' : ""}>${icon(ico)}<span>${esc(t(key, language))}</span></a>`,
    )
    .join("");
  const brandInfo = brandLinkInfo();
  const brandAriaAttr = activeContext() === "admin"
    ? `aria-label="${esc(brandInfo.ariaLabel)}"`
    : `aria-label="${BRAND_NAME} — Siêu âm Buồng trứng — Tổng quan"`;
  $("#app").innerHTML = `
    <header class="topbar">
      <button class="icon-btn" id="collapseNav" type="button" aria-label="Thu gọn điều hướng" aria-expanded="true" aria-controls="primaryNav" title="Điều hướng">${icon("menu")}</button>
      <a class="brand" href="${brandInfo.href}" ${brandAriaAttr}>
        <img class="${BRAND_CLASS}" src="${BRAND_LOGO_SRC}" alt="${BRAND_ALT}" width="1616" height="973" decoding="async">
        <span class="brand-product">Siêu âm<small>Buồng trứng</small></span>
      </a>
      ${can("cases") ? `<button class="btn top-search" id="quickSearch" type="button">${icon("search")}Tìm hồ sơ hoặc mã Visit <kbd>Ctrl K</kbd></button>` : ""}
      <span class="spacer"></span>
      ${clinicalFacilityHeader()}
      <button class="icon-btn" id="themeToggle" type="button" aria-label="Chuyển giao diện sáng tối">${icon("sun")}</button>
      ${can("notifications") ? `<a class="icon-btn" href="#notifications" aria-label="Thông báo">${icon("bell")}</a>` : ""}
      <button class="btn quiet account-menu" id="accountMenu" type="button" aria-label="Mở tài khoản của ${esc(state.user.full_name || state.user.email || state.user.username)}" aria-haspopup="dialog"><span class="avatar" aria-hidden="true">${esc((state.user.full_name || state.user.email || state.user.username).slice(0, 1))}</span><span class="account-name">${esc(state.user.full_name || state.user.email || state.user.username)}</span></button>
    </header>
    <button class="nav-scrim" id="navScrim" type="button" aria-label="Đóng điều hướng" hidden></button>
    <nav class="sidebar" id="primaryNav" aria-label="Điều hướng chính">
      ${navLinks}
      <div class="nav-bottom">
        <a href="#preferences" aria-label="${esc(t("preferences", language))}" title="${esc(t("preferences", language))}">${icon("settings")}<span>${esc(t("preferences", language))}</span></a>
      </div>
    </nav>
    <main class="main" id="main" tabindex="-1"><div id="globalBanners"></div><div id="page"></div></main>`;
  const navToggle = $("#collapseNav");
  void bindClinicalFacilityHeader($(".topbar"), () => {
    const targetHash = activeContext() === "admin" ? "#admin" : "#dashboard";
    if (location.hash === targetHash) void navigate();
    else location.hash = targetHash;
  });
  const navScrim = $("#navScrim");
  const primaryNav = $("#primaryNav");
  const mobileNav = window.matchMedia("(max-width: 800px)");
  const setMobileNavOpen = (open, restoreFocus = true) => {
    document.body.classList.toggle("nav-open", open);
    navToggle.setAttribute("aria-expanded", String(open));
    navToggle.setAttribute("aria-label", open ? "Đóng điều hướng" : "Mở điều hướng");
    navScrim.hidden = !open;
    if (open) primaryNav.querySelector("a")?.focus();
    else if (restoreFocus) navToggle.focus();
  };
  const updateNavToggle = () => {
    if (mobileNav.matches) {
      navToggle.setAttribute("aria-expanded", "false");
      navToggle.setAttribute("aria-label", "Mở điều hướng");
    } else {
      const expanded = !document.body.classList.contains("collapsed");
      navToggle.setAttribute("aria-expanded", String(expanded));
      navToggle.setAttribute("aria-label", expanded ? "Thu gọn điều hướng" : "Mở rộng điều hướng");
      navScrim.hidden = true;
    }
  };
  navToggle.onclick = () => {
    if (mobileNav.matches) {
      setMobileNavOpen(!document.body.classList.contains("nav-open"), true);
      return;
    }
    const collapsed = document.body.classList.toggle("collapsed");
    navToggle.setAttribute("aria-expanded", String(!collapsed));
    navToggle.setAttribute("aria-label", collapsed ? "Mở rộng điều hướng" : "Thu gọn điều hướng");
  };
  navScrim.onclick = () => setMobileNavOpen(false);
  primaryNav.addEventListener("click", (event) => {
    if (mobileNav.matches && event.target.closest("a")) setMobileNavOpen(false, false);
  });
  primaryNav.addEventListener("keydown", (event) => {
    if (
      !mobileNav.matches ||
      !document.body.classList.contains("nav-open") ||
      event.key !== "Tab"
    ) return;
    const focusable = [...primaryNav.querySelectorAll("a[href]")]
      .filter((element) => element.getClientRects().length > 0);
    if (!focusable.length) {
      event.preventDefault();
      navToggle.focus();
      return;
    }
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  });
  mobileNav.addEventListener("change", () => {
    document.body.classList.remove("nav-open");
    navScrim.hidden = true;
    updateNavToggle();
  });
  updateNavToggle();
  $("#themeToggle").onclick = () => {
    preferences({
      theme:
        document.documentElement.dataset.theme === "dark" ? "light" : "dark",
    });
    applyTheme(route);
  };
  $("#quickSearch")?.addEventListener("click", quickSearch);
  $("#accountMenu").onclick = () => {
    const d = modal(
      "Tài khoản",
      `<p>${esc(state.user.email || state.user.username)} · ${role()}</p><div class="actions"><a class="btn" href="#profile" id="profileLink">Hồ sơ cá nhân</a>${button("Đăng xuất", "logout")}</div>`,
    );
    $("#profileLink").onclick = () => d.close();
    $("[data-action=logout]").onclick = () => {
      d.close();
      logout();
    };
  };
}
function bindContextSwitcher() {
  const contextSelect = $("#activeContext");
  if (contextSelect) {
    contextSelect.value = activeContext();
    contextSelect.onchange = () => {
      const nextContext = contextSelect.value;
      const restoreSelection = () => { contextSelect.value = activeContext(); };
      if (nextContext === activeContext()) return;
      if (state.busy) {
        restoreSelection();
        toast("Đang lưu thao tác. Vui lòng chờ trước khi chuyển ngữ cảnh.", true);
        return;
      }
      const applyContext = () => {
        if (!datNguCanhDangHoatDong(nextContext)) {
          restoreSelection();
          toast("Ngữ cảnh này không còn được cấp cho tài khoản.", true);
          return;
        }
        const targetHash = nextContext === "admin" ? "#admin" : "#dashboard";
        if (location.hash === targetHash) void navigate();
        else location.hash = targetHash;
      };
      if (!state.dirty) {
        applyContext();
        return;
      }
      const dialog = modal(
        "Chuyển ngữ cảnh khi còn bản nháp",
        '<p>Các thay đổi chưa lưu sẽ được giữ dưới dạng bản nháp cục bộ trên thiết bị này.</p><div class="actions"><button class="btn" type="button" value="cancel">Ở lại</button><button class="btn primary" type="button" value="confirm">Chuyển và giữ bản nháp</button></div>',
      );
      dialog.addEventListener("close", () => {
        if (dialog.returnValue === "confirm") applyContext();
        else restoreSelection();
      }, { once: true });
    };
  }
}
export async function quickSearch() {
  if (!can("cases")) return;
  modal(
    "Tìm nhanh",
    '<input id="quickQuery" type="search" class="wide" placeholder="Mã Visit, tên hồ sơ hoặc mã nghiên cứu" aria-label="Từ khóa"><div id="quickResults" style="margin-top:16px"></div>',
  );
  const query = $("#quickQuery");
  if (!query) return;
  let timer;
  let sequence = 0;
  let controller;
  query.oninput = () => {
    const requestId = ++sequence;
    const search = query.value.trim();
    clearTimeout(timer);
    controller?.abort();
    if (!search) {
      $("#quickResults").innerHTML = "";
      return;
    }
    $("#quickResults").textContent = "Đang tìm…";
    timer = setTimeout(async () => {
      controller = new AbortController();
      try {
        const { items: rows } = await getCasesPage(
          { search },
          { signal: controller.signal, limit: 8 },
        );
        if (requestId !== sequence) return;
        $("#quickResults").innerHTML = rows
          .map(
            (c) =>
              `<a class="list-row" href="#case/${c.study_id}">${esc(c.visit_no || "Chưa cấp")} · ${esc(nhanBanGhiBenhNhan(c))}</a>`,
          )
          .join("") || "<p>Không có kết quả.</p>";
        $$("#quickResults a").forEach(
          (a) => (a.onclick = () => $("#modal").close()),
        );
      } catch (error) {
        if (requestId !== sequence || error.name === "AbortError") return;
        $("#quickResults").textContent = error.message;
      }
    }, 200);
  };
  query.focus();
}
export async function navigate() {
  if (
    state.busy &&
    state.user &&
    state.case &&
    state.route === "viewer" &&
    !authRoutes.includes(location.hash.slice(1).split("/")[0])
  ) {
    history.replaceState(null, "", "#viewer/" + state.case.study_id);
    toast("Đang lưu rà soát. Vui lòng chờ.");
    return;
  }
  const gen = ++generation;
  state.routeController?.abort();
  state.routeController = new AbortController();
  state.cleanup?.();
  state.cleanup = () => {};
  let context = activeContext();
  let { route, id } = resolveRoute(location.hash, context);
  context = activeContext();
  if (route === "dashboard" && context === "admin") {
    history.replaceState(null, "", "#admin");
    route = "admin";
  }
  let triggerCapabilities = false;
  if (route === "capabilities") {
    route = context === "admin" ? "admin" : "dashboard";
    triggerCapabilities = true;
    history.replaceState(null, "", route === "admin" ? "#admin" : "#dashboard");
  }
  if (route === "evaluation" && !can("evaluation")) {
    location.hash = context === "admin" ? "#admin" : "#dashboard";
    return;
  }
  state.route = route;
  window.scrollTo(0, 0);
  document.body.classList.toggle("viewer-mode", route === "viewer");
  applyTheme(route);
  if (authRoutes.includes(route) || !state.user) {
    $("#app").innerHTML = renderAuth(
      authRoutes.includes(route) ? route : "login",
    );
    bindAuth(authRoutes.includes(route) ? route : "login");
    return;
  }
  shell(route, id);
  const root = $("#page");
  if (
    ["403", "404", "maintenance"].includes(route) ||
    (!can(route) && !["case", "viewer", "report"].includes(route))
  ) {
    const code =
      route === "maintenance"
        ? "503"
        : route === "403" || Object.hasOwn(routes, route)
          ? "403"
          : "404";
    const returnHash = context === "admin" ? "#admin" : "#dashboard";
    const returnLabel = context === "admin" ? "Về trang quản trị" : "Về tổng quan";
    root.innerHTML = `<div class="error-page"><div class="error-code">${code}</div><h1>${code === "403" ? "Không có quyền truy cập" : code === "503" ? "Hệ thống đang bảo trì" : "Không tìm thấy trang"}</h1><p class="muted">${code === "403" ? "Vai trò hiện tại không được sử dụng chức năng này." : "Bạn có thể quay lại trang chủ hoặc thử tải lại."}</p><a class="btn primary" href="${returnHash}">${returnLabel}</a></div>`;
    return;
  }
  if (!can(route)) {
    location.hash = "#403";
    return;
  }
  try {
    let cleanup;
    if (needsClinicalFacility(route)) cleanup = await renderClinicalFacility(root, () => void navigate());
    else if (route === "dashboard") cleanup = await renderDashboard(root);
    else if (route === "cases") cleanup = await hienThiDanhSachCaBenh(root);
    else if (route === "intake") cleanup = id
      ? await hienThiDanhSachBenhNhan(root, null, { directoryId: decodeURIComponent(id) })
      : renderIntake(root);
    else if (route === "viewer") cleanup = await renderViewer(root, id);
    else if (route === "case") cleanup = await renderCaseDetail(root, id);
    else if (route === "report") cleanup = await hienThiBaoCao(root, id);
    else if (route === "evaluation") cleanup = await renderEvaluation(root);
    else if (route === "admin") cleanup = await hienThiQuanTriVien(root, id);
    else if (route === "notifications")
      cleanup = await renderNotifications(root);
    else {
      cleanup = renderPersonal(root, route);
      bindContextSwitcher();
    }
    if (gen === generation && route === "dashboard" && !needsClinicalFacility(route)) showOnboardingPrompt();
    if (gen === generation && triggerCapabilities) {
      setTimeout(() => showCapabilitiesModal(), 50);
    }
    if (gen === generation)
      state.cleanup = typeof cleanup === "function" ? cleanup : () => {};
    else cleanup?.();
  } catch (e) {
    root.innerHTML = `<div class="banner danger" role="alert">${esc(e.message)}</div>`;
  }
}
export function bindGlobal() {
  bindNoticeStackLayout();
  window.addEventListener("hashchange", navigate);
  window.addEventListener("ova:rerender", navigate);
  window.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !document.body.classList.contains("nav-open")) return;
    document.body.classList.remove("nav-open");
    const navToggle = $("#collapseNav");
    const navScrim = $("#navScrim");
    if (navScrim) navScrim.hidden = true;
    navToggle?.setAttribute("aria-expanded", "false");
    navToggle?.setAttribute("aria-label", "Mở điều hướng");
    navToggle?.focus();
  });
  window.addEventListener("ova:expired", () => {
    if (state.route === "expired" || !state.user) return;
    state.controller?.abort();
    state.routeController?.abort();
    state.cleanup?.();
    state.case = null;
    state.dirty = false;
    state.user = null;
    state.sessionVersion += 1;
    sessionStorage.removeItem("ova.token");
    location.hash = "#expired";
  });
  window.addEventListener("ova:storage-error", () =>
    toast(
      "Không lưu được bản nháp trên thiết bị. Giữ trang mở và thử lưu lại.",
      true,
    ),
  );
  window.addEventListener("ova:hitl-storage-error", () =>
    toast(
      "Không lưu được dự phòng nhật ký HITL trên tab này. Nếu đồng bộ mạng thất bại, nhật ký chưa gửi có thể mất khi đóng trang.",
      true,
    ),
  );
  for (const type of ["online", "offline"])
    window.addEventListener(type, () => {
      state.online = navigator.onLine;
      const conn = $("#connectionText");
      if (conn) {
        conn.textContent = state.online
          ? "Đã kết nối"
          : "Mất mạng · bản nháp cục bộ";
      }
    });
  window.addEventListener("keydown", (e) => {
    if (!(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== "k" || e.defaultPrevented) return;
    const target = e.target;
    const editingField = target instanceof Element &&
      target.closest('input, textarea, select, [contenteditable="true"], [role="textbox"]');
    if (!state.user || editingField || document.querySelector("dialog[open]") || !can("cases")) return;
    e.preventDefault();
    quickSearch();
  });
  window.addEventListener("beforeunload", (e) => {
    if (state.dirty || state.busy) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
}

export const apDungGiaoDien = applyTheme;
export const timKiemNhanh = quickSearch;
export const dieuHuong = navigate;
export const ganSuKienToanCuc = bindGlobal;
