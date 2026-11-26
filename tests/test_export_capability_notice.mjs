import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";

const viewer = fs.readFileSync(new URL("../frontend/app/viewer.js", import.meta.url), "utf8");
const report = fs.readFileSync(new URL("../frontend/app/report-preview.js", import.meta.url), "utf8");

test("retired research export and preliminary signing have no controls or notices", () => {
  assert.doesNotMatch(viewer, /Xuất tham khảo đang khóa|Ký sơ bộ|data-action=sign/);
  assert.doesNotMatch(viewer, /button\("Tải kết quả tham khảo",\s*"export-research"/);
  assert.doesNotMatch(viewer, /researchExportButton\.onclick/);

  assert.match(report, /role="note"[^>]*>[\s\S]*Chưa đủ điều kiện in hoặc lưu PDF/);
  assert.doesNotMatch(report, /Xuất tham khảo đang khóa|consent và khử định danh/);
  assert.doesNotMatch(report, /button\("Tải hồ sơ kết quả",\s*"export-research"/);
  assert.doesNotMatch(report, /exportBtn\.onclick/);
});
