import test from 'node:test';
import assert from 'node:assert/strict';
import { state } from '../frontend/app/state.js';
import { needsClinicalFacility, renderClinicalFacility } from '../frontend/app/clinical-facility.js';

test('clinical pages require a workplace, while admin and shared pages remain available', () => {
  state.user = { id: 'admin', roles: ['ADMIN', 'DOCTOR'], is_global_admin: true };
  state.contextSelection = { userId: 'admin', context: 'doctor' };
  for (const route of ['dashboard', 'intake', 'cases', 'notifications'])
    assert.equal(needsClinicalFacility(route), true, route);
  // Dual-role admins supervise cases across the facility (strict_medical_ai §4), so case pages need no workplace.
  for (const route of ['admin', 'evaluation', 'profile', 'preferences', 'help', 'viewer', 'case', 'report'])
    assert.equal(needsClinicalFacility(route), false, route);
  state.user.facility_id = 'FAC-A';
  assert.equal(needsClinicalFacility('dashboard'), false);
  state.user.facility_id = null;
  state.contextSelection.context = 'admin';
  assert.equal(needsClinicalFacility('dashboard'), false);
  state.user = { id: 'doctor', roles: ['DOCTOR'], facility_id: null };
  assert.equal(needsClinicalFacility('dashboard'), false, 'ordinary doctors keep their existing flow');
});

test('global admin can choose an active workplace and retry a failed save', async () => {
  state.user = { id: 'admin', roles: ['ADMIN', 'DOCTOR'], is_global_admin: true };
  const nodes = {
    '#clinicalFacilityForm': {}, '#clinicalFacility': { value: 'FAC-A' },
    '#clinicalFacilityError': {},
    '#clinicalFacilityAdmin': {},
  };
  const root = { isConnected: true, innerHTML: '', querySelector: key => nodes[key] };
  const calls = [];
  let failSave = true, continued = 0;
  const previousFetch = globalThis.fetch;
  const previousNavigator = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { onLine: true } });
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options });
    if (options.method === 'PATCH')
      return new Response(JSON.stringify(failSave ? { detail: 'Không thể lưu' } : {}), { status: failSave ? 422 : 200 });
    return new Response(JSON.stringify([
      { id: 'FAC-A', name: 'Cơ sở A', is_active: true },
      { id: 'FAC-INACTIVE', name: 'Đã đóng', is_active: false },
    ]));
  };
  try {
    await renderClinicalFacility(root, () => { continued++; });
    assert.match(root.innerHTML, /Chọn cơ sở công tác/);
    assert.doesNotMatch(root.innerHTML, /FAC-INACTIVE|banner danger/);
    const submitter = { disabled: false };
    const event = { preventDefault() {}, submitter };
    await nodes['#clinicalFacilityForm'].onsubmit(event);
    assert.equal(state.user.facility_id, undefined);
    assert.equal(continued, 0);
    assert.match(nodes['#clinicalFacilityError'].textContent, /Không thể lưu/);
    assert.equal(submitter.disabled, false);
    failSave = false;
    await nodes['#clinicalFacilityForm'].onsubmit(event);
    assert.equal(state.user.facility_id, 'FAC-A');
    assert.equal(continued, 1);
    assert.equal(calls[1].url, '/api/admin/users/admin');
    assert.deepEqual(JSON.parse(calls[1].options.body), { facility_id: 'FAC-A' });
  } finally {
    globalThis.fetch = previousFetch;
    if (previousNavigator) Object.defineProperty(globalThis, 'navigator', previousNavigator);
    else delete globalThis.navigator;
  }
});

test('ordinary doctor without a workplace receives guidance without admin API calls', async () => {
  state.user = { id: 'doctor', roles: ['DOCTOR'] };
  const root = { innerHTML: '' };
  await renderClinicalFacility(root, () => assert.fail('must not continue'));
  assert.match(root.innerHTML, /liên hệ quản trị viên/);
  assert.doesNotMatch(root.innerHTML, /clinicalFacilityForm/);
});

test('empty facility list offers a return to administration; load errors can be retried', async () => {
  state.user = { id: 'admin', roles: ['ADMIN', 'DOCTOR'], is_global_admin: true };
  state.contextSelection = { userId: 'admin', context: 'doctor' };
  const nodes = { '#retry': {}, '#clinicalFacilityAdmin': {} };
  const root = { isConnected: true, innerHTML: '', querySelector: key => nodes[key] };
  const previousFetch = globalThis.fetch;
  const previousNavigator = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { onLine: true } });
  let failed = true;
  globalThis.fetch = async () => new Response(JSON.stringify(failed ? { detail: 'Tải cơ sở thất bại' } : []), { status: failed ? 503 : 200 });
  try {
    await renderClinicalFacility(root, () => assert.fail('must not continue'));
    assert.match(root.innerHTML, /Tải cơ sở thất bại/);
    failed = false;
    await nodes['#retry'].onclick();
    assert.match(root.innerHTML, /Chưa có cơ sở y tế đang hoạt động/);
    assert.doesNotMatch(root.innerHTML, /clinicalFacilityForm/);
    nodes['#clinicalFacilityAdmin'].onclick();
    assert.equal(state.contextSelection.context, 'admin');
  } finally {
    globalThis.fetch = previousFetch;
    if (previousNavigator) Object.defineProperty(globalThis, 'navigator', previousNavigator);
    else delete globalThis.navigator;
  }
});
