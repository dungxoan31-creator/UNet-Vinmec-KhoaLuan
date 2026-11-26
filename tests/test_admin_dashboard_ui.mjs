import assert from 'node:assert/strict';
import test from 'node:test';
import { adminDashboardMetricsMarkup } from '../frontend/app/cases.js';

test('admin dashboard distinguishes missing metrics and failed API requests from measured zero', () => {
  const failed = adminDashboardMetricsMarkup(null, null, {
    summary: 'Không thể kết nối máy chủ.',
    health: 'Quá thời gian chờ.',
  });
  assert.match(failed, /Thống kê quản trị/);
  assert.match(failed, /Không tải được/);
  assert.match(failed, /Quá thời gian chờ/);
  assert.match(failed, /data-action="retry-summary"/);
  assert.match(failed, /data-action="retry-health"/);
  assert.doesNotMatch(failed, />0(?:%|<)/);
  assert.doesNotMatch(failed, /Đã kết nối|Hoạt động/);

  const zero = adminDashboardMetricsMarkup({
    total_cases: 0,
    completed_cases: 0,
    overall_consensus_rate_pct: 0,
    avg_iqa_score: 0,
    iqa_pass_rate_pct: 0,
  }, { status: 'healthy' });
  assert.match(zero, /<strong>0<\/strong>/);
  assert.match(zero, /<strong>0%<\/strong>/);
  assert.match(zero, /<strong>Hoạt động<\/strong>/);
  assert.match(zero, /không xác nhận mức sẵn sàng lâm sàng/);
});

test('admin dashboard marks incomplete fields instead of filling them with zero', () => {
  const markup = adminDashboardMetricsMarkup({
    total_cases: 0,
    completed_cases: null,
    overall_consensus_rate_pct: undefined,
    avg_iqa_score: NaN,
    iqa_pass_rate_pct: 0,
  }, { status: 'degraded' });
  assert.match(markup, /Chưa có số liệu/);
  assert.match(markup, /<strong>0<\/strong>/);
  assert.match(markup, /<strong>Suy giảm<\/strong>/);
});

test('a healthy HTTP status never implies the AI model is ready', () => {
  const notReady = adminDashboardMetricsMarkup(null, {
    status: 'healthy', model_ready: false, model_unavailability_reason: 'CHECKPOINT_UNAVAILABLE',
  });
  assert.match(notReady, /AI phân đoạn<\/span><strong>Chưa sẵn sàng<\/strong>/);
  assert.match(notReady, /CHECKPOINT_UNAVAILABLE/);
  const unknown = adminDashboardMetricsMarkup(null, { status: 'healthy' });
  assert.match(unknown, /AI phân đoạn<\/span><strong>Chưa sẵn sàng<\/strong>/);
  const ready = adminDashboardMetricsMarkup(null, { status: 'healthy', model_ready: true });
  assert.match(ready, /AI phân đoạn<\/span><strong>Sẵn sàng<\/strong>/);
});

test('admin metadata shows assigned physician and case assignment modal is clear', async () => {
  const fs = await import('node:fs');
  const path = await import('node:path');
  const metadata = fs.readFileSync(path.resolve('frontend/app/admin-metadata.js'), 'utf8');
  assert.match(metadata, /Bác sĩ phụ trách/);
  assert.match(metadata, /Đổi bác sĩ/);
  const assignment = fs.readFileSync(path.resolve('frontend/app/case-assignment.js'), 'utf8');
  assert.doesNotMatch(assignment, /modal\("Sửa hồ sơ"/);
  assert.match(assignment, /modal\("Đổi bác sĩ phụ trách"/);
});

test('cases.js renderDashboard omits static review guide panel (W2)', async () => {
  const fs = await import('node:fs');
  const path = await import('node:path');
  const casesCode = fs.readFileSync(path.resolve('frontend/app/cases.js'), 'utf8');
  assert.doesNotMatch(casesCode, /Quy trình rà soát/);
});

test('ADM-1: admin navigation omits models screen and department deletion is in dropdown', async () => {
  const { renderAdminNavigation } = await import('../frontend/app/admin-navigation.js');
  const navHtml = renderAdminNavigation('reports');
  assert.doesNotMatch(navHtml, /href="#admin\/models"/);
  assert.doesNotMatch(navHtml, /Mô hình AI/);

  const fs = await import('node:fs');
  const path = await import('node:path');
  const dirCode = fs.readFileSync(path.resolve('frontend/app/admin-directory.js'), 'utf8');
  assert.match(dirCode, /<details class="dropdown"[\s\S]*?data-delete-dept/);
  assert.match(dirCode, /xacNhanHanhDong\("Xóa khoa \/ phòng\?"/);
  assert.match(dirCode, /overflow:visible/);
  assert.match(dirCode, /closeAllDropdowns/);

  const cssCode = fs.readFileSync(path.resolve('frontend/css/workspace.css'), 'utf8');
  assert.match(cssCode, /\.dropdown\s*\{[^}]*position:\s*relative/);
  assert.match(cssCode, /\.dropdown-menu\s*\{[^}]*position:\s*absolute/);

  const adminCode = fs.readFileSync(path.resolve('frontend/app/admin.js'), 'utf8');
  assert.doesNotMatch(adminCode, /Quản lý vận hành & Báo cáo điều hành; không truy cập ảnh lâm sàng\./);
  assert.doesNotMatch(adminCode, /href="#capabilities"/);
  assert.doesNotMatch(adminCode, /Ma trận năng lực AI/);
});
