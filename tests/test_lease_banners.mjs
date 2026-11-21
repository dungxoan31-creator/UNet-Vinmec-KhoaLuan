import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const viewerPath = path.resolve("frontend/app/viewer.js");
const leasesPath = path.resolve("frontend/app/leases.js");

test("viewer template does not render a duplicate lease.label banner alongside leaseLostNotice", () => {
  const code = fs.readFileSync(viewerPath, "utf8");
  assert.doesNotMatch(
    code,
    /\$\{\s*lease\s*&&\s*lease\.label\s*\?\s*'<div class="banner info small">'/,
    "duplicate lease.label banner must be removed",
  );
});

test("leases labels distinguish user own tabs/devices from other users", () => {
  const code = fs.readFileSync(leasesPath, "utf8");
  assert.match(
    code,
    /Ca đang mở ở cửa sổ\/thiết bị khác của bạn/,
    "should have banner for own tabs or devices",
  );
  assert.match(
    code,
    /owner_is_self/,
    "should check owner_is_self from server response",
  );
});
