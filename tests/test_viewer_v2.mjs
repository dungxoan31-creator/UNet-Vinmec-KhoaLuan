import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

test("viewerImageSelect indicates when an ovary side has more than one image (V2)", () => {
  const code = fs.readFileSync(path.resolve("frontend/app/viewer.js"), "utf8");
  assert.match(code, /c\.images\.filter\(.*laterality.*length > 1/);
});

test("viewer menu omits duplicate logout button (V5)", () => {
  const code = fs.readFileSync(path.resolve("frontend/app/viewer.js"), "utf8");
  assert.doesNotMatch(code, /viewer-more-menu[\s\S]*?button\("Đăng xuất",\s*"logout"/);
});

test("viewer 404 recovers offline draft if available (G5)", () => {
  const code = fs.readFileSync(path.resolve("frontend/app/viewer.js"), "utf8");
  assert.match(code, /Ca này không còn được phân công cho bạn; bản nháp chưa lưu vẫn ở trên thiết bị/);
  assert.match(code, /data-action="download-conflict"/);
  assert.match(code, /download\(`ban-nhap-ca-\$\{id\}\.json`,/);
});

