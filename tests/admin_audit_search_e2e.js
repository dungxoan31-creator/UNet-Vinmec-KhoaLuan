// Audit search must find historical events whose actor_id is a user id,
// not only events stored by username. Real isolated server and database; no mocked responses.
const assert = require('node:assert/strict');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { signInWithGoogle } = require('./helpers/google_auth_e2e.cjs');

(async () => {
  const isolated = await startIsolatedBrowser();
  const { browser, base } = isolated;
  const page = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
  try {
    await signInWithGoogle(page, base, 'admin');
    const me = await page.evaluate(async () => {
      const { request } = await import('/static/app/api.js');
      return request('/api/auth/current-user');
    });
    const python = process.env.PYTHON || path.resolve('.venv/Scripts/python.exe');
    execFileSync(python, ['-B', '-c', `
from pathlib import Path
from backend.db.database import SessionLocal, AuditLogModel
import os
import sys

assert Path(os.environ['APP_DATA_DIR']).resolve().name.startswith('ova-safety-e2e-')
with SessionLocal() as db:
    db.add(AuditLogModel(entity_name='facility_settings', entity_id='synthetic-settings',
        action_type='SETTINGS_UPDATED', actor_id=sys.argv[1], details={'fields': ['unit']}))
    db.commit()
`, me.id], { env: { ...process.env, DATABASE_URL: '', APP_DATA_DIR: isolated.runtime,
      APP_DB_PATH: path.join(isolated.runtime, 'safety.sqlite3') } });
    assert.ok(me.full_name, 'isolated admin needs a display name');
    assert.ok(!me.id.toLowerCase().includes(me.full_name.toLowerCase()), 'name must not match the id by substring');

    await page.evaluate(() => { location.hash = '#admin/audit'; });
    const search = page.locator('input[name="q"]');
    await search.waitFor();
    const searched = page.waitForResponse((r) => r.url().includes('/api/admin/audit-events?') &&
      new URL(r.url()).searchParams.get('q') === me.full_name);
    await search.fill(me.full_name);
    const body = await (await searched).json();
    assert.ok(body.items.some((it) => it.action_type === 'SETTINGS_UPDATED' && it.actor_id === me.id),
      `search by "${me.full_name}" returned ${JSON.stringify(body.items.map((it) => [it.action_type, it.actor_id]))}`);
    await page.locator('#auditRows').getByText(me.full_name).first().waitFor();
    console.log('PASS admin audit search finds id-keyed events by full name');
  } finally {
    await isolated.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
