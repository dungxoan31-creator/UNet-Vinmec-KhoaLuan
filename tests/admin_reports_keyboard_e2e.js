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
  timeline_trend: [],
};

(async () => {
  const isolated = await startIsolatedBrowser();
  const { browser, base, adminPassword } = isolated;
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  const caseReportRequests = [];
  const doctorFixture = (id, facility) => ({ doctor_id: id, doctor_name: id, facility_id: facility,
    department: 'CĐHA', signed_count: 0, raw_accepted_count: 0, modified_count: 0,
    rejected_count: 0, consensus_rate_pct: null, avg_review_seconds: null, last_active: 'Chưa hoạt động' });
  let failDoctorStats = false;
  await page.route('**/api/admin/doctor-stats**', async route => {
    if (failDoctorStats) return route.fulfill({ status: 503, body: '{}' });
    if (new URL(route.request().url()).searchParams.has('facility_id')) {
      await new Promise(resolve => setTimeout(resolve, 300));
    }
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([
      doctorFixture('doctor-local', 'fac-vinmec-times-city'),
      doctorFixture('doctor-other', 'fac-other'), doctorFixture('doctor-history', null),
    ]) });
  });
  await page.route('**/api/v1/facilities', route => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify([
      { id: 'fac-vinmec-times-city', name: 'Vinmec Times City', is_active: true },
      { id: 'fac-other', name: 'Cơ sở khác', is_active: true },
    ]),
  }));
  await page.route('**/api/auth/current-user', async (route) => {
    const phanHoi = await route.fetch();
    const nguoiDung = await phanHoi.json();
    return route.fulfill({
      response: phanHoi,
      // Context switching is available to facility accounts; global admins stay in admin context.
      body: JSON.stringify({ ...nguoiDung, role: 'ADMIN', roles: ['ADMIN', 'DOCTOR'], is_global_admin: false, facility_id: 'fac-vinmec-times-city' }),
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
    await page.evaluate(() => { location.hash = '#preferences'; });
    const contextSelect = page.locator('#activeContext');
    await contextSelect.waitFor();
    assert.equal(await contextSelect.inputValue(), 'doctor');
    assert.equal(await page.locator('#primaryNav a[href="#cases"]').count(), 1);
    assert.equal(await page.locator('#primaryNav a[href^="#admin/"]').count(), 0);

    await page.evaluate(async () => {
      const { state } = await import('/static/app/state.js');
      state.dirty = true;
    });
    await contextSelect.selectOption('admin');
    await page.locator('#modal').waitFor({ state: 'visible' });
    assert.match(await page.locator('#modal').innerText(), /bản nháp cục bộ/);
    await page.locator('#modal button[value="cancel"]').last().click();
    await page.locator('#modal').waitFor({ state: 'hidden' });
    // The dialog hides on close(); its 'close' event (which restores the select) fires a task later.
    await page.waitForFunction(() => document.querySelector('#activeContext')?.value === 'doctor', null, { timeout: 5000 });
    assert.equal(await contextSelect.inputValue(), 'doctor');

    await page.evaluate(async () => {
      const { state } = await import('/static/app/state.js');
      state.dirty = false;
    });
    await contextSelect.selectOption('admin');
    await page.locator('#primaryNav a[href="#admin/reports"]').waitFor();
    assert.equal(await page.locator('#primaryNav a[href="#cases"]').count(), 0);
    assert.equal(await page.locator('#primaryNav a[href="#intake"]').count(), 0);
    assert.equal(await page.locator('#quickSearch').count(), 0);
    await page.keyboard.press('Control+k');
    assert.equal(await page.locator('#modal[open]').count(), 0);
    await page.evaluate(() => { location.hash = '#admin/reports'; });
    await page.locator('#chartsContainer svg title', { hasText: 'O-RADS 2 – Lành tính cao (<1%): 101 ca' }).waitFor({ state: 'attached' });
    await page.waitForLoadState('networkidle');

    assert.equal(await page.locator('#page nav.tabs').count(), 0);
    assert.equal(await page.locator('#primaryNav a[aria-current="page"]').getAttribute('href'), '#admin/reports');

    assert.equal(await page.locator('#drilldownSection').count(), 0);
    assert.equal(await page.locator('#exportFilteredCsvBtn').count(), 0);
    assert.equal(await page.locator('#chartsContainer button[data-orads], #chartsContainer button[data-lesion]').count(), 0);
    assert.equal(await page.locator('#chartsContainer button').count(), 0);
    assert.deepEqual(caseReportRequests, []);

    const facilityFilter = page.getByLabel('Cơ sở', { exact: true });
    await facilityFilter.waitFor();
    assert.equal(await facilityFilter.locator('option:not([value=""])').count(), 1);
    const facilityRequests = [
      '/api/admin/analytics/summary', '/api/admin/doctor-stats',
    ].map(path => page.waitForRequest(request => {
      const url = new URL(request.url());
      return url.pathname === path && url.searchParams.get('facility_id') === 'fac-vinmec-times-city';
    }));
    await page.locator('#filterDoctor').selectOption('doctor-other');
    await page.getByText(/Tỷ trọng tính trên .*kể cả khi chọn riêng một bác sĩ/).waitFor();
    await facilityFilter.selectOption('fac-vinmec-times-city');
    assert.equal(await page.locator('#filterDoctor').isDisabled(), true);
    assert.equal(await page.locator('#filterDoctor').inputValue(), '');
    assert.equal(await page.locator('#filterDoctor option[value="doctor-other"]').count(), 0);
    await Promise.all(facilityRequests);
    await page.waitForFunction(() => !document.querySelector('#filterDoctor').disabled);
    assert.deepEqual(await page.locator('#filterDoctor option').evaluateAll(options => options.map(o => o.value)), ['', 'doctor-local']);
    assert.match(await page.locator('a[download="doctor_productivity.csv"]').getAttribute('href'), /facility_id=fac-vinmec-times-city/);
    await page.getByLabel('Ngày bắt đầu', { exact: true }).fill('2026-11-01');
    const dateRequest = page.waitForRequest(request => {
      const url = new URL(request.url());
      return url.pathname === '/api/admin/analytics/summary' &&
        url.searchParams.get('start_date') === '2026-11-01' &&
        url.searchParams.get('end_date') === '2026-11-07';
    });
    await page.getByLabel('Ngày kết thúc', { exact: true }).fill('2026-11-07');
    await dateRequest;
    await page.getByLabel('Ngày bắt đầu', { exact: true }).fill('2026-11-08');
    assert.equal(await page.locator('#adminDateError').isVisible(), true);
    assert.equal(await page.locator('a[download="doctor_productivity.csv"]').getAttribute('href'), null);
    assert.equal(await page.locator('#doctorsTableContainer tbody tr').count(), 0);
    await page.locator('#resetFiltersBtn').click();
    await page.waitForFunction(() => !document.querySelector('#filterDoctor').disabled);
    assert.equal(await page.locator('#filterDoctor option[value="doctor-other"]').count(), 1);
    assert.equal(await facilityFilter.inputValue(), '');
    assert.equal(await page.locator('a[download="doctor_productivity.csv"]').getAttribute('href'), '/api/admin/reports/doctor-productivity/export-csv');
    assert.equal(await page.locator('#filterStartDate').inputValue(), '');
    assert.equal(await page.locator('#filterEndDate').inputValue(), '');
    assert.equal(await page.locator('#adminDateError').isVisible(), false);
    failDoctorStats = true;
    await facilityFilter.selectOption('fac-vinmec-times-city');
    await page.locator('#doctorCountBadge').getByText('Không tải được').waitFor();
    await page.locator('#topDoctorsPanel').waitFor({ state: 'attached' });
    assert.equal(await page.locator('#topDoctorsPanel').innerText(), '');
    assert.equal(await page.locator('a[download="doctor_productivity.csv"]').getAttribute('href'), null);
    failDoctorStats = false;
    await page.locator('#resetFiltersBtn').click();
    await page.waitForFunction(() => !document.querySelector('#filterDoctor').disabled);
    for (const width of [1440, 768, 390, 320]) {
      await page.setViewportSize({ width, height: 900 });
      const fields = await page.locator('.admin-report-filter input, .admin-report-filter select').evaluateAll(elements =>
        elements.map(el => { const r = el.getBoundingClientRect(); return { x: r.x, right: r.right, height: r.height }; }));
      assert.ok(fields.every(field => field.x >= 0 && field.right <= width && field.height >= 44));
    }
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.waitForLoadState('networkidle');
    // Capture the print document without opening the operating system's dialog.
    await page.evaluate(() => {
      const append = document.body.appendChild.bind(document.body);
      document.body.appendChild = (node) => {
        const result = append(node);
        if (node.matches?.('iframe[data-admin-report-print]')) {
          node.contentWindow.print = () => { window.adminPrintCalled = true; };
        }
        return result;
      };
      document.querySelector('#filterStartDate').value = '2026-11-01';
      document.querySelector('#filterEndDate').value = '2026-11-07';
    });
    const sourceColumns = await page.locator('#chartsContainer').evaluate(el => getComputedStyle(el).gridTemplateColumns);
    await page.locator('[data-action="print-report"]').click();
    await page.waitForFunction(() => window.adminPrintCalled === true);
    const printFrame = page.frames().find(frame => frame !== page.mainFrame());
    assert.ok(printFrame, 'dashboard prints in its own document');
    assert.equal(await printFrame.locator('#filterStartDate').inputValue(), '2026-11-01');
    assert.equal(await printFrame.locator('#filterEndDate').inputValue(), '2026-11-07');
    const printedColumns = await printFrame.locator('#chartsContainer').evaluate(el => getComputedStyle(el).gridTemplateColumns);
    const columnWidths = value => value.split(' ').map(Number.parseFloat);
    assert.equal(columnWidths(printedColumns).length, columnWidths(sourceColumns).length);
    columnWidths(printedColumns).forEach((width, index) => {
      assert.ok(Math.abs(width - columnWidths(sourceColumns)[index]) < 0.1, 'preserve chart column widths within subpixel rounding');
    });
    assert.equal(await printFrame.locator('#metricsContainer').innerText(), await page.locator('#metricsContainer').innerText());
    assert.match(await printFrame.locator('style').textContent(), /size:\s*A4 landscape/);
    assert.equal(await printFrame.locator('#primaryNav').count(), 0);
    assert.ok(await printFrame.evaluate(() => document.fonts.check('14px Inter')));
    const pdfPage = await context.newPage();
    await pdfPage.setContent(await printFrame.locator('html').evaluate(el => el.outerHTML));
    await pdfPage.addStyleTag({ url: `${base}/static/css/workspace-tokens.css` });
    await pdfPage.evaluate(() => document.fonts.ready);
    const pdf = await pdfPage.pdf({ preferCSSPageSize: true, printBackground: true, path: process.env.ADMIN_REPORT_PDF_PATH });
    assert.match(pdf.toString('latin1'), /\/MediaBox\s*\[0 0 841\.\d+ 594\.\d+\]/, 'PDF uses landscape A4');
    await pdfPage.close();
    await page.evaluate(() => document.querySelector('iframe[data-admin-report-print]').contentWindow.dispatchEvent(new Event('afterprint')));
    await page.waitForFunction(() => !document.querySelector('iframe[data-admin-report-print]'));
    console.log('PASS: admin report charts show aggregate values without case-level controls or requests');
  } finally {
    await context.close();
    await isolated.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
