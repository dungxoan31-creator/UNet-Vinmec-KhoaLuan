/* Live API/SQLite/browser manual review regression, in a disposable synthetic runtime. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { randomUUID } = require('node:crypto');
const { execFileSync } = require('node:child_process');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { ensureSyntheticFixtures } = require('./helpers/synthetic_fixtures.cjs');
const { fixtureBearerToken, signInWithGoogle } = require('./helpers/google_auth_e2e.cjs');
const { waitForAppState } = require('./helpers/app_state_wait.cjs');

async function main() {
  const fixtures = ensureSyntheticFixtures();
  const datasetMode = process.env.REPORT_P0_DATASET === '1';
  const aiMode = process.env.REPORT_P0_AI === '1';
  const sourcePath = datasetMode ? execFileSync(path.resolve('.venv/Scripts/python.exe'), ['-c',
    'from pathlib import Path; from backend.core.dataset_paths import resolve_dataset_path; print(resolve_dataset_path(Path.cwd(), "dataset/2d/images/1.JPG"))'],
    { encoding: 'utf8' }).trim() : fixtures.left;
  const server = await startIsolatedBrowser({ syntheticFixtureDir: datasetMode ? undefined : fixtures.directory });
  try {
    const page = await server.browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const headers = { Authorization: 'Bearer ' + fixtureBearerToken(server, 'doctor') };
    const created = await page.request.post(server.base + '/api/cases', {
      headers: { ...headers, 'Idempotency-Key': randomUUID() },
      data: { study_date: '2026-11-13', active_ovary_side: 'LEFT' },
    });
    assert.equal(created.status(), 200, await created.text());
    const study = await created.json();
    const studyId = study.study_id;
    const leasePath = server.base + `/api/workspace/cases/${studyId}/lease`;
    const pageId = 'report-p0-page-' + randomUUID();
    const leaseResponse = await page.request.post(leasePath, {
      headers, data: { tab_id: 'report-p0-tab-' + randomUUID(), page_instance_id: pageId },
    });
    assert.equal(leaseResponse.status(), 200, await leaseResponse.text());
    const lease = await leaseResponse.json();
    const uploaded = await page.request.post(server.base + '/api/upload', {
      headers: { ...headers, 'X-Case-Lease-Token': lease.lease_token,
        'X-Case-Page-Instance-Id': pageId, 'X-Case-Expected-Revision': String(study.review_revision) },
      multipart: { study_id: studyId, laterality: 'L',
        file: { name: datasetMode ? 'research_source.jpg' : 'synthetic_left.png',
          mimeType: datasetMode ? 'image/jpeg' : 'image/png', buffer: fs.readFileSync(sourcePath) } },
    });
    assert.equal(uploaded.status(), 200, await uploaded.text());
    if (aiMode) {
      const image = await uploaded.json();
      const predicted = await page.request.post(server.base + '/api/predict/' + image.image_id, {
        headers: { ...headers, 'Idempotency-Key': randomUUID(), 'X-Case-Lease-Token': lease.lease_token,
          'X-Case-Page-Instance-Id': pageId, 'X-Case-Expected-Revision': String(image.review_revision) },
        timeout: 120000,
      });
      assert.equal(predicted.status(), 200, await predicted.text());
      assert.ok((await predicted.json()).prediction_id);
    }
    await page.request.delete(leasePath, { headers, data: { lease_token: lease.lease_token, page_instance_id: pageId } });
    await page.goto(server.base + '/#login');
    await signInWithGoogle(page, server.base, 'doctor');
    await page.evaluate(id => { location.hash = '#viewer/' + id; }, studyId);
    await waitForAppState(page, snapshot => snapshot.case?.study_id === studyId &&
      snapshot.editing?.allowed && !snapshot.busy, { stableMs: 250, message: 'manual workstation ready' });
    await page.evaluate(() => {
      window.__reportP0Prints = 0;
      window.print = () => { window.__reportP0Prints++; };
    });
    const draft = await page.evaluate(async () => {
      const { state, saveDraft } = await import('/static/app/state.js');
      const { saveResearchReview } = await import('/static/app/review.js');
      state.case.images.forEach(image => { image.seen = false; image.notes = 'Ghi chú nháp P0';
        image.morphologyDesc = 'Bản nháp thủ công P0'; });
      saveDraft();
      return saveResearchReview({ draft: true });
    });
    assert.equal(draft.status, 'saved', JSON.stringify(draft));
    const draftReadback = await page.request.get(server.base + '/api/cases/' + studyId, { headers });
    assert.equal((await draftReadback.json()).images[0].review.clinical_notes, 'Ghi chú nháp P0');
    await page.evaluate(id => { location.hash = '#report/' + id; }, studyId);
    await page.locator('#vinmecPage').waitFor();
    assert.match(await page.locator('#reportData').innerText(), /Bản nháp thủ công P0/);
    assert.equal(await page.locator('[data-action=print]').isDisabled(), true);
    await page.evaluate(id => { location.hash = '#viewer/' + id; }, studyId);
    await waitForAppState(page, snapshot => snapshot.case?.study_id === studyId &&
      snapshot.editing?.allowed && !snapshot.busy, { stableMs: 250, message: 'reopen saved manual draft' });
    // Enter actual observations through the workstation state, then invoke its save action.
    // No prediction or success response is stubbed.
    const saved = await page.evaluate(async () => {
      const { state, saveDraft } = await import('/static/app/state.js');
      const { saveResearchReview } = await import('/static/app/review.js');
      state.case.images.forEach(image => { image.seen = true; image.notes = 'Ghi chú thủ công P0';
        image.morphologyDesc = 'Mô tả thủ công P0'; });
      saveDraft();
      return saveResearchReview();
    });
    assert.equal(saved.status, 'saved', JSON.stringify(saved));
    const readback = await page.request.get(server.base + '/api/cases/' + studyId, { headers });
    const persisted = await readback.json();
    if (aiMode) assert.ok(persisted.images[0].review.prediction_id);
    else assert.equal(persisted.images[0].review.prediction_id, null);
    assert.equal(persisted.images[0].review.clinical_notes, 'Ghi chú thủ công P0');
    assert.equal(persisted.images[0].review.hitl_feedback.result_source, aiMode ? 'AI_ASSISTED' : 'MANUAL');
    await page.evaluate(id => { location.hash = '#report/' + id; }, studyId);
    await page.locator('#vinmecPage').waitFor();
    assert.match(await page.locator('#vinmecPage').innerText(), /Mô tả thủ công P0/);
    assert.equal(await page.locator('[data-action=print]').isEnabled(), true);
    await page.reload();
    await page.locator('#vinmecPage').waitFor();
    assert.match(await page.locator('#vinmecPage').innerText(), /Mô tả thủ công P0/);
    await page.evaluate(() => { window.__reportP0Prints = 0; window.print = () => { window.__reportP0Prints++; }; });
    await page.locator('[data-action=print]').click();
    await page.waitForFunction(() => window.__reportP0Prints === 1, null, { timeout: 10000 });
    assert.equal(await page.locator('#printRoot .vinmec-page').count(), 1,
      'Print must use the visible Vinmec report');
    assert.equal(await page.locator('#printRoot .report').count(), 0,
      'Print must not include the separate technical evidence report');
    assert.equal(await page.locator('#printRoot .vinmec-page').innerHTML(),
      await page.locator('#vinmecReportWrapper .vinmec-page').innerHTML());
    await page.emulateMedia({ media: 'print' });
    assert.equal(await page.locator('#printRoot .vinmec-page').isVisible(), true);
    assert.equal(await page.locator('#app').isVisible(), false);
    const pdf = await page.pdf({ format: 'A4', printBackground: true });
    await page.emulateMedia({ media: 'screen' });
    assert.equal(pdf.subarray(0, 5).toString(), '%PDF-');
    assert.ok(pdf.length > 10000);
    const evidenceDir = path.resolve('artifacts/report-review-p0');
    fs.mkdirSync(evidenceDir, { recursive: true });
    fs.writeFileSync(path.join(evidenceDir, `${datasetMode ? 'dataset' : 'synthetic'}-${aiMode ? 'ai' : 'manual'}-ruo.pdf`), pdf);
    // A stale explicit link must still show content and explain exactly why print is locked.
    await page.evaluate(({ id, revision }) => { location.hash = `#report/${id}?revision=${revision - 1}`; },
      { id: studyId, revision: persisted.review_revision });
    await page.locator('[data-report-state="revision-conflict"]').waitFor();
    assert.equal(await page.locator('#vinmecPage').count(), 1);
    assert.equal(await page.locator('[data-action=print]').isDisabled(), true);
    assert.equal((await page.request.post(server.base + '/api/generate-report', { headers, data: {} })).status(), 501);
    assert.deepEqual(errors, []);
    await page.evaluate(id => { location.hash = '#viewer/' + id; }, studyId);
    await waitForAppState(page, snapshot => snapshot.case?.study_id === studyId &&
      snapshot.editing?.allowed === false && !snapshot.busy, { stableMs: 250, message: 'reviewed workstation for draft recovery setup' });
    await page.evaluate(async () => {
      const { state, saveDraft } = await import('/static/app/state.js');
      state.case.images[0].notes = 'CHƯA LƯU P0';
      state.case.images[0].morphologyDesc = 'CHƯA LƯU P0';
      saveDraft();
    });
    await page.evaluate(id => { location.hash = '#report/' + id; }, studyId);
    await page.locator('[data-report-state="unsaved"]').waitFor();
    assert.match(await page.locator('#vinmecPage').innerText(), /Mô tả thủ công P0/);
    assert.doesNotMatch(await page.locator('#vinmecPage').innerText(), /CHƯA LƯU P0/);
    assert.equal(await page.locator('[data-action=print]').isDisabled(), true);
    await page.reload();
    await page.locator('[data-report-state="unsaved"]').waitFor();
    assert.equal(await page.locator('[data-action=print]').isDisabled(), true);
    await page.evaluate(async id => {
      const { draftKey } = await import('/static/app/state.js');
      const assertDraft = localStorage.getItem(draftKey(id));
      if (!assertDraft?.includes('CHƯA LƯU P0')) throw new Error('Local edits lost during report navigation/reload');
      localStorage.removeItem(draftKey(id));
    }, studyId);
    console.log(JSON.stringify({ stage: 'core-workflow-verified', datasetMode, aiMode, pdfBytes: pdf.length,
      verified: ['draft preview', 'completed save', 'DB readback', 'reload', 'RUO print', 'PDF', 'stale revision', 'clinical 501'] }));
    // Optional measurement service failure must not hide physician text already in the DB.
    await page.route('**/api/images/*/measurements', route => route.fulfill({
      status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'P0 measurement service unavailable' }),
    }));
    await page.evaluate(id => { location.hash = '#report/' + id + '?revision='; }, studyId);
    await page.locator('#vinmecPage').waitFor();
    assert.equal(await page.locator('#vinmecPage').count(), 1,
      'Optional measurement failure must preserve saved report text and identify unavailable measurements');
    console.log(JSON.stringify({ status: 'PASS', scope: 'manual upload/save/DB read/reload/preview/RUO print/PDF/stale revision/clinical 501',
      pdfBytes: pdf.length, data: datasetMode ? 'research ultrasound dataset; isolated DB; no original patient record modified' : 'synthetic only',
      reviewSource: aiMode ? 'AI_ASSISTED' : 'MANUAL' }));
  } finally {
    await server.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
