const assert = require('node:assert/strict');
const fs = require('node:fs');
const crypto = require('node:crypto');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { ensureSyntheticFixtures } = require('./helpers/synthetic_fixtures.cjs');
const { fixtureBearerToken, signInWithGoogle } = require('./helpers/google_auth_e2e.cjs');
(async () => {
  const server = await startIsolatedBrowser();
  try {
    const page = await server.browser.newPage({viewport:{width:1440,height:1000}});
    const errors = []; page.on('pageerror', error => errors.push(error.message));
    await signInWithGoogle(page, server.base, 'doctor');
    const token = fixtureBearerToken(server, 'doctor');
    assert.ok(token, 'The non-browser API bearer contract remains available to trusted test clients.');
    const headers = {Authorization:'Bearer '+token, 'Idempotency-Key':crypto.randomUUID()};
    const created = await page.request.post(server.base+'/api/cases',{headers,data:{patient_id:null,study_date:'2026-11-02',active_ovary_side:'LEFT',contralateral_status:'NOT_VISUALIZED'}});
    assert.equal(created.status(),200,await created.text());
    const createdCase = await created.json();
    const id = createdCase.study_id;
    // The assigned doctor starts the exam explicitly; WAITING cases open read-only.
    const started = await page.request.post(server.base+`/api/cases/${id}/exam-status`,{headers:{Authorization:headers.Authorization},data:{action:'start',expected_revision:createdCase.review_revision||0}});
    assert.equal(started.status(),200,await started.text());
    const tab_id=crypto.randomUUID(), page_instance_id=crypto.randomUUID();
    const leaseResponse = await page.request.post(server.base+`/api/workspace/cases/${id}/lease`,{headers,data:{tab_id,page_instance_id}});
    const lease = await leaseResponse.json(); assert.equal(lease.granted,true);
    const writeHeaders = {...headers,'Idempotency-Key':crypto.randomUUID(),'X-Case-Lease-Token':lease.lease_token,'X-Case-Page-Instance-Id':page_instance_id};
    const source = fs.readFileSync(ensureSyntheticFixtures().left);
    const uploaded = await page.request.post(server.base+'/api/upload',{headers:{...writeHeaders,'X-Case-Expected-Revision':String(lease.expected_review_revision)},multipart:{study_id:id,laterality:'L',laterality_confirmation:'L:'+crypto.createHash('sha256').update(source).digest('hex'),file:{name:'synthetic.png',mimeType:'image/png',buffer:source}}});
    assert.equal(uploaded.status(),200,await uploaded.text());
    const { image_id: imageId, review_revision: revisionAfterUpload } = await uploaded.json();
    const predictionHeaders = {
      ...writeHeaders,
      'Idempotency-Key': crypto.randomUUID(),
      'X-Case-Expected-Revision': String(revisionAfterUpload),
    };
    const prediction=await page.request.post(server.base+'/api/predict/'+imageId,{headers:predictionHeaders});
    assert.equal(prediction.status(),200,await prediction.text());
    const predicted = await prediction.json();
    await page.request.delete(server.base+`/api/workspace/cases/${id}/lease`,{headers,data:{lease_token:lease.lease_token,page_instance_id}});
    await page.goto(server.base+'/#viewer/'+id);
    await page.locator('#oradsScore').waitFor();
    await page.waitForFunction(() => !document.querySelector('#oradsScore').disabled);
    assert.equal(await page.locator('#oradsQuickPickMenu').count(),0);
    assert.equal(await page.locator('#doctorConclusion').count(),0);
    assert.equal(await page.locator('#additionalTools').evaluate(el => el.open),false);
    const imageSummary = page.locator('#assessmentSummaryList');
    // Rows without data are omitted; nothing in the summary announces a missing value.
    await page.waitForFunction(() => document.querySelector('#assessmentSummaryList dt'));
    const summaryLabels = await imageSummary.locator('dt').allTextContents();
    assert.ok(summaryLabels.includes('Vùng phân đoạn'), summaryLabels.join());
    assert.ok(summaryLabels.every(label => ['Kích thước', 'Vùng phân đoạn', 'Số nang trên ảnh'].includes(label)), summaryLabels.join());
    assert.doesNotMatch(await imageSummary.textContent(), /Chưa/);
    if (predicted.measurements.lesions.length) {
      await imageSummary.locator('div').filter({hasText:'Kích thước'}).getByText(/D1 [\d.]+ px/).waitFor();
    }
    if (predicted.measurements.follicles?.items?.length) {
      assert.match(await imageSummary.textContent(), /Số nang trên ảnh\d+ · AI ước tính/);
    }
    const aiMeasurements = page.locator('#aiMeasurements');
    // Size and region count appear once, in the merged summary; the AI block does not repeat them.
    assert.doesNotMatch(await aiMeasurements.textContent(), /Số vùng AI phân đoạn|đường kính lớn nhất/);
    assert.equal(await page.locator('#clinicalPanel #assessmentSummaryList').count(), 1);
    if (predicted.measurements.total_lesions)
      assert.match(await aiMeasurements.textContent(), /Tổng diện tích vùng/);
    assert.doesNotMatch(await aiMeasurements.textContent(), /Chưa có số liệu/);
    assert.equal(await page.locator('#oradsAiUnavailable').count(), 0);
    if (predicted.measurements.lesions.length) {
      assert.equal(await aiMeasurements.locator('h5', {hasText:/^Vùng \d+$/}).count(),
        predicted.measurements.lesions.length);
      assert.match(await aiMeasurements.textContent(), /px²/);
    }
    const duplicateIds = await page.locator('[id]').evaluateAll(nodes => {
      const counts = new Map();
      for (const node of nodes) counts.set(node.id, (counts.get(node.id) || 0) + 1);
      return [...counts].filter(([, count]) => count > 1).map(([id]) => id);
    });
    assert.deepEqual(duplicateIds, []);
    await page.locator('#additionalTools > summary').click();
    assert.equal(await page.locator('#additionalTools').evaluate(el => el.open),true);
    for (const id of ['Features','Follicles','Volume','Image'])
      assert.equal(await page.locator(`#additionalTab${id}`).isVisible(),true);
    await page.locator('#additionalTabFeatures').focus();
    await page.keyboard.press('ArrowDown');
    assert.equal(await page.locator('#additionalTabFollicles').getAttribute('aria-selected'),'true');
    await page.locator('#additionalTabFeatures').click();
    await page.locator('#notes').fill('Mô tả lưu khi đổi công cụ');
    await page.locator('#additionalTabFollicles').click();
    assert.equal(await page.locator('#additionalPanelFeatures').isVisible(),false);
    assert.equal(await page.locator('#additionalPanelFollicles').isVisible(),true);
    assert.equal(await page.locator('#addFollicleMark').isVisible(),true);
    await page.locator('#additionalTabVolume').click();
    assert.equal(await page.locator('#additionalPanelFollicles').isVisible(),false);
    // A single uncalibrated image: no fabricated volume, one contextual hint, no empty picker.
    assert.equal(await page.locator('#ovaryVolumeD3').isVisible(),false);
    assert.equal(await page.locator('#ovaryVolumeResult').textContent(), '—');
    assert.match(await page.locator('#ovaryVolumeHint').textContent(), /Cần tỷ lệ mm|Đặt caliper D1, D2/);
    await page.locator('#additionalTabImage').click();
    assert.equal(await page.locator('#additionalPanelVolume').isVisible(),false);
    assert.equal(await page.locator('#excludeReviewImage').isVisible(),true);
    // Edit history stays hidden until there is an edit.
    assert.equal(await page.getByText('Lịch sử chỉnh sửa trong phiên', {exact:true}).isVisible(),false);
    await page.locator('#excludeReviewImage').check();
    assert.match(await page.locator('#viewerImageSummary').textContent(), /Đã loại khỏi kết luận/);
    await page.locator('#excludeReviewImage').uncheck();
    assert.doesNotMatch(await page.locator('#viewerImageSummary').textContent(), /Đã loại khỏi kết luận/);
    await page.locator('#additionalTabFeatures').click();
    assert.equal(await page.locator('#notes').inputValue(),'Mô tả lưu khi đổi công cụ');
    // One text field: the legacy description box stays hidden while it holds nothing.
    assert.equal(await page.locator('#morphology').isVisible(),false);
    await page.locator('#additionalTools > summary').click();
    assert.match(await page.locator('#viewerImageSummary').textContent(), /ảnh 1\/1/);
    assert.doesNotMatch(await page.locator('#viewerImageSummary').textContent(), /pixel|px→mm/i);
    for (const width of [1440, 1100, 390, 320]) {
      await page.setViewportSize({width,height:1000});
      if (width === 390) await page.locator('[data-action="panel-toggle"]').click();
      assert.equal(await page.locator('#clinicalPanel').evaluate(panel =>
        panel.clientWidth > 0 && panel.clientHeight > 100 && panel.scrollWidth <= panel.clientWidth),true,
        `the clinical panel fits at ${width}px`);
    }
    await page.locator('#oradsScore').selectOption('O-RADS 1');
    const selectedDetail = page.locator('#oradsSelectedDetail');
    assert.match(await selectedDetail.textContent(), /nang noãn\/nang đơn giản ≤ 30 mm/);
    assert.equal(await selectedDetail.evaluate(el =>
      el.clientWidth > 0 && el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight),true,
      'the complete O-RADS description wraps at 320px');
    await page.locator('#oradsScore').selectOption('O-RADS 2');
    assert.match(await selectedDetail.textContent(), /Gần như chắc chắn lành tính/);
    await page.locator('#follicleReference > summary').click({timeout:5000});
    assert.match(await page.locator('#follicleReference ul').textContent(), /≥100 mm: O-RADS 3/);
    assert.equal(await page.locator('#follicleReference ul').isVisible(),true);
    assert.equal(await page.locator('#clinicalPanel').evaluate(el => el.scrollWidth <= el.clientWidth),true);
    await page.evaluate(() => {
      const tools = document.querySelector('#additionalTools');
      tools.open = true;
      document.querySelector('#additionalTabFollicles').click();
    });
    assert.equal(await page.locator('#clinicalPanel').evaluate(el => el.scrollWidth <= el.clientWidth),true,
      'the clinical panel has no horizontal overflow on a phone viewport');
    assert.equal(await page.locator('#follicleListWrap').evaluate(el => el.scrollWidth <= el.clientWidth),true,
      'the follicle list has no horizontal scrolling');
    await page.locator('#additionalTools').evaluate(el => { el.open = false; });
    await page.locator('[data-action="panel-toggle"]').click();
    await page.setViewportSize({width:1440,height:1000});
    await page.locator('#iotaMorphology').selectOption('Nang đơn thùy dịch trong');
    assert.match(await page.locator('#iotaSelectedDetail').textContent(), /Unilocular anechoic/);
    await page.locator('#additionalTools > summary').click();
    await page.locator('#additionalTabFeatures').click();
    const cysticChip = page.locator('.clinical-morphology-chips [data-chip="Dạng nang"]');
    const featureField = page.locator('#morphology');
    const priorFeatures = (await featureField.inputValue()).split('; ').filter(Boolean);
    assert.equal(priorFeatures.includes('Dạng nang'), false);
    await cysticChip.click();
    assert.equal(await page.locator('#notes').inputValue(),'Mô tả lưu khi đổi công cụ');
    const savedFeatures = [...priorFeatures, 'Dạng nang'].join('; ');
    assert.equal(await featureField.inputValue(), savedFeatures);
    await page.locator('#notes').fill('Nhận định độc lập của bác sĩ');

    assert.equal(await page.locator('#assessmentSaveStatus').textContent(),'Chưa lưu trên máy chủ');
    // A failed save (connection reset) must keep the draft and never claim success; the case stays editable.
    await page.route('**/api/reviews/batch', route => route.abort('connectionreset'));
    await page.locator('[data-action=save-review]').click();
    await page.locator('#modal button[type=submit]').click();
    await page.waitForFunction(() => document.querySelector('#assessmentSaveStatus')?.textContent === 'Lưu không thành công');
    const unchanged=await page.request.get(server.base+'/api/cases/'+id,{headers});
    assert.equal((await unchanged.json()).images[0].review ?? null, null, 'a failed save must not create a review');
    assert.equal(await page.locator('#notes').inputValue(),'Nhận định độc lập của bác sĩ');
    await page.unroute('**/api/reviews/batch');
    const saved = page.waitForResponse(r=>r.request().method()==='POST' && r.url().includes('/api/reviews/batch'));
    await page.locator('[data-action=save-review]').click();
    await page.locator('#modal button[type=submit]').click();
    const ack=await saved; assert.equal(ack.status(),200,await ack.text());
    await page.waitForFunction(() => document.querySelector('#assessmentSaveStatus')?.textContent === 'Đã hoàn tất rà soát');
    await page.reload();
    await page.waitForFunction(() => document.querySelector('#notes')?.value === 'Nhận định độc lập của bác sĩ');
    assert.equal(await page.locator('#oradsScore').inputValue(),'O-RADS 2');
    assert.equal(await featureField.inputValue(), savedFeatures);
    // On reopen a non-draft review is reported as completed (drafts read "Bản nháp đã lưu trên máy chủ").
    assert.equal(await page.locator('#assessmentSaveStatus').textContent(),'Đã hoàn tất rà soát');
    assert.deepEqual(errors,[]);
    console.log('PASS: live save/reopen preserves notes/morphology/O-RADS; failed save retains draft and does not claim success');
  } finally { await server.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
