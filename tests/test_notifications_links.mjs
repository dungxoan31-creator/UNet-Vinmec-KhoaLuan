import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

test("notifications link directly to #viewer/ and format timestamps with vi-VN", () => {
  const code = fs.readFileSync(path.resolve("frontend/app/notifications.js"), "utf8");
  assert.doesNotMatch(code, /href="#case\//);
  assert.match(code, /href="#viewer\//);
  assert.match(code, /toLocaleString\("vi-VN"\)/);
});
