// Live check: manual calibration more than 5% away from DICOM shows both values, lets the doctor choose,
// never blocks, and records the choice. Synthetic DICOM fixture (PixelSpacing 0.1 mm), isolated server and DB.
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
  const server = await startIsolatedBrowser();
  try {
    const fixtures = ensureSyntheticFixtures();
    const headers = { Authorization: 'Bearer ' + fixtureBearerToken(server, 'doctor') };
    const api = async (url, options = {}) => {
      const res = await fetch(server.base + url, { ...options, headers: { ...headers, ...options.headers } });
      const body = await res.json();
      assert.ok(res.ok, `${url}: ${res.status} ${JSON.stringify(body)}`);
      return body;
    };
    const study = await api('/api/cases', { method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': randomUUID() },
      body: JSON.stringify({ study_date: '2026-11-15', active_ovary_side: 'BOTH', patient_id: null }) });
    const id = study.study_id;
    const pageId = randomUUID();
    const lease = await api(`/api/workspace/cases/${id}/lease`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tab_id: randomUUID(), page_instance_id: pageId }) });
    const leaseHeaders = { 'X-Case-Lease-Token': lease.lease_token, 'X-Case-Page-Instance-Id': pageId };
    let revision = study.review_revision || 0;
    let leftImageId;
    for (const [side, file, type] of [['L', fixtures.dicom, 'application/dicom'], ['R', fixtures.right, 'image/png']]) {
      const form = new FormData();
      form.append('file', new Blob([fs.readFileSync(file)], { type }), path.basename(file));
      form.append('study_id', id); form.append('laterality', side);
      const image = await api('/api/upload', { method: 'POST', body: form, headers: { ...leaseHeaders,
        'Idempotency-Key': randomUUID(), 'X-Case-Expected-Revision': String(revision) } });
      revision = image.review_revision;
      if (side === 'L') leftImageId = image.image_id;
    }
    await api(`/api/workspace/cases/${id}/lease`, { method: 'DELETE', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lease_token: lease.lease_token, page_instance_id: pageId }) });
    const imageL = async () => (await api('/api/cases/' + id)).images.find(i => i.image_id === leftImageId);
    assert.equal((await imageL()).calibration_source, 'DICOM');
    assert.equal((await imageL()).pixel_spacing_mm, 0.1);

    const page = await server.browser.newPage({ viewport: { width: 1600, height: 1100 } });
    const errors = []; page.on('pageerror', error => errors.push(error.message));
    await signInWithGoogle(page, server.base);
    await page.goto(`${server.base}/#viewer/${id}`); await page.locator('#viewport').waitFor();
    await waitForAppState(page, s => s.editing?.allowed && !s.busy && s.dom.selected_image_id === leftImageId && !s.dom.selector_disabled,
      { message: 'left DICOM image selected and editable' });

    const calibrate = async (pixels, mm) => {
      await page.locator('[data-action=calibrate]').click();
      const khung = await page.locator('#viewport').boundingBox();
      await page.mouse.click(khung.x + khung.width * 0.45, khung.y + khung.height * 0.5);
      await page.mouse.click(khung.x + khung.width * 0.55, khung.y + khung.height * 0.5);
      await page.locator('#modal [name=pixels]').fill(String(pixels));
      await page.locator('#modal [name=mm]').fill(String(mm));
      await page.locator('#modal button[type=submit]').click();
    };
    const choose = async (value) => {
      const done = page.waitForResponse(r => new URL(r.url()).pathname.endsWith('/calibrate') && r.request().method() === 'POST');
      await page.locator(`#modal button[value=${value}]`).click();
      const response = await done; assert.equal(response.status(), 200, await response.text());
      await waitForAppState(page, s => !s.busy, { message: 'calibration settled' });
    };

    // 1. 15 mm over 100 px = 0.15 mm/pixel: 50% above DICOM -> warning with both values; keep the manual value.
    await calibrate(100, 15);
    await page.locator('#modal h2', { hasText: 'Tỷ lệ nhập tay lệch so với DICOM' }).waitFor();
    const warning = await page.locator('#modal').innerText();
    assert.match(warning, /50%/);
    assert.match(warning, /0\.1500 mm\/pixel/);
    assert.match(warning, /0\.1000 mm\/pixel/);
    await choose('MANUAL');
    let stored = await imageL();
    assert.equal(stored.pixel_spacing_mm, 0.15);
    assert.equal(stored.calibration_source, 'manual_caliper');
    assert.equal(stored.dicom_pixel_spacing_mm, 0.1);
    assert.equal(stored.calibration_conflict.relative_difference_pct, 50);
    await page.waitForFunction(() => document.querySelector('#calibrationBadge')?.textContent.includes('lệch DICOM 50%'));

    // 2. Cancel is allowed and changes nothing.
    await calibrate(100, 13);
    await page.locator('#modal h2', { hasText: 'Tỷ lệ nhập tay lệch so với DICOM' }).waitFor();
    await page.locator('#modal .actions button[value=cancel]').click();
    assert.equal((await imageL()).pixel_spacing_mm, 0.15);

    // 3. 0.12 mm/pixel (20% off) -> the doctor picks the DICOM value; the server applies 0.1 from the file.
    await calibrate(100, 12);
    await page.locator('#modal h2', { hasText: 'Tỷ lệ nhập tay lệch so với DICOM' }).waitFor();
    await choose('DICOM');
    stored = await imageL();
    assert.equal(stored.pixel_spacing_mm, 0.1);
    assert.equal(stored.calibration_source, 'DICOM');
    assert.equal(stored.calibration_conflict, undefined);
    await page.waitForFunction(() => document.querySelector('#calibrationBadge')?.textContent === 'Đã hiệu chuẩn DICOM');

    // 4. The choices are recorded in the immutable audit log.
    const audits = JSON.parse(execFileSync(path.resolve('.venv/Scripts/python.exe'), ['-c', [
      'import sys,json,sqlite3,tempfile',
      'from pathlib import Path',
      'root=Path(sys.stdin.read().strip()).resolve()',
      'assert root.is_relative_to(Path(tempfile.gettempdir()).resolve()) and root.name.startswith("ova-safety-e2e-")',
      'db=sqlite3.connect(root / "safety.sqlite3")',
      'print(json.dumps([json.loads(r[0]) for r in db.execute("SELECT details FROM audit_logs WHERE action_type=\'CALIBRATE_SPACING\' ORDER BY id")]))',
    ].join('\n')], { input: server.runtime }).toString());
    assert.deepEqual(audits.map(a => [a.chosen_source, a.choice_confirmed, a.calibration_conflict?.relative_difference_pct]),
      [['MANUAL', true, 50], ['DICOM', true, 20]]);
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({ status: 'PASS', scope: 'DICOM vs manual calibration conflict: warn, choose, cancel, persist, audit' }));
  } finally {
    await server.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
