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

test('sign-off draft uses only saved physician findings and drops unconfirmed AI text', async () => {
  const { draftSignoffConclusion } = await import('../frontend/app/review-content.js');
  const saved = (laterality, review) => ({ laterality, review: { review_id: 'r-' + laterality, ...review } });
  const draft = draftSignoffConclusion([
    saved('L', { orads: 'O-RADS 2', morphology_description: 'Nang đơn thuần 25 mm. Gợi ý hình thái AI (RUO, chưa xác nhận): u bì.' }),
    saved('R', { morphology_description: 'Buồng trứng bình thường.' }),
  ]);
  assert.equal(draft, 'Buồng trứng trái: Nang đơn thuần 25 mm. Phân loại O-RADS 2 (bác sĩ chọn).\nBuồng trứng phải: Buồng trứng bình thường.');
  assert.doesNotMatch(draft, /u bì|AI/);
  // Unsaved, draft-only, excluded or empty reviews contribute nothing; nothing is invented.
  assert.equal(draftSignoffConclusion([
    { laterality: 'L', orads: 'O-RADS 4', morphologyDesc: 'chưa lưu' },
    saved('R', { orads: 'O-RADS 3', review_status: 'DRAFT' }),
    saved('L', { orads: 'O-RADS 5', disposition: 'EXCLUDED' }),
    saved('R', { morphology_description: 'Gợi ý hình thái AI (RUO, chưa xác nhận): nang.' }),
  ]), '');
  assert.equal(draftSignoffConclusion(undefined), '');
});
