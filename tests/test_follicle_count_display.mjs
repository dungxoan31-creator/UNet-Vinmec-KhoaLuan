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

test('withholds automatic candidate counts including saved and calibrated results', () => {
  for (const count of [0, 235]) {
    for (const region_semantics of [undefined, 'UNCONFIRMED']) {
      const display = follicleCountDisplay({ analysis_status: 'SUCCEEDED', count, count_in_range: count, region_semantics }, true);
      assert.equal(display.available, false);
      assert.equal(display.count, '—');
      assert.equal(display.inRange, '—');
      assert.match(display.total, /Tạm dừng số đếm tự động/);
    }
  }
});

test('range counts require calibration and explicit data; confirmation is never assumed', () => {
  const confirmed = { count: 2, count_in_range: 2, region_semantics: 'CONFIRMED' };
  assert.equal(follicleCountDisplay(confirmed, false).inRange, '—');
  assert.equal(follicleCountDisplay({ ...confirmed, count_in_range: null }, true).inRange, '—');
  assert.equal(follicleCountDisplay(confirmed, true).inRange, '2');
  assert.match(follicleCountDisplay(confirmed).total, /Bác sĩ đã xác nhận/);
});
