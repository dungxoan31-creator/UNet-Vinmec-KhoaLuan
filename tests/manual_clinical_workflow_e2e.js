/* Full manual clinical journey while AI is gated: patient -> case -> images -> manual mask
 * -> assessment -> save -> browser reload -> report from persisted records -> print.
 * Runs on a disposable server + SQLite database; asserts against API responses and DB rows. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const { randomUUID } = require('node:crypto');
const os = require('node:os');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const { ensureSyntheticFixtures } = require('./helpers/synthetic_fixtures.cjs');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { seedBusinessSession } = require('./helpers/business_session.cjs');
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
  process.env.MODEL_SELECTION_MANIFEST = path.join(os.tmpdir(), `ova-absent-selection-${randomUUID()}.json`);
  const server = await startIsolatedBrowser();
  const pageErrors = [];
  const evidence = { steps: [] };
  const evidenceDir = process.env.MANUAL_WORKFLOW_EVIDENCE_DIR;
  const network = [];
  let page;
  let failed = false;
  try {
    const schemaSql = "SELECT type, name, tbl_name, sql FROM sqlite_schema ORDER BY type, name";
    const schemaBefore = queryDb(server, schemaSql);
    const sizeSql = "SELECT page_size * page_count AS bytes FROM pragma_page_size(), pragma_page_count()";
    const sizeBefore = queryDb(server, sizeSql);
    const rowCountSql = `SELECT (SELECT COUNT(*) FROM benh_nhan) AS patients,
      (SELECT COUNT(*) FROM ca_kham) AS cases, (SELECT COUNT(*) FROM hinh_anh) AS images,
      (SELECT COUNT(*) FROM danh_gia) AS reviews`;
    const [rowsBefore] = queryDb(server, rowCountSql);
    page = await server.browser.newPage({ viewport: { width: 1440, height: 1000 } });
    if (evidenceDir) {
      fs.mkdirSync(evidenceDir, { recursive: true });
      await page.context().tracing.start({ screenshots: true, snapshots: true });
      page.on('response', response => {
        const url = new URL(response.url());
        if (url.origin === server.base && url.pathname.startsWith('/api/') && !url.pathname.startsWith('/api/auth/')) {
          network.push({ path: url.pathname, method: response.request().method(), status: response.status() });
        }
      });
    }
    page.on('pageerror', error => pageErrors.push(error.message));
    await page.addInitScript(() => {
      window.__printCalls = 0;
      window.print = () => { window.__printCalls += 1; };
    });

    // 1. Allow a business-only run while preserving the existing release entry point.
    if (process.env.E2E_BUSINESS_SESSION === '1') {
      await seedBusinessSession(page.context(), server, 'doctor');
      await page.goto(server.base + '/#dashboard');
    } else {
      await signInWithGoogle(page, server.base, 'doctor');
      evidence.steps.push('login');
    }
    await page.locator('#dashData .metrics').waitFor();

    // 2. Patient: create a directory record with synthetic demographics.
    await page.locator('#page [data-action="start-exam"]').click();
    assert.equal(await page.locator('#dashData .metrics').isVisible(), true);
    await page.locator('#modal [data-action=add-patient]').click();
    await page.locator('#modal [name="display_name"]').waitFor();
    const form = page.locator('#modal form');
    await form.locator('[name=display_name]').fill('Nguyễn Thị Quy Trình');
    await form.locator('[name=birth_date]').fill('1990-02-03');
    await form.locator('[name=national_id]').fill('001234567890');
    await form.locator('[name=phone]').fill('0912345678');
    const patientResponse = page.waitForResponse(r => r.request().method() === 'POST' &&
      new URL(r.url()).pathname === '/api/patient-directory');
    await form.locator('button[type=submit]').click();
    const patientCreated = await patientResponse;
    assert.equal(patientCreated.status(), 201, await patientCreated.text());
    const patient = await patientCreated.json();
    assert.equal(patient.exam_status, 'WAITING');
    assert.equal(patient.birth_date, '1990-02-03');
    assert.equal(patient.has_national_id, true);
    assert.equal(Object.hasOwn(patient, 'national_id'), false);
    assert.equal(patient.phone, '0912345678');
    evidence.steps.push('patient-created');

    // 3. Case + images: upload both sides; inference is gated and must fail closed.
    await page.waitForFunction(() => location.hash.startsWith('#viewer/'));
    assert.equal(await page.locator('[data-action=start-reserved-exam]').isVisible().catch(() => false), false);
    const serverExamStatus = () => page.evaluate(async () => (await (await fetch('/api/cases/' + location.hash.split('/')[1],
      { credentials: 'include' })).json()).exam_status);
    // S1: opening the workspace preserves status; only persisted images start the examination.
    assert.equal(await serverExamStatus(), 'WAITING', 'Opening a case without images must keep it WAITING.');
    await page.reload();
    assert.equal(await serverExamStatus(), 'WAITING', 'Resuming the workspace must not change exam status.');
    await page.locator('[data-file=L]').waitFor();
    await page.locator('[name=study-date]').fill('2026-11-13T09:00');
    // Selecting files alone never confirms their laterality.
    const createResponse = page.waitForResponse(r => r.request().method() === 'POST' &&
      new URL(r.url()).pathname === '/api/intake/cases');
    const predictResponse = page.waitForResponse(r => r.request().method() === 'POST' &&
      new URL(r.url()).pathname.startsWith('/api/predict/'));
    await page.locator('[data-file=L]').setInputFiles(fixtures.left);
    await page.locator('[data-file=R]').setInputFiles(fixtures.right);
    await page.locator('#startSegmentationBtn:enabled').waitFor();
    assert.deepEqual(await page.locator('[data-confirm-file]').evaluateAll(inputs => inputs.map(input => input.checked)), [false, false]);
    assert.equal(await serverExamStatus(), 'WAITING');
    await page.reload();
    await page.locator('[data-file=L]').waitFor({ state: 'attached' });
    assert.equal(await page.locator('[data-confirm-file]').count(), 0);
    assert.equal(await serverExamStatus(), 'WAITING');
    await page.locator('[data-file=L]').setInputFiles(fixtures.left);
    await page.locator('[data-file=R]').setInputFiles(fixtures.right);
    await page.locator('#startSegmentationBtn:enabled').waitFor();
    assert.deepEqual(await page.locator('[data-confirm-file]').evaluateAll(inputs => inputs.map(input => input.checked)), [false, false]);
    if (evidenceDir) await page.screenshot({ path: path.join(evidenceDir, 'intake-before-confirmation.png'), fullPage: true });
    await page.locator('#startSegmentationBtn').click();
    const created = await createResponse;
    assert.equal(created.status(), 200, await created.text());
    const encounter = await created.json();
    assert.equal(encounter.study_id, patient.study_id);
    assert.equal(encounter.visit_no, patient.visit_no);
    assert.equal(encounter.patient_directory_id, patient.id,
      'The case must be linked to the directory patient chosen at intake.');
    assert.equal(encounter.images.length, 2, 'Both intake images must be committed with the case.');
    assert.equal(encounter.exam_status, 'IN_PROGRESS', 'Persisting the first images starts the examination.');
    assert.equal(await serverExamStatus(), 'IN_PROGRESS');
    const predict = await predictResponse;
    assert.equal(predict.status(), 503, 'AI must stay gated while the model lacks validation evidence.');
    assert.ok(predict.headers()['x-model-unavailability-reason']);
    evidence.aiGate = predict.headers()['x-model-unavailability-reason'];
    evidence.steps.push('case-created-ai-gated');

    // 4. Manual review: open the persisted case without AI and brush the right ovary.
    await waitForAppState(page, s => !s.busy, { message: 'inference failure settled' });
    await page.locator('[data-action=manual-fallback]').click();
    let silentInference = 0;
    page.on('request', request => { if (new URL(request.url()).pathname.startsWith('/api/predict/')) silentInference++; });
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
    assert.equal(await page.locator('#caseReadOnlyNotice').isVisible(), false, 'Editable viewer must not claim read-only');
    assert.ok(opened.images.every(anh => anh.predictionId === null && anh.manual && anh.aiMaskPixels === 0),
      'Manual review must not show or fabricate an AI result: ' + JSON.stringify(opened));
    const studyId = opened.studyId;
    if (process.argv.includes('--review-gateway-error')) {
      const receipts = [];
      await page.route('**/api/reviews/batch', async route => {
        const response = await route.fetch({ maxRetries: 0 });
        const payload = route.request().postDataJSON();
        receipts.push({ status: response.status(), body: await response.json(), requestId: payload.request_id,
          submittedDoctor: payload.reviews[0].doctor_id });
        await route.fulfill({ status: 502, body: 'Synthetic gateway response loss' });
      });
      await page.locator('#notes').fill('Synthetic review recovery.');
      await page.locator('[data-action="save-draft"]').click();
      await waitForAppState(page, s => !s.busy && !s.dirty && !s.pendingReview &&
          s.case.review_revision === opened.revision + 1, { message: 'draft confirmed after gateway error' }).catch(async error => {
        const remote = await (await page.request.get(server.base + '/api/cases/' + studyId)).json();
        throw new Error(JSON.stringify({ posted: receipts.map(({ status, body, requestId, submittedDoctor }) => ({
          status, detail: body.detail, revision: body.review_revision, requestId, submittedDoctor })),
          remoteRevision: remote.review_revision, request: remote.latest_review_request_id,
          reviews: remote.images.map(row => row.review?.doctor_id),
          ui: await page.locator('#toasts').innerText() }), { cause: error });
      });
      assert.deepEqual(receipts.map(item => item.status), [200]);
      const fresh = await (await page.request.get(server.base + '/api/cases/' + studyId)).json();
      assert.equal(fresh.review_revision, receipts[0].body.review_revision);
      assert.ok(fresh.images.some(image => image.review?.clinical_notes === 'Synthetic review recovery.'));
      assert.deepEqual(pageErrors, []);
      console.log('PASS: committed review returned 502 to browser, reconciled without a second write');
      return;
    }
    if (process.argv.includes('--lost-write-response')) {
      const selected = await page.locator('#viewerImageSelect').inputValue();
      const caseUrl = server.base + '/api/cases/' + encodeURIComponent(studyId);
      const before = await (await page.request.get(caseUrl)).json();
      let committed;
      const writes = [];
      await page.route(url => url.pathname.endsWith('/calibrate'), async route => {
        const saved = await route.fetch({ maxRetries: 0 });
        writes.push(saved.status());
        committed = await saved.json();
        await route.abort('connectionreset');
      });
      await page.locator('[data-tool="fit"]').click();
      await page.locator('[data-action="calibrate"]').click();
      const box = await page.locator('#viewport').boundingBox();
      const x = box.x + box.width / 2, y = box.y + box.height / 2;
      await page.mouse.click(x, y);
      await page.mouse.click(x + 50, y);
      await page.locator('#modal input[name=mm]').fill('10');
      await page.locator('#modal button[type=submit]').click();
      await waitForAppState(page, s => !s.busy && s.case?.review_revision === before.review_revision + 1,
        { message: 'browser reconciled the committed calibration' });
      assert.deepEqual(writes, [200]);
      const persisted = await (await page.request.get(caseUrl)).json();
      const image = persisted.images.find(row => row.image_id === committed.image_id);
      assert.equal(committed.image_id, selected);
      assert.equal(persisted.review_revision, before.review_revision + 1);
      const ui = await page.evaluate(async id => {
        const { state } = await import('/static/app/state.js');
        const row = state.case.images.find(item => item.image_id === id);
        return [row.pixel_spacing_mm, row.calibration_source, state.editing.allowed];
      }, image.image_id);
      assert.deepEqual(ui, [image.pixel_spacing_mm, 'manual_caliper', true]);
      assert.equal(image.pixel_spacing_mm, committed.pixel_spacing_mm);
      assert.deepEqual(pageErrors, []);
      console.log('PASS: real calibration commit, lost browser response, matching UI scale and revision');
      return;
    }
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

    // Ctrl+S only saves and never opens the finish modal
    await page.locator('#viewport').focus();
    await page.keyboard.press('Control+s');
    assert.equal(await page.locator('dialog[open]').isVisible().catch(() => false), false, 'Ctrl+S must not open modal');

    // 6. Queue the first save offline, then reconnect to the real batch endpoint.
    const context = page.context();
    const revisionBeforeSave = (await caseState(page)).revision;
    await context.setOffline(true);
    await page.locator('[data-action="save-draft"]').click();
    await page.getByText('Bản nháp chờ đồng bộ', { exact: true }).first().waitFor();
    await waitForAppState(page, s => !s.busy && s.dirty && s.pendingReview && !s.dom.navigator_online,
      { message: 'offline review queued for synchronization' });
    assert.equal(queryDb(server, 'SELECT phien_ban_danh_gia FROM ca_kham WHERE ca_kham_id = ?', [studyId])[0].phien_ban_danh_gia,
      revisionBeforeSave);
    // Let the real server commit the reconnect write and discard its response to Chromium.
    let resolveCommit, rejectCommit;
    const committed = new Promise((resolve, reject) => { resolveCommit = resolve; rejectCommit = reject; });
    await page.route('**/api/reviews/batch', async route => {
      try {
        const payload = route.request().postDataJSON();
        const saved = await route.fetch({ maxRetries: 0 });
        assert.equal(saved.status(), 200, await saved.text());
        const ack = await saved.json();
        await context.setOffline(true);
        await route.abort('internetdisconnected');
        resolveCommit({ payload, ack });
      } catch (error) {
        rejectCommit(error);
        await route.abort().catch(() => {});
      }
    }, { times: 1 });
    const scheduled = page.waitForRequest('**/api/reviews/batch', { timeout: 15000 });
    const [{ payload, ack: savedAck }] = await Promise.all([committed, scheduled, context.setOffline(false)]);
    assert.equal(payload.review_status, 'DRAFT');
    assert.equal(payload.complete_exam ?? false, false);
    assert.equal(savedAck.review_revision, revisionBeforeSave + 1);

    await waitForAppState(page, s => !s.busy && s.pendingReview && !s.dom.navigator_online,
      { message: 'the committed draft response did not reach the offline browser' });
    const savedBatches = () => queryDb(server, 'SELECT ma_yeu_cau FROM dot_danh_gia WHERE ca_kham_id = ?', [studyId]);
    assert.deepEqual(savedBatches(), [{ ma_yeu_cau: payload.request_id }]);
    const savedReviews = () => queryDb(server, `SELECT a.ben_ton_thuong AS side, count(*) AS reviews
      FROM danh_gia r JOIN hinh_anh a ON a.hinh_anh_id = r.hinh_anh_id
      WHERE a.ca_kham_id = ? GROUP BY a.ben_ton_thuong ORDER BY a.ben_ton_thuong`, [studyId]);
    assert.deepEqual(savedReviews(), [{ side: 'L', reviews: 1 }, { side: 'R', reviews: 1 }]);
    const savedAudit = () => queryDb(server, `SELECT count(*) AS events FROM nhat_ky_kiem_toan
      WHERE json_extract(chi_tiet_json, '$.batch_request_id') = ?
        AND json_extract(chi_tiet_json, '$.new_revision') = ?`, [payload.request_id, savedAck.review_revision]);
    assert.deepEqual(savedAudit(), [{ events: 2 }]);

    // Suppress reconnect in the old document so the new page must reconcile the saved request.
    await page.evaluate(() => {
      window.addEventListener('online', event => { event.stopImmediatePropagation(); }, { capture: true, once: true });
    });
    await context.setOffline(false);
    page.once('dialog', dialog => dialog.accept());
    await page.reload();
    await waitForAppState(page, s => s.editing?.allowed && !s.dirty && !s.draftConflict &&
      !s.pendingReview && s.case?.review_revision === savedAck.review_revision,
      { timeout: 15000, message: 'committed draft acknowledged in a clean, editable viewer' });
    assert.deepEqual(savedBatches(), [{ ma_yeu_cau: payload.request_id }]);
    assert.deepEqual(savedReviews(), [{ side: 'L', reviews: 1 }, { side: 'R', reviews: 1 }]);
    assert.deepEqual(savedAudit(), [{ events: 2 }]);
    const partial = await (await page.request.get(`${server.base}/api/cases/${studyId}`)).json();
    assert.equal(partial.images.find(image => image.laterality === 'R').review.clinical_notes, 'Nang đơn thùy, thành mỏng, dịch trong.');
    assert.equal(partial.images.find(image => image.laterality === 'L').review.clinical_notes, '');
    await waitForAppState(page, s => !s.busy && s.dirty === false, { timeout: 15000, message: 'save settled' });
    assert.notEqual(await page.locator('#assessmentSaveStatus').innerText(), 'Lưu không thành công');
    evidence.steps.push('offline-save-resent-status-cleared', 'saved');

    // Finish: one /api/reviews/batch transaction saves and completes; exam-status is only a fallback.
    await page.locator('[data-action=side-L]').click();
    await page.waitForFunction(() => document.querySelector('#sideLabel')?.textContent.includes('trái'));
    await page.locator('#notes').fill('Đã đối chiếu ảnh tổng hợp bên trái.');
    await page.locator('[data-action=side-R]').click();
    await page.waitForFunction(() => document.querySelector('#sideLabel')?.textContent.includes('phải'));
    let examStatusCalls = 0;
    page.on('request', r => { if (new URL(r.url()).pathname.endsWith('/exam-status')) examStatusCalls += 1; });
    const completeResponse = page.waitForResponse(r => r.request().method() === 'POST' &&
      new URL(r.url()).pathname === '/api/reviews/batch');
    await page.locator('[data-action="save-review"]').click();
    await page.locator('#modal button[type=submit]').click();
    const completed = await completeResponse;
    assert.equal(completed.status(), 200, await completed.text());
    const completion = await completed.json();
    assert.equal(completion.exam_status, 'COMPLETED');
    assert.ok(completion.review_revision > savedAck.review_revision);
    assert.equal(examStatusCalls, 0, 'Completion must not need the fallback exam-status call');
    await waitForAppState(page, s => s.case?.exam_status === 'COMPLETED' && !s.editing?.allowed,
      { timeout: 15000, message: 'completed case is read-only' });
    evidence.steps.push('exam-completed');

    // 7. DB rows: one review per image, attributed, manual, no prediction, mask persisted on R only.
    const caseDetails = await (await page.request.get(`${server.base}/api/cases/${studyId}`)).json();
    assert.equal(caseDetails.exam_status, 'COMPLETED');
    const timelineActions = (caseDetails.timeline || []).map(t => t.action);
    assert.ok(timelineActions.includes('REVIEW_SAVED') && timelineActions.includes('EXAM_COMPLETED'),
      'Timeline must include REVIEW_SAVED and EXAM_COMPLETED: ' + JSON.stringify(timelineActions));

    const rows = queryDb(server, `SELECT i.ben_ton_thuong AS laterality, r.ket_qua_ai_id AS prediction_id,
      r.bac_si_id AS doctor_user_id, r.hanh_dong_bac_si AS doctor_action,
      r.ghi_chu_lam_sang AS clinical_notes, r.mat_na_rle_xac_nhan AS verified_mask_rle,
      r.phan_hoi_hitl_json AS hitl_feedback
      FROM danh_gia r JOIN hinh_anh i ON i.hinh_anh_id = r.hinh_anh_id
      WHERE i.ca_kham_id = ? AND r.danh_gia_id IN (
        SELECT r2.danh_gia_id FROM danh_gia r2
        WHERE r2.hinh_anh_id = i.hinh_anh_id ORDER BY r2.tao_luc DESC, r2.danh_gia_id DESC LIMIT 1
      ) ORDER BY i.ben_ton_thuong`, [studyId]);
    assert.equal(rows.length, 2, JSON.stringify(rows));
    for (const row of rows) {
      const feedback = JSON.parse(row.hitl_feedback);
      assert.equal(row.prediction_id, null);
      assert.equal(row.doctor_action, 'MODIFIED');
      assert.equal(row.doctor_user_id, caseDetails.assignee_id);
      assert.equal(feedback.result_source, 'MANUAL');
      assert.equal(feedback.review_status, 'COMPLETED');
    }
    const [rowL, rowR] = rows;
    assert.equal(rowR.clinical_notes, 'Nang đơn thùy, thành mỏng, dịch trong.');
    assert.equal(JSON.parse(rowR.hitl_feedback).orads, 'O-RADS 2');
    assert.ok(JSON.parse(rowR.verified_mask_rle).counts.length > 1, 'Right mask must be stored.');
    assert.equal(JSON.parse(rowL.verified_mask_rle).counts.length, 1, 'Untouched left side is an explicit empty mask.');
    const [studyRow] = queryDb(server, `SELECT trang_thai_kham AS status, trang_thai_bao_cao AS report_status,
      phien_ban_danh_gia AS review_revision, benh_nhan_id AS patient_id FROM ca_kham WHERE ca_kham_id = ?`, [studyId]);
    assert.deepEqual(studyRow, { status: 'COMPLETED', report_status: 'REVIEWED', review_revision: completion.review_revision,
      patient_id: patient.id });
    evidence.db = { reviews: rows.length, study: studyRow };

    // 8. Full browser reload: the viewer must rehydrate from the server, not a stale draft.
    await page.reload();
    await waitForAppState(page, s => !s.busy && s.route === 'viewer' && s.case?.images?.length === 2,
      { timeout: 30000, message: 'viewer reloaded' });
    const reloaded = await caseState(page);
    const reloadedR = reloaded.images.find(anh => anh.side === 'R');
    assert.equal(reloaded.dirty, false);
    assert.equal(reloaded.revision, completion.review_revision);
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
      [studyId, completion.review_revision]);
    assert.equal((await reportRead).status(), 200, 'The report must re-read the persisted case.');
    await page.locator('#reportData #vinmecPage').waitFor();
    const reportText = await page.locator('#reportData').innerText();
    assert.doesNotMatch(reportText, /STALE-IN-MEMORY-NOTE/);
    assert.match(reportText, /Nguyễn Thị Quy Trình/);
    assert.match(reportText, /03\/02\/1990/);
    assert.match(await page.locator('#vm_patientGender').innerText(), /Nữ/);
    assert.match(reportText, /O-RADS 2/);
    assert.equal(await page.locator('#vinmecPage [data-card-kind=raw]').count(), 2);
    assert.equal(await page.locator('#vinmecPage .vinmec-report-disclosure').count(), 0);
    await page.locator('[data-report-overlay]').check();
    assert.equal(await page.locator('#vinmecPage [data-card-kind=verified][data-card-side=right]').count(), 1);
    assert.doesNotMatch(reportText, /Lớp phủ đã rà soát|Mask AI/);
    evidence.steps.push('report-from-server');

    // 10. Print uses the verified snapshot exactly once.
    const printButton = page.locator('[data-action="print"]');
    assert.equal(await printButton.isDisabled(), false);
    await printButton.click();
    await page.waitForFunction(() => window.__printCalls === 1, null, { timeout: 15000 });
    const printed = await page.locator('#printRoot').innerText();
    assert.match(printed, /Nguyễn Thị Quy Trình/);
    assert.equal(await page.locator('#printRoot [data-card-kind=raw]').count(), 1);
    assert.equal(await page.locator('#printRoot [data-card-kind=verified][data-card-side=right]').count(), 1);
    assert.match(printed, /CHỈ DÙNG CHO NGHIÊN CỨU.*KHÔNG PHÁT HÀNH LÂM SÀNG/i);
    assert.equal(await page.locator('#printRoot .vinmec-report-disclosure').count(), 0);
    assert.doesNotMatch(printed, /STALE-IN-MEMORY-NOTE|Lớp phủ đã rà soát|Mask AI/);
    assert.equal(silentInference, 0, 'Opening, changing side and reloading must not retry AI after choosing manual review.');
    if (evidenceDir) {
      await page.screenshot({ path: path.join(evidenceDir, 'reviewed-overlay.png'), fullPage: true });
      await page.emulateMedia({ media: 'print' });
      assert.equal(await page.locator('#app').isVisible(), false);
      await page.pdf({ path: path.join(evidenceDir, 'research-report.pdf'), format: 'A4', printBackground: true });
      await page.emulateMedia({ media: 'screen' });
    }
    evidence.steps.push('printed');

    // 11. Reopening a completed review keeps the saved state read-only.
    await page.evaluate(id => { location.hash = `#viewer/${id}`; }, studyId);
    await waitForAppState(page, s => !s.busy && s.route === 'viewer' && s.case?.exam_status === 'COMPLETED' && s.case?.report_status === 'REVIEWED',
      { timeout: 30000, message: 'reviewed case reopened' });
    assert.equal(await page.locator('[data-tool="brush"]').isDisabled(), true);
    assert.equal(await page.locator('[data-action="save-review"]').isDisabled(), true);
    assert.equal(await page.locator('#caseReadOnlyNotice').isVisible(), true);
    assert.equal((await caseState(page)).revision, completion.review_revision);
    evidence.steps.push('reviewed-case-read-only');

    const signoffPath = `${server.base}/api/cases/${studyId}`;
    const unsignedPdf = await page.request.get(signoffPath + '/report-preview');
    assert.equal(unsignedPdf.status(), 200);
    assert.match(unsignedPdf.headers()['content-disposition'], /draft_report_/);
    const csrf = (await page.context().cookies()).find(cookie => cookie.name === 'ova_csrf_token');
    assert.ok(csrf);
    const signoff = await page.request.post(signoffPath + '/sign-off', {
      headers: { 'X-CSRF-Token': csrf.value, Origin: server.base },
      data: {
        conclusion: 'Kết luận rà soát tổng hợp.',
        final_status: 'APPROVED',
        expected_revision: completion.review_revision,
      },
    });
    assert.equal(signoff.status(), 200, await signoff.text());
    const signature = await signoff.json();
    const signedPdf = await page.request.get(signoffPath + '/report-preview');
    assert.equal(signedPdf.status(), 200, await signedPdf.text());
    assert.match(signedPdf.headers()['content-type'], /^application\/pdf/);
    if (evidenceDir) fs.writeFileSync(path.join(evidenceDir, 'server-research-report.pdf'), await signedPdf.body());
    const signedCase = await (await page.request.get(signoffPath)).json();
    assert.equal(signedCase.exam_status, 'COMPLETED');
    assert.equal(signedCase.report_status, 'APPROVED');
    assert.equal(signedCase.review_revision, signature.review_revision);
    evidence.steps.push('signed-pdf-at-persisted-revision');

    await page.evaluate(() => { location.hash = '#intake'; });
    await page.locator('[data-action=start-exam]').click();
    await page.locator('#modal [data-action=existing-patient]').click();
    await page.locator('#modal [name=intake_search]').fill('Nguyễn Thị Quy Trình');
    await page.locator('#modal [data-select-patient]').click();
    const nextCaseResponse = page.waitForResponse(r => r.request().method() === 'POST' &&
      new URL(r.url()).pathname === '/api/cases');
    const nextStarted = page.waitForResponse(r => r.request().method() === 'POST' &&
      new URL(r.url()).pathname.endsWith('/exam-status'));
    await page.locator('#modal [data-action=create-exam]').click();
    const nextCaseCreated = await nextCaseResponse;
    assert.equal(nextCaseCreated.status(), 200, await nextCaseCreated.text());
    const nextCase = await nextCaseCreated.json();
    assert.equal(nextCase.patient_directory_id, patient.id);
    assert.notEqual(nextCase.study_id, studyId);
    assert.equal((await (await nextStarted).json()).exam_status, 'WAITING', 'Opening a new case keeps it WAITING (S1).');
    await page.waitForFunction(() => location.hash.startsWith('#viewer/'));
    await page.reload();
    await page.locator('[data-file=L]').waitFor();
    assert.equal(await serverExamStatus(), 'WAITING');
    await page.locator('[data-file=L]').setInputFiles(fixtures.left);
    await page.locator('[data-unavailable=R]').check();
    await page.locator('[data-unavailable-status=R]').selectOption('NOT_VISUALIZED');
    const nextIntake = page.waitForResponse(r => r.request().method() === 'POST' &&
      new URL(r.url()).pathname === '/api/intake/cases');
    const nextPredict = page.waitForResponse(r => r.request().method() === 'POST' &&
      new URL(r.url()).pathname.startsWith('/api/predict/'));
    await page.locator('#startSegmentationBtn').click({ timeout: 30000 });
    const nextIntakeSaved = await nextIntake;
    assert.equal(nextIntakeSaved.status(), 200, await nextIntakeSaved.text());
    const nextEncounter = await nextIntakeSaved.json();
    assert.equal(nextEncounter.study_id, nextCase.study_id, 'Images must be stored in the case that was opened.');
    assert.equal(nextEncounter.exam_status, 'IN_PROGRESS', 'First persisted image starts the exam.');
    assert.equal((await nextPredict).status(), 503, 'AI must stay gated for the returning patient too.');
    // As for the first case: the fallback is only actionable once the inference failure has settled.
    await waitForAppState(page, s => !s.busy, { message: 'returning inference failure settled' });
    await page.locator('[data-action=manual-fallback]').click();
    await waitForAppState(page, s => s.route === 'viewer' && s.case?.study_id === nextCase.study_id &&
      s.case?.images?.length === 1 && s.editing?.allowed, { message: 'returning patient manual exam' });
    await page.locator('#notes').fill('Đã đối chiếu ảnh tổng hợp.');
    const nextReview = page.waitForResponse(r => r.request().method() === 'POST' &&
      new URL(r.url()).pathname === '/api/reviews/batch');
    await page.locator('[data-action=save-review]').click();
    await page.locator('#modal button[type=submit]').click();
    const nextSaved = await nextReview;
    assert.equal(nextSaved.status(), 200, await nextSaved.text());
    // Same contract as the first case: the review batch saves and completes in one transaction.
    assert.equal((await nextSaved.json()).exam_status, 'COMPLETED');
    await waitForAppState(page, s => !s.busy && s.case?.exam_status === 'COMPLETED' && !s.editing?.allowed,
      { message: 'returning exam review completed' });
    await page.evaluate(id => { location.hash = '#intake/' + encodeURIComponent(id); }, patient.id);
    await page.waitForFunction(() => location.hash === '#intake');
    await page.locator('.intake-patient-list').waitFor();
    assert.equal(await page.locator('#patientData, [data-comparison]').count(), 0);
    evidence.steps.push('returning-patient-one-image-exam-and-retired-history-redirect');

    assert.deepEqual(pageErrors, [], 'The manual journey must not raise browser exceptions.');
    assert.deepEqual(queryDb(server, 'PRAGMA integrity_check'), [{ integrity_check: 'ok' }]);
    assert.deepEqual(queryDb(server, 'PRAGMA foreign_key_check'), []);
    assert.deepEqual(queryDb(server, schemaSql), schemaBefore);
    const schemaByType = {};
    for (const row of schemaBefore) schemaByType[row.type] = (schemaByType[row.type] || 0) + 1;
    const [columns] = queryDb(server, `SELECT SUM((SELECT COUNT(*) FROM pragma_table_xinfo(sqlite_schema.name))) AS columns
      FROM sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite_%'`);
    const [rowsAfter] = queryDb(server, rowCountSql);
    assert.deepEqual(rowsAfter, { patients: rowsBefore.patients + 1, cases: rowsBefore.cases + 2,
      images: rowsBefore.images + 3, reviews: rowsBefore.reviews + 5 });
    evidence.sqlite = { ...schemaByType, ...columns, before: sizeBefore[0].bytes, after: queryDb(server, sizeSql)[0].bytes,
      rowsBefore, rowsAfter };
    console.log(JSON.stringify({ status: 'PASS', flow: 'manual clinical workflow with AI gated', ...evidence }));
  } catch (error) {
    failed = true;
    if (page && evidenceDir) {
      await page.screenshot({ path: path.join(evidenceDir, 'manual-workflow-failure.png'), fullPage: true });
      fs.writeFileSync(path.join(evidenceDir, 'manual-workflow-failure.json'),
        JSON.stringify({ ...evidence, failure: error.message, pageErrors, network }, null, 2));
    }
    throw error;
  } finally {
    try {
      if (page && evidenceDir) await page.context().tracing.stop(failed ?
        { path: path.join(evidenceDir, 'manual-workflow-failure.zip') } : {});
    } finally {
      await server.close();
    }
  }
}

main().catch(error => { console.error(error.stack || error); process.exitCode = 1; });
