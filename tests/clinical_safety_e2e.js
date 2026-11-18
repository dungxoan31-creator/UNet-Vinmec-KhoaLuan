/* Synthetic fault injection across the two supported roles using isolated SQLite. */
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { ensureSyntheticFixtures } = require('./helpers/synthetic_fixtures.cjs');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { waitForAppState } = require('./helpers/app_state_wait.cjs');
const { fixtureBearerToken, installGoogleIdentityStub, signInWithGoogle } = require('./helpers/google_auth_e2e.cjs');
const json = (route, data, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(data) });
const out = path.resolve(process.env.CLINICAL_SAFETY_EVIDENCE_DIR || path.join(__dirname, '../artifacts/qa-clinical-fixed'));
fs.mkdirSync(out, { recursive: true });
function seedSignedPrelimQueue(server, count, fixturePath, maCoSo = '', studyCodePrefix = 'SYNTHETIC-SIGNED') {
  const root = path.resolve(__dirname, '..');
  const python = process.env.PYTHON || path.join(root, process.platform === 'win32'
    ? '.venv/Scripts/python.exe' : '.venv/bin/python');
  const stdout = execFileSync(python, [
    path.join(__dirname, 'seed_synthetic_signed_prelim_queue.py'),
    String(count),
    fixturePath,
    maCoSo,
    studyCodePrefix,
  ], {
    cwd: root,
    env: { ...process.env, APP_DATA_DIR: server.runtime,
      APP_DB_PATH: path.join(server.runtime, 'safety.sqlite3'), DATABASE_URL: '' },
    encoding: 'utf8',
  });
  return JSON.parse(stdout);
}
async function login(page, server, checks = null, credentials = {}) {
  await installGoogleIdentityStub(page, server.base, credentials.username || 'doctor');
  await page.goto(server.base + '/#login');
  if (checks) {
    const authCopy = await page.locator('.auth-aside').innerText();
    assert.match(authCopy, /HỖ TRỢ RA QUYẾT ĐỊNH LÂM SÀNG|HỖ TRỢ PHÂN TÍCH SIÊU ÂM|HUMAN-IN-THE-LOOP CDSS · RUO/);
    assert.match(authCopy, /Phân tích hình ảnh siêu âm buồng trứng|Hỗ trợ đánh giá hình ảnh siêu âm|Môi trường nghiên cứu hỗ trợ xem phân đoạn/i);
    assert.match(authCopy, /xác nhận trước khi lưu|bác sĩ rà soát và xác nhận/i);
    assert.doesNotMatch(authCopy, /kiểm toán lâm sàng/i);
    assert.doesNotMatch(authCopy, /chưa được xác thực lâm sàng|không dùng cho chăm sóc bệnh nhân/i);
    checks.push('P0 auth copy identifies the RUO research environment and clinician review');
  }
  await signInWithGoogle(page, server.base, credentials.username || 'doctor');
  assert.equal(await page.locator('#environmentUnknownBanner').isHidden(), true);
  assert.equal(await page.locator('#syntheticDemoBanner').isHidden(), true,
    'The isolated safety harness defaults to non-demo capabilities.');
}
function apiBearerToken(_page, server, tenDangNhap = 'doctor') {
  return fixtureBearerToken(server, tenDangNhap);
}
async function paint(page) {
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
}
async function main() {
  const fixtures = ensureSyntheticFixtures();
  const pngBytes = fs.readFileSync(fixtures.left);
  const png = pngBytes.toString('base64');
  const server = await startIsolatedBrowser();
    const errors = [], checks = [], geometries = [];
  try {
    const page = await server.browser.newPage({ viewport: { width: 1366, height: 768 } });
    page.on('pageerror', error => errors.push(error.message));
    await page.addInitScript(() => { window.__printCalls = 0; window.print = () => { window.__printCalls++; }; });
    await login(page, server, checks);
    const browserCredentialExposure = await page.evaluate(() => ({
      sessionToken: sessionStorage.getItem('ova.token'),
      visibleAccessCookie: document.cookie.split(';').some(cookie => cookie.trim().startsWith('ova_access_token=')),
    }));
    assert.deepEqual(browserCredentialExposure, { sessionToken: null, visibleAccessCookie: false });
    checks.push('SEC-001 browser session uses an HttpOnly cookie; access token is not exposed to JavaScript');
    const intakeToken = await apiBearerToken(page, server);
    for (const name of ['Synthetic Patient 1', 'Synthetic Patient 2', 'Synthetic Patient 3', 'Synthetic Patient 4']) {
      const phanHoi = await page.request.post(server.base + '/api/patient-directory', {
        headers: { Authorization: `Bearer ${intakeToken}` },
        data: { display_name: name },
      });
      assert.equal(phanHoi.status(), 201, await phanHoi.text());
    }
    const feedbackRequests = [];
    page.on('request', request => {
      if (new URL(request.url()).pathname === '/api/feedback') feedbackRequests.push(request.method());
    });
    await page.evaluate(() => { location.hash = '#help'; });
    await page.locator('[data-action="feedback"]').click();
    await page.locator('#modal').waitFor();
    const feedbackCopy = await page.locator('#modal').innerText();
    assert.match(feedbackCopy, /Không gửi tên, ngày sinh, PID\/mã bệnh án, ảnh hoặc nội dung lâm sàng của bệnh nhân/);
    assert.match(feedbackCopy, /Góp ý được lưu trong nhật ký hệ thống/);
    await page.locator('#modal button[value="cancel"]').click();
    await page.locator('#modal').waitFor({ state: 'hidden' });
    assert.deepEqual(feedbackRequests, [], 'opening and cancelling feedback must not submit free text');
    checks.push('P0 feedback warns against PHI and discloses audit storage before submission');
    const unavailableExportRequests = [];
    page.on('request', request => {
      if (new URL(request.url()).pathname === '/api/workspace/cases/export')
        unavailableExportRequests.push(request.method());
    });
    await page.evaluate(() => { location.hash = '#cases'; });
    await page.locator('[data-export-status="disabled"]').waitFor();
    assert.match(await page.locator('[data-export-status="disabled"]').innerText(), /đang bị khóa trên máy chủ/i);
    assert.equal(await page.locator('[data-action="export-selected"], .case-select, #selectAll').count(), 0,
      'Unavailable case export must not expose a dead button or selection controls.');
    assert.deepEqual(unavailableExportRequests, [], 'Worklist must not call an unimplemented bulk export endpoint.');
    checks.push('P0 unavailable bulk case export is explained and exposes no dead endpoint action');
    await page.evaluate(() => { location.hash = '#dashboard'; });
    await page.waitForFunction(() => location.hash === '#dashboard');
    const adminPage = await server.browser.newPage({ viewport: { width: 1366, height: 768 } });
    adminPage.on('pageerror', error => errors.push(error.message));
    const adminAnalyticsPromise = adminPage.waitForResponse(phanHoi =>
      phanHoi.request().method() === 'GET' && new URL(phanHoi.url()).pathname === '/api/admin/analytics/summary');
    await login(adminPage, server, null, { username: 'admin' });
    await adminPage.evaluate(() => { location.hash = '#preferences'; });
    const adminContext = adminPage.locator('#activeContext');
    assert.equal(await adminContext.inputValue(), 'doctor', 'Dual-role admin must default to doctor context.');
    await adminContext.selectOption('admin');
    await adminPage.evaluate(() => { location.hash = '#admin'; });
    const adminAnalytics = await adminAnalyticsPromise;
    assert.equal(adminAnalytics.status(), 200, await adminAnalytics.text());
    const adminToken = apiBearerToken(adminPage, server, 'admin');
    const adminClinicalDashboard = await adminPage.request.get(
      server.base + '/api/workspace/dashboard/summary?date=2026-10-29&queue=doctor',
      { headers: { Authorization: `Bearer ${adminToken}` } },
    );
    assert.equal(adminClinicalDashboard.status(), 403, await adminClinicalDashboard.text(),
      'A global administrator without an assigned facility must not enter a facility-scoped clinical dashboard.');
    assert.deepEqual(await adminClinicalDashboard.json(), { detail: 'Tài khoản chưa được gán cơ sở y tế.' });
    checks.push('P0 global administrator keeps admin access while unassigned clinical scope fails closed');
    const evaluationRequests = [];
    adminPage.on('request', request => {
      const pathname = new URL(request.url()).pathname;
      if (pathname.startsWith('/api/evaluation/')) evaluationRequests.push(pathname);
    });
    await adminPage.evaluate(() => { location.hash = '#evaluation'; });
    await adminPage.locator('#evaluationData .panel').waitFor();
    const evaluationCopy = await adminPage.locator('#evaluationData').innerText();
    assert.match(evaluationCopy, /Archive lịch sử: BỊ CHẶN/);
    assert.match(evaluationCopy, /Không hiển thị metrics hoặc ảnh mẫu/);
    assert.equal(await adminPage.locator('#evaluationSamples, #errorGroup, [data-sample]').count(), 0,
      'blocked legacy data must not expose sample controls or case imagery');
    assert.deepEqual(evaluationRequests, ['/api/evaluation/metrics'],
      'the page must not fetch unverified archived samples');
    checks.push('P0 evaluation page withholds legacy metrics/samples and issues no sample request');
    await adminPage.evaluate(() => { location.hash = '#dashboard'; });
    await adminPage.waitForFunction(() => location.hash === '#dashboard');
    const tep = name => ({ name, mimeType: 'image/png', buffer: pngBytes });
    const rightPng = fs.readFileSync(fixtures.right).toString('base64');
    await page.evaluate(() => { location.hash = '#intake'; });
    await page.locator('[data-select="0"]').click();
    let held, started;
    const pending = new Promise(resolve => { started = resolve; });
    await page.route('**/api/intake/extract-metadata', route => { held = route; started(); });
    await page.locator('[data-file=L]').setInputFiles(tep('left.png'));
    await pending;
    await page.locator('[data-action=change-patient]').click();
    await page.locator('[data-select="1"]').click();
    await page.locator('[name=study-date]').fill('2026-09-01T08:30');
    await json(held, { metadata: { pid: { value: 'SYNTHETIC-A', source: 'dicom', confidence: 1 },
      study_date: { value: '2025-01-01T10:00', source: 'dicom', confidence: 1 } } }).catch(error => {
      // Abort is expected; a late response may be undeliverable at transport level.
      if (!/closed|aborted|handled|invalid|interception/i.test(error.message)) throw error;
    });
    await paint(page);
    assert.equal(await page.locator('[name=pid]').count(), 0,
      'Normal intake must not generate or request source patient identifiers.');
    assert.equal(await page.locator('[name=study-date]').inputValue(), '2026-09-01T08:30');
    assert.equal(await page.locator('.intake-file-item').count(), 0,
      'leaving the first patient form must not carry its pending image into the next case');
    assert.equal(await page.locator('#metadataProposals button').count(), 0);
    checks.push('QA-001 stale metadata cannot cross facility-directory selection; intake has no generated PID');
    await page.unroute('**/api/intake/extract-metadata');
    await page.route('**/api/intake/extract-metadata', route => json(route, { metadata: {
      pid: { value: 'SYNTHETIC-CURRENT', source: 'dicom', confidence: 0.99 },
      study_date: { value: '2025-01-02T11:22', source: 'dicom', confidence: 0.98 },
    } }));
    await page.locator('[data-file=L]').setInputFiles(tep('left.png'));
    await page.locator('#metadataProposals button').first().waitFor();
    assert.equal(await page.locator('[name=study-date]').inputValue(), '2026-09-01T08:30');
    await page.locator('#metadataProposals button').first().click();
    assert.equal(await page.locator('[name=study-date]').inputValue(), '2025-01-02T11:22');
    checks.push('QA-001 DICOM patient identifiers are ignored; date metadata remains a proposal until explicit apply');
    await page.unroute('**/api/intake/extract-metadata');
    const dicomMetadataBaselineDate = await page.locator('[name=study-date]').inputValue();
    const dicomMetadataResponsePromise = page.waitForResponse(phanHoi =>
      phanHoi.request().method() === 'POST' &&
      new URL(phanHoi.url()).pathname === '/api/intake/extract-metadata');
    await page.locator('[data-file=L]').setInputFiles({
      name: 'synthetic_ovary.dcm',
      mimeType: 'application/dicom',
      buffer: fs.readFileSync(fixtures.dicom),
    });
    const dicomMetadataResponse = await dicomMetadataResponsePromise;
    assert.equal(dicomMetadataResponse.status(), 200, await dicomMetadataResponse.text());
    const dicomMetadataBody = await dicomMetadataResponse.json();
    assert.equal(dicomMetadataBody.metadata.pid.value, '000000001');
    assert.equal(dicomMetadataBody.metadata.pid.source, 'dicom');
    assert.equal(dicomMetadataBody.metadata.study_date.value, '2026-10-25T14:30');
    assert.equal(dicomMetadataBody.calibration.calibrated, true);
    assert.equal(dicomMetadataBody.calibration.pixel_spacing_mm, 0.1);
    await page.waitForTimeout(500);
    const dicomDateProposal = page.locator('#metadataProposals > div')
      .filter({ hasText: 'Ngày DICOM (L, synthetic_ovary.dcm)' });
    assert.equal(await page.locator('#metadataProposals').getByText(/PID nguồn/).count(), 0,
      'Source IDs extracted from DICOM must not be exposed as an intake field or proposal.');
    assert.equal(await dicomDateProposal.count(), 1,
      `DICOM date proposal was not rendered: ${await page.locator('#metadataProposals').innerText()}`);
    assert.equal(await page.locator('[name=study-date]').inputValue(), dicomMetadataBaselineDate);
    await page.locator('#metadataProposals > div')
      .filter({ hasText: 'Ngày DICOM (L, synthetic_ovary.dcm)' }).locator('button').click();
    assert.equal(await page.locator('[name=study-date]').inputValue(), '2026-10-25T14:30');
    checks.push('P0 DICOM source patient IDs stay out of intake; date/spacing metadata remain reviewable proposals');
    await page.route('**/api/intake/extract-metadata', route => json(route, { metadata: {} }));
    await page.locator('#files-L .intake-file-item')
      .filter({ hasText: 'left.png' }).locator('[data-remove-file]').click();
    await page.locator('[data-remove-file]').click();
    assert.equal(await page.locator('[data-confirm-file]').count(), 0);
    await page.unroute('**/api/intake/extract-metadata');
    await page.route('**/api/intake/extract-metadata', route => route.abort());
    await page.locator('[data-file=L]').setInputFiles(tep('metadata-network-failure.png'));
    await page.waitForFunction(() => document.querySelector('#files-L .form-error')?.textContent.includes('Không lấy được gợi ý metadata'));
    assert.equal(await page.locator('[data-confirm-file]').isChecked(), false,
      'A metadata network error must not silently confirm the image laterality.');
    await page.locator('[data-confirm-file]').check();
    assert.match(await page.locator('#files-L .intake-side-confirm').innerText(), /xác nhận ảnh này thuộc bên trái/i);
    checks.push('QA-008 metadata network failure is visible and requires an explicit clinician laterality confirmation');
    await page.locator('[data-remove-file]').click();
    await page.unroute('**/api/intake/extract-metadata');
    await page.route('**/api/intake/extract-metadata', route => json(route, { metadata: {} }));
    await page.locator('.dropzone[data-side=L]').evaluate((element, sources) => {
      const transfer = new DataTransfer();
      for (const [index, name] of ['scan-1.png', 'scan-2.png'].entries()) {
        const byte = Uint8Array.from(atob(sources[index]), char => char.charCodeAt(0));
        transfer.items.add(new File([byte], name, { type: 'image/png' }));
      }
      element.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: transfer }));
    }, [png, rightPng]);
    const sideConfirmations = page.locator('[data-confirm-file]');
    await sideConfirmations.nth(1).waitFor({ state: 'visible' });
    assert.equal(await sideConfirmations.count(), 2);
    assert.equal(await page.locator('#startSegmentationBtn').isDisabled(), true);
    await sideConfirmations.nth(0).check();
    assert.equal(await page.locator('#startSegmentationBtn').isDisabled(), true);
    await sideConfirmations.nth(1).check();
    await page.waitForFunction(() => !document.querySelector('#startSegmentationBtn').disabled);
    checks.push('QA-004 ambiguous pair requires explicit side confirmations');
    await page.locator('[data-action=swap-sides]').click();
    assert.equal(await page.locator('#startSegmentationBtn').isDisabled(), true);
    const swappedConfirmations = page.locator('[data-confirm-file]');
    await swappedConfirmations.nth(0).check(); await swappedConfirmations.nth(1).check();
    await page.waitForFunction(() => !document.querySelector('#startSegmentationBtn').disabled);
    checks.push('QA-004 swapping files invalidates prior side confirmations');
    for (const chieuRong of [1366, 1024, 768]) {
      await page.setViewportSize({ width: chieuRong, height: 768 });
      await page.evaluate(() => {
        window.scrollTo(0, 0);
        for (const element of document.querySelectorAll('body *')) {
          const overflowY = getComputedStyle(element).overflowY;
          if (['auto', 'scroll'].includes(overflowY)) element.scrollTop = 0;
        }
      }); await paint(page);
      const naturalPlacement = await page.locator('#startSegmentationBtn').evaluate(element => {
        const rect = element.getBoundingClientRect();
        let scroller = element.parentElement;
        while (scroller && scroller.scrollHeight <= scroller.clientHeight + 1) scroller = scroller.parentElement;
        return { top: rect.top, bottom: rect.bottom, height: innerHeight,
          scroller: scroller ? (scroller.id || scroller.className || scroller.tagName) : 'document',
          scrollTop: scroller?.scrollTop ?? document.scrollingElement.scrollTop };
      });
      if (chieuRong === 1366) {
        assert.ok(naturalPlacement.top >= 0 && naturalPlacement.bottom <= naturalPlacement.height - 32,
          `CTA is available without scrolling at 1366x768: ${JSON.stringify(naturalPlacement)}`);
      }
      if (chieuRong === 1366) {
        assert.ok(naturalPlacement.bottom <= 630,
          `RUO banner must preserve the first-fold CTA at 1366x768: ${JSON.stringify(naturalPlacement)}`);
        await page.screenshot({ path: path.join(out, 'intake-1366-before-action-scroll.png') });
      }
      await page.locator('#startSegmentationBtn').scrollIntoViewIfNeeded();
      await paint(page);
      const geometry = await page.locator('#startSegmentationBtn').evaluate(element => {
        const rect = element.getBoundingClientRect();
        return { top: rect.top, bottom: rect.bottom, height: innerHeight, overflow: document.documentElement.scrollWidth > innerWidth + 1 };
      });
      assert.equal(geometry.overflow, false, `no horizontal overflow at ${chieuRong}`);
      assert.ok(geometry.top >= 0 && geometry.bottom <= geometry.height - 32, `CTA within viewport at ${chieuRong}: ${JSON.stringify(geometry)}`);
      assert.equal(await page.locator('#startSegmentationBtn').evaluate(element => {
        const rect = element.getBoundingClientRect();
        const target = document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2);
        return target === element || element.contains(target);
      }), true, 'CTA must not be covered by toast/shell elements');
      const scrollAfter = await page.locator('#startSegmentationBtn').evaluate(element => {
        let scroller = element.parentElement;
        while (scroller && scroller.scrollHeight <= scroller.clientHeight + 1) scroller = scroller.parentElement;
        return scroller?.scrollTop ?? document.scrollingElement.scrollTop;
      });
      geometries.push({ width: chieuRong, naturalPlacement, scrollTopAfter: scrollAfter, ...geometry });
      await page.screenshot({ path: path.join(out, `intake-${chieuRong}.png`) });
    }
    checks.push('QA-006 CTA is reachable without overlap at laptop/tablet sizes; initial below-fold placement is recorded');

    await page.locator('[data-action=change-patient]').click();
    await page.locator('[data-select="2"]').click();
    await page.locator('[name=study-date]').fill('2026-10-27T09:15');
    await page.locator('[data-file=L]').setInputFiles(tep('scan-left.png'));
    await page.locator('[data-unavailable=R]').check();
    assert.equal(await page.locator('#startSegmentationBtn').isDisabled(), true,
      'single-sided intake remains blocked until the missing-side state is explicit');
    await page.locator('[data-unavailable-status=R]').selectOption('NOT_VISUALIZED');
    await page.waitForFunction(() => !document.querySelector('#startSegmentationBtn').disabled);
    assert.match(await page.locator('#intakeHint').textContent(), /khám một bên/i);
    checks.push('GAP-01 one-sided intake requires and accepts an explicit unobserved-side status');

    let createCaseRequests = 0, releaseCreateCase, notifyCreateCase;
    const createCaseStarted = new Promise(resolve => { notifyCreateCase = resolve; });
    const createCaseHeld = new Promise(resolve => { releaseCreateCase = resolve; });
    await page.route('**/api/cases', async route => {
      if (route.request().method() !== 'POST') return route.continue();
      createCaseRequests++;
      notifyCreateCase();
      await createCaseHeld;
      return json(route, { detail: 'Synthetic case-create failure' }, 503);
    });
    const failedCaseCreateResponsePromise = page.waitForResponse(phanHoi =>
      phanHoi.request().method() === 'POST' && new URL(phanHoi.url()).pathname === '/api/cases');
    await page.locator('#startSegmentationBtn').dblclick();
    await createCaseStarted;
    await page.waitForFunction(() => document.querySelector('#startSegmentationBtn')?.disabled);
    await page.waitForTimeout(100);
    assert.equal(createCaseRequests, 1, 'A second click while case creation is pending must not duplicate the request.');
    releaseCreateCase();
    const failedCaseCreateResponse = await failedCaseCreateResponsePromise;
    assert.equal(failedCaseCreateResponse.status(), 503);
    await page.locator('[data-action=retry-upload-error]').waitFor();
    assert.equal(createCaseRequests, 1);
    await page.unroute('**/api/cases');
    checks.push('QA-007 double-click during a pending case-create request sends one request and retains an actionable error');

    const committedStudyIds = [], createIdempotencyKeys = [];
    let notifyFirstCaseCommit;
    const firstCaseCommitted = new Promise(resolve => { notifyFirstCaseCommit = resolve; });
    await page.route('**/api/cases', async route => {
      if (route.request().method() !== 'POST') return route.continue();
      const upstream = await route.fetch();
      const upstreamStatus = upstream.status();
      const upstreamHeaders = upstream.headers();
      const upstreamBody = await upstream.text();
      assert.equal(upstreamStatus, 200, upstreamBody);
      const created = JSON.parse(upstreamBody);
      committedStudyIds.push(created.study_id);
      createIdempotencyKeys.push(route.request().headers()['idempotency-key'] || null);
      if (committedStudyIds.length === 1) {
        notifyFirstCaseCommit(created.study_id);
        return route.abort('connectionreset');
      }
      return route.fulfill({ status: upstreamStatus, headers: upstreamHeaders, body: upstreamBody });
    });
    await page.route('**/api/upload', route => json(route, { detail: 'Synthetic upload failure after case creation' }, 503));
    await page.locator('[data-action=retry-upload-error]').click();
    await firstCaseCommitted;
    await waitForAppState(page, snapshot => !snapshot.busy, { message: 'synthetic case creation settled' });
    const intakeAfterLostResponse = await page.evaluate(async () => {
      const { state } = await import('/static/app/state.js');
      return { busy: state.busy, hint: document.querySelector('#intakeHint')?.textContent,
        startDisabled: document.querySelector('#startSegmentationBtn')?.disabled,
        patientDirectoryId: state.case?.patient_directory_id,
        date: document.querySelector('[name=study-date]')?.value,
        files: [...document.querySelectorAll('.intake-file-item')].map(row => ({
          name: row.querySelector('strong')?.textContent,
          confirmed: row.querySelector('[data-confirm-file]')?.checked,
        })),
        unavailable: [...document.querySelectorAll('[data-unavailable-status]')].map(input => input.value),
        error: document.querySelector('#intakeError')?.innerText };
    });
    assert.equal(committedStudyIds.length, 1,
      `The upstream create must commit even though its browser response was lost; state=${JSON.stringify(intakeAfterLostResponse)}`);
    const uploadFailureResponse = page.waitForResponse(phanHoi =>
      phanHoi.request().method() === 'POST' && new URL(phanHoi.url()).pathname === '/api/upload');
    await page.locator('[data-action=retry-upload-error]').click();
    const actualUploadFailure = await uploadFailureResponse;
    assert.equal(actualUploadFailure.status(), 503);
    await waitForAppState(page, snapshot => !snapshot.busy, { message: 'image upload retry settled' });
    assert.equal(committedStudyIds.length, 2, 'Retry must reach the real create endpoint after the lost response.');
    assert.equal(new Set(committedStudyIds).size, 1,
      `A response lost after commit must replay the same case, got ${JSON.stringify(committedStudyIds)}.`);
    assert.ok(createIdempotencyKeys[0], 'Case creation must send a stable Idempotency-Key.');
    assert.equal(createIdempotencyKeys[1], createIdempotencyKeys[0], 'Retry must reuse the original idempotency key.');
    const auth = await apiBearerToken(page, server);
    const replayedCase = await page.request.get(server.base + `/api/cases/${committedStudyIds[0]}`, {
      headers: { Authorization: `Bearer ${auth}` },
    });
    assert.equal(replayedCase.status(), 200, await replayedCase.text());
    await page.unroute('**/api/cases');
    await page.unroute('**/api/upload');
    checks.push('P0 retry after a lost post-commit response reuses the same persisted case and idempotency key');

    const committedUploadIds = [];
    let notifyFirstUploadCommit;
    const firstUploadCommitted = new Promise(resolve => { notifyFirstUploadCommit = resolve; });
    await page.route('**/api/upload', async route => {
      const upstream = await route.fetch();
      const upstreamStatus = upstream.status();
      const upstreamHeaders = upstream.headers();
      const upstreamBody = await upstream.text();
      assert.equal(upstreamStatus, 200, upstreamBody);
      committedUploadIds.push(JSON.parse(upstreamBody).image_id);
      if (committedUploadIds.length === 1) {
        notifyFirstUploadCommit(committedUploadIds[0]);
        return route.abort('connectionreset');
      }
      return route.fulfill({ status: upstreamStatus, headers: upstreamHeaders, body: upstreamBody });
    });
    await page.route('**/api/validate-image', route => json(route, { detail: 'Synthetic IQA stop after upload replay' }, 503));
    await page.locator('[data-action=retry-upload-error]').click();
    await firstUploadCommitted;
    await waitForAppState(page, snapshot => !snapshot.busy, { message: 'image upload replay settled' });
    const committedCaseWithImage = await page.request.get(server.base + `/api/cases/${committedStudyIds[0]}`, {
      headers: { Authorization: `Bearer ${auth}` },
    });
    assert.equal(committedCaseWithImage.status(), 200, await committedCaseWithImage.text());
    assert.equal((await committedCaseWithImage.json()).images.length, 1,
      'The first upload must have committed even though its browser response was dropped.');
    const uploadReplayResponsePromise = page.waitForResponse(phanHoi =>
      phanHoi.request().method() === 'POST' && new URL(phanHoi.url()).pathname === '/api/upload');
    await page.locator('[data-action=retry-upload-error]').click();
    const uploadReplayResponse = await uploadReplayResponsePromise;
    await waitForAppState(page, snapshot => !snapshot.busy, { message: 'final upload retry settled' });
    assert.equal(uploadReplayResponse.status(), 200,
      `Retry after committed upload must replay the existing image; body=${await uploadReplayResponse.text()}`);
    assert.equal(committedUploadIds.length, 2);
    assert.equal(committedUploadIds[1], committedUploadIds[0],
      `Upload retry created a different image id: ${JSON.stringify(committedUploadIds)}`);
    const caseAfterUploadReplay = await page.request.get(server.base + `/api/cases/${committedStudyIds[0]}`, {
      headers: { Authorization: `Bearer ${auth}` },
    });
    const caseAfterUploadText = await caseAfterUploadReplay.text();
    assert.equal(caseAfterUploadReplay.status(), 200, `caseAfterUploadReplay failed: ${caseAfterUploadText}`);
    assert.equal(JSON.parse(caseAfterUploadText).images.length, 1,
      'Upload replay must not duplicate the persisted image row.');
    await page.unroute('**/api/upload');
    await page.unroute('**/api/validate-image');
    checks.push('P0 retry after a lost post-commit image response reuses the same image and does not duplicate the row');

    const rle = { shape: [512, 512], first_val: 0, counts: [1000, 200, 260944] };
    const fixture = { study_id: 'safety-study', study_code: 'SYNTHETIC-SAFETY', patient_id: null,
      status: 'ANALYZED', study_date: '2026-10-25', version: 1, review_revision: 0,
      images: ['L', 'R'].map(side => ({ image_id: 'safety-' + side, laterality: side, width: 512, height: 512,
        prediction: { prediction_id: 'pred-' + side, rle_mask: rle, measurements: {}, provenance: { model_name: 'synthetic-fixture' } }, review: null })) };
    let batchCalls = 0, failSave = true, reportReads = 0;
    await page.route('**/api/cases/safety-study', route => { reportReads++; return json(route, fixture); });
    await page.route('**/api/workspace/cases/safety-study/lease', route => route.request().method() === 'DELETE'
      ? route.fulfill({ status: 204, body: '' }) : json(route, { granted: true, lease_token: 'synthetic-lease-token', expires_at: '2099-01-01T00:00:00Z' }));
    await page.route('**/api/hitl/sessions', route => json(route, { id: 'synthetic-safety-session' }));
    await page.route('**/api/hitl/sessions/*/events', route => json(route, { accepted: true, count: 1 }));
    await page.route('**/api/hitl/events', route => json(route, { success: true, count: 1 }));
    let holdRightSource = false, heldRightSource, notifyRightSource;
    await page.route('**/api/images/safety-*/viewer-source', route =>
      json(route, { original_image_base64: 'data:image/png;base64,' + png }));
    await page.route('**/api/images/safety-*/source.png', async route => {
      if (holdRightSource && route.request().url().includes('/safety-R/')) {
        heldRightSource = route; notifyRightSource(); return;
      }
      return route.fulfill({ contentType: 'image/png', body: pngBytes });
    });
    await page.route('**/api/images/safety-*/measurements', route => json(route, { calibrated: false, max_diameter_px: 25, ortho_diameter_px: 10, total_area_px: 200, lesions: [] }));
    await page.route('**/api/reviews/batch', route => {
      batchCalls++;
      if (failSave) return json(route, { detail: 'Synthetic save failure' }, 503);
      const payload = route.request().postDataJSON();
      fixture.review_revision++;
      // Mirror persist_review_batch: only a completed save of every image marks the case reviewed.
      fixture.status = payload.review_status === 'DRAFT' ? 'PARTIALLY_REVIEWED' : 'REVIEWED';
      fixture.images.forEach(anh => {
        const body = payload.reviews.find(row => row.image_id === anh.image_id);
        anh.review = { ...body, review_id: 'saved-' + anh.image_id, doctor_id: 'synthetic-doctor' };
      });
      return json(route, { status: 'SUCCESS', study_id: fixture.study_id, review_revision: fixture.review_revision,
        reviews: fixture.images.map(anh => ({ review_id: anh.review.review_id, image_id: anh.image_id,
          prediction_id: anh.prediction.prediction_id, doctor_action: anh.review.doctor_action })) });
    });
    const userScopedMaskKey = await page.evaluate(async () => {
      const { maskDraftKey } = await import('/static/app/state.js');
      return maskDraftKey('safety-study', 'safety-L');
    });
    const legacyUnscopedMaskKey = 'draft_mask_safety-study_safety-L';
    await page.evaluate(({ mask: matNa, scopedKey, legacyKey }) => {
      localStorage.setItem(scopedKey, JSON.stringify({
        schema_version: 2, study_id: 'safety-study', image_id: 'safety-L', side: 'L',
        base_version: 1, base_review_id: null, saved_at: Date.now(), mask_rle: matNa,
      }));
      localStorage.setItem(legacyKey, JSON.stringify({
        schema_version: 1, study_id: 'safety-study', image_id: 'safety-L', side: 'L',
        base_version: 1, base_review_id: null, saved_at: Date.now(), mask_rle: matNa,
      }));
    }, { mask: rle, scopedKey: userScopedMaskKey, legacyKey: legacyUnscopedMaskKey });
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.evaluate(() => { location.hash = '#viewer/safety-study'; });
    await waitForAppState(page, snapshot => snapshot.case?.study_id === 'safety-study' &&
      snapshot.case.images[0]?.seen && snapshot.case.images[0]?.mask_samples?.['1000'] === 1 &&
      !snapshot.dom.measurement_d1?.includes('Đang cập nhật'),
    { maskIndices: [1000], message: 'scoped mask draft restoration and first measurement' });
    await page.getByText('Đã phục hồi bản nháp chưa lưu gần nhất', { exact: true }).waitFor();
    await page.locator('#toasts [role=alert]').filter({ hasText: 'Phát hiện bản nháp mask cũ' }).waitFor();
    checks.push('RSK-02 restores only the current user’s mask draft and warns about unowned legacy data');
    await page.locator('[data-action=quick-print]').click();
    assert.equal(batchCalls, 0);
    assert.equal(page.url().includes('#viewer/safety-study'), true);
    assert.equal(await page.evaluate(async () => (await import('/static/app/state.js')).state.case.images[1].seen || false), false);
    checks.push('QA-002 print never fabricates seen or saves an unviewed side');
    holdRightSource = true;
    const rightSourceStarted = new Promise(resolve => { notifyRightSource = resolve; });
    await page.locator('[data-action=side-R]').click();
    await rightSourceStarted;
    assert.equal(await page.locator('#notes').isDisabled(), true, 'notes are locked while a different image loads');
    assert.equal(await page.locator('#viewerImageSelect').isDisabled(), true,
      'image selection must lock while the selected source is still loading');
    assert.equal(await page.locator('[data-action^="side-"]:not(:disabled)').count(), 0,
      'side switching controls must lock while the selected source is still loading');
    await page.locator('#notes').evaluate(element => {
      element.value = 'Synthetic stale input while source is pending';
      element.dispatchEvent(new Event('input', { bubbles: true }));
    });
    assert.equal(await page.evaluate(async () => (await import('/static/app/state.js')).state.case.images[0].notes), '');
    await heldRightSource.fulfill({ contentType: 'image/png', body: pngBytes });
    holdRightSource = false;
    await waitForAppState(page, snapshot => snapshot.case?.images?.every(anh => anh.seen),
      { message: 'both synthetic sides viewed after source load' });
    checks.push('viewer source loading locks clinical inputs and rejects stale input events');
    await page.locator('#notes').fill('');
    await page.locator('#notes').pressSequentially('.nang1 ');
    assert.doesNotMatch(await page.locator('#notes').inputValue(), /O-RADS\s*\d|lành tính/iu);
    await page.locator('[data-action=quick-print]').click();
    assert.equal(batchCalls, 0, 'unresolved template placeholders cannot be saved');
    await page.locator('#notes').fill('Nhận định O-RADS 4.');
    await page.locator('#oradsScore').selectOption('O-RADS 2');
    await page.locator('[data-action=quick-print]').click();
    assert.equal(batchCalls, 0, 'conflicting notes/category must be reviewed');
    assert.equal(await page.locator('#reviewContentWarning').isVisible(), true);
    await page.locator('#reviewContentAck').check();
    checks.push('QA-009 neutral templates and unresolved/mismatched content are gated before save');
    await page.locator('#notes').fill('Nhận định O-RADS 2.');
    await page.locator('[data-action=quick-print]').click();
    await waitForAppState(page, snapshot => !snapshot.busy, { message: 'failed review save settled' });
    assert.equal(batchCalls, 1);
    assert.ok(await page.evaluate(key => localStorage.getItem(key), userScopedMaskKey),
      'failed review save must retain the local mask draft');
    assert.equal(page.url().includes('#viewer/safety-study'), true);
    assert.equal(await page.evaluate(() => window.__printCalls), 0);
    checks.push('QA-002 failed save retains viewer and never prints');
    // Acknowledged save prints only the persisted revision and actual clinician.
    failSave = false;
    await page.locator('[data-action=quick-print]').click();
    await page.waitForFunction(() => location.hash.includes('revision=1'));
    await page.locator('#reportData .report-footer').first().waitFor();
    await page.waitForFunction(() => window.__printCalls === 1);
    assert.equal(await page.evaluate(key => localStorage.getItem(key), userScopedMaskKey), null,
      'a successfully acknowledged review must remove the per-side mask draft');
    assert.notEqual(await page.evaluate(key => localStorage.getItem(key), legacyUnscopedMaskKey), null,
      'an unowned legacy draft must not be deleted as if it belonged to the current clinician');
    assert.match(await page.locator('#reportData .report').innerText(), /synthetic-doctor/);
    assert.doesNotMatch(await page.locator('#reportData .report').innerText(), /Người rà soát: doctor\b/);
    checks.push('QA-002/003 confirmed snapshot prints persisted clinician and revision');
    const printRoot = page.locator('#printRoot .report');
    await printRoot.waitFor({ state: 'attached' });
    const printText = await printRoot.innerText();
    assert.match(printText, /O-RADS 2/);
    assert.match(printText, /Nhận định O-RADS 2\./);
    await page.emulateMedia({ media: 'print' });
    await page.pdf({ path: path.join(out, 'remediated-actual-print.pdf'), format: 'A4', printBackground: true });
    await page.emulateMedia({ media: 'screen' });
    fs.writeFileSync(path.join(out, 'remediated-actual-print-text.json'), JSON.stringify({
      scope: 'synthetic saved review rendered by the real browser print handler',
      reportPages: await printRoot.locator('.report-summary-page, .report-evidence-page').count(),
      text: printText,
    }, null, 2));
    // A newer server revision must invalidate a previously acknowledged print request.
    fixture.review_revision++;
    await page.evaluate(() => { location.hash = '#dashboard'; });
    await page.locator('#dashData .metrics').waitFor();
    await page.evaluate(() => { location.hash = '#report/safety-study?print=1&revision=1'; });
    const staleRevisionBlock = page.locator('#reportData .banner.warning[data-report-state="revision-conflict"]');
    await staleRevisionBlock.waitFor();
    assert.match(await staleRevisionBlock.innerText(), /Phiên bản yêu cầu: 1; máy chủ: 2/);
    assert.equal(await page.locator('[data-action="print"]').isDisabled(), true,
      'A stale revision must leave print disabled.');
    assert.equal(await page.evaluate(() => window.__printCalls), 1);
    assert.equal(batchCalls, 2);
    assert.ok(reportReads >= 2);
    checks.push('QA-002 stale revision cannot auto-print');

    const seededSignedCases = seedSignedPrelimQueue(server, 51, fixtures.left);
    assert.equal(seededSignedCases.length, 51);
    const foreignSignedCases = seedSignedPrelimQueue(server, 1, fixtures.left,
      'synthetic-other-facility', 'SYNTHETIC-FOREIGN');
    const doctorToken = await apiBearerToken(page, server);
    const firstSignedPageResponse = await page.request.post(server.base + '/api/workspace/cases/search', {
      headers: { Authorization: `Bearer ${doctorToken}` },
      data: { statuses: ['SIGNED_PRELIM'], limit: 50, offset: 0 },
    });
    assert.equal(firstSignedPageResponse.status(), 200, await firstSignedPageResponse.text());
    const firstSignedPage = await firstSignedPageResponse.json();
    assert.equal(firstSignedPage.total, 51);
    assert.equal(firstSignedPage.items.length, 50);
    assert.ok(firstSignedPage.items.every(item => item.status === 'SIGNED_PRELIM'));
    const secondSignedPageResponse = await page.request.post(server.base + '/api/workspace/cases/search', {
      headers: { Authorization: `Bearer ${doctorToken}` },
      data: { statuses: ['SIGNED_PRELIM'], limit: 50, offset: 50 },
    });
    assert.equal(secondSignedPageResponse.status(), 200, await secondSignedPageResponse.text());
    const secondSignedPage = await secondSignedPageResponse.json();
    assert.equal(secondSignedPage.items.length, 1);
    assert.equal(secondSignedPage.items[0].study_id, seededSignedCases[0].study_id);
    const signedDetailResponse = await page.request.get(
      server.base + `/api/cases/${seededSignedCases[0].study_id}`,
      { headers: { Authorization: `Bearer ${doctorToken}` } },
    );
    assert.equal(signedDetailResponse.status(), 200, await signedDetailResponse.text());
    const signedDetail = await signedDetailResponse.json();
    assert.equal(signedDetail.status, 'SIGNED_PRELIM');
    assert.equal(signedDetail.patient_id, null, 'The synthetic fixture must not invent a patient ID.');
    assert.equal(signedDetail.images.length, 1);
    assert.ok(signedDetail.images[0].review);
    const signedSourceResponse = await page.request.get(
      server.base + `/api/images/${seededSignedCases[0].image_id}/source.png`,
      { headers: { Authorization: `Bearer ${doctorToken}` } },
    );
    assert.equal(signedSourceResponse.status(), 200, await signedSourceResponse.text());
    const adminCaseSearch = await adminPage.request.post(server.base + '/api/workspace/cases/search', {
      headers: { Authorization: `Bearer ${adminToken}` },
      data: { limit: 50, offset: 0 },
    });
    assert.equal(adminCaseSearch.status(), 403, await adminCaseSearch.text(),
      'The clinical work queue requires an assigned facility even for a global administrator.');
    assert.deepEqual(await adminCaseSearch.json(), { detail: 'Tài khoản chưa được gán cơ sở y tế.' });
    const adminForeignDetail = await adminPage.request.get(
      server.base + `/api/cases/${foreignSignedCases[0].study_id}`,
      { headers: { Authorization: `Bearer ${adminToken}` } },
    );
    assert.equal(adminForeignDetail.status(), 404, await adminForeignDetail.text(),
      'Clinical case access does not inherit the global administrator scope.');
    assert.deepEqual(await adminForeignDetail.json(), { detail: 'Không tìm thấy ca khám.' });
    const doctorForeignDetail = await page.request.get(
      server.base + `/api/cases/${foreignSignedCases[0].study_id}`,
      { headers: { Authorization: `Bearer ${doctorToken}` } },
    );
    assert.equal(doctorForeignDetail.status(), 404, await doctorForeignDetail.text(),
      'A provisioned doctor remains limited to the assigned facility without confirming foreign case existence.');
    assert.deepEqual(await doctorForeignDetail.json(), { detail: 'Không tìm thấy ca khám.' });
    await page.evaluate(() => {
      location.hash = '#approval';
    });
    await page.locator('.error-code').waitFor();
    assert.equal(await page.locator('.error-code').innerText(), '404',
      'The disconnected legacy reviewer route must not be exposed to a doctor.');
    checks.push('P0 global admin and facility-scoped doctor cannot retrieve foreign clinical cases; legacy approval route returns 404');

    const quotaPage = await server.browser.newPage({ viewport: { width: 1366, height: 768 } });
    quotaPage.on('pageerror', error => errors.push(error.message));
    await quotaPage.addInitScript(() => {
      for (const key of Object.keys(localStorage)) if (key.startsWith('ova.demo-patients.')) localStorage.removeItem(key);
      const original = Storage.prototype.setItem;
      Storage.prototype.setItem = function (key, value) {
        if (String(key).startsWith('ova.demo-patients.')) throw new DOMException('Synthetic quota exhaustion', 'QuotaExceededError');
        return original.call(this, key, value);
      };
    });
    await login(quotaPage, server);
    await quotaPage.evaluate(() => { location.hash = '#intake'; });
    await quotaPage.locator('[data-select="0"]').waitFor();
    assert.equal(await quotaPage.locator('[data-select]').count(), 4);
    assert.doesNotMatch(await quotaPage.locator('main').innerText(), /chỉ giữ trong phiên này/,
      'Facility directory records are loaded from the isolated server, not local browser storage.');
    await quotaPage.locator('[data-select="0"]').click();
    await quotaPage.locator('[data-file=L]').waitFor();
    checks.push('QA-005 independent browser reads the server-backed directory regardless of local storage quota');
    assert.deepEqual(errors, []);
    fs.writeFileSync(path.join(out, 'safety-results.json'), JSON.stringify({ status: 'PASS', checks, geometries,
      pageErrors: errors, scope: 'synthetic UI fault injection; isolated DOCTOR/ADMIN access checks; clinical writes mocked' }, null, 2));
    console.log(JSON.stringify({ status: 'PASS', checks, geometries, pageErrors: errors.length }));
  } finally {
    const isolatedRuntime = server.runtime;
    await server.close();
    assert.equal(fs.existsSync(isolatedRuntime), false,
      'The isolated safety database containing seeded synthetic cases must be removed.');
  }
}
main().catch(error => { console.error(error.stack || error); process.exitCode = 1; });
