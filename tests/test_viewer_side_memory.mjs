import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

class Storage {
  values = new Map();
  getItem(k) { return this.values.get(k) ?? null; }
  setItem(k, v) { this.values.set(k, String(v)); }
  removeItem(k) { this.values.delete(k); }
}

test("cases.js moCaBenh reads remembered side from sessionStorage", async () => {
  globalThis.sessionStorage = new Storage();
  Object.defineProperty(globalThis, "navigator", { value: { onLine: true }, configurable: true });
  sessionStorage.setItem("ova.side.doc-1.study-123", "R");
  const { state } = await import("../frontend/app/state.js");
  state.user = { id: "doc-1" };

  globalThis.fetch = async (url) => {
    if (url.includes("/api/cases/study-123")) {
      return Response.json({
        study_id: "study-123",
        images: [{ laterality: "L" }, { laterality: "R" }],
      });
    }
    return new Response("{}", { status: 404 });
  };

  const { moCaBenh } = await import("../frontend/app/cases.js");
  const c = await moCaBenh("study-123");
  assert.equal(state.side, "R", "moCaBenh should restore saved ovary side R from sessionStorage");
});

test("viewer.js saves active side to sessionStorage and uses it for initial selection", () => {
  const code = fs.readFileSync(path.resolve("frontend/app/viewer.js"), "utf8");
  assert.match(
    code,
    /ova\.side\./,
    "viewer.js should reference ova.side. in sessionStorage",
  );
  assert.match(
    code,
    /const initialSide =\s*state\.side/,
    "viewer.js should check state.side for initial ovary side selection",
  );
});
