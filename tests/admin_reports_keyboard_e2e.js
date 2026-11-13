const assert = require('node:assert/strict');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { signInWithGoogle } = require('./helpers/google_auth_e2e.cjs');

const summary = {
  generated_at: '2026-11-05T00:00:00Z',
  total_cases: 101,
  completed_cases: 101,
  total_reviews: 101,
  overall_consensus_rate_pct: 100,
  avg_iqa_score: 0.8,
  iqa_pass_rate_pct: 100,
  iqa_scored_count: 1,
  avg_review_seconds: 10,
  review_duration_count: 1,
  total_images: 1,
  total_predictions: 1,
  orads_distribution: { 'O-RADS 2': 101 },
  lesion_distribution: { 'Nang đơn giản': 101 },
  action_distribution: {},
  iqa_tiers: {},
  demographics: {},
  timeline_trend: [],
};

(async () => {
  const isolated = await startIsolatedBrowser();
  const { browser, base, adminPassword } = isolated;
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  const caseReportRequests = [];
  await page.route('**/api/auth/current-user', async (route) => {
    const phanHoi = await route.fetch();
    const nguoiDung = await phanHoi.json();
    return route.fulfill({
      response: phanHoi,
      body: JSON.stringify({ ...nguoiDung, role: 'ADMIN', roles: ['ADMIN', 'DOCTOR'] }),
    });
  });
  await page.route('**/api/workspace/dashboard/summary**', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ counts: { today: 0, pending: 0, waiting: 0 }, items: [] }),
    }));
  await page.route('**/api/admin/analytics/summary**', (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(summary) }));
  await page.route('**/api/admin/reports/cases**', (route) => {
    const url = new URL(route.request().url());
    caseReportRequests.push(url.toString());
    return route.fulfill({ status: 403, contentType: 'application/json', body: JSON.stringify({ detail: 'Aggregate reporting only.' }) });
  });

  try {
    await signInWithGoogle(page, base, 'admin');
    await page.locator('#dashData .metrics').waitFor();
    const contextSelect = page.locator('#activeContext');
    await contextSelect.waitFor();
    assert.equal(await contextSelect.inputValue(), 'doctor');
    assert.equal(await page.locator('#primaryNav a[href="#cases"]').count(), 1);
    assert.equal(await page.locator('#primaryNav a[href="#admin"]').count(), 0);

    await page.evaluate(async () => {
      const { state } = await import('/static/app/state.js');
      state.dirty = true;
    });
    await contextSelect.selectOption('admin');
    await page.locator('#modal').waitFor({ state: 'visible' });
    assert.match(await page.locator('#modal').innerText(), /bản nháp cục bộ/);
    await page.locator('#modal button[value="cancel"]').last().click();
    await page.locator('#modal').waitFor({ state: 'hidden' });
    assert.equal(await contextSelect.inputValue(), 'doctor');

    await page.evaluate(async () => {
      const { state } = await import('/static/app/state.js');
      state.dirty = false;
    });
    await contextSelect.selectOption('admin');
    await page.locator('#primaryNav a[href="#admin"]').waitFor();
    assert.equal(await page.locator('#primaryNav a[href="#cases"]').count(), 0);
    assert.equal(await page.locator('#primaryNav a[href="#intake"]').count(), 0);
    assert.equal(await page.locator('#quickSearch').count(), 0);
    await page.keyboard.press('Control+k');
    assert.equal(await page.locator('#modal[open]').count(), 0);
    await page.evaluate(() => { location.hash = '#admin/reports'; });
    await page.locator('#chartsContainer').getByText('O-RADS 2 (Lành tính cao (<1%))', { exact: true }).waitFor();
    await page.waitForLoadState('networkidle');

    assert.equal(await page.locator('#drilldownSection').count(), 0);
    assert.equal(await page.locator('#exportFilteredCsvBtn').count(), 0);
    assert.equal(await page.locator('#chartsContainer button[data-orads], #chartsContainer button[data-lesion]').count(), 0);
    assert.equal(await page.locator('#chartsContainer button').count(), 0);
    assert.deepEqual(caseReportRequests, []);
    console.log('PASS: admin report charts show aggregate values without case-level controls or requests');
  } finally {
    await context.close();
    await isolated.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
