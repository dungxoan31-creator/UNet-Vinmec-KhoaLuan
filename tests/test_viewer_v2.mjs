import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

test("viewerImageSelect indicates when an ovary side has more than one image (V2)", () => {
  const code = fs.readFileSync(path.resolve("frontend/app/viewer.js"), "utf8");
  assert.match(code, /c\.images\.filter\(.*laterality.*length > 1/);
});
