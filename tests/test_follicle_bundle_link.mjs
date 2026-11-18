import assert from 'node:assert/strict';
import test from 'node:test';
import { savedFollicleBundlePath } from '../frontend/app/viewer.js';

test('bundle links pin the exact saved review and prefer it over older AI output', () => {
  const path = savedFollicleBundlePath({ image_id: 'img/a', review: { review_id: 'rev?1' }, prediction: { prediction_id: 'pred1' } });
  const url = new URL(path, 'http://localhost');
  assert.equal(url.pathname, '/api/images/img%2Fa/follicles.zip');
  assert.equal(url.searchParams.get('kind'), 'reviewed');
  assert.equal(url.searchParams.get('review_id'), 'rev?1');
  assert.equal(url.searchParams.has('prediction_id'), false);
});

test('AI bundle links pin prediction IDs and missing saved data has no latest-result fallback', () => {
  const path = savedFollicleBundlePath({ image_id: 'img', prediction: { prediction_id: 'pred2' } });
  const url = new URL(path, 'http://localhost');
  assert.equal(url.searchParams.get('kind'), 'ai');
  assert.equal(url.searchParams.get('prediction_id'), 'pred2');
  for (const image of [null, {}, { image_id: 'img' }, { image_id: 'img', mask: new Uint8Array(10) }])
    assert.equal(savedFollicleBundlePath(image), null);
});
