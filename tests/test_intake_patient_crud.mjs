import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const thuMucGoc = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

test("intake.js implements facility patient CRUD without source PID entry", () => {
  const code = fs.readFileSync(path.join(thuMucGoc, "frontend/app/intake.js"), "utf8");
  const form = fs.readFileSync(path.join(thuMucGoc, "frontend/app/intake-window.js"), "utf8");
  assert.match(code, /data-edit-patient/, "intake.js must have data-edit-patient buttons");
  assert.doesNotMatch(code, /data-delete-patient/, "intake must not offer patient deletion");
  assert.match(form, /display_name: validateFullName/, "the shared form validates patient names");
  assert.match(form, /birth_date: validateBirthDate/, "the shared form validates the birth date");
  assert.doesNotMatch(form + code, /name=["']pid["']/, "intake must not require a source PID");
  assert.match(form, /form-validator\.js/, "the shared form uses the validation module");
});
