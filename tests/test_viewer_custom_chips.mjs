import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const thuMucGoc = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

test("viewer.js provides custom clinical tag management and consistency check", () => {
  const code = fs.readFileSync(path.join(thuMucGoc, "frontend/app/viewer.js"), "utf8");
  assert.match(code, /add-custom-chip|data-action="add-chip"/, "viewer must allow adding custom chips");
  assert.match(code, /remove-custom-chip|data-remove-chip/, "viewer must allow removing custom chips");
});

test("morphology chips append to the free-text description, never to the IOTA class", () => {
  const code = fs.readFileSync(path.join(thuMucGoc, "frontend/app/viewer.js"), "utf8");
  assert.doesNotMatch(code, /anh\.morphology = \[anh\.morphology, b\.dataset\.chip\]/);
  assert.match(code, /anh\.morphologyDesc = \[anh\.morphologyDesc, b\.dataset\.chip\]/);
});
