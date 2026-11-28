import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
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
  updateDoctorSignature,
  withReportDecodeTimeout,
} = await import('../frontend/app/report-preview.js');
const { state } = await import('../frontend/app/state.js');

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
  assert.doesNotMatch(markup, /report-ruo-banner|report-synthetic-demo-banner|NGHIÊN CỨU RUO|vinmec-ruo/);
  assert.doesNotMatch(markup, /Tài liệu nghiên cứu RUO/);
  assert.match(markup, /PHIẾU KẾT QUẢ SIÊU ÂM BUỒNG TRỨNG/);
  assert.doesNotMatch(markup, /Bản xem trước · Dùng để đối chiếu nội bộ/);
  assert.doesNotMatch(markup, /Ngày ký|vm_signDate/);
  assert.doesNotMatch(markup, /1991|O-RADS 2|Theo dõi u nang buồng trứng|BS\.CKII\. Trương Thị Phượng/);
  assert.doesNotMatch(markup, /Túi cùng Douglas|vm_douglas/);
  assert.doesNotMatch(markup, /class="vinmec-barcode"/);
});

test('Vinmec report barcode encodes the six-digit visit number with its leading zeros', () => {
  const markup = renderVinmecReportMarkup(buildVinmecReportData({
    visit_no: '000109', patient_code: 'PID-2611-0214',
  }));
  const barcode = markup.match(/<svg class="vinmec-barcode"[\s\S]*?<\/svg>/)?.[0];
  assert.ok(barcode);
  assert.match(barcode, /viewBox="0 0 125 50"/);
  assert.match(barcode, /aria-label="Mã vạch Code 128 của phiếu 000109"/);
  assert.match(markup, /<b id="vm_rpid">000109<\/b>/);

  const bars = [...barcode.matchAll(/M(\d+) 0h(\d+)v50h-\d+z/g)]
    .map(([, x, width]) => [Number(x), Number(width)]);
  const modules = Array(125).fill('0');
  for (const [x, width] of bars) modules.fill('1', x, x + width);
  const runs = modules.join('').match(/1+|0+/g).map(run => run.length).join('');
  // Quiet zones, start B, six data symbols, checksum 86, stop, quiet zone.
  assert.equal(runs, '12' + ['211214', '123122', '123122', '123122', '123221',
    '123122', '321122', '411212', '2331112'].join('') + '12');
  assert.doesNotMatch(renderVinmecReportMarkup(buildVinmecReportData({
    visit_no: '<bad>', patient_code: 'PID-2611-0214',
  })), /class="vinmec-barcode"/);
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
    report_status: 'APPROVED',
    report_signoff: { doctor_name: 'Nguyễn Hữu Dũng', doctor_title: 'Bác sĩ Chẩn đoán hình ảnh' },
  }, [], []);
  assert.equal(dataPlain.doctorName, 'BS. Nguyễn Hữu Dũng');

  const dataWithTitle = buildVinmecReportData({
    study_id: 'study-titled-doc',
    report_status: 'APPROVED',
    report_signoff: { doctor_name: 'Trần Thị Thanh Vân', doctor_title: 'BSCKII.' },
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
    assigned_physician_name: 'Bác sĩ A',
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
  assert.equal(data.c1, 'Chưa ghi nhận');
  assert.equal(data.doctorName, 'Bác sĩ A');
  assert.equal(data.follow, 'Chưa ghi nhận');
  const markup = renderVinmecReportMarkup(data);
  assert.match(markup, /Tuổi lúc khám<\/span><strong id="vm_patientAge">41 tuổi</);
  assert.match(markup, /Chỉ định lâm sàng<\/span><strong id="vm_clinicalDiagnosis">Đau bụng dưới</);
  assert.match(markup, /Kỹ thuật<\/span><strong id="vm_technique">Siêu âm 2D</);
});

test('Vinmec explains the doctor-selected O-RADS tier in plain language', () => {
  const markup = renderVinmecReportMarkup(buildVinmecReportData({ images: [
    { image_id: 'r', laterality: 'R', review: { review_id: 'x', doctor_id: 'd', orads_score: 'O-RADS 2' } },
  ] }));
  assert.match(markup, /Phân tầng O-RADS<\/i><span>O-RADS 2 – gần như chắc chắn lành tính \(nguy cơ ác tính &lt; 1%\)</);
  const empty = renderVinmecReportMarkup(buildVinmecReportData({ study_id: 's' }, [], []));
  assert.doesNotMatch(empty, /vm_clinicalDiagnosis">|vm_technique">|vm_patientAge">/, "unknown context stays hidden");
});

test('Vinmec uses persisted sign-off and keeps unknown findings and unsigned reports explicit', () => {
  const entry = { image: { laterality: 'L', review: { review_id: 'review', doctor_id: 'doctor', clinical_notes: 'Ghi chú trái' } }, assets: ['source', ''] };
  const study = { study_date: '2025-01-02', patient_age: '0', report_status: 'APPROVED', reviewer_name: 'Người rà soát' };
  const missing = buildVinmecReportData(study, [], [entry]);
  assert.equal(missing.isApproved, false);
  assert.equal(missing.doctorName, 'Chưa ghi nhận');
  assert.equal(missing.patientAge, '0 tuổi');
  const markup = renderVinmecReportMarkup(missing);
  assert.doesNotMatch(markup, /Hình thái bình thường|không thấy khối/);
  assert.match(markup, /Ghi chú trái/);
  const signed = buildVinmecReportData({ ...study, report_signoff: {
    status: 'APPROVED', doctor_name: 'Người ký', conclusion: 'Kết luận đã ký', recommendations: 'Đề nghị đã ký',
  } }, [], [entry]);
  assert.equal(signed.doctorName, 'BS. Người ký');
  assert.equal(signed.c1, 'Kết luận đã ký');
  assert.equal(signed.follow, 'Đề nghị đã ký');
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
  assert.match(baoCao, /BÊN PHẢI[\s\S]*?Không quan sát thấy buồng trứng/);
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
  assert.equal(defaultData.departmentName, '');
  const defaultMarkup = renderVinmecReportMarkup(defaultData);
  assert.match(defaultMarkup, /<span id="vm_departmentName" hidden><\/span>/);
});

test('report uses saved review only for physical measurements and keeps zero counts', () => {
  const image = {
    image_id: 'right', laterality: 'R',
    review: {
      review_id: 'review-right',
      doctor_id: 'doctor',
      max_diameter_mm: 22,
      ortho_diameter_mm: 10,
      hitl_feedback: {
        measurement_context: { version: 1, status: 'AVAILABLE', calibration_source: 'DICOM' },
        manual_measurements: { D1: { diameter_mm: 18, calibrated: true, calibration_source: 'DICOM' } },
        follicle_review: { confirmed: true, marks: [] },
        doppler_score: 0,
      },
    },
  };
  const data = buildVinmecReportData({ images: [image] });
  const markup = renderVinmecReportMarkup(data);
  assert.match(markup, /id="vm_r_measure">D1 18,0 mm<\/span>/);
  assert.doesNotMatch(markup, /D2 10|22[.,]0+ mm/);
  assert.match(markup, /Số nang noãn đã xác nhận trên ảnh<\/i><span>0<\/span>/);
  assert.match(markup, /id="vm_r_doppler">0<\/span>/);
  image.review.hitl_feedback.manual_measurements.D1.calibrated = false;
  assert.doesNotMatch(renderVinmecReportMarkup(buildVinmecReportData({ images: [image] })), /18\.00 mm|22\.00 mm/);
});

test('Vinmec prints at most two selected source images and omits unconfirmed findings', () => {
  const review = { review_id: 'saved', doctor_id: 'doctor' };
  const study = {
    menopausal_status: 'POST',
    follow_up: 'Theo dõi chưa duyệt',
    reviewer_name: 'Bác sĩ không phụ trách',
    report_status: 'APPROVED',
    report_signoff: { conclusion: 'Kết luận đã duyệt', orads_category: 'O-RADS 5' },
    images: [
      { image_id: 'right', laterality: 'R', review: { ...review, orads: '2' } },
      { image_id: 'right-second', laterality: 'R', review: { ...review, orads: '3' } },
      { image_id: 'left', laterality: 'L', review },
      { image_id: 'excluded', laterality: 'L', review: { ...review, disposition: 'EXCLUDED' } },
      { image_id: 'draft', laterality: 'L', review: { ...review, review_status: 'DRAFT', orads: '4' } },
    ],
  };
  const data = buildVinmecReportData(study, [
    ['right-original', 'ai-layer', false, 'ai'],
    ['right-second-original'],
    ['left-original', 'reviewed-layer', false, 'verified', 'manual-caliper'],
    ['excluded-original'],
    ['draft-original'],
  ]);
  const markup = renderVinmecReportMarkup(data);
  assert.match(markup, /src="right-original"/);
  assert.match(markup, /src="left-original"/);
  assert.match(markup, /Ảnh số 01[\s\S]*?Ảnh số 02/);
  assert.match(markup, /Đã mãn kinh/);
  assert.match(markup, /O-RADS 2[\s\S]*?O-RADS 3/);
  assert.doesNotMatch(markup, /right-second-original|ai-layer|reviewed-layer|manual-caliper|excluded-original|draft-original|O-RADS [45]|Theo dõi chưa duyệt|Bác sĩ không phụ trách/);
  const selected = renderVinmecReportMarkup(data, new Set(['right-second']));
  assert.match(selected, /src="right-second-original"/);
  assert.doesNotMatch(selected, /src="right-original"|src="left-original"|Ảnh số 02/);
});

test('Vinmec omits the notice under the title when the preview suppresses it', () => {
  const data = buildVinmecReportData({ study_id: 'reviewed-research-report' });
  assert.doesNotMatch(renderVinmecReportMarkup({ ...data, documentStatus: '' }), /vinmec-report-disclosure/);
  assert.match(renderVinmecReportMarkup({ ...data, documentStatus: 'DỮ LIỆU TỔNG HỢP' }),
    /<strong>DỮ LIỆU TỔNG HỢP<\/strong>/);
});

test('Vinmec distinguishes missing results from documented contralateral findings', () => {
  for (const [status, expected] of [
    ['UNKNOWN', 'Chưa ghi nhận kết quả'],
    ['NOT_VISUALIZED', 'Không quan sát thấy buồng trứng'],
    ['NORMAL', 'Đã quan sát, không phát hiện bất thường'],
  ]) {
    const markup = renderVinmecReportMarkup(buildVinmecReportData({ ovary_side: 'RIGHT', contralateral_status: status }));
    assert.ok(markup.includes(`<h3>Buồng trứng trái</h3>\n      <p class="hint vinmec-finding-status">${expected}</p>`));
    assert.match(markup, /id="imageSection" class="vinmec-image-section" hidden/);
  }
});

test('auto-fill doctor full name: assigned physician exists displays correct full name', () => {
  const caseData = {
    study_id: 'study-assigned-doc',
    assigned_physician_name: 'Nguyễn Văn A',
    assignee_id: 'doc-user-1',
  };
  const reportData = buildVinmecReportData(caseData, [], []);
  assert.equal(reportData.doctorName, 'Nguyễn Văn A');

  const markup = renderVinmecReportMarkup(reportData);
  assert.match(markup, /<b id="vm_doctorName">Nguyễn Văn A<\/b>/);
  assert.doesNotMatch(markup, /<b id="vm_doctorName"[^>]*hidden/);
  assert.match(markup, /class="vinmec-sign-instruction">\(Ký, ghi rõ họ tên\)<\/p>/);
});

test('auto-fill doctor full name: assigned physician differs from logged-in user', () => {
  const originalUser = state.user;
  try {
    state.user = { id: 'logged-in-user-id', full_name: 'Bác sĩ Đang Đăng Nhập' };
    const caseData = {
      study_id: 'study-other-doctor',
      assignee_id: 'other-doctor-id',
      assigned_physician_name: 'Trần Thị B',
    };
    const reportData = buildVinmecReportData(caseData, [], []);
    assert.equal(reportData.doctorName, 'Trần Thị B');
    assert.notEqual(reportData.doctorName, state.user.full_name);

    const markup = renderVinmecReportMarkup(reportData);
    assert.match(markup, /<b id="vm_doctorName">Trần Thị B<\/b>/);
    assert.doesNotMatch(markup, /Bác sĩ Đang Đăng Nhập/);
  } finally {
    state.user = originalUser;
  }
});

test('auto-fill doctor full name: logged-in user is assigned physician when assigned_physician_name not yet set', () => {
  const originalUser = state.user;
  try {
    state.user = { id: 'my-doctor-id', full_name: 'Lê Hoàng C' };
    const caseData = {
      study_id: 'study-my-case',
      assignee_id: 'my-doctor-id',
    };
    const reportData = buildVinmecReportData(caseData, [], []);
    assert.equal(reportData.doctorName, 'Lê Hoàng C');

    const markup = renderVinmecReportMarkup(reportData);
    assert.match(markup, /<b id="vm_doctorName">Lê Hoàng C<\/b>/);
  } finally {
    state.user = originalUser;
  }
});

test('auto-fill doctor full name: missing physician name leaves element blank and hidden', () => {
  const originalUser = state.user;
  try {
    state.user = { id: 'some-user', full_name: 'Người dùng bất kỳ' };
    const caseData = {
      study_id: 'study-unassigned',
      assignee_id: null,
      assigned_physician_name: null,
    };
    const reportData = buildVinmecReportData(caseData, [], []);
    assert.equal(reportData.doctorName, 'Chưa ghi nhận');

    const markup = renderVinmecReportMarkup(reportData);
    assert.match(markup, /<b id="vm_doctorName" hidden><\/b>/);
    assert.doesNotMatch(markup, /<b id="vm_doctorName">/);
    assert.doesNotMatch(markup, /<b id="vm_doctorName"[^>]*>(undefined|null|Chưa ghi nhận|Người dùng bất kỳ)<\/b>/);
  } finally {
    state.user = originalUser;
  }
});

test('auto-fill doctor full name: switching examinations updates displayed name', () => {
  const exam1 = { study_id: 'exam-1', assigned_physician_name: 'Phạm Thị D' };
  const exam2 = { study_id: 'exam-2', assigned_physician_name: 'Vũ Văn E' };

  const report1 = buildVinmecReportData(exam1, [], []);
  const report2 = buildVinmecReportData(exam2, [], []);

  assert.equal(report1.doctorName, 'Phạm Thị D');
  assert.equal(report2.doctorName, 'Vũ Văn E');

  const markup1 = renderVinmecReportMarkup(report1);
  const markup2 = renderVinmecReportMarkup(report2);

  assert.match(markup1, /<b id="vm_doctorName">Phạm Thị D<\/b>/);
  assert.match(markup2, /<b id="vm_doctorName">Vũ Văn E<\/b>/);
});

test('auto-fill doctor full name: updateDoctorSignature uses textContent and safely handles DOM state', () => {
  const fakeElement = {
    id: 'vm_doctorName',
    textContent: '',
    attributes: { hidden: '' },
    removeAttribute(attr) { delete this.attributes[attr]; },
    setAttribute(attr, val) { this.attributes[attr] = val; },
    hasAttribute(attr) { return Object.prototype.hasOwnProperty.call(this.attributes, attr); },
  };

  updateDoctorSignature(fakeElement, 'Đặng Quốc F');
  assert.equal(fakeElement.textContent, 'Đặng Quốc F');
  assert.equal(fakeElement.hasAttribute('hidden'), false);

  updateDoctorSignature(fakeElement, '');
  assert.equal(fakeElement.textContent, '');
  assert.equal(fakeElement.hasAttribute('hidden'), true);

  updateDoctorSignature(fakeElement, 'Chưa ghi nhận');
  assert.equal(fakeElement.textContent, '');
  assert.equal(fakeElement.hasAttribute('hidden'), true);

  updateDoctorSignature(fakeElement, null);
  assert.equal(fakeElement.textContent, '');
  assert.equal(fakeElement.hasAttribute('hidden'), true);
});

test('auto-fill doctor full name: long Vietnamese name preserves diacritics and CSS has word-break', () => {
  const longName = 'GS.TS.BSCKII. Nguyễn Hoàng Trương Gia Phan Bảo Linh';
  const reportData = buildVinmecReportData({
    study_id: 'study-long-name',
    assigned_physician_name: longName,
  }, [], []);

  assert.equal(reportData.doctorName, longName);
  const markup = renderVinmecReportMarkup(reportData);
  assert.match(markup, /<b id="vm_doctorName">GS\.TS\.BSCKII\. Nguyễn Hoàng Trương Gia Phan Bảo Linh<\/b>/);

  const css = fs.readFileSync(path.resolve(__dirname, '../frontend/css/report-preview.css'), 'utf8');
  assert.match(css, /\.vinmec-signature b[\s\S]*?word-break:\s*break-word/);
  assert.match(css, /\.vinmec-signature b[\s\S]*?overflow-wrap:\s*break-word/);
  assert.match(css, /\.vinmec-signature b[\s\S]*?margin-top:\s*18mm/);
  assert.match(css, /\.vinmec-sign[\s\S]*?page-break-inside:\s*avoid/);
});


test('unsigned report names the assigned physician with that physician\'s own title (same rule as server PDF)', () => {
  const reportData = buildVinmecReportData({
    study_id: 'study-reassigned', report_status: 'REVIEWED',
    assignee_id: 'doc-b', assigned_physician_name: 'Trần Thị B', assignee_title: 'ThS.BS',
    reviewer_name: 'Nguyễn Văn A', reviewer_title: 'BSCKI', doctor_title: 'BSCKI',
  }, [], []);
  assert.equal(reportData.doctorName, 'Trần Thị B');
  assert.equal(reportData.doctorTitle, 'ThS.BS', 'the reviewer\'s title must not be attached to the assignee');
});

test('report sign-off and lock guards match backend state and role preconditions', async () => {
  const {
    canApproveReport,
    canLockReport,
    defaultSignOffSummary,
    submitCaseSignOff,
    submitCaseLock,
  } = await import('../frontend/app/cases.js');

  const prevUser = state.user;
  const prevFetch = globalThis.fetch;
  const prevNavDesc = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  try {
    Object.defineProperty(globalThis, 'navigator', {
      value: { onLine: true },
      configurable: true,
    });
    state.user = { id: 'doc-1', roles: ['DOCTOR'] };
    const completedReview = {
      study_id: 'study-gov-1',
      assignee_id: 'doc-1',
      exam_status: 'COMPLETED',
      report_status: 'REVIEWED',
      review_revision: 4,
      images: [
        {
          image_id: 'img-l',
          laterality: 'L',
          review: {
            review_id: 'rev-l',
            doctor_id: 'doc-1',
            review_status: 'COMPLETED',
            clinical_notes: 'Nang đơn thùy dịch trong.',
            orads_score: 'O-RADS 2',
          },
        },
        {
          image_id: 'img-r',
          laterality: 'R',
          review: {
            review_id: 'rev-r',
            doctor_id: 'doc-1',
            review_status: 'COMPLETED',
            clinical_notes: 'Buồng trứng phải bình thường.',
          },
        },
      ],
    };

    assert.equal(canApproveReport(completedReview), true);
    assert.equal(canLockReport(completedReview), true);
    assert.deepEqual(defaultSignOffSummary(completedReview), {
      conclusion: 'Buồng trứng trái: Nang đơn thùy dịch trong. Buồng trứng phải bình thường.',
      oradsCategory: 'O-RADS 2',
    });

    assert.equal(canApproveReport({ ...completedReview, report_status: 'APPROVED' }), false);
    assert.equal(canLockReport({ ...completedReview, report_status: 'APPROVED' }), true);
    assert.equal(canLockReport({ ...completedReview, exam_status: 'IN_PROGRESS' }), false);
    assert.equal(canApproveReport({ ...completedReview, report_status: 'LOCKED' }), false);
    assert.equal(canLockReport({ ...completedReview, report_status: 'LOCKED' }), false);
    assert.equal(canApproveReport({ ...completedReview, assignee_id: 'doc-other' }), false);
    assert.equal(canApproveReport({
      ...completedReview,
      images: [{ image_id: 'img-l', review: { review_id: 'r', doctor_id: 'doc-1', review_status: 'DRAFT' } }],
    }), false);

    const calls = [];
    globalThis.fetch = async (url, init = {}) => {
      calls.push({ url, method: init.method || 'GET', body: init.body ? JSON.parse(init.body) : null });
      return new Response(JSON.stringify({ status: 'APPROVED', review_revision: 5 }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      });
    };

    await assert.rejects(() => submitCaseSignOff(completedReview, { conclusion: '   ' }), /kết luận chuyên môn/i);
    await submitCaseSignOff(completedReview, {
      conclusion: 'Kết luận chính thức.',
      recommendations: 'Tái khám sau 3 tháng.',
      oradsCategory: 'O-RADS 2',
    });
    await submitCaseLock(completedReview);

    assert.deepEqual(calls, [
      {
        url: '/api/cases/study-gov-1/sign-off',
        method: 'POST',
        body: {
          expected_revision: 4,
          conclusion: 'Kết luận chính thức.',
          recommendations: 'Tái khám sau 3 tháng.',
          orads_category: 'O-RADS 2',
          final_status: 'APPROVED',
        },
      },
      {
        url: '/api/cases/study-gov-1/lock',
        method: 'POST',
        body: null,
      },
    ]);

    assert.match(content, /data-action="approve-report"/);
    assert.match(content, /data-action="lock-case"/);
  } finally {
    state.user = prevUser;
    globalThis.fetch = prevFetch;
    if (prevNavDesc) Object.defineProperty(globalThis, 'navigator', prevNavDesc);
    else delete globalThis.navigator;
  }
});
