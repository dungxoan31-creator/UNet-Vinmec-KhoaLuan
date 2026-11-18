import test from 'node:test';
import assert from 'node:assert/strict';
import { groundTruthSnapshotMatches } from '../frontend/app/viewer.js';
import { encode } from '../frontend/app/coordinates.js';

function fixture() {
  const mask = new Uint8Array(512 * 512);
  mask[50] = 1;
  const image = { mask, review: { review_id: 'review-1', verified_mask_rle: encode(mask) } };
  const caseState = { images: [image], review_revision: 2 };
  const snapshot = { caseState, image, revision: 2, reviewId: 'review-1', mask: JSON.stringify(encode(mask)) };
  return { image, caseState, snapshot };
}

test('QC confirmation requires the same saved mask visible before the modal', () => {
  const { image, caseState, snapshot } = fixture();
  assert.equal(groundTruthSnapshotMatches(caseState, image, snapshot, false), true);
  assert.equal(groundTruthSnapshotMatches(caseState, image, snapshot, true), false);
  image.mask[51] = 1;
  assert.equal(groundTruthSnapshotMatches(caseState, image, snapshot, false), false);
});

test('changing case, active image, review, revision, or saved mask cancels confirmation', () => {
  const mutations = [
    f => { f.caseState = { ...f.caseState }; },
    f => { f.image = { ...f.image }; },
    f => { f.caseState.images = []; },
    f => { f.image.review.review_id = 'review-2'; },
    f => { f.caseState.review_revision++; },
    f => { f.image.review.verified_mask_rle = encode(new Uint8Array(512 * 512)); },
    f => { delete f.image.review.verified_mask_rle; },
  ];
  for (const mutate of mutations) {
    const f = fixture();
    mutate(f);
    assert.equal(groundTruthSnapshotMatches(f.caseState, f.image, f.snapshot, false), false);
  }
});

test('legacy RLE without an encoding property can still match the saved mask', () => {
  const { image, caseState, snapshot } = fixture();
  delete image.review.verified_mask_rle.encoding;
  assert.equal(groundTruthSnapshotMatches(caseState, image, snapshot, false), true);
});
