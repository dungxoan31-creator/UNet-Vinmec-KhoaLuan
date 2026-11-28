import test from 'node:test';
import assert from 'node:assert/strict';
import { follicleCountDisplay, reviewedFollicleCountDisplay, setAiFollicles } from '../frontend/app/viewer.js';
import { letterbox, nguonThanhMoHinh } from '../frontend/app/coordinates.js';

test('AI follicle centers and boundaries align across letterbox sizes and orientations', () => {
  for (const [width, height] of [[512, 512], [250, 250], [1280, 719], [719, 1280], [191, 107]]) {
    const box = letterbox(width, height);
    const cx = box.left + box.width * 0.35;
    const cy = box.top + box.height * 0.65;
    const outline = [[cx - 9, cy], [cx, cy - 7], [cx + 9, cy], [cx, cy + 7]];
    const image = {};
    setAiFollicles(image, { follicles: { items: [
      { inner_center: [cx, cy], diameter_px: 16, outline },
    ] } }, box);
    const [mark] = image.manualFollicles;
    const assertProjectsTo = ([x, y], [expectedX, expectedY]) => {
      const projected = nguonThanhMoHinh(x, y, box);
      assert.ok(Math.hypot(projected.x - expectedX, projected.y - expectedY) < 1e-9);
    };
    assertProjectsTo(mark.points[0], [cx - 8, cy]);
    assertProjectsTo(mark.points[1], [cx + 8, cy]);
    const storedOutline = image.aiFollicleOutlines.get(JSON.stringify(mark.points));
    assert.equal(storedOutline.length, outline.length);
    storedOutline.forEach((point, index) => assertProjectsTo(point, outline[index]));
  }
});

test('source-space and partial saved candidates keep valid marks drawable', () => {
  const image = {};
  const outline = [[210, 310], [220, 300], [220, 320]];
  setAiFollicles(image, { coordinate_space: 'decoded-source-image', follicles: { items: [
    { inner_center: [null, 310], center: [220, 310], diameter_px: 20, outline },
    { center: null },
    { center: [400, 500], outline: [[1, 1], null, [2, 2]] },
  ] } }, letterbox(900, 1300));
  assert.deepEqual(image.manualFollicles.map(mark => mark.points), [
    [[210, 310], [230, 310]],
    [[396, 500], [404, 500]],
  ]);
  assert.deepEqual([...image.aiFollicleOutlines.values()], [outline]);
  assert.equal(image.confirmFollicles, false);
});

test('missing and failed follicle analyses never appear as zero follicles', () => {
  for (const record of [undefined, {}, { analysis_status: 'FAILED', count: 0, count_in_range: 0 },
    { analysis_status: 'UNAVAILABLE', count: 0 }, { count: null }]) {
    const display = follicleCountDisplay(record, true);
    assert.equal(display.count, '—');
    assert.equal(display.inRange, '—');
    assert.doesNotMatch(display.total, /^0 nang/);
    assert.doesNotMatch(display.empty, /Không có nang/);
  }
  assert.match(follicleCountDisplay({ analysis_status: 'FAILED' }).total, /thất bại/);
});

test('withholds automatic candidate counts including saved and calibrated results', () => {
  for (const count of [0, 235]) {
    for (const region_semantics of [undefined, 'UNCONFIRMED']) {
      const display = follicleCountDisplay({ analysis_status: 'SUCCEEDED', count, count_in_range: count, region_semantics }, true);
      assert.equal(display.available, false);
      assert.equal(display.count, '—');
      assert.equal(display.inRange, '—');
      assert.match(display.total, /Tạm dừng số đếm tự động/);
    }
  }
});

test('range counts require calibration and explicit data; confirmation is never assumed', () => {
  const confirmed = { count: 2, count_in_range: 2, region_semantics: 'CONFIRMED' };
  assert.equal(follicleCountDisplay(confirmed, false).inRange, '—');
  assert.equal(follicleCountDisplay({ ...confirmed, count_in_range: null }, true).inRange, '—');
  assert.equal(follicleCountDisplay(confirmed, true).inRange, '2');
  assert.match(follicleCountDisplay(confirmed).total, /Bác sĩ đã xác nhận/);
});


test("viewer keeps counts unconfirmed until the included saved marks match", () => {
  const manualFollicles = [{ points: [[0, 0], [20, 0]] }];
  const image = { manualFollicles, confirmFollicles: true };
  const prediction = { follicles: { count: 7, region_semantics: "CONFIRMED" } };
  assert.equal(reviewedFollicleCountDisplay(image, prediction).count, "—");
  image.review = {
    review_status: "COMPLETED", disposition: "INCLUDED",
    follicle_review: { confirmed: true, marks: manualFollicles, pixel_spacing_mm: 0.1, calibration_source: "manual_caliper" },
  };
  assert.equal(reviewedFollicleCountDisplay(image, prediction).count, "1");
  assert.equal(reviewedFollicleCountDisplay(image, prediction).inRange, "1");
  image.manualFollicles = [];
  assert.equal(reviewedFollicleCountDisplay(image, prediction).count, "—");
  image.manualFollicles = manualFollicles;
  image.disposition = "EXCLUDED";
  assert.equal(reviewedFollicleCountDisplay(image, prediction).count, "—");
});

test("working follicle marks are labelled AI until edited and only counted 2–9 mm with a trusted scale", async () => {
  const { follicleMarksSummary } = await import('../frontend/app/viewer.js');
  const image = {};
  setAiFollicles(image, { coordinate_space: 'decoded-source-image', follicles: { items: [
    { center: [100, 100], diameter_px: 40 }, { center: [200, 200], diameter_px: 120 },
  ] } }, letterbox(512, 512));
  const trusted = { calibrated: true, calibration_source: 'DICOM', pixel_spacing_mm: 0.1 };
  const ai = follicleMarksSummary(image, trusted);
  assert.equal(ai.count, 2);
  assert.equal(ai.source, 'AI ước tính');
  assert.equal(ai.inRange, 1, '4 mm counts, 12 mm does not');
  for (const untrusted of [undefined, { calibrated: false, pixel_spacing_mm: 0.1 },
    { calibrated: true, calibration_source: 'UNKNOWN', pixel_spacing_mm: 0.1 }]) {
    assert.equal(follicleMarksSummary(image, untrusted).inRange, null, 'no mm range without trusted calibration');
  }
  image.manualFollicles = image.manualFollicles.slice(1);
  assert.equal(follicleMarksSummary(image, trusted).source, 'Đang rà soát');
  // AI marks never become the confirmed count on their own.
  assert.equal(reviewedFollicleCountDisplay(image, { follicles: { count: 2 } }).count, '—');
});

test("calibrated AI candidates larger than 10 mm are not placed in the follicle list", () => {
  const image = {};
  setAiFollicles(image, { coordinate_space: 'decoded-source-image', calibrated: true, calibration_source: 'MANUAL',
    pixel_spacing_mm: 0.5, follicles: { items: [
      { center: [100, 100], diameter_px: 12 },            // 6 mm follicle
      { center: [300, 300], diameter_px: 400 },           // 200 mm lesion
      { center: [200, 200], diameter_px: 10, diameter_mm: 205.9 },
    ] } }, letterbox(512, 512));
  assert.equal(image.manualFollicles.length, 1);
  const uncalibrated = {};
  setAiFollicles(uncalibrated, { coordinate_space: 'decoded-source-image', follicles: { items: [
    { center: [100, 100], diameter_px: 12 }, { center: [300, 300], diameter_px: 400 },
  ] } }, letterbox(512, 512));
  assert.equal(uncalibrated.manualFollicles.length, 2, 'without mm the size is unknown, so nothing is dropped');
});

test("auto_scalebar yields provisional 2-9 mm follicle count while remaining distinct from trusted calibration", async () => {
  const { follicleMarksSummary } = await import('../frontend/app/viewer.js');
  const image = { calibration_source: 'auto_scalebar', detected_pixel_spacing_mm: 0.2 };
  setAiFollicles(image, { coordinate_space: 'decoded-source-image', follicles: { items: [
    { center: [100, 100], diameter_px: 25 }, // 5 mm
    { center: [200, 200], diameter_px: 80 }, // 16 mm -> dropped as lesion-sized
  ] } }, letterbox(512, 512));
  assert.equal(image.manualFollicles.length, 1);
  const summary = follicleMarksSummary(image, { calibrated: false, calibration_source: 'UNKNOWN' });
  assert.equal(summary.provisionalScale, true);
  assert.equal(summary.inRange, 1);
});

test("the auto description shares the notes field without overwriting physician text", async () => {
  const { mergeAutoDraft } = await import('../frontend/app/viewer.js');
  const draft = 'Tổn thương, kích thước 24,0 × 18,0 mm (AI).';
  assert.equal(mergeAutoDraft('', null, draft), draft);
  assert.equal(mergeAutoDraft('', null, ''), null);
  const volume = 'Thể tích buồng trứng trái ≈ 8.00 mL (...).';
  assert.equal(mergeAutoDraft(volume, null, draft, volume), `${draft}\n${volume}`);
  assert.equal(mergeAutoDraft('Bác sĩ ghi', null, draft), null, 'physician text is never prefixed');
  const updated = 'Tổn thương, kích thước 25,0 × 18,0 mm (AI).';
  assert.equal(mergeAutoDraft(`${draft}\n${volume}`, draft, updated, volume), `${updated}\n${volume}`);
  assert.equal(mergeAutoDraft(`${draft}; Dạng nang`, draft, updated), `${updated}; Dạng nang`);
  assert.equal(mergeAutoDraft('Bác sĩ đã sửa đoạn mô tả', draft, updated), null, 'an edited draft is the physician’s');
  assert.equal(mergeAutoDraft(`${draft}\n${volume}`, draft, '', volume), volume);
});
