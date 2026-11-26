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

test("echo chips toggle structured findings, never the IOTA class or the notes text", async () => {
  const code = fs.readFileSync(path.join(thuMucGoc, "frontend/app/viewer.js"), "utf8");
  assert.doesNotMatch(code, /anh\.morphology = \[anh\.morphology, b\.dataset\.chip\]/);
  assert.doesNotMatch(code, /anh\.notes = \[anh\.notes\?\.trim\(\), chip\]/, "chips no longer write into the notes");
  assert.match(code, /toggleEchoFeature\(b\.dataset\.chip\)/);
  assert.match(code, /anh\.morphologyDesc = next\.join\("; "\)/, "selected chips persist in the saved description field");
  const { echoFeaturesOf } = await import("../frontend/app/viewer.js");
  assert.deepEqual(echoFeaturesOf({ morphologyDesc: "Bóng cản âm; Thành mỏng, nhẵn" }), ["Bóng cản âm", "Thành mỏng, nhẵn"]);
  assert.deepEqual(echoFeaturesOf({}), []);
});
