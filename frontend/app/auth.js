import { state, userRoles, setBusy } from "./state.js";
import { BRAND_CLASS, BRAND_LOGO_SRC, BRAND_ALT } from "./branding.js";
import { csrfTokenFromCookie, request } from "./api.js";
import { clearUIEvents } from "./hitl-tracker.js";
import { updateEnvironmentNotices } from "./environment-notices.js";

import { $, esc, toast } from "./ui.js";

let expiresAt = 0,
  lockTimer = null;
try {
  sessionStorage.removeItem("ova.token");
} catch {}
function clearActive() {
  clearUIEvents();
  state.controller?.abort();
  state.cleanup?.();
  state.case = null;
  state.editing = null;
  state.draftConflict = null;
  state.dirty = false;
  state.unattributedMaskDraft = false;
  state.operation = null;
  setBusy(false);
  state.queue = [];
  state.pendingReview = null;
}
export function clearLegacyLocalPatientData(maNguoiDung) {
  if (!maNguoiDung) return;
  try {
    localStorage.removeItem(`ova.demo-patients.v1.${encodeURIComponent(maNguoiDung)}`);
  } catch {}
}
export function applySessionResponse(result) {
  if (result.token_type !== "cookie" || result.access_token || !userRoles(result.user).length)
    throw Error("Phản hồi đăng nhập không hợp lệ.");
  state.sessionVersion += 1;
  state.user = result.user;

  expiresAt = Date.now() + (result.expires_in || 86400) * 1000;
  state.mustChangePassword = result.must_change_password === true;
  sessionStorage.setItem("ova.expiry", expiresAt);
}
export async function logout() {
  clearActive();
  const maNguoiDung = state.user?.id;
  clearLegacyLocalPatientData(maNguoiDung);
  try {
    if (state.user)
      await request("/api/auth/logout", { method: "POST", signal: null, timeoutMs: 5000 });
  } catch {
    toast("Máy chủ chưa xác nhận đăng xuất; phiên có thể còn hiệu lực trên thiết bị này.", true);
  } finally {
    state.sessionVersion += 1;
    state.user = null;
    state.mustChangePassword = false;
    sessionStorage.removeItem("ova.token");
    sessionStorage.removeItem("ova.expiry");
    location.hash = "#login";
  }
}
export async function restoreSession() {
  if (!csrfTokenFromCookie()) {
    state.user = null;
    state.mustChangePassword = false;
    expiresAt = 0;
    return;
  }
  try {
    const nguoiDung = await request("/api/auth/current-user", {
      signal: null,
      suppressAuthExpiry: true,
    });
    if (!userRoles(nguoiDung).length) throw Error("Vai trò chưa hỗ trợ.");
    state.sessionVersion += 1;
    state.user = nguoiDung;
    state.mustChangePassword = state.user.must_change_password === true;
    expiresAt = Number(sessionStorage.getItem("ova.expiry"));
    if (!Number.isFinite(expiresAt) || expiresAt <= Date.now()) {
      expiresAt = Date.now() + 86400 * 1000;
      sessionStorage.setItem("ova.expiry", expiresAt);
    }
    try {
      state.capabilities = await request("/api/capabilities");
    } catch {
      state.capabilities = {};
    }
    updateEnvironmentNotices();
  } catch {
    state.sessionVersion += 1;
    state.user = null;
    state.mustChangePassword = false;
    expiresAt = 0;
    updateEnvironmentNotices();
    try {
      sessionStorage.removeItem("ova.token");
      sessionStorage.removeItem("ova.expiry");
    } catch {}
  }
}
export function googleSignInMarkup(config, chieuRong = 352) {
  if (!config?.enabled || !config.client_id || !config.callback_uri)
    return '<p class="small muted" role="status">Đăng nhập Google hiện chưa được cấu hình.</p>';
  return `<div id="g_id_onload" data-client_id="${esc(config.client_id)}" data-login_uri="${esc(config.callback_uri)}" data-ux_mode="redirect" data-auto_prompt="false"></div><div class="g_id_signin" data-type="standard" data-theme="outline" data-size="large" data-text="signin_with" data-shape="pill" data-logo_alignment="left" data-width="${esc(chieuRong)}"></div>`;
}

let googleScriptPromise = null;
function loadGoogleIdentityScript() {
  if (window.google?.accounts?.id) return Promise.resolve();
  if (googleScriptPromise) return googleScriptPromise;
  googleScriptPromise = new Promise((resolve, reject) => {
    const existing = document.getElementById("googleIdentityScript");
    const script = existing || document.createElement("script");
    script.id = "googleIdentityScript";
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.defer = true;
    script.addEventListener("load", () => {
      script.dataset.loaded = "true";
      resolve();
    }, { once: true });
    script.addEventListener("error", () => reject(new Error("Không tải được dịch vụ đăng nhập Google.")), { once: true });
    if (!existing) document.head.append(script);
  }).catch((error) => {
    googleScriptPromise = null;
    throw error;
  });
  return googleScriptPromise;
}

async function bindGoogleSignIn() {
  const mount = $("#googleSignInMount");
  if (!mount) return;
  const status = $("#googleSignInStatus");
  try {
    const config = await request("/api/auth/google/config", { signal: null });
    if (!mount.isConnected) return;
    if (!config?.enabled || !config.client_id || !config.callback_uri) {
      status.textContent = "Đăng nhập Google hiện chưa được cấu hình.";
      return;
    }
    const buttonWidth = Math.min(352, mount.clientWidth || 352);
    if (window.google?.accounts?.id) {
      mount.innerHTML = '<div id="googleButtonTarget"></div>';
      window.google.accounts.id.initialize({
        client_id: config.client_id,
        ux_mode: "redirect",
        login_uri: config.callback_uri,
      });
      window.google.accounts.id.renderButton($("#googleButtonTarget", mount), {
        type: "standard",
        theme: "outline",
        size: "large",
        text: "signin_with",
        shape: "pill",
        logo_alignment: "left",
        width: buttonWidth,
      });
    } else {
      mount.innerHTML = googleSignInMarkup(config, buttonWidth);
      await loadGoogleIdentityScript();
    }
  } catch {
    if (!mount.isConnected) return;
    mount.innerHTML = '<p class="small muted" role="status">Không thể tải đăng nhập Google. Vui lòng thử tải lại trang.</p>';
  }
}

export function renderAuth(mode = "login") {
  clearInterval(lockTimer);
  const expired = mode === "expired";
  const authError = new URLSearchParams(location.hash.split("?")[1] || "").get("auth_error");
  return `<div class="auth-layout"><aside class="auth-aside"><div class="brand-mark"><span class="${BRAND_CLASS}-card"><img class="${BRAND_CLASS}" src="${BRAND_LOGO_SRC}" alt="${BRAND_ALT}" width="1616" height="973" decoding="async"></span><div class="brand-subtext"><span class="brand-name">SIÊU ÂM BUỒNG TRỨNG</span><span class="brand-dept">Hệ thống phân tích hình ảnh y tế</span></div></div><div class="auth-aside-content"><div class="eyebrow-badge"><span class="pulse-dot"></span><span>HỖ TRỢ RA QUYẾT ĐỊNH LÂM SÀNG</span></div><h1>Phân tích hình ảnh siêu âm buồng trứng</h1><p>Hệ thống hỗ trợ bác sĩ quan sát, phân đoạn và đo đạc các cấu trúc trên hình ảnh siêu âm buồng trứng. Kết quả phân tích được bác sĩ chuyên khoa kiểm tra, hiệu chỉnh và xác nhận trước khi lưu.</p></div><div class="auth-aside-footer"><div class="auth-compliance-note"><span class="compliance-dot"></span><span>Dành cho nhân viên y tế được ủy quyền · Bảo mật dữ liệu bệnh án</span></div></div></aside><section class="auth-card"><h2>${expired ? "Phiên làm việc đã hết hạn" : "Đăng nhập"}</h2><p class="muted">${expired ? "Bản nháp được giữ trên thiết bị. Đăng nhập Google bằng tài khoản đã được cấp để tiếp tục." : "Sử dụng tài khoản Google đã được quản trị viên cấp quyền để tiếp tục."}</p><div id="googleSignInMount" class="google-signin-mount" aria-label="Đăng nhập bằng Google"><span id="googleSignInStatus" class="small muted" role="status">Đang tải đăng nhập Google…</span></div><p id="authError" class="form-error" role="alert">${authError === "signin" ? "Không thể đăng nhập bằng tài khoản Google. Kiểm tra quyền truy cập hoặc liên hệ quản trị viên." : ""}</p></section></div>`;
}

export function bindAuth(mode) {
  if (["login", "expired"].includes(mode)) bindGoogleSignIn();
}
export async function renewSession() {
  let refreshResponseReceived = false;
  try {
    const result = await request("/api/auth/refresh", {
      method: "POST",
      headers: { "X-Auth-Mode": "cookie" },
    });
    refreshResponseReceived = true;
    if (result.token_type !== "cookie" || result.access_token)
      throw Error("Máy chủ chưa gia hạn phiên bảo mật.");
    const priorUserId = state.user?.id;
    state.sessionVersion += 1;
    expiresAt = Date.now() + (result.expires_in || 86400) * 1000;
    sessionStorage.setItem("ova.expiry", expiresAt);
    const currentUser = await request("/api/auth/current-user");
    if (!userRoles(currentUser).length)
      throw Error("Vai trò tài khoản không còn hợp lệ.");
    if (priorUserId != null && String(currentUser.id) !== String(priorUserId))
      clearActive();
    state.user = currentUser;
    $("#sessionWarning")?.remove();
    toast("Đã gia hạn phiên. Bản nháp vẫn được giữ.");
    window.dispatchEvent(new Event("ova:rerender"));
  } catch (e) {
    if (refreshResponseReceived) {
      clearActive();
      state.sessionVersion += 1;
      state.user = null;
      state.mustChangePassword = false;
      expiresAt = 0;
      try {
        sessionStorage.removeItem("ova.expiry");
      } catch {}
      location.hash = "#expired";
    }
    toast(e.message, true);
  }
}
export function sessionMonitor() {
  setInterval(() => {
    if (!state.user || !expiresAt) return;
    const left = expiresAt - Date.now();
    if (left <= 0) window.dispatchEvent(new CustomEvent("ova:expired"));
    else if (left < 120000 && !$("#sessionWarning") && $("#globalBanners")) {
      const el = document.createElement("div");
      el.id = "sessionWarning";
      el.className = "banner warning";
      el.innerHTML =
        'Phiên sắp hết hạn. Bản nháp được giữ trên thiết bị. <button class="btn small" id="renewSession">Gia hạn phiên</button>';
      $("#globalBanners").append(el);
      $("#renewSession").onclick = renewSession;
    }
  }, 15000);
}
