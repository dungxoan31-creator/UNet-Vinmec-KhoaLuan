/* Real Google fixture sessions, API, UI and database; isolated synthetic runtime. */
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const { execFileSync } = require('node:child_process');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { signInWithGoogle, fixtureBearerToken } = require('./helpers/google_auth_e2e.cjs');

async function main() {
  const server = await startIsolatedBrowser();
  const evidence = [];
  try {
    const python = process.env.PYTHON || path.resolve('.venv/Scripts/python.exe');
    execFileSync(python, ['-c', `
from pathlib import Path
from PIL import Image
from backend.db.database import SessionLocal, UserModel, UserRoleGrantModel, PatientDirectoryModel, StudyModel, ImageModel
import os
runtime = Path(os.environ['APP_DATA_DIR']).resolve()
assert runtime.name.startswith('ova-safety-e2e-')
with SessionLocal() as db:
    a = db.get(UserModel, 'e2e-doctor-user')
    b = UserModel(id='e2e-doctor-b-user', username='doctor-b', full_name='Bác sĩ Tổng hợp B',
        email='doctor-b@example.test', email_verified=True, google_subject='e2e-doctor-b-subject',
        facility_id=a.facility_id, role='DOCTOR', is_active=True)
    db.add(b)
    db.flush()
    db.add(UserRoleGrantModel(user_id=b.id, role='DOCTOR'))
    for key, status in [('pending', 'ANALYZED'), ('completed', 'LOCKED')]:
        p = PatientDirectoryModel(id='assignment-'+key, display_name='Synthetic '+key,
            facility_id=a.facility_id, received_by_id=a.id, birth_year=1990, birth_date='1990-01-01',
            phone='0900000000', gender='female', national_id_hmac='synthetic-fixture-only')
        db.add(p)
        db.flush()
        s = StudyModel(id='assignment-study-'+key, patient_directory_id=p.id, facility_id=a.facility_id,
            assignee_id=a.id, study_date='2026-11-15', status=status, ovary_side='LEFT')
        db.add(s)
        db.flush()
        for index in range(2):
            image_path = runtime / 'uploads' / f'assignment-{key}-{index}.png'
            Image.new('L', (128, 128), 80+index*30).save(image_path)
            db.add(ImageModel(id=f'assignment-image-{key}-{index}', study_id=s.id,
                filename=image_path.name, raw_path=str(image_path), width=128, height=128, laterality='L'))
    db.commit()
`], { env: { ...process.env, DATABASE_URL: '', APP_DATA_DIR: server.runtime,
      APP_DB_PATH: path.join(server.runtime, 'safety.sqlite3') } });
    const a = await server.browser.newPage();
    const b = await server.browser.newPage();
    for (const page of [a, b]) page.on('pageerror', error => console.error('Browser error:', error.message));
    await signInWithGoogle(a, server.base, 'doctor');
    await signInWithGoogle(b, server.base, 'doctor_b');
    const intake = async page => {
      await page.goto(`${server.base}/#intake`);
      await page.locator('.intake-patient-list').waitFor();
    };
    const row = page => page.locator('tr').filter({ hasText: 'Synthetic pending' });
    await intake(a);
    assert.equal(await row(a).locator('[data-select]').count(), 1);
    await intake(b);
    assert.equal(await row(b).locator('[data-select]').count(), 0);
    assert.match(await row(b).locator('[data-view-case]').innerText(), /Xem hồ sơ/);
    evidence.push('Assigned select and non-assigned read-only actions');
    await row(a).locator('[data-select]').click();
    await a.waitForFunction(async () => (await import('/static/app/state.js')).state.editing?.allowed === true);
    const stale = await a.evaluate(async () => ({ ...(await import('/static/app/state.js')).state.editing }));
    await row(b).locator('[data-edit-patient]').click();
    const select = b.locator('#modal select[name=responsible_doctor_id]');
    assert.equal(await select.locator('option[value="e2e-doctor-user"]').count(), 0);
    await select.selectOption('e2e-doctor-b-user');
    await b.locator('#modal button[type=submit]').click();
    await b.locator('#modal [data-patient-error]:not([hidden])').waitFor();
    assert.match(await b.locator('#modal [data-patient-error]').innerText(), /phiên chỉnh sửa/);
    evidence.push('Active edit lease prevents takeover');
    // Keep A's old page and token but expire its lease as a synthetic clock fixture.
    execFileSync(python, ['-c', `
from backend.db.database import SessionLocal, CaseLeaseModel
from datetime import datetime
with SessionLocal() as db:
    db.get(CaseLeaseModel, 'assignment-study-pending').expires_at = datetime(2000,1,1)
    db.commit()
`], { env: { ...process.env, DATABASE_URL: '', APP_DATA_DIR: server.runtime,
      APP_DB_PATH: path.join(server.runtime, 'safety.sqlite3') } });
    await b.locator('#modal button[type=submit]').click();
    await b.locator('#modal').waitFor({ state: 'hidden' });
    await row(b).locator('[data-select]').waitFor();
    assert.match(await row(b).locator('.intake-doctor').innerText(), /Tổng hợp B/);
    evidence.push('Explicit Sửa → own account → Lưu thay đổi persists assignment and refreshes actions');
    const rejected = await a.evaluate(async old => {
      const { request } = await import('/static/app/api.js');
      try {
        await request('/api/cases/assignment-study-pending/images/assignment-image-pending-0/manual-mask-drafts', {
          method: 'POST', body: { request_id: crypto.randomUUID(), expected_revision: 0,
            lease_token: old.leaseToken, page_instance_id: old.pageInstanceId,
            provenance: 'MANUAL_NO_AI', mask_rle: { shape: [512,512], first_val: 0, counts: [262144] } },
        });
        return 200;
      } catch (error) { return error.status; }
    }, stale);
    assert.equal(rejected, 403);
    await a.waitForFunction(async () => (await import('/static/app/state.js')).state.editing?.allowed === false);
    evidence.push('Previous owner stale mask save rejected; workspace transitions to read-only');
    await intake(a);
    assert.equal(await row(a).locator('[data-select]').count(), 0);
    await row(a).locator('[data-view-case]').click();
    await a.locator('.viewer-head').waitFor({ state: 'visible' });
    await a.waitForFunction(async () => (await import('/static/app/state.js')).state.editing?.allowed === false);
    await b.reload();
    await b.locator('.intake-patient-list').waitFor();
    assert.equal(await row(b).locator('[data-select]').count(), 1);
    await row(b).locator('[data-select]').click();
    await b.waitForFunction(async () => (await import('/static/app/state.js')).state.editing?.allowed === true);
    await intake(a);
    await a.locator('tr').filter({ hasText: 'Synthetic completed' }).locator('[data-view-case]').click();
    await a.locator('.viewer-head').waitFor({ state: 'visible' });
    await a.waitForFunction(async () => (await import('/static/app/state.js')).state.editing?.allowed === false);
    evidence.push('Refresh retains ownership; previous physician reads; completed results remain read-only');
    const admin = await server.browser.newPage();
    await signInWithGoogle(admin, server.base, 'admin');
    await admin.goto(`${server.base}/#preferences`);
    await admin.locator('#activeContext').selectOption('admin');
    await admin.goto(`${server.base}/#admin/cases`);
    await admin.locator('#metadataRows [data-assign-case="assignment-study-completed"]').waitFor();
    await admin.locator('#metadataRows [data-assign-case="assignment-study-completed"]').click();
    await admin.locator('#modal select[name=responsible_doctor_id]').selectOption('e2e-doctor-b-user');
    await admin.locator('#modal button[type=submit]').click();
    await admin.locator('#modal').waitFor({ state: 'hidden' });
    const token = fixtureBearerToken(server, 'admin');
    const response = await admin.request.get(`${server.base}/api/cases/assignment-study-completed`,
      { headers: { Authorization: `Bearer ${token}` } });
    assert.equal(response.status(), 200);
    const finalized = await admin.request.get(`${server.base}/api/cases/assignment-study-completed`,
      { headers: { Authorization: `Bearer ${token}` } });
    const finalCase = await finalized.json();
    assert.equal(finalCase.status, 'LOCKED');
    assert.equal(finalCase.assignee_id, 'e2e-doctor-b-user');
    await admin.locator('tr').filter({ has: admin.locator('[data-assign-case="assignment-study-completed"]') }).getByRole('link', {name:'Xem hồ sơ'}).click();
    await admin.locator('.viewer-head').waitFor({state:'visible'});
    await admin.locator('#viewerImageSelect option').nth(1).waitFor({state:'attached'});
    assert.equal(await admin.locator('#viewerImageSelect').isEnabled(), true);
    await admin.locator('#viewerImageSelect').selectOption('assignment-image-completed-1');
    evidence.push('Administrator opens and reassigns a completed encounter without reopening it');
    fs.writeFileSync('artifacts/physician-assignment-e2e.json', JSON.stringify({ passed: true, workflows: evidence }, null, 2));
    console.log(JSON.stringify({ passed: true, workflows: evidence }, null, 2));
  } finally { await server.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
