import test from "node:test";
import assert from "node:assert/strict";
import { webcrypto } from "node:crypto";

class Storage {
  values = new Map();
  getItem(key) { return this.values.get(key) ?? null; }
  setItem(key, value) { this.values.set(key, String(value)); }
  removeItem(key) { this.values.delete(key); }
}

test("late heartbeat cannot restore local lease after release or overlap", async () => {
  globalThis.localStorage = new Storage();
  globalThis.sessionStorage = new Storage();
  globalThis.window = new EventTarget();
  Object.defineProperty(globalThis, "navigator", { value: { onLine: true }, configurable: true });
  Object.defineProperty(globalThis, "crypto", { value: webcrypto, configurable: true });
  const originalInterval = globalThis.setInterval;
  const originalClear = globalThis.clearInterval;
  const originalFetch = globalThis.fetch;
  let heartbeat;
  globalThis.setInterval = callback => { heartbeat = callback; return 1; };
  globalThis.clearInterval = () => {};
  let resolveHeartbeat;
  let posts = 0;
  globalThis.fetch = async (_url, options) => {
    if (options.method === "DELETE") return new Response('{}');
    posts++;
    if (posts === 1) return Response.json({ granted: true, lease_token: "initial-token" });
    return new Promise(resolve => { resolveHeartbeat = resolve; });
  };
  try {
    const { state } = await import("../frontend/app/state.js");
    state.user = { id: "synthetic-doctor" };
    state.sessionVersion += 1;
    state.capabilities.case_leases = true;
    const { acquireLease } = await import("../frontend/app/leases.js");
    const lease = await acquireLease("synthetic-case", () => {});
    const pending = heartbeat();
    await Promise.resolve();
    await heartbeat();
    assert.equal(posts, 2, "a second heartbeat must not overlap");
    lease.release();
    resolveHeartbeat(Response.json({ granted: true, lease_token: "initial-token" }));
    await pending;
    assert.equal(localStorage.getItem("ova.lease.live.synthetic-case"), null);
    assert.equal(sessionStorage.getItem("ova.server-lease.synthetic-case"), null);
  } finally {
    globalThis.setInterval = originalInterval;
    globalThis.clearInterval = originalClear;
    globalThis.fetch = originalFetch;
  }
});

test("heartbeat failure reports lease loss and stops edit-session renewal", async () => {
  globalThis.localStorage = new Storage();
  globalThis.sessionStorage = new Storage();
  globalThis.window = new EventTarget();
  Object.defineProperty(globalThis, "navigator", { value: { onLine: true }, configurable: true });
  Object.defineProperty(globalThis, "crypto", { value: webcrypto, configurable: true });
  const originalInterval = globalThis.setInterval;
  const originalClear = globalThis.clearInterval;
  const originalFetch = globalThis.fetch;
  let heartbeat;
  globalThis.setInterval = callback => { heartbeat = callback; return 1; };
  globalThis.clearInterval = () => {};
  let posts = 0;
  globalThis.fetch = async (_url, options) => {
    if (options.method === "DELETE") return new Response(null, { status: 204 });
    posts++;
    if (posts === 1) return Response.json({ granted: true, lease_token: "renewable-lease-token" });
    return Response.json({ detail: "storage unavailable" }, { status: 503 });
  };
  try {
    const { state } = await import("../frontend/app/state.js");
    state.user = { id: "synthetic-doctor" };
    state.sessionVersion += 1;
    state.capabilities.case_leases = true;
    const { acquireLease } = await import("../frontend/app/leases.js");
    const lostMessages = [];
    const lease = await acquireLease("lease-recovery-case", message => lostMessages.push(message));

    // Per L-3, lease renewal tolerates 1 network failure; 2 consecutive failures lose the lease
    await heartbeat();
    await heartbeat();

    assert.equal(posts, 3);
    assert.equal(lostMessages.length, 1);
    assert.match(lostMessages[0], /Mất quyền giữ phiên chỉnh sửa/);
    lease.release();
  } finally {
    globalThis.setInterval = originalInterval;
    globalThis.clearInterval = originalClear;
    globalThis.fetch = originalFetch;
  }
});

test("one failed renewal is tolerated; two consecutive failures lose the lease", async () => {
  globalThis.localStorage = new Storage();
  globalThis.sessionStorage = new Storage();
  globalThis.window = new EventTarget();
  Object.defineProperty(globalThis, "navigator", { value: { onLine: true }, configurable: true });
  Object.defineProperty(globalThis, "crypto", { value: webcrypto, configurable: true });
  const originalInterval = globalThis.setInterval;
  const originalClear = globalThis.clearInterval;
  const originalFetch = globalThis.fetch;
  let heartbeat;
  globalThis.setInterval = callback => { heartbeat = callback; return 1; };
  globalThis.clearInterval = () => {};
  let posts = 0;
  globalThis.fetch = async (_url, options) => {
    if (options.method === "DELETE") return new Response(null, { status: 204 });
    posts++;
    if (posts === 1) return Response.json({ granted: true, lease_token: "renewable-lease-token" });
    throw new TypeError("Failed to fetch");
  };
  try {
    const { state } = await import("../frontend/app/state.js");
    state.user = { id: "synthetic-doctor" };
    state.sessionVersion += 1;
    state.capabilities.case_leases = true;
    const { acquireLease } = await import("../frontend/app/leases.js");
    const lostMessages = [];
    const lease = await acquireLease("lease-tolerant-case", message => lostMessages.push(message));

    // First renewal failure should be tolerated
    await heartbeat();
    assert.equal(posts, 2);
    assert.equal(lostMessages.length, 0, "first network failure must be tolerated");

    // Second renewal failure should trigger lease loss
    await heartbeat();
    assert.equal(posts, 3);
    assert.equal(lostMessages.length, 1, "two consecutive failures must lose lease");
    assert.match(lostMessages[0], /Mất quyền giữ phiên chỉnh sửa/);
    lease.release();
  } finally {
    globalThis.setInterval = originalInterval;
    globalThis.clearInterval = originalClear;
    globalThis.fetch = originalFetch;
  }
});

test("server refusal still loses immediately", async () => {
  globalThis.localStorage = new Storage();
  globalThis.sessionStorage = new Storage();
  globalThis.window = new EventTarget();
  Object.defineProperty(globalThis, "navigator", { value: { onLine: true }, configurable: true });
  Object.defineProperty(globalThis, "crypto", { value: webcrypto, configurable: true });
  const originalInterval = globalThis.setInterval;
  const originalClear = globalThis.clearInterval;
  const originalFetch = globalThis.fetch;
  let heartbeat;
  globalThis.setInterval = callback => { heartbeat = callback; return 1; };
  globalThis.clearInterval = () => {};
  let posts = 0;
  globalThis.fetch = async (_url, options) => {
    if (options.method === "DELETE") return new Response(null, { status: 204 });
    posts++;
    if (posts === 1) return Response.json({ granted: true, lease_token: "renewable-lease-token" });
    return Response.json({ granted: false });
  };
  try {
    const { state } = await import("../frontend/app/state.js");
    state.user = { id: "synthetic-doctor" };
    state.sessionVersion += 1;
    state.capabilities.case_leases = true;
    const { acquireLease } = await import("../frontend/app/leases.js");
    const lostMessages = [];
    const lease = await acquireLease("lease-refusal-case", message => lostMessages.push(message));

    await heartbeat();
    assert.equal(posts, 2);
    assert.equal(lostMessages.length, 1, "server refusal must lose lease immediately");
    assert.match(lostMessages[0], /Mất quyền giữ phiên chỉnh sửa/);
    lease.release();
  } finally {
    globalThis.setInterval = originalInterval;
    globalThis.clearInterval = originalClear;
    globalThis.fetch = originalFetch;
  }
});

test("case lease exposes its server revision and accepts a write acknowledgement", async () => {
  globalThis.localStorage = new Storage();
  globalThis.sessionStorage = new Storage();
  globalThis.window = new EventTarget();
  Object.defineProperty(globalThis, "navigator", { value: { onLine: true }, configurable: true });
  Object.defineProperty(globalThis, "crypto", { value: webcrypto, configurable: true });
  const originalInterval = globalThis.setInterval;
  const originalClear = globalThis.clearInterval;
  const originalFetch = globalThis.fetch;
  let heartbeat;
  globalThis.setInterval = callback => { heartbeat = callback; return 1; };
  globalThis.clearInterval = () => {};
  globalThis.fetch = async (_url, options) => options.method === "DELETE"
    ? new Response(null, { status: 204 })
    : Response.json({
      granted: true,
      lease_token: "revision-aware-lease-token",
      expected_review_revision: 9,
    });
  try {
    const { state } = await import("../frontend/app/state.js");
    state.user = { id: "synthetic-doctor" };
    state.sessionVersion += 1;
    state.capabilities.case_leases = true;
    const { acquireLease } = await import("../frontend/app/leases.js");
    const lease = await acquireLease("revision-aware-case", () => {});

    assert.equal(lease.expectedRevision(), 9);
    const pending = heartbeat();
    assert.equal(lease.acknowledgeRevision(10), true);
    await pending;
    assert.equal(lease.expectedRevision(), 10);
    assert.equal(lease.acknowledgeRevision(-1), false);
    globalThis.fetch = async () => new Response(null, { status: 503 });
    await lease.release();
    assert.equal(sessionStorage.getItem("ova.server-lease.revision-aware-case"), "revision-aware-lease-token");
  } finally {
    globalThis.setInterval = originalInterval;
    globalThis.clearInterval = originalClear;
    globalThis.fetch = originalFetch;
  }
});

