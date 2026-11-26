import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const rootDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const viewerPath = path.join(rootDir, "frontend/app/viewer.js");

test("viewer.js does not render the 'Khám xong' button", () => {
  const code = fs.readFileSync(viewerPath, "utf8");
  assert.doesNotMatch(
    code,
    /button\(\s*["']Khám xong["'],\s*["']lock-case["']/,
    "Workstation toolbar must not include 'Khám xong' button [data-action=lock-case]"
  );
  assert.doesNotMatch(
    code,
    /data-action=["']lock-case["']/,
    "Workstation must not include lock-case action"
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

test("quick print never locks the case", () => {
  const code = fs.readFileSync(viewerPath, "utf8");
  const start = code.indexOf("const triggerQuickPrint = async");
  const end = code.indexOf('$("[data-action=report]").onclick', start);
  assert.ok(start > 0 && end > start, "triggerQuickPrint and report click handler must exist");
  const quickPrint = code.slice(start, end);
  assert.doesNotMatch(quickPrint, /\/lock/, "quick print must not call the lock endpoint");
  assert.doesNotMatch(quickPrint, /LOCKED/, "quick print must not mark the case LOCKED");
});

test("viewer.js enables editing only during an active exam with an editable report", () => {
  const code = fs.readFileSync(viewerPath, "utf8");
  assert.match(code, /readonly\s*=.*c\.exam_status !== "IN_PROGRESS" \|\| isReportFinal\(c\)/);
  assert.match(code, /const canEditCanvas = \(\) =>[\s\S]*?c\.exam_status === "IN_PROGRESS" && !isReportFinal\(c\)/);
});

test("viewer.js does not bind lock-case handler or 'Khám xong' modal", () => {
  const code = fs.readFileSync(viewerPath, "utf8");
  assert.doesNotMatch(
    code,
    /\[data-action=lock-case\]/,
    "viewer.js must not bind event handler to [data-action=lock-case]"
  );
  assert.doesNotMatch(
    code,
    /modal\(\s*"Khám xong"/,
    "'Khám xong' modal must not be present"
  );
});

test("saving a review never navigates to another patient's case", () => {
  const code = fs.readFileSync(viewerPath, "utf8");
  assert.doesNotMatch(code, /continueAfterReview/);
  const start = code.indexOf("const saveCurrentReview");
  const body = code.slice(start, code.indexOf("async function finishCase", start));
  assert.ok(start > 0);
  assert.doesNotMatch(body, /ova:next-case/);
  const help = fs.readFileSync(path.join(rootDir, "frontend/app/personal.js"), "utf8");
  assert.doesNotMatch(help, /chuyển (sang )?ca tiếp theo/);
});

test("finish-case completes the exam after a clean save; Ctrl+S only saves", () => {
  const code = fs.readFileSync(viewerPath, "utf8");
  const fn = code.slice(code.indexOf("async function finishCase"), code.indexOf("async function finishCase") + 2500);
  assert.match(fn, /saveReviewAndAcknowledge\(/);
  assert.match(fn, /changeExamStatus\([^)]*"complete"/);
  assert.match(fn, /Hoàn tất ca khám/);
  assert.match(code, /button\("Hoàn tất ca khám", "save-review", "primary"/);
});


