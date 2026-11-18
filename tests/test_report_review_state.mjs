import test from 'node:test';
import assert from 'node:assert/strict';
import * as report from '../frontend/app/report-preview.js';

const saved = { study_id: 'study', status: 'REVIEWED', review_revision: 4,
  images: [{ image_id: 'left', laterality: 'L', review: { review_id: 'r', doctor_id: 'doctor' } }] };

test('ordinary report links accept the loaded DB revision; draft and conflict stay previewable', () => {
  assert.equal(typeof report.reportReadiness, 'function');
  assert.equal(report.reportReadiness(saved).code, 'ready');
  assert.equal(report.reportReadiness(saved, 3).code, 'revision-conflict');
  assert.equal(report.reportReadiness(saved, NaN).code, 'revision-conflict');
  assert.equal(report.reportReadiness(saved, null, true).code, 'unsaved');
  const missing = report.reportReadiness({ ...saved, images: [{ image_id: 'right', laterality: 'R' }] });
  assert.equal(missing.code, 'confirmation-missing');
  assert.match(missing.message, /1.*R/);
  assert.equal(missing.canPrint, false);
  assert.match(report.reportReadiness(saved, 3).message, /3.*4/);
  const draft = { ...saved, images: [{ ...saved.images[0], review: {
    ...saved.images[0].review, hitl_feedback: { review_status: 'DRAFT' },
  } }] };
  assert.equal(report.reportReadiness(draft).canPrint, false);
  assert.equal(report.reportReadiness({ ...saved, status: 'PARTIALLY_REVIEWED' }).canPrint, false);
});
