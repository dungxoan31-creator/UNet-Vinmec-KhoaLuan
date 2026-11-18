/* Full manual clinical journey while AI is gated: login -> patient -> case -> images -> manual mask
 * -> assessment -> save -> browser reload -> report from persisted records -> print.
 * Runs on a disposable server + SQLite database; asserts against API responses and DB rows. */
const assert = require('node:assert/strict');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const { ensureSyntheticFixtures } = require('./helpers/synthetic_fixtures.cjs');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { signInWithGoogle } = require('./helpers/google_auth_e2e.cjs');
const { waitForAppState } = require('./helpers/app_state_wait.cjs');

function queryDb(server, sql, params = []) {
  const root = path.resolve(__dirname, '..');
  const python = process.env.PYTHON || path.join(root, process.platform === 'win32'
    ? '.venv/Scripts/python.exe' : '.venv/bin/python');
  // Read-only URI: the check can never alter the database under test.
  const script = 'import json,sqlite3,sys; c=sqlite3.connect("file:"+sys.argv[1]+"?mode=ro", uri=True); '
    + 'c.row_factory=sqlite3.Row; print(json.dumps([dict(r) for r in c.execute(sys.argv[2], json.loads(sys.argv[3]))]))';
  return JSON.parse(execFileSync(python, ['-c', script, path.join(server.runtime, 'safety.sqlite3'), sql,
    JSON.stringify(params)], { encoding: 'utf8' }));
}

async function caseState(page) {
  return page.evaluate(async () => {
    const { state } = await import('/static/app/state.js');
    const count = mask => mask?.reduce((total, pixel) => total + Number(pixel !== 0), 0) ?? null;
    return {
      studyId: state.case?.study_id, dirty: state.dirty, revision: state.case?.review_revision,
      images: (state.case?.images || []).map(anh => ({ imageId: anh.image_id, side: anh.laterality,
        maskPixels: count(anh.mask), aiMaskPixels: count(anh.aiMask), manual: anh.manualReview === true,
        notes: anh.notes, orads: anh.orads, predictionId: anh.prediction?.prediction_id ?? null })),
    };
  });
}

async function main() {
  const fixtures = ensureSyntheticFixtures();
  const server = await startIsolatedBrowser();
  const pageErrors = [];
  const evidence = { steps: [] };
  try {
    const page = await server.browser.newPage({ viewport: { width: 1440, height: 1000 } });
    page.on('pageerror', error => pageErrors.push(error.message));
    await page.addInitScript(() => {
      window.__printCalls = 0;
      window.print = () => { window.__printCalls += 1; };
    });

    // 1. Login (Google SSO stub on the isolated origin).
    await signInWithGoogle(page, server.base, 'doctor');
    await page.locator('#dashData .metrics').waitFor();
    evidence.steps.push('login');

    // 2. Patient: create a directory record with report-backed demographics only.
    await page.evaluate(() => { location.hash = '#intake'; });
    await page.locator('[data-action=add-patient]').click();
    const form = page.locator('#modal form');
    await form.locator('[name=display_name]').fill('Nguyễn Thị Quy Trình');
    await form.locator('[name=birth_date]').fill('1990-02-03');
    const patientResponse = page.waitForResponse(r => r.request().method() === 'POST' &&
      new URL(r.url()).pathname === '/api/patient-directory');
    await form.locator('button[type=submit]').click();
    const patient = await (await patientResponse).json();
    assert.equal(patient.birth_date, '1990-02-03');
    assert.equal(patient.has_national_id, false);
    assert.equal(patient.phone, null);
    evidence.steps.push('patient-created');

    // 3. Case + images: upload both sides; inference is gated and must fail closed.
    await page.locator('[data-file=L]').waitFor();
    await page.locator('[name=study-date]').fill('2026-11-13T09:00');
    await page.locator('[data-file=L]').setInputFiles(fixtures.left);
    await page.locator('[data-file=R]').setInputFiles(fixtures.right);
    await page.waitForFunction(() => document.querySelector('#startSegmentationBtn')?.disabled === false, null,
      { timeout: 30000 });
    const createResponse = page.waitForResponse(r => r.request().method() === 'POST' &&
      new URL(r.url()).pathname === '/api/cases');
    const predictResponse = page.waitForResponse(r => r.request().method() === 'POST' &&
      new URL(r.url()).pathname.startsWith('/api/predict/'));
    await page.locator('#startSegmentationBtn').click();
    const created = await createResponse;
    assert.equal(created.status(), 200, await created.text());
    assert.equal(created.request().postDataJSON().patient_directory_id, patient.id,
      'The case must be linked to the directory patient chosen at intake.');
    const predict = await predictResponse;
    assert.equal(predict.status(), 503, 'AI must stay gated while the model lacks validation evidence.');
    assert.ok(predict.headers()['x-model-unavailability-reason']);
    evidence.aiGate = predict.headers()['x-model-unavailability-reason'];
    evidence.steps.push('case-created-ai-gated');

    // 4. Manual review: open the persisted case without AI and brush the right ovary.
    await waitForAppState(page, s => !s.busy, { message: 'inference failure settled' });
    await page.getByRole('button', { name: 'Chuyển sang chế độ vẽ tay' }).click();
    await page.waitForFunction(() => location.hash.startsWith('#viewer/'), null, { timeout: 30000 });
    await waitForAppState(page, s => !s.busy && s.case?.images?.length === 2 && s.route === 'viewer',
      { timeout: 30000, message: 'manual viewer loaded' });
    // The fallback hands over the intake object first; wait for the viewer's server re-fetch to render.
    await page.waitForFunction(() => {
      const selector = document.querySelector('#viewerImageSelect');
      return selector?.options.length === 2 && !selector.disabled &&
        document.querySelector('#sideLabel')?.textContent.startsWith('Buồng trứng');
    }, null, { timeout: 30000 });
    const opened = await caseState(page);
    assert.ok(opened.images.every(anh => anh.predictionId === null && anh.manual && anh.aiMaskPixels === 0),
      'Manual review must not show or fabricate an AI result: ' + JSON.stringify(opened));
    const studyId = opened.studyId;
    const right = opened.images.find(anh => anh.side === 'R');
    await page.locator('#viewerImageSelect').selectOption(right.imageId);
    await waitForAppState(page, s => !s.busy && s.case?.images?.every(anh => anh.seen),
      { timeout: 10000, message: 'both images opened' });
    await page.locator('[data-tool="fit"]').click();
    await page.locator('[data-tool="brush"]').click();
    const box = await page.locator('#viewport').boundingBox();
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.click(box.x + box.width / 2 + 6, box.y + box.height / 2 + 6);
    const brushed = (await caseState(page)).images.find(anh => anh.side === 'R');
    assert.ok(brushed.maskPixels > 0, 'Brushing must create a manual mask.');
    // With no AI result there is nothing to restore: the control and its shortcut must not imply one.
    assert.equal(await page.locator('[data-tool="reset"]').isDisabled(), true,
      '"Về mask AI" must be disabled when the image has no AI prediction.');
    await page.locator('#viewport').focus();
    await page.keyboard.press('r');
    await page.waitForTimeout(300);
    assert.doesNotMatch(await page.locator('#modal').innerText().catch(() => ''), /Khôi phục mask AI/,
      'The R shortcut must not offer to restore a non-existent AI mask.');
    assert.equal((await caseState(page)).images.find(anh => anh.side === 'R').maskPixels, brushed.maskPixels);
    evidence.steps.push('manual-mask-edited');

    // 5. Clinical assessment entered by the physician on the right side.
    await page.locator('#notes').fill('Nang đơn thùy, thành mỏng, dịch trong.');
    await page.locator('#oradsScore').selectOption('O-RADS 2');
    evidence.steps.push('assessment-entered');

    // 6. Save through the real batch endpoint.
    const saveResponse = page.waitForResponse(r => r.request().method() === 'POST' &&
      new URL(r.url()).pathname === '/api/reviews/batch', { timeout: 30000 });
    await page.locator('[data-action="save-review"]').click();
    const saved = await saveResponse;
    assert.equal(saved.status(), 200, await saved.text());
    const savedAck = await saved.json();
    await waitForAppState(page, s => !s.busy && s.dirty === false, { timeout: 15000, message: 'save settled' });
    evidence.steps.push('saved');

    // 7. DB rows: one review per image, attributed, manual, no prediction, mask persisted on R only.
    const rows = queryDb(server, `SELECT i.laterality, r.prediction_id, r.doctor_id, r.doctor_action,
      r.clinical_notes, r.verified_mask_rle, r.hitl_feedback FROM reviews r JOIN images i ON i.id = r.image_id
      WHERE i.study_id = ? ORDER BY i.laterality`, [studyId]);
    assert.equal(rows.length, 2, JSON.stringify(rows));
    for (const row of rows) {
      const feedback = JSON.parse(row.hitl_feedback);
      assert.equal(row.prediction_id, null);
      assert.equal(row.doctor_action, 'MODIFIED');
      assert.equal(row.doctor_id, 'doctor');
      assert.equal(feedback.result_source, 'MANUAL');
      assert.equal(feedback.review_status, 'COMPLETED');
    }
    const [rowL, rowR] = rows;
    assert.equal(rowR.clinical_notes, 'Nang đơn thùy, thành mỏng, dịch trong.');
    assert.equal(JSON.parse(rowR.hitl_feedback).orads, 'O-RADS 2');
    assert.ok(JSON.parse(rowR.verified_mask_rle).counts.length > 1, 'Right mask must be stored.');
    assert.equal(JSON.parse(rowL.verified_mask_rle).counts.length, 1, 'Untouched left side is an explicit empty mask.');
    const [studyRow] = queryDb(server, 'SELECT status, review_revision, patient_directory_id FROM studies WHERE id = ?', [studyId]);
    assert.deepEqual(studyRow, { status: 'REVIEWED', review_revision: savedAck.review_revision,
      patient_directory_id: patient.id });
    evidence.db = { reviews: rows.length, study: studyRow };

    // 8. Full browser reload: the viewer must rehydrate from the server, not a stale draft.
    await page.reload();
    await waitForAppState(page, s => !s.busy && s.route === 'viewer' && s.case?.images?.length === 2,
      { timeout: 30000, message: 'viewer reloaded' });
    const reloaded = await caseState(page);
    const reloadedR = reloaded.images.find(anh => anh.side === 'R');
    assert.equal(reloaded.dirty, false);
    assert.equal(reloaded.revision, savedAck.review_revision);
    assert.equal(reloadedR.maskPixels, brushed.maskPixels, 'Reloaded mask must equal the saved mask.');
    assert.equal(reloadedR.notes, 'Nang đơn thùy, thành mỏng, dịch trong.');
    assert.equal(reloadedR.orads, 'O-RADS 2');
    assert.ok(reloaded.images.every(anh => anh.manual && anh.predictionId === null));
    evidence.steps.push('reloaded');

    // 9. Report: poison in-memory state; the report must render the server record instead.
    await page.evaluate(async () => {
      const { state } = await import('/static/app/state.js');
      for (const anh of state.case.images) anh.notes = 'STALE-IN-MEMORY-NOTE';
    });
    const reportRead = page.waitForResponse(r => r.request().method() === 'GET' &&
      new URL(r.url()).pathname === `/api/cases/${studyId}`);
    await page.evaluate(([id, revision]) => { location.hash = `#report/${id}?revision=${revision}`; },
      [studyId, savedAck.review_revision]);
    assert.equal((await reportRead).status(), 200, 'The report must re-read the persisted case.');
    const banner = page.locator('#reportData [data-report-state]');
    await banner.waitFor();
    assert.equal(await banner.getAttribute('data-report-state'), 'ready', await banner.innerText());
    const reportText = await page.locator('#reportData').innerText();
    assert.doesNotMatch(reportText, /STALE-IN-MEMORY-NOTE/);
    assert.match(reportText, /Nguyễn Thị Quy Trình/);
    assert.match(reportText, /03\/02\/1990/);
    assert.match(await page.locator('#vm_patientGender').innerText(), /Nữ/);
    assert.match(reportText, /O-RADS 2/);
    assert.match(reportText, /rà soát thủ công · không phải kết quả AI/);
    evidence.steps.push('report-from-server');

    // 10. Print uses the verified snapshot exactly once.
    const printButton = page.locator('[data-action="print"]');
    assert.equal(await printButton.isDisabled(), false);
    await printButton.click();
    await page.waitForFunction(() => window.__printCalls === 1, null, { timeout: 15000 });
    const printed = await page.locator('#printRoot').innerText();
    assert.match(printed, /Nguyễn Thị Quy Trình/);
    assert.doesNotMatch(printed, /STALE-IN-MEMORY-NOTE/);
    evidence.steps.push('printed');

    // 11. Re-editing a REVIEWED case must flag it for reconfirmation without a runtime error.
    await page.evaluate(id => { location.hash = `#viewer/${id}`; }, studyId);
    await waitForAppState(page, s => !s.busy && s.route === 'viewer' && s.case?.status === 'REVIEWED',
      { timeout: 30000, message: 'reviewed case reopened' });
    await page.waitForFunction(() => !document.querySelector('[data-tool="brush"]')?.disabled, null, { timeout: 15000 });
    await page.locator('[data-tool="brush"]').click();
    const reopenBox = await page.locator('#viewport').boundingBox();
    await page.mouse.click(reopenBox.x + reopenBox.width / 2 + 12, reopenBox.y + reopenBox.height / 2 + 12);
    await page.waitForFunction(() => document.querySelector('.viewer-id .badge')?.textContent.includes('Cần xác nhận lại'),
      null, { timeout: 5000 });
    assert.deepEqual(pageErrors, [], 'Editing a reviewed case must not throw.');
    evidence.steps.push('reviewed-case-reedit-flags-reconfirmation');

    // 12. Offline save queues; reconnect auto-resends, and the status must not keep saying it failed.
    const context = page.context();
    for (const anh of (await caseState(page)).images) {
      await page.locator('#viewerImageSelect').selectOption(anh.imageId);
    }
    await waitForAppState(page, s => !s.busy && s.case?.images?.every(anh => anh.seen),
      { timeout: 10000, message: 'both images viewed before saving' });
    await context.setOffline(true);
    await page.locator('[data-action="save-review"]').click();
    await waitForAppState(page, s => !s.busy, { message: 'offline save settled' });
    const resend = page.waitForResponse(r => r.request().method() === 'POST' &&
      new URL(r.url()).pathname === '/api/reviews/batch', { timeout: 30000 });
    await context.setOffline(false);
    await page.evaluate(() => window.dispatchEvent(new Event('online')));
    assert.equal((await resend).status(), 200);
    await waitForAppState(page, s => !s.busy && s.dirty === false, { timeout: 15000, message: 'resend settled' });
    await page.waitForFunction(() => document.querySelector('#assessmentSaveStatus')?.textContent !== 'Lưu không thành công',
      null, { timeout: 5000 }).catch(() => {});
    assert.notEqual(await page.locator('#assessmentSaveStatus').innerText(), 'Lưu không thành công',
      'After a successful automatic resend the status must not report a failure.');
    evidence.steps.push('offline-save-resent-status-cleared');

    assert.deepEqual(pageErrors, [], 'The manual journey must not raise browser exceptions.');
    console.log(JSON.stringify({ status: 'PASS', flow: 'manual clinical workflow with AI gated', ...evidence }));
  } finally {
    await server.close();
  }
}

main().catch(error => { console.error(error.stack || error); process.exitCode = 1; });
