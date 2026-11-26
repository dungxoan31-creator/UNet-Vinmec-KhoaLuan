import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { state } from '../frontend/app/state.js';
import { clinicalFacilityHeader, bindClinicalFacilityHeader } from '../frontend/app/clinical-facility.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const thuMucGoc = path.resolve(__dirname, '..');

test('header facility selector appears for clinical context (both global admin and doctors) and hides in admin context', () => {
  state.user = { id: 'admin', roles: ['ADMIN', 'DOCTOR'], is_global_admin: true };
  state.contextSelection = { userId: 'admin', context: 'doctor' };
  assert.match(clinicalFacilityHeader(), /headerFacility/);
  assert.doesNotMatch(clinicalFacilityHeader(), /<span>Cơ sở công tác<\/span>/);
  state.contextSelection.context = 'admin';
  assert.equal(clinicalFacilityHeader(), '');
  state.user = { id: 'doctor', roles: ['DOCTOR'], facility_id: 'FAC-A' };
  state.contextSelection = { userId: 'doctor', context: 'doctor' };
  assert.match(clinicalFacilityHeader(), /headerFacility/);
});

test('header facility selector for doctor is locked and shows the hospital followed by the department', async () => {
  state.user = { id: 'doctor-1', roles: ['DOCTOR'], facility_id: 'FAC-A', department: ' Khoa Chẩn đoán Hình ảnh & Sản Phụ khoa ' };
  state.contextSelection = { userId: 'doctor-1', context: 'doctor' };
  state.busy = false;
  state.dirty = false;
  const select = { value: '', disabled: false, innerHTML: '', title: '' }, status = {};
  const root = { isConnected: true, querySelector: key => key === '#headerFacility' ? select : status };
  const previousFetch = globalThis.fetch;
  const previousNavigator = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { onLine: true } });
  let patchCalled = false;
  globalThis.fetch = async (url, options = {}) => {
    if (options.method === 'PATCH') {
      patchCalled = true;
      return new Response(JSON.stringify({}), { status: 200 });
    }
    return new Response(JSON.stringify([
      { id: 'FAC-A', name: 'Bệnh viện ĐKQT Vinmec Times City' },
      { id: 'FAC-B', name: 'Bệnh viện ĐKQT Vinmec Central Park' },
      { id: 'FAC-CLOSED', name: 'Đã đóng', is_active: false },
    ]));
  };
  try {
    let reloads = 0;
    await bindClinicalFacilityHeader(root, () => { reloads++; });
    assert.equal(select.disabled, true, 'doctor select must be disabled');
    assert.equal(select.value, 'FAC-A');
    assert.match(select.innerHTML, /Vinmec Times City — Khoa Chẩn đoán Hình ảnh &amp; Sản Phụ khoa<\/option>/);
    assert.equal(select.title, 'Bệnh viện ĐKQT Vinmec Times City — Khoa Chẩn đoán Hình ảnh & Sản Phụ khoa — Cơ sở công tác (cố định)');
    assert.doesNotMatch(select.innerHTML, /Vinmec Central Park/, 'must not offer other facilities to choose');
    assert.doesNotMatch(select.innerHTML, /FAC-CLOSED/);
    assert.equal(select.onchange, undefined, 'doctor must not have onchange listener');
    assert.equal(patchCalled, false);
    assert.equal(reloads, 0);
  } finally {
    globalThis.fetch = previousFetch;
    if (previousNavigator) Object.defineProperty(globalThis, 'navigator', previousNavigator);
    else delete globalThis.navigator;
  }
});

test('header facility selector for unassigned doctor or network failure falls back safely and remains disabled', async () => {
  state.user = { id: 'doctor-unassigned', roles: ['DOCTOR'], facility_id: null, hospital: '' };
  state.contextSelection = { userId: 'doctor-unassigned', context: 'doctor' };
  const select = { value: '', disabled: false, innerHTML: '', title: '' }, status = {};
  const root = { isConnected: true, querySelector: key => key === '#headerFacility' ? select : status };
  const previousFetch = globalThis.fetch;
  const previousNavigator = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { onLine: true } });
  globalThis.fetch = async () => new Response(JSON.stringify([{ id: 'FAC-A', name: 'Cơ sở A' }]));
  try {
    await bindClinicalFacilityHeader(root, () => {});
    assert.equal(select.disabled, true);
    assert.match(select.innerHTML, /Chưa phân công cơ sở<\/option>/);

    // Network failure test with hospital fallback
    state.user = { id: 'doctor-offline', roles: ['DOCTOR'], facility_id: 'FAC-B', hospital: 'Vinmec Hạ Long', department: 'Khoa Sản' };
    state.contextSelection = { userId: 'doctor-offline', context: 'doctor' };
    select.disabled = false;
    select.innerHTML = '';
    globalThis.fetch = async () => { throw new Error('Network error'); };
    await bindClinicalFacilityHeader(root, () => {});
    assert.equal(select.disabled, true);
    assert.match(select.innerHTML, /Vinmec Hạ Long — Khoa Sản<\/option>/);
  } finally {
    globalThis.fetch = previousFetch;
    if (previousNavigator) Object.defineProperty(globalThis, 'navigator', previousNavigator);
    else delete globalThis.navigator;
  }
});

test('header supports repeated facility changes, rejects dirty/busy switches and recovers from save errors', async () => {
  state.user = { id: 'admin', roles: ['ADMIN', 'DOCTOR'], is_global_admin: true, facility_id: 'FAC-A' };
  state.contextSelection = { userId: 'admin', context: 'doctor' };
  state.busy = false;
  state.dirty = false;
  const select = { value: '', disabled: true, innerHTML: '' }, status = {};
  const root = { isConnected: true, querySelector: key => key === '#headerFacility' ? select : status };
  const previousFetch = globalThis.fetch;
  const previousNavigator = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { onLine: true } });
  const saved = [];
  let failSave = false, reloads = 0;
  globalThis.fetch = async (url, options) => {
    if (options.method === 'PATCH') {
      saved.push(JSON.parse(options.body).facility_id);
      return new Response(JSON.stringify(failSave ? { detail: 'Lưu thất bại' } : {}), { status: failSave ? 422 : 200 });
    }
    return new Response(JSON.stringify([
      { id: 'FAC-A', name: 'Cơ sở A' }, { id: 'FAC-B', name: 'Cơ sở B' },
      { id: 'FAC-CLOSED', name: 'Đã đóng', is_active: false },
    ]));
  };
  try {
    await bindClinicalFacilityHeader(root, () => { reloads++; });
    assert.equal(select.value, 'FAC-A');
    assert.equal(select.disabled, false);
    assert.doesNotMatch(select.innerHTML, /FAC-CLOSED/);
    for (const facilityId of ['FAC-B', 'FAC-A']) {
      select.value = facilityId;
      await select.onchange();
      assert.equal(state.user.facility_id, facilityId);
    }
    assert.equal(reloads, 2);
    for (const flag of ['dirty', 'busy']) {
      state[flag] = true;
      select.value = 'FAC-B';
      await select.onchange();
      assert.equal(select.value, 'FAC-A');
      assert.equal(saved.length, 2);
      state[flag] = false;
    }
    failSave = true;
    select.value = 'FAC-B';
    await select.onchange();
    assert.equal(state.user.facility_id, 'FAC-A');
    assert.equal(select.value, 'FAC-A');
    assert.equal(select.disabled, false);
    assert.equal(state.busy, false);
    assert.match(status.textContent, /Lưu thất bại/);
  } finally {
    state.busy = false;
    globalThis.fetch = previousFetch;
    if (previousNavigator) Object.defineProperty(globalThis, 'navigator', previousNavigator);
    else delete globalThis.navigator;
  }
});

test('header facility selector styling accommodates long hospital and department names without artificial truncation', () => {
  const css = fs.readFileSync(path.join(thuMucGoc, 'frontend/css/workstation-premium.css'), 'utf8');
  assert.match(css, /\.header-clinical-facility\s*\{[^}]*width:\s*fit-content/);
  assert.match(css, /\.header-clinical-facility select:disabled\s*\{[^}]*appearance:\s*none/);
  assert.match(css, /\.header-clinical-facility select\s*\{[^}]*text-overflow:\s*ellipsis/);
  assert.doesNotMatch(css, /width:\s*clamp\(360px,\s*38vw,\s*560px\)/, 'must not clamp facility width to 560px');
});
