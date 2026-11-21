import assert from 'node:assert/strict';
import test from 'node:test';
import {
  analyticsShare,
  renderExecutiveMetrics,
} from '../frontend/app/admin-reports.js';
import {
  renderBarList,
  renderColumnChart,
  renderDonutChart,
  renderLollipop,
  renderStackedBar,
  renderTableView,
  renderTrendChart,
} from '../frontend/app/admin-charts.js';

test('admin metrics show N/A for missing measurements and preserve measured zero with denominators', () => {
  const empty = renderExecutiveMetrics({
    total_cases: 0,
    completed_cases: 0,
    total_reviews: 0,
    overall_consensus_rate_pct: null,
    avg_iqa_score: null,
    iqa_pass_rate_pct: null,
    iqa_scored_count: 0,
    avg_review_seconds: null,
    review_duration_count: 0,
  });
  // IQA average and review time; exam status breakdown shows waiting, in-progress and completed cases.
  assert.equal((empty.match(/Chưa có số liệu/g) || []).length, 2);
  assert.match(empty, /0\/0 lượt suy luận có điểm · 0 ảnh/);
  assert.doesNotMatch(empty, /null|undefined|NaN/);
  assert.match(empty, /0 lượt có thời lượng ghi nhận/);

  const measuredZero = renderExecutiveMetrics({
    total_cases: 1,
    completed_cases: 0,
    total_reviews: 1,
    overall_consensus_rate_pct: 0,
    avg_iqa_score: 0,
    iqa_pass_rate_pct: 0,
    iqa_scored_count: 1,
    total_predictions: 1,
    total_images: 1,
    avg_review_seconds: 0,
    review_duration_count: 1,
  });
  assert.equal((measuredZero.match(/Chưa có số liệu/g) || []).length, 0);
  assert.match(measuredZero, /Chờ khám 0 · Đang khám 0 · Đã khám 0/);
  assert.match(measuredZero, /1\/1 lượt suy luận có điểm · 1 ảnh/);
  assert.match(measuredZero, /0s/);
  assert.match(measuredZero, /1 lượt có thời lượng ghi nhận/);
});

test('analytics shares distinguish an empty denominator from a measured zero', () => {
  assert.equal(analyticsShare(0, 0), null);
  assert.equal(analyticsShare(0, 4), 0);
  assert.equal(analyticsShare(1, 4), 25);
});

test('admin charts show values without case-level drilldown controls', () => {
  const columns = renderColumnChart([
    { key: 'O-RADS 2', tick: '2', label: 'Lành tính cao (<1%)', count: 3, tone: 'o2' },
    { key: 'O-RADS 3', tick: '3', label: '', count: 1, tone: 'o3' },
  ], 'ca', 'Mức O-RADS');
  assert.match(columns, /<svg/);
  assert.match(columns, /O-RADS 2 – Lành tính cao \(&lt;1%\): 3 ca \(75%\)/);
  const markup = [
    columns,
    renderBarList([{ key: 'Nang đơn giản', count: 2, tone: 's1' }], 'ca'),
    renderTrendChart([{ date: '01/11', total: 2, completed: 1 }, { date: '02/11', total: 0, completed: 0 }]),
    renderDonutChart([{ key: 'Chấp thuận', count: 3, tone: 'good' }, { key: 'Từ chối', count: 1, tone: 'crit' }], 4, 'đồng thuận', 'lượt'),
    renderStackedBar([{ key: 'Điểm < 0,5', count: 1, tone: 'q1' }, { key: 'Điểm ≥ 0,8', count: 3, tone: 'q3' }], 'lượt'),
    renderLollipop([{ key: 'BS A', count: 3 }], 4, 'lượt'),
  ].join('');
  assert.match(markup, /75%/);
  assert.doesNotMatch(markup, /<button|data-orads|data-lesion|aria-pressed|NaN|undefined|null/);
});

test('empty charts say so instead of drawing zero-height marks', () => {
  for (const markup of [
    renderColumnChart([{ key: 'O-RADS 1', tick: '1', count: 0, tone: 'o1' }], 'ca', 'Mức'),
    renderBarList([], 'ca'),
    renderTrendChart([{ date: '01/11', total: 0, completed: 0 }]),
    renderDonutChart([{ key: 'Chấp thuận', count: 0, tone: 'good' }], 0, 'đồng thuận', 'lượt'),
    renderStackedBar([{ key: 'Điểm ≥ 0,8', count: 0, tone: 'q3' }], 'lượt'),
    renderLollipop([], 0, 'lượt'),
  ]) assert.match(markup, /Chưa có dữ liệu/);
  assert.equal(renderTableView(['A'], []), '');
  assert.match(renderTableView(['Mức', 'Số ca'], [['<b>', 2]]), /&lt;b&gt;/);
});
