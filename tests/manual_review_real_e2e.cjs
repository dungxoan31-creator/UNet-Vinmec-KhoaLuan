// Real HTTP server, SQLite, uploads, viewer edits, reload and RUO print invocation.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHash, randomUUID } = require('node:crypto');
const { execFileSync } = require('node:child_process');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { fixtureBearerToken, signInWithGoogle } = require('./helpers/google_auth_e2e.cjs');
const { ensureSyntheticFixtures } = require('./helpers/synthetic_fixtures.cjs');
const { waitForAppState } = require('./helpers/app_state_wait.cjs');

// The notes field stays disabled while the viewer's one-time auto prediction runs.
const notesReady = page => page.waitForFunction(() => { const n = document.querySelector('#notes'); return n && !n.disabled; }, null, { timeout: 60000 });

(async () => {
  const fixtures = ensureSyntheticFixtures();
  // No synthetic inference adapter. Persistence and measurements are production code.
  const server = await startIsolatedBrowser();
  const results = [];
  try {
    const token = fixtureBearerToken(server);
    const headers = { Authorization: `Bearer ${token}` };
    const api = async (url, options = {}) => {
      const res = await fetch(server.base + url, { ...options, headers: { ...headers, ...options.headers } });
      const body = await res.json();
      assert.ok(res.ok, `${url}: ${res.status} ${JSON.stringify(body)}`);
      return body;
    };
    const post = (url, body) => api(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    // Completing an exam requires a linked patient record, so the case starts from a synthetic directory entry.
    const patient = await api('/api/patient-directory', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ display_name: 'Người bệnh tổng hợp rà soát thủ công', birth_date: '1991-03-02',
        gender: 'female', phone: '0000000000', national_id: '000000000002' }) });
    const study = await api('/api/cases', { method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': randomUUID() },
      body: JSON.stringify({ patient_directory_id: patient.id, study_date: '2026-11-13', active_ovary_side: 'BOTH' }) });
    const id = study.study_id;
    // The assigned doctor starts the exam explicitly; WAITING cases open read-only.
    const started = await post(`/api/cases/${id}/exam-status`, { action: 'start', expected_revision: study.review_revision || 0 });
    study.review_revision = started.review_revision;
    const pageId = randomUUID();
    const lease = await post(`/api/workspace/cases/${id}/lease`, { tab_id: randomUUID(), page_instance_id: pageId });
    const leaseHeaders = { 'X-Case-Lease-Token': lease.lease_token, 'X-Case-Page-Instance-Id': pageId };
    let revision = study.review_revision || 0;
    const images = [];
    for (const [side, file] of [['L', fixtures.left], ['R', fixtures.right]]) {
      const form = new FormData();
      const buffer = fs.readFileSync(file);
      form.append('file', new Blob([buffer], { type: 'image/png' }), path.basename(file));
      form.append('study_id', id); form.append('laterality', side);
      form.append('laterality_confirmation', side + ':' + createHash('sha256').update(buffer).digest('hex'));
      const image = await api('/api/upload', { method: 'POST', body: form, headers: { ...leaseHeaders,
        'Idempotency-Key': randomUUID(), 'X-Case-Expected-Revision': String(revision) } });
      revision = image.review_revision; images.push(image);
    }
    const inference = await fetch(server.base + `/api/predict/${images[0].image_id}`, { method: 'POST',
      headers: { ...headers, ...leaseHeaders, 'Idempotency-Key': randomUUID(), 'X-Case-Expected-Revision': String(revision) } });
    const inferBody = await inference.json();
    results.push({ scenario: 'real inference availability', status: inference.status });
    if (inference.ok) revision = inferBody.review_revision ?? revision;
    await api(`/api/workspace/cases/${id}/lease`, { method: 'DELETE', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lease_token: lease.lease_token, page_instance_id: pageId }) });
    const page = await server.browser.newPage({ viewport: { width: 1600, height: 1100 } });
    const errors = []; page.on('pageerror', error => errors.push(error.stack || error.message));
    await page.addInitScript(() => { window.__printCalls = 0; window.print = () => window.__printCalls++; });
    await signInWithGoogle(page, server.base);
    await page.goto(`${server.base}/#viewer/${id}`);
    await page.locator('#viewport').waitFor();
    // The viewer opens on L only after its async session restore; wait for that selection to finish
    // so the manual-mode checkbox reflects the left image rather than the image shown meanwhile.
    await waitForAppState(page, s => s.editing?.allowed && !s.busy && s.case?.images?.[0]?.mask_pixels != null &&
      s.dom.selected_image_id === images[0].image_id && !s.dom.selector_disabled,
      { message: 'left image selected and editable', maskIndices: [-1] });
    // Explicitly choose the independent manual route even if inference was available.
    if (await page.locator('#additionalTools').evaluate(el => !el.open)) await page.locator('#additionalTools > summary').click();
    await page.locator('#additionalTabImage').click();
    if (await page.locator('#manualReviewMode').isEnabled()) await page.locator('#manualReviewMode').check();
    await notesReady(page);
    await page.locator('#notes').fill('Ghi chú thủ công E2E thật');
    const canvas = await page.locator('#viewport').boundingBox();
    await page.mouse.move(canvas.x + canvas.width * .5, canvas.y + canvas.height * .5);
    await page.mouse.down(); await page.mouse.move(canvas.x + canvas.width * .55, canvas.y + canvas.height * .52, { steps: 8 }); await page.mouse.up();
    const leftImage = () => page.evaluate(async imageId => {
      const image = (await import('/static/app/state.js')).state.case.images.find(i => i.image_id === imageId);
      return { pixels: image.mask ? Array.prototype.reduce.call(image.mask, (n, v) => n + (v ? 1 : 0), 0) : 0,
        calipers: JSON.parse(JSON.stringify(image.manualCalipers || [])) };
    }, images[0].image_id);
    const brushed = (await leftImage()).pixels;
    assert.ok(brushed > 0, 'brush stroke must paint mask pixels');
    // Eraser over the first part of the brush stroke removes pixels but not the whole mask.
    await page.locator('[data-tool=erase]').click();
    await page.mouse.move(canvas.x + canvas.width * .5, canvas.y + canvas.height * .5);
    await page.mouse.down(); await page.mouse.move(canvas.x + canvas.width * .52, canvas.y + canvas.height * .51, { steps: 6 }); await page.mouse.up();
    const erased = (await leftImage()).pixels;
    assert.ok(erased < brushed && erased > 0, `eraser must remove part of the mask (${brushed} -> ${erased})`);
    // Pixel caliper D1: two clicks inside the image store source-image coordinates.
    await page.locator('[data-tool=caliper-d1]').click();
    await page.mouse.click(canvas.x + canvas.width * .4, canvas.y + canvas.height * .4);
    await page.mouse.click(canvas.x + canvas.width * .6, canvas.y + canvas.height * .4);
    const placed = (await leftImage()).calipers.filter(c => c.label === 'D1');
    assert.equal(placed.length, 1, 'one D1 caliper placed');
    assert.equal(placed[0].points.length, 2);
    assert.ok(Math.hypot(placed[0].points[1][0] - placed[0].points[0][0], placed[0].points[1][1] - placed[0].points[0][1]) >= 1);
    results.push({ scenario: 'UI eraser removes mask pixels and pixel caliper D1 is placed', status: 'PASS', brushed, erased });
    const draftResponse = page.waitForResponse(r => new URL(r.url()).pathname === '/api/reviews/batch' && r.request().method() === 'POST');
    await page.locator('[data-action=save-draft]').click();
    const draft = await draftResponse; assert.equal(draft.status(), 200, await draft.text());
    const draftBody = await draft.json();
    const freshDraft = await api('/api/cases/' + id);
    assert.equal(freshDraft.review_revision, draftBody.review_revision);
    assert.equal(freshDraft.status, 'PARTIALLY_REVIEWED');
    const left = freshDraft.images.find(i => i.laterality === 'L');
    assert.equal(left.review.clinical_notes, 'Ghi chú thủ công E2E thật');
    assert.equal(left.review.result_source, 'MANUAL');
    assert.equal(left.review.prediction_id, null);
    assert.ok(left.review.verified_mask_rle.counts.length > 1, 'drawn mask must persist');
    assert.deepEqual((left.review.hitl_feedback?.manual_calipers || []).filter(c => c.label === 'D1').map(c => c.points), [placed[0].points],
      'D1 caliper persists with its source coordinates');
    results.push({ scenario: 'draw/manual draft persisted and read via HTTP', status: 'PASS', revision: draftBody.review_revision });
    await waitForAppState(page, s => !s.busy && !s.dirty && s.case?.review_revision === draftBody.review_revision, { message: 'draft acknowledged before reload' });
    await page.reload(); await page.locator('#viewport').waitFor();
    await page.waitForFunction(() => document.querySelector('#notes')?.value === 'Ghi chú thủ công E2E thật');
    await waitForAppState(page, s => s.dom.selected_image_id === images[0].image_id && !s.busy, { message: 'left image restored' });
    assert.deepEqual((await leftImage()).calipers.filter(c => c.label === 'D1').map(c => c.points), [placed[0].points],
      'D1 caliper restored after reload');
    // Real server 409, without intercepting or mocking the write API.
    await notesReady(page);
    await page.locator('#notes').fill('Giữ hiệu chỉnh sau xung đột');
    const originalRevision = await page.evaluate(async () => {
      const { state } = await import('/static/app/state.js');
      const revision = state.case.review_revision;
      state.case.review_revision = revision - 1;
      return revision;
    });
    const conflictResponse = page.waitForResponse(r => new URL(r.url()).pathname === '/api/reviews/batch' && r.request().method() === 'POST');
    await page.locator('[data-action=save-draft]').click();
    assert.equal((await conflictResponse).status(), 409);
    await waitForAppState(page, s => !s.busy, { message: 'viewer idle' });
    assert.equal(await page.locator('#notes').inputValue(), 'Giữ hiệu chỉnh sau xung đột');
    assert.equal((await api('/api/cases/' + id)).review_revision, originalRevision);
    assert.equal(await page.evaluate(async () => (await import('/static/app/state.js')).state.dirty), true);
    await page.evaluate(async revision => { (await import('/static/app/state.js')).state.case.review_revision = revision; }, originalRevision);
    const retryResponse = page.waitForResponse(r => new URL(r.url()).pathname === '/api/reviews/batch' && r.request().method() === 'POST');
    await page.locator('[data-action=save-draft]').click();
    assert.equal((await retryResponse).status(), 200);
    results.push({ scenario: 'actual API 409 preserves edits and existing server data, retry succeeds', status: 'PASS' });
    await page.locator('[data-action=report]').click();
    await page.locator('[data-report-state]').waitFor();
    assert.equal(await page.locator('[data-action=print]').isDisabled(), true);
    assert.match(await page.locator('[data-report-state]').innerText(), /Bản nháp|Chưa xác nhận/);
    results.push({ scenario: 'reload and draft preview cannot print', status: 'PASS' });
    await page.locator('[data-action=back-to-viewer]').click();
    await page.locator('#viewport').waitFor();
    await page.locator('[data-action=side-R]').click();
    await notesReady(page);
    await page.locator('#notes').fill('Ảnh phải đã rà soát thủ công');
    // Exercise explicit exclusion with a reason.
    if (await page.locator('#additionalTools').evaluate(el => !el.open)) await page.locator('#additionalTools > summary').click();
    await page.locator('#additionalTabImage').click();
    await page.locator('#excludeReviewImage').check();
    await page.locator('#reviewExclusionReason').fill('Mặt cắt không dùng cho kết luận');
    await page.context().setOffline(true);
    await page.locator('[data-action=save-draft]').click();
    assert.equal(await page.evaluate(async () => (await import('/static/app/state.js')).state.pendingReview?.draft), true);
    const reconnectResponse = page.waitForResponse(r => new URL(r.url()).pathname === '/api/reviews/batch' && r.request().method() === 'POST');
    await page.context().setOffline(false);
    const reconnect = await reconnectResponse;
    assert.equal(reconnect.status(), 200, await reconnect.text());
    await waitForAppState(page, s => !s.busy, { message: 'viewer idle' });
    const reconnected = await api('/api/cases/' + id);
    assert.equal(reconnected.status, 'PARTIALLY_REVIEWED');
    assert.ok(reconnected.images.every(i => i.review.review_status === 'DRAFT'));
    results.push({ scenario: 'offline draft retries online without completing review', status: 'PASS' });
    const completeResponse = page.waitForResponse(r => new URL(r.url()).pathname === '/api/reviews/batch' && r.request().method() === 'POST');
    await page.locator('[data-action=quick-print]').click();
    const completed = await completeResponse; assert.equal(completed.status(), 200, await completed.text());
    await page.waitForFunction(() => window.__printCalls > 0, null, { timeout: 45000 });
    const final = await api('/api/cases/' + id);
    // Quick print saves the completed review but never locks; only 'Khám xong' locks the case.
    assert.equal(final.status, 'REVIEWED');
    assert.ok(final.images.every(i => i.review.review_status === 'COMPLETED'));
    assert.equal(final.images.find(i => i.laterality === 'R').review.disposition, 'EXCLUDED');
    assert.ok(await page.locator('#printRoot').count());
    assert.equal(errors.length, 0, JSON.stringify(errors));
    results.push({ scenario: 'complete, read back and invoke browser print with exclusion', status: 'PASS', revision: final.review_revision });
    // A saved review keeps the exam editable; only completing the exam (save dialog) ends editing.
    await page.goto(`${server.base}/#viewer/${id}`); await page.locator('#viewport').waitFor();
    await waitForAppState(page, s => s.editing?.allowed === true && !s.busy &&
      s.case?.study_id === id && s.case.status === 'REVIEWED' && s.case.exam_status === 'IN_PROGRESS', { message: 'reviewed in-progress case stays editable' });
    await notesReady(page);
    assert.equal(await page.locator('#notes').isDisabled(), false);
    for (const side of ['R', 'L']) {
      await page.locator(`[data-action=side-${side}]`).click();
      await waitForAppState(page, s => !s.busy && !s.dom.selector_disabled && s.case?.images?.find(i => i.laterality === side)?.seen,
        { message: `side ${side} viewed` });
    }
    assert.equal((await api('/api/cases/' + id)).exam_status, 'IN_PROGRESS');
    const finishResponse = page.waitForResponse(r => new URL(r.url()).pathname === '/api/reviews/batch' && r.request().method() === 'POST');
    await page.locator('[data-action=save-review]').click();
    assert.match(await page.locator('#modal').innerText(), /Hoàn tất ca khám/);
    await page.locator('#modal button[type=submit]').click();
    const finish = await finishResponse; assert.equal(finish.status(), 200, await finish.text());
    assert.equal((await api('/api/cases/' + id)).exam_status, 'COMPLETED');
    results.push({ scenario: 'completing the exam ends editing only after confirmation', status: 'PASS' });
    // Known, explicitly test-only stored AI inputs. No inference readiness bypass,
    // no mocked HTTP response, no fake predictions in application code or user DB.
    for (const mode of ['AI', 'MIXED']) {
      const next = await api('/api/cases', { method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': randomUUID() },
        body: JSON.stringify({ patient_directory_id: patient.id, study_date: '2026-11-13', active_ovary_side: 'BOTH' }) });
      const nextId = next.study_id, nextPage = randomUUID();
      next.review_revision = (await post(`/api/cases/${nextId}/exam-status`,
        { action: 'start', expected_revision: next.review_revision || 0 })).review_revision;
      const nextLease = await post(`/api/workspace/cases/${nextId}/lease`, { tab_id: randomUUID(), page_instance_id: nextPage });
      const nextHeaders = { 'X-Case-Lease-Token': nextLease.lease_token, 'X-Case-Page-Instance-Id': nextPage };
      let nextRevision = next.review_revision || 0;
      const nextImages = [];
      for (const [side, file] of [['L', fixtures.left], ['R', fixtures.right]]) {
        const buffer = fs.readFileSync(file);
        const form = new FormData(); form.append('file', new Blob([buffer], { type: 'image/png' }), path.basename(file));
        form.append('study_id', nextId); form.append('laterality', side);
        form.append('laterality_confirmation', side + ':' + createHash('sha256').update(buffer).digest('hex'));
        const uploaded = await api('/api/upload', { method: 'POST', body: form, headers: { ...nextHeaders,
          'Idempotency-Key': randomUUID(), 'X-Case-Expected-Revision': String(nextRevision) } });
        nextRevision = uploaded.review_revision; nextImages.push(uploaded.image_id);
      }
      execFileSync(path.resolve('.venv/Scripts/python.exe'), ['-c', [
        'import sys,json,sqlite3,tempfile,uuid',
        'from pathlib import Path',
        'from datetime import datetime,UTC',
        'data=json.load(sys.stdin)',
        'root=Path(data["runtime"]).resolve()',
        'assert root.is_relative_to(Path(tempfile.gettempdir()).resolve()) and root.name.startswith("ova-safety-e2e-")',
        'db=sqlite3.connect(root / "safety.sqlite3", timeout=10)',
        'db.execute("PRAGMA foreign_keys=ON")',
        'mask=json.dumps({"shape":[512,512],"first_val":0,"counts":[1000,200,260944]})',
        'for image_id in data["images"]:',
        '    db.execute("INSERT INTO ket_qua_ai (ket_qua_ai_id,hinh_anh_id,phien_ban_mo_hinh,mat_na_rle_goc,thong_so_do_dac_json,tao_luc) VALUES (?,?,?,?,?,?)", (str(uuid.uuid4()),image_id,"TEST-ONLY-STORED-AI-INPUT",mask,"{}",datetime.now(UTC).replace(tzinfo=None).isoformat(sep=" ")))',
        'db.commit(); db.close()',
      ].join('\n')], { input: JSON.stringify({ runtime: server.runtime, images: mode === 'AI' ? nextImages : nextImages.slice(0, 1) }) });
      await api(`/api/workspace/cases/${nextId}/lease`, { method: 'DELETE', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ lease_token: nextLease.lease_token, page_instance_id: nextPage }) });
      await page.goto(`${server.base}/#viewer/${nextId}`); await page.locator('#viewport').waitFor();
      await waitForAppState(page, s => s.editing?.allowed && !s.busy && s.dom.selected_image_id === nextImages[0] && !s.dom.selector_disabled,
        { message: 'left image selected and editable' });
      // Saving requires a clinical note on every reviewed image, including the left one.
      await notesReady(page);
      await page.locator('#notes').fill(`Ảnh trái ${mode} đã rà soát với dữ liệu AI fixture`);
      await page.locator('[data-action=side-R]').click();
      await notesReady(page);
    await page.locator('#notes').fill(`Rà soát ${mode} với dữ liệu AI fixture đã lưu`);
      const bounds = await page.locator('#viewport').boundingBox();
      await page.mouse.move(bounds.x + bounds.width * .5, bounds.y + bounds.height * .5);
      await page.mouse.down(); await page.mouse.move(bounds.x + bounds.width * .55, bounds.y + bounds.height * .52, { steps: 8 }); await page.mouse.up();
      const write = page.waitForResponse(r => new URL(r.url()).pathname === '/api/reviews/batch' && r.request().method() === 'POST');
      // Hash navigation keeps the document, so reset the counter or the print wait below passes on the previous print.
      await page.evaluate(() => { window.__printCalls = 0; });
      await page.locator('[data-action=quick-print]').click();
      const response = await write; assert.equal(response.status(), 200, await response.text());
      await page.waitForFunction(() => window.__printCalls > 0, null, { timeout: 45000 });
      const read = await api('/api/cases/' + nextId);
      assert.equal(read.status, 'REVIEWED');
      assert.equal(read.images.find(i => i.laterality === 'L').review.result_source, 'AI_ASSISTED');
      assert.equal(read.images.find(i => i.laterality === 'R').review.result_source, mode === 'AI' ? 'AI_ASSISTED' : 'MANUAL');
      assert.equal(read.images.find(i => i.laterality === 'R').review.doctor_action, 'MODIFIED');
      await page.reload(); await page.locator('[data-report-state="ready"]').waitFor();
      // The URL still carries ?print=1, so auto-print briefly disables the button; wait for it to settle.
      await page.waitForFunction(() => window.__printCalls > 0 && !document.querySelector('[data-action=print]')?.disabled,
        null, { timeout: 15000 });
      assert.equal(await page.locator('[data-action=print]').isEnabled(), true);
      results.push({ scenario: `${mode}: stored AI fixtures, brush edit, real save/read/reload/print`, status: 'PASS' });
    }
    const out = path.resolve(process.env.MANUAL_REVIEW_EVIDENCE_DIR || 'artifacts/manual-review-p0'); fs.mkdirSync(out, { recursive: true });
    await page.screenshot({ path: path.join(out, 'completed-report.png'), fullPage: true });
    fs.writeFileSync(path.join(out, 'real-e2e.json'), JSON.stringify({ results, pageErrors: errors }, null, 2));
    assert.deepEqual(errors, [], 'No uncaught JavaScript exceptions across the full workflow');
    console.log(JSON.stringify(results));
  } finally { await server.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
