/* RUO doctor journey on a disposable synthetic-only backend and SQLite database. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { ensureSyntheticFixtures } = require('./helpers/synthetic_fixtures.cjs');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { installGoogleIdentityStub, signInWithGoogle } = require('./helpers/google_auth_e2e.cjs');
const { waitForAppState } = require('./helpers/app_state_wait.cjs');

async function captureResponsive(page, evidenceDir, screen, { shell = false } = {}) {
  const widths = [1440, 1366, 1280, 768, 390, 375];
  for (const chieuRong of widths) {
    await page.setViewportSize({ width: chieuRong, height: 1000 });
    await page.evaluate(() => document.fonts.ready);
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    const layout = await page.evaluate(() => {
      const rect = selector => {
        const element = document.querySelector(selector);
        if (!element) return null;
        const { x, y, width: chieuRong, height: chieuCao, right, bottom } = element.getBoundingClientRect();
        return { x, y, width: chieuRong, height: chieuCao, right, bottom };
      };
      const notices = [...document.querySelectorAll('.ruo-safety-banner, #environmentUnknownBanner, #syntheticDemoBanner')]
        .filter(element => !element.hidden && getComputedStyle(element).display !== 'none');
      return {
        width: innerWidth,
        documentWidth: document.documentElement.scrollWidth,
        noticeBottom: Math.max(0, ...notices.map(element => element.getBoundingClientRect().bottom)),
        header: rect('.topbar'),
        main: rect('.main'),
        statusbar: rect('.statusbar') || { y: innerHeight, bottom: innerHeight },
        sidebar: rect('.sidebar'),
        logo: (() => {
          const anh = document.querySelector('.vinmec-logo');
          return anh && { loaded: anh.complete, naturalWidth: anh.naturalWidth, naturalHeight: anh.naturalHeight };
        })(),
        imageSurface: getComputedStyle(document.querySelector('.viewer-center') || document.body).backgroundColor,
        viewerSurfaceToken: (() => {
          const probe = document.createElement('span');
          probe.style.backgroundColor = 'var(--viewer-surface)';
          document.body.append(probe);
          const value = getComputedStyle(probe).backgroundColor;
          probe.remove();
          return value;
        })(),
      };
    });
    assert.ok(layout.documentWidth <= chieuRong, `${screen} has horizontal overflow at ${chieuRong}px: ${JSON.stringify(layout)}`);
    if (screen === 'viewer') {
      assert.notEqual(layout.viewerSurfaceToken, 'rgba(0, 0, 0, 0)', 'Viewer surface token must be defined');
      assert.equal(layout.imageSurface, layout.viewerSurfaceToken, `viewer image surface differs from its token at ${chieuRong}px`);
    }
    if (screen === 'doctor-cases') {
      const selectedView = chieuRong <= 620 ? '#caseGridView' : '#caseTableView';
      assert.equal(await page.locator(selectedView).getAttribute('aria-pressed'), 'true',
        `Case list should use the ${chieuRong <= 620 ? 'card' : 'table'} layout at ${chieuRong}px.`);
      if (chieuRong <= 620) assert.equal(await page.locator('#caseResults [role="list"]').count(), 1,
        'Mobile case list should show cards rather than clipped table columns.');
    }
    if (layout.logo) {
      assert.deepEqual(layout.logo, { loaded: true, naturalWidth: 1616, naturalHeight: 973 }, `${screen} VINMEC logo dimensions at ${chieuRong}px`);
    }
    if (shell) {
      assert.ok(layout.header && layout.main, `${screen} shell is missing its header or content sheet at ${chieuRong}px`);
      assert.ok(layout.header.y >= layout.noticeBottom - 1, `${screen} header covers a safety notice at ${chieuRong}px: ${JSON.stringify(layout)}`);
      assert.ok(layout.main.y >= layout.header.bottom - 1, `${screen} content overlaps its header at ${chieuRong}px: ${JSON.stringify(layout)}`);
      assert.ok(layout.main.bottom <= layout.statusbar.y + 1, `${screen} content sits underneath the status bar at ${chieuRong}px: ${JSON.stringify(layout)}`);
      if (chieuRong <= 800) {
        const toggle = page.locator('#collapseNav');
        assert.equal(await toggle.getAttribute('aria-expanded'), 'false');
        await toggle.click();
        await page.locator('body.nav-open').waitFor();
        assert.equal(await toggle.getAttribute('aria-expanded'), 'true');
        assert.equal(await page.locator('#primaryNav a').first().isVisible(), true);
        const firstNavLink = page.locator('#primaryNav a').first();
        const lastNavLink = page.locator('#primaryNav a').last();
        await page.keyboard.press('Shift+Tab');
        assert.equal(await lastNavLink.evaluate(element => document.activeElement === element), true,
          `${screen} mobile drawer must keep reverse keyboard focus inside the menu`);
        await page.keyboard.press('Tab');
        assert.equal(await firstNavLink.evaluate(element => document.activeElement === element), true,
          `${screen} mobile drawer must keep forward keyboard focus inside the menu`);
        await page.screenshot({ path: path.join(evidenceDir, `${screen}-${chieuRong}-nav-open.png`), fullPage: true });
        await page.keyboard.press('Escape');
        await page.locator('body:not(.nav-open)').waitFor();
        assert.equal(await toggle.getAttribute('aria-expanded'), 'false');
        assert.equal(await toggle.evaluate(element => document.activeElement === element), true,
          `${screen} mobile drawer must return focus to its toggle when closed`);
        await toggle.click();
        await page.locator('#navScrim').click({ position: { x: chieuRong - 8, y: 8 } });
        await page.locator('body:not(.nav-open)').waitFor();
        assert.equal(await toggle.evaluate(element => document.activeElement === element), true,
          `${screen} mobile drawer must return focus after the scrim closes it`);
      } else {
        assert.equal(await page.locator('#primaryNav').evaluate(element => getComputedStyle(element).visibility), 'visible');
      }
    }
    await page.screenshot({ path: path.join(evidenceDir, `${screen}-${chieuRong}.png`), fullPage: true });
    if (['viewer', 'dashboard'].includes(screen) && chieuRong === 1440 && process.env.UI_AXE_PROBE === '1') {
      await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
      const results = await page.evaluate(() => window.axe.run(document, { runOnly: ['color-contrast'] }));
      const incompleteStyles = await page.evaluate((groups) => groups.flatMap(group => group.nodes.map(node => {
        const element = document.querySelector(node.target[0]);
        if (!element) return { target: node.target, unavailable: true };
        const ancestors = [];
        for (let parent = element; parent && ancestors.length < 5; parent = parent.parentElement) {
          const css = getComputedStyle(parent);
          ancestors.push({ tag: parent.tagName, color: css.color, background: css.backgroundColor, backgroundImage: css.backgroundImage });
        }
        return { target: node.target, text: element.textContent.trim(), ancestors };
      })), results.incomplete);
      const summary = { violations: results.violations, incomplete: results.incomplete, incompleteStyles, passes: results.passes.length };
      fs.writeFileSync(path.join(evidenceDir, `${screen}-axe-color-contrast-2026-10-29.json`), JSON.stringify(summary, null, 2));
      console.log(`Axe ${screen} color contrast: ${summary.violations.length} violations, ${summary.incomplete.length} incomplete`);
    }
    if (screen === 'viewer' && chieuRong === 768) {
      const panelToggle = page.locator('[data-action="panel-toggle"]');
      assert.equal(await panelToggle.isVisible(), true, 'Viewer clinical panel toggle must remain reachable at tablet width.');
      await panelToggle.click();
      assert.equal(await panelToggle.getAttribute('aria-expanded'), 'true');
      const panelBounds = await page.locator('.viewer-panel').evaluate(element => {
        const panel = element.getBoundingClientRect();
        const grid = document.querySelector('.viewer-grid').getBoundingClientRect();
        return { panelTop: panel.top, panelBottom: panel.bottom, gridTop: grid.top, gridBottom: grid.bottom };
      });
      assert.ok(panelBounds.panelTop >= panelBounds.gridTop - 1 && panelBounds.panelBottom <= panelBounds.gridBottom + 1,
        `Viewer clinical panel must stay below the header and within the image workspace: ${JSON.stringify(panelBounds)}`);
      await page.screenshot({ path: path.join(evidenceDir, 'viewer-768-panel-open.png'), fullPage: true });
      await panelToggle.click();
      assert.equal(await panelToggle.getAttribute('aria-expanded'), 'false');
    }
  }
}

async function main() {
  const fixtures = ensureSyntheticFixtures();
  const server = await startIsolatedBrowser({ syntheticFixtureDir: fixtures.directory });
  const evidenceDir = path.resolve(process.env.DOCTOR_WORKFLOW_EVIDENCE_DIR ||
    path.join(__dirname, '../artifacts/audit_remediation_2026_10_28/evidence/ui-redesign-2026-10-29'));
  fs.mkdirSync(evidenceDir, { recursive: true });
  const pageErrors = [];
  try {
    const page = await server.browser.newPage({ viewport: { width: 1440, height: 1000 }, bypassCSP: process.env.UI_AXE_PROBE === '1' });
    page.on('pageerror', error => pageErrors.push(error.message));
    await page.addInitScript(() => {
      window.__printCalls = 0;
      window.print = () => { window.__printCalls += 1; };
    });

    await installGoogleIdentityStub(page, server.base, 'doctor');
    await page.goto(server.base + '/#login');
    const faviconHref = await page.locator('link[rel="icon"]').getAttribute('href');
    assert.equal(faviconHref, '/static/assets/brand/vinmec-favicon.svg?v=20261114',
      'Browser tab must use the current VINMEC favicon.');
    const faviconResponse = await page.request.get(server.base + faviconHref);
    assert.equal(faviconResponse.status(), 200, 'VINMEC favicon must be served by the application.');
    assert.match(faviconResponse.headers()['content-type'], /image\/svg\+xml/i);
    const faviconDecoded = await page.evaluate(async src => {
      const anh = new Image();
      anh.src = src;
      await anh.decode();
      return anh.complete && anh.naturalWidth > 0 && anh.naturalHeight > 0;
    }, faviconHref);
    assert.equal(faviconDecoded, true, 'the VINMEC favicon must decode as the browser tab icon');
    const loginLogo = page.locator('.auth-aside .vinmec-logo');
    await loginLogo.waitFor();
    assert.equal(await loginLogo.getAttribute('alt'), 'Vinmec International Hospital');
    assert.deepEqual(await loginLogo.evaluate(anh => ({
      complete: anh.complete,
      width: anh.naturalWidth,
      height: anh.naturalHeight,
    })), { complete: true, width: 1616, height: 973 }, 'latest supplied logo must load on the login screen');
    assert.equal(await page.locator('.ruo-safety-banner').count(), 0);
    await captureResponsive(page, evidenceDir, 'login');
    await page.setViewportSize({ width: 1440, height: 1000 });
    await signInWithGoogle(page, server.base, 'doctor');
    const shellLogo = page.locator('.topbar .vinmec-logo');
    await shellLogo.waitFor();
    await page.waitForFunction(() => {
      const anh = document.querySelector('.topbar .vinmec-logo');
      return anh?.complete && anh.naturalWidth === 1616;
    }, null, { timeout: 10000 });
    assert.equal(await shellLogo.evaluate(anh => anh.naturalHeight), 973,
      'latest supplied logo must load at its original dimensions in the application navigation');
    await page.waitForFunction(() => document.querySelector('#syntheticDemoBanner')?.hidden === false);
    assert.match(await page.locator('#syntheticDemoBanner').innerText(), /Dữ liệu tổng hợp/i);
    assert.match(await page.locator('#accountMenu').getAttribute('aria-label'), /^Mở tài khoản của\s+\S+/i,
      'The mobile account control must retain an accessible name when its visible name is hidden.');
    await page.locator('#dashData .metrics').waitFor();
    await captureResponsive(page, evidenceDir, 'dashboard', { shell: true });
    await page.setViewportSize({ width: 1440, height: 1000 });

    const healthResponse = await page.request.get(server.base + '/api/health');
    assert.equal(healthResponse.status(), 200);
    const health = await healthResponse.json();
    assert.equal(health.capabilities.synthetic_demo_mode, true);
    assert.equal(health.capabilities.synthetic_demo_uploads_restricted, true);
    assert.equal(health.capabilities.clinical_production_ready, false);
    assert.equal(health.capabilities.case_workflow, false);

    await page.evaluate(() => { location.hash = '#intake'; });
    await page.locator('[data-select="0"]').waitFor();
    await captureResponsive(page, evidenceDir, 'intake', { shell: true });
    await page.setViewportSize({ width: 1440, height: 1000 });
    const caseCreateResponsePromise = page.waitForResponse(phanHoi =>
      phanHoi.request().method() === 'POST' && new URL(phanHoi.url()).pathname === '/api/cases',
    );
    await page.locator('[data-select="0"]').click();
    // The visit is created when the patient is opened; its study date is then fixed (intake.js createVisit).
    await page.waitForFunction(() => document.querySelector('[data-visit-no]')?.textContent !== 'Đang cấp…');
    assert.equal(await page.locator('[name=study-date]').isDisabled(), true);
    await page.locator('[data-file=L]').setInputFiles(fixtures.left);
    await page.locator('[data-file=R]').setInputFiles(fixtures.right);
    await page.waitForFunction(
      () => document.querySelector('#startSegmentationBtn')?.disabled === false,
      null,
      { timeout: 30000 },
    );
    assert.equal(await page.locator('[name=reason]').isDisabled(), true,
      'Synthetic-only intake must not accept free-text clinical indication.');

    const firstInferenceResponsePromise = page.waitForResponse(phanHoi =>
      phanHoi.request().method() === 'POST' && new URL(phanHoi.url()).pathname.startsWith('/api/predict/'),
    );
    // Keep an earlier failure visible instead of crashing on this pending wait when the browser closes.
    firstInferenceResponsePromise.catch(() => {});
    await page.locator('#startSegmentationBtn').click();
    const caseCreateResponse = await caseCreateResponsePromise;
    assert.equal(caseCreateResponse.status(), 200, await caseCreateResponse.text());
    assert.equal(caseCreateResponse.request().postDataJSON().patient_id ?? null, null, 'intake must not send a patient ID');
    assert.equal(caseCreateResponse.request().postDataJSON().patient_directory_id, null);
    assert.equal(caseCreateResponse.request().postDataJSON().clinical_notes, null);
    const firstInferenceResponse = await firstInferenceResponsePromise;
    if (firstInferenceResponse.status() === 503 &&
      firstInferenceResponse.headers()['x-model-unavailability-reason']) {
      await waitForAppState(page, snapshot => !snapshot.busy, { message: 'provenance gate response settled' });
      const blockedUi = await page.evaluate(async () => {
        const { state } = await import('/static/app/state.js');
        const error = document.querySelector('#intakeError [role="alert"]');
        const errorRect = error?.getBoundingClientRect();
        return {
          route: state.route,
          busy: state.busy,
          syntheticDemoMode: state.capabilities?.synthetic_demo_mode,
          predictionIds: state.case?.images?.map(anh => anh.prediction_id ?? null) ?? [],
          errorVisibleInViewport: Boolean(errorRect && errorRect.bottom > 0 && errorRect.top < innerHeight),
          intakeStatus: document.querySelector('#intakeHint')?.textContent || '',
          visibleError: document.querySelector('#intakeError')?.innerText.trim() ||
            document.querySelector('#toasts')?.innerText || '',
          sideStages: Object.fromEntries(['L', 'R'].map(side => [
            side,
            document.querySelector(`#stage-${side}`)?.textContent || '',
          ])),
          legacyRecoveryVisible: (() => {
            const recovery = document.querySelector('#intakeRecovery');
            if (!recovery) return false;
            const bounds = recovery.getBoundingClientRect();
            return getComputedStyle(recovery).display !== 'none' && bounds.width > 0 && bounds.height > 0;
          })(),
          legacyRecoveryHidden: document.querySelector('#intakeRecovery')?.hidden ?? null,
          legacyRecoveryDisplay: document.querySelector('#intakeRecovery')
            ? getComputedStyle(document.querySelector('#intakeRecovery')).display : null,
        };
      });
      const evidence = {
        status: 'BLOCKED',
        blocker: 'Inference returned HTTP 503 from the serving gate: the selected manifest is candidate-only and lacks the independent-test and clinician evidence required for serving.',
        apiStatus: firstInferenceResponse.status(),
        unavailabilityReason: firstInferenceResponse.headers()['x-model-unavailability-reason'],
        ui: blockedUi,
        pageErrors,
        scope: 'synthetic-only disposable browser, server, and SQLite runtime; login, responsive intake, and isolated case creation executed',
      };
      assert.deepEqual(blockedUi.predictionIds, [], 'A blocked inference must not expose stale prediction IDs on the intake draft.');
      assert.match(blockedUi.visibleError,
        ['CANDIDATE_ONLY', 'VALIDATION_EVIDENCE_REQUIRED'].includes(evidence.unavailabilityReason)
          ? /AI chưa được phép phân tích vì mô hình chưa hoàn tất kiểm định/i
          : /Phân tích AI tạm thời không khả dụng/i,
        `The physician must receive a plain-language explanation when inference is unavailable; saw: ${blockedUi.visibleError}`);
      assert.doesNotMatch(blockedUi.visibleError, /checkpoint|sha-256/i,
        'Internal model-loading details must not be shown as clinical workflow instructions.');
      assert.doesNotMatch(blockedUi.intakeStatus, /Sẵn sàng phân tích AI/i,
        'A failed inference must not leave the intake status claiming the case is ready.');
      assert.equal(blockedUi.errorVisibleInViewport, true,
        'The recovery message must be in view when inference fails.');
      assert.doesNotMatch(Object.values(blockedUi.sideStages).join(' '), /Đang tải ảnh|AI đang phân đoạn/i,
        'Progress labels must not remain in an active state after inference fails.');
      assert.match(blockedUi.sideStages.L, /Đã tải 1\/1 ảnh · chưa hoàn tất/i,
        'The uploaded left image must be shown as retained while the workflow remains incomplete.');
      assert.equal(blockedUi.legacyRecoveryVisible, false,
        'In-progress retry/cancel controls must disappear after the failed operation has settled.');
      fs.writeFileSync(path.join(evidenceDir, 'doctor-workflow-provenance-blocked.json'), JSON.stringify(evidence, null, 2));
      await page.screenshot({ path: path.join(evidenceDir, 'doctor-workflow-provenance-blocked.png'), fullPage: true });
      assert.deepEqual(pageErrors, [], 'The fail-closed provenance response must not cause browser exceptions.');
      const manualFallbackButton = page.getByRole('button', { name: 'Chuyển sang chế độ vẽ tay' });
      assert.equal(await manualFallbackButton.count(), 1,
        'Manual drawing must remain available after an AI service failure.');
      const manualReviewWrites = [];
      page.on('request', request => {
        const url = new URL(request.url());
        if (request.method() === 'POST' &&
          (/^\/api\/reviews\/batch$/.test(url.pathname) || /\/manual-review$/.test(url.pathname))) {
          manualReviewWrites.push(`${request.method()} ${url.pathname}`);
        }
      });
      await manualFallbackButton.click();
      await page.waitForFunction(() => location.hash.startsWith('#viewer/'), null, { timeout: 30000 });
      await waitForAppState(page, snapshot => !snapshot.busy && snapshot.case?.images?.length === 2 &&
        snapshot.route === 'viewer',
      { timeout: 30000, message: 'manual fallback viewer reloaded the persisted case' });
      await page.evaluate(async () => { window.__ovaState = (await import('/static/app/state.js')).state; }); // waitForFunction does not await async predicates
      await page.waitForFunction(() => {
        const state = window.__ovaState;
        return state.case?.images?.length === 2 && state.case.images.every(anh =>
          anh.mask?.length === 262144 && anh.aiMask?.length === 262144);
      }, null, { timeout: 10000 });
      await page.waitForFunction(() => {
        const selector = document.querySelector('#viewerImageSelect');
        const canvas = document.querySelector('#viewport');
        const bounds = canvas?.getBoundingClientRect();
        return selector?.options.length === 2 && !selector.disabled &&
          bounds && bounds.width > 0 && bounds.height > 0 &&
          document.querySelector('#sideLabel')?.textContent.startsWith('Buồng trứng');
      }, null, { timeout: 20000 });
      const manualFallbackState = await page.evaluate(async () => {
        const { state } = await import('/static/app/state.js');
        const danhSachAnh = state.case?.images ?? [];
        const countPixels = (matNa) => matNa?.reduce((count, pixel) => count + Number(pixel !== 0), 0) ?? null;
        return {
          route: state.route,
          studyId: state.case?.study_id,
          patientId: state.case?.patient_id ?? null,
          manualReviewCapability: state.capabilities?.manual_review ?? null,
          images: danhSachAnh.map(anh => ({
            imageId: anh.image_id,
            side: anh.laterality,
            seen: anh.seen === true,
            predictionId: anh.prediction?.prediction_id ?? anh.prediction_id ?? null,
            maskPixels: countPixels(anh.mask),
            aiMaskPixels: countPixels(anh.aiMask),
          })),
          canvasVisible: (() => {
            const canvas = document.querySelector('#viewport');
            const bounds = canvas?.getBoundingClientRect();
            return Boolean(canvas && bounds && bounds.width > 0 && bounds.height > 0 &&
              getComputedStyle(canvas).display !== 'none');
          })(),
          imageOptions: document.querySelector('#viewerImageSelect')?.options.length ?? 0,
          saveReviewDisabled: document.querySelector('[data-action="save-review"]')?.disabled ?? null,
        };
      });
      assert.ok(manualFallbackState.studyId, 'Manual fallback must retain the isolated study reference.');
      assert.equal(manualFallbackState.patientId, null, 'The isolated fallback case must not gain a patient identity.');
      assert.equal(manualFallbackState.manualReviewCapability, true,
        'The server must advertise manual-review persistence while AI is unavailable.');
      assert.deepEqual(manualFallbackState.images.map(anh => anh.side).sort(), ['L', 'R'],
        'Manual fallback must preserve the left/right image association.');
      assert.ok(manualFallbackState.images.every(anh => anh.predictionId === null &&
        anh.maskPixels === 0 && anh.aiMaskPixels === 0),
      'Manual fallback must reload empty draft and AI masks, never a stale prediction.');
      assert.equal(manualFallbackState.canvasVisible, true, 'The manual review canvas must be visible.');
      assert.equal(manualFallbackState.imageOptions, 2, 'The reviewer must be able to select either ovary image.');
      const rightImageId = manualFallbackState.images.find(anh => anh.side === 'R')?.imageId;
      assert.ok(rightImageId, 'The right-side image must be available for explicit selection.');
      await page.locator('#viewerImageSelect').selectOption(rightImageId);
      await waitForAppState(page, snapshot => !snapshot.busy && snapshot.case?.images?.every(anh => anh.seen),
        { timeout: 10000, message: 'both manual fallback images were opened' });
      await page.locator('[data-tool="fit"]').click();
      await page.locator('[data-tool="brush"]').click();
      const canvasBounds = await page.locator('#viewport').boundingBox();
      assert.ok(canvasBounds, 'The manual review canvas must have a measurable viewport.');
      await page.mouse.click(canvasBounds.x + canvasBounds.width / 2, canvasBounds.y + canvasBounds.height / 2);
      const editedManualMask = await page.evaluate(async () => {
        const { state } = await import('/static/app/state.js');
        const anh = state.case?.images?.find(candidate => candidate.laterality === state.side);
        const countPixels = (matNa) => matNa?.reduce((count, pixel) => count + Number(pixel !== 0), 0) ?? null;
        return { side: state.side, maskPixels: countPixels(anh?.mask), aiMaskPixels: countPixels(anh?.aiMask) };
      });
      assert.ok(editedManualMask.maskPixels > 0,
        'A brush stroke in manual fallback must create a local draft mask.');
      assert.equal(editedManualMask.aiMaskPixels, 0,
        'Manual drawing must not fabricate or overwrite an AI-generated mask.');
      const saveReviewButton = page.locator('[data-action="save-review"]');
      assert.equal(await saveReviewButton.isDisabled(), false,
        'The save action must be reachable after the synthetic bilateral images are reviewed.');
      const manualSaveResponsePromise = page.waitForResponse(phanHoi =>
        phanHoi.request().method() === 'POST' && new URL(phanHoi.url()).pathname === '/api/reviews/batch',
      { timeout: 30000 });
      await saveReviewButton.click();
      const manualSaveResponse = await manualSaveResponsePromise;
      assert.equal(manualSaveResponse.status(), 200, await manualSaveResponse.text());
      const savedBody = manualSaveResponse.request().postDataJSON();
      assert.ok(savedBody.reviews.every(row => row.prediction_id === null && row.doctor_action === 'MODIFIED'),
        'Manual review must be submitted without a prediction and never as an accepted AI result.');
      await waitForAppState(page, snapshot => !snapshot.busy && snapshot.dirty === false,
        { timeout: 15000, message: 'manual review save settled clean' });
      // Reload from the server: persistence is proven by the stored record, not browser state.
      const persisted = await page.evaluate(async (studyId) => {
        const { request } = await import('/static/app/api.js');
        const study = await request('/api/cases/' + studyId);
        return {
          status: study.status,
          revision: study.review_revision,
          images: study.images.map(anh => ({
            imageId: anh.image_id,
            side: anh.laterality,
            predictionId: anh.review?.prediction_id ?? null,
            resultSource: anh.review?.result_source ?? null,
            reviewStatus: anh.review?.review_status ?? null,
            doctorId: anh.review?.doctor_id ?? null,
            masked: Array.isArray(anh.review?.verified_mask_rle?.counts) &&
              anh.review.verified_mask_rle.counts.length > 1,
          })),
        };
      }, manualFallbackState.studyId);
      // Uploads also advance review_revision, so compare against what the save claimed.
      assert.equal(persisted.revision, savedBody.expected_revision + 1,
        'The manual save must advance the server review revision exactly once.');
      assert.equal(persisted.status, 'REVIEWED', 'A completed manual review of both sides must mark the case reviewed.');
      assert.ok(persisted.images.every(anh => anh.predictionId === null && anh.resultSource === 'MANUAL' &&
        anh.reviewStatus === 'COMPLETED' && anh.doctorId),
      'Reloaded reviews must be manual, completed, attributed, and carry no AI prediction.');
      const persistedRight = persisted.images.find(anh => anh.side === 'R');
      const persistedLeft = persisted.images.find(anh => anh.side === 'L');
      assert.equal(persistedRight.masked, true, 'The brushed right-side mask must persist.');
      assert.equal(persistedLeft.masked, false, 'The untouched left side must persist as an explicitly empty mask.');
      const manualFallbackEvidence = {
        status: 'MANUAL_REVIEW_PERSISTED',
        blocker: evidence.blocker,
        fallback: 'AI gated; both synthetic sides reviewed manually, right side brushed, saved and reloaded from server.',
        initialState: manualFallbackState,
        afterBrush: editedManualMask,
        manualReviewCapability: true,
        saveStatus: manualSaveResponse.status(),
        reviewApiWrites: manualReviewWrites,
        persisted,
        pageErrors,
        scope: 'synthetic-only disposable browser, server, and SQLite runtime; no patient data or clinical inference',
      };
      fs.writeFileSync(path.join(evidenceDir, 'doctor-workflow-manual-fallback.json'),
        JSON.stringify(manualFallbackEvidence, null, 2));
      await page.screenshot({ path: path.join(evidenceDir, 'doctor-workflow-manual-fallback.png'), fullPage: true });
      assert.deepEqual(pageErrors, [], 'Manual fallback must not cause browser exceptions.');
      console.log(JSON.stringify(manualFallbackEvidence));
      // Manual persistence above is verified; the AI-assisted journey below never ran.
      process.exitCode = 77; // BLOCKED by the model serving gate: not a PASS, not a code defect.
      return;
    }
    await page.waitForFunction(() => location.hash.startsWith('#viewer/'), null, { timeout: 120000 });
    await waitForAppState(page, snapshot => !snapshot.busy && snapshot.case?.images?.length === 2 &&
      snapshot.case.images.every(anh => anh.prediction_id), { timeout: 120000, message: 'live inference completion' });
    await page.waitForFunction(() => {
      const selector = document.querySelector('#viewerImageSelect');
      return selector?.options.length === 2 && !selector.disabled &&
        document.querySelector('#sideLabel')?.textContent.startsWith('Buồng trứng');
    }, null, { timeout: 30000 });
    const initialCase = await page.evaluate(async () => {
      const { state } = await import('/static/app/state.js');
      return {
        studyId: state.case.study_id,
        patientCode: state.case.patient_id,
        imageCount: state.case.images.length,
      };
    });
    assert.equal(initialCase.patientCode, null,
      'Synthetic demo selections are local fixtures and must not be persisted as patient identities.');
    assert.equal(initialCase.imageCount, 2);

    const danhSachMaAnh = await page.evaluate(async () => {
      const { state } = await import('/static/app/state.js');
      return state.case.images.map(anh => ({ imageId: anh.image_id, side: anh.laterality }));
    });
    assert.equal(danhSachMaAnh.length, 2);
    const initialSelection = await page.evaluate(async () => {
      const { state } = await import('/static/app/state.js');
      const maAnh = document.querySelector('#viewerImageSelect')?.value;
      const anh = state.case?.images?.find(candidate => candidate.image_id === maAnh);
      return { imageId: maAnh, side: state.side, laterality: anh?.laterality, seen: anh?.seen };
    });
    assert.equal(initialSelection.side, initialSelection.laterality,
      `Initial image selector and laterality must agree: ${JSON.stringify(initialSelection)}`);
    assert.equal(initialSelection.seen, true,
      'The initially displayed synthetic image must be marked as viewed.');
    const otherImage = danhSachMaAnh.find(anh => anh.imageId !== initialSelection.imageId);
    assert.ok(otherImage, 'The synthetic case must expose a second image for review.');
    await page.locator('#viewerImageSelect').selectOption(otherImage.imageId);
    await waitForAppState(page, snapshot => {
      const anh = snapshot.case?.images?.find(candidate => candidate.image_id === otherImage.imageId);
      const expectedLabel = otherImage.side === 'L' ? 'Buồng trứng trái' : 'Buồng trứng phải';
      return snapshot.side === otherImage.side && anh?.seen === true &&
        snapshot.dom.selected_image_id === otherImage.imageId && !snapshot.dom.selector_disabled &&
        snapshot.dom.side_label?.startsWith(expectedLabel);
    }, { timeout: 30000, stableMs: 100, message: 'stable second-image selection' });
    await waitForAppState(page, snapshot => snapshot.editing?.caseId === initialCase.studyId &&
      snapshot.editing.allowed && !snapshot.busy && snapshot.case?.images?.every(anh => anh.seen) &&
      snapshot.dom.selector_disabled === false && snapshot.dom.save_review_disabled === false,
    { timeout: 30000, stableMs: 250, message: 'stable bilateral review readiness' });
    const overlayVisibility = page.locator('[data-action="overlay-visibility"]');
    const initialOverlayState = await overlayVisibility.getAttribute('aria-pressed');
    assert.ok(['true', 'false'].includes(initialOverlayState));
    await overlayVisibility.focus();
    assert.equal(await overlayVisibility.evaluate(element => document.activeElement === element), true,
      'Keyboard overlay control must receive focus before activation.');
    await overlayVisibility.press('Space');
    await page.waitForFunction(initial =>
      document.querySelector('[data-action="overlay-visibility"]')?.getAttribute('aria-pressed') !== initial,
    initialOverlayState);
    await overlayVisibility.press('Space');
    await page.waitForFunction(initial =>
      document.querySelector('[data-action="overlay-visibility"]')?.getAttribute('aria-pressed') === initial,
    initialOverlayState);
    await captureResponsive(page, evidenceDir, 'viewer');
    await page.setViewportSize({ width: 1440, height: 1000 });
    const saveButton = page.locator('[data-action=save-review]');
    const finalReviewState = await page.evaluate(async () => {
        const { state } = await import('/static/app/state.js');
        return {
          editing: state.editing,
          busy: state.busy,
          role: state.user?.role,
          caseStatus: state.case?.status,
          dirty: state.dirty,
          side: state.side,
          selectedImageId: document.querySelector('#viewerImageSelect')?.value,
          selectorDisabled: document.querySelector('#viewerImageSelect')?.disabled,
          images: state.case?.images?.map(anh => ({ imageId: anh.image_id, side: anh.laterality, seen: anh.seen })),
          saveButton: (() => {
            const button = document.querySelector('[data-action="save-review"]');
            return button && { disabled: button.disabled, hidden: button.hidden, display: getComputedStyle(button).display };
          })(),
        };
      });
    assert.equal(await saveButton.isEnabled(), true,
      `Saved RUO review must be available after viewing both synthetic sides and acquiring a lease: ${JSON.stringify(finalReviewState)}`);
    const saveResponsePromise = page.waitForResponse(phanHoi =>
      phanHoi.request().method() === 'POST' && new URL(phanHoi.url()).pathname === '/api/reviews/batch',
    );
    await saveButton.click();
    const saveResponse = await saveResponsePromise;
    assert.equal(saveResponse.status(), 200, await saveResponse.text());
    await waitForAppState(page, snapshot => !snapshot.busy &&
      snapshot.case?.images?.every(anh => anh.review_id),
    { timeout: 30000, stableMs: 100, message: 'persisted review revisions' });

    await page.locator('[data-action=report]').click();
    await page.waitForFunction(() => location.hash.startsWith('#report/'));
    await page.locator('#reportData .report').waitFor({ timeout: 20000 });
    const reportText = await page.locator('#reportData .report').innerText();
    assert.match(reportText, /CHẾ ĐỘ DEMO · DỮ LIỆU TỔNG HỢP/);
    assert.match(reportText, /THÔNG TIN NGHIÊN CỨU RUO/);
    assert.match(reportText, /Chỉ dùng cho nghiên cứu kỹ thuật/);
    assert.match(reportText, /Không phải kết quả chẩn đoán/);
    assert.equal(await page.locator('#reportData .report-synthetic-demo-banner').count(), 3);
    assert.equal(await page.locator('#reportData .patient-friendly-summary-panel').count(), 0);
    assert.match(reportText, /Chưa cấp/);
    assert.doesNotMatch(reportText, /DEMO-SYNTHETIC-DOCTOR-001/,
      'No fabricated patient identity may appear in the report.');
    await captureResponsive(page, evidenceDir, 'report', { shell: true });
    await page.setViewportSize({ width: 1440, height: 1000 });

    await page.locator('[data-action=print]').click();
    await page.waitForFunction(() => window.__printCalls === 1);
    const pdf = await page.pdf({ preferCSSPageSize: true, printBackground: true });
    const pdfPages = (pdf.toString('latin1').match(/\/Type\s*\/Page\b/g) || []).length;
    // Print uses the Vinmec form (#vinmecPage), styled as a one-page A4 report in report-preview.css.
    assert.equal(pdfPages, 1,
      `The Vinmec report must print on one A4 page; got ${pdfPages} (conclusion overflows to the next page).`);

    const doctorPages = ['cases', `case/${initialCase.studyId}`, 'profile', 'preferences', 'notifications', 'help'];
    for (const route of doctorPages) {
      await page.evaluate(nextRoute => { location.hash = `#${nextRoute}`; }, route);
      await page.locator('#page h1').first().waitFor({ state: 'visible', timeout: 15000 });
      await captureResponsive(page, evidenceDir, `doctor-${route.replace('/', '-')}`, { shell: true });
    }

    await page.locator('#accountMenu').click();
    await page.locator('[data-action=logout]').click();
    await page.locator('#googleSignInMount').waitFor();
    await signInWithGoogle(page, server.base, 'admin');
    await page.locator('#dashData .metrics').waitFor();
    await captureResponsive(page, evidenceDir, 'admin-dashboard', { shell: true });
    for (const route of ['admin', 'notifications', 'preferences', 'profile', 'help']) {
      await page.evaluate(nextRoute => { location.hash = `#${nextRoute}`; }, route);
      await page.locator('#page h1').first().waitFor({ state: 'visible', timeout: 15000 });
      await captureResponsive(page, evidenceDir, `admin-${route}`, { shell: true });
    }
    assert.deepEqual(pageErrors, []);
    console.log(JSON.stringify({
      status: 'PASS',
      scope: 'doctor login/intake/live inference/two-side review/RUO report plus admin route matrix on synthetic-only isolated API+SQLite',
      images: initialCase.imageCount,
      reviewStatus: 'persisted',
      pdfPages,
      doctorPages,
      adminPages: ['dashboard', 'admin', 'notifications', 'preferences', 'profile', 'help'],
      pageErrors: pageErrors.length,
    }));
  } finally {
    const isolatedRuntime = server.runtime;
    await server.close();
    assert.equal(fs.existsSync(isolatedRuntime), false,
      'The synthetic-only doctor E2E runtime must be removed after the isolated server stops.');
  }
}

main().catch(error => {
  console.error('[Doctor E2E Failed]', error.stack || error);
  process.exitCode = 1;
});
