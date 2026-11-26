import assert from 'node:assert/strict';
import test from 'node:test';
import { encode } from '../frontend/app/coordinates.js';
import { draftKey, maskDraftKey, restoreDraft, saveDraft, state } from '../frontend/app/state.js';

const values = new Map();
globalThis.localStorage = {
  getItem: key => values.get(key) ?? null,
  setItem: (key, value) => values.set(key, value),
  removeItem: key => values.delete(key),
};

function openCase(revision, latestRequest = null, extraMaskEdit = false) {
  values.clear();
  state.user = { id: 'doctor-recovery' };
  state.pendingReview = null;
  state.draftConflict = null;
  const mask = new Uint8Array(512 * 512);
  mask[17] = 1;
  state.case = {
    study_id: 'study-recovery', review_revision: revision, latest_review_request_id: latestRequest,
    images: [{ image_id: 'left', laterality: 'L', mask, notes: revision === 2 ? '' : 'saved note',
      review: revision === 2 ? null : { review_id: 'stored-review', verified_mask_rle: encode(mask) } }],
  };
  const key = draftKey(state.case.study_id);
  const maskKey = maskDraftKey(state.case.study_id, 'left');
  values.set(key, JSON.stringify({
    base_revision: 2, base_version: null, pending_sync: true, request_id: 'my-save',
    base_reviews: [{ image_id: 'left', review_id: null }],
    images: [{ image_id: 'left', notes: 'saved note' }],
  }));
  const localMask = mask.slice();
  if (extraMaskEdit) localMask[33] = 1;
  values.set(maskKey, JSON.stringify({
    schema_version: 2, study_id: state.case.study_id, image_id: 'left', side: 'L',
    base_version: null, base_review_id: null, mask_rle: encode(localMask),
  }));
  return { key, maskKey };
}

test('acknowledges a committed draft after reload using its request and persisted mask', () => {
  const { key, maskKey } = openCase(3, 'my-save');
  assert.equal(restoreDraft(state.case), false);
  assert.equal(state.draftConflict, null);
  assert.equal(values.has(key), false);
  assert.equal(values.has(maskKey), false);
});

test('restores a pending draft for retry when the base revision remains current', () => {
  const { key } = openCase(2);
  assert.equal(restoreDraft(state.case), true);
  assert.equal(state.case.images[0].notes, 'saved note');
  assert.equal(state.pendingReview.requestId, 'my-save');
  assert.equal(values.has(key), true);
});

for (const [name, request, changedMask] of [
  ['a different save advanced the revision', 'different-save', false],
  ['the local mask also contains an uncommitted edit', 'my-save', true],
]) {
  test('preserves a draft conflict when ' + name, () => {
    const { key, maskKey } = openCase(3, request, changedMask);
    assert.equal(restoreDraft(state.case), false);
    assert.equal(state.draftConflict?.caseId, 'study-recovery');
    assert.equal(values.has(key), true);
    assert.equal(values.has(maskKey), true);
  });
}

test('associates the request only with the draft content sent to the server', () => {
  const { key } = openCase(2);
  const image = state.case.images[0];
  image.notes = 'saved note';
  state.pendingReview = {
    caseId: state.case.study_id, userId: state.user.id, revision: 2, draft: true, requestId: 'my-save',
    submittedImages: [{ image_id: image.image_id, prediction_id: null, review_status: 'DRAFT',
      clinical_notes: image.notes, verified_mask_rle: encode(image.mask) }],
  };
  saveDraft();
  assert.equal(JSON.parse(values.get(key)).request_id, 'my-save');
  image.notes = 'later uncommitted edit';
  saveDraft();
  assert.equal(Object.hasOwn(JSON.parse(values.get(key)), 'request_id'), false);
  assert.equal(JSON.parse(values.get(key)).images[0].notes, 'later uncommitted edit');
});
