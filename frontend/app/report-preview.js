import { state, draftKey, maskDraftKey } from "./state.js";
import { protectedImage, request } from "./api.js";

import { decode, letterbox } from "./coordinates.js";
import { hasTrustedCalibrationSource } from "./measurement-fallback.js";
import { physicianOrads } from "./review-content.js";
import { esc, loading, toast } from "./ui.js";
import { isVerifiedResearchEnvironment, updateEnvironmentNotices } from "./environment-notices.js";
import { canApproveReport, canLockReport, bindReportGovernanceActions } from "./cases.js";

// Thông tin nghiên cứu RUO phục vụ đối chiếu kỹ thuật; bác sĩ phụ trách hoàn thiện.

export const REPORT_IMAGE_MAX_DIMENSION = 2048;
export const REPORT_IMAGE_CONCURRENCY = 2;
export const REPORT_IMAGE_DECODE_TIMEOUT_MS = 45_000;

export async function withReportDecodeTimeout(decodePromise, timeoutMs = REPORT_IMAGE_DECODE_TIMEOUT_MS) {
  const timeout = Number.isFinite(timeoutMs) && timeoutMs > 0
    ? timeoutMs
    : REPORT_IMAGE_DECODE_TIMEOUT_MS;
  let timer;
  try {
    return await Promise.race([
      decodePromise,
      new Promise((_, reject) => {
        timer = setTimeout(
          () => reject(new Error("Giải mã ảnh báo cáo quá thời gian cho phép; hãy thử tải lại.")),
          timeout,
        );
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

export function reportImageDimensions(chieuRong, chieuCao) {
  if (!Number.isSafeInteger(chieuRong) || chieuRong <= 0 || !Number.isSafeInteger(chieuCao) || chieuCao <= 0) {
    throw new Error("Kích thước ảnh báo cáo không hợp lệ.");
  }
  const scale = Math.min(1, REPORT_IMAGE_MAX_DIMENSION / Math.max(chieuRong, chieuCao));
  return {
    width: Math.max(1, Math.round(chieuRong * scale)),
    height: Math.max(1, Math.round(chieuCao * scale)),
    downscaled: scale < 1,
  };
}

export function reportImageSourceMatchesMetadata(anh, chieuRong, chieuCao) {
  if (!Number.isSafeInteger(chieuRong) || chieuRong <= 0 || !Number.isSafeInteger(chieuCao) || chieuCao <= 0) return false;
  return [
    [anh?.width, chieuRong],
    [anh?.height, chieuCao],
  ].every(([stored, actual]) =>
    stored == null || (Number.isSafeInteger(stored) && stored === actual),
  );
}

export async function mapWithConcurrency(items, concurrency, mapper) {
  if (!Array.isArray(items) || typeof mapper !== "function" || !Number.isSafeInteger(concurrency) || concurrency < 1) {
    throw new TypeError("Danh sách, giới hạn đồng thời hoặc mapper không hợp lệ.");
  }
  const results = new Array(items.length);
  let nextIndex = 0;
  let failed = false;
  let firstError;
  const worker = async () => {
    while (!failed) {
      const index = nextIndex++;
      if (index >= items.length) return;
      try {
        results[index] = await mapper(items[index], index);
      } catch (error) {
        if (!failed) {
          failed = true;
          firstError = error;
        }
      }
    }
  };
  await Promise.all(Array.from({ length: Math.min(concurrency, items.length) }, worker));
  if (failed) throw firstError;
  return results;
}

export function formatOradsAttribution(anh) {
  const value =
    anh?.review?.orads_score ||
    anh?.review?.orads ||
    physicianOrads(anh) ||
    "Chưa ghi nhận";
  return `<strong>${esc(value)}</strong>`;
}

export function reportReviewStatus(anh) {
  const banXemXet = anh?.review;
  if (banXemXet?.review_status === "DRAFT") return "Bản nháp đã lưu · chưa hoàn tất rà soát";
  if (banXemXet?.disposition === "EXCLUDED") return `Ảnh bị loại khỏi kết luận: ${banXemXet.exclusion_reason || "Chưa ghi lý do"}`;
  if (banXemXet?.result_source === "MANUAL") return "Kết quả do bác sĩ rà soát thủ công · không phải kết quả AI";
  if (banXemXet?.verified_mask_rle) return "Mask đã được bác sĩ rà soát";
  if (banXemXet?.review_id) return "Đã lưu lần rà soát · mask chưa xác nhận";
  if (anh?.prediction?.rle_mask) return "Mask AI chưa được rà soát";
  return "Chưa có mask";
}

export function hasCurrentReviewedRevision(banGhiCaBenh, requiredRevision) {
  return Number.isSafeInteger(requiredRevision) && requiredRevision >= 0 &&
    banGhiCaBenh?.review_revision === requiredRevision &&
    Array.isArray(banGhiCaBenh.images) && banGhiCaBenh.images.length > 0 &&
    banGhiCaBenh.images.every((anh) => anh?.review?.review_id && anh.review.doctor_id);
}

function activeReportImages(images = []) {
  const superseded = new Set(images.map(image => image.replaces_image_id).filter(Boolean));
  return images.filter(image => !superseded.has(image.image_id));
}

export function reportReadiness(study, requiredRevision = null, unsaved = false) {
  const revision = study?.review_revision;
  if (unsaved) return { code: "unsaved", canPrint: false,
    message: "Có thay đổi chưa lưu tại hệ thống (mask, số đo hoặc mô tả/ghi chú). Phiếu dưới đây chỉ hiển thị bản đã lưu trên máy chủ. Quay lại hệ thống, kiểm tra bản nháp và Lưu rà soát." };
  if (!Number.isSafeInteger(revision) || revision < 0 ||
      (requiredRevision !== null && (!Number.isSafeInteger(requiredRevision) || requiredRevision !== revision)))
    return { code: "revision-conflict", canPrint: false,
      message: `Phiên bản yêu cầu: ${requiredRevision ?? "chưa xác định"}; máy chủ: ${revision ?? "chưa xác định"}. Đang xem bản máy chủ. Tải lại phiếu theo phiên bản hiện tại trước khi in.` };
  const missing = (study?.images || []).flatMap((image, index) => {
    const review = image.review;
    return !review?.review_id || !review.doctor_id || review.doctor_id === "UNVERIFIED_REVIEWER" ||
      (review.review_status || review.hitl_feedback?.review_status) === "DRAFT" ||
      (review.disposition === "EXCLUDED" && !review.exclusion_reason?.trim())
      ? [`ảnh ${index + 1} (${image.laterality || "chưa xác định bên"})`] : [];
  });
  const reportStatus = study?.report_status || study?.status;
  const signingRequired = ["SIGNED_PRELIM", "APPROVED"].includes(reportStatus) ||
    (reportStatus === "LOCKED" && study.timeline?.some(event => ["SIGNED_PRELIM", "APPROVED"].includes(event.action)));
  if (signingRequired && (!study.report_signoff ||
      (reportStatus !== "LOCKED" && study.report_signoff.status !== reportStatus)))
    return { code: "signoff-missing", canPrint: false, message: "Không tìm thấy bản ký duyệt hợp lệ cho phiên bản này." };
  if (!study?.images?.length || missing.length || !["REVIEWED", "SIGNED_PRELIM", "APPROVED", "LOCKED"].includes(reportStatus))
    return { code: "confirmation-missing", canPrint: false,
      message: `Bản nháp · phiên bản ${revision}. Chưa xác nhận: ${missing.join(", ") || "trạng thái hoàn tất ca"}. Quay lại hệ thống, xem đủ ảnh và Lưu rà soát để xác nhận.` };
  return { code: "ready", canPrint: true,
    message: `Đã tải rà soát được bác sĩ xác nhận từ máy chủ · phiên bản ${revision}. Có thể in hoặc lưu PDF.` };
}

function hasUnsavedReportChanges(study) {
  if (state.case?.study_id === study.study_id && state.dirty) return true;
  try {
    return Boolean(localStorage.getItem(draftKey(study.study_id))) ||
      [...new Set(["L", "R", ...study.images.map(image => image.image_id)])]
        .some(id => Boolean(localStorage.getItem(maskDraftKey(study.study_id, id))));
  } catch {
    // A storage failure cannot establish that a local draft is absent.
    return true;
  }
}

export function reportClinicalReviewStatus(anh) {
  const banXemXet = anh?.review;
  const morphology = Boolean(
    banXemXet?.morphology_description || anh?.morphologyDesc || anh?.morphology,
  );
  const orads = Boolean(banXemXet?.orads_score || banXemXet?.orads || physicianOrads(anh));
  return `Mô tả: ${morphology ? "đã ghi nhận" : "chưa ghi nhận"} · O-RADS: ${orads ? "đã ghi nhận" : "chưa ghi nhận"}`;
}

export function reportMaskSource(anh) {
  if (anh?.review?.verified_mask_rle) return "Lớp phủ đã được rà soát";
  if (anh?.prediction?.rle_mask) return "Lớp phủ AI · chưa rà soát";
  return "Nguồn lớp phủ chưa xác định";
}

const dinhDangSoBaoCao = (value) =>
  Number.isFinite(value) ? value.toFixed(2) : "Chưa ghi nhận";

export function savedReviewMeasurements(anh) {
  const banXemXet = anh?.review || {};
  const context = banXemXet.hitl_feedback?.measurement_context;
  const contextKnown = context && context.version === 1 && context.status === "AVAILABLE";
  const hasStoredPhysicalValues = [banXemXet.max_diameter_mm, banXemXet.ortho_diameter_mm, banXemXet.total_area_cm2]
    .some(Number.isFinite);
  const calibrated = Boolean(
    contextKnown && hasTrustedCalibrationSource(context.calibration_source) && hasStoredPhysicalValues,
  );
  const warning = calibrated
    ? (typeof context.warning === "string" ? context.warning : null)
    : hasStoredPhysicalValues
      ? "Nguồn hiệu chuẩn cần xác nhận; số đo đang hiển thị theo pixel."
      : contextKnown
        ? (typeof context.warning === "string" ? context.warning : null)
        : "Vùng loại khỏi phép đo: trạng thái lưu của lần rà soát này.";
  return {
    calibrated,
    max_diameter_mm: calibrated ? banXemXet.max_diameter_mm : null,
    ortho_diameter_mm: calibrated ? banXemXet.ortho_diameter_mm : null,
    total_area_cm2: calibrated ? banXemXet.total_area_cm2 : null,
    calibration_source: calibrated
      ? context.calibration_source
      : hasStoredPhysicalValues ? "UNKNOWN" : "NONE",
    warning,
  };
}

function danhSachGiaTriPhepDoBaoCao(anh) {
  const manual = anh?.review?.hitl_feedback?.manual_measurements || {};
  const manualLabels = [...new Set([
    ...Object.keys(manual),
    ...(anh?.review?.hitl_feedback?.manual_calipers || []).map((caliper) => caliper?.label),
  ])].filter((nhan) => ["D1", "D2"].includes(nhan));
  const hasManualCalipers = manualLabels.length > 0;
  if (!anh?.mask?.some(Boolean) && !hasManualCalipers) return null;
  const danhSachPhepDo = anh.measurements || {};
  const trustedImageCalibration = danhSachPhepDo.calibrated === true &&
    hasTrustedCalibrationSource(danhSachPhepDo.calibration_source);
  const trustedManualMeasurement = (value) => value?.calibrated === true &&
    hasTrustedCalibrationSource(value.calibration_source) && Number.isFinite(value.diameter_mm);
  const trustedManualCalipers = hasManualCalipers &&
    manualLabels.every((nhan) => trustedManualMeasurement(manual[nhan]));
  const calibrated = hasManualCalipers
    ? trustedManualCalipers && (!anh?.mask?.some(Boolean) || trustedImageCalibration)
    : trustedImageCalibration;
  const sources = new Set();
  if (trustedImageCalibration) sources.add(danhSachPhepDo.calibration_source);
  if (trustedManualCalipers) {
    for (const nhan of manualLabels) sources.add(manual[nhan].calibration_source);
  }
  const nguonHieuChuan = sources.size === 1 && hasTrustedCalibrationSource([...sources][0])
    ? [...sources][0] : "UNKNOWN";
  const manualValue = (nhan) => {
    if (!hasManualCalipers) return undefined;
    const value = manual[nhan];
    if (!value) return null;
    return calibrated ? value.diameter_mm : value.diameter_px;
  };
  const d1 = hasManualCalipers
    ? manualValue("D1")
    : calibrated ? danhSachPhepDo.max_diameter_mm : danhSachPhepDo.max_diameter_px;
  const d2 = hasManualCalipers
    ? manualValue("D2")
    : calibrated ? danhSachPhepDo.ortho_diameter_mm : danhSachPhepDo.ortho_diameter_px;
  const area = anh?.mask?.some(Boolean)
    ? calibrated
      ? Number.isFinite(danhSachPhepDo.total_area_mm2)
        ? danhSachPhepDo.total_area_mm2
        : Number.isFinite(danhSachPhepDo.total_area_cm2)
          ? danhSachPhepDo.total_area_cm2 * 100
          : Number.NaN
      : danhSachPhepDo.total_area_px
    : Number.NaN;
  const diameterUnit = calibrated ? "mm" : "px";
  const areaUnit = calibrated ? "mm²" : "px²";
  const hasDiameter = Number.isFinite(d1) || Number.isFinite(d2);

  return {
    diameter: hasDiameter
      ? `${Number.isFinite(d1) ? dinhDangSoBaoCao(d1) : "Chưa ghi nhận"} × ${Number.isFinite(d2) ? dinhDangSoBaoCao(d2) : "Chưa ghi nhận"} ${diameterUnit}`
      : "Chưa ghi nhận",
    area: Number.isFinite(area) ? `${dinhDangSoBaoCao(area)} ${areaUnit}` : "Chưa ghi nhận",
    calibrated,
    source: reportMaskSource(anh),
    manual: hasManualCalipers,
    calibrationSource: nguonHieuChuan,
    warning: typeof danhSachPhepDo.warning === "string"
      ? danhSachPhepDo.warning
      : (danhSachPhepDo.calibrated === true || Object.values(manual).some((value) => value?.calibrated === true)) && !calibrated
        ? "Hiệu chuẩn: cần xác nhận · số đo hiện hiển thị theo pixel."
        : null,
  };
}

export function formatReportMeasurements(anh) {
  const values = danhSachGiaTriPhepDoBaoCao(anh);
  if (!values) {
    return '<p class="report-no-measurement">Chưa có vùng phân đoạn trong mask để hiển thị số đo.</p>';
  }

  const measurementNotes = [
    values.manual
      ? `D₁/D₂ theo caliper bác sĩ đã lưu; diện tích theo ${values.source}.`
      : `Nguồn số đo: ${values.source}.`,
    values.calibrated ? null : "Đơn vị hiển thị: pixel · quy đổi sang đơn vị thực cần thông số hiệu chuẩn.",
    values.calibrated
      ? `Nguồn hiệu chuẩn: ${values.calibrationSource === "DICOM" ? "DICOM" : ["MANUAL", "manual_caliper", "MANUAL_CALIPER"].includes(values.calibrationSource) ? "nhập tay" : "chờ xác nhận"}.`
      : null,
    values.warning,
  ]
    .filter(Boolean)
    .map(esc)
    .join(" ");
  return `<dl class="report-measurements"><div><dt>Kích thước</dt><dd>${esc(values.diameter)}</dd></div><div><dt>Diện tích</dt><dd>${esc(values.area)}</dd></div></dl><p class="report-measurement-note">${measurementNotes}</p>`;
}

function benBaoCao(anh) {
  return anh?.laterality === "L"
    ? "Buồng trứng trái"
    : anh?.laterality === "R"
      ? "Buồng trứng phải"
      : "Chưa xác định bên";
}

function tenBenBaoCao(side) {
  return side === "L" ? "BÊN TRÁI" : side === "R" ? "BÊN PHẢI" : "BÊN CHƯA XÁC ĐỊNH";
}

function ngayBaoCao(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value || ""));
  return match ? `${match[3]}/${match[2]}/${match[1]}` : value || "Chưa ghi nhận";
}

export function trangThaiBaoCaoDoiBen(study, side) {
  const oppositeSide = study?.ovary_side === "LEFT" ? "R" : study?.ovary_side === "RIGHT" ? "L" : null;
  if (side !== oppositeSide) return null;
  return {
    NOT_VISUALIZED: "Không quan sát thấy buồng trứng",
    SURGICALLY_ABSENT: "Đã phẫu thuật cắt bỏ",
    NORMAL: "Đã quan sát, không phát hiện bất thường",
    SUSPECTED: "Có ghi nhận nghi ngờ",
  }[study?.contralateral_status] || null;
}

function reportSideOverview(danhSachAnh, side, study) {
  const recordedStatus = trangThaiBaoCaoDoiBen(study, side);
  const clinicalSummary = danhSachAnh.length
    ? `<ul class="report-clinical-summary">${danhSachAnh.map((anh, index) => {
      if (anh.review?.disposition === "EXCLUDED")
        return `<li><strong>Ảnh ${index + 1}</strong> · Loại khỏi kết luận: ${esc(anh.review.exclusion_reason || "Chưa ghi lý do")}</li>`;
      const morphology = anh.review?.morphology_description || anh.review?.lesion_type || "Chưa ghi nhận";
      const notes = anh.review?.clinical_notes || anh.notes;
      const noteText = typeof notes === "string" && notes.trim() ? ` · Ghi chú bác sĩ: ${esc(notes.trim())}` : "";
      return `<li><strong>Ảnh ${index + 1}</strong> · Mô tả do bác sĩ ghi nhận: ${esc(morphology)} · O-RADS do bác sĩ ghi nhận: ${formatOradsAttribution(anh)}${noteText}</li>`;
    }).join("")}</ul>`
    : "";
  const summary = danhSachAnh.length
    ? `<p>${danhSachAnh.length} ảnh tĩnh đã được gắn với bên này.</p>${clinicalSummary}<p class="report-side-detail-note">Ảnh gốc, lớp phủ và số đo theo từng ảnh được trình bày ở các trang sau.</p>`
    : `<p class="report-missing-side">Chưa có ảnh khám bên này.${recordedStatus ? ` Tình trạng đã ghi nhận: ${esc(recordedStatus)}.` : ""}</p>`;
  return `<section class="report-result-side"><h3>${esc(tenBenBaoCao(side))}</h3>${summary}</section>`;
}

function benBangChungBaoCao(entries, side) {
  if (!entries.length) {
    return `<section class="report-evidence-side"><h3>${esc(tenBenBaoCao(side))}</h3><p class="report-missing-side">Chưa có ảnh khám bên này.</p></section>`;
  }

  const evidence = entries
    .map(({ image: anh, assets, imageNumber }, index) => {
      const itemLabel = `<p class="report-entry-index">Ảnh ${imageNumber || index + 1}</p>`;
    const [original, overlay, downscaled] = assets;
      const resolutionNote = downscaled
        ? " · BẢN HIỂN THỊ GIẢM ĐỘ PHÂN GIẢI; xem ảnh nguồn trong hệ thống"
        : "";
      const figure = (src, label) => src
        ? `<figure><img src="${esc(src)}" alt="${label} · ${esc(benBaoCao(anh))}"><figcaption>${label}${resolutionNote}</figcaption></figure>`
        : "";
      const label = assets[3] === "ai" ? "CHẨN ĐOÁN" : assets[3] === "manual" ? "CALIPER ĐÃ LƯU" : "LỚP PHỦ";
      return `<article class="report-evidence-entry">${itemLabel}<p class="report-overlay-status">${esc(reportReviewStatus(anh))}</p><div class="report-image-pair">${figure(original, "ẢNH GỐC")}${figure(overlay, label)}</div><p class="report-clinical-review-status">${esc(reportClinicalReviewStatus(anh))}</p>${formatReportMeasurements(anh)}</article>`;
    })
    .join("");

  return `<section class="report-evidence-side"><h3>${esc(tenBenBaoCao(side))}</h3>${evidence}</section>`;
}

function reportTechnicalValue(entries, getter) {
  if (!entries.length) return "Chưa có trong bản ghi";
  const values = entries.map(({ image: anh }) => getter(anh) || "Chưa có trong bản ghi");
  const distinct = [...new Set(values)];
  if (distinct.length === 1) return distinct[0];
  return `Có ${distinct.length} giá trị khác nhau trên ${values.length} ảnh`;
}

function reportTechnicalInformation(entries) {
  const moHinh = (anh) =>
    anh.prediction?.provenance?.architecture ||
    anh.prediction?.provenance?.model_name ||
    anh.prediction?.model_version ||
    null;
  const checksum = (anh) =>
    anh.prediction?.provenance?.checkpoint_sha256 ||
    anh.prediction?.provenance?.model_checksum ||
    null;
  const nguoiXemXet = (anh) => anh.review?.doctor_id || null;

  return `<section class="report-support"><h2>THÔNG TIN HỖ TRỢ</h2><dl><div><dt>Model</dt><dd>${esc(reportTechnicalValue(entries, moHinh))}</dd></div><div><dt>Checkpoint · SHA-256</dt><dd class="mono">${esc(reportTechnicalValue(entries, checksum))}</dd></div><div><dt>Reviewer ID</dt><dd>${esc(reportTechnicalValue(entries, nguoiXemXet))}</dd></div></dl></section>`;
}

export function renderReportDocument(study, assets) {
  const demoNotice = study.is_demo
    ? '<p class="report-synthetic-demo-banner">DỮ LIỆU TỔNG HỢP — KHÔNG PHẢI HỒ SƠ BỆNH NHÂN THẬT</p>'
    : "";
  const reportHeader = typeof study.report_header === "string" ? study.report_header.trim() : "";
  const orderedImages = study.images
    .map((anh, index) => ({ image: anh, assets: assets[index] }))
    .sort((a, b) => {
      const rank = (side) => (side === "L" ? 0 : side === "R" ? 1 : 2);
      return rank(a.image.laterality) - rank(b.image.laterality);
    })
    .map((entry, index) => ({ ...entry, imageNumber: index + 1 }));
  const sides = { L: [], R: [], U: [] };
  for (const entry of orderedImages) {
    const side = entry.image.laterality === "L" ? "L" : entry.image.laterality === "R" ? "R" : "U";
    sides[side].push(entry);
  }
  const status = study.images?.length && study.images.every((anh) => anh.review?.review_id)
    ? "Đã lưu rà soát cho các ảnh trong hồ sơ"
    : study.images?.some((anh) => anh.review?.review_id)
      ? "Đã lưu rà soát một phần"
      : "Chưa lưu rà soát";
  const visitNumber = study.visit_no || "Chưa được cấp";
  const pageCount = 2 + orderedImages.length;
  const evidencePages = orderedImages.map((entry, index) => {
    const side = entry.image.laterality === "L" ? "L" : entry.image.laterality === "R" ? "R" : "U";
    const oneSide = { L: [], R: [], U: [] };
    oneSide[side].push(entry);
    const body = side === "U"
      ? `<div class="report-evidence-unassigned"><h2>ẢNH CHƯA XÁC ĐỊNH BÊN</h2>${benBangChungBaoCao(oneSide.U, "U")}</div>`
      : `<div class="report-evidence-grid single-column">${benBangChungBaoCao(oneSide[side], side)}</div>`;
      return `<section class="report-page report-evidence-page"><header class="report-evidence-header"><h1>HÌNH ẢNH KHÁM · ẢNH ${entry.imageNumber}</h1>${demoNotice}<div class="report-patient-line"><p>Hồ sơ tại cơ sở: <strong>${esc(study.patient_name || "Không gắn hồ sơ")}</strong></p><p class="report-pseudonym-line">Mã hồ sơ: <strong class="report-pseudonym">${esc(study.patient_id || "Chưa cấp")}</strong></p><p>Mã ca khám <strong>${esc(visitNumber)}</strong></p><p>${esc(benBaoCao(entry.image))}</p></div></header>${body}<footer class="report-footer"><span>Study ID: ${esc(study.study_id)}</span><span>Revision: ${esc(study.review_revision ?? 0)}</span><span>Trang ${index + 2}/${pageCount}</span></footer></section>`;
  }).join("");

  return `<article class="report" aria-label="Kết quả khám buồng trứng">
    <section class="report-page report-summary-page">
      <header class="report-header">
        ${reportHeader ? `<p class="report-facility-name">${esc(reportHeader)}</p>` : ""}
        <h1>${study.is_demo ? "THÔNG TIN NGHIÊN CỨU RUO" : "KẾT QUẢ KHÁM"}</h1>
        ${demoNotice}
        ${study.is_demo ? "<p>Chỉ dùng cho nghiên cứu kỹ thuật. Không phải kết quả chẩn đoán.</p>" : ""}
      </header>


      <div class="report-patient-line"><p>Hồ sơ tại cơ sở: <strong>${esc(study.patient_name || "Không gắn hồ sơ")}</strong></p><p class="report-pseudonym-line">Mã hồ sơ: <strong class="report-pseudonym">${esc(study.patient_id || "Chưa cấp")}</strong></p><p>Mã ca khám <strong>${esc(visitNumber)}</strong></p><p>Ngày khám: <strong>${esc(ngayBaoCao(study.study_date))}</strong></p></div>

      <section class="report-block report-case-block">
        <h2>THÔNG TIN CA</h2>
        <dl><div><dt>Trạng thái lưu rà soát</dt><dd>${esc(status)}</dd><small>Trạng thái lưu phản ánh dữ liệu rà soát; mô tả, O-RADS và kết luận được quản lý riêng.</small></div></dl>
      </section>

      <section class="report-block report-results-block">
        <h2>KẾT QUẢ GHI NHẬN</h2>
        <div class="report-results-grid">${reportSideOverview(sides.L.map(({ image: anh }) => anh), "L", study)}${reportSideOverview(sides.R.map(({ image: anh }) => anh), "R", study)}</div>
        ${sides.U.length ? `<div class="report-unassigned">${reportSideOverview(sides.U.map(({ image: anh }) => anh), "U", study)}</div>` : ""}
      </section>

      <section class="report-note-block">
        <h2>THÔNG TIN BẢN GHI</h2>
        <p>Số đo hỗ trợ được tính từ lớp phủ và ghi rõ nguồn ngay dưới số đo; ảnh gốc cùng lớp phủ được trình bày ở phần hình ảnh. Mô tả và O-RADS hiển thị từ bản ghi rà soát. Hệ thống hỗ trợ phân đoạn và tổng hợp thông tin; bác sĩ phụ trách hoàn thiện phần kết luận và kế hoạch chuyên môn.</p>
      </section>

      <footer class="report-footer"><span>Study ID: ${esc(study.study_id)}</span><span>Revision: ${esc(study.review_revision ?? 0)}</span><span>Trang 1/${pageCount}</span></footer>
    </section>
    ${evidencePages}
    <section class="report-page report-support-page">
      <header class="report-header"><h1>THÔNG TIN HỖ TRỢ</h1></header>
      ${reportTechnicalInformation(orderedImages)}
      <footer class="report-footer"><span>Study ID: ${esc(study.study_id)}</span><span>Revision: ${esc(study.review_revision ?? 0)}</span><span>Trang ${pageCount}/${pageCount}</span></footer>
    </section>
  </article>`;
}

async function reportImages(i, includeAnnotations = true) {
  let url;
  try {
    url = await protectedImage("/api/images/" + i.image_id + "/source.png");
  } catch (error) {
    if ([404, 422].includes(error.status)) return [];
    throw error;
  }
  let anhNguon;
  try {
    anhNguon = new Image();
    anhNguon.src = url;
    await withReportDecodeTimeout(anhNguon.decode());
    const chieuRongNguon = anhNguon.naturalWidth;
    const chieuCaoNguon = anhNguon.naturalHeight;
    if (!reportImageSourceMatchesMetadata(i, chieuRongNguon, chieuCaoNguon)) {
      throw new Error("Kích thước ảnh nguồn khác với snapshot; không thể căn chỉnh caliper chính xác.");
    }
    const dimensions = reportImageDimensions(chieuRongNguon, chieuCaoNguon);
    const c = document.createElement("canvas");
    c.width = dimensions.width;
    c.height = dimensions.height;
    const g = c.getContext("2d");
    if (!g) throw new Error("Không thể khởi tạo canvas báo cáo.");
    g.imageSmoothingEnabled = true;
    g.imageSmoothingQuality = "high";
    g.drawImage(anhNguon, 0, 0, dimensions.width, dimensions.height);
    const original = c.toDataURL();
    if (!includeAnnotations) return [original];
    const manualCalipers = (i.review?.disposition === "EXCLUDED" ? [] : i.review?.hitl_feedback?.manual_calipers || [])
      .filter(caliper => caliper?.coordinate_space === "decoded-source-image" &&
        ["D1", "D2"].includes(caliper.label) && Array.isArray(caliper.points) &&
        caliper.points.length === 2 && caliper.points.every(point => Array.isArray(point) &&
          point.length === 2 && point.every(Number.isFinite) &&
          point[0] >= 0 && point[0] < chieuRongNguon && point[1] >= 0 && point[1] < chieuCaoNguon));
    const hasMask = i.mask?.some(Boolean);
    if (!hasMask && !manualCalipers.length) return [original, "", dimensions.downscaled];
    const drawCaliper = (points, color, lineWidth) => {
      if (!Array.isArray(points) || points.length !== 2 || points.some(
        (point) => !Array.isArray(point) || point.length !== 2 || !point.every(Number.isFinite),
      )) return;
      const scaledPoints = points.map(([x, y]) => [
        x * dimensions.width / chieuRongNguon,
        y * dimensions.height / chieuCaoNguon,
      ]);
      g.strokeStyle = color;
      g.lineWidth = lineWidth;
      g.beginPath();
      g.moveTo(...scaledPoints[0]);
      g.lineTo(...scaledPoints[1]);
      g.stroke();
    };
    const drawManualCalipers = () => {
      for (const caliper of manualCalipers) {
        const points = caliper.points.map(([x, y]) => [
          x * dimensions.width / chieuRongNguon, y * dimensions.height / chieuCaoNguon,
        ]);
        drawCaliper(caliper.points, "#101820", Math.max(3, dimensions.width / 400));
        drawCaliper(caliper.points, "#ffbf47", Math.max(1.5, dimensions.width / 900));
        g.font = `bold ${Math.max(14, dimensions.width / 45)}px system-ui, sans-serif`;
        g.lineWidth = Math.max(3, dimensions.width / 500);
        g.strokeStyle = "#101820";
        g.strokeText(`BS · ${caliper.label}`, (points[0][0] + points[1][0]) / 2 + 5, (points[0][1] + points[1][1]) / 2 - 5);
        g.fillStyle = "#ffbf47";
        g.fillText(`BS · ${caliper.label}`, (points[0][0] + points[1][0]) / 2 + 5, (points[0][1] + points[1][1]) / 2 - 5);
      }
    };
    drawManualCalipers();
    const manualOverlay = manualCalipers.length ? c.toDataURL() : "";
    if (!hasMask) return [original, manualOverlay, dimensions.downscaled, "manual"];
    if (manualOverlay) {
      g.clearRect(0, 0, c.width, c.height);
      g.drawImage(anhNguon, 0, 0, c.width, c.height);
    }
    const matNa = document.createElement("canvas");
    matNa.width = matNa.height = 512;
    const mg = matNa.getContext("2d");
    if (!mg) throw new Error("Không thể khởi tạo lớp phủ báo cáo.");
    const diemAnh = mg.createImageData(512, 512);
    for (let n = 0; n < i.mask.length; n++) {
      if (i.mask[n]) {
        const offset = n * 4;
        diemAnh.data[offset] = 98;
        diemAnh.data[offset + 1] = 233;
        diemAnh.data[offset + 2] = 224;
        diemAnh.data[offset + 3] = 255;
      }
    }
    mg.putImageData(diemAnh, 0, 0);
    const box = letterbox(chieuRongNguon, chieuCaoNguon);
    g.globalAlpha = 0.35;
    g.drawImage(matNa, box.left, box.top, box.width, box.height, 0, 0, c.width, c.height);
    g.globalAlpha = 1;
    const m = i.measurements;
    const primaryLesion = m?.lesions?.[0];
    drawCaliper(m?.caliper_dmax_points || primaryLesion?.caliper_dmax_points, "#fff", 2);
    drawCaliper(m?.caliper_dorth_points || primaryLesion?.caliper_dorth_points, "#fff", 2);
    drawManualCalipers();
    return [original, c.toDataURL(), dimensions.downscaled, i.overlaySource, manualOverlay];
  } finally {
    if (anhNguon) anhNguon.src = "data:,";
    URL.revokeObjectURL(url);
  }
}

export const VINMEC_SVG_LOGO = `<svg class="vinmec-logo" version="1.1" viewBox="0 0 128 80" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="vmGoldGradReport" x1="85.38%" x2="46.35%" y1="86.27%" y2="46.41%">
      <stop offset="0%" stop-color="#B57B31"></stop>
      <stop offset="100%" stop-color="#F6BC2C"></stop>
    </linearGradient>
  </defs>
  <g fill="none" fill-rule="evenodd" stroke="none" stroke-width="1">
    <g fill-rule="nonzero">
      <path d="M3.5731,48.3822 C2.9261,46.8352 2.4481,46.5252 1.4351,46.2432 C1.0131,46.1312 0.5631,46.1312 0.3381,46.1312 C0.0851,46.1312 0.0001,46.0462 0.0001,45.8782 C0.0001,45.6522 0.3101,45.6252 0.7321,45.6252 C2.2231,45.6252 3.8261,45.7092 4.8111,45.7092 C5.5141,45.7092 6.8641,45.6252 8.2711,45.6252 C8.6081,45.6252 8.9181,45.6812 8.9181,45.8782 C8.9181,46.0752 8.7491,46.1312 8.4961,46.1312 C8.0451,46.1312 7.6241,46.1592 7.3981,46.3282 C7.2011,46.4682 7.1171,46.6652 7.1171,46.9192 C7.1171,47.2842 7.3701,48.0722 7.7641,49.0852 L12.6031,61.8562 L12.7151,61.8562 C13.9251,58.7622 17.5821,49.7042 18.2571,47.8472 C18.3981,47.4812 18.5101,47.0592 18.5101,46.8062 C18.5101,46.5812 18.3981,46.3562 18.1451,46.2712 C17.8071,46.1592 17.3851,46.1312 17.0191,46.1312 C16.7661,46.1312 16.5411,46.1032 16.5411,45.9062 C16.5411,45.6812 16.7941,45.6252 17.3291,45.6252 C18.7351,45.6252 19.9171,45.7092 20.2831,45.7092 C20.7611,45.7092 22.0831,45.6252 22.9271,45.6252 C23.2931,45.6252 23.5181,45.6812 23.5181,45.8782 C23.5181,46.0752 23.3491,46.1312 23.0681,46.1312 C22.7861,46.1312 22.1961,46.1312 21.6891,46.4682 C21.3231,46.7222 20.9021,47.2002 20.1421,49.0012 C19.0451,51.6452 18.2851,53.1642 16.7661,56.6242 C14.9661,60.7312 13.6441,63.7972 13.0251,65.2042 C12.2931,66.8352 12.1241,67.2862 11.7311,67.2862 C11.3651,67.2862 11.1961,66.8922 10.6621,65.5702 L3.5731,48.3822 Z" fill="#0068ab"></path>
      <path d="M26.8062,55.7243 C26.8062,52.0943 26.8062,51.4193 26.7782,50.6603 C26.7222,49.8443 26.4682,49.5633 25.9342,49.3943 C25.6532,49.3103 25.3432,49.2823 25.0342,49.2823 C24.7812,49.2823 24.6402,49.2253 24.6402,49.0013 C24.6402,48.8603 24.8372,48.8043 25.2312,48.8043 C26.1592,48.8043 27.8472,48.8603 28.5502,48.8603 C29.1692,48.8603 30.7732,48.8043 31.7292,48.8043 C32.0382,48.8043 32.2352,48.8603 32.2352,49.0013 C32.2352,49.2253 32.0952,49.2823 31.8412,49.2823 C31.5882,49.2823 31.3912,49.3103 31.1102,49.3663 C30.4352,49.4793 30.2382,49.8163 30.1822,50.6603 C30.1262,51.4193 30.1262,52.0943 30.1262,55.7243 L30.1262,59.9443 C30.1262,62.2503 30.1262,64.1633 30.2382,65.1763 C30.3232,65.8223 30.4912,66.1893 31.2232,66.3013 C31.5602,66.3573 32.1232,66.3863 32.4892,66.3863 C32.7702,66.3863 32.8822,66.5263 32.8822,66.6383 C32.8822,66.8073 32.6852,66.8923 32.4042,66.8923 C30.7732,66.8923 29.0852,66.8073 28.4092,66.8073 C27.8472,66.8073 26.1592,66.8923 25.1742,66.8923 C24.8652,66.8923 24.6962,66.8073 24.6962,66.6383 C24.6962,66.5263 24.7812,66.3863 25.0902,66.3863 C25.4562,66.3863 25.7372,66.3573 25.9622,66.3013 C26.4682,66.1893 26.6092,65.8513 26.6942,65.1473 C26.8062,64.1633 26.8062,62.2503 26.8062,59.9443 L26.8062,55.7243 Z" fill="#0068ab"></path>
      <path d="M41.1795,63.6287 C41.2355,65.4847 41.5455,66.0487 42.0235,66.2167 C42.4455,66.3577 42.9235,66.3857 43.3175,66.3857 C43.5985,66.3857 43.7395,66.4977 43.7395,66.6387 C43.7395,66.8357 43.5145,66.8917 43.1765,66.8917 C41.5735,66.8917 40.4195,66.8077 39.9695,66.8077 C39.7445,66.8077 38.5635,66.8917 37.2975,66.8917 C36.9595,66.8917 36.7345,66.8647 36.7345,66.6387 C36.7345,66.4977 36.9035,66.3857 37.1285,66.3857 C37.4655,66.3857 37.9165,66.2727 38.2535,66.2727 C38.9005,66.1037 38.9855,65.4577 39.0135,63.3757 L39.2385,49.1977 C39.2385,48.7197 39.4075,48.3817 39.6605,48.3817 C39.9695,48.3817 40.3075,48.7477 40.7295,49.1697 C41.0385,49.4787 44.7525,53.2767 48.3525,56.7927 C50.0405,58.4527 53.3325,61.8277 53.6975,62.1657 L53.8105,62.1657 L53.5565,51.5327 C53.5285,50.0687 53.3035,49.6477 52.7125,49.4227 C52.3475,49.2817 51.7565,49.2817 51.4185,49.2817 C51.1095,49.2817 51.0255,49.1697 51.0255,49.0287 C51.0255,48.8317 51.2785,48.8037 51.6445,48.8037 C52.9385,48.8037 54.2605,48.8607 54.7945,48.8607 C55.0765,48.8607 56.0045,48.8037 57.2145,48.8037 C57.5515,48.8037 57.7765,48.8317 57.7765,49.0287 C57.7765,49.1697 57.6355,49.2817 57.3545,49.2817 C57.1015,49.2817 56.9045,49.2817 56.5955,49.3667 C55.9205,49.5637 55.7235,49.9847 55.6945,51.3357 L55.4135,66.4137 C55.4135,66.9487 55.2165,67.1727 55.0195,67.1727 C54.5975,67.1727 54.2605,66.9197 54.0065,66.6667 C52.4605,65.2327 49.3655,62.2787 46.7775,59.7747 C44.0765,57.1867 41.4605,54.2887 40.9825,53.8667 L40.8985,53.8667 L41.1795,63.6287 Z" fill="#0068ab"></path>
      <path d="M66.2967,45.7377 C66.3817,45.2597 66.5497,45.0057 66.7757,45.0057 C66.9997,45.0057 67.1687,45.1467 67.5347,45.8787 L75.2147,61.7437 L82.8657,45.6817 C83.0917,45.2307 83.2317,45.0057 83.4847,45.0057 C83.7387,45.0057 83.9067,45.2877 83.9907,45.8787 L86.5517,63.2637 C86.8047,65.0357 87.0857,65.8517 87.9297,66.1037 C88.7457,66.3577 89.3087,66.3857 89.6737,66.3857 C89.9267,66.3857 90.1237,66.4137 90.1237,66.5817 C90.1237,66.8077 89.7867,66.8917 89.3927,66.8917 C88.6897,66.8917 84.8067,66.8077 83.6817,66.7237 C83.0347,66.6667 82.8657,66.5817 82.8657,66.4137 C82.8657,66.2727 82.9787,66.1887 83.1757,66.1037 C83.3447,66.0487 83.4287,65.6817 83.3157,64.8947 L81.6287,52.5167 L81.5157,52.5167 L75.3837,65.2877 C74.7367,66.6107 74.5957,66.8637 74.3427,66.8637 C74.0897,66.8637 73.8077,66.3007 73.3577,65.4577 C72.6827,64.1637 70.4607,59.8587 70.1227,59.0717 C69.8697,58.4807 68.1817,54.9357 67.1967,52.8267 L67.0847,52.8267 L65.6217,64.0227 C65.5657,64.5287 65.5377,64.8947 65.5377,65.3447 C65.5377,65.8787 65.9027,66.1327 66.3817,66.2447 C66.8877,66.3577 67.2817,66.3857 67.5627,66.3857 C67.7877,66.3857 67.9847,66.4417 67.9847,66.5817 C67.9847,66.8357 67.7317,66.8917 67.3097,66.8917 C66.1277,66.8917 64.8617,66.8077 64.3557,66.8077 C63.8217,66.8077 62.4717,66.8917 61.5707,66.8917 C61.2897,66.8917 61.0647,66.8357 61.0647,66.5817 C61.0647,66.4417 61.2327,66.3857 61.5147,66.3857 C61.7397,66.3857 61.9367,66.3857 62.3587,66.3007 C63.1467,66.1327 63.3707,65.0357 63.5117,64.0787 L66.2967,45.7377 Z" fill="#0068ab"></path>
      <path d="M95.4082,55.7243 C95.4082,52.0943 95.4082,51.4193 95.3802,50.6603 C95.3242,49.8443 95.0992,49.5913 94.3112,49.3663 C94.1142,49.3103 93.6922,49.2823 93.3262,49.2823 C93.0732,49.2823 92.9052,49.1983 92.9052,49.0283 C92.9052,48.8603 93.1012,48.8043 93.4672,48.8043 C94.7612,48.8043 96.3372,48.8603 97.0402,48.8603 C97.8272,48.8603 103.3132,48.8883 103.7912,48.8603 C104.2412,48.8313 104.6352,48.7473 104.8322,48.7193 C104.9732,48.6913 105.1132,48.6073 105.2262,48.6073 C105.3662,48.6073 105.3952,48.7193 105.3952,48.8313 C105.3952,49.0013 105.2542,49.2823 105.1972,50.3793 C105.1702,50.6323 105.1132,51.6733 105.0572,51.9543 C105.0292,52.0673 104.9732,52.3483 104.7762,52.3483 C104.6072,52.3483 104.5792,52.2353 104.5792,52.0383 C104.5792,51.8703 104.5512,51.4483 104.4102,51.1673 C104.2132,50.7443 104.0162,50.4063 102.7782,50.2953 C102.3572,50.2383 99.4032,50.1823 98.8962,50.1823 C98.7842,50.1823 98.7282,50.2663 98.7282,50.4063 L98.7282,56.3143 C98.7282,56.4553 98.7562,56.5683 98.8962,56.5683 C99.4592,56.5683 102.6662,56.5683 103.2282,56.5113 C103.8192,56.4553 104.1852,56.3993 104.4102,56.1463 C104.6072,55.9763 104.6922,55.8363 104.8042,55.8363 C104.9162,55.8363 105.0012,55.9493 105.0012,56.0893 C105.0012,56.2303 104.9452,56.6243 104.8042,57.8343 C104.7482,58.3123 104.6922,59.2683 104.6922,59.4373 C104.6922,59.6343 104.6632,59.9713 104.4382,59.9713 C104.2692,59.9713 104.2132,59.8873 104.2132,59.7743 C104.1852,59.5223 104.1852,59.2123 104.1292,58.9023 C103.9882,58.4243 103.6792,58.0593 102.7502,57.9743 C102.3002,57.9183 99.4872,57.8613 98.8682,57.8613 C98.7562,57.8613 98.7282,57.9743 98.7282,58.1153 L98.7282,60.0283 C98.7282,60.8443 98.6992,62.8693 98.7282,63.5723 C98.7842,65.2043 99.5432,65.5703 102.0752,65.5703 C102.7222,65.5703 103.7632,65.5413 104.4102,65.2603 C105.0292,64.9793 105.3102,64.4723 105.4792,63.4883 C105.5352,63.2343 105.5922,63.1233 105.7602,63.1233 C105.9572,63.1233 105.9862,63.4313 105.9862,63.6853 C105.9862,64.2203 105.7892,65.8513 105.6482,66.3293 C105.4792,66.9483 105.2542,66.9483 104.3262,66.9483 C102.4692,66.9483 100.9782,66.9193 99.7692,66.8643 C98.5592,66.8353 97.6312,66.8073 96.8992,66.8073 C96.6182,66.8073 96.0832,66.8353 95.4932,66.8353 C94.9022,66.8643 94.2832,66.8923 93.7762,66.8923 C93.4672,66.8923 93.2982,66.8073 93.2982,66.6383 C93.2982,66.5263 93.3832,66.3863 93.6922,66.3863 C94.0582,66.3863 94.3392,66.3573 94.5642,66.3013 C95.0702,66.1893 95.2112,65.7383 95.2962,65.0353 C95.4082,64.0223 95.4082,62.1373 95.4082,59.9443 L95.4082,55.7243 Z" fill="#0068ab"></path>
      <path d="M113.4095,64.6128 C110.9625,62.5598 110.3155,59.8588 110.3155,57.5528 C110.3155,55.9208 110.8495,53.1078 113.2125,50.9978 C115.0125,49.4228 117.3765,48.4658 121.0615,48.4658 C122.6085,48.4658 123.5365,48.5778 124.6615,48.7198 C125.5895,48.8608 126.4055,49.0288 127.1375,49.1128 C127.4185,49.1418 127.5035,49.2538 127.5035,49.3938 C127.5035,49.5908 127.4465,49.8718 127.3905,50.7168 C127.3345,51.5038 127.3345,52.8268 127.3065,53.3048 C127.2775,53.6418 127.1935,53.8958 126.9685,53.8958 C126.7715,53.8958 126.7155,53.6988 126.7155,53.3888 C126.6875,52.6298 126.3785,51.7858 125.7585,51.1668 C124.9155,50.3518 123.2555,49.7598 120.9765,49.7598 C118.8105,49.7598 117.4315,50.1548 116.3065,51.1108 C114.4785,52.6858 114.0285,54.9928 114.0285,57.3268 C114.0285,63.0098 118.4165,65.7108 121.7365,65.7108 C123.9305,65.7108 125.1395,65.5418 126.1245,64.4448 C126.5465,63.9668 126.8845,63.2908 126.9685,62.8408 C127.0245,62.4748 127.0805,62.3628 127.2775,62.3628 C127.4465,62.3628 127.5595,62.5878 127.5595,62.7848 C127.5595,63.0668 127.2775,65.1478 127.0245,65.9628 C126.9125,66.3858 126.7995,66.4978 126.3785,66.6668 C125.3935,67.0598 123.5085,67.2018 121.9055,67.2018 C118.5295,67.2018 115.6595,66.4978 113.4095,64.6128" fill="#0068ab"></path>
      <path d="M78.736,0.431 C69.473,1.612 60.141,4.786 59.515,14.118 L59.515,14.118 C59.218,18.552 60.567,21.882 62.092,25.091 L62.092,25.091 C58.269,21.288 52.751,18.243 45.009,18.984 L45.009,18.984 C49.72,20.334 55.285,22.916 58.274,26.332 L58.274,26.332 C58.906,27.056 59.827,28.309 59.608,29.386 L59.608,29.386 C59.249,31.188 55.967,30.82 53.98,30.913 L53.98,30.913 C58.102,32.583 62.706,35.591 68.579,35.397 L68.579,35.397 C71.519,35.301 73.677,33.496 73.446,30.15 L73.446,30.15 C73.039,24.138 68.656,19.003 68.199,12.209 L68.199,12.209 C67.69,4.65 72.867,1.808 78.746,0.523 L78.746,0.523 C78.777,0.515 79.363,0.401 79.297,0.387 L79.297,0.387 C79.295,0.387 79.291,0.386 79.285,0.386 L79.285,0.386 C79.204,0.386 78.795,0.423 78.736,0.431" fill="url(#vmGoldGradReport)"></path>
    </g>
  </g>
</svg>`;

export function formatDoctorWithTitle(name, title) {
  if (!name || typeof name !== "string") return null;
  const trimmedName = name.trim();
  if (!trimmedName || trimmedName === "Chưa ghi nhận") return null;
  if (/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(trimmedName)) {
    return null;
  }
  const academicPrefixes = [
    "bs", "bs.", "bscki", "bscki.", "bsckii", "bsckii.",
    "ths", "ths.", "ths.bs", "ths.bs.", "ts", "ts.", "ts.bs", "ts.bs.",
    "pgs", "pgs.", "pgs.ts", "pgs.ts.", "pgs.ts.bs", "pgs.ts.bs.",
    "gs", "gs.", "gs.ts", "gs.ts.", "gs.ts.bs", "gs.ts.bs."
  ];
  const nameLower = trimmedName.toLowerCase();
  const hasPrefix = academicPrefixes.some((p) => nameLower.startsWith(p + " ") || nameLower.startsWith(p + "."));
  if (hasPrefix || nameLower.startsWith("bác sĩ ") || nameLower.startsWith("bác sĩ.")) {
    return trimmedName;
  }
  const cleanTitle = typeof title === "string" ? title.trim() : "";
  if (cleanTitle) {
    const titleClean = cleanTitle.toLowerCase().replace(/[.\s]+$/, "");
    if (academicPrefixes.includes(titleClean)) {
      return `${cleanTitle} ${trimmedName}`;
    }
  }
  return `BS. ${trimmedName}`;
}

function confirmedReportReview(review) {
  const feedback = review?.hitl_feedback;
  return Boolean(review?.review_id && review.doctor_id && review.doctor_id !== "UNVERIFIED_REVIEWER" &&
    (review.disposition || feedback?.disposition) !== "EXCLUDED" &&
    (review.review_status || feedback?.review_status) !== "DRAFT");
}

export function buildVinmecReportData(study, assets = [], orderedImages) {
  const entries = orderedImages || (study.images || []).map((image, index) => ({ image, assets: assets[index] }));
  const activeImages = new Set(activeReportImages(entries.map(({ image }) => image)));
  const sides = { right: [], left: [], unknown: [] };
  for (const entry of entries) {
    const { image, assets: [raw, annotated, , overlaySource] = [] } = entry;
    if (!activeImages.has(image)) continue;
    const review = image.review;
    const feedback = review?.hitl_feedback || {};
    if (!confirmedReportReview(review)) continue;
    const side = { R: "right", L: "left" }[image.laterality] || "unknown";
    const measures = review ? savedReviewMeasurements(image) : {};
    const manual = feedback.manual_measurements;
    const hasManual = Boolean(feedback.manual_calipers?.length || manual?.D1 || manual?.D2);
    const diameter = (label, stored) => {
      if (!hasManual) return stored;
      const item = manual?.[label];
      return item?.calibrated === true && hasTrustedCalibrationSource(item.calibration_source) ? item.diameter_mm : null;
    };
    const positive = value => Number.isFinite(value) && value > 0;
    const physical = [
      ["D1", diameter("D1", measures.max_diameter_mm)],
      ["D2", diameter("D2", measures.ortho_diameter_mm)],
    ].flatMap(([label, value]) => positive(value) ? [`${label} ${reportMm.format(value)} mm`] : []);
    const orads = /^(?:O[- ]?RADS\s*)?([0-5])$/i.exec(reportText(review.orads_score ?? review.orads));
    const doppler = reportText(review?.doppler_score ?? feedback.doppler_score);
    const follicles = feedback.follicle_review;
    sides[side].push({
      imageId: image.image_id,
      raw: raw || "",
      verifiedOverlay: overlaySource === "verified" ? annotated || "" : "",
      morphology: reportText(review?.morphology_description) || reportLesionType(review?.lesion_type),
      notes: reportText(review?.clinical_notes),
      measurement: physical.join(" · "),
      doppler,
      orads: orads ? `O-RADS ${orads[1]} – ${oradsPlainMeaning[orads[1]]}` : "",
      follicleCount: follicles?.confirmed === true && Array.isArray(follicles.marks) ? follicles.marks.length : null,
    });
  }
  const signoff = study.report_signoff;
  const finalized = ["SIGNED_PRELIM", "APPROVED", "LOCKED"].includes(study.report_status);

  let doctorTitle = "";
  let doctorName = "";

  if (finalized && signoff?.doctor_name) {
    doctorTitle = signoff.doctor_title || "";
    doctorName = formatDoctorWithTitle(signoff.doctor_name, doctorTitle) || signoff.doctor_name;
  } else {
    let assignedDoctor = "";
    if (typeof study.assigned_physician_name === "string" && study.assigned_physician_name.trim()) {
      const candidate = study.assigned_physician_name.trim();
      if (candidate !== "Chưa ghi nhận" && candidate !== "Chưa phân công") {
        assignedDoctor = candidate;
      }
    }
    if (!assignedDoctor && study.assignee_id) {
      if (state.user?.id && study.assignee_id === state.user.id) {
        const userFullName = state.user.full_name;
        if (typeof userFullName === "string" && userFullName.trim()) {
          assignedDoctor = userFullName.trim();
        }
      }
    }

    if (assignedDoctor) {
      doctorName = assignedDoctor;
      // The assignee's own title (server PDF uses the same); doctor_title is the reviewer's, kept as fallback.
      const title = typeof study.assignee_title === "string" ? study.assignee_title : study.doctor_title;
      doctorTitle = typeof title === "string" ? title.trim() : "";
    }
  }

  const age = reportText(study.patient_age);

  return {
    hospitalName: reportText(study.report_header || study.facility_name) || "Chưa ghi nhận",
    departmentName: reportText(study.facility_address || study.department_name),
    rpid: study.visit_no || "Chưa cấp",
    reportTitle: "PHIẾU KẾT QUẢ SIÊU ÂM BUỒNG TRỨNG",
    orderDate: ngayBaoCao(study.study_date),
    completedDate: study.completed_at ? ngayBaoCao(study.completed_at) : "",
    patientName: reportText(study.patient_name) || "Chưa ghi nhận",
    patientId: reportText(study.patient_code || study.patient_id) || "Chưa ghi nhận",
    patientDob: ngayBaoCao(study.patient_birth_date),
    patientAge: /^\d+$/.test(age) ? `${age} tuổi` : age,
    patientGender: ({ F: "Nữ", M: "Nam", female: "Nữ", male: "Nam", other: "Khác" }[study.patient_gender]) ||
      (study.patient_gender === "unknown" ? "" : reportText(study.patient_gender)) || "Chưa ghi nhận",
    menopause: ({ PRE: "Chưa mãn kinh", POST: "Đã mãn kinh" })[study.menopausal_status] || "",
    orderName: reportText(study.order_name) || "Chưa ghi nhận",
    clinicalDiagnosis: reportText(study.clinical_indication || study.clinical_diagnosis) || "Chưa ghi nhận",
    technique: reportText(study.probe_type || study.technique) || "Chưa ghi nhận",
    sides,
    sideStatus: { right: trangThaiBaoCaoDoiBen(study, "R"), left: trangThaiBaoCaoDoiBen(study, "L") },
    r_size: sides.right.length ? "Chưa ghi nhận" : "Chưa có ảnh khám",
    l_size: sides.left.length ? "Chưa ghi nhận" : "Chưa có ảnh khám",
    c1: reportText(signoff?.conclusion) || "Chưa ghi nhận",
    follow: reportText(signoff?.recommendations) || "Chưa ghi nhận",
    isApproved: signoff?.status === "APPROVED",
    isPreliminary: signoff?.status === "SIGNED_PRELIM",
    approvalDate: reportText(signoff?.signed_at),
    doctorTitle: reportText(doctorTitle),
    doctorName: doctorName || "Chưa ghi nhận",
  };
}

// Report readers include patients: one decimal, Vietnamese comma, plain-language O-RADS meaning (ACR O-RADS US v2022).
const reportMm = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const oradsPlainMeaning = {
  0: "chưa đánh giá đầy đủ do hạn chế kỹ thuật",
  1: "buồng trứng bình thường / sinh lý",
  2: "gần như chắc chắn lành tính (nguy cơ ác tính < 1%)",
  3: "nguy cơ ác tính thấp (1 – < 10%)",
  4: "nguy cơ ác tính trung bình (10 – < 50%)",
  5: "nguy cơ ác tính cao (≥ 50%)",
};

function reportText(value) {
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return typeof value === "string" && value.trim() !== "Chưa ghi nhận" ? value.trim() : "";
}

function reportLesionType(value) {
  const text = reportText(value);
  return ["unspecified", "chưa đánh giá"].includes(text.toLowerCase()) ? "" : text;
}

const vinmecSideLabels = { right: "Buồng trứng phải", left: "Buồng trứng trái", unknown: "Chưa xác định bên" };

// Code 128 symbols 0–106, as alternating bar and space widths in modules.
const code128Patterns = [
  "212222", "222122", "222221", "121223", "121322", "131222", "122213", "122312", "132212", "221213", "221312", "231212",
  "112232", "122132", "122231", "113222", "123122", "123221", "223211", "221132", "221231", "213212", "223112", "312131",
  "311222", "321122", "321221", "312212", "322112", "322211", "212123", "212321", "232121", "111323", "131123", "131321",
  "112313", "132113", "132311", "211313", "231113", "231311", "112133", "112331", "132131", "113123", "113321", "133121",
  "313121", "211331", "231131", "213113", "213311", "213131", "311123", "311321", "331121", "312113", "312311", "332111",
  "314111", "221411", "431111", "111224", "111422", "121124", "121421", "141122", "141221", "112214", "112412", "122114",
  "122411", "142112", "142211", "241211", "221114", "413111", "241112", "134111", "111242", "121142", "121241", "114212",
  "124112", "124211", "411212", "421112", "421211", "212141", "214121", "412121", "111143", "111341", "131141", "114113",
  "114311", "411113", "411311", "113141", "114131", "311141", "411131", "211412", "211214", "211232", "2331112",
];

function renderVisitBarcode(visitNo) {
  if (typeof visitNo !== "string" || !/^\d{6}$/.test(visitNo)) return "";
  const startB = 104;
  const digits = [...visitNo].map(character => character.charCodeAt(0) - 32);
  const checksum = (startB + digits.reduce((sum, symbol, index) => sum + symbol * (index + 1), 0)) % 103;
  const quietZone = 12;
  let x = quietZone;
  const bars = [];
  for (const symbol of [startB, ...digits, checksum, 106]) {
    [...code128Patterns[symbol]].forEach((module, index) => {
      const width = Number(module);
      if (index % 2 === 0) bars.push(`M${x} 0h${width}v50h-${width}z`);
      x += width;
    });
  }
  return `<svg class="vinmec-barcode" role="img" aria-label="Mã vạch Code 128 của phiếu ${visitNo}"
    viewBox="0 0 ${x + quietZone} 50" shape-rendering="crispEdges"><path d="${bars.join(" ")}" fill="#101820"></path></svg>`;
}

function vinmecImageCandidates(data) {
  return Object.entries(data.sides).flatMap(([side, entries]) =>
    entries.filter(entry => entry.raw).map((entry, index) => ({ side, ...entry, index })),
  ).sort((a, b) => a.index - b.index);
}

export function renderVinmecReportMarkup(data, selectedImages, showVerifiedOverlay = false) {
  const optional = (id, label, value) => reportText(value)
    ? `<div class="datum"><span class="key">${label}</span><strong id="vm_${id}">${esc(value)}</strong></div>`
    : `<span id="vm_${id}" hidden></span>`;

  const findings = Object.entries(data.sides).map(([side, entries]) => {
    if (side === "unknown" && !entries.length) return "";
    const status = data.sideStatus[side];
    const findings = entries.filter(entry =>
      [entry.morphology, entry.notes, entry.measurement, entry.doppler, entry.orads, entry.follicleCount]
        .some(value => reportText(value)),
    );
    const summary = status || (!findings.length ? "Chưa ghi nhận kết quả" : "");
    return `<div class="finding vinmec-row">
      <h3>${vinmecSideLabels[side]}</h3>
      ${summary ? `<p class="hint vinmec-finding-status">${esc(summary)}</p>` : ""}
      ${findings.map((entry, index) => {
        const right = index === 0 && side === "right";
        const left = index === 0 && side === "left";
        const item = (label, value, id) => {
          const hasVal = value !== null && value !== undefined && String(value).trim() !== "";
          return `<li${hasVal ? "" : " hidden"}><i>${label}</i><span${id ? ` id="${id}"` : ""}>${esc(hasVal ? value : "")}</span></li>`;
        };
        return `${findings.length > 1 ? `<p class="hint vinmec-finding-status">Tổn thương ${index + 1}</p>` : ""}
          <ul class="finding-list">
            ${item("Hình thái", entry.morphology, right ? "vm_r_lesion" : "")}
            ${item("Kích thước", entry.measurement, right ? "vm_r_measure" : "")}
            ${item("Doppler màu (điểm màu)", entry.doppler, right ? "vm_r_doppler" : "")}
            ${item("Phân tầng O-RADS", entry.orads)}
            ${item("Số nang noãn đã xác nhận trên ảnh", entry.follicleCount ?? "")}
            
          </ul>`;
      }).join("")}
    </div>`;
  }).join("");

  const sideConclusions = ["right", "left"].map(side => {
    const details = [...new Set(data.sides[side].map(entry => entry.notes).filter(reportText))];
    if (!details.length) return "";
    return `<div class="vinmec-side-conclusion"><strong>${vinmecSideLabels[side]}</strong>${details.map(detail => `<p>${esc(detail)}</p>`).join("")}</div>`;
  }).join("");

  const cards = vinmecImageCandidates(data)
    .filter(entry => !selectedImages || selectedImages.has(entry.imageId)).slice(0, 2);
  const imageBlocks = cards.map(({ side, raw, verifiedOverlay }, i) => {
    const sideLabel = vinmecSideLabels[side];
    const overlay = showVerifiedOverlay && verifiedOverlay;
    const caption = overlay ? "Đường viền phân đoạn đã xác nhận" : "Ảnh gốc";
    return `<div class="image-block raw-block vinmec-card" data-card-side="${side}" data-card-kind="${overlay ? "verified" : "raw"}">
      <div class="image-label">${sideLabel} <span>Ảnh số ${String(i + 1).padStart(2, "0")}</span></div>
      <div class="image-box vinmec-ph"><img src="${esc(overlay || raw)}" alt="${overlay ? caption : "Ảnh siêu âm gốc"} · ${sideLabel}" /></div>
      <div class="image-caption vinmec-cap"><span>${caption}</span></div>
    </div>`;
  }).join("");

  return `
    <header class="header vinmec-head">
      <div class="brand-logo">
        ${VINMEC_SVG_LOGO}
      </div>
      <div class="hospital vinmec-hosp">
        <strong id="vm_hospitalName">${esc(data.hospitalName)}</strong>
        <address class="hospital-address"><span id="vm_departmentName"${data.departmentName ? "" : " hidden"}>${esc(data.departmentName)}</span></address>
      </div>
      <div class="barcode-wrap vinmec-rpid">
        <small>Mã ca khám</small>
        ${renderVisitBarcode(data.rpid)}
        <b id="vm_rpid">${esc(data.rpid)}</b>
      </div>
    </header>

    <div class="document-title vinmec-times">
      <h1 id="vm_reportTitle">${esc(data.reportTitle)}</h1>
      ${data.documentStatus === "" ? "" : `<p class="vinmec-report-disclosure"><strong>${esc(data.documentStatus ?? "BẢN XEM TRƯỚC · CHƯA PHÁT HÀNH")}</strong></p>`}
      <p class="secondary">Ngày siêu âm: <strong id="vm_orderDate">${esc(data.orderDate)}</strong></p>
    </div>

    <section class="patient-box vinmec-pt" aria-label="Thông tin người bệnh">
      <div class="datum vinmec-name"><span class="key">Họ và tên</span><strong id="vm_patientName">${esc(data.patientName)}</strong></div>
      <div class="datum"><span class="key">Mã bệnh nhân</span><strong id="vm_patientId">${esc(data.patientId)}</strong></div>
      <div class="datum"><span class="key">Ngày sinh</span><strong id="vm_patientDob">${esc(data.patientDob)}</strong></div>
      ${optional("patientAge", "Tuổi lúc khám", data.patientAge)}
      <div class="datum"><span class="key">Giới tính</span><strong id="vm_patientGender">${esc(data.patientGender)}</strong></div>
      ${optional("menopause", "Tình trạng mãn kinh", data.menopause)}
      ${optional("clinicalDiagnosis", "Chỉ định lâm sàng", data.clinicalDiagnosis)}
      ${optional("technique", "Kỹ thuật", data.technique)}
    </section>

    <section aria-label="Mô tả siêu âm">
      <h2 class="section-title">I. Mô tả siêu âm</h2>
      <div class="findings vinmec-find">${findings}</div>
    </section>
    <span id="vm_r_size" hidden></span><span id="vm_l_size" hidden></span>

    <section aria-label="Hình ảnh siêu âm" id="imageSection" class="vinmec-image-section"${cards.length ? "" : " hidden"}>
      <div class="picture-title"><h2 class="section-title">II. Hình ảnh siêu âm</h2></div>
      <div class="image-grid vinmec-gallery">${imageBlocks}</div>
    </section>

    <section class="conclusion vinmec-concl" aria-label="Kết luận">
      <h2 class="section-title">III. Kết luận</h2>
      <p id="vm_c1"${reportText(data.c1) ? "" : " hidden"}>${esc(data.c1)}</p>
      ${!reportText(data.c1) && !sideConclusions ? '<p class="hint">Chưa có kết luận được bác sĩ xác nhận.</p>' : ''}
      ${sideConclusions}
      <p class="vinmec-follow" id="vm_follow"${reportText(data.follow) ? "" : " hidden"}><strong>Đề nghị:</strong> ${esc(data.follow)}</p>
    </section>

    <section class="sign-row vinmec-sign" aria-label="Xác nhận bác sĩ">
      <div>
        ${data.isApproved || data.isPreliminary ? `
          <p class="${data.isApproved ? "vinmec-approved-badge" : "vinmec-preview-badge"}">${data.isApproved ? "Đã duyệt chuyên môn" : "Đã ký sơ bộ"}</p>
        ` : ""}
        ${data.approvalDate ? `<p class="vinmec-sign-date">Ngày ký: ${esc(data.approvalDate)}</p>` : ""}
      </div>
      <div class="sign-right vinmec-signature">
        <strong>BÁC SĨ PHỤ TRÁCH</strong>
        <p class="vinmec-sign-instruction">(Ký, ghi rõ họ tên)</p>
        <div class="sign-space" aria-hidden="true"></div>
        ${reportText(data.doctorName) ? `<b id="vm_doctorName">${esc(data.doctorName)}</b>` : '<b id="vm_doctorName" hidden></b>'}
      </div>
    </section>`;
}

export function updateDoctorSignature(container, doctorName) {
  const el = (typeof Element !== "undefined" && container instanceof Element)
    ? (container.id === "vm_doctorName" ? container : container.querySelector("#vm_doctorName"))
    : (container && container.id === "vm_doctorName"
      ? container
      : container && typeof container.querySelector === "function"
        ? container.querySelector("#vm_doctorName")
        : typeof document !== "undefined" ? document.getElementById("vm_doctorName") : null);
  if (!el) return;
  const name = reportText(doctorName);
  el.textContent = name;
  if (name) {
    el.removeAttribute("hidden");
  } else {
    el.setAttribute("hidden", "");
  }
}

export async function hienThiBaoCao(root, id) {
  const rawId = String(id || "").split("?")[0];
  const studyId = decodeURIComponent(rawId);
  const routeHash = location.hash;
  const options = new URLSearchParams(routeHash.split("?")[1] || "");
  const shouldAutoPrint = options.get("print") === "1";
  const revisionParam = options.get("revision");
  const requiredRevision = revisionParam === null ? null : /^\d+$/.test(revisionParam) ? Number(revisionParam) : NaN;

  root.innerHTML =
    `<header class="report-workspace-heading">
      <div class="report-workspace-main">
        <div class="report-workspace-title">
          <h1>Phiếu kết quả</h1>
          <p>Kết quả từng bên được lưu riêng và cần bác sĩ xác nhận.</p>
        </div>
        <div class="report-workspace-actions">
          <button
            type="button"
            class="btn quiet report-back-btn"
            data-action="back-to-viewer"
          >
            <span aria-hidden="true">←</span>
            Quay lại
          </button>
          <button
            type="button"
            class="btn secondary report-approve-btn"
            data-action="approve-report"
            hidden
          >
            Phê duyệt phiếu
          </button>
          <button
            type="button"
            class="btn secondary report-lock-btn"
            data-action="lock-case"
            hidden
          >
            Khóa hồ sơ
          </button>
          <button
            type="button"
            class="btn primary report-print-btn"
            data-action="print"
            disabled
          >
            <svg width="18" height="18"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true">
              <path d="M4 2h10l6 6v14H4z
                       m10 0v6h6
                       M8 13h8m-8 4h8"/>
            </svg>
            In / Lưu PDF
          </button>
        </div>
      </div>
      <div class="report-export-notice"
           role="note">
        <svg width="15" height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true">
          <rect x="5" y="10" width="14"
                height="11" rx="2"/>
          <path d="M8 10V7a4 4 0 0 1 8 0v3"/>
        </svg>
        <span>Chưa đủ điều kiện in hoặc lưu PDF cho phiên bản này.</span>
      </div>
    </header>
    <div id="reportData">${loading()}</div>`;
  const target = root.querySelector("#reportData"),
    identity = state.user?.id,
    sessionVersion = state.sessionVersion;
  let disposed = false, printTimer, printRoot;
  const clearPrint = () => { printRoot?.remove(); printRoot = null; };
  const active = () => !disposed && routeHash === location.hash && root.isConnected &&
    target.isConnected && root.contains(target) && identity === state.user?.id && sessionVersion === state.sessionVersion;
  const printBtn = root.querySelector("[data-action=print]");
  const backBtn = root.querySelector("[data-action=back-to-viewer]");
  const approveBtn = root.querySelector("[data-action=approve-report]");
  const lockBtn = root.querySelector("[data-action=lock-case]");
  const exportNotice = root.querySelector(".report-export-notice");
  if (backBtn) {
    backBtn.onclick = () => {
      location.hash = "#viewer/" + encodeURIComponent(studyId);
    };
  }
  printBtn.disabled = true;

  const verifyEnvironment = async () => {
    try {
      const capabilities = await request("/api/capabilities");
      if (!active()) return false;
      const currentCapabilities = capabilities && typeof capabilities === "object" && !Array.isArray(capabilities)
        ? capabilities
        : {};
      state.capabilities = currentCapabilities;
      updateEnvironmentNotices();
      return isVerifiedResearchEnvironment(currentCapabilities);
    } catch {
      if (active()) {
        state.capabilities = {};
        updateEnvironmentNotices();
      }
      return false;
    }
  };

  const showEnvironmentBlock = () => {
    printBtn.disabled = true;
    if (approveBtn) approveBtn.hidden = true;
    if (lockBtn) lockBtn.hidden = true;
    if (exportNotice) exportNotice.hidden = false;
    target.innerHTML = `<section class="banner warning report-environment-block" role="alert">
      <strong>Đã khóa phiếu vì chưa xác minh được môi trường dữ liệu.</strong>
      <p>Không tải nội dung ca hoặc cho phép in cho đến khi máy chủ xác nhận chế độ, trạng thái xác thực và nguồn dữ liệu.</p>
      <button class="btn small" type="button" data-action="retry-environment">Kiểm tra lại môi trường</button>
      <p class="muted small" data-environment-status aria-live="polite"></p>
    </section>`;
    const retryEnvironment = target.querySelector("[data-action=retry-environment]");
    retryEnvironment.onclick = async () => {
      retryEnvironment.disabled = true;
      const verified = await verifyEnvironment();
      if (!active()) return;
      if (verified) {
        window.dispatchEvent(new Event("ova:rerender"));
        return;
      }
      target.querySelector("[data-environment-status]").textContent =
        "Chưa xác minh được. Nút in vẫn bị khóa; kiểm tra kết nối rồi thử lại.";
      retryEnvironment.disabled = false;
    };
  };

  if (!(await verifyEnvironment())) {
    if (!active()) return;
    showEnvironmentBlock();
    return () => { disposed = true; clearTimeout(printTimer); };
  }

  try {
    // Reports read server snapshots; opening one must not restore/mutate a viewer draft.
    const c = await request("/api/cases/" + encodeURIComponent(studyId));
    if (!active()) return;
    if (c.study_id !== studyId && c.visit_no !== studyId) throw Error("Máy chủ trả về ca khám khác yêu cầu.");
    c.images = activeReportImages(c.images);
    if (!c.images || c.images.length === 0) {
      throw Error("Ca khám chưa có ảnh siêu âm. Vui lòng tải ảnh trong phần Tiếp nhận trước khi xuất phiếu.");
    }
    const readiness = reportReadiness(c, requiredRevision, hasUnsavedReportChanges(c));
    const syntheticMode = state.capabilities.synthetic_demo_mode;
    const syntheticReport = syntheticMode || c.is_demo === true;
    for (const image of c.images) {
      if (syntheticReport || confirmedReportReview(image.review)) {
        const review = image.review;
        const ai = image.prediction;
        const excluded = (review?.disposition || review?.hitl_feedback?.disposition) === "EXCLUDED";
        const verified = review?.verified_mask_rle;
        const allowAI = syntheticReport && (!review || (review.prediction_id === ai?.prediction_id &&
          review.result_source !== "MANUAL" && review.doctor_action !== "REJECTED_ALL"));
        const mask = excluded ? null : verified || (allowAI ? ai?.rle_mask : null);
        try {
          image.mask = mask ? decode(mask) : null;
        } catch {
          image.mask = null;
        }
        image.overlaySource = verified ? "verified" : "ai";
        image.measurements = review ? savedReviewMeasurements(image) : ai?.measurements;
      }
    }
    const assets = await mapWithConcurrency(c.images, REPORT_IMAGE_CONCURRENCY, image =>
      syntheticReport || confirmedReportReview(image.review) ? reportImages(image) : []);
    if (!active()) return;

    const orderedImages = c.images
      .map((anh, index) => ({ image: anh, assets: assets[index] }))
      .sort((a, b) => {
        const rank = (side) => (side === "L" ? 0 : side === "R" ? 1 : 2);
        return rank(a.image.laterality) - rank(b.image.laterality);
      })
      .map((entry, index) => ({ ...entry, imageNumber: index + 1 }));

    const initialVinmecData = buildVinmecReportData(c, assets, orderedImages);
    const researchNotice = syntheticReport ? "DỮ LIỆU TỔNG HỢP · CHỈ DÙNG CHO NGHIÊN CỨU"
      : "CHỈ DÙNG CHO NGHIÊN CỨU · KHÔNG PHÁT HÀNH LÂM SÀNG";
    initialVinmecData.documentStatus = initialVinmecData.isApproved || initialVinmecData.isPreliminary
      ? researchNotice
      : syntheticReport ? researchNotice + " · CHƯA DUYỆT CHUYÊN MÔN" : "";
    const imageCandidates = vinmecImageCandidates(initialVinmecData);
    const selectedImages = new Set(imageCandidates.slice(0, 2).map(entry => entry.imageId));
    let showVerifiedOverlay = false;

    const attachBanners = () => {
      target.insertAdjacentHTML("afterbegin", `<p class="banner ${readiness.canPrint ? "" : "warning"}" data-report-state="${readiness.code}" role="status">${esc(readiness.message)}</p>`);
    };

    const renderContent = (showVinmec) => {
      if (showVinmec) {
        target.innerHTML = `
          <div class="report-preview-label">
            <h2>Bản xem trước</h2><span>Khổ giấy A4</span>
            <div style="display:flex;gap:8px;align-items:center;">
              ${syntheticReport ? '<button type="button" class="btn secondary small" id="btnToggleSyntheticReport">Xem bản nghiên cứu RUO</button>' : ''}
            </div>
          </div>
          ${!syntheticReport && imageCandidates.length ? `<fieldset class="report-image-picker">
            <legend>Ảnh in trên phiếu (tối đa 2)</legend>
            ${imageCandidates.map(({ side, index, imageId, raw }) => `<label>
              <input type="checkbox" data-report-image="${esc(imageId)}"${selectedImages.has(imageId) ? " checked" : ""}>
              <img src="${esc(raw)}" alt="">
              <span>${vinmecSideLabels[side]} · ${index + 1}</span>
            </label>`).join("")}
            ${imageCandidates.some(image => image.verifiedOverlay) ? `<label>
              <input type="checkbox" data-report-overlay${showVerifiedOverlay ? " checked" : ""}>
              Hiện đường viền đã xác nhận
            </label>` : ""}
          </fieldset>` : ""}
          <div class="vinmec-view-wrapper canvas" id="vinmecReportWrapper">
            <article class="sheet vinmec-page" id="vinmecPage" aria-label="Nội dung phiếu kết quả">
              ${renderVinmecReportMarkup(initialVinmecData, selectedImages, showVerifiedOverlay)}
            </article>
          </div>
        `;
        updateDoctorSignature(target, initialVinmecData?.doctorName);
        const imageChoices = [...target.querySelectorAll("[data-report-image]")];
        const renderPage = () => {
          target.querySelector("#vinmecPage").innerHTML = renderVinmecReportMarkup(initialVinmecData, selectedImages, showVerifiedOverlay);
        };
        target.querySelector("[data-report-overlay]")?.addEventListener("change", event => {
          showVerifiedOverlay = event.target.checked;
          renderPage();
        });
        const updateImageChoices = () => {
          for (const choice of imageChoices) choice.disabled = !choice.checked && selectedImages.size >= 2;
        };
        for (const choice of imageChoices) {
          choice.onchange = () => {
            if (choice.checked) selectedImages.add(choice.dataset.reportImage);
            else selectedImages.delete(choice.dataset.reportImage);
            updateImageChoices();
            renderPage();
          };
        }
        updateImageChoices();
        target.querySelector("#btnToggleSyntheticReport")?.addEventListener("click", () => {
          renderContent(false);
          attachBanners();
        });
      } else {
        target.innerHTML = `
          <div class="report-preview-toolbar" style="margin-bottom:12px;display:flex;justify-content:flex-end;">
            <button type="button" class="btn secondary small" id="btnToggleVinmecReport">Xem Phiếu kết quả Vinmec A4</button>
          </div>
          ${renderReportDocument({ ...c, is_demo: true }, assets)}
        `;
        target.querySelector("#btnToggleVinmecReport")?.addEventListener("click", () => {
          renderContent(true);
          attachBanners();
        });
      }
    };
    renderContent(!syntheticReport);
    attachBanners();

    const triggerPrint = async () => {
      if (!active() || printBtn.disabled) return;
      printBtn.disabled = true;
      clearPrint();
      let canRetry = true;
      try {
        if (!(await verifyEnvironment())) {
          if (active()) showEnvironmentBlock();
          return;
        }
        if (!active()) return;
        const fresh = await request("/api/cases/" + encodeURIComponent(c.study_id));
        if (!active()) return;
        fresh.images = activeReportImages(fresh.images);
        const current = reportReadiness(fresh, c.review_revision, hasUnsavedReportChanges(fresh));
        if (!current.canPrint || state.capabilities.synthetic_demo_mode !== syntheticMode ||
            fresh.is_demo !== c.is_demo || fresh.study_id !== c.study_id || fresh.report_status !== c.report_status ||
            JSON.stringify(buildVinmecReportData(fresh)) !== JSON.stringify(buildVinmecReportData(c)) ||
            fresh.images.length !== c.images.length ||
            c.images.some(image => !fresh.images.some(candidate => candidate.image_id === image.image_id &&
              candidate.review?.review_id === image.review?.review_id &&
              candidate.prediction?.prediction_id === image.prediction?.prediction_id &&
              candidate.laterality === image.laterality))) {
          canRetry = false;
          if (exportNotice) exportNotice.hidden = current.canPrint;
          const status = target.querySelector("[data-report-state]");
          status.dataset.reportState = current.canPrint ? "revision-conflict" : current.code;
          status.classList.add("warning");
          status.textContent = current.canPrint
            ? "Dữ liệu đã thay đổi. Tải lại phiếu trước khi in."
            : current.message;
          return;
        }
        if (fresh.report_signoff) {
          const pName = fresh.patient_name;
          const pId = fresh.patient_code || fresh.patient_id;
          if (!pName || pName === "Chưa ghi nhận" || !pId || pId === "Chưa ghi nhận") {
            toast("Không thể xuất phiếu chính thức khi thiếu thông tin định danh người bệnh (họ tên, mã bệnh nhân).", true);
            return;
          }
        }
        const print = document.createElement("div");
        print.id = "printRoot";
        print.hidden = true;
        const disclosure = document.createElement("p");
        disclosure.className = "printed-report-disclosure";
        disclosure.textContent = researchNotice;
        print.append(disclosure);
        if (!active()) return;
        const report = target.querySelector("#vinmecPage, .report")?.cloneNode(true);
        if (!report) throw new Error("Không tìm thấy phiếu để in. Vui lòng tải lại phiếu.");
        report.removeAttribute("id");
        report.querySelectorAll("[id]:not(svg [id])").forEach(element => element.removeAttribute("id"));
        const gradient = report.querySelector("#vmGoldGradReport");
        if (gradient) {
          gradient.id += "Print";
          report.querySelector('[fill="url(#vmGoldGradReport)"]')?.setAttribute("fill", "url(#vmGoldGradReportPrint)");
        }
        print.append(report);
        printRoot = print;
        document.body.append(print);
        await Promise.all(
          [...print.querySelectorAll("img")].map((i) => i.decode().catch(() => {})),
        );
        if (!active()) { print.remove(); return; }
        window.addEventListener("afterprint", clearPrint, { once: true });
        window.print();
      } catch (e) {
        if (active()) toast(e.message, true);
      } finally {
        if (active() && (target.querySelector("#vinmecPage") || target.querySelector(".report"))) printBtn.disabled = !canRetry;
      }
    };

    printBtn.disabled = !readiness.canPrint;
    if (exportNotice) exportNotice.hidden = readiness.canPrint;
    printBtn.onclick = triggerPrint;

    const unsavedChanges = hasUnsavedReportChanges(c);
    const revisionMismatch = readiness.code === "revision-conflict";
    if (approveBtn) approveBtn.hidden = unsavedChanges || revisionMismatch || !canApproveReport(c);
    if (lockBtn) lockBtn.hidden = unsavedChanges || revisionMismatch || !canLockReport(c);
    bindReportGovernanceActions(root, c, (action, result) => {
      if (!active()) return;
      if (action === "approve" && options.has("revision") && Number.isInteger(result?.review_revision)) {
        const nextOptions = new URLSearchParams(options);
        nextOptions.set("revision", String(result.review_revision));
        location.hash = `#report/${encodeURIComponent(c.study_id)}?${nextOptions.toString()}`;
        return;
      }
      window.dispatchEvent(new Event("ova:rerender"));
    });

    if (shouldAutoPrint) {
      printTimer = setTimeout(() => {
        if (active() && !printBtn.disabled) {
          printBtn.click();
        }
      }, 350);
    }
    return () => {
      disposed = true;
      clearTimeout(printTimer);
      window.removeEventListener("afterprint", clearPrint);
      clearPrint();
    };
  } catch (e) {
    if (!active()) return;
    target.innerHTML = `<div class="banner warning" role="alert" style="padding:20px;display:flex;flex-direction:column;gap:12px;margin:24px 0">
      <div style="display:flex;align-items:center;gap:10px">
        <strong class="report-error-title">Chưa thể hiển thị phiếu kết quả</strong>
      </div>
      <p class="report-error-description">${esc(e.message)}</p>
      <div class="actions" style="margin-top:8px;display:flex;gap:12px">
        <button type="button" class="btn primary" data-action="retry-report">Thử tải lại phiếu</button>
      </div>
    </div>`;
    const retry = target.querySelector("[data-action=retry-report]");
    if (retry)
      retry.onclick = () => window.dispatchEvent(new Event("ova:rerender"));
  }
}
