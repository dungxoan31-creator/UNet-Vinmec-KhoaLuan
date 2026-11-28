// Real application/UI/API integration using only isolated synthetic fixtures.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHash, randomUUID } = require('node:crypto');
const { execFileSync } = require('node:child_process');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { fixtureBearerToken, signInWithGoogle } = require('./helpers/google_auth_e2e.cjs');
const { ensureSyntheticFixtures } = require('./helpers/synthetic_fixtures.cjs');
const { waitForAppState } = require('./helpers/app_state_wait.cjs');
const { sampleServer } = require('./helpers/pilot_process_metrics.cjs');

(async () => {
  const fixtures = ensureSyntheticFixtures();
  const pilotShadow = process.argv.includes('--shadow');
  const server = await startIsolatedBrowser({ shadowFixture: pilotShadow ? fixtures.left : null });
  const resources = sampleServer(server.processId);
  try {
    const headers = { Authorization: `Bearer ${fixtureBearerToken(server)}` };
    const api = async (url, options = {}) => {
      const response = await fetch(server.base + url, { ...options, headers: { ...headers, ...options.headers } });
      const body = await response.json();
      assert.ok(response.ok, `${url}: ${response.status} ${JSON.stringify(body)}`);
      return body;
    };
    const post = (url, body) => api(url, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    const patient = await post('/api/patient-directory', {
      display_name: 'Hồ sơ tổng hợp kiểm thử nang', birth_date: '1991-03-02',
      gender: 'female', phone: '0000000000', national_id: '000000000003',
    });
    const study = await api('/api/cases', {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': randomUUID() },
      body: JSON.stringify({ study_date: '2026-11-15', active_ovary_side: 'LEFT', patient_directory_id: patient.id }),
    });
    const started = await post(`/api/cases/${study.study_id}/exam-status`, {
      action: 'start', expected_revision: study.review_revision || 0,
    });
    const pageId = randomUUID();
    const lease = await post(`/api/workspace/cases/${study.study_id}/lease`, { tab_id: randomUUID(), page_instance_id: pageId });
    const leaseHeaders = { 'X-Case-Lease-Token': lease.lease_token, 'X-Case-Page-Instance-Id': pageId };
    const form = new FormData();
    const source = fs.readFileSync(fixtures.left);
    form.append('laterality_confirmation', 'L:' + createHash('sha256').update(source).digest('hex'));
    form.append('file', new Blob([source], { type: 'image/png' }), path.basename(fixtures.left));
    form.append('study_id', study.study_id);
    form.append('laterality', 'L');
    const image = await api('/api/upload', {
      method: 'POST', body: form,
      headers: { ...leaseHeaders, 'Idempotency-Key': randomUUID(), 'X-Case-Expected-Revision': String(started.review_revision) },
    });
    const primaryStarted = Date.now();
    const prediction = await api(`/api/predict/${image.image_id}?pixel_spacing_mm=0.2`, {
      method: 'POST', headers: { ...leaseHeaders, 'Idempotency-Key': randomUUID(), 'X-Case-Expected-Revision': String(image.review_revision) },
    });
    const primaryTiming = { startMs: primaryStarted, responseMs: Date.now(), ...prediction.timings };
    await api(`/api/workspace/cases/${study.study_id}/lease`, {
      method: 'DELETE', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lease_token: lease.lease_token, page_instance_id: pageId }),
    });
    const page = await server.browser.newPage({ viewport: { width: 1500, height: 1050 } });
    page.setDefaultTimeout(12000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const zipTrace = [];
    const trace = (event, details = {}) => zipTrace.push({ event, ms: Date.now(), ...details });
    await page.exposeFunction('recordZipTrace', trace);
    await page.addInitScript(() => {
      const url = /\/api\/images\/[^/]+\/follicles\.zip/;
      const originalFetch = window.fetch;
      window.fetch = async function (input, options) {
        if (!url.test(String(input))) return originalFetch.apply(this, arguments);
        void window.recordZipTrace('fetch_start');
        try {
          const response = await originalFetch.apply(this, arguments);
          void window.recordZipTrace('fetch_headers', { status: response.status });
          const blob = response.blob.bind(response);
          response.blob = async () => {
            const body = await blob();
            void window.recordZipTrace('blob_ready', { bytes: body.size, type: body.type });
            return body;
          };
          return response;
        } catch (error) {
          void window.recordZipTrace('fetch_error', { type: error.name });
          throw error;
        }
      };
      document.addEventListener('click', (event) => {
        if (event.target.closest('[data-action=download-follicle-masks]'))
          void window.recordZipTrace('button_click', { trusted: event.isTrusted });
      }, true);
      const anchorClick = HTMLAnchorElement.prototype.click;
      HTMLAnchorElement.prototype.click = function () {
        if (this.download) void window.recordZipTrace('anchor_click', { attached: this.isConnected, filename: this.download });
        return anchorClick.call(this);
      };
      if (PerformanceObserver.supportedEntryTypes.includes('longtask')) {
        new PerformanceObserver((list) => {
          for (const entry of list.getEntries()) void window.recordZipTrace('long_task', { duration: entry.duration });
        }).observe({ type: 'longtask', buffered: true });
      }
    });
    page.on('requestfailed', req => {
      if (req.url().includes('/follicles.zip')) trace('network_error', { error: req.failure()?.errorText });
    });
    page.on('download', download => trace('native_download', { filename: download.suggestedFilename() }));
    await signInWithGoogle(page, server.base);
    await page.goto(`${server.base}/#viewer/${study.study_id}`);
    await page.locator('#viewport').waitFor();
    await waitForAppState(page, s => !s.busy && s.dom.selected_image_id === image.image_id && !s.dom.selector_disabled,
      { message: 'synthetic image loaded' });
    await waitForAppState(page, s => s.editing?.allowed && s.editing.leaseToken, { message: 'doctor owns the case lease' });
    assert.equal(await page.locator('#additionalTools').evaluate(el => el.open), false);
    assert.equal(await page.locator('[data-action="run-follicle-ai"]').count(), 0);
    await page.evaluate(async () => {
      const { state } = await import('/static/app/state.js');
      let dirty = state.dirty;
      Object.defineProperty(state, 'dirty', {
        configurable: true,
        get: () => dirty,
        set: (next) => {
          if (dirty !== next) void window.recordZipTrace('dirty_changed', {
            value: next, stack: new Error().stack.split('\n').slice(2, 5),
          });
          dirty = next;
        },
      });
    });
    // Measurements (and any auto-draft) have settled once the image summary is rendered.
    await page.waitForFunction(() => document.querySelector('#assessmentSummaryList dt'));
    // This synthetic image has no lesion or AI follicle, so there is no finding to draft and no px-only size text.
    assert.doesNotMatch(await page.locator('#morphology').inputValue(), /px|chưa hiệu chuẩn/);
    const morphologyBeforeDownload = await page.locator('#morphology').inputValue();
    await page.locator('.viewer-more-actions > summary').click();
    const responsePromise = page.waitForResponse(response => new URL(response.url()).pathname.endsWith('/follicles.zip'));
    const downloadPromise = page.waitForEvent('download', { timeout: 30_000 });
    trace('listeners_registered');
    let response, download;
    try {
      [response, download] = await Promise.all([
        responsePromise, downloadPromise, page.locator('[data-action=download-follicle-masks]').click(),
      ]);
    } catch (error) {
      console.error(JSON.stringify({ zipTrace, errors, notices: await page.locator('#toasts').textContent() }));
      throw error;
    }
    assert.equal(response.status(), 200);
    assert.equal(response.headers()['cache-control'], 'no-store');
    const requestUrl = new URL(response.url());
    assert.equal(requestUrl.searchParams.get('prediction_id'), prediction.prediction_id);
    assert.equal(requestUrl.searchParams.get('kind'), 'ai');
    const archivePath = await download.path();
    const downloaded = fs.readFileSync(archivePath);
    const browserZip = await response.body();
    assert.deepEqual(downloaded, browserZip);
    trace('file_verified', {
      bytes: downloaded.length, sha256: createHash('sha256').update(downloaded).digest('hex'),
    });
    assert.equal(await page.locator('#morphology').inputValue(), morphologyBeforeDownload);
    assert.ok(!zipTrace.some(row => row.event === 'dirty_changed' && row.value === true));
    const downloadTrace = zipTrace.slice();
    const summary = JSON.parse(execFileSync(path.join(process.cwd(), '.venv', 'Scripts', 'python.exe'), ['-c',
      "import hashlib,json,sys,zipfile; z=zipfile.ZipFile(sys.argv[1]); d=json.loads(z.read('ai_items.json')); print(json.dumps({'files':sorted(z.namelist()),'overlay_included':d['overlay_included'],'source_image_included':d['source_image_included'],'region_semantics':d['region_semantics'],'coordinate_space':d['coordinate_space'],'mask_sha256':{name:hashlib.sha256(z.read(name)).hexdigest() for name in z.namelist() if name.endswith('.png')}}))",
      archivePath], { encoding: 'utf8' }));
    assert.deepEqual(summary.files, ['ai_instance.png', 'ai_items.json', 'ai_mask.png']);
    assert.equal(summary.source_image_included, false);
    assert.equal(summary.overlay_included, false);
    assert.equal(summary.region_semantics, 'UNCONFIRMED');
    assert.equal(summary.coordinate_space, 'decoded-source-image');
    await page.locator('#additionalTools > summary').click();
    await page.locator('#additionalTabFollicles').click();
    // Any AI estimate is shown immediately and labelled; it is never shown as the confirmed count.
    const aiMarks = await page.evaluate(async () => (await import('/static/app/state.js')).state.case.images[0].manualFollicles?.length ?? 0);
    assert.equal(await page.locator('#folliclePanelTotal').textContent(), aiMarks ? `${aiMarks} · AI ước tính` : '—');
    assert.equal(await page.locator('#follicleEditStatus').textContent(), aiMarks ? 'AI ước tính' : '');
    const canvas = page.locator('#viewport');
    const readMarks = () => page.evaluate(async () => {
      const { state } = await import('/static/app/state.js');
      return state.case.images[0].manualFollicles;
    });
    const mark = async (button, offset) => {
      await button.click();
      await canvas.scrollIntoViewIfNeeded();
      const bounds = await canvas.boundingBox();
      const x = bounds.x + bounds.width / 2;
      const y = bounds.y + bounds.height / 2;
      await page.mouse.click(x - offset, y);
      await page.mouse.click(x + offset, y);
    };
    // Model-space candidates must round-trip through source coordinates onto the mask.
    const projectedCandidates = await page.evaluate(async () => {
      const { state } = await import('/static/app/state.js');
      const { letterbox, nguonThanhMoHinh } = await import('/static/app/coordinates.js');
      const image = state.case.images[0];
      const box = letterbox(...(image.dimensions ?? [image.width, image.height]));
      const candidates = image.prediction.measurements.follicles.items.filter(item => !item.low_solidity);
      return image.manualFollicles.map((mark, index) => {
        const toModel = ([x, y]) => nguonThanhMoHinh(x, y, box);
        const [a, b] = mark.points.map(toModel);
        const [x, y] = candidates[index].inner_center ?? candidates[index].center;
        const outline = image.aiFollicleOutlines.get(JSON.stringify(mark.points)) ?? [];
        return {
          centerError: Math.hypot((a.x + b.x) / 2 - x, (a.y + b.y) / 2 - y),
          outlineErrors: outline.map((point, i) => {
            const projected = toModel(point);
            const [x, y] = candidates[index].outline[i];
            return Math.hypot(projected.x - x, projected.y - y);
          }),
        };
      });
    });
    assert.ok(projectedCandidates.length > 0);
    assert.ok(projectedCandidates.some(candidate => candidate.outlineErrors.length >= 3));
    for (const { centerError, outlineErrors } of projectedCandidates) {
      assert.ok(centerError < 1e-6 && outlineErrors.every(error => error < 1e-6));
    }
    assert.equal(await page.locator('#btnToggleFollicles').isVisible(), true);
    const aiDeletes = page.locator('[data-follicle-delete]');
    for (let remaining = await aiDeletes.count(); remaining > 0; remaining--) await aiDeletes.last().click();
    await mark(page.locator('#addFollicleMark'), 14);
    const beforeZoom = await readMarks();
    const bounds = await canvas.boundingBox();
    await page.mouse.move(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);
    await page.mouse.wheel(0, -100);
    await mark(page.locator('[data-follicle-edit="0"]'), 14 * 1.12);
    const zoomed = await readMarks();
    for (const [index, point] of zoomed[0].points.entries()) {
      assert.ok(Math.hypot(point[0] - beforeZoom[0].points[index][0],
        point[1] - beforeZoom[0].points[index][1]) < 1);
    }
    await page.locator('#undoFollicleMark').click();
    assert.deepEqual(await readMarks(), beforeZoom);
    await page.mouse.move(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);
    await page.mouse.wheel(0, 100);
    await mark(page.locator('[data-follicle-edit="0"]'), 20);
    await mark(page.locator('#addFollicleMark'), 27);
    await page.locator('[data-follicle-delete="1"]').click();
    assert.equal(await page.locator('[data-follicle-edit]').count(), 1);
    assert.doesNotMatch(await page.locator('#folliclePanelTotal').textContent(), /^\s*1\s*$/);
    assert.equal(await page.locator('#assessmentSaveStatus').textContent(), 'Chưa lưu trên máy chủ');
    await page.locator('#notes').fill('Đã rà soát các dấu nang trên ảnh tổng hợp.');
    await page.locator('#confirmFollicleMarks').check();
    const saved = page.waitForResponse(r => new URL(r.url()).pathname === '/api/reviews/batch');
    await page.locator('[data-action=save-review]').click();
    await page.locator('#modal button[type="submit"]').click();
    const savedResponse = await saved.catch(async (error) => {
      const status = await page.locator('#assessmentSaveStatus').textContent();
      const notices = await page.locator('#toasts').textContent();
      throw Error(`Review request missing. ${status} ${notices} ${errors.join('; ')}`, { cause: error });
    });
    assert.equal(savedResponse.status(), 200, await savedResponse.text());
    assert.equal((await savedResponse.json()).exam_status, 'COMPLETED');
    await waitForAppState(page, s => !s.busy && s.case?.exam_status === 'COMPLETED' && !s.editing?.allowed,
      { message: 'completed follicle review acknowledged' });
    const reopened = await api('/api/cases/' + study.study_id);
    const review = reopened.images.find(row => row.image_id === image.image_id).review;
    assert.equal(review.hitl_feedback.follicle_review.confirmed, true);
    assert.equal(review.hitl_feedback.follicle_review.marks.length, 1);
    assert.equal(review.hitl_feedback.follicle_review.pixel_spacing_mm, 0.2);
    const [p1, p2] = review.hitl_feedback.follicle_review.marks[0].points;
    const mm = Math.hypot(p2[0] - p1[0], p2[1] - p1[1]) * 0.2;
    assert.deepEqual(review.verified_mask_rle, prediction.rle_mask);
    await page.reload();
    await page.locator('#additionalTools > summary').click();
    await page.locator('#additionalTabFollicles').click();
    await page.waitForFunction(() => document.querySelector('#folliclePanelTotal')?.textContent === '1');
    assert.ok((await page.locator('#follicleTableBody').textContent()).includes(mm.toFixed(1) + ' mm'));
    assert.deepEqual(errors, []);
    const report = { status: 'PASS', data: 'ISOLATED_SYNTHETIC_ONLY', real_model_inference: true,
      browser_download: true, version_pinned: true, manual_review_reloaded: true, zoom_undo_and_calibration: true,
      cache_control: 'no-store', pilotShadow, primaryTiming, zipTrace: downloadTrace,
      resourceSamples: resources.samples.filter(row =>
        row.ms >= downloadTrace.find(event => event.event === 'button_click').ms - 170 &&
        row.ms <= downloadTrace.at(-1).ms + 170),
      shadowEvents: server.shadowEvents, ...summary };
    console.log(JSON.stringify(report));
  } finally {
    resources.stop();
    await server.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
