import test from "node:test";
import assert from "node:assert/strict";
import { state } from "../frontend/app/state.js";
import { protectedImage, request, taiLenTep } from "../frontend/app/api.js";

test("late response from an older cookie session is discarded even for the same user", async () => {
  const oldFetch = globalThis.fetch;
  const oldNavigator = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  let deliver;
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { onLine: true } });
  state.user = { id: "doctor-a" };
  const oldSessionVersion = state.sessionVersion;
  state.sessionVersion = oldSessionVersion + 1;
  globalThis.fetch = () => new Promise(resolve => { deliver = resolve; });
  try {
    const pending = request("/api/example");
    state.sessionVersion += 1;
    deliver(Response.json({ value: "stale" }));
    await assert.rejects(pending, error => error.name === "AbortError");
  } finally {
    globalThis.fetch = oldFetch;
    if (oldNavigator) Object.defineProperty(globalThis, "navigator", oldNavigator);
    else delete globalThis.navigator;
    state.user = null;
    state.sessionVersion = oldSessionVersion;
  }
});

test("a stale 401 cannot expire the replacement session", async () => {
  const oldFetch = globalThis.fetch;
  const oldWindow = globalThis.window;
  const oldNavigator = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  let deliver;
  let expired = false;
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { onLine: true } });
  globalThis.window = { dispatchEvent() { expired = true; } };
  state.user = { id: "doctor-a" };
  const oldSessionVersion = state.sessionVersion;
  state.sessionVersion = oldSessionVersion + 1;
  globalThis.fetch = () => new Promise(resolve => { deliver = resolve; });
  try {
    const pending = request("/api/example");
    state.sessionVersion += 1;
    deliver(new Response("{}", { status: 401 }));
    await assert.rejects(pending, error => error.name === "AbortError");
    assert.equal(expired, false);
  } finally {
    globalThis.fetch = oldFetch;
    globalThis.window = oldWindow;
    if (oldNavigator) Object.defineProperty(globalThis, "navigator", oldNavigator);
    else delete globalThis.navigator;
    state.user = null;
    state.sessionVersion = oldSessionVersion;
  }
});

test("browser requests use same-origin cookies and double-submit CSRF without bearer storage", async () => {
  const oldFetch = globalThis.fetch;
  const oldDocument = globalThis.document;
  const oldNavigator = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  let options;
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { onLine: true } });
  globalThis.document = { cookie: "ova_csrf_token=csrf%2Fvalue" };
  globalThis.fetch = async (_path, requestOptions) => {
    options = requestOptions;
    return Response.json({ status: "NOOP" });
  };
  try {
    await request("/api/notifications/read", { method: "POST", body: { ids: [] } });
    assert.equal(options.credentials, "same-origin");
    assert.equal(options.headers.Authorization, undefined);
    assert.equal(options.headers["X-Auth-Mode"], "cookie");
    assert.equal(options.headers["X-CSRF-Token"], "csrf/value");
  } finally {
    globalThis.fetch = oldFetch;
    globalThis.document = oldDocument;
    if (oldNavigator) Object.defineProperty(globalThis, "navigator", oldNavigator);
    else delete globalThis.navigator;
  }
});

test("transport timeout is surfaced as a retryable API error", async () => {
  const oldFetch = globalThis.fetch;
  const oldNavigator = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  let aborted = false;
  Object.defineProperty(globalThis, "navigator", {
    configurable: true,
    value: { onLine: true },
  });
  globalThis.fetch = (_path, { signal }) => new Promise((_resolve, reject) => {
    signal.addEventListener("abort", () => {
      aborted = true;
      reject(new DOMException("Request aborted", "AbortError"));
    }, { once: true });
  });
  try {
    await assert.rejects(
      request("/api/slow", { signal: new AbortController().signal, timeoutMs: 5 }),
      error => error.status === 408 && /phản hồi quá lâu/i.test(error.message),
    );
    assert.equal(aborted, true, "The timed out request must abort its underlying fetch.");
  } finally {
    globalThis.fetch = oldFetch;
    if (oldNavigator) Object.defineProperty(globalThis, "navigator", oldNavigator);
    else delete globalThis.navigator;
  }
});

test("browser fetch failures become localized API errors with recovery guidance", async () => {
  const oldFetch = globalThis.fetch;
  const oldNavigator = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { onLine: true } });
  globalThis.fetch = async () => { throw new TypeError("Failed to fetch"); };
  try {
    await assert.rejects(
      request("/api/example"),
      error => error.status === 0
        && /Không thể kết nối máy chủ.*thử lại/i.test(error.message)
        && !/Failed to fetch/i.test(error.message),
    );
  } finally {
    globalThis.fetch = oldFetch;
    if (oldNavigator) Object.defineProperty(globalThis, "navigator", oldNavigator);
    else delete globalThis.navigator;
  }
});

test("protected image timeout aborts the fetch and surfaces a retryable 408", async () => {
  const oldFetch = globalThis.fetch;
  const oldRouteController = state.routeController;
  let aborted = false;
  state.routeController = null;
  globalThis.fetch = (_path, { signal }) => new Promise((_resolve, reject) => {
    signal.addEventListener("abort", () => {
      aborted = true;
      reject(new DOMException("Request aborted", "AbortError"));
    }, { once: true });
  });
  try {
    await assert.rejects(
      protectedImage("/api/images/slow/source.png", 5),
      error => error.status === 408 && /phản hồi quá lâu/i.test(error.message),
    );
    assert.equal(aborted, true, "A timed out image request must abort its underlying fetch.");
  } finally {
    globalThis.fetch = oldFetch;
    if (oldRouteController === undefined) delete state.routeController;
    else state.routeController = oldRouteController;
  }
});

test("protectedImage shows the server reason for a missing source file", async () => {
  const oldFetch = globalThis.fetch;
  const path = "/api/images/missing/source.png";
  const detail = "Không tìm thấy tệp ảnh gốc trên máy chủ. Vui lòng liên hệ quản trị viên để khôi phục tệp.";
  try {
    globalThis.fetch = async () => Response.json({ detail }, { status: 404 });
    await assert.rejects(protectedImage(path), { status: 404, message: detail });

    globalThis.fetch = async () => new Response("<html>Bad Gateway</html>", { status: 502 });
    await assert.rejects(protectedImage(path), { status: 502, message: "Không tải được ảnh." });
  } finally {
    globalThis.fetch = oldFetch;
  }
});

test("protectedImage dispatches ova:expired event on 401 response", async () => {
  const oldFetch = globalThis.fetch;
  const oldWindow = globalThis.window;
  let expiredFired = false;
  globalThis.window = new EventTarget();
  const listener = () => { expiredFired = true; };
  globalThis.window.addEventListener("ova:expired", listener);
  globalThis.fetch = () => Promise.resolve(new Response("{}", { status: 401 }));
  try {
    await protectedImage("/api/images/unauthorized/source.png");
    assert.fail("Should have thrown");
  } catch (err) {
    assert.equal(err.status, 401);
    assert.match(err.message, /hết hạn/i);
    assert.equal(expiredFired, true);
  } finally {
    globalThis.window?.removeEventListener?.("ova:expired", listener);
    globalThis.fetch = oldFetch;
    globalThis.window = oldWindow;
  }
});

test("upload sends a stable idempotency key and surfaces an abortable retryable timeout", async () => {
  const oldXhr = globalThis.XMLHttpRequest;
  const oldDocument = globalThis.document;
  let xhr;
  let onSend;
  const sent = () => new Promise(resolve => { onSend = resolve; });
  class FakeXhr {
    constructor() {
      this.upload = {};
      this.headers = {};
      xhr = this;
    }
    open(method, duongDan) { this.method = method; this.path = duongDan; }
    setRequestHeader(name, value) { this.headers[name] = value; }
    send(form) { this.form = form; onSend?.(); }
    abort() { this.aborted = true; this.onabort?.(); }
  }
  globalThis.XMLHttpRequest = FakeXhr;
  globalThis.document = { cookie: "ova_csrf_token=upload-csrf-token" };
  try {
    const controller = new AbortController();
    const uploadSent = sent();
    const resultPromise = taiLenTep(
      new Blob(["synthetic-ultrasound-bytes"], { type: "image/png" }),
      "synthetic-study",
      "L",
      () => {},
      controller.signal,
      { "X-Case-Lease-Token": "synthetic-lease" },
      "b8ee983e-ccea-4f8c-9065-42b1183f37b6",
    );
    await uploadSent;
    assert.equal(xhr.method, "POST");
    assert.equal(xhr.path, "/api/upload");
    assert.equal(xhr.timeout, 600_000);
    assert.equal(xhr.headers["X-Auth-Mode"], "cookie");
    assert.equal(xhr.headers["X-CSRF-Token"], "upload-csrf-token");
    assert.equal(xhr.headers["Idempotency-Key"], "b8ee983e-ccea-4f8c-9065-42b1183f37b6");
    assert.equal(xhr.headers["X-Case-Lease-Token"], "synthetic-lease");
    assert.match(xhr.form.get("laterality_confirmation"), /^L:[a-f0-9]{64}$/);
    xhr.status = 200;
    xhr.responseText = '{"image_id":"synthetic-image"}';
    xhr.onload();
    assert.deepEqual(await resultPromise, { image_id: "synthetic-image" });

    const timeoutSent = sent();
    const timeoutPromise = taiLenTep(
      new Blob(["synthetic-ultrasound-bytes"], { type: "image/png" }),
      "synthetic-study",
      "L",
      () => {},
      new AbortController().signal,
      {},
      "b8ee983e-ccea-4f8c-9065-42b1183f37b6",
    );
    await timeoutSent;
    xhr.ontimeout();
    await assert.rejects(
      timeoutPromise,
      error => error.status === 408 && /10 phút/.test(error.message),
    );

    const cancelled = new AbortController();
    cancelled.abort();
    const cancelledPromise = taiLenTep(
      new Blob(["synthetic-ultrasound-bytes"], { type: "image/png" }),
      "synthetic-study",
      "L",
      () => {},
      cancelled.signal,
    );
    await assert.rejects(cancelledPromise, error => error.name === "AbortError");
    assert.equal(xhr.form, undefined, "An already-cancelled upload must not be sent.");
  } finally {
    globalThis.XMLHttpRequest = oldXhr;
    globalThis.document = oldDocument;
  }
});

test("a server 404 explains what is missing; only an absent route reads as unavailable", async () => {
  const oldFetch = globalThis.fetch;
  const oldNavigator = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { onLine: true } });
  state.user = { id: "doctor-a" };
  try {
    globalThis.fetch = async () => Response.json({ detail: "Không tìm thấy ca khám." }, { status: 404 });
    await assert.rejects(request("/api/cases/missing"),
      error => error.status === 404 && error.message === "Không tìm thấy ca khám.");
    globalThis.fetch = async () => Response.json({ detail: "Not Found" }, { status: 404 });
    await assert.rejects(request("/api/no-such-route"),
      error => error.status === 404 && /chưa khả dụng trên máy chủ/.test(error.message));
  } finally {
    globalThis.fetch = oldFetch;
    if (oldNavigator) Object.defineProperty(globalThis, "navigator", oldNavigator);
    else delete globalThis.navigator;
    state.user = null;
  }
});
