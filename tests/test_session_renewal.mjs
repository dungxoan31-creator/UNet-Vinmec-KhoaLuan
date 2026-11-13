import assert from "node:assert/strict";
import test from "node:test";
import { renewSession } from "../frontend/app/auth.js";
import { state } from "../frontend/app/state.js";

test("failed identity revalidation after refresh clears the old UI session", async () => {
  const oldFetch = globalThis.fetch;
  const oldDocument = globalThis.document;
  const oldWindow = globalThis.window;
  const oldLocation = globalThis.location;
  const oldSessionStorage = globalThis.sessionStorage;
  const oldSetTimeout = globalThis.setTimeout;
  const oldClearTimeout = globalThis.clearTimeout;
  const oldNavigator = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  const priorState = {
    user: state.user,
    sessionVersion: state.sessionVersion,
    case: state.case,
    editing: state.editing,
    draftConflict: state.draftConflict,
    dirty: state.dirty,
    busy: state.busy,
    controller: state.controller,
    cleanup: state.cleanup,
    queue: state.queue,
    pendingReview: state.pendingReview,
  };
  const storage = new Map();
  const toastMessages = [];

  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { onLine: true } });
  globalThis.document = {
    cookie: "",
    createElement: () => ({ remove() {} }),
    querySelector: (selector) => selector === "#toasts"
      ? { append: (node) => toastMessages.push(node.textContent) }
      : null,
  };
  globalThis.window = {};
  globalThis.location = { hash: "#dashboard" };
  globalThis.sessionStorage = {
    setItem: (key, value) => storage.set(key, String(value)),
    getItem: (key) => storage.get(key) ?? null,
    removeItem: (key) => storage.delete(key),
  };
  globalThis.setTimeout = () => 1;
  globalThis.clearTimeout = () => {};
  state.user = { id: "previous-account", role: "ADMIN", roles: ["ADMIN"] };
  state.sessionVersion += 1;
  state.case = { study_id: "synthetic-case" };
  state.editing = { draft: true };
  state.dirty = true;
  globalThis.fetch = async (path) => path === "/api/auth/refresh"
    ? Response.json({ token_type: "cookie", expires_in: 3600 })
    : Response.json({ detail: "identity service unavailable" }, { status: 503 });

  try {
    await renewSession();

    assert.equal(state.user, null);
    assert.equal(state.case, null);
    assert.equal(state.dirty, false);
    assert.equal(globalThis.location.hash, "#expired");
    assert.equal(storage.has("ova.expiry"), false);
    assert.match(toastMessages.at(-1), /identity service unavailable/i);
  } finally {
    globalThis.fetch = oldFetch;
    globalThis.document = oldDocument;
    globalThis.window = oldWindow;
    globalThis.location = oldLocation;
    globalThis.sessionStorage = oldSessionStorage;
    globalThis.setTimeout = oldSetTimeout;
    globalThis.clearTimeout = oldClearTimeout;
    if (oldNavigator) Object.defineProperty(globalThis, "navigator", oldNavigator);
    else delete globalThis.navigator;
    Object.assign(state, priorState);
  }
});
