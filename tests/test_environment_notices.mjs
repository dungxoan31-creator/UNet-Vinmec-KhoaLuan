import test from 'node:test';
import assert from 'node:assert/strict';
import { state } from '../frontend/app/state.js';
import { updateEnvironmentNotices } from '../frontend/app/environment-notices.js';

test('environment check ends in a visible failure and recovers on verified response', () => {
  const title = {}, message = {};
  const unknown = { hidden: false, querySelector: tag => tag === 'strong' ? title : message };
  const demo = {};
  globalThis.document = { getElementById: id => id === 'environmentUnknownBanner' ? unknown : demo };
  state.capabilities = {};
  updateEnvironmentNotices(true);
  assert.equal(title.textContent, 'Đang xác nhận môi trường');
  updateEnvironmentNotices();
  assert.equal(title.textContent, 'Chưa xác nhận được môi trường');
  assert.match(message.textContent, /tải lại/);
  assert.equal(unknown.hidden, false);
  assert.equal(demo.hidden, true);
  state.capabilities = {
    synthetic_demo_mode: false, synthetic_demo_uploads_restricted: false,
    research_use_only: true, clinical_production_ready: false,
    clinical_validation_status: 'BLOCKED', case_workflow: false, research_export: false,
  };
  updateEnvironmentNotices();
  assert.equal(unknown.hidden, true);
  state.capabilities.research_export = true;
  updateEnvironmentNotices();
  assert.equal(unknown.hidden, false);
  delete globalThis.document;
});
