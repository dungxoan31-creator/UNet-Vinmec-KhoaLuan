import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";

const viewer = fs.readFileSync(new URL("../frontend/app/viewer.js", import.meta.url), "utf8");
const report = fs.readFileSync(new URL("../frontend/app/report-preview.js", import.meta.url), "utf8");

test("blocked research export is a clear notice, not a clickable action", () => {
  assert.match(viewer, /role="note"[^>]*>[\s\S]*Xuất tham khảo đang khóa/);
  assert.doesNotMatch(viewer, /button\("Tải kết quả tham khảo",\s*"export-research"/);
  assert.doesNotMatch(viewer, /researchExportButton\.onclick/);

  assert.match(report, /role="note"[^>]*>[\s\S]*Xuất tham khảo đang khóa/);
  assert.doesNotMatch(report, /button\("Tải hồ sơ kết quả",\s*"export-research"/);
  assert.doesNotMatch(report, /exportBtn\.onclick/);
});
