/* Real Google fixture sessions, API, UI and database; isolated synthetic runtime. */
const assert = require('node:assert/strict');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { signInWithGoogle } = require('./helpers/google_auth_e2e.cjs');

async function main() {
  const server = await startIsolatedBrowser();
  const evidence = [];
  try {
    const python = process.env.PYTHON || path.resolve('.venv/Scripts/python.exe');
    execFileSync(python, ['-c', `
from pathlib import Path
from PIL import Image
from backend.db.database import SessionLocal, UserModel, UserRoleGrantModel, PatientModel, StudyModel, ImageModel
import os
runtime = Path(os.environ['APP_DATA_DIR']).resolve()
assert runtime.name.startswith('ova-safety-e2e-')
with SessionLocal() as db:
    a = db.get(UserModel, 'e2e-doctor-user')
    b = UserModel(id='e2e-doctor-b-user', full_name='Bác sĩ Tổng hợp B',
        email='doctor-b@example.test', email_verified=True, google_subject='e2e-doctor-b-subject',
        facility_id=a.facility_id, role='DOCTOR', is_active=True)
    db.add(b)
    db.flush()
    db.add(UserRoleGrantModel(user_id=b.id, role='DOCTOR'))
    for key, status in [('pending', 'ANALYZED'), ('completed', 'LOCKED')]:
        p = PatientModel(id='assignment-'+key, display_name='Synthetic '+key,
            facility_id=a.facility_id, received_by_id=a.id, birth_date='1990-01-01',
            phone='0900000000', gender='female', national_id_hmac='synthetic-fixture-only')
        db.add(p)
        db.flush()
        s = StudyModel(id='assignment-study-'+key, patient_id=p.id, facility_id=a.facility_id,
            assignee_id=a.id, study_date='2026-11-15', status=status, ovary_side='LEFT',
            exam_status='COMPLETED' if key == 'completed' else 'WAITING')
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
    await b.goto(`${server.base}/#notifications`);
    await b.getByText('Thông báo về ca được phân công sẽ xuất hiện ở đây.').waitFor();
    const intake = async page => {
      await page.goto(`${server.base}/#intake`);
      await page.locator('.intake-patient-list').waitFor();
    };
    const row = page => page.locator('tr').filter({ hasText: 'Synthetic pending' });
    const pendingPath = '/api/cases/assignment-study-pending';
    const completedPath = '/api/cases/assignment-study-completed';
    const waitForLease = page => page.waitForFunction(async () =>
      (await import('/static/app/state.js')).state.editing?.allowed === true);

    await intake(a);
    await row(a).locator('[data-select]').click();
    await waitForLease(a);
    const stale = await a.evaluate(async () => ({ ...(await import('/static/app/state.js')).state.editing }));

    await intake(b);
    await b.locator('#intakeDoctorScope').selectOption('all');
    await row(b).locator('[data-view-patient]').click();
    await b.getByRole('heading', { name: 'Xem thông tin tiếp nhận' }).waitFor();
    assert.equal(await row(b).locator('[data-view-case], [data-select]').count(), 0);
    assert.equal((await b.request.get(server.base + pendingPath)).status(), 404);
    evidence.push('An unassigned physician can view intake demographics while clinical case access is denied');

    const admin = await server.browser.newPage();
    await signInWithGoogle(admin, server.base, 'admin');
    await admin.goto(`${server.base}/#preferences`);
    await admin.locator('#activeContext').selectOption('admin');
    await admin.goto(`${server.base}/#admin/cases`);
    const modal = admin.locator('#modal');
    const openAssignment = async studyId => {
      await admin.locator(`#metadataRows [data-assign-case="${studyId}"]`).click();
      await modal.locator('select[name=responsible_doctor_id]').selectOption('e2e-doctor-b-user');
    };
    await openAssignment('assignment-study-pending');
    await modal.locator('button[type=submit]').click();
    await modal.locator('[data-patient-error]:not([hidden])').waitFor();
    assert.match(await modal.locator('[data-patient-error]').innerText(), /đang được.*chỉnh sửa/);
    evidence.push('An active lease prevents an administrator from reassigning the examination');

    // Keep the stale page and token while expiring the synthetic lease.
    execFileSync(python, ['-c', `
from backend.db.database import SessionLocal, CaseLeaseModel
from datetime import datetime
with SessionLocal() as db:
    db.get(CaseLeaseModel, 'assignment-study-pending').expires_at = datetime(2000,1,1)
    db.commit()
`], { env: { ...process.env, DATABASE_URL: '', APP_DATA_DIR: server.runtime,
      APP_DB_PATH: path.join(server.runtime, 'safety.sqlite3') } });
    await modal.locator('button[type=submit]').click();
    await modal.waitFor({ state: 'hidden' });

    const rejected = await a.evaluate(async old => {
      const { request } = await import('/static/app/api.js');
      try {
        await request('/api/images/assignment-image-pending-0/calibrate?pixel_spacing_mm=0.4&calibration_source=MANUAL', {
          method: 'POST', headers: {
            'X-Case-Lease-Token': old.leaseToken,
            'X-Case-Page-Instance-Id': old.pageInstanceId,
            'X-Case-Expected-Revision': '0',
          },
        });
        return 200;
      } catch (error) { return error.status; }
    }, stale);
    assert.equal(rejected, 404);
    assert.equal((await a.request.get(server.base + pendingPath)).status(), 404);
    const reassigned = await b.request.get(server.base + pendingPath);
    assert.equal(reassigned.status(), 200);
    assert.equal((await reassigned.json()).assignee_id, 'e2e-doctor-b-user');

    await b.reload();
    await intake(b);
    await row(b).locator('[data-select]').click();
    await waitForLease(b);
    evidence.push('Administrator transfer revokes old read/write access and gives the selected physician a lease');

    await openAssignment('assignment-study-completed');
    await modal.locator('button[type=submit]').click();
    await modal.waitFor({ state: 'hidden' });
    const finalized = await b.request.get(server.base + completedPath);
    assert.equal(finalized.status(), 200);
    const finalCase = await finalized.json();
    assert.equal(finalCase.report_status, 'LOCKED');
    assert.equal(finalCase.exam_status, 'COMPLETED');
    assert.equal(finalCase.assignee_id, 'e2e-doctor-b-user');
    await b.goto(`${server.base}/#viewer/assignment-study-completed`);
    await b.locator('.viewer-head').waitFor();
    await b.locator('#viewerImageSelect option').nth(1).waitFor({ state: 'attached' });
    assert.equal(await b.locator('#viewerImageSelect').isEnabled(), true);
    assert.equal(await b.locator('[data-action=save-review]').isDisabled(), true);
    await b.locator('#viewerImageSelect').selectOption('assignment-image-completed-1');
    evidence.push('A locked completed examination remains read-only for the new owner and keeps both images');
    console.log(JSON.stringify({ passed: true, workflows: evidence }, null, 2));
  } finally { await server.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
