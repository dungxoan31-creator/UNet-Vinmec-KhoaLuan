/* Live isolated API + synthetic upload. One explicitly labelled UI-only AI proposal fixture. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { startIsolatedBrowser, dropFirstCommittedIntakeResponse } = require('./helpers/isolated_browser.cjs');
const { ensureSyntheticFixtures } = require('./helpers/synthetic_fixtures.cjs');
const { signInWithGoogle } = require('./helpers/google_auth_e2e.cjs');

async function main() {
  const server = await startIsolatedBrowser();
  const out = path.resolve(process.env.RESOURCE_INTEGRATION_EVIDENCE_DIR || 'artifacts/resource_audit');
  fs.mkdirSync(out, { recursive: true });
  const errors = [];
  try {
    const page = await server.browser.newPage({ viewport: { width: 1440, height: 900 } });
    page.on('pageerror', error => errors.push(error.message));
    page.on('dialog', dialog => dialog.accept());
    await signInWithGoogle(page, server.base, 'doctor');
    await page.evaluate(() => { location.hash = '#intake'; });
    // Simulate a committed case with images whose response is lost in transit.
    const intakeAttempts = await dropFirstCommittedIntakeResponse(page);
    await page.locator('[data-action="start-exam"]').click();
    await page.locator('#modal [data-action="add-patient"]').click();
    await page.locator('#modal [name="display_name"]').fill('Bệnh nhân tài nguyên');
    await page.locator('#modal [name="birth_date"]').fill('1994-04-04');
    await page.locator('#modal [name="gender"]').selectOption('female');
    await page.locator('#modal [name="phone"]').fill('0912345678');
    await page.locator('#modal [name="national_id"]').fill('001234567890');
    await page.locator('#modal button[type="submit"]').click();
    if (await page.locator('[name=pid]').count() > 0) {
      assert.equal(await page.locator('[name=pid]').inputValue(), '');
    }
    const confirmedVisit = await page.locator('[data-visit-no]').innerText();
    assert.match(confirmedVisit, /^\d{6}$/);
    assert.equal(await page.locator('[data-action=create-visit]').count(), 0);
    assert.equal(await page.locator('[name=study-date]').isDisabled(), false);
    const fixtures = ensureSyntheticFixtures();
    const inferenceResponsePromise = page.waitForResponse(phanHoi =>
      phanHoi.request().method() === 'POST' && new URL(phanHoi.url()).pathname.startsWith('/api/predict/'),
    );
    await page.locator('[data-file=L]').setInputFiles(fixtures.letterbox);
    await page.locator('[data-file=R]').setInputFiles(fixtures.right);
    await page.locator('[data-action=retry-upload-error]').waitFor();
    assert.equal(intakeAttempts.length, 1);
    assert.equal(intakeAttempts[0].status, 200, JSON.stringify(intakeAttempts[0].body));
    const reservedVisit = intakeAttempts[0].body;
    assert.equal(reservedVisit.visit_no, confirmedVisit);
    const retryResponse = page.waitForResponse(response => response.request().method() === "POST" &&
      new URL(response.url()).pathname === "/api/intake/cases");
    await page.locator('[data-action=retry-upload-error]').click();
    await retryResponse;
    const inferenceResponse = await inferenceResponsePromise;
    assert.equal(intakeAttempts.length, 2);
    assert.equal(intakeAttempts[1].body.study_id, reservedVisit.study_id);
    assert.equal(intakeAttempts[1].body.visit_no, confirmedVisit);
    assert.deepEqual(intakeAttempts[1].body.images, reservedVisit.images);
    assert.equal(intakeAttempts[1].key, intakeAttempts[0].key);
    await page.screenshot({ path: path.join(out, 'reserved-visit.png'), fullPage: true });
    if (inferenceResponse.status() === 503 &&
      inferenceResponse.headers()['x-model-unavailability-reason']) {
      await page.evaluate(async () => { window.__ovaState = (await import('/static/app/state.js')).state; }); // waitForFunction does not await async predicates
      await page.waitForFunction(() => {
        const state = window.__ovaState;
        return !state.busy;
      }, null, { timeout: 30000 });
      const detailResponse = await page.request.get(server.base + '/api/cases/' + reservedVisit.study_id, {
      });
      assert.equal(detailResponse.status(), 200);
      const detail = await detailResponse.json();
      assert.equal(detail.visit_no, reservedVisit.visit_no);
      assert.equal(detail.ovary_side, 'BOTH');
      assert.equal(detail.patient_id, null, 'Directory intake must not create a fake source PID');
      assert.equal(detail.patient_directory_id, reservedVisit.patient_directory_id);
      assert.equal(detail.images.length, 2);
      assert.equal(detail.images.some(anh => anh.prediction_id || anh.prediction), false,
        'A blocked inference must not expose a stale prediction');
      const blockedUi = await page.evaluate(async () => {
        const { state } = await import('/static/app/state.js');
        return {
          route: state.route,
          busy: state.busy,
          predictionIds: state.case?.images?.map(anh => anh.prediction_id ?? null) ?? [],
          error: document.querySelector('#intakeError [role="alert"]')?.innerText || '',
          sideStages: Object.fromEntries(['L', 'R'].map(side => [
            side,
            document.querySelector(`#stage-${side}`)?.textContent || '',
          ])),
        };
      });
      assert.equal(blockedUi.route, 'intake');
      assert.equal(blockedUi.busy, false);
      assert.match(blockedUi.error, ['CANDIDATE_ONLY', 'VALIDATION_EVIDENCE_REQUIRED'].includes(inferenceResponse.headers()['x-model-unavailability-reason'])
        ? /AI chưa được phép phân tích vì mô hình chưa hoàn tất kiểm định/i
        : /Phân tích AI tạm thời không khả dụng/i);
      assert.doesNotMatch(blockedUi.error, /checkpoint|sha-256/i);
      assert.equal(blockedUi.predictionIds.some(Boolean), false);
      assert.doesNotMatch(Object.values(blockedUi.sideStages).join(' '), /Đang tải ảnh|AI đang phân đoạn/i);
      assert.deepEqual(errors, [], errors.join('\n'));
      const evidence = {
        status: 'BLOCKED',
        apiStatus: inferenceResponse.status(),
        blocker: 'The selected checkpoint failed the readiness gate; viewer-only assertions remain untested.',
        reservationReplayed: true,
        linkedDirectoryStudy: true,
        viewerAssertions: 'NOT TESTED',
        ui: blockedUi,
        pageErrors: errors,
        scope: 'Synthetic isolated workflow; no clinical prediction was generated.',
      };
      fs.writeFileSync(path.join(out, 'resource-integration-ai-blocked.json'), JSON.stringify(evidence, null, 2));
      await page.screenshot({ path: path.join(out, 'resource-integration-ai-blocked.png'), fullPage: true });
      console.log(JSON.stringify(evidence));
      process.exitCode = 77; // BLOCKED by the model serving gate: not a PASS, not a code defect.
      return;
    }
    assert.equal(inferenceResponse.status(), 200, await inferenceResponse.text());
    await page.waitForFunction(() => location.hash.startsWith('#viewer/') && document.querySelector('#notes'), null, { timeout: 90000 });
    await page.evaluate(async () => { window.__ovaState = (await import('/static/app/state.js')).state; }); // waitForFunction does not await async predicates
    await page.waitForFunction(() => {
      const state = window.__ovaState;
      return state.editing?.allowed && !state.busy && !document.querySelector('#notes').disabled;
    });
    const id = await page.evaluate(() => location.hash.slice('#viewer/'.length));
    assert.equal(id, reservedVisit.study_id, 'Analysis must reuse the reserved examination');
    assert.equal(intakeAttempts.length, 2, 'Only the initial upload and its replay should submit images');
    const detailResponse = await page.request.get(server.base + '/api/cases/' + id);
    assert.equal(detailResponse.status(), 200);
    const detail = await detailResponse.json();
    assert.equal(detail.visit_no, reservedVisit.visit_no);
    assert.equal(detail.ovary_side, 'BOTH');
    assert.equal(detail.patient_id, null, 'Directory intake must not create a fake source PID');
    assert.equal(detail.patient_directory_id, reservedVisit.patient_directory_id);
    assert.equal(detail.images.length, 2);
    assert.equal(await page.locator('#selectModelZoo').count(), 0);
    assert.equal(await page.locator('#btnCaliperDenoise').count(), 0);
    assert.equal(await page.locator('#assessmentAdvanced').count(), 0);
    assert.doesNotMatch(await page.locator('#clinicalPanel').innerText(), /Chi tiết nâng cao|Nguồn mô hình|Lịch sử chỉnh sửa|Điều kiện áp dụng/);
    assert.equal(await page.locator('#viewerInternalData').isVisible(), false);
    assert.equal(await page.locator('#regionReviewMount').isVisible(), false);
    assert.equal(await page.locator('#researchCandidateMount').isVisible(), false);
    const duDoan = detail.images[0].prediction;
    assert.match(duDoan.ai_diagnosis.provenance.checkpoint_sha256, /^[0-9a-f]{64}$/);
    assert.equal(duDoan.ai_diagnosis.research_use_only, true);
    assert.equal(duDoan.ai_diagnosis.requires_clinician_confirmation, true);

    const rerunResponse = page.waitForResponse(phanHoi => phanHoi.request().method() === 'POST' && new URL(phanHoi.url()).pathname.startsWith('/api/predict/'));
    await page.locator('#btnRerunAI').click();
    const rerun = await rerunResponse;
    assert.equal(rerun.status(), 200, await rerun.text());
    assert.ok(rerun.request().headers()['idempotency-key']);
    assert.equal(new URL(rerun.url()).searchParams.has('model_key'), false);
    await page.waitForFunction(() => !document.querySelector('#notes').disabled);

    let releaseFilter, notifyFilter;
    const filterStarted = new Promise(resolve => { notifyFilter = resolve; });
    const delayedFilter = new Promise(resolve => { releaseFilter = resolve; });
    await page.route('**/api/images/*/viewer-source?*', async route => {
      const upstream = await route.fetch();
      notifyFilter();
      await delayedFilter;
      await route.fulfill({ response: upstream });
    });
    await page.locator('details').filter({ has: page.locator('#caliperDenoiseToggle') }).locator('summary').click();
    await page.locator('#caliperDenoiseToggle').check();
    await filterStarted;
    await page.locator('[data-action=side-R]').click();
    await page.waitForFunction(() => document.querySelector('#sideLabel')?.textContent.includes('phải') && !document.querySelector('#notes').disabled);
    const renderedPixels = () => page.locator('#viewport').evaluate(async canvas => {
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const bytes = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height).data;
      const digest = await crypto.subtle.digest('SHA-256', bytes);
      return Array.from(new Uint8Array(digest)).join(',');
    });
    const rightPixels = await renderedPixels();
    const filterResponse = page.waitForResponse(response => new URL(response.url()).searchParams.get('denoise_method') === 'lee');
    releaseFilter();
    await filterResponse;
    assert.equal(await renderedPixels(), rightPixels,
      'Late filtered pixels from the previous image must not replace the selected image');
    assert.equal(await page.locator('#caliperDenoiseToggle').isChecked(), false);
    await page.unroute('**/api/images/*/viewer-source?*');
    await page.locator('[data-action=side-L]').click();
    await page.waitForFunction(() => document.querySelector('#sideLabel')?.textContent.includes('trái') && !document.querySelector('#notes').disabled);

    // Real synthetic classifier may abstain. This labelled fixture tests only
    // reviewer interaction; it is not an accuracy result or stored prediction.
    await page.locator('#notes').fill('Ghi chú của bác sĩ trên ảnh tổng hợp.');
    if (await page.locator('#additionalTools').evaluate(el => !el.open)) await page.locator('#additionalTools > summary').click();
    await page.locator('#additionalTabFeatures').click();
    await page.locator('#morphology').fill('Mô tả hình thái đã nhập.');
    await page.evaluate(async () => {
      const { state } = await import('/static/app/state.js');
      const { currentViewer } = await import('/static/app/viewer.js');
      const anh = state.case.images.find(row => row.laterality === 'L');
      anh.prediction.ai_diagnosis = {
        status:'PREDICTED', suggested_label:'simple_cyst',
        probabilities:{simple_cyst:.85, normal_ovary:.1, teratoma:.05},
        research_use_only:true, requires_clinician_confirmation:true,
      };
      anh.prediction.auto_assessment = {
        label:'simple_cyst',
        suggested_notes:'Nang đơn giản.',
        suggested_morphology_desc:'Mô tả gợi ý AI.',
        suggested_orads:'O-RADS 2',
      };
      await currentViewer().select('L', anh.image_id);
    });
    const apply = page.locator('#btnApplyAutoAssessment');
    await apply.click();
    assert.match(await page.locator('#notes').inputValue(), /^Ghi chú của bác sĩ/);
    assert.equal(await page.locator('#morphology').inputValue(), 'Mô tả hình thái đã nhập.');
    const orads = await page.locator('#oradsScore').inputValue();
    await page.locator('#notes').fill('');
    await apply.click();
    const notes = await page.locator('#notes').inputValue();
    assert.match(notes, /Nang đơn giản/);
    assert.equal(await page.locator('#morphology').inputValue(), 'Mô tả hình thái đã nhập.');
    assert.equal(await page.locator('#oradsScore').inputValue(), orads);
    await apply.click();
    assert.equal(await page.locator('#notes').inputValue(), notes, 'Repeated insertion is idempotent');
    assert.equal(await page.locator('#btnRerunAI').isDisabled(), true, 'Rerun protects edited drafts');
    assert.equal(await page.locator('#assessmentSaveStatus').textContent(), 'Chưa lưu');
    assert.equal(await page.evaluate(async () => (await import('/static/app/state.js')).state.dirty), true);
    const drafts = await page.evaluate(() => Object.keys(localStorage).filter(key => key.startsWith('ova.draft.')).map(key => localStorage.getItem(key)));
    assert.ok(drafts.some(value => value.includes('Nang đơn giản')));

    await page.screenshot({ path: path.join(out, 'viewer-desktop.png'), fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.screenshot({ path: path.join(out, 'viewer-mobile.png'), fullPage: true });
    const layout = await page.evaluate(() => ({ width: innerWidth, scrollWidth: document.documentElement.scrollWidth }));
    assert.ok(layout.scrollWidth <= layout.width + 1, JSON.stringify(layout));
    await page.setViewportSize({ width: 1440, height: 900 });
    console.log('READY_FOR_GUI_INSPECTION: synthetic patientless viewer (UI-only AI proposal fixture)');
    if (process.env.E2E_HEADED === 'true') await page.waitForTimeout(60000);
    assert.equal(errors.length, 0, errors.join('\n'));
    console.log(JSON.stringify({status:'PASS', reservedVisitReused:true, lostUploadResponseReplayed:true, uploadAttempts:intakeAttempts.length, linkedDirectoryStudy:true, liveRerun:true,
      duplicatedModelSelectorRemoved:true, clinicianTextPreserved:true, noteInsertedOnce:true,
      localDraftPersisted:true, viewports:[1440,390], pageErrors:errors.length,
      scope:'Synthetic live auth/intake/upload/inference/rerun; UI-only predicted-class fixture for note insertion; no accuracy inference'}));
  } finally { await server.close(); }
}
main().catch(error => { console.error(error.stack || error); process.exitCode=1; });
