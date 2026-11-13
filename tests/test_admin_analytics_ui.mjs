import assert from 'node:assert/strict';
import test from 'node:test';
import {
  analyticsShare,
  renderAggregateBar,
  renderExecutiveMetrics,
  startAdminReportsAutoRefresh,
} from '../frontend/app/admin-reports.js';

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
  assert.equal((empty.match(/Chưa có số liệu/g) || []).length, 5);
  assert.match(empty, /0 ảnh có điểm IQA/);
  assert.match(empty, /0 lượt có thời lượng ghi nhận/);

  const measuredZero = renderExecutiveMetrics({
    total_cases: 1,
    completed_cases: 0,
    total_reviews: 1,
    overall_consensus_rate_pct: 0,
    avg_iqa_score: 0,
    iqa_pass_rate_pct: 0,
    iqa_scored_count: 1,
    avg_review_seconds: 0,
    review_duration_count: 1,
  });
  assert.equal((measuredZero.match(/Chưa có số liệu/g) || []).length, 0);
  assert.match(measuredZero, /0%/);
  assert.match(measuredZero, /0 hoàn thành \(0%\)/);
  assert.match(measuredZero, /1 ảnh có điểm IQA/);
  assert.match(measuredZero, /0s/);
  assert.match(measuredZero, /1 lượt có thời lượng ghi nhận/);
});

test('analytics shares distinguish an empty denominator from a measured zero', () => {
  assert.equal(analyticsShare(0, 0), null);
  assert.equal(analyticsShare(0, 4), 0);
  assert.equal(analyticsShare(1, 4), 25);
});

test('admin charts render aggregate bars without case-level drilldown controls', () => {
  const markup = renderAggregateBar({
    value: 'O-RADS 2', label: 'Lành tính cao (<1%)',
    count: 4, percentage: 100, color: '#0284c7',
  });
  assert.match(markup, /<div/);
  assert.match(markup, /O-RADS 2/);
  assert.match(markup, /4 ca/);
  assert.doesNotMatch(markup, /<button|data-orads|aria-pressed|Lọc danh sách ca/);

  const noData = renderAggregateBar({
    value: 'Nang đơn giản', label: '',
    count: 0, percentage: null, color: '#10b981',
  });
  assert.match(noData, /Chưa có tỷ lệ/);
  assert.doesNotMatch(noData, /<button|data-lesion/);
});

test('admin reports refresh on a short interval, pause while hidden, and stop after leaving the page', async () => {
  const scheduled = [];
  const cleared = [];
  const timers = {
    setInterval(callback, milliseconds) {
      scheduled.push({ callback, milliseconds });
      return 7;
    },
    clearInterval(id) {
      cleared.push(id);
    },
  };
  let connected = true;
  let visible = false;
  let refreshCount = 0;
  let finishRefresh;
  const refresh = () => {
    refreshCount += 1;
    return new Promise((resolve) => { finishRefresh = resolve; });
  };

  startAdminReportsAutoRefresh(refresh, {
    isConnected: () => connected,
    isVisible: () => visible,
  }, timers);

  assert.equal(scheduled[0].milliseconds, 5000);
  await scheduled[0].callback();
  assert.equal(refreshCount, 0);

  visible = true;
  const firstRefresh = scheduled[0].callback();
  await scheduled[0].callback();
  assert.equal(refreshCount, 1);
  finishRefresh();
  await firstRefresh;

  const nextRefresh = scheduled[0].callback();
  assert.equal(refreshCount, 2);
  finishRefresh();
  await nextRefresh;

  connected = false;
  await scheduled[0].callback();
  assert.deepEqual(cleared, [7]);
});
