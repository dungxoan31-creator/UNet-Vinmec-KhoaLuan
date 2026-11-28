import fs from "node:fs";
import assert from "node:assert/strict";
import test from "node:test";
import { aiMeasurementsMarkup, follicleCandidateMm, isFollicleSized } from "../frontend/app/viewer-ai-measurements.js";

const calibratedPrediction = {
  confidence_score: 0.8,
  provenance: { pixel_spacing_mm: 0.125 },
  measurements: {
    total_lesions: 2,
    calibrated: true,
    calibration_source: "DICOM",
    max_diameter_mm: 11.2,
    ortho_diameter_mm: 7.5,
    ortho_diameter_px: 60,
    total_area_cm2: 0.82,
    total_area_px: 5248,
    lesion_caliper_reliability: { status: "MANUAL_CALIPER_RECOMMENDED" },
    lesions: [{ max_diameter_px: 90, max_diameter_mm: 11.2, perimeter_px: 251, perimeter_mm: 31.4, area_cm2: 0.5 }, { area_px: 100 }],
    follicles: {
      count: 3,
      count_in_range: 1,
      items: [{ diameter_px: 32, diameter_mm: 4, area_px: 804, in_pcos_range: true }, {}, { diameter_px: 1600, diameter_mm: 200 }],
      diameters_px: [32, 8, 1600],
      diameters_mm: [4, 1, 200],
    },
  },
};

test("calibrated measurements show mm only, secondary values collapsed, D1/D2 left to the primary summary", () => {
  const html = aiMeasurementsMarkup(calibratedPrediction);
  assert.doesNotMatch(html, /\d px/, "no pixel tail once a trusted mm scale exists");
  assert.doesNotMatch(html, /Số vùng AI phân đoạn|đường kính lớn nhất/, "D1/D2 and region count are not repeated here");
  assert.match(html, /<details class="ai-measurement-details"><summary>Chi tiết kỹ thuật/);
  // The visible manual-caliper advice is the viewer warning banner; this block keeps the detailed reason.
  const viewerCode = fs.readFileSync(new URL("../frontend/app/viewer.js", import.meta.url), "utf8");
  assert.match(viewerCode, /"Nên đặt caliper thủ công: mask kém tin cậy cho đo D1\/D2"/, "the manual-caliper advice is visible, not buried in details");
  assert.doesNotMatch(html, /Lưới đo pixel/);
  assert.match(html, /0,8 cm²/);
  assert.match(html, /31,4 mm/);
  assert.match(html, /0,125 mm\/px/);
  assert.match(html, /80 %/);
  assert.match(html, /Nên kiểm tra lại bằng caliper thủ công/);
  assert.match(html, /<h5>Vùng 2<\/h5>/);
  assert.match(html, /Đường kính tương đương<\/dt><dd>[^<]*mm/);
  assert.doesNotMatch(html, /<dt>D3<\/dt>/, "unknown D3 is omitted, not labelled missing");
  assert.doesNotMatch(html, /Chưa có số liệu/);
});

test("lesion-sized candidates (> 10 mm) never appear as follicles", () => {
  const html = aiMeasurementsMarkup(calibratedPrediction);
  // Count and per-follicle list live in the summary and the follicle tool, not repeated here.
  assert.doesNotMatch(html, /Số vùng nghi nang AI phát hiện|<h5>Vùng nghi nang/);
  assert.match(html, /Nang noãn 2–9 mm \(AI ước tính\)<\/dt><dd>1</);
  assert.doesNotMatch(html, /200 mm/);
  const m = calibratedPrediction.measurements;
  assert.equal(isFollicleSized(m, m.follicles.items[2], 2), false);
  assert.equal(isFollicleSized(m, m.follicles.items[0], 0), true);

  const onlyLarge = aiMeasurementsMarkup({ measurements: { ...m, follicles: { count: 1, items: [{ diameter_mm: 205.9 }] } } });
  assert.doesNotMatch(onlyLarge, /nang noãn/i, "a large lesion hides the follicle section entirely");

  // Without a trusted scale the size is unknown, so nothing is filtered or converted.
  const uncalibrated = { ...m, calibrated: false };
  assert.equal(follicleCandidateMm(uncalibrated, { diameter_mm: 200 }), null);
  assert.equal(isFollicleSized(uncalibrated, { diameter_mm: 200 }), true);
  // Source-grid pixels convert with the trusted spacing.
  assert.equal(follicleCandidateMm({ calibrated: true, calibration_source: "MANUAL", pixel_spacing_mm: 0.5,
    coordinate_space: "decoded-source-image" }, { diameter_px: 40 }), 20);
});

test("uncalibrated measurements fall back to pixels; unverified physical values stay out", () => {
  const html = aiMeasurementsMarkup({
    measurements: {
      total_lesions: 1, calibrated: true, calibration_source: "UNKNOWN",
      total_area_px: 1200, total_area_cm2: 42, d3_mm: 42, total_volume_cm3: 42,
      follicles: { analysis_status: "FAILED", count: 42, items: [{ diameter_px: 42 }] },
    },
  });
  assert.match(html, /1\.200 px²/);
  assert.match(html, /chưa tách được/);
  assert.doesNotMatch(html, /Số vùng nghi nang AI phát hiện/, "failed analysis shows no count row");
  assert.doesNotMatch(html, /\b42\b/);
  assert.doesNotMatch(html, /<h5>Vùng nghi nang/);
  assert.equal(aiMeasurementsMarkup({ measurements: {} }), "");
  assert.equal(aiMeasurementsMarkup(null), "");
});

test("auto_scalebar provides provisional mm estimates labeled pending confirmation", () => {
  const html = aiMeasurementsMarkup({
    confidence_score: 0.95,
    measurements: {
      total_lesions: 1,
      calibrated: false,
      calibration_source: "auto_scalebar",
      detected_pixel_spacing_mm: 0.2,
      total_area_px: 5000,
      lesions: [{ max_diameter_px: 200, ortho_diameter_px: 150, area_px: 5000, perimeter_px: 300 }],
      follicles: { count: 2, items: [{ diameter_px: 25 }, { diameter_px: 30 }] },
    },
  });
  assert.match(html, /Thước đo AI \(chờ xác nhận\)/);
  assert.match(html, /Nang noãn 2–9 mm \(thước AI ước tính\)<\/dt><dd>2</);
  assert.match(html, /40 mm/);
  assert.match(html, /30 mm/);
  assert.doesNotMatch(html, /\d px\b/);
});
