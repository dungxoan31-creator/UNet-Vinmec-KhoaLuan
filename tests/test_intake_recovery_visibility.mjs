import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { chromium } from "playwright-core";

const css = fs.readFileSync(new URL("../frontend/css/workspace.css", import.meta.url), "utf8");
const chromePath = process.env.CHROME_PATH || [
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  path.join(process.env.LOCALAPPDATA || "", "ms-playwright/chromium-1248/chrome-win64/chrome.exe"),
  path.join(process.env.LOCALAPPDATA || "", "ms-playwright/chromium-1243/chrome-win64/chrome.exe"),
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
].find(candidate => fs.existsSync(candidate));

test("Visit is issued with the submitted images and retry reuses the same intake", async t => {
  const browser = await chromium.launch({ headless: true, executablePath: chromePath });
  t.after(() => browser.close());
  const page = await browser.newPage();
  const reservations = [];
  const transitions = [];
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('http://localhost/**', async route => {
    const url = new URL(route.request().url());
    if (url.pathname === '/api/cases') return route.fulfill({ json: {
      study_id: 'reserved-study', visit_no: '000090', exam_status: 'WAITING', review_revision: 0,
    } });
    if (url.pathname === '/api/cases/reserved-study/exam-status') {
      transitions.push(route.request().postDataJSON());
      return route.fulfill({ json: { study_id: 'reserved-study', exam_status: 'IN_PROGRESS', review_revision: 1 } });
    }
    if (url.pathname === '/api/intake/extract-metadata') return route.fulfill({ json: { metadata: {} } });
    if (url.pathname.endsWith('/lease')) return route.fulfill({ json: { granted: false, reason: 'test stop' } });
    if (url.pathname === '/api/intake/cases') {
      const request = route.request();
      const headers = request.headers();
      const boundary = headers['content-type'].split('boundary=')[1];
      const body = request.postDataBuffer().toString('latin1').split(boundary).join('<boundary>');
      reservations.push({ key: headers['idempotency-key'], body });
      if (reservations.length === 1) return route.abort('failed');
      return route.fulfill({ json: {
        study_id: 'reserved-study', visit_no: '000090',
        images: [{ image_id: 'left-image', laterality: 'L' }, { image_id: 'right-image', laterality: 'R' }],
      } });
    }
    if (url.pathname === '/') return route.fulfill({ contentType: 'text/html', body: '<div id="page"></div><div id="toasts"></div>' });
    const filename = path.resolve('.', '.' + url.pathname.replace(/^\/static\//, '/frontend/'));
    if (!filename.startsWith(path.resolve('frontend') + path.sep)) return route.abort();
    return route.fulfill({ contentType: 'text/javascript', body: fs.readFileSync(filename) });
  });
  await page.goto('http://localhost/');
  await page.evaluate(async () => {
    const { state } = await import('/frontend/app/state.js');
    state.user = { id: 'synthetic-doctor', role: 'DOCTOR' };
    state.capabilities = { synthetic_demo_mode: true };
    const { renderIntake } = await import('/frontend/app/intake.js');
    window.cleanupIntake = renderIntake(document.querySelector('#page'));
  });
  await page.locator('[data-select="0"]').click();
  assert.equal(await page.locator('[data-visit-no]').textContent(), "Chưa cấp");
  assert.equal(reservations.length, 0);
  assert.equal(transitions.length, 0);
  const files = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    const context = canvas.getContext("2d");
    return ["white", "black"].map(color => {
      context.fillStyle = color;
      context.fillRect(0, 0, canvas.width, canvas.height);
      return canvas.toDataURL("image/png").split(",")[1];
    });
  });
  for (const [index, side, name] of [[0, "L", "left"], [1, "R", "right"]]) {
    await page.locator(`[data-file=${side}]`).setInputFiles({
      name: `scan-${name}.png`, mimeType: "image/png", buffer: Buffer.from(files[index], "base64"),
    });
  }
  await page.locator("[data-action=start-reserved-exam]").waitFor({ state: "hidden" });
  await page.locator("#startSegmentationBtn").click();
  await page.locator('[data-action=retry-upload-error]').waitFor();
  assert.equal(await page.locator('[data-visit-no]').textContent(), "Chờ đối soát");
  assert.equal(await page.locator('[name=study-date]').isDisabled(), true);
  await page.locator('[data-action=retry-upload-error]').click();
  await page.waitForFunction(() => document.querySelector('[data-visit-no]')?.textContent === '000090');
  assert.equal(reservations.length, 2);
  assert.ok(reservations[0].key);
  assert.deepEqual(reservations[0], reservations[1], 'A retry must reuse the key and full multipart payload');
  assert.deepEqual(transitions, []);
  assert.equal(await page.locator('[data-visit-no]').getAttribute('aria-busy'), 'false');
  assert.deepEqual(errors, []);
});

test("settled intake recovery controls are visually hidden when hidden is set", async t => {
  assert.ok(chromePath, "A local Chromium-compatible browser is required for the CSS behavior test.");
  const browser = await chromium.launch({ headless: true, executablePath: chromePath });
  t.after(() => browser.close());

  const page = await browser.newPage();
  await page.setContent('<div id="intakeRecovery" class="actions intake-recovery" hidden><button>Retry</button></div><label class="field" data-unavailable-wrap hidden><select><option>Status</option></select></label>');
  await page.addStyleTag({ content: css });

  const recovery = await page.locator("#intakeRecovery").evaluate(element => ({
    hidden: element.hidden,
    display: getComputedStyle(element).display,
    width: element.getBoundingClientRect().width,
    height: element.getBoundingClientRect().height,
  }));

  assert.equal(recovery.hidden, true);
  assert.equal(recovery.display, "none", `hidden recovery row remains rendered: ${JSON.stringify(recovery)}`);
  assert.equal(recovery.width, 0);
  assert.equal(recovery.height, 0);
  const status = page.locator('[data-unavailable-wrap]');
  assert.equal(await status.isVisible(), false, 'status must be hidden before the checkbox is checked');
  await status.evaluate(el => { el.hidden = false; });
  assert.equal(await status.isVisible(), true);
  await status.evaluate(el => { el.hidden = true; });
  assert.equal(await status.isVisible(), false);
});

test("patient dialog saves demographics, hides PID creation and keeps status conditional", async t => {
  const browser = await chromium.launch({ headless: true, executablePath: chromePath });
  t.after(() => browser.close());
  const page = await browser.newPage();
  let saved;
  const study = { study_id: 'synthetic-study', visit_no: '000090', patient_directory_id: 'synthetic-directory',
    assignee_id: 'synthetic-doctor', exam_status: 'WAITING', review_revision: 0 };
  const row = { id: 'synthetic-directory', patient_code: 'INTERNAL-TEST', display_name: 'Synthetic Patient', birth_year: 1997,
    birth_date: '1997-06-28', nationality: 'VN', phone: '0900000000', gender: 'female', version: 1, responsible_doctor_id: 'synthetic-doctor',
    visit_no: '123456', received_by: 'Synthetic Doctor', received_at: '2026-11-13T02:00:00Z' };
  await page.route('http://localhost/**', async route => {
    const url = new URL(route.request().url());
    if (url.pathname === '/api/cases/synthetic-study') return route.fulfill({ json: study });
    if (url.pathname === '/api/cases/synthetic-study/exam-status') {
      study.exam_status = 'IN_PROGRESS';
      return route.fulfill({ json: study });
    }
    if (url.pathname === '/api/patient-directory/doctors') return route.fulfill({ json: [{ id: 'synthetic-doctor', full_name: 'Synthetic Doctor' }] });
    if (url.pathname.startsWith('/api/patient-directory')) {
      if (route.request().method() === 'POST') {
        saved = route.request().postDataJSON();
        return route.fulfill({ json: { ...row, ...saved, study_id: 'synthetic-study', assignment_revision: 0 } });
      }
      return route.fulfill({ json: { items: [row], total: 1 } });
    }
    if (url.pathname === '/') return route.fulfill({ contentType: 'text/html', body: '<div id="page"></div><dialog id="modal"></dialog><div id="toasts"></div>' });
    const filename = path.resolve('.', '.' + url.pathname.replace(/^\/static\//, '/frontend/'));
    if (!filename.startsWith(path.resolve('frontend') + path.sep)) return route.abort();
    return route.fulfill({ contentType: filename.endsWith('.css') ? 'text/css' : 'text/javascript', body: fs.readFileSync(filename) });
  });
  await page.goto('http://localhost/');
  await page.addStyleTag({ content: css });
  await page.evaluate(async () => {
    const { state } = await import('/frontend/app/state.js');
    state.user = { id: 'synthetic-doctor', role: 'DOCTOR' };
    state.capabilities = { synthetic_demo_mode: false };
    const { renderIntake } = await import('/frontend/app/intake.js');
    renderIntake(document.querySelector('#page'));
  });
  await page.waitForSelector('.intake-patient-list');
  assert.match(await page.locator('table').innerText(), /123456/);
  assert.match(await page.locator('table').innerText(), /Synthetic Doctor/);
  assert.equal(await page.locator('[data-delete-patient]').count(), 0);
  await page.locator('[data-action="start-exam"]').click();
  await page.locator('#modal [data-action="add-patient"]').click();
  await page.locator('#modal [name="display_name"]').waitFor();
  assert.equal(await page.locator('[name="patient_code"]').count(), 0);
  // A new record defaults to female (ovarian ultrasound specialty); the clinician can edit if needed.
  assert.equal(await page.locator('[name="gender"]').inputValue(), 'female');
  await page.locator('[name="gender"]').selectOption('female');
  await page.locator('[name="display_name"]').fill('Synthetic New Patient');
  await page.locator('[name="birth_date"]').fill('1997-06-28');
  await page.locator('[name="national_id"]').fill('000000000001');
  await page.locator('[name="phone"]').fill('0900000000');
  // Nationality has no workflow consumer, so the form must not collect it.
  assert.equal(await page.locator('[name="nationality"]').count(), 0);
  await page.locator('#modal button[type="submit"]').click();
  await page.waitForURL('**/#viewer/synthetic-study');
  await page.evaluate(async record => {
    const { renderExamIntake } = await import('/frontend/app/intake.js');
    renderExamIntake(document.querySelector('#page'), { ...record, exam_status: 'IN_PROGRESS' });
  }, study);
  await page.waitForSelector('[data-unavailable="L"]');
  assert.equal(saved.patient_code, undefined);
  assert.equal(saved.birth_date, '1997-06-28');
  assert.equal(saved.phone, '0900000000');
  assert.equal(saved.national_id, '000000000001');
  assert.equal(await page.locator('.intake-privacy').count(), 0);
  const status = page.locator('[data-unavailable-wrap="L"]');
  assert.equal(await status.isVisible(), false);
  await page.locator('[data-unavailable="L"]').check();
  assert.equal(await status.isVisible(), true);
  await page.locator('[data-unavailable="L"]').uncheck();
  assert.equal(await status.isVisible(), false);
});

test("patient search keeps every keystroke while directory requests are in flight", async t => {
  const browser = await chromium.launch({ headless: true, executablePath: chromePath });
  t.after(() => browser.close());
  const page = await browser.newPage();
  const searches = [];
  await page.route('http://localhost/**', async route => {
    const url = new URL(route.request().url());
    if (url.pathname.startsWith('/api/patient-directory')) {
      searches.push(route.request().postDataJSON()?.search_text ?? null);
      await new Promise(resolve => setTimeout(resolve, 300)); // slower than the typing cadence
      return route.fulfill({ json: { items: [], total: 0 } });
    }
    if (url.pathname === '/') return route.fulfill({ contentType: 'text/html', body: '<div id="page"></div><dialog id="modal"></dialog><div id="toasts"></div>' });
    const filename = path.resolve('.', '.' + url.pathname.replace(/^\/static\//, '/frontend/'));
    if (!filename.startsWith(path.resolve('frontend') + path.sep)) return route.abort();
    return route.fulfill({ contentType: 'text/javascript', body: fs.readFileSync(filename) });
  });
  await page.goto('http://localhost/');
  await page.evaluate(async () => {
    const { state } = await import('/frontend/app/state.js');
    state.user = { id: 'synthetic-doctor', role: 'DOCTOR' };
    state.capabilities = { synthetic_demo_mode: false };
    const { renderIntake } = await import('/frontend/app/intake.js');
    renderIntake(document.querySelector('#page'));
  });
  await page.waitForSelector('#patientSearch');
  const typed = 'Seed Bệnh Nhân 12';
  await page.locator('#patientSearch').pressSequentially(typed, { delay: 120 });
  await page.waitForFunction(() => !document.querySelector('#page .banner.info')?.textContent.includes('Đang tải'));
  await page.waitForTimeout(800);
  assert.equal(await page.locator('#patientSearch').inputValue(), typed);
  assert.equal(searches.at(-1), typed, `last directory request searched ${JSON.stringify(searches.at(-1))}`);
});
