import test from 'node:test';
import assert from 'node:assert/strict';
import { state, datNguCanhDangHoatDong, activeContext, can } from '../frontend/app/state.js';
import { resolveRoute, brandLinkInfo } from '../frontend/app/navigation.js';
import { renderDashboard } from '../frontend/app/cases.js';

test('brand link targets #admin for admin context and #dashboard for doctor context', () => {
  const adminInfo = brandLinkInfo('admin');
  assert.equal(adminInfo.href, '#admin');
  assert.match(adminInfo.ariaLabel, /Quản trị hệ thống/);

  const doctorInfo = brandLinkInfo('doctor');
  assert.equal(doctorInfo.href, '#dashboard');
  assert.match(doctorInfo.ariaLabel, /Tổng quan/);
});

test('empty hash resolves to admin for admin context and dashboard for doctor context', () => {
  assert.equal(resolveRoute('', 'admin').route, 'admin');
  assert.equal(resolveRoute('#', 'admin').route, 'admin');
  assert.equal(resolveRoute('', 'doctor').route, 'dashboard');
  assert.equal(resolveRoute('#', 'doctor').route, 'dashboard');
});

test('dashboard hash in admin context is redirected to admin', () => {
  assert.equal(resolveRoute('#dashboard', 'admin').route, 'admin');
  assert.equal(resolveRoute('#dashboard', 'doctor').route, 'dashboard');
  assert.equal(resolveRoute('#cases', 'doctor').route, 'cases');
  assert.equal(resolveRoute('#admin/reports', 'admin').route, 'admin');
  assert.equal(resolveRoute('#admin/reports', 'admin').id, 'reports');
});

test('renderDashboard redirects to #admin when activeContext is admin', async () => {
  state.user = { id: 'admin-user', roles: ['ADMIN'] };
  state.contextSelection = { userId: 'admin-user', context: 'admin' };
  globalThis.location = { hash: '#dashboard' };
  const root = { innerHTML: '' };
  await renderDashboard(root);
  assert.equal(globalThis.location.hash, '#admin');
  assert.equal(root.innerHTML, '');
});

test('admin context disables dashboard route permission while doctor retains it', () => {
  state.user = { id: 'admin-user', roles: ['ADMIN'] };
  state.contextSelection = { userId: 'admin-user', context: 'admin' };
  assert.equal(can('dashboard'), false);
  assert.equal(can('admin'), true);

  state.user = { id: 'doctor-user', roles: ['DOCTOR'] };
  state.contextSelection = { userId: 'doctor-user', context: 'doctor' };
  assert.equal(can('dashboard'), true);
  assert.equal(can('admin'), false);
});

test('resolveRoute("#admin", "doctor") for dual-role user returns admin and switches context', () => {
  state.user = { id: 'dual-user', roles: ['ADMIN', 'DOCTOR'] };
  state.contextSelection = { userId: 'dual-user', context: 'doctor' };
  assert.equal(activeContext(), 'doctor');

  const result = resolveRoute('#admin', 'doctor');
  assert.equal(result.route, 'admin');
  assert.equal(activeContext(), 'admin');
});
