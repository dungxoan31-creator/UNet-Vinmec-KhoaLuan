import { state } from "./state.js";

const DEFAULT_REQUEST_TIMEOUT_MS = 45_000;
const UPLOAD_REQUEST_TIMEOUT_MS = 10 * 60 * 1000;
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

export function csrfTokenTuCookie() {
  const cookieString = globalThis.document?.cookie;
  if (typeof cookieString !== "string") return null;
  for (const item of cookieString.split(";")) {
    const [name, ...parts] = item.trim().split("=");
    if (name !== "ova_csrf_token") continue;
    try {
      return decodeURIComponent(parts.join("="));
    } catch {
      return null;
    }
  }
  return null;
}

export function cookieSessionHeaders(method = "GET") {
  const headers = { "X-Auth-Mode": "cookie" };
  const csrf = csrfTokenTuCookie();
  if (!SAFE_METHODS.has(String(method).toUpperCase()) && csrf)
    headers["X-CSRF-Token"] = csrf;
  return headers;
}

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

export function writeOutcomeUncertain(error) {
  const status = error?.status;
  return error?.name !== "AbortError" &&
    (status == null || status === 0 || status === 408 || status >= 500 || (status >= 200 && status < 300));
}

async function fetchWithNetworkErrors(duongDan, options, message) {
  try {
    return await fetch(duongDan, options);
  } catch (error) {
    if (error?.name === "AbortError") throw error;
    throw new ApiError(message, 0);
  }
}

async function withTimeout(signal, timeoutMs, operation) {
  const controller = new AbortController();
  const abortFromCaller = () => controller.abort(signal.reason);
  if (signal?.aborted) abortFromCaller();
  else signal?.addEventListener("abort", abortFromCaller, { once: true });

  const timeout = Number.isFinite(timeoutMs) && timeoutMs > 0
    ? timeoutMs
    : DEFAULT_REQUEST_TIMEOUT_MS;
  const timer = setTimeout(() => controller.abort("timeout"), timeout);
  try {
    const result = await operation(controller.signal);
    if (signal?.aborted) throw new DOMException("Request aborted", "AbortError");
    if (controller.signal.aborted) {
      throw new ApiError("Máy chủ phản hồi quá lâu. Vui lòng thử lại.", 408);
    }
    return result;
  } catch (error) {
    if (!signal?.aborted && controller.signal.aborted) {
      throw new ApiError("Máy chủ phản hồi quá lâu. Vui lòng thử lại.", 408);
    }
    throw error;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", abortFromCaller);
  }
}

export async function request(
  duongDan,
  {
    method = "GET",
    body,
    signal = state.routeController?.signal,
    timeoutMs = DEFAULT_REQUEST_TIMEOUT_MS,
    headers: requestHeaders = {},
    suppressAuthExpiry = false,
    ...fetchOptions
  } = {},
) {
  if (!navigator.onLine)
    throw new ApiError("Mất kết nối mạng. Kiểm tra kết nối rồi thử lại.", 0);
  const identity = state.user?.id;
  const sessionVersion = state.sessionVersion;
  const sessionChanged = () => identity !== state.user?.id || sessionVersion !== state.sessionVersion;
  const headers = {
    ...cookieSessionHeaders(method),
    ...requestHeaders,
  };
  if (body && !(body instanceof FormData))
    headers["Content-Type"] = "application/json";

  return withTimeout(signal, timeoutMs, async (requestSignal) => {
    const r = await fetchWithNetworkErrors(duongDan, {
      method,
      headers,
      body:
        body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
      signal: requestSignal,
      credentials: "same-origin",
      ...fetchOptions,
    }, "Không thể kết nối máy chủ. Kiểm tra mạng rồi thử lại.");
    if (sessionChanged())
      throw new DOMException("Đã đổi phiên", "AbortError");
    if (r.status === 401) {
      if (!suppressAuthExpiry && duongDan !== "/api/auth/login" && duongDan !== "/api/auth/register") {
        window.dispatchEvent(new CustomEvent("ova:expired"));
      }
      throw new ApiError(
        duongDan === "/api/auth/login"
          ? "Tên đăng nhập hoặc mật khẩu chưa đúng."
          : "Phiên đăng nhập hết hạn. Đăng nhập lại để tiếp tục.",
        401,
      );
    }
    let data;
    try {
      data = r.status === 204 ? {} : await r.json();
    } catch (error) {
      if (error.name === "AbortError") throw error;
      if (r.ok)
        throw new ApiError("Phản hồi JSON của máy chủ không hợp lệ.", r.status);
      data = {};
    }
    if (requestSignal.aborted || sessionChanged())
      throw new DOMException("Đã hủy hoặc đổi phiên", "AbortError");
    if (r.status === 429) {
      const error = new ApiError(
        "Quá nhiều lần thử. Máy chủ tạm khóa yêu cầu.",
        429,
      );
      error.retryAfter = r.headers.get("Retry-After");
      throw error;
    }
    if (!r.ok) {
      if (r.status === 403 && !SAFE_METHODS.has(method.toUpperCase()) && state.editing?.allowed) {
        state.editing.allowed = false;
        window.dispatchEvent(new CustomEvent("ova:lease-lost"));
      }
      // A 404 carrying the server's own reason (e.g. missing case) is shown as-is; only an
      // absent route (FastAPI's default "Not Found") or 405/501 reads as an unavailable feature.
      const routeUnavailable = [405, 501].includes(r.status) ||
        (r.status === 404 && (typeof data.detail !== "string" || data.detail === "Not Found"));
      const error = new ApiError(
        routeUnavailable
          ? "Chức năng này chưa khả dụng trên máy chủ. Vui lòng liên hệ quản trị viên."
          : typeof data.detail === "string"
            ? data.detail
            : `Yêu cầu thất bại (${r.status}).`,
        r.status,
      );
      error.modelUnavailabilityReason = r.headers.get("X-Model-Unavailability-Reason");
      error.detail = data.detail;
      throw error;
    }
    return data;
  });
}

export async function protectedImage(duongDan, timeoutMs = DEFAULT_REQUEST_TIMEOUT_MS) {
  const sessionVersion = state.sessionVersion;
  return withTimeout(
    state.routeController?.signal,
    timeoutMs,
    async (signal) => {
      const r = await fetchWithNetworkErrors(duongDan, {
        signal,
        headers: cookieSessionHeaders(),
        credentials: "same-origin",
      }, "Không thể kết nối để tải ảnh. Kiểm tra mạng rồi thử lại.");
      if (sessionVersion !== state.sessionVersion)
        throw new DOMException("Đã đổi phiên", "AbortError");
      if (r.status === 401) {
        window.dispatchEvent(new CustomEvent("ova:expired"));
        throw new ApiError("Phiên đăng nhập hết hạn. Đăng nhập lại để tiếp tục.", 401);
      }
      if (r.status === 429) {
        const error = new ApiError(
          "Quá nhiều lần thử. Máy chủ tạm khóa yêu cầu.",
          429,
        );
        error.retryAfter = r.headers.get("Retry-After");
        throw error;
      }
      if (!r.ok) {
        const data = await r.json().catch((error) => {
          if (error.name === "AbortError") throw error;
          return null;
        });
        if (signal.aborted || sessionVersion !== state.sessionVersion)
          throw new DOMException("Đã hủy hoặc đổi phiên", "AbortError");
        const detail = data?.detail;
        throw new ApiError(
          typeof detail === "string" && detail.trim() && detail !== "Not Found"
            ? detail
            : "Không tải được ảnh.",
          r.status,
        );
      }
      const imageUrl = URL.createObjectURL(await r.blob());
      if (signal.aborted || sessionVersion !== state.sessionVersion) {
        URL.revokeObjectURL(imageUrl);
        throw new DOMException("Đã hủy hoặc đổi phiên", "AbortError");
      }
      return imageUrl;
    },
  );
}

export async function uploadFileSha256(file) {
  if (!globalThis.crypto?.subtle?.digest)
    throw new Error("Cần kết nối HTTPS hoặc mở ứng dụng trên máy này để xác nhận bên ảnh.");
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
}

export async function taiLenTep(
  tep,
  studyId,
  side,
  onProgress,
  signal,
  leaseHeaders = {},
  idempotencyKey,
) {
  const digest = await uploadFileSha256(tep);
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    let settled = false;
    let abortListener;
    const settle = (complete, value) => {
      if (settled) return;
      settled = true;
      if (abortListener) signal?.removeEventListener("abort", abortListener);
      complete(value);
    };
    xhr.open("POST", "/api/upload");
    xhr.timeout = UPLOAD_REQUEST_TIMEOUT_MS;
    const sessionVersion = state.sessionVersion;
    for (const [name, value] of Object.entries(cookieSessionHeaders("POST")))
      xhr.setRequestHeader(name, value);
    if (idempotencyKey) xhr.setRequestHeader("Idempotency-Key", idempotencyKey);
    for (const [name, value] of Object.entries(leaseHeaders)) {
      if (value) xhr.setRequestHeader(name, value);
    }
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable)
        onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onerror = () => settle(reject, new ApiError("Mất kết nối khi tải ảnh.", 0));
    xhr.onabort = () => settle(reject, new DOMException("Đã hủy", "AbortError"));
    xhr.ontimeout = () => settle(
      reject,
      new ApiError("Tải ảnh quá thời gian chờ 10 phút. Có thể thử lại; ảnh đã ghi nhận sẽ được phát lại an toàn.", 408),
    );
    xhr.onload = () => {
      if (sessionVersion !== state.sessionVersion)
        return settle(reject, new DOMException("Đã đổi phiên", "AbortError"));
      let data;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        return settle(reject,
          new ApiError("Phản hồi tải ảnh không hợp lệ.", xhr.status),
        );
      }
      if (xhr.status === 401)
        window.dispatchEvent(new CustomEvent("ova:expired"));
      xhr.status >= 200 && xhr.status < 300
        ? settle(resolve, data)
        : settle(
            reject,
            new ApiError(
              typeof data.detail === "string"
                ? data.detail
                : "Không tải được ảnh.",
              xhr.status,
            ),
          );
    };
    const form = new FormData();
    form.append("file", tep);
    form.append("study_id", studyId);
    form.append("laterality", side);
    form.append("laterality_confirmation", `${side}:${digest}`);
    if (signal?.aborted)
      return settle(reject, new DOMException("Đã hủy", "AbortError"));
    abortListener = () => xhr.abort();
    signal?.addEventListener("abort", abortListener, { once: true });
    xhr.send(form);
  });
}
