import { test } from 'node:test';
import assert from 'node:assert/strict';
import { unavailableMeasurements, manualCaliperLength, applyCalibrationAck, calibrationConflict } from '../frontend/app/measurement-fallback.js';

test('failed server measurement stays unavailable while manual calibration survives', () => {
  const result = unavailableMeasurements({ calibrated: true, calibration_source: 'DICOM', pixel_spacing_mm: 0.2 }, null);
  assert.equal(result.max_diameter_px, null);
  assert.equal(result.ortho_diameter_px, null);
  assert.equal(result.total_area_px, null);
  assert.equal(result.max_diameter_mm, null);
  assert.equal(result.pixel_spacing_mm, 0.2);
  assert.equal(result.calibrated, true);
});

test('manual caliper never presents pixels as millimeters when spacing is lost', () => {
  const caliper = { points: [[0, 0], [30, 40]] };
  assert.equal(manualCaliperLength(caliper, true, undefined), null);
  assert.equal(manualCaliperLength(caliper, true, 0), null);
  assert.equal(manualCaliperLength(caliper, true, 0.2), 10);
  assert.equal(manualCaliperLength(caliper, false, undefined), 50);
});

test('missing or invalid physical scale cannot label pixels as millimeters', () => {
  for (const spacing of [undefined, 0, -1, Infinity]) {
    const result = unavailableMeasurements({ calibrated: true, pixel_spacing_mm: spacing }, null);
    assert.equal(result.calibrated, false);
    assert.equal(result.pixel_spacing_mm, null);
  }
});

test('calibration uses the committed server scale for both image and existing measurement', () => {
  const anh = { image_id: 'img-a', pixel_spacing_mm: 0.3,
    measurements: { calibrated: true, pixel_spacing_mm: 0.3 } };
  applyCalibrationAck(anh, { image_id: 'img-a', pixel_spacing_mm: 0.1235, calibration_source: 'MANUAL' });
  assert.equal(anh.pixel_spacing_mm, 0.1235);
  assert.equal(anh.measurements.pixel_spacing_mm, 0.1235);
  assert.equal(manualCaliperLength({ points: [[0, 0], [100, 0]] }, true, anh.measurements.pixel_spacing_mm), 12.35);
});

test('invalid or wrong-image calibration acknowledgement cannot change state', () => {
  const anh = { image_id: 'img-a', pixel_spacing_mm: 0.3, measurements: {} };
  assert.throws(() => applyCalibrationAck(anh, { image_id: 'img-b', pixel_spacing_mm: 0.2, calibration_source: 'MANUAL' }));
  assert.throws(() => applyCalibrationAck(anh, { image_id: 'img-a', pixel_spacing_mm: 0 }));
  for (const source of [undefined, 'auto_scalebar', 'RULER_DETECTION']) {
    assert.throws(() => applyCalibrationAck(anh, { image_id: 'img-a', pixel_spacing_mm: 0.2, calibration_source: source }));
  }
  assert.equal(anh.pixel_spacing_mm, 0.3);
});

test('manual scale more than 5% away from DICOM is a conflict showing both values', () => {
  const dicomImage = { calibration_source: 'DICOM', pixel_spacing_mm: 0.1 };
  assert.equal(calibrationConflict(dicomImage, 0.105), null, 'exactly 5% is not above the threshold');
  assert.deepEqual(calibrationConflict(dicomImage, 0.15), { dicom: 0.1, manual: 0.15, pct: 50 });
  // After a manual calibration the server still reports the image's own DICOM value.
  assert.deepEqual(calibrationConflict({ calibration_source: 'manual_caliper', pixel_spacing_mm: 0.15,
    dicom_pixel_spacing_mm: 0.1 }, 0.094), { dicom: 0.1, manual: 0.094, pct: 6 });
  assert.equal(calibrationConflict({ calibration_source: 'MANUAL', pixel_spacing_mm: 0.2 }, 0.5), null, 'no DICOM, no conflict');
});

test('calibration acknowledgement keeps the chosen source and any remaining DICOM conflict', () => {
  const anh = { image_id: 'img-a', pixel_spacing_mm: 0.1, measurements: { calibrated: true } };
  const conflict = { dicom_pixel_spacing_mm: 0.1, manual_pixel_spacing_mm: 0.15, relative_difference_pct: 50, threshold_pct: 5 };
  applyCalibrationAck(anh, { image_id: 'img-a', pixel_spacing_mm: 0.15, calibration_source: 'manual_caliper', calibration_conflict: conflict });
  assert.equal(anh.measurements.calibration_source, 'manual_caliper');
  assert.equal(anh.calibration_conflict, conflict);
  assert.equal(anh.dicom_pixel_spacing_mm, 0.1);
  applyCalibrationAck(anh, { image_id: 'img-a', pixel_spacing_mm: 0.1, calibration_source: 'DICOM', calibration_conflict: conflict });
  assert.equal(anh.measurements.calibration_source, 'DICOM');
  assert.equal(anh.calibration_conflict, null, 'choosing DICOM resolves the conflict');
});
