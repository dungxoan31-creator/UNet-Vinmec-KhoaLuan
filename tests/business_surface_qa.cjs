const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const { randomUUID } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { after, before, test } = require('node:test');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { seedBusinessSession } = require('./helpers/business_session.cjs');

const evidence = process.env.QA_EVIDENCE_DIR;
const excludedApiPath = route => (route.startsWith('/api/auth/') && route !== '/api/auth/users') ||
  route.startsWith('/api/admin/google/');
const surfaces = {
  doctor: ['dashboard', 'intake', 'cases', 'notifications', 'help', 'preferences', 'profile'],
  admin: ['reports', 'users', 'facilities', 'departments', 'cases', 'audit'].map(section => 'admin/' + section),
};
const viewports = [[1280, 720], [1366, 768], [1920, 1080], [2560, 1440]];
let server;

before(async () => {
  if (evidence) fs.mkdirSync(evidence, { recursive: true });
  server = await startIsolatedBrowser();
});
after(async () => { await server?.close(); });

async function inBrowser(id, actor, viewport, run) {
  const context = await server.browser.newContext({ viewport });
  const page = await context.newPage();
  const pageErrors = [];
  const consoleErrors = [];
  const network = [];
  const record = (request, outcome) => {
    const url = new URL(request.url());
    if (url.origin !== server.base || excludedApiPath(url.pathname)) return;
    if (!url.pathname.startsWith('/static/')) {
      network.push({ method: request.method(), path: url.pathname, outcome, durationMs: request.timing().responseEnd });
    }
  };
  page.on('pageerror', error => pageErrors.push(error.message));
  page.on('console', message => { if (message.type() === 'error') consoleErrors.push(message.text()); });
  page.on('requestfinished', async request => record(request, (await request.response())?.status()));
  page.on('requestfailed', request => record(request, request.failure()?.errorText));
  await context.tracing.start({ screenshots: true, snapshots: true });
  let failure;
  try {
    const headers = await seedBusinessSession(context, server, actor);
    return await run(page, { headers, network, pageErrors });
  } catch (error) {
    failure = error;
    if (evidence) await page.screenshot({ path: path.join(evidence, id + '.png'), fullPage: true });
    throw error;
  } finally {
    if (evidence) {
      fs.writeFileSync(path.join(evidence, id + '-network.json'), JSON.stringify({ network, pageErrors, consoleErrors }, null, 2));
    }
    try {
      await context.tracing.stop(failure && evidence ? { path: path.join(evidence, id + '.zip') } : {});
    } finally {
      await context.close();
    }
  }
}

async function navigate(page, route) {
  await page.goto(server.base + '/#' + route);
  const main = page.locator('#page');
  await main.locator(':scope > *').first().waitFor();
  await main.locator('.skeletons').first().waitFor({ state: 'hidden' });
  return main;
}

async function inventory(page) {
  return page.evaluate(() => {
    const selector = 'a[href],button,input,select,textarea,summary,dialog,canvas,table,tr,[role],[tabindex],[contenteditable],[draggable=true],[data-action],[onclick],[onkeydown],[title]';
    const seen = new Map();
    return [...document.querySelectorAll(selector)].filter(node =>
      !node.closest('[data-action=logout], [href="#login"], [href="#expired"]') &&
      node.getAttribute('type') !== 'hidden' &&
      node.getAttribute('aria-hidden') !== 'true' &&
      node.getClientRects().length && getComputedStyle(node).visibility === 'visible').map(node => {
      const kind = node.getAttribute('role') || node.tagName.toLowerCase();
      const key = node.id || node.getAttribute('data-action') || node.getAttribute('name')
        || node.getAttribute('href') || node.getAttribute('aria-label') || node.getAttribute('title') || kind;
      const base = kind + ':' + key;
      const number = (seen.get(base) || 0) + 1;
      seen.set(base, number);
      return {
        id: base + ':' + number, kind,
        label: (node.getAttribute('aria-label') || node.innerText || '').trim().slice(0, 120),
        disabled: node.matches(':disabled,[aria-disabled=true]'),
      };
    });
  });
}

for (const [actor, routes] of Object.entries(surfaces)) {
  for (const route of routes) {
    for (const [width, height] of viewports) {
      const id = `TC-UI-${actor}-${route.replace('/', '-')}-${width}`;
      test(id, () => inBrowser(id, actor, { width, height }, async (page, signals) => {
        const main = await navigate(page, route);
        const controls = await inventory(page);
        const metrics = await page.evaluate(() => ({
          width: document.documentElement.clientWidth,
          scrollWidth: document.documentElement.scrollWidth,
          navigation: performance.getEntriesByType('navigation')[0]?.domContentLoadedEventEnd,
        }));
        if (evidence) fs.writeFileSync(path.join(evidence, id + '-dom.json'),
          JSON.stringify({ id, actor, route, width, height, controls, metrics }, null, 2));
        assert.equal(new URL(page.url()).hash, '#' + route);
        assert.equal(await main.getByRole('heading', { level: 1 }).count(), 1);
        assert.equal(await main.locator('.banner.danger').count(), 0, await main.innerText());
        assert.ok(metrics.scrollWidth <= metrics.width + 1, JSON.stringify(metrics));
        assert.deepEqual(signals.pageErrors, []);
      }));
    }
  }
}

test('TC-FORM-preferences-persist-after-reload', () => inBrowser(
  'TC-FORM-preferences-persist-after-reload', 'doctor', { width: 1366, height: 768 }, async page => {
    const form = await navigate(page, 'preferences');
    await form.getByLabel('Giao diện').selectOption('dark');
    await form.getByLabel('Ngôn ngữ').selectOption('en');
    await form.getByLabel('Bố cục viewer').selectOption('side');
    await form.getByRole('button', { name: 'Lưu tùy chọn' }).click();
    await page.getByText('Đã lưu tùy chọn.').waitFor();
    await page.reload();
    await form.getByLabel('Giao diện').waitFor();
    assert.equal(await form.getByLabel('Giao diện').inputValue(), 'dark');
    assert.equal(await form.getByLabel('Ngôn ngữ').inputValue(), 'en');
    assert.equal(await form.getByLabel('Bố cục viewer').inputValue(), 'side');
  }));

test('TC-FORM-feedback-required-and-escape', () => inBrowser(
  'TC-FORM-feedback-required-and-escape', 'doctor', { width: 1280, height: 720 }, async page => {
    const main = await navigate(page, 'help');
    await main.getByRole('button', { name: 'Gửi góp ý' }).click();
    const dialog = page.getByRole('dialog');
    const send = dialog.getByRole('button', { name: 'Gửi góp ý' });
    await send.click();
    assert.deepEqual(await dialog.locator(':invalid').evaluateAll(nodes =>
      nodes.filter(node => node.matches('input, textarea')).map(node => node.name)), ['title', 'message']);
    assert.equal(await dialog.isVisible(), true);
    await page.keyboard.press('Escape');
    await dialog.waitFor({ state: 'hidden' });
    await main.getByRole('button', { name: 'Gửi góp ý' }).click();
    assert.equal(await dialog.getByLabel('Tiêu đề').inputValue(), '');
    assert.equal(await dialog.getByLabel('Mô tả').inputValue(), '');
  }));

test('TC-API-admin-department-read-with-valid-business-roles', async () => {
  for (const [actor, expected] of [['doctor', 403], ['admin', 200]]) {
    await inBrowser('TC-API-admin-departments-' + actor, actor, { width: 1280, height: 720 }, async page => {
      const response = await page.request.get(server.base + '/api/admin/departments');
      const body = await response.json();
      assert.equal(response.status(), expected, JSON.stringify(body));
      if (actor === 'admin') {
        assert.ok(Array.isArray(body));
        for (const row of body) {
          for (const key of ['id', 'name', 'facility_id']) assert.equal(typeof row[key], 'string');
        }
      } else {
        assert.equal(typeof body.detail, 'string');
        assert.equal(Object.hasOwn(body, 'items'), false);
      }
    });
  }
});

test('TC-FLOW-worklist-filter-sort-and-view', () => inBrowser(
  'TC-FLOW-worklist-filter-sort-and-view', 'doctor', { width: 1366, height: 768 }, async (page, { headers }) => {
    const dates = ['2026-11-15', '2026-11-17'];
    const studies = [];
    for (const date of dates) {
      const response = await page.request.post(server.base + '/api/cases', {
        headers: { ...headers, 'Idempotency-Key': randomUUID() },
        data: { study_date: date, active_ovary_side: 'LEFT' },
      });
      assert.equal(response.status(), 200, await response.text());
      studies.push(await response.json());
    }
    const main = await navigate(page, 'cases');
    const rows = main.locator('[data-exam-row]');
    const ids = studies.map(study => study.study_id);
    const visibleIds = () => rows.evaluateAll(nodes => nodes.map(node => node.dataset.examRow));
    const table = main.getByRole('button', { name: 'Dạng bảng' });
    const grid = main.getByRole('button', { name: 'Dạng lưới' });
    assert.equal(await table.getAttribute('aria-pressed'), 'true');
    await grid.click();
    assert.equal(await grid.getAttribute('aria-pressed'), 'true');
    assert.deepEqual((await visibleIds()).filter(id => ids.includes(id)).sort(), [...ids].sort());
    await table.click();
    assert.equal(await grid.getAttribute('aria-pressed'), 'false');
    const expected = main.locator('[data-sort=study_date]');
    for (const sorted of ['ascending', 'descending']) {
      const ready = page.waitForResponse(response => new URL(response.url()).pathname === '/api/workspace/cases/search');
      await expected.click();
      assert.equal((await ready).status(), 200);
      await main.locator('th[aria-sort=' + sorted + '] [data-sort=study_date]').waitFor();
      assert.deepEqual((await visibleIds()).filter(id => ids.includes(id)), sorted === 'ascending' ? ids : ids.toReversed());
    }
    const response = page.waitForResponse(item => new URL(item.url()).pathname === '/api/workspace/cases/search' &&
      item.request().postDataJSON()?.date === dates[0]);
    await main.getByLabel('Ngày khám', { exact: true }).fill(dates[0]);
    const filtered = await response;
    assert.equal(filtered.status(), 200);
    assert.deepEqual((await filtered.json()).items.map(item => item.study_id), [ids[0]]);
    await main.locator('[data-exam-row="' + ids[1] + '"]').waitFor({ state: 'hidden' });
    assert.deepEqual(await visibleIds(), [ids[0]]);
    await main.getByRole('checkbox', { name: 'Tự làm mới mỗi phút' }).uncheck();
    assert.equal(await main.getByRole('checkbox', { name: 'Tự làm mới mỗi phút' }).isChecked(), false);
  }));

function readTestDatabase(script, ...args) {
  const python = process.env.PYTHON || path.resolve(__dirname, '..',
    process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
  return JSON.parse(execFileSync(python, ['-B', '-c', `
import json, sqlite3, sys
from pathlib import Path
with sqlite3.connect(Path(sys.argv[1]).resolve(strict=True).as_uri() + "?mode=ro", uri=True) as db:
    db.execute("PRAGMA query_only=ON")
${script.trim().split('\n').map(line => '    ' + line).join('\n')}
`, path.join(server.runtime, 'safety.sqlite3'), ...args], { encoding: 'utf8' }));
}

test('TC-SAFE-intake-same-name-retains-the-selected-patient', () => inBrowser(
  'TC-SAFE-intake-same-name-retains-the-selected-patient', 'doctor', { width: 1366, height: 768 },
  async (page, { headers }) => {
    const directory = server.base + '/api/patient-directory';
    const name = 'Đặng Thị Ánh Tổng Hợp';
    const firstProfile = { display_name: name, gender: 'female', birth_date: '1994-03-15',
      national_id: '001234569999', phone: '0900001234' };
    const secondProfile = { ...firstProfile, birth_date: '1994-09-22',
      national_id: '001234569998', phone: '0900001235' };
    const seed = async data => {
      const response = await page.request.post(directory, { headers, data });
      assert.equal(response.status(), 201, await response.text());
      const patient = await response.json();
      assert.equal(patient.display_name, name);
      assert.equal(Object.hasOwn(patient, 'national_id'), false);
      return patient;
    };
    const first = await seed(firstProfile);
    const second = await seed(secondProfile);
    assert.notEqual(first.id, second.id);
    assert.notEqual(first.patient_code, second.patient_code);
    const duplicate = await page.request.post(directory, { headers, data: firstProfile });
    assert.equal(duplicate.status(), 409, await duplicate.text());
    const malformed = await page.request.post(directory, { headers, data: { ...secondProfile, birth_date: '2026-02-30' } });
    assert.equal(malformed.status(), 422, await malformed.text());
    const saved = readTestDatabase(`
rows = db.execute("SELECT benh_nhan_id, ten_hien_thi, ngay_sinh FROM benh_nhan WHERE ten_hien_thi = ? ORDER BY ngay_sinh", (sys.argv[2],)).fetchall()
print(json.dumps(rows))
`, name);
    assert.deepEqual(saved, [[first.id, name, firstProfile.birth_date], [second.id, name, secondProfile.birth_date]]);

    const main = await navigate(page, 'intake');
    await main.locator('[data-action=start-exam]').click();
    const dialog = page.getByRole('dialog');
    await dialog.locator('[data-action=existing-patient]').click();
    const search = dialog.locator('[name=intake_search]');
    const card = id => dialog.locator(`[data-select-patient="${id}"]`);
    await search.fill('Dang Thi Anh Tong Hop');
    await card(first.id).waitFor();
    await card(second.id).waitFor();
    assert.match(await card(first.id).innerText(), /15\/03\/1994/);
    assert.match(await card(second.id).innerText(), /22\/09\/1994/);
    await search.fill(firstProfile.national_id);
    await dialog.getByText('1 hồ sơ phù hợp.', { exact: true }).waitFor();
    assert.equal(await card(second.id).count(), 0);
    await search.fill(second.patient_code);
    await card(second.id).waitFor();
    const selected = page.waitForResponse(response =>
      new URL(response.url()).pathname === '/api/patient-directory/' + second.id);
    await card(second.id).click();
    const response = await selected;
    assert.equal(response.status(), 200);
    assert.equal((await response.json()).id, second.id);
    await dialog.getByText('Chọn ca khám', { exact: true }).waitFor();
    assert.match(await dialog.innerText(), /22\/09\/1994/);
  }));

test('TC-DB-isolated-sqlite-integrity-and-foreign-keys', () => {
  const result = readTestDatabase(`
print(json.dumps({
    "integrity": db.execute("PRAGMA integrity_check").fetchall(),
    "foreign_keys": db.execute("PRAGMA foreign_key_check").fetchall(),
    "objects": dict(db.execute("SELECT type, count(*) FROM sqlite_schema GROUP BY type"))
}))
`);
  if (evidence) fs.writeFileSync(path.join(evidence, 'TC-DB-isolated-sqlite.json'), JSON.stringify(result, null, 2));
  assert.deepEqual(result.integrity, [['ok']]);
  assert.deepEqual(result.foreign_keys, []);
});

test('TC-API-openapi-inventory', async () => {
  const response = await fetch(server.base + '/openapi.json');
  assert.equal(response.status, 200);
  const spec = await response.json();
  const inventory = Object.entries(spec.paths).flatMap(([route, methods]) =>
    excludedApiPath(route) || !/^\/(api\/|visits(?:\/|$))/.test(route) ? [] :
      Object.entries(methods).map(([method, operation]) => ({ route, method, ...operation })));
  assert.ok(inventory.some(entry => entry.route === '/api/cases/{study_id}/sign-off' && entry.method === 'post'));
  assert.ok(inventory.some(entry => entry.route === '/api/admin/departments' && entry.method === 'get'));
  if (evidence) fs.writeFileSync(path.join(evidence, 'openapi-business.json'), JSON.stringify(inventory, null, 2));
});

test('TC-PERF-worklist-refresh-and-response-samples', () => inBrowser(
  'TC-PERF-worklist-refresh-and-response-samples', 'doctor', { width: 1366, height: 768 }, async page => {
    const samples = [];
    const responseForWorklist = response => response.url() === server.base + '/api/workspace/cases/search' &&
      response.request().method() === 'POST';
    const main = await navigate(page, 'cases');
    const search = main.getByRole('searchbox', { name: 'Tìm ca' });
    const refresh = main.getByRole('button', { name: 'Làm mới' });
    await search.waitFor();
    for (let iteration = 0; iteration < 13; iteration++) {
      const start = performance.now();
      const ready = page.waitForResponse(responseForWorklist);
      await refresh.click();
      const response = await ready;
      assert.equal(response.status(), 200);
      assert.ok(Array.isArray((await response.json()).items));
      await main.locator('#caseResults .skeletons').waitFor({ state: 'hidden' });
      samples.push({ durationMs: performance.now() - start, warmup: iteration < 3 });
    }
    const measured = samples.filter(sample => !sample.warmup).map(sample => sample.durationMs).sort((a, b) => a - b);
    const percentile = value => measured[Math.ceil(value * measured.length) - 1];
    if (evidence) fs.writeFileSync(path.join(evidence, 'TC-PERF-worklist.json'), JSON.stringify({
      samples, p50Ms: percentile(0.5), p95Ms: percentile(0.95),
    }, null, 2));
  }));
