/* Live API/SQLite/browser manual review regression, in a disposable synthetic runtime. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHash, randomUUID } = require('node:crypto');
const { execFileSync } = require('node:child_process');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { ensureSyntheticFixtures } = require('./helpers/synthetic_fixtures.cjs');
const { fixtureBearerToken, signInWithGoogle } = require('./helpers/google_auth_e2e.cjs');
const { openBusinessSession } = require('./helpers/business_session.cjs');
const { waitForAppState } = require('./helpers/app_state_wait.cjs');

function imageForm(studyId, side, file, mimeType) {
  const buffer = fs.readFileSync(file);
  return {
    study_id: studyId, laterality: side,
    laterality_confirmation: side + ':' + createHash('sha256').update(buffer).digest('hex'),
    file: { name: path.basename(file), mimeType, buffer },
  };
}

async function main() {
  const fixtures = ensureSyntheticFixtures();
  const datasetMode = process.env.REPORT_P0_DATASET === '1';
  const aiMode = process.env.REPORT_P0_AI === '1';
  const sourcePath = datasetMode ? execFileSync(path.resolve('.venv/Scripts/python.exe'), ['-c',
    'from pathlib import Path; from backend.core.dataset_paths import resolve_dataset_path; print(resolve_dataset_path(Path.cwd(), "dataset/2d/images/1.JPG"))'],
    { encoding: 'utf8' }).trim() : fixtures.left;
  // The default fixture is synthetic, served in an isolated RUO runtime through the Vinmec report route.
  const server = await startIsolatedBrowser();
  let page;
  let failed = false;
  const evidenceDir = process.env.REPORT_P0_EVIDENCE_DIR;
  try {
    page = await server.browser.newPage({ viewport: { width: 1440, height: 1580 } });
    if (evidenceDir) await page.context().tracing.start({ screenshots: true, snapshots: true });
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
    // The assigned doctor starts the exam explicitly; WAITING cases open read-only.
    const startedExam = await page.request.post(server.base + `/api/cases/${studyId}/exam-status`, {
      headers, data: { action: 'start', expected_revision: study.review_revision || 0 },
    });
    assert.equal(startedExam.status(), 200, await startedExam.text());
    study.review_revision = (await startedExam.json()).review_revision;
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
      multipart: imageForm(studyId, 'L', sourcePath, datasetMode ? 'image/jpeg' : 'image/png'),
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
    if (process.env.E2E_BUSINESS_SESSION === '1') {
      await openBusinessSession(page, server, 'doctor');
    } else {
      await page.goto(server.base + '/#login');
      await signInWithGoogle(page, server.base, 'doctor');
    }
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
    assert.doesNotMatch(await page.locator('#vinmecPage').innerText(), /Bản nháp thủ công P0|Ghi chú nháp P0/);
    assert.equal(await page.locator('#vinmecPage [data-card-kind=verified]').count(), 0);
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
    assert.match(await page.locator('#vinmecPage').innerText(), /Ghi chú thủ công P0/);
    assert.equal(await page.locator('#vm_orderDate').innerText(), '13/11/2026');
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
    const preview = page.locator('#vinmecReportWrapper .vinmec-page');
    const printable = page.locator('#printRoot .vinmec-page');
    const barcode = preview.locator('.vinmec-barcode');
    assert.equal(await barcode.getAttribute('aria-label'), `Mã vạch Code 128 của phiếu ${study.visit_no}`);
    assert.equal(await printable.locator('.vinmec-barcode path').getAttribute('d'),
      await barcode.locator('path').getAttribute('d'));
    assert.equal(await printable.textContent(), await preview.textContent());
    assert.deepEqual(await printable.locator('img').evaluateAll(images => images.map(img => img.src)),
      await preview.locator('img').evaluateAll(images => images.map(img => img.src)));
    assert.deepEqual(await page.locator('[id]').evaluateAll(elements =>
      elements.map(el => el.id).filter((id, index, list) => list.indexOf(id) !== index)), []);
    await page.emulateMedia({ media: 'print' });
    assert.equal(await page.locator('#printRoot .vinmec-page').isVisible(), true);
    assert.equal(await page.locator('#app').isVisible(), false);
    const pdf = await page.pdf({ format: 'A4', printBackground: true });
    await page.emulateMedia({ media: 'screen' });
    assert.equal(pdf.subarray(0, 5).toString(), '%PDF-');
    assert.ok(pdf.length > 10000);
    assert.equal([...pdf.toString('latin1').matchAll(/\/Type \/Page\b/g)].length, 1, 'Compact review fits on one A4 page');
    if (process.env.REPORT_P0_EVIDENCE_DIR) {
      const evidenceDir = process.env.REPORT_P0_EVIDENCE_DIR;
      fs.writeFileSync(path.join(evidenceDir, 'browser-report.pdf'), pdf);
      await preview.screenshot({ path: path.join(evidenceDir, 'preview.png') });
      const serverPdf = await page.request.get(server.base + '/api/cases/' + studyId + '/report-preview', { headers });
      assert.equal(serverPdf.status(), 200);
      fs.writeFileSync(path.join(evidenceDir, 'server-report.pdf'), await serverPdf.body());
    }
    await page.evaluate(() => window.dispatchEvent(new Event('afterprint')));
    assert.equal(await page.locator('#printRoot').count(), 0);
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
      snapshot.case.report_status === 'REVIEWED' && !snapshot.busy,
      { stableMs: 250, message: 'reviewed workstation for draft recovery setup' });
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
    await page.locator('[data-report-state="revision-conflict"]').waitFor();
    assert.equal(await page.locator('#vinmecPage').count(), 1,
      'Optional measurement failure must preserve saved report text and identify unavailable measurements');
    await page.unroute('**/api/images/*/measurements');

    // Exercise a new directory patient and a second encounter for the same patient.
    const directoryResponse = await page.request.post(server.base + '/api/patient-directory', {
      headers, data: { display_name: 'Người bệnh tổng hợp P0', birth_date: '1990-12-14',
        gender: 'female', phone: '0000000000', national_id: '000000000001' },
    });
    assert.equal(directoryResponse.status(), 201, await directoryResponse.text());
    const patient = await directoryResponse.json();
    const caseRequest = () => page.request.post(server.base + '/api/cases', {
      headers: { ...headers, 'Idempotency-Key': randomUUID() },
      data: { patient_directory_id: patient.id, study_date: '2026-11-10', patient_age: '35',
        active_ovary_side: 'BOTH', clinical_notes: 'Chỉ định tổng hợp P0', probe_type: 'Siêu âm 2D P0' },
    });
    const firstEncounter = await caseRequest();
    assert.equal(firstEncounter.status(), 200, await firstEncounter.text());
    const secondEncounter = await caseRequest();
    assert.equal(secondEncounter.status(), 200, await secondEncounter.text());
    const bilateral = await secondEncounter.json();
    assert.notEqual(bilateral.visit_no, (await firstEncounter.json()).visit_no);
    const bilateralUrl = server.base + '/api/cases/' + bilateral.study_id;
    const examStart = await page.request.post(bilateralUrl + '/exam-status', {
      headers, data: { action: 'start', expected_revision: bilateral.review_revision },
    });
    assert.equal(examStart.status(), 200, await examStart.text());
    let revision = (await examStart.json()).review_revision;
    const bilateralLease = server.base + `/api/workspace/cases/${bilateral.study_id}/lease`;
    const claimed = await page.request.post(bilateralLease, {
      headers, data: { tab_id: pageId, page_instance_id: pageId },
    });
    assert.equal(claimed.status(), 200, await claimed.text());
    const { lease_token: bilateralToken } = await claimed.json();
    const uploadSide = (side, file) => page.request.post(server.base + '/api/upload', {
      headers: { ...headers, 'X-Case-Lease-Token': bilateralToken,
        'X-Case-Page-Instance-Id': pageId, 'X-Case-Expected-Revision': String(revision) },
      multipart: imageForm(bilateral.study_id, side, file, 'image/png'),
    });
    // Upload right first. Case laterality and image labels come from the explicit side.
    const right = await uploadSide('R', fixtures.right);
    assert.equal(right.status(), 200, await right.text());
    revision = (await right.json()).review_revision;
    const waitingReview = await page.request.get(bilateralUrl, { headers });
    assert.equal(waitingReview.status(), 200);
    assert.deepEqual((await waitingReview.json()).images.map(image => image.laterality), ['R']);
    await page.evaluate(id => { location.hash = '#report/' + id; }, bilateral.study_id);
    await page.locator('#vinmecPage').waitFor();
    assert.equal(await page.locator('#vm_patientId').innerText(), patient.patient_code);
    assert.equal(await page.locator('#vinmecPage .vinmec-card').count(), 0);
    assert.equal(await page.locator('[data-action=print]').isDisabled(), true);
    assert.doesNotMatch(await page.locator('#vinmecPage').innerText(), /Mô tả thủ công P0/);

    // The real report loads a synthetic pending AI mask without a new inference request.
    const pendingPredictionUrl = '**/api/cases/' + bilateral.study_id;
    await page.route(pendingPredictionUrl, async route => {
      const response = await route.fetch();
      const snapshot = await response.json();
      snapshot.images[0].prediction = {
        prediction_id: 'synthetic-pending-model-mask',
        rle_mask: { shape: [512, 512], first_val: 0, counts: [100000, 1000, 161144] },
        ai_diagnosis: { suggested_label: 'SUGGESTION-MARKER-P0' },
      };
      await route.fulfill({ response, json: snapshot });
    }, { times: 1 });
    await page.reload();
    await page.locator('#vinmecPage').waitFor();
    assert.equal(await page.locator('#vinmecPage .vinmec-card').count(), 0);
    assert.doesNotMatch(await page.locator('#vinmecPage').innerText(), /SUGGESTION-MARKER-P0/);
    const left = await uploadSide('L', fixtures.left);
    assert.equal(left.status(), 200, await left.text());
    revision = (await left.json()).review_revision;
    const third = await uploadSide('R', fixtures.letterbox);
    assert.equal(third.status(), 413, await third.text());
    await page.request.delete(bilateralLease, {
      headers, data: { lease_token: bilateralToken, page_instance_id: pageId },
    });

    // Delay the first case response until the second patient is already visible.
    let releaseResponse;
    let markRequested;
    let markFinished;
    const delayedResponse = new Promise(resolve => { releaseResponse = resolve; });
    const caseRequested = new Promise(resolve => { markRequested = resolve; });
    const caseFinished = new Promise(resolve => { markFinished = resolve; });
    const delayedUrl = '**/api/cases/' + studyId;
    await page.route(delayedUrl, async route => {
      const response = await route.fetch();
      markRequested();
      await delayedResponse;
      try {
        await route.fulfill({ response });
      } finally {
        markFinished();
      }
    }, { times: 1 });
    await page.evaluate(id => { location.hash = '#report/' + id; }, studyId);
    await caseRequested;
    await page.evaluate(id => { location.hash = '#report/' + id; }, bilateral.study_id);
    await page.getByText(patient.patient_code, { exact: true }).first().waitFor();
    const patientAfterSwitch = await page.locator('#vm_patientName').innerText();
    releaseResponse();
    await caseFinished;
    assert.equal(await page.locator('#vm_patientName').innerText(), patientAfterSwitch);

    await page.evaluate(id => { location.hash = '#viewer/' + id; }, bilateral.study_id);
    await waitForAppState(page, snapshot => snapshot.case?.study_id === bilateral.study_id &&
      snapshot.editing?.allowed && !snapshot.busy, { stableMs: 250, message: 'bilateral review ready' });
    const pcomNote = 'Buồng trứng phải có hình thái đa nang.';
    const pcomLabel = 'Hình thái buồng trứng đa nang';
    await page.locator('[data-action=side-R]').click();
    await page.locator('[data-action=add-chip]').click();
    await page.getByLabel('Tên đặc điểm mới').fill(pcomLabel);
    await page.getByRole('button', { name: 'Thêm đặc điểm', exact: true }).click();
    await page.getByRole('button', { name: pcomLabel, exact: true }).click();
    await page.waitForFunction(text => document.querySelector('#notes')?.value.includes(text), pcomNote);
    const completedReview = await page.evaluate(async () => {
      const { state, saveDraft } = await import('/static/app/state.js');
      const { saveResearchReview } = await import('/static/app/review.js');
      for (const image of state.case.images) {
        image.seen = true;
        if (image.laterality === 'L') image.notes = 'Nhận xét trái P0';
        if (image.laterality === 'R') {
          image.mask = new Uint8Array(512 * 512);
          for (let y = 180; y < 230; y++) image.mask.fill(1, y * 512 + 180, y * 512 + 240);
        }
      }
      saveDraft();
      return saveResearchReview();
    });
    assert.equal(completedReview.status, 'saved', JSON.stringify(completedReview));
    const savedBilateral = await (await page.request.get(bilateralUrl, { headers })).json();
    assert.ok(savedBilateral.images.find(image => image.laterality === 'R').review.clinical_notes.includes(pcomNote));
    revision = savedBilateral.review_revision;
    // Release the workstation's lease before using the legacy sign-off endpoint.
    await page.evaluate(id => { location.hash = '#report/' + id; }, bilateral.study_id);
    await page.locator('[data-report-state=ready]').waitFor();
    assert.equal(await page.locator('#vinmecPage [data-card-kind=raw]').count(), 2);
    assert.equal(await page.locator('#vinmecPage .vinmec-card').count(), 2);
    const sign = (final_status, conclusion, expected_revision) => page.request.post(bilateralUrl + '/sign-off', {
      headers, data: { final_status, conclusion, expected_revision, recommendations: 'Đề nghị đã lưu P0' },
    });
    const preliminary = await sign('SIGNED_PRELIM', 'Kết luận sơ bộ P0', revision);
    assert.equal(preliminary.status(), 422, await preliminary.text());
    const conclusion = ('Dòng kết luận tổng hợp P0.\n').repeat(70) + 'Dòng cuối kết luận P0';
    const approval = await sign('APPROVED', conclusion, revision);
    assert.equal(approval.status(), 200, await approval.text());
    const approvalData = await approval.json();
    await page.reload();
    await page.locator('[data-report-state=ready]').waitFor();
    assert.equal(await page.locator('#vm_doctorName').innerText(), approvalData.signed_by);
    assert.match(await page.locator('.vinmec-sign').innerText(), /Đã duyệt chuyên môn/);
    assert.equal(await page.locator('#vm_c1').textContent(), conclusion);
    assert.match(await page.locator('#vm_follow').innerText(), /Đề nghị đã lưu P0/);
    await page.evaluate(() => { window.__reportP0Prints = 0; window.print = () => { window.__reportP0Prints++; }; });
    await page.locator('[data-action=print]').click();
    await page.waitForFunction(() => window.__reportP0Prints === 1);
    assert.ok((await page.locator('#printRoot .vinmec-page').textContent()).includes(pcomNote));
    await page.emulateMedia({ media: 'print' });
    const printLayout = await page.locator('#printRoot .vinmec-page').evaluate(el => ({
      height: el.getBoundingClientRect().height,
      conclusion: getComputedStyle(el.querySelector('.vinmec-concl p')).whiteSpace,
    }));
    const longPdf = await page.pdf({ preferCSSPageSize: true, printBackground: true });
    if (process.env.REPORT_P0_EVIDENCE_DIR) {
      fs.writeFileSync(path.join(process.env.REPORT_P0_EVIDENCE_DIR, 'approved-long.pdf'), longPdf);
      const approvedPdf = await page.request.get(bilateralUrl + '/report-preview', { headers });
      assert.equal(approvedPdf.status(), 200);
      fs.writeFileSync(path.join(process.env.REPORT_P0_EVIDENCE_DIR, 'approved-server.pdf'), await approvedPdf.body());
    }
    const pageCount = [...longPdf.toString('latin1').matchAll(/\/Type \/Page\b/g)].length;
    assert.equal(pageCount, 2, JSON.stringify({ pageCount, pdfBytes: longPdf.length, ...printLayout }));
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({ status: 'PASS', scope: 'manual upload/save/DB read/reload/preview/RUO print/PDF/stale revision/clinical 501',
      pdfBytes: pdf.length, data: datasetMode ? 'research ultrasound dataset; isolated DB; no original patient record modified' : 'synthetic only',
      reviewSource: aiMode ? 'AI_ASSISTED' : 'MANUAL' }));
  } catch (error) {
    failed = true;
    if (page && evidenceDir) {
      await page.screenshot({ path: path.join(evidenceDir, 'failure.png'), fullPage: true });
    }
    throw error;
  } finally {
    try {
      if (page && evidenceDir) await page.context().tracing.stop(failed ?
        { path: path.join(evidenceDir, 'failure.zip') } : {});
    } finally {
      await server.close();
    }
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
