import { state, userRoles, setBusy } from "./state.js";
import { BRAND_CLASS, BRAND_LOGO_SRC, BRAND_ALT } from "./branding.js";
import { csrfTokenTuCookie, request } from "./api.js";
import { xoaSachDanhSachSuKienGiaoDien } from "./hitl-tracker.js";
import { updateEnvironmentNotices } from "./environment-notices.js";

import { $, esc, toast, modal } from "./ui.js";

let expiresAt = 0,
  lockTimer = null;
try {
  sessionStorage.removeItem("ova.token");
} catch {}
function xoaSachDangHoatDong() {
  xoaSachDanhSachSuKienGiaoDien();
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
  try {
    if (maNguoiDung) {
      localStorage.removeItem(`ova.demo-patients.v1.${encodeURIComponent(maNguoiDung)}`);
    }
    for (let i = localStorage.length - 1; i >= 0; i--) {
      const key = localStorage.key(i);
      if (key && (key.startsWith("ova.demo-") || key.includes("demo-patients"))) {
        localStorage.removeItem(key);
      }
    }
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
  xoaSachDangHoatDong();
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
  if (!csrfTokenTuCookie()) {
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
  return `<div id="g_id_onload" data-client_id="${esc(config.client_id)}" data-login_uri="${esc(config.callback_uri)}" data-ux_mode="redirect" data-auto_prompt="false"></div><div class="g_id_signin" data-type="standard" data-theme="outline" data-size="large" data-text="signin_with" data-shape="rectangular" data-logo_alignment="left" data-width="${esc(chieuRong)}"></div>`;
}

let googleScriptPromise = null;
function taiKichBanDinhDanhGoogle() {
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

let googleButtonObserver = null;
async function bindGoogleSignIn() {
  googleButtonObserver?.disconnect();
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
    await taiKichBanDinhDanhGoogle();
    if (!mount.isConnected) return;
    mount.innerHTML = '<div id="googleButtonTarget"></div>';
    window.google.accounts.id.initialize({
      client_id: config.client_id,
      ux_mode: "redirect",
      login_uri: config.callback_uri,
    });
    let lastWidth = 0;
    const renderButton = () => {
      if (!mount.isConnected) {
        googleButtonObserver?.disconnect();
        return;
      }
      const buttonWidth = Math.min(400, Math.floor(mount.clientWidth) || 352);
      if (buttonWidth === lastWidth) return;
      lastWidth = buttonWidth;
      const target = $("#googleButtonTarget", mount);
      target.replaceChildren();
      window.google.accounts.id.renderButton(target, {
        type: "standard",
        theme: "outline",
        size: "large",
        text: "signin_with",
        shape: "rectangular",
        logo_alignment: "left",
        width: buttonWidth,
      });
    };
    renderButton();
    googleButtonObserver = new ResizeObserver(renderButton);
    googleButtonObserver.observe(mount);
  } catch {
    if (!mount.isConnected) return;
    mount.innerHTML = '<p class="small muted" role="status">Không thể tải đăng nhập Google. Vui lòng thử tải lại trang.</p>';
  }
}

export function renderAuth(mode = "login") {
  clearInterval(lockTimer);
  const expired = mode === "expired";
  const authError = new URLSearchParams(location.hash.split("?")[1] || "").get("auth_error");
  const shield = '<svg viewBox="0 0 32 32" fill="none" aria-hidden="true"><path d="M16 3 27 7v8c0 7-7 12-11 14C12 27 5 22 5 15V7Z" stroke="currentColor" stroke-width="2"/><path d="m11 15 4 4 7-8" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  return `<main class="auth-layout" id="main">
    <aside class="auth-aside" aria-labelledby="authIntroTitle">
      <div class="brand-mark"><span class="${BRAND_CLASS}-card"><img class="${BRAND_CLASS}" src="${BRAND_LOGO_SRC}" alt="${BRAND_ALT}" width="1616" height="973" decoding="async"></span><div class="brand-subtext"><span class="brand-name">SIÊU ÂM BUỒNG TRỨNG</span><span class="brand-dept">Hệ thống hỗ trợ phân đoạn hình ảnh y tế</span></div></div>
      <div class="auth-aside-content">
        <div class="eyebrow-badge"><span class="pulse-dot"></span><span>HỖ TRỢ RA QUYẾT ĐỊNH LÂM SÀNG</span></div>
        <h1 id="authIntroTitle">Hỗ trợ phân đoạn ảnh<br>siêu âm buồng trứng</h1>
        <p>Ứng dụng trí tuệ nhân tạo trong phân đoạn, đo đạc và đánh giá hình ảnh siêu âm buồng trứng, kết hợp với chuyên môn của bác sĩ để nâng cao hiệu quả chẩn đoán.</p>
        <ul class="auth-workflow">
          <li><span class="auth-workflow-icon"><svg viewBox="0 0 32 32" fill="none" aria-hidden="true"><rect x="6" y="9" width="20" height="18" rx="5" stroke="currentColor" stroke-width="2"/><path d="M12 9V5m8 4V5M2 16h4m20 0h4M11 27v3m10-3v3m-10-9h10" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><circle cx="12" cy="16" r="2" fill="currentColor"/><circle cx="20" cy="16" r="2" fill="currentColor"/></svg></span><span>AI đề xuất vùng tổn thương</span></li>
          <li><span class="auth-workflow-icon"><svg viewBox="0 0 32 32" fill="none" aria-hidden="true"><path d="m7 21-2 7 7-2L27 11l-5-5Zm11-11 5 5M5 28h23" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></span><span>Bác sĩ kiểm tra và hiệu chỉnh</span></li>
          <li><span class="auth-workflow-icon">${shield}</span><span>Xác nhận kết quả trước khi lưu</span></li>
        </ul>
      </div>
      <img class="auth-medical-art" src="/static/assets/brand/login-ultrasound.png" alt="" aria-hidden="true" decoding="async">
      <svg class="auth-waves auth-waves-dark" viewBox="0 0 1000 230" preserveAspectRatio="none" aria-hidden="true"><path d="M0 65C350-90 550 270 1000 95V230H0Z" fill="#0875ad" fill-opacity=".23" stroke="#29c7fa" stroke-opacity=".45"/><path d="M0 135C300-90 550 350 1000 90V230H0Z" fill="#0399d3" fill-opacity=".16"/></svg>
      <div class="auth-aside-footer"><div class="auth-compliance-note"><span class="compliance-dot"></span><span>Dành cho nhân viên y tế được cấp quyền • Bảo mật dữ liệu bệnh án theo quy định</span></div></div>
    </aside>
    <section class="auth-login-panel" aria-labelledby="authLoginTitle">
      <div class="auth-card">
        <div class="auth-security-emblem" aria-hidden="true"><svg viewBox="0 0 100 100" fill="none"><path d="M50 15 77 25v22c0 20-16 34-27 40-11-6-27-20-27-40V25Z" fill="url(#authShield)" stroke="#1679c6" stroke-width="3"/><path d="M45 34h10v11h11v10H55v11H45V55H34V45h11Z" fill="white"/><defs><linearGradient id="authShield" x1="25" y1="20" x2="75" y2="85" gradientUnits="userSpaceOnUse"><stop stop-color="#65dcff"/><stop offset="1" stop-color="#0070d2"/></linearGradient></defs></svg></div>
        <h2 id="authLoginTitle">${expired ? "Phiên làm việc đã hết hạn" : "Đăng nhập"}</h2>
        <p class="muted">${expired ? "Bản nháp được giữ trên thiết bị. Đăng nhập Google bằng tài khoản đã được cấp để tiếp tục." : "Đăng nhập bằng tài khoản Google được cấp quyền để truy cập hệ thống."}</p>
        <div id="googleSignInMount" class="google-signin-mount" aria-label="Đăng nhập bằng Google"><span id="googleSignInStatus" class="small muted" role="status">Đang tải đăng nhập Google…</span></div>
        <p id="authError" class="form-error" role="alert">${authError === "signin" ? "Không thể đăng nhập bằng tài khoản Google. Kiểm tra quyền truy cập hoặc liên hệ quản trị viên." : ""}</p>
        <div class="auth-access-note">${shield}<span>Chỉ dành cho nhân viên y tế được cấp quyền</span></div>
        <p class="auth-help"><button type="button" class="auth-help-btn" id="authHelpBtn"><span class="auth-help-prefix">Không thể đăng nhập?</span> <span class="auth-help-action">Liên hệ quản trị viên hệ thống.</span></button></p>
      </div>
      <svg class="auth-hospital" viewBox="0 0 440 210" fill="none" aria-hidden="true"><g stroke="#97d6ff" stroke-width="3"><path d="M22 189V102l102-24v111M124 189V42l100-28 77 29v146M301 189V77l112 38v74" fill="#e2f3ff"/><path d="m14 101 110-26m-7-32 107-31 83 29M293 74l128 39" stroke-width="6"/><path d="M224 14v175M301 78l112 37"/><path d="M199 189v-42h50v42" fill="#b6e1ff"/></g><g fill="#9edaff"><path d="M145 65h24v22h-24zm37-10h24v22h-24zm-37 48h24v22h-24zm37-8h24v22h-24zm72-38 26 8v22l-26-8zm0 46 26 6v22l-26-6zM40 119h25v23H40zm42-10h25v23H82zm-42 46h25v23H40zm42-8h25v23H82zm242-44 24 8v22l-24-8zm41 14 24 8v22l-24-8zm-41 30 24 8v22l-24-8zm41 14 24 8v22l-24-8z"/><rect x="184" y="27" width="24" height="29" rx="2"/></g><path d="M193 31h6v7h6v6h-6v7h-6v-7h-6v-6h6Z" fill="white"/><g fill="#bae4ff"><circle cx="22" cy="179" r="22"/><circle cx="8" cy="160" r="14"/><circle cx="424" cy="180" r="27"/><circle cx="438" cy="153" r="17"/><circle cx="288" cy="187" r="14"/></g></svg>
      <svg class="auth-waves auth-waves-light" viewBox="0 0 800 170" preserveAspectRatio="none" aria-hidden="true"><path d="M0 95C290-65 390 180 800 65V170H0Z" fill="#d7efff"/><path d="M0 110C260-25 390 225 800 90V170H0Z" fill="#edf8ff"/><path d="M0 150C310 40 420 220 800 105V170H0Z" fill="#c7e8fc" fill-opacity=".6"/></svg>
    </section>
  </main>`;
}

export function openAuthSupportModal() {
  const dialog = modal(
    "Liên hệ Quản trị viên Hệ thống",
    `<div class="auth-support-modal">
      <div class="auth-support-banner">
        <div class="auth-support-badge">
          <span class="auth-support-dot" aria-hidden="true"></span>
          <span>HỖ TRỢ ĐĂNG NHẬP & PHÂN QUYỀN TRUY CẬP</span>
        </div>
        <p class="auth-support-intro">Hệ thống ứng dụng trí tuệ nhân tạo hỗ trợ phân đoạn và đo đạc hình ảnh siêu âm buồng trứng được quản lý bảo mật theo quy định y tế, <strong>chỉ dành cho Bác sĩ và Cán bộ y tế được phân quyền</strong>.</p>
        <p class="auth-support-subintro">Nếu Quý Bác sĩ / Cán bộ y tế gặp sự cố khi đăng nhập bằng Google hoặc cần cấp mới/kích hoạt tài khoản, xin vui lòng liên hệ Ban Quản trị Kỹ thuật:</p>
      </div>

      <div class="auth-support-cards">
        <div class="auth-support-card">
          <div class="auth-support-card-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"/>
            </svg>
          </div>
          <div class="auth-support-card-body">
            <div class="auth-support-card-label">Hotline / Zalo hỗ trợ kỹ thuật:</div>
            <a href="tel:0856532915" class="auth-support-card-value">0856 532 915</a>
          </div>
          <button type="button" class="btn small" data-copy="0856532915" title="Sao chép số điện thoại">Sao chép</button>
        </div>

        <div class="auth-support-card">
          <div class="auth-support-card-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z"/>
              <polyline points="22,6 12,13 2,6"/>
            </svg>
          </div>
          <div class="auth-support-card-body">
            <div class="auth-support-card-label">Email quản trị viên hệ thống:</div>
            <a href="mailto:dungxoan31@gmail.com?subject=Y%C3%AAu%20c%E1%BA%A7u%20h%E1%BB%97%20tr%E1%BB%A3%20t%C3%A0i%20kho%E1%BA%A3n%20si%C3%AAu%20%C3%A2m%20bu%E1%BB%93ng%20tr%E1%BB%A9ng" class="auth-support-card-value">dungxoan31@gmail.com</a>
          </div>
          <button type="button" class="btn small" data-copy="dungxoan31@gmail.com" title="Sao chép email">Sao chép</button>
        </div>
      </div>

      <div class="auth-support-notice">
        <strong>Lưu ý khi yêu cầu cấp quyền:</strong> Quý Bác sĩ vui lòng gửi kèm địa chỉ <em>Email Google</em> và <em>Khoa / Phòng / Cơ sở y tế</em> công tác để được kích hoạt tài khoản nhanh nhất.
      </div>

      <div class="actions" style="margin-top: 18px; display: flex; justify-content: flex-end;">
        <button type="button" class="btn primary" value="cancel">Đã hiểu / Đóng</button>
      </div>
    </div>`
  );

  if (!dialog) return;
  dialog.querySelectorAll("[data-copy]").forEach((btn) => {
    btn.onclick = async () => {
      const val = btn.getAttribute("data-copy") || "";
      try {
        await navigator.clipboard.writeText(val);
        toast(`Đã sao chép: ${val}`);
      } catch {
        toast(`Thông tin: ${val}`);
      }
    };
  });
}

export function bindAuthHelp() {
  const btn = $("#authHelpBtn");
  if (!btn) return;
  btn.onclick = (e) => {
    e.preventDefault();
    openAuthSupportModal();
  };
}

export function bindAuth(mode) {
  if (["login", "expired"].includes(mode)) {
    bindGoogleSignIn();
    bindAuthHelp();
  }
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
      xoaSachDangHoatDong();
    state.user = currentUser;
    $("#sessionWarning")?.remove();
    toast("Đã gia hạn phiên. Bản nháp vẫn được giữ.");
    window.dispatchEvent(new Event("ova:rerender"));
  } catch (e) {
    if (refreshResponseReceived) {
      xoaSachDangHoatDong();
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

export const xoaDuLieuBenhNhanCucBoCu = clearLegacyLocalPatientData;
export const apDungPhanHoiPhien = applySessionResponse;
export const dangXuat = logout;
export const khoiPhucPhien = restoreSession;
export const giaHanPhien = renewSession;
export const giamSatPhien = sessionMonitor;
