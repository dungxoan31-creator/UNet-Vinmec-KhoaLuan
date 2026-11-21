import assert from "node:assert/strict";
import test from "node:test";
import { state } from "../frontend/app/state.js";
import { formatStudyDate, renderWorklist } from "../frontend/app/worklist.js";

test("study timestamps preserve local wall time and omit seconds", () => {
  assert.equal(formatStudyDate("2026-11-02 09:15"), "02/11/2026 09:15");
  assert.equal(formatStudyDate("2026-11-02T09:15:42"), "02/11/2026 09:15");
  assert.equal(formatStudyDate("2026-11-02"), "02/11/2026");
  assert.equal(formatStudyDate(null), "—");
  assert.equal(formatStudyDate("invalid"), "—");
});

test("zoned timestamps convert to the browser timezone, including day rollover", () => {
  const previous = process.env.TZ;
  try {
    process.env.TZ = "Asia/Ho_Chi_Minh";
    assert.equal(formatStudyDate("2026-11-02T20:15:42Z"), "03/11/2026 03:15");
    assert.equal(formatStudyDate("2026-11-03T03:15:42+07:00"), "03/11/2026 03:15");
  } finally {
    if (previous === undefined) delete process.env.TZ;
    else process.env.TZ = previous;
  }
});

test("table and grid use the Visit number even when a legacy study code exists", async (t) => {
  const media = { matches: false, addEventListener() {}, removeEventListener() {} };
  t.mock.method(globalThis, "fetch", async () => Response.json({
    items: [{ study_id: "synthetic-study", study_code: "STD-261118-ABCD", visit_no: "000186" }],
    total: 1,
  }));
  const navigatorDescriptor = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { onLine: true } });
  globalThis.window = { matchMedia: () => media };
  const { user: previousUser, queue: previousQueue } = state;
  state.user = { id: "doctor", role: "DOCTOR" };
  t.after(() => {
    if (navigatorDescriptor) Object.defineProperty(globalThis, "navigator", navigatorDescriptor);
    else delete globalThis.navigator;
    delete globalThis.window;
    state.user = previousUser;
    state.queue = previousQueue;
  });

  const elements = new Map();
  const root = {
    isConnected: true,
    querySelector(selector) {
      if (!elements.has(selector)) {
        elements.set(selector, { value: "", innerHTML: "", setAttribute() {} });
      }
      return elements.get(selector);
    },
    querySelectorAll() { return []; },
  };
  const cleanup = await renderWorklist(root);
  t.after(cleanup);

  const results = root.querySelector("#caseResults");
  assert.match(results.innerHTML, /<strong>000186<\/strong>/);
  assert.doesNotMatch(results.innerHTML, /STD-261118-ABCD/);

  root.querySelector("#caseGridView").onclick();
  assert.match(results.innerHTML, /worklist-grid-card/);
  assert.match(results.innerHTML, /<strong>000186<\/strong>/);
  assert.doesNotMatch(results.innerHTML, /STD-261118-ABCD/);
});

test("worklist source does not contain 'Lưu bộ lọc' and persists filters in sessionStorage", async () => {
  const fs = await import("node:fs");
  const path = await import("node:path");
  const code = fs.readFileSync(path.resolve("frontend/app/worklist.js"), "utf8");
  assert.doesNotMatch(code, /Lưu bộ lọc/);
  assert.match(code, /sessionStorage/);
  assert.match(code, /ova\.worklist\./);
});
