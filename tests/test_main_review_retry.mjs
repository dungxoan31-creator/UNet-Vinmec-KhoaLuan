import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test, { beforeEach } from 'node:test';
import { saveReviewAndAcknowledge } from '../frontend/app/viewer.js';
import { state } from '../frontend/app/state.js';
import { tracker } from '../frontend/app/hitl-tracker.js';

const mainPath = new URL('../frontend/app/main.js', import.meta.url);
const mainSource = readFileSync(mainPath, 'utf8');
const listeners = new Map();
const toasts = [];
let retryPromise;
let quyenGiuDangHoatDong;
let bootPromise;

const response = (data, status = 200) => ({
  ok: status >= 200 && status < 300,
  status,
  json: async () => data,
});
const ack = body => ({
  status: 'SUCCESS',
  study_id: body.study_id,
  review_revision: body.expected_revision + 1,
  reviews: body.reviews.map(row => ({
    image_id: row.image_id,
    prediction_id: row.prediction_id,
    doctor_action: row.doctor_action,
    review_id: `review-${row.image_id}`,
  })),
});

Object.defineProperty(globalThis, 'navigator', {
  configurable: true,
  value: { onLine: true },
});
globalThis.window = {
  addEventListener(type, handler) {
    listeners.set(type, [...(listeners.get(type) || []), handler]);
  },
  dispatchEvent(event) {
    for (const handler of listeners.get(event.type) || []) handler(event);
    return true;
  },
};
globalThis.document = {
  createElement: () => ({ remove() {}, textContent: '' }),
  querySelector: () => ({
    addEventListener() {},
    focus() {},
    append(node) { toasts.push(node.textContent); },
  }),
};
globalThis.CustomEvent ??= class CustomEvent {
  constructor(type, init = {}) { this.type = type; this.detail = init.detail; }
};
const realTimeout = globalThis.setTimeout;
globalThis.setTimeout = (...args) => {
  const timer = realTimeout(...args);
  timer.unref?.();
  return timer;
};

function moduleUrl(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString('base64')}`;
}

async function bootMainWithIsolatedImports() {
  if (bootPromise) return bootPromise;
  globalThis.__onlineRetryState = state;
  globalThis.__onlineRetryViewer = null;
  const stubs = new Map([
    ['./branding.js', 'export function applyBrandIdentity() {}'],
    ['./auth.js?v=20261113-google-button', 'export async function restoreSession() {} export function sessionMonitor() {}'],
    ['./navigation.js?v=20261123-retired-workflows', 'export function bindGlobal() {} export async function navigate() {}'],
    ['./workflow.js', 'export function nextCase() {}'],
    ['./viewer.js?v=20261123-retired-workflows', 'export function currentViewer() { return globalThis.__onlineRetryViewer; }'],
    ['./state.js', 'export const state = globalThis.__onlineRetryState;'],
    ['./api.js', 'export async function request() { return { capabilities: {} }; }'],
    ['./environment-notices.js?v=20261113-environment-check-v2', 'export function updateEnvironmentNotices() {}'],
  ]);
  let source = mainSource;
  for (const [specifier, stub] of stubs)
    source = source.replaceAll(`"${specifier}"`, JSON.stringify(moduleUrl(stub)));
  bootPromise = import(moduleUrl(source));
  await bootPromise;
}

function datLaiTrangThai() {
  retryPromise = null;
  quyenGiuDangHoatDong = null;
  toasts.length = 0;
  globalThis.navigator.onLine = true;
  globalThis.localStorage = { removeItem() {} };
  Object.assign(state, {
    user: { id: 'user', username: 'doctor', role: 'DOCTOR' },
    sessionVersion: 0,
    busy: false,
    dirty: true,
    capabilities: { manual_review: false },
    editing: { caseId: 'study', allowed: true, leaseToken: 'lease', pageInstanceId: 'page' },
    case: {
      study_id: 'study', status: 'ANALYZED', review_revision: 0,
      images: ['L', 'R'].map(side => ({
        image_id: side,
        laterality: side,
        seen: true,
        prediction: { prediction_id: `p-${side}` },
        mask: new Uint8Array(512 * 512),
        aiMask: new Uint8Array(512 * 512),
        notes: 'Synthetic clinical observation.', morphology: '', morphologyDesc: '', orads: '',
      })),
    },
    pendingReview: { caseId: 'study', userId: 'user' },
    pendingReviewTelemetryAck: null,
    currentReviewRequestId: null,
    lastClinicalSnapshot: null,
    lastReviewTimeSpent: null,
    routeController: null,
  });
  Object.assign(tracker, {
    getTaskMetrics: () => null,
    getStudyId: () => null,
    getSessionId: () => null,
    getWatermarks: () => [],
    track() {}, confirmAck() {}, recordSaveFailure() {},
    flush: async () => {},
  });
}

function taoQuyenGiu(startingRevision = 0) {
  let revision = startingRevision;
  return {
    expectedRevision: () => revision,
    acknowledgeRevision(next) {
      if (!Number.isInteger(next) || next < revision) return false;
      revision = next;
      return true;
    },
  };
}

beforeEach(async () => {
  datLaiTrangThai();
  await bootMainWithIsolatedImports();
});

test('online event retries through the viewer and advances lease/case before the next write', async () => {
  const payloads = [];
  quyenGiuDangHoatDong = taoQuyenGiu();
  globalThis.fetch = async (_url, options) => {
    const body = JSON.parse(options.body);
    payloads.push(body);
    return response(ack(body));
  };
  globalThis.__onlineRetryViewer = {
    retryPendingReview: () => {
      retryPromise = saveReviewAndAcknowledge(quyenGiuDangHoatDong, state.case);
      return retryPromise;
    },
  };

  window.dispatchEvent({ type: 'online' });
  const first = await retryPromise;
  assert.equal(first.status, 'saved');
  assert.equal(state.case.review_revision, 1);
  assert.equal(quyenGiuDangHoatDong.expectedRevision(), 1);

  state.dirty = true;
  state.case.images[0].notes = 'edit after reconnect save';
  state.pendingReview = { caseId: 'study', userId: 'user' };
  window.dispatchEvent({ type: 'online' });
  const second = await retryPromise;
  assert.equal(second.status, 'saved');
  assert.equal(payloads[0].expected_revision, 0);
  assert.equal(payloads[1].expected_revision, 1);
  assert.equal(state.case.review_revision, 2);
  assert.equal(quyenGiuDangHoatDong.expectedRevision(), 2);
});

test('failed online retry leaves the case and lease revisions unchanged', async () => {
  quyenGiuDangHoatDong = taoQuyenGiu();
  globalThis.fetch = async () => response({ detail: 'synthetic retry failure' }, 503);
  globalThis.__onlineRetryViewer = {
    retryPendingReview: () => {
      retryPromise = saveReviewAndAcknowledge(quyenGiuDangHoatDong, state.case);
      return retryPromise;
    },
  };

  window.dispatchEvent({ type: 'online' });
  const result = await retryPromise;

  assert.equal(result.status, 'failed');
  assert.equal(state.case.review_revision, 0);
  assert.equal(quyenGiuDangHoatDong.expectedRevision(), 0);
});
