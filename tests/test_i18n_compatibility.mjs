import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

test('cached UI can still import statusLabels after the Vietnamese rename', async () => {
  const { statusLabels, danhSachNhanTrangThai } = await import('../frontend/app/i18n.js');
  assert.ok(statusLabels);
  assert.equal(statusLabels, danhSachNhanTrangThai);
  assert.equal(statusLabels.UPLOADED, 'Đã tải lên');
});

test("navigation calls the intake page 'Tiếp nhận' and UI never says 'khách hàng'", async () => {
  const { t } = await import("../frontend/app/i18n.js");
  assert.equal(t("intake", "vi"), "Tiếp nhận");
  assert.equal(t("intake", "en"), "Intake");
  const intake = fs.readFileSync(path.resolve("frontend/app/intake.js"), "utf8");
  assert.doesNotMatch(intake, /[Kk]hách hàng/);
});
