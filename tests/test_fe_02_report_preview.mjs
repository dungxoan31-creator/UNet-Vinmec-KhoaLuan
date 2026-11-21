import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { buildResearchDraft } from '../frontend/app/research-report-draft.js';
import { isVerifiedResearchEnvironment } from '../frontend/app/environment-notices.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const reportPreviewFile = path.resolve(__dirname, '../frontend/app/report-preview.js');
const tepChiMuc = path.resolve(__dirname, '../frontend/index.html');

const content = fs.readFileSync(reportPreviewFile, 'utf8');
const htmlChiMuc = fs.readFileSync(tepChiMuc, 'utf8');
const {
  buildVinmecReportData,
  formatDoctorWithTitle,
  formatOradsAttribution,
  formatReportMeasurements,
  hasCurrentReviewedRevision,
  mapWithConcurrency,
  renderReportDocument,
  reportImageDimensions,
  reportImageSourceMatchesMetadata,
  reportMaskSource,
  reportReviewStatus,
  renderVinmecReportMarkup,
  savedReviewMeasurements,
  withReportDecodeTimeout,
} = await import('../frontend/app/report-preview.js');

test('Vinmec preview leaves unsupported clinical fields blank and omits demo notices', () => {
  const missing = buildVinmecReportData({ study_id: 'study-without-report-fields' }, [], []);
  assert.equal(missing.patientDob, 'Chưa ghi nhận');
  assert.equal(missing.patientGender, 'Chưa ghi nhận');
  assert.equal(missing.clinicalDiagnosis, 'Chưa ghi nhận');
  assert.equal(missing.technique, 'Chưa ghi nhận');
  assert.equal(missing.r_size, 'Chưa có ảnh khám');
  assert.equal(missing.l_size, 'Chưa có ảnh khám');
  assert.equal(missing.c1, 'Chưa ghi nhận');
  assert.equal(missing.follow, 'Chưa ghi nhận');
  assert.equal(missing.doctorName, 'Chưa ghi nhận');

  const markup = renderVinmecReportMarkup(missing);
  assert.doesNotMatch(markup, /report-ruo-banner|report-synthetic-demo-banner|NGHIÊN CỨU RUO/);
  assert.match(markup, /PHIẾU KẾT QUẢ SIÊU ÂM BUỒNG TRỨNG/);
  assert.match(markup, /Bản xem trước · Dùng để đối chiếu nội bộ/);
  assert.doesNotMatch(markup, /Ngày ký|vm_signDate/);
  assert.doesNotMatch(markup, /1991|O-RADS 2|Theo dõi u nang buồng trứng|BS\.CKII\. Trương Thị Phượng/);
});

test('Vinmec preview formats doctor with title and full name properly', () => {
  assert.equal(formatDoctorWithTitle('BS. Nguyễn Hữu Dũng'), 'BS. Nguyễn Hữu Dũng');
  assert.equal(formatDoctorWithTitle('BSCKII. Trần Thị Thanh Vân'), 'BSCKII. Trần Thị Thanh Vân');
  assert.equal(formatDoctorWithTitle('ThS.BS. Lê Hoàng Yến'), 'ThS.BS. Lê Hoàng Yến');
  assert.equal(formatDoctorWithTitle('Nguyễn Văn A', 'BSCKI'), 'BSCKI Nguyễn Văn A');
  assert.equal(formatDoctorWithTitle('Nguyễn Văn B', 'Bác sĩ Sản Phụ khoa'), 'BS. Nguyễn Văn B');
  assert.equal(formatDoctorWithTitle('Nguyễn Văn C'), 'BS. Nguyễn Văn C');
  assert.equal(formatDoctorWithTitle('b3e10001-dc4c-4ade-837d-553311ed0001'), null);
  assert.equal(formatDoctorWithTitle(null), null);

  const dataPlain = buildVinmecReportData({
    study_id: 'study-plain-doc',
    doctor_name: 'Nguyễn Hữu Dũng',
    doctor_title: 'Bác sĩ Chẩn đoán hình ảnh',
  }, [], []);
  assert.equal(dataPlain.doctorName, 'BS. Nguyễn Hữu Dũng');

  const dataWithTitle = buildVinmecReportData({
    study_id: 'study-titled-doc',
    doctor_name: 'Trần Thị Thanh Vân',
    doctor_title: 'BSCKII.',
  }, [], []);
  assert.equal(dataWithTitle.doctorName, 'BSCKII. Trần Thị Thanh Vân');
});

test('Vinmec preview preserves clinical values supplied by the saved server record', () => {
  const data = buildVinmecReportData({
    study_id: 'study-with-saved-review',
    patient_birth_date: '1985-04-03',
    patient_age: 41,
    patient_gender: 'Nữ',
    clinical_diagnosis: 'Đau bụng dưới',
    order_name: 'Siêu âm qua ngả âm đạo',
    technique: 'Siêu âm 2D',
    reviewer_name: 'Bác sĩ A',
    follow_up: 'Theo dõi sau khi bác sĩ xác nhận',
  }, [], [{
    image: {
      laterality: 'L',
      mask: new Uint8Array([0]),
      review: { orads_score: 'O-RADS 4', morphology_description: 'Mô tả đã lưu' },
    },
    assets: [],
  }]);
  assert.equal(data.patientDob, '03/04/1985');
  assert.equal(data.patientAge, '41 tuổi');
  assert.equal(data.patientGender, 'Nữ');
  assert.equal(data.clinicalDiagnosis, 'Đau bụng dưới');
  assert.equal(data.orderName, 'Siêu âm qua ngả âm đạo');
  assert.equal(data.technique, 'Siêu âm 2D');
  assert.equal(data.c1, 'Mô tả đã lưu, phân loại O-RADS 4');
  assert.equal(data.doctorName, 'Bác sĩ A');
  assert.equal(data.follow, 'Theo dõi sau khi bác sĩ xác nhận');
});

test('report content requires a current, explicit revision with saved reviews for every image', () => {
  const reviewedCase = {
    review_revision: 4,
    images: [
      { review: { review_id: 'review-left', doctor_id: 'doctor-1' } },
      { review: { review_id: 'review-right', doctor_id: 'doctor-1' } },
    ],
  };

  assert.equal(typeof hasCurrentReviewedRevision, 'function');
  assert.equal(hasCurrentReviewedRevision(reviewedCase, 4), true);
  assert.equal(hasCurrentReviewedRevision(reviewedCase, null), false);
  assert.equal(hasCurrentReviewedRevision(reviewedCase, Number.NaN), false);
  assert.equal(hasCurrentReviewedRevision(reviewedCase, 3), false);
  assert.equal(hasCurrentReviewedRevision({ ...reviewedCase, images: [] }, 4), false);
  assert.equal(hasCurrentReviewedRevision({ ...reviewedCase, images: [{}] }, 4), false);
  assert.equal(
    hasCurrentReviewedRevision({ ...reviewedCase, images: [reviewedCase.images[0], {}] }, 4),
    false,
  );
});

test('report summary carries the facility header and contralateral status without inventing images', () => {
  const asset = [['data:image/png;base64,left', 'data:image/png;base64,left-overlay']];
  const baoCao = renderReportDocument({
    study_id: 'study-report-status',
    report_header: 'Cơ sở kiểm thử',
    ovary_side: 'LEFT',
    contralateral_status: 'NOT_VISUALIZED',
    images: [{ image_id: 'left-image', laterality: 'L', mask: new Uint8Array(512 * 512), review: null }],
  }, asset);
  assert.match(baoCao, /Cơ sở kiểm thử/);
  assert.match(baoCao, /BÊN PHẢI[\s\S]*?Không quan sát được/);
  assert.match(baoCao, /Chưa có ảnh khám bên này/);
  assert.doesNotMatch(baoCao, /alt="Ảnh gốc Buồng trứng phải"/);

  const absent = renderReportDocument({
    study_id: 'study-report-absent',
    ovary_side: 'RIGHT',
    contralateral_status: 'SURGICALLY_ABSENT',
    images: [{ image_id: 'right-image', laterality: 'R', mask: new Uint8Array(512 * 512), review: null }],
  }, [['data:image/png;base64,right', 'data:image/png;base64,right-overlay']]);
  assert.match(absent, /BÊN TRÁI[\s\S]*?Đã phẫu thuật cắt bỏ/);
});

test('report puts saved physician findings and images before technical provenance and keeps research IDs legible', () => {
  const researchId = `SYN-${'A'.repeat(64)}`;
  const baoCao = renderReportDocument({
    study_id: 'study-priority',
    patient_id: researchId,
    images: [{
      image_id: 'left-priority',
      laterality: 'L',
      mask: new Uint8Array(512 * 512),
      review: {
        review_id: 'review-priority',
        orads_score: 'O-RADS 2',
        morphology_description: 'Nang đơn thùy thành nhẵn',
        clinical_notes: 'Ghi chú bác sĩ kiểm thử',
      },
      prediction: { provenance: { model_name: 'Model RUO kiểm thử', checkpoint_sha256: 'abc123' } },
    }],
  }, [['data:image/png;base64,source', 'data:image/png;base64,overlay']]);
  const summaryEnd = baoCao.indexOf('class="report-page report-evidence-page"');
  const summary = baoCao.slice(0, summaryEnd);
  assert.match(summary, /Mô tả do bác sĩ ghi nhận/);
  assert.match(summary, /Nang đơn thùy thành nhẵn/);
  assert.match(summary, /O-RADS do bác sĩ ghi nhận/);
  assert.match(summary, /O-RADS 2/);
  assert.match(summary, /class="report-pseudonym-line"[\s\S]*?class="report-pseudonym"/);
  assert.ok(baoCao.indexOf('class="report-page report-evidence-page"') < baoCao.indexOf('THÔNG TIN HỖ TRỢ'));
  assert.ok(baoCao.indexOf('THÔNG TIN HỖ TRỢ') < baoCao.indexOf('abc123'));
  assert.match(baoCao, /Trang 1\/3/);
  assert.match(baoCao, /Trang 3\/3/);
});

test('report environment verification requires explicit RUO and clinical gate capabilities', () => {
  assert.equal(isVerifiedResearchEnvironment({}), false);
  assert.equal(isVerifiedResearchEnvironment({ synthetic_demo_mode: true }), false);
  assert.equal(isVerifiedResearchEnvironment({
    synthetic_demo_mode: false,
    research_use_only: true,
    clinical_production_ready: true,
    clinical_validation_status: 'BLOCKED',
  }), false);
  assert.equal(isVerifiedResearchEnvironment({
    synthetic_demo_mode: true,
    synthetic_demo_uploads_restricted: true,
    research_use_only: true,
    clinical_production_ready: false,
    clinical_validation_status: 'BLOCKED',
    case_workflow: false,
    research_export: false,
  }), true);
  assert.equal(isVerifiedResearchEnvironment({
    synthetic_demo_mode: false,
    synthetic_demo_uploads_restricted: false,
    research_use_only: true,
    clinical_production_ready: false,
    clinical_validation_status: 'BLOCKED',
    case_workflow: false,
    research_export: false,
  }), true);
});

test('report environment verification rejects contradictory synthetic and clinical workflow flags', () => {
  const verifiedSyntheticMode = {
    synthetic_demo_mode: true,
    synthetic_demo_uploads_restricted: true,
    research_use_only: true,
    clinical_production_ready: false,
    clinical_validation_status: 'BLOCKED',
    case_workflow: false,
    research_export: false,
  };
  assert.equal(isVerifiedResearchEnvironment(verifiedSyntheticMode), true);
  assert.equal(isVerifiedResearchEnvironment({
    ...verifiedSyntheticMode,
    synthetic_demo_uploads_restricted: false,
  }), false);
  assert.equal(isVerifiedResearchEnvironment({
    ...verifiedSyntheticMode,
    case_workflow: true,
  }), false);
  assert.equal(isVerifiedResearchEnvironment({
    ...verifiedSyntheticMode,
    research_export: true,
  }), false);
  assert.equal(isVerifiedResearchEnvironment({
    ...verifiedSyntheticMode,
    synthetic_demo_mode: false,
    synthetic_demo_uploads_restricted: true,
  }), false);
});

test('report images are reduced to a printable bound and invalid source dimensions fail closed', () => {
  assert.deepEqual(reportImageDimensions(800, 600), {
    width: 800,
    height: 600,
    downscaled: false,
  });
  assert.deepEqual(reportImageDimensions(6000, 4000), {
    width: 2048,
    height: 1365,
    downscaled: true,
  });
  assert.throws(() => reportImageDimensions(0, 600), /kích thước ảnh báo cáo không hợp lệ/i);
  assert.throws(() => reportImageDimensions(Number.MAX_SAFE_INTEGER + 1, 600), /kích thước ảnh báo cáo không hợp lệ/i);
  assert.equal(reportImageSourceMatchesMetadata({ width: 6000, height: 4000 }, 6000, 4000), true);
  assert.equal(reportImageSourceMatchesMetadata({ width: 512, height: 512 }, 6000, 4000), false);
  assert.equal(reportImageSourceMatchesMetadata({ width: 0, height: 512 }, 512, 512), false);
});

test('report image worker bounds concurrent decodes and stops scheduling after failure', async () => {
  let active = 0;
  let peak = 0;
  const ordered = await mapWithConcurrency([0, 1, 2, 3], 2, async (value) => {
    active += 1;
    peak = Math.max(peak, active);
    await new Promise((resolve) => setTimeout(resolve, 5));
    active -= 1;
    return value * 2;
  });
  assert.deepEqual(ordered, [0, 2, 4, 6]);
  assert.equal(peak, 2);

  const started = [];
  await assert.rejects(
    mapWithConcurrency([0, 1, 2], 1, async (value) => {
      started.push(value);
      if (value === 1) throw new Error('decode failed');
      return value;
    }),
    /decode failed/,
  );
  assert.deepEqual(started, [0, 1]);
});

test('report image decode has a bounded timeout and preserves decode errors', async () => {
  assert.equal(await withReportDecodeTimeout(Promise.resolve('decoded'), 50), 'decoded');
  await assert.rejects(
    withReportDecodeTimeout(new Promise(() => {}), 5),
    /giải mã ảnh báo cáo quá thời gian/i,
  );
  await assert.rejects(
    withReportDecodeTimeout(Promise.reject(new Error('decode error')), 50),
    /decode error/,
  );
});

test('saved review measurements never inherit warnings or geometry from an older prediction', () => {
  const anh = {
    review: { max_diameter_mm: 12, ortho_diameter_mm: 8, total_area_cm2: 0.5 },
    prediction: { measurements: { warning: 'STALE PREDICTION', total_area_px: 999, max_diameter_px: 999 } },
  };
  const result = savedReviewMeasurements(anh);
  assert.equal(result.calibrated, false, 'legacy physical values need calibration provenance before use');
  assert.equal(result.max_diameter_mm, null);
  assert.equal(result.max_diameter_px, undefined);
  assert.doesNotMatch(result.warning, /STALE PREDICTION/);
  assert.match(result.warning, /nguồn hiệu chuẩn cần xác nhận.*hiển thị theo pixel/i);
  anh.review.hitl_feedback = {
    measurement_context: {
      version: 1, status: 'AVAILABLE', calibration_source: 'DICOM', warning: 'Cảnh báo mask đã duyệt',
    },
  };
  assert.equal(savedReviewMeasurements(anh).calibrated, true);
  assert.equal(savedReviewMeasurements(anh).max_diameter_mm, 12);
  assert.equal(savedReviewMeasurements(anh).warning, 'Cảnh báo mask đã duyệt');
  anh.review.hitl_feedback.measurement_context.status = 'UNAVAILABLE';
  assert.match(savedReviewMeasurements(anh).warning, /nguồn hiệu chuẩn cần xác nhận.*hiển thị theo pixel/i);
  anh.review.hitl_feedback.measurement_context.status = 'AVAILABLE';
  anh.review.max_diameter_mm = null;
  assert.equal(savedReviewMeasurements(anh).calibrated, true, 'D2 can be the only calibrated caliper');
});

test('report suppresses saved physical measurements without trusted calibration provenance', () => {
  const saved = savedReviewMeasurements({
    review: {
      max_diameter_mm: 12,
      ortho_diameter_mm: 8,
      total_area_cm2: 0.42,
      hitl_feedback: {
        measurement_context: {
          version: 1,
          status: 'AVAILABLE',
          calibration_source: 'UNKNOWN',
        },
      },
    },
  });
  assert.equal(saved.calibrated, false);
  assert.equal(saved.max_diameter_mm, null);
  assert.equal(saved.ortho_diameter_mm, null);
  assert.equal(saved.total_area_cm2, null);
  assert.match(saved.warning, /nguồn hiệu chuẩn cần xác nhận.*hiển thị theo pixel/i);

  const untrustedImageMeasurements = formatReportMeasurements({
    mask: new Uint8Array([1]),
    measurements: {
      calibrated: true,
      calibration_source: 'UNKNOWN',
      max_diameter_mm: 12,
      ortho_diameter_mm: 8,
      total_area_cm2: 0.42,
      max_diameter_px: 120,
      ortho_diameter_px: 80,
      total_area_px: 420,
    },
  });
  assert.match(untrustedImageMeasurements, /120\.00 × 80\.00 px/);
  assert.match(untrustedImageMeasurements, /420\.00 px²/);
  assert.doesNotMatch(untrustedImageMeasurements, /12\.00 × 8\.00 mm|42\.00 mm²/);

  const untrustedManualCaliper = formatReportMeasurements({
    mask: new Uint8Array([1]),
    measurements: { calibrated: false, max_diameter_px: 120, total_area_px: 420 },
    review: {
      hitl_feedback: {
        manual_calipers: [{ label: 'D1', points: [[10, 20], [110, 20]] }],
        manual_measurements: {
          D1: {
            diameter_px: 100,
            diameter_mm: 10,
            calibrated: true,
            calibration_source: 'UNKNOWN',
          },
        },
      },
    },
  });
  assert.match(untrustedManualCaliper, /100\.00 × Chưa ghi nhận px/);
  assert.doesNotMatch(untrustedManualCaliper, /10\.00 mm/);
});

test('overlay status distinguishes saved review from an unreviewed model mask', () => {
  assert.equal(reportReviewStatus({}), 'Chưa có mask');
  assert.equal(reportReviewStatus({ prediction: { rle_mask: { counts: [1] } } }), 'Mask AI chưa được rà soát');
  assert.equal(
    reportReviewStatus({ review: { review_id: 'review-L', verified_mask_rle: { counts: [1] } } }),
    'Mask đã được bác sĩ rà soát',
  );
  assert.equal(
    reportReviewStatus({ review: { review_id: 'review-L' } }),
    'Đã lưu lần rà soát · mask chưa xác nhận',
  );
});

assert.equal(
  reportMaskSource({ review: { verified_mask_rle: { counts: [1] } } }),
  'Lớp phủ đã được rà soát',
);
assert.equal(
  reportMaskSource({ prediction: { rle_mask: { counts: [1] } } }),
  'Lớp phủ AI · chưa rà soát',
);
assert.equal(reportMaskSource({}), 'Nguồn lớp phủ chưa xác định');

assert.equal(
  formatOradsAttribution({ review: { orads_score: 'O-RADS 3' } }),
  '<strong>O-RADS 3</strong>',
  'The O-RADS field must show the saved value once, without a duplicated label.',
);
assert.equal(
  formatOradsAttribution({}),
  '<strong>Chưa ghi nhận</strong>',
  'An absent O-RADS value must not read like a CDSS classification.',
);
for (const missingImage of [null, undefined]) {
  assert.equal(
    formatOradsAttribution(missingImage),
    '<strong>Chưa ghi nhận</strong>',
    'A missing image record must not break report rendering or imply a classification.',
  );
}
assert.equal(
  formatOradsAttribution({ orads: '<script>alert(1)</script>' }),
  '<strong>&lt;script&gt;alert(1)&lt;/script&gt;</strong>',
  'Dynamic O-RADS text must remain escaped in the printed report.',
);
assert(
  content.includes('${formatOradsAttribution(anh)}'),
  'The report template must use the clinician-attribution formatter.',
);

const danhSachHangMatNaRong = formatReportMeasurements({
  mask: new Uint8Array(512 * 512),
  measurements: {
    has_lesion: false,
    calibrated: true,
    max_diameter_mm: 0,
    ortho_diameter_mm: 0,
    total_area_cm2: 0,
  },
});
assert(danhSachHangMatNaRong.includes('Chưa có vùng phân đoạn trong mask để hiển thị số đo'));
assert(!danhSachHangMatNaRong.includes('chẩn đoán'));
assert(!danhSachHangMatNaRong.includes('0.00'));

const measuredRows = formatReportMeasurements({
  mask: new Uint8Array([1]),
  measurements: {
    calibrated: true,
    max_diameter_mm: 12.5,
    ortho_diameter_mm: 8,
    total_area_cm2: 0.42,
    calibration_source: 'DICOM',
  },
});
const excludedRegionRows = formatReportMeasurements({
  mask: new Uint8Array([1]),
  measurements: { calibrated: false, total_area_px: 900, warning: 'Vùng nhỏ bị loại <script>' },
});
assert(excludedRegionRows.includes('Vùng nhỏ bị loại &lt;script&gt;'));
assert(!excludedRegionRows.includes('<script>'));
assert(measuredRows.includes('12.50 × 8.00 mm'));
assert(measuredRows.includes('42.00 mm²'));
assert(measuredRows.includes('Nguồn số đo: Nguồn lớp phủ chưa xác định.'));
const danhSachHangCaliperBacSiLamSang = formatReportMeasurements({
  mask: new Uint8Array([1]),
  measurements: { calibrated: false, max_diameter_px: 88, ortho_diameter_px: 44, total_area_px: 1 },
  review: {
    hitl_feedback: {
      manual_calipers: [{ label: 'D1', points: [[10, 20], [110, 20]], coordinate_space: 'decoded-source-image' }],
      manual_measurements: { D1: { diameter_px: 100, diameter_mm: null, calibrated: false } },
    },
  },
});
assert(danhSachHangCaliperBacSiLamSang.includes('100.00 × Chưa ghi nhận px'));
assert(danhSachHangCaliperBacSiLamSang.includes('D₁/D₂ theo caliper bác sĩ đã lưu'));
assert(!danhSachHangCaliperBacSiLamSang.includes('88.00'), 'manual caliper values take precedence over mask proxies');
assert(
  content.includes('hitl_feedback?.manual_calipers'),
  'Saved source-coordinate calipers must be rendered in the report overlay.',
);
assert(
  content.includes('formatReportMeasurements(anh)'),
  'The report table must use its tested measurement formatter.',
);

// FE-02: report-preview.js must render saved O-RADS and morphology description
assert(
  content.includes('orads_score') || content.includes('Phân loại O-RADS'),
  "FE-02 VULNERABILITY: report-preview.js does not render saved O-RADS classification!"
);
assert(
  content.includes('morphology_description'),
  "FE-02 VULNERABILITY: report-preview.js does not render saved morphology description!"
);
assert(
  content.includes('Mô tả và O-RADS hiển thị từ bản ghi rà soát'),
  'The printed report must not attribute AI-derived measurements or unsupported clinical labels to the clinician.',
);
assert(
  !content.includes('window.prompt') && !content.includes('window.confirm'),
  'Research export must not treat client-entered approval or consent as verified evidence.'
);
assert(
  content.includes('printBtn.disabled = !readiness.canPrint'),
  'Print must still respect the report readiness gate.'
);

const cssBaoCao = fs.readFileSync(
  path.resolve(__dirname, '../frontend/css/report-preview.css'),
  'utf8',
);
const printImageRule = cssBaoCao.match(
  /@media print[\s\S]*?#printRoot \.report-image-pair img\s*\{([^{}]*)\}/,
);
assert(printImageRule, 'The active print stylesheet must bound report image height.');
assert.match(printImageRule[1], /max-height:\s*62mm/);
assert.match(printImageRule[1], /height:\s*62mm/);
assert.match(printImageRule[1], /object-fit:\s*contain/);
assert.match(cssBaoCao, /\.report\s*\{[^}]*font:\s*14px\/1\.5/s, 'Report body text should remain comfortably readable.');
assert.match(cssBaoCao, /\.report-case-block dt,[\s\S]*?font-size:\s*12px/, 'Field labels should not fall back to tiny print.');
assert.match(cssBaoCao, /\.report-result-side h3,[\s\S]*?background:\s*#f1f2f3/, 'Left/right sections need a visible neutral header band.');
assert.match(htmlChiMuc, /report-preview\.css/);
assert.match(cssBaoCao, /\.report-page \+ \.report-page\s*\{[^}]*break-before:\s*page/s);
assert.match(cssBaoCao, /#printRoot \.report-result-side,[\s\S]*?break-inside:\s*avoid/s);
assert.match(cssBaoCao, /\.report-evidence-grid\.single-column\s*\{[^}]*grid-template-columns:\s*minmax\(0, 1fr\)/s);
assert.match(cssBaoCao, /\.report-patient-line \.report-pseudonym-line\s*\{[^}]*grid-column:\s*1\s*\/\s*-1/s);
assert.match(cssBaoCao, /\.report-pseudonym\s*\{[^}]*white-space:\s*nowrap/s);
assert.match(content, /study\.visit_no/);
assert.match(content, /KẾT QUẢ KHÁM/);
assert.match(content, /Trang 1\/\$\{pageCount\}/);
assert.match(content, /Trang \$\{index \+ 2\}\/\$\{pageCount\}/);
test('synthetic report shows its research provenance', () => {
  const study = { study_id: 'report-example', images: [] };
  const standard = renderReportDocument(study, []);
  const synthetic = renderReportDocument({ ...study, is_demo: true }, []);
  for (const notice of [
    /THÔNG TIN NGHIÊN CỨU RUO/, /Chỉ dùng cho nghiên cứu kỹ thuật/, /Không phải kết quả chẩn đoán/,
  ]) {
    assert.doesNotMatch(standard, notice);
    assert.match(synthetic, notice);
  }
});
assert.doesNotMatch(content, /class="ruo-safety-banner"/);
assert.doesNotMatch(htmlChiMuc, /Hỗ trợ rà soát hình ảnh siêu âm · Nội dung do bác sĩ xem xét/);
assert.doesNotMatch(content, /buildPatientSummaryData|patientFriendlyPanel|patient-friendly-summary-panel/);
assert.doesNotMatch(content, /Bình thường \/ Nang sinh lý|nang cơ năng \/ hoàng thể lành tính|Lời khuyên dành cho bạn/);
assert.doesNotMatch(content, /Không dùng cho chăm sóc bệnh nhân|Chưa được xác thực lâm sàng|Không thay thế đánh giá của bác sĩ/);
assert.doesNotMatch(content, /LỜI DẶN DÀNH CHO BỆNH NHÂN|Đa số các nang buồng trứng là sinh lý hoặc lành tính/);
assert.match(content, /THÔNG TIN HỖ TRỢ/);
const printableTemplate = content.slice(
  content.indexOf('function renderReportDocument'),
  content.indexOf('async function reportImages'),
);
const supportTemplate = content.slice(
  content.indexOf('function reportTechnicalInformation'),
  content.indexOf('function renderReportDocument'),
);
assert.match(supportTemplate, /Reviewer ID/);
assert.match(supportTemplate, /anh\.review\?\.doctor_id/);
assert.match(printableTemplate, /reportTechnicalInformation\(orderedImages\)/);
assert.match(printableTemplate, /orderedImages\.map\(\(entry, index\)/);

const multiStillReport = renderReportDocument({
  study_id: 'study-multi-report',
  study_code: 'CASE-MULTI',
  patient_id: 'PID-001',
  visit_no: '000123',
  study_date: '2026-10-27',
  review_revision: 3,
  images: ['L', 'L', 'R'].map((laterality, index) => ({
    image_id: `image-${index + 1}`,
    laterality,
    mask: new Uint8Array(512 * 512),
    review: null,
    prediction: null,
  })),
}, [
  ['data:image/png;base64,original1', 'data:image/png;base64,overlay1', true],
  ['data:image/png;base64,original2', 'data:image/png;base64,overlay2'],
  ['data:image/png;base64,original3', 'data:image/png;base64,overlay3'],
]);
assert.equal((multiStillReport.match(/class="report-page report-evidence-page"/g) || []).length, 3);
assert.match(multiStillReport, /Trang 1\/5/);
assert.match(multiStillReport, /Trang 5\/5/);
assert.match(multiStillReport, /Ảnh 1/);
assert.match(multiStillReport, /Ảnh 3/);
assert.match(multiStillReport, /BẢN HIỂN THỊ GIẢM ĐỘ PHÂN GIẢI; xem ảnh nguồn trong hệ thống/);

const reversedSideReport = renderReportDocument({
  study_id: 'study-reversed-sides',
  images: [
    { image_id: 'image-right-first', laterality: 'R', mask: new Uint8Array(512 * 512), review: null },
    { image_id: 'image-left-second', laterality: 'L', mask: new Uint8Array(512 * 512), review: null },
  ],
}, [
  ['data:image/png;base64,right-original', 'data:image/png;base64,right-overlay'],
  ['data:image/png;base64,left-original', 'data:image/png;base64,left-overlay'],
]);
assert.ok(
  reversedSideReport.indexOf('HÌNH ẢNH KHÁM · ẢNH 1') < reversedSideReport.indexOf('HÌNH ẢNH KHÁM · ẢNH 2'),
  'Report image numbers must follow the rendered left-to-right page order.',
);

console.log('PASS: FE-02 report content, dynamic A4 pagination, and Visit No');

test('test_research_report_preview_renders_html_like_text_as_inert', () => {
  const literal = '<img src=x onerror=alert(1)>';
  const draft = buildResearchDraft({
    visitNumber: 'CASE-HTML',
    image: {
      laterality: 'L',
      review: { clinical_notes: literal },
      measurements: {},
    },
  });

  assert.ok(draft.text.includes(literal), 'Clinician-entered text is preserved as data.');
  assert.equal(draft.text.includes('<script>'), false);
});

test('report has no automatic patient-facing classification or care advice', () => {
  const baoCao = renderReportDocument({
    study_id: 'ruo-source-unverified',
    images: [{ image_id: 'image-ruo', laterality: 'L', mask: new Uint8Array(512 * 512), review: null }],
  }, [['data:image/png;base64,source', 'data:image/png;base64,overlay']]);
  assert.doesNotMatch(baoCao, /THÔNG TIN NGHIÊN CỨU RUO/);
  assert.doesNotMatch(baoCao, /Chỉ dùng cho nghiên cứu kỹ thuật/);
  assert.doesNotMatch(baoCao, /Không phải kết quả chẩn đoán/);
  assert.doesNotMatch(baoCao, /Không dùng cho chăm sóc bệnh nhân|Chưa được xác thực lâm sàng|Không thay thế đánh giá của bác sĩ/);
  assert.doesNotMatch(baoCao, /Bình thường|lành tính|tái khám|hướng xử trí|xác suất ác tính/iu);
});

test('report header shows persisted birth date and gender in Vietnamese, never a raw code', () => {
  const full = buildVinmecReportData({ study_id: 's', patient_birth_date: '1990-02-03', patient_gender: 'female' }, [], []);
  assert.equal(full.patientDob, '03/02/1990');
  assert.equal(full.patientGender, 'Nữ');
  const yearOnly = buildVinmecReportData({ study_id: 's', patient_birth_date: '1985', patient_gender: 'unknown' }, [], []);
  assert.equal(yearOnly.patientDob, '1985');
  assert.equal(yearOnly.patientGender, 'Chưa ghi nhận');
});

test('report trusts the viewer calibration tag the server writes (manual_caliper)', () => {
  // POST /api/images/{id}/calibrate stores calibration_source "manual_caliper" by default.
  const saved = savedReviewMeasurements({
    review: {
      max_diameter_mm: 12,
      ortho_diameter_mm: 8,
      total_area_cm2: 0.42,
      hitl_feedback: {
        measurement_context: { version: 1, status: 'AVAILABLE', calibration_source: 'manual_caliper' },
      },
    },
  });
  assert.equal(saved.calibrated, true);
  assert.equal(saved.max_diameter_mm, 12);

  const html = formatReportMeasurements({
    mask: new Uint8Array([1]),
    measurements: {
      calibrated: true,
      calibration_source: 'manual_caliper',
      max_diameter_mm: 12,
      ortho_diameter_mm: 8,
      total_area_cm2: 0.42,
      max_diameter_px: 120,
      ortho_diameter_px: 80,
      total_area_px: 420,
    },
  });
  assert.match(html, /12\.00 × 8\.00 mm/);
  assert.match(html, /Nguồn hiệu chuẩn: nhập tay/);
  assert.doesNotMatch(html, /pixel/);
});

test('Vinmec report header embeds hospital address into span#vm_departmentName', () => {
  const customAddr = 'Số 720A Điện Biên Phủ, Phường 22, Quận Bình Thạnh, TP. Hồ Chí Minh.';
  const data = buildVinmecReportData({
    study_id: 'study-addr-test',
    facility_address: customAddr,
  }, [], []);
  assert.equal(data.departmentName, customAddr);

  const markup = renderVinmecReportMarkup(data);
  assert.match(markup, /<span id="vm_departmentName">Số 720A Điện Biên Phủ, Phường 22, Quận Bình Thạnh, TP\. Hồ Chí Minh\.<\/span>/);

  const defaultData = buildVinmecReportData({ study_id: 'study-default-addr' }, [], []);
  assert.equal(defaultData.departmentName, 'Số 458 Minh Khai, Phường Vĩnh Tuy, Quận Hai Bà Trưng, Hà Nội.');
  const defaultMarkup = renderVinmecReportMarkup(defaultData);
  assert.match(defaultMarkup, /<span id="vm_departmentName">Số 458 Minh Khai, Phường Vĩnh Tuy, Quận Hai Bà Trưng, Hà Nội\.<\/span>/);
});

test('print editor only exposes fields that have no saved server source', async () => {
  const { VINMEC_PRINT_ONLY_FIELDS } = await import('../frontend/app/report-preview.js');
  for (const locked of ['patientName','patientId','patientDob','patientGender','rpid','r_size','r_lesion',
    'r_measure','l_size','l_note','c1','c2','follow','signDate','doctorTitle','doctorName','completedDate'])
    assert.ok(!VINMEC_PRINT_ONLY_FIELDS?.includes(locked), locked);
  assert.doesNotMatch(content, /vinmec-up|readAsDataURL/);
  assert.match(content, /Bổ sung khi in · không lưu vào hồ sơ/);
});

