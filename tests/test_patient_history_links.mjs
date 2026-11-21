import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

test("patient history timeline links to #report/ for completed cases and #viewer/ for open images", () => {
  const code = fs.readFileSync(path.resolve("frontend/app/patients.js"), "utf8");
  assert.match(code, /#report\/\$\{/);
  assert.match(code, /Xem phiếu/);
  assert.match(code, /#viewer\/\$\{/);
  assert.match(code, /Mở ảnh/);
});
