import test from 'node:test';
import assert from 'node:assert/strict';

test('cached UI can still import statusLabels after the Vietnamese rename', async () => {
  const { statusLabels, danhSachNhanTrangThai } = await import('../frontend/app/i18n.js');
  assert.ok(statusLabels);
  assert.equal(statusLabels, danhSachNhanTrangThai);
  assert.equal(statusLabels.UPLOADED, 'Đã tải lên');
});
