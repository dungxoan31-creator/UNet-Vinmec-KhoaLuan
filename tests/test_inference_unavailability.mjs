import assert from 'node:assert/strict';
import test from 'node:test';
import { request } from '../frontend/app/api.js';
import { thongBaoThatBaiSuyLuan } from '../frontend/app/upload.js';

test('blocked model reason reaches intake and explains why retry cannot enable AI', async t => {
  const previous = globalThis.fetch;
  const online = Object.getOwnPropertyDescriptor(navigator, 'onLine');
  Object.defineProperty(navigator, 'onLine', { configurable: true, value: true });
  t.after(() => {
    globalThis.fetch = previous;
    if (online) Object.defineProperty(navigator, 'onLine', online);
    else delete navigator.onLine;
  });
  globalThis.fetch = async () => Response.json({ detail: 'Model blocked' }, {
    status: 503, headers: { 'X-Model-Unavailability-Reason': 'CANDIDATE_ONLY' },
  });
  await assert.rejects(request('/api/predict/synthetic-image', { method: 'POST' }), error => {
    assert.equal(error.modelUnavailabilityReason, 'CANDIDATE_ONLY');
    assert.match(thongBaoThatBaiSuyLuan(error), /kiểm định/);
    assert.doesNotMatch(thongBaoThatBaiSuyLuan(error), /thử lại sau/i);
    return true;
  });
  assert.match(thongBaoThatBaiSuyLuan({ status: 503 }), /thử lại/i);
  assert.equal(thongBaoThatBaiSuyLuan({ message: 'Specific quality failure', status: 422 }), 'Specific quality failure');
});

test('an invalid AI result is not reported as a temporarily unavailable service', () => {
  const invalid = thongBaoThatBaiSuyLuan({ status: 502, modelUnavailabilityReason: 'INVALID_MODEL_OUTPUT' });
  assert.match(invalid, /không hợp lệ/);
  assert.doesNotMatch(invalid, /tạm thời không khả dụng/);
  assert.match(invalid, /vẽ tay/);
});

test('inference failure UI renders single alert container and primary manual fallback button', async () => {
  const fs = await import('node:fs');
  const path = await import('node:path');
  const uploadCode = fs.readFileSync(path.resolve('frontend/app/upload.js'), 'utf8');
  const intakeCode = fs.readFileSync(path.resolve('frontend/app/intake.js'), 'utf8');

  assert.match(intakeCode, /<div id="intakeError"><\/div>/, 'intakeError container should not duplicate role=alert');
  assert.match(uploadCode, /Tiếp tục bằng vẽ tay/);
  assert.match(uploadCode, /"manual-fallback",\s*"primary"/);
  assert.doesNotMatch(uploadCode, /"Chưa hoàn tất khám"/);
});

test('H3: image decode failure toast includes file name and supported extensions', async () => {
  const fs = await import('node:fs');
  const path = await import('node:path');
  const intakeCode = fs.readFileSync(path.resolve('frontend/app/intake.js'), 'utf8');
  assert.match(intakeCode, /Không giải mã được ảnh “\$\{tep\.name\}”\. Chọn tệp PNG\/JPG\/DICOM khác\./);
});

