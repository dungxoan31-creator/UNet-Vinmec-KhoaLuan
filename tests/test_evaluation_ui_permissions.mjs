import assert from 'node:assert/strict';
import test from 'node:test';
import {
  activeContext,
  availableContexts,
  can,
  role,
  datNguCanhDangHoatDong,
  state,
} from '../frontend/app/state.js';

test('combined accounts use one validated, per-user UI context at a time', () => {
  const originalStorage = globalThis.localStorage;
  const values = new Map();
  globalThis.localStorage = {
    getItem: key => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, String(value)),
    removeItem: key => values.delete(key),
  };
  try {
    state.user = { id: 'dual-context-user', role: 'ADMIN', roles: ['ADMIN', 'DOCTOR'] };
    assert.equal(role(), 'Quản trị viên');
    assert.deepEqual(availableContexts(), ['doctor', 'admin']);
    assert.equal(activeContext(), 'doctor');
    assert.equal(can('dashboard'), true);
    assert.equal(can('cases'), true);
    assert.equal(can('intake'), true);
    assert.equal(can('evaluation'), false);
    assert.equal(can('admin'), false);

    assert.equal(datNguCanhDangHoatDong('admin'), true);
    assert.equal(activeContext(), 'admin');
    assert.equal(can('dashboard'), false);
    assert.equal(can('evaluation'), false);
    assert.equal(can('admin'), true);
    assert.equal(can('cases'), false);
    assert.equal(can('intake'), false);
    assert.equal(can('notifications'), false);
    assert.equal(can('profile'), true);
    assert.equal(datNguCanhDangHoatDong('invalid'), false);

    state.user = { id: 'another-user', role: 'ADMIN', roles: ['ADMIN', 'DOCTOR'] };
    assert.equal(activeContext(), 'doctor');
    state.user = { id: 'dual-context-user', role: 'ADMIN', roles: ['ADMIN', 'DOCTOR'] };
    assert.equal(activeContext(), 'admin');

    state.user = { id: 'dual-context-user', role: 'DOCTOR', roles: ['DOCTOR'] };
    assert.deepEqual(availableContexts(), ['doctor']);
    assert.equal(activeContext(), 'doctor');
    assert.equal(can('cases'), true);
    assert.equal(can('admin'), false);
    state.user = { id: 'admin-only', role: 'ADMIN', roles: ['ADMIN'] };
    assert.deepEqual(availableContexts(), ['admin']);
    assert.equal(activeContext(), 'admin');
    assert.equal(can('evaluation'), false);
    assert.equal(can('cases'), false);
  } finally {
    state.user = null;
    globalThis.localStorage = originalStorage;
  }

  for (const vaiTroNguoiDung of ['SENIOR', 'TK', 'TECHNICIAN', 'KT', 'KTV']) {
    state.user = { role: vaiTroNguoiDung, roles: [vaiTroNguoiDung] };
    assert.equal(can('evaluation'), false, `${vaiTroNguoiDung} must not access evaluation`);
    assert.equal(can('cases'), false, `${vaiTroNguoiDung} must not access clinical routes`);
    assert.equal(availableContexts().length, 0);
  }

  state.user = null;
  assert.equal(can('evaluation'), false);
  assert.equal(can('cases'), false);
});

test('account role labels are fixed and independent of the active UI context', () => {
  assert.equal(role({ role: 'ADMIN', roles: ['DOCTOR', 'ADMIN'] }), 'Quản trị viên');
  assert.equal(role({ role: 'DOCTOR', roles: ['DOCTOR'] }), 'Bác sĩ');
  assert.equal(role({ role: 'ADMIN' }), 'Quản trị viên');
  assert.equal(role({ role: 'DOCTOR' }), 'Bác sĩ');
  assert.equal(role({ roles: [] }), null);
  assert.equal(role({ role: 'UNKNOWN' }), null);
  assert.equal(role(null), null);
});
