import test from 'node:test';
import assert from 'node:assert/strict';
import { follicleCountDisplay } from '../frontend/app/viewer.js';

test('missing and failed follicle analyses never appear as zero follicles', () => {
  for (const record of [undefined, {}, { analysis_status: 'FAILED', count: 0, count_in_range: 0 },
    { analysis_status: 'UNAVAILABLE', count: 0 }, { count: null }]) {
    const display = follicleCountDisplay(record, true);
    assert.equal(display.count, '—');
    assert.equal(display.inRange, '—');
    assert.doesNotMatch(display.total, /^0 nang/);
    assert.doesNotMatch(display.empty, /Không có nang/);
  }
  assert.match(follicleCountDisplay({ analysis_status: 'FAILED' }).total, /thất bại/);
});

test('successful zero and positive counts await clinician confirmation', () => {
  for (const count of [0, 3]) {
    const display = follicleCountDisplay({ analysis_status: 'SUCCEEDED', count, count_in_range: count }, true);
    assert.equal(display.count, String(count));
    assert.equal(display.inRange, String(count));
    assert.match(display.total, /AI · UNCONFIRMED · chờ bác sĩ xác nhận/);
  }
  const empty = follicleCountDisplay({ count: 0 });
  assert.match(empty.empty, /Không có vùng ứng viên trên mask/);
  assert.doesNotMatch(empty.empty, /Không có nang/);
  assert.match(follicleCountDisplay({ count: 3 }).empty, /Chưa có chi tiết từng vùng/);
  assert.match(follicleCountDisplay({ count: 3 }).total, /3 vùng ứng viên/);
});

test('range counts require calibration and explicit data; confirmation is never assumed', () => {
  assert.equal(follicleCountDisplay({ count: 2, count_in_range: 2 }, false).inRange, '—');
  assert.equal(follicleCountDisplay({ count: 2 }, true).inRange, '—');
  assert.match(follicleCountDisplay({ count: 2 }).total, /UNCONFIRMED/);
  assert.match(follicleCountDisplay({ count: 2, region_semantics: 'CONFIRMED' }).total, /Bác sĩ đã xác nhận/);
});
