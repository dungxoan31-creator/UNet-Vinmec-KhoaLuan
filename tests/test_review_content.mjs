import test from 'node:test';
import assert from 'node:assert/strict';
import { encode } from '../frontend/app/coordinates.js';
import { isCompleteReviewAck, matchesSubmittedReview, reviewWarnings, consistencyKey, hasUnresolvedReviewWarning, clinicianDiagnosisOverrides } from '../frontend/app/review-content.js';

const body = side => ({ image_id: side, prediction_id: 'p-' + side, doctor_action: 'ACCEPTED_RAW' });
const bodies = ['L', 'R'].map(body);
const ack = () => ({ status: 'SUCCESS', study_id: 'study', review_revision: 4,
  reviews: bodies.map(row => ({ ...row, review_id: 'review-' + row.image_id })) });
test('save ACK must confirm the exact study, revision, image set and prediction/action', () => {
  assert.equal(isCompleteReviewAck(ack(), 'study', 3, bodies), true);
  for (const mutate of [
    result => { result.study_id = 'other'; }, result => { result.review_revision = 3; },
    result => { result.reviews.pop(); }, result => { result.reviews[1] = result.reviews[0]; },
    result => { result.reviews[1].prediction_id = 'foreign'; },
    result => { result.reviews[1].review_id = ''; },
    result => { result.reviews[1].doctor_action = 'REJECTED_ALL'; },
  ]) {
    const result = ack(); mutate(result);
    assert.equal(isCompleteReviewAck(result, 'study', 3, bodies), false);
  }
});

test('save ACK cannot acknowledge a draft or different image disposition as completed', () => {
  const submitted = bodies.map(row => ({ ...row, review_status: 'COMPLETED',
    disposition: 'INCLUDED', exclusion_reason: null }));
  for (const changed of [{ review_status: 'DRAFT' }, { disposition: 'EXCLUDED', exclusion_reason: 'Wrong image' }]) {
    const result = ack();
    result.reviews = result.reviews.map(row => ({ ...row, review_status: 'COMPLETED',
      disposition: 'INCLUDED', exclusion_reason: null }));
    Object.assign(result.reviews[0], changed);
    assert.equal(isCompleteReviewAck(result, 'study', 3, submitted), false);
  }
});
test('content changed while a save was pending is never considered clean', () => {
  const matNa = new Uint8Array(512 * 512); matNa[50] = 1;
  const anh = { image_id: 'L', prediction: { prediction_id: 'p-L' }, mask: matNa,
    notes: 'original', orads: '', morphology: '', morphologyDesc: '' };
  const submitted = { ...body('L'), verified_mask_rle: encode(matNa), clinical_notes: 'original', lesion_type: 'Chưa đánh giá' };
  assert.equal(matchesSubmittedReview(anh, submitted), true);
  anh.mask[50] = 0;
  assert.equal(matchesSubmittedReview(anh, submitted), false, 'mask changes matter as much as text');
  anh.mask[50] = 1; anh.notes = 'new note';
  assert.equal(matchesSubmittedReview(anh, submitted), false);
});
test('clinical disagreement requires an acknowledgement tied to exact side/content', () => {
  const anh = { image_id: 'L', notes: 'Nhận định O-RADS 4', orads: 'O-RADS 2' };
  assert.equal(reviewWarnings(anh).length, 1);
  assert.equal(hasUnresolvedReviewWarning(anh), true);
  anh.consistencyAcknowledgement = consistencyKey(anh);
  assert.equal(hasUnresolvedReviewWarning(anh), false);
  anh.notes = 'Nhận định O-RADS 5';
  assert.equal(hasUnresolvedReviewWarning(anh), true);
  anh.notes = 'Mô tả [bác sĩ ghi nhận kích thước]'; anh.consistencyAcknowledgement = consistencyKey(anh);
  assert.equal(hasUnresolvedReviewWarning(anh), true, 'a placeholder cannot be acknowledged as complete');
  assert.deepEqual(reviewWarnings({ notes: 'Mô tả chưa đủ để phân tầng', orads: '' }), []);
});
test('new or changed clinician diagnosis fields are sent as active-learning overrides', () => {
  const anh = { morphology: 'Nang đơn giản', orads: 'O-RADS 2', morphologyDesc: 'Thành trơn' };
  assert.deepEqual(clinicianDiagnosisOverrides(anh), {
    lesion_type: 'Nang đơn giản', orads: 'O-RADS 2', morphology_description: 'Thành trơn',
  });
  anh.review = {
    lesion_type: 'Nang đơn giản', orads: 'O-RADS 2', morphology_description: 'Thành trơn',
  };
  assert.deepEqual(clinicianDiagnosisOverrides(anh), {});
  anh.orads = '';
  assert.deepEqual(clinicianDiagnosisOverrides(anh), { orads: null });
});

test('auto-filled AI O-RADS is never the physician value until changed or acknowledged', async () => {
  const { physicianOrads, AI_ORADS_UNCONFIRMED_WARNING } = await import('../frontend/app/review-content.js');
  const anh = { image_id: 'i', orads: 'O-RADS 4', _autoFilledOrads: true, notes: '', morphologyDesc: '' };
  assert.equal(physicianOrads(anh), '');
  assert.ok(reviewWarnings(anh).includes(AI_ORADS_UNCONFIRMED_WARNING));
  assert.equal(hasUnresolvedReviewWarning(anh), true, 'completion is blocked');
  assert.deepEqual(clinicianDiagnosisOverrides(anh), {}, 'an AI value is not a clinician override');
  anh.consistencyAcknowledgement = consistencyKey(anh);
  assert.equal(physicianOrads(anh), 'O-RADS 4');
  assert.equal(hasUnresolvedReviewWarning(anh), false);
  const edited = { orads: 'O-RADS 3', _autoFilledOrads: true, oradsEdited: true };
  assert.equal(physicianOrads(edited), 'O-RADS 3');
  assert.equal(reviewWarnings(edited).includes(AI_ORADS_UNCONFIRMED_WARNING), false);
  assert.equal(physicianOrads({ orads: 'O-RADS 2' }), 'O-RADS 2', 'saved/physician values pass through');
});
