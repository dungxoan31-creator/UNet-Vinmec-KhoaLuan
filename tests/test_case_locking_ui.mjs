import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const rootDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const viewerPath = path.join(rootDir, "frontend/app/viewer.js");

test("viewer.js renders the 'Khám xong' button that locks the case", () => {
  const code = fs.readFileSync(viewerPath, "utf8");
  assert.match(
    code,
    /button\(\s*["']Khám xong["'],\s*["']lock-case["']/,
    "Workstation toolbar must include 'Khám xong' button [data-action=lock-case]"
  );
});

test("viewer.js displays read-only banner when case is LOCKED", () => {
  const code = fs.readFileSync(viewerPath, "utf8");
  assert.match(
    code,
    /Ca khám đã được khóa hồ sơ lâm sàng\.\s*Dữ liệu và hình ảnh ở chế độ chỉ đọc\./,
    "Workstation must display read-only freeze notice banner when case is LOCKED"
  );
});

test("quick print never locks the case; only 'Khám xong' does", () => {
  const code = fs.readFileSync(viewerPath, "utf8");
  const start = code.indexOf("const triggerQuickPrint = async");
  const end = code.indexOf("const lockButton =", start);
  assert.ok(start > 0 && end > start, "triggerQuickPrint and the lock button handler must both exist");
  const quickPrint = code.slice(start, end);
  assert.doesNotMatch(quickPrint, /\/lock/, "quick print must not call the lock endpoint");
  assert.doesNotMatch(quickPrint, /LOCKED/, "quick print must not mark the case LOCKED");
  const lockHandler = code.slice(end, code.indexOf('$("[data-action=report]").onclick', end));
  assert.match(lockHandler, /\/api\/cases\/[^"']*\/lock/, "'Khám xong' must call POST /api/cases/{study_id}/lock");
  assert.match(lockHandler, /c\.status\s*=\s*["']LOCKED["']/);
  // modal() keeps the dialog open after submit; the handler must close it and re-enable the button on failure.
  assert.match(lockHandler, /dialog\.close\(\)/, "'Khám xong' must close its confirmation dialog");
  assert.match(lockHandler, /catch \(err\) \{[^}]*lockButton\.disabled = false/, "a failed lock must re-enable 'Khám xong'");
});

test("viewer.js freezes edit controls for every examined status", () => {
  const code = fs.readFileSync(viewerPath, "utf8");
  assert.match(
    code,
    /EXAMINED_CASE_STATUSES\s*=\s*new Set\(\["REVIEWED",\s*"SIGNED_PRELIM",\s*"APPROVED",\s*"LOCKED"\]\)/,
  );
  assert.match(code, /readonly\s*=[\s\S]*?\|\|\s*EXAMINED_CASE_STATUSES\.has\(c\.status\)/);
  assert.match(code, /const canEditCanvas = \(\) =>[\s\S]*?!EXAMINED_CASE_STATUSES\.has\(c\.status\)/);
});

test("viewer.js binds lock-case button to confirm modal and API lock call", () => {
  const code = fs.readFileSync(viewerPath, "utf8");
  assert.match(
    code,
    /\[data-action=lock-case\]/,
    "viewer.js must bind event handler to [data-action=lock-case]"
  );
  assert.match(
    code,
    /modal\(\s*"Khám xong"/,
    "'Khám xong' must show a confirmation modal before locking"
  );
});
