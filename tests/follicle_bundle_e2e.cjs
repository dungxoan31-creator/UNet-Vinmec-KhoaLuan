// Real application/UI/API integration using only isolated synthetic fixtures.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { randomUUID } = require('node:crypto');
const { execFileSync } = require('node:child_process');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { fixtureBearerToken, signInWithGoogle } = require('./helpers/google_auth_e2e.cjs');
const { ensureSyntheticFixtures } = require('./helpers/synthetic_fixtures.cjs');
const { waitForAppState } = require('./helpers/app_state_wait.cjs');

(async () => {
  const fixtures = ensureSyntheticFixtures();
  const server = await startIsolatedBrowser();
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
    const study = await api('/api/cases', {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': randomUUID() },
      body: JSON.stringify({ study_date: '2026-11-15', active_ovary_side: 'LEFT', patient_id: null }),
    });
    const started = await post(`/api/cases/${study.study_id}/exam-status`, {
      action: 'start', expected_revision: study.review_revision || 0,
    });
    const pageId = randomUUID();
    const lease = await post(`/api/workspace/cases/${study.study_id}/lease`, { tab_id: randomUUID(), page_instance_id: pageId });
    const leaseHeaders = { 'X-Case-Lease-Token': lease.lease_token, 'X-Case-Page-Instance-Id': pageId };
    const form = new FormData();
    form.append('file', new Blob([fs.readFileSync(fixtures.left)], { type: 'image/png' }), path.basename(fixtures.left));
    form.append('study_id', study.study_id);
    form.append('laterality', 'L');
    const image = await api('/api/upload', {
      method: 'POST', body: form,
      headers: { ...leaseHeaders, 'Idempotency-Key': randomUUID(), 'X-Case-Expected-Revision': String(started.review_revision) },
    });
    const prediction = await api(`/api/predict/${image.image_id}`, {
      method: 'POST', headers: { ...leaseHeaders, 'Idempotency-Key': randomUUID(), 'X-Case-Expected-Revision': String(image.review_revision) },
    });
    await api(`/api/workspace/cases/${study.study_id}/lease`, {
      method: 'DELETE', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lease_token: lease.lease_token, page_instance_id: pageId }),
    });
    const page = await server.browser.newPage({ viewport: { width: 1500, height: 1050 } });
    page.setDefaultTimeout(12000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await signInWithGoogle(page, server.base);
    await page.goto(`${server.base}/#viewer/${study.study_id}`);
    await page.locator('#viewport').waitFor();
    await waitForAppState(page, s => !s.busy && s.dom.selected_image_id === image.image_id && !s.dom.selector_disabled,
      { message: 'synthetic image loaded' });
    assert.equal(await page.locator('#follicleCount').textContent(), '—');
    await page.locator('.viewer-more-actions > summary').click();
    const responsePromise = page.waitForResponse(response => new URL(response.url()).pathname.endsWith('/follicles.zip'));
    const downloadPromise = page.waitForEvent('download');
    await page.locator('[data-action=download-follicle-masks]').click();
    const response = await responsePromise;
    assert.equal(response.status(), 200);
    assert.equal(response.headers()['cache-control'], 'no-store');
    const requestUrl = new URL(response.url());
    assert.equal(requestUrl.searchParams.get('prediction_id'), prediction.prediction_id);
    assert.equal(requestUrl.searchParams.get('kind'), 'ai');
    const download = await downloadPromise;
    const archivePath = await download.path();
    const summary = JSON.parse(execFileSync(path.join(process.cwd(), '.venv', 'Scripts', 'python.exe'), ['-c',
      "import json,sys,zipfile; z=zipfile.ZipFile(sys.argv[1]); d=json.loads(z.read('ai_items.json')); print(json.dumps({'files':sorted(z.namelist()),'overlay_included':d['overlay_included'],'source_image_included':d['source_image_included'],'region_semantics':d['region_semantics'],'coordinate_space':d['coordinate_space']}))",
      archivePath], { encoding: 'utf8' }));
    assert.deepEqual(summary.files, ['ai_instance.png', 'ai_items.json', 'ai_mask.png']);
    assert.equal(summary.source_image_included, false);
    assert.equal(summary.overlay_included, false);
    assert.equal(summary.region_semantics, 'UNCONFIRMED');
    assert.equal(summary.coordinate_space, 'decoded-source-image');
    await waitForAppState(page, s => s.editing?.allowed && s.editing.leaseToken, { message: 'doctor owns the case lease' });
    await page.locator('#doctorConclusion > summary').click();
    await page.locator('#folliclePanel > summary').click();
    const canvas = page.locator('#viewport');
    const mark = async (button, offset) => {
      await button.click();
      await canvas.scrollIntoViewIfNeeded();
      const bounds = await canvas.boundingBox();
      const x = bounds.x + bounds.width / 2;
      const y = bounds.y + bounds.height / 2;
      await page.mouse.click(x - offset, y);
      await page.mouse.click(x + offset, y);
    };
    await mark(page.locator('#addFollicleMark'), 14);
    await mark(page.locator('[data-follicle-edit="0"]'), 20);
    await mark(page.locator('#addFollicleMark'), 27);
    await page.locator('[data-follicle-delete="1"]').click();
    assert.equal(await page.locator('[data-follicle-edit]').count(), 1);
    assert.equal(await page.locator('#follicleCount').textContent(), '—');
    await page.locator('#confirmFollicleMarks').check();
    const saved = page.waitForResponse(r => new URL(r.url()).pathname === '/api/reviews/batch');
    await page.locator('[data-action=save-review]').click();
    const savedResponse = await saved;
    assert.equal(savedResponse.status(), 200, await savedResponse.text());
    await page.waitForFunction(() => document.querySelector('#follicleCount')?.textContent === '1');
    const reopened = await api('/api/cases/' + study.study_id);
    const review = reopened.images.find(row => row.image_id === image.image_id).review;
    assert.equal(review.hitl_feedback.follicle_review.confirmed, true);
    assert.equal(review.hitl_feedback.follicle_review.marks.length, 1);
    assert.deepEqual(review.verified_mask_rle, prediction.rle_mask);
    await page.reload();
    await page.waitForFunction(() => document.querySelector('#follicleCount')?.textContent === '1');
    assert.deepEqual(errors, []);
    const report = { status: 'PASS', data: 'ISOLATED_SYNTHETIC_ONLY', real_model_inference: true,
      browser_download: true, version_pinned: true, manual_review_reloaded: true, cache_control: 'no-store', ...summary };
    console.log(JSON.stringify(report));
  } finally {
    await server.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
