import { state, draftKey, maskDraftKey } from "./state.js";
import { layCaBenh } from "./cases.js";
import { protectedImage, request } from "./api.js";

import { letterbox } from "./coordinates.js";
import { unavailableMeasurements } from "./measurement-fallback.js";
import { fitPrintRootToOnePage } from "./print-fit.js";
import { $, esc, button, loading, errorBox, toast } from "./ui.js";
import { buildResearchDraft } from "./research-report-draft.js";
import { isVerifiedResearchEnvironment, updateEnvironmentNotices } from "./environment-notices.js";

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

function researchDraftPanel(study) {
  const panel = document.createElement("details");
  panel.className = "research-report-draft";

  const heading = document.createElement("summary");
  heading.id = "researchDraftHeading";
  heading.textContent = "Tạo bản nháp (chưa lưu vào hồ sơ)";
  const disclosure = document.createElement("p");
  disclosure.id = "researchDraftDisclosure";
  disclosure.className = "muted small";
  disclosure.textContent = "Chọn một bên để tạo bản nháp từ dữ liệu đã rà soát.";

  const sideLabel = document.createElement("label");
  sideLabel.className = "field";
  sideLabel.htmlFor = "researchDraftSide";
  sideLabel.textContent = "Bên khám";
  const sideSelect = document.createElement("select");
  sideSelect.id = "researchDraftSide";
  sideSelect.setAttribute("aria-label", "Chọn bên cho bản nháp");
  const placeholder = document.createElement("option");
  placeholder.value = "";
  placeholder.textContent = "Chọn bên…";
  sideSelect.append(placeholder);
  for (const anh of study.images) {
    const option = document.createElement("option");
    option.value = anh.image_id;
    option.textContent =
      anh.laterality === "L"
        ? "Buồng trứng trái"
        : anh.laterality === "R"
          ? "Buồng trứng phải"
          : "Bên chưa xác định";
    sideSelect.append(option);
  }
  sideLabel.append(sideSelect);

  const draftLabel = document.createElement("label");
  draftLabel.className = "field";
  draftLabel.htmlFor = "researchDraftText";
  draftLabel.textContent = "Bản nháp có thể chỉnh sửa · chưa lưu vào hồ sơ";
  const draftText = document.createElement("textarea");
  draftText.id = "researchDraftText";
  draftText.rows = 10;
  draftText.disabled = true;
  draftText.setAttribute(
    "aria-describedby",
    "researchDraftDisclosure researchDraftMissing",
  );
  draftLabel.append(draftText);

  const missing = document.createElement("p");
  missing.id = "researchDraftMissing";
  missing.className = "small";
  missing.setAttribute("role", "status");
  missing.setAttribute("aria-live", "polite");
  const actions = document.createElement("div");
  actions.className = "actions";
  const copyButton = document.createElement("button");
  copyButton.id = "researchDraftCopy";
  copyButton.type = "button";
  copyButton.className = "btn small";
  copyButton.textContent = "Sao chép bản nháp";
  copyButton.disabled = true;
  const copyStatus = document.createElement("span");
  copyStatus.className = "muted small";
  copyStatus.setAttribute("role", "status");
  copyStatus.setAttribute("aria-live", "polite");
  actions.append(copyButton, copyStatus);
  panel.append(heading, disclosure, sideLabel, draftLabel, missing, actions);

  const drafts = new Map();
  let selectedImage = null;
  let selectedDisclosure = "";
  sideSelect.addEventListener("change", () => {
    if (selectedImage) drafts.set(selectedImage.image_id, draftText.value);
    selectedImage =
      study.images.find((anh) => anh.image_id === sideSelect.value) || null;
    if (!selectedImage) {
      draftText.value = "";
      draftText.textContent = "";
      draftText.disabled = true;
      missing.textContent = "";
      disclosure.textContent = "Chọn một bên để tạo bản nháp từ dữ liệu đã rà soát.";
      selectedDisclosure = "";
      copyButton.disabled = true;
      copyStatus.textContent = "";
      return;
    }

    const result = buildResearchDraft({
      visitNumber: study.visit_no || null,
      image: selectedImage,
    });
    selectedDisclosure = result.disclosure;
    draftText.textContent = result.text;
    draftText.value = drafts.get(selectedImage.image_id) ?? result.text;
    draftText.disabled = false;
    disclosure.textContent = result.disclosure;
    missing.textContent = result.missingFields.length
      ? `Cần bổ sung: ${result.missingFields.join("; ")}`
      : "Không ghi nhận trường thiếu trong dữ liệu được đưa vào bản nháp.";
    copyButton.disabled = false;
    copyStatus.textContent = "";
  });
  draftText.addEventListener("input", () => {
    if (selectedImage) drafts.set(selectedImage.image_id, draftText.value);
  });
  copyButton.addEventListener("click", async () => {
    if (!selectedImage) return;
    if (!navigator.clipboard?.writeText) {
      copyStatus.textContent = "Trình duyệt không hỗ trợ sao chép tự động.";
      return;
    }
    try {
      await navigator.clipboard.writeText(
        `${draftText.value.trimEnd()}\n\n${selectedDisclosure}`,
      );
      copyStatus.textContent = "Đã sao chép bản nháp.";
    } catch {
      copyStatus.textContent = "Không thể sao chép; hãy chọn và sao chép thủ công.";
    }
  });

  return panel;
}

export function formatOradsAttribution(anh) {
  const value =
    anh?.review?.orads_score ||
    anh?.review?.orads ||
    anh?.orads ||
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
    return !review?.review_id || !review.doctor_id ||
      (review.review_status || review.hitl_feedback?.review_status) === "DRAFT" ||
      (review.disposition === "EXCLUDED" && !review.exclusion_reason?.trim())
      ? [`ảnh ${index + 1} (${image.laterality || "chưa xác định bên"})`] : [];
  });
  if (!study?.images?.length || missing.length || !["REVIEWED", "SIGNED_PRELIM", "APPROVED", "LOCKED"].includes(study.status))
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
  const orads = Boolean(banXemXet?.orads_score || banXemXet?.orads || anh?.orads);
  return `Mô tả: ${morphology ? "đã ghi nhận" : "chưa ghi nhận"} · O-RADS: ${orads ? "đã ghi nhận" : "chưa ghi nhận"}`;
}

export function reportMaskSource(anh) {
  if (anh?.review?.verified_mask_rle) return "Lớp phủ đã được rà soát";
  if (anh?.prediction?.rle_mask) return "Lớp phủ AI · chưa rà soát";
  return "Nguồn lớp phủ chưa xác định";
}

const dinhDangSoBaoCao = (value) =>
  Number.isFinite(value) ? value.toFixed(2) : "Chưa ghi nhận";

// Must match the calibrated sources the server returns (source_measurements.du_lieu_mo_ta_hieu_chuan);
// the viewer's calibrate call is stored as "manual_caliper".
const TRUSTED_CALIBRATION_SOURCES = ["MANUAL", "manual_caliper", "DICOM"];
const hasTrustedCalibrationSource = (nguon) => TRUSTED_CALIBRATION_SOURCES.includes(nguon);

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
      ? `Nguồn hiệu chuẩn: ${values.calibrationSource === "DICOM" ? "DICOM" : ["MANUAL", "manual_caliper"].includes(values.calibrationSource) ? "nhập tay" : "chờ xác nhận"}.`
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
    NOT_VISUALIZED: "Không quan sát được",
    SURGICALLY_ABSENT: "Đã phẫu thuật cắt bỏ",
    NORMAL: "Đã ghi nhận bình thường",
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
      return `<article class="report-evidence-entry">${itemLabel}<p class="report-overlay-status">${esc(reportReviewStatus(anh))}</p><div class="report-image-pair"><figure><img src="${original}" alt="Ảnh gốc ${esc(benBaoCao(anh))}"><figcaption>ẢNH GỐC${resolutionNote}</figcaption></figure><figure><img src="${overlay}" alt="Lớp phủ trên ảnh ${esc(benBaoCao(anh))}"><figcaption>LỚP PHỦ${resolutionNote}</figcaption></figure></div><p class="report-clinical-review-status">${esc(reportClinicalReviewStatus(anh))}</p>${formatReportMeasurements(anh)}</article>`;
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
      return `<section class="report-page report-evidence-page"><header class="report-evidence-header"><h1>HÌNH ẢNH KHÁM · ẢNH ${entry.imageNumber}</h1><div class="report-patient-line"><p>Hồ sơ tại cơ sở: <strong>${esc(study.patient_name || "Không gắn hồ sơ")}</strong></p><p class="report-pseudonym-line">Mã hồ sơ: <strong class="report-pseudonym">${esc(study.patient_id || "Chưa cấp")}</strong></p><p>Visit: <strong>${esc(visitNumber)}</strong></p><p>${esc(benBaoCao(entry.image))}</p></div></header>${body}<footer class="report-footer"><span>Study ID: ${esc(study.study_id)}</span><span>Revision: ${esc(study.review_revision ?? 0)}</span><span>Trang ${index + 2}/${pageCount}</span></footer></section>`;
  }).join("");

  return `<article class="report" aria-label="Kết quả khám buồng trứng">
    <section class="report-page report-summary-page">
      <header class="report-header">
        ${reportHeader ? `<p class="report-facility-name">${esc(reportHeader)}</p>` : ""}
        <h1>KẾT QUẢ KHÁM</h1>
      </header>


      <div class="report-patient-line"><p>Hồ sơ tại cơ sở: <strong>${esc(study.patient_name || "Không gắn hồ sơ")}</strong></p><p class="report-pseudonym-line">Mã hồ sơ: <strong class="report-pseudonym">${esc(study.patient_id || "Chưa cấp")}</strong></p><p>Visit: <strong>${esc(visitNumber)}</strong></p><p>Ngày khám: <strong>${esc(ngayBaoCao(study.study_date))}</strong></p></div>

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

async function reportImages(i) {
  const url = await protectedImage("/api/images/" + i.image_id + "/source.png");
  let anhNguon;
  try {
    anhNguon = new Image();
    anhNguon.src = url;
    await withReportDecodeTimeout(anhNguon.decode());
    if (!i.mask || i.mask.length !== 512 * 512) {
      throw new Error("Mask báo cáo không có kích thước 512 × 512 đã kiểm tra.");
    }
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
    const box = letterbox(dimensions.width, dimensions.height);
    g.globalAlpha = 0.35;
    g.drawImage(
      matNa,
      box.left,
      box.top,
      box.width,
      box.height,
      0,
      0,
      c.width,
      c.height,
    );
    g.globalAlpha = 1;
    const m = i.measurements;
    const primaryLesion = m?.lesions?.[0];
    const dmaxPoints = m?.caliper_dmax_points || primaryLesion?.caliper_dmax_points;
    const dorthPoints = m?.caliper_dorth_points || primaryLesion?.caliper_dorth_points;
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
    for (const points of [dmaxPoints, dorthPoints]) {
      if (Array.isArray(points) && points.length === 2) {
        drawCaliper(points, "#fff", 2);
      }
    }
    const manualCalipers = i.review?.hitl_feedback?.manual_calipers || [];
    for (const caliper of manualCalipers) {
      if (caliper?.coordinate_space !== "decoded-source-image" ||
          !["D1", "D2"].includes(caliper.label) || !Array.isArray(caliper.points) ||
          caliper.points.length !== 2 || caliper.points.some(point => !Array.isArray(point) || point.length !== 2 || !point.every(Number.isFinite))) continue;
      const points = caliper.points.map(([x, y]) => [
        x * dimensions.width / chieuRongNguon,
        y * dimensions.height / chieuCaoNguon,
      ]);
      drawCaliper(points, "#101820", Math.max(3, dimensions.width / 400));
      drawCaliper(points, "#ffbf47", Math.max(1.5, dimensions.width / 900));
      g.font = `bold ${Math.max(14, dimensions.width / 45)}px system-ui, sans-serif`;
      g.lineWidth = Math.max(3, dimensions.width / 500);
      g.strokeStyle = "#101820";
      g.strokeText(`BS · ${caliper.label}`, (points[0][0] + points[1][0]) / 2 + 5, (points[0][1] + points[1][1]) / 2 - 5);
      g.fillStyle = "#ffbf47";
      g.fillText(`BS · ${caliper.label}`, (points[0][0] + points[1][0]) / 2 + 5, (points[0][1] + points[1][1]) / 2 - 5);
    }
    const overlay = c.toDataURL();
    return [original, overlay, dimensions.downscaled];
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

export const VINMEC_TEXT_FIELDS = [
  "hospitalName", "departmentName", "rpid", "reportTitle", "orderDate", "completedDate",
  "patientName", "patientId", "patientDob", "patientGender", "orderName", "clinicalDiagnosis",
  "technique", "r_size", "r_lesion", "r_measure", "r_doppler", "l_size", "l_note",
  "douglas", "c1", "c2", "follow", "signDate", "doctorTitle", "doctorName"
];

export const VINMEC_LABELS = {
  hospitalName: "Tên bệnh viện / Cơ sở",
  departmentName: "Địa chỉ bệnh viện",
  rpid: "Mã phiếu / Mã Visit",
  reportTitle: "Tiêu đề phiếu",
  orderDate: "Thời gian chỉ định",
  completedDate: "Thời gian thực hiện",
  patientName: "Họ và tên người bệnh",
  patientId: "Mã người bệnh (PID)",
  patientDob: "Ngày sinh / Năm sinh",
  patientGender: "Giới tính",
  orderName: "Chỉ định chuyên môn",
  clinicalDiagnosis: "Chẩn đoán lâm sàng",
  technique: "Kỹ thuật thực hiện",
  r_size: "Buồng trứng phải: Kích thước",
  r_lesion: "Buồng trứng phải: Tổn thương",
  r_measure: "Buồng trứng phải: Số đo caliper/diện tích",
  r_doppler: "Buồng trứng phải: Doppler màu",
  l_size: "Buồng trứng trái: Kích thước",
  l_note: "Buồng trứng trái: Nhận xét",
  douglas: "Cùng đồ Douglas & tiểu khung",
  c1: "Kết luận 1 (Tổn thương chính)",
  c2: "Kết luận 2 (Đối bên / tiểu khung)",
  follow: "Đề nghị / Kế hoạch theo dõi",
  signDate: "Ngày ký phiếu",
  doctorTitle: "Chức danh bác sĩ",
  doctorName: "Bác sĩ thực hiện",
};

export const VINMEC_WIDE_FIELDS = [
  "orderName", "clinicalDiagnosis", "technique", "r_lesion", "r_measure",
  "r_doppler", "l_note", "douglas", "c1", "c2", "follow"
];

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

export function buildVinmecReportData(study, assets, orderedImages) {
  orderedImages = orderedImages?.filter(entry => entry.image.review?.disposition !== "EXCLUDED");
  const rightEntry = orderedImages?.find((e) => e.image.laterality === "R") || null;
  const leftEntry = orderedImages?.find((e) => e.image.laterality === "L") || null;
  const anyEntry = rightEntry || leftEntry || orderedImages?.[0] || null;

  const rightValues = rightEntry ? danhSachGiaTriPhepDoBaoCao(rightEntry.image) : null;
  const leftValues = leftEntry ? danhSachGiaTriPhepDoBaoCao(leftEntry.image) : null;

  const formatSideSize = (entry, values) => {
    if (!entry) return "Chưa có ảnh khám";
    if (values && values.diameter && values.diameter !== "Chưa ghi nhận") {
      return values.diameter;
    }
    return "Chưa ghi nhận";
  };

  const formatSideMeasure = (values) => {
    if (!values || !values.diameter || values.diameter === "Chưa ghi nhận") {
      return "Chưa ghi nhận";
    }
    const areaStr = values.area && values.area !== "Chưa ghi nhận" ? `; diện tích ${values.area}` : "";
    return `${values.diameter}${areaStr} (đo bằng phần mềm hỗ trợ)`;
  };

  const banXemXet = anyEntry?.image?.review;
  const primaryOrads = banXemXet?.orads_score || banXemXet?.orads || null;
  const primaryMorph = banXemXet?.morphology_description || banXemXet?.lesion_type || null;
  const savedConclusion = [
    primaryMorph,
    primaryOrads ? `phân loại ${primaryOrads}` : null,
  ].filter(Boolean).join(", ");
  const studyDateStr = ngayBaoCao(study?.study_date);

  const sourcedText = (...values) => values.find(
    (value) => typeof value === "string" && value.trim(),
  )?.trim() || "Chưa ghi nhận";

  const formatSignDate = (signedAt, altDate) => {
    const raw = (typeof signedAt === "string" && signedAt.trim())
      ? signedAt.trim()
      : (typeof altDate === "string" && altDate.trim() ? altDate.trim() : null);
    if (!raw) return "Chưa ghi nhận";
    const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(raw);
    if (match) return `Ngày ${match[3]} tháng ${match[2]} năm ${match[1]}`;
    return raw;
  };

  const defaultHospitalAddress = "Số 458 Minh Khai, Phường Vĩnh Tuy, Quận Hai Bà Trưng, Hà Nội.";
  const hospitalAddress = sourcedText(
    study?.facility_address,
    study?.hospital_address,
    study?.hospitalAddress,
    study?.address,
    study?.facility?.address,
    study?.department_name && study.department_name !== "Chưa ghi nhận" ? study.department_name : null,
    defaultHospitalAddress,
  );

  return {
    hospitalName: sourcedText(study?.report_header, study?.facility_name),
    departmentName: hospitalAddress,
    rpid: study?.visit_no || "Chưa cấp",
    reportTitle: "PHIẾU KẾT QUẢ SIÊU ÂM BUỒNG TRỨNG",
    orderDate: studyDateStr,
    completedDate: sourcedText(study?.completed_at, study?.performed_at),
    patientName: sourcedText(study?.patient_name),
    patientId: sourcedText(study?.patient_id),
    patientDob: sourcedText(/^\d{4}-\d{2}-\d{2}$/.test(study?.patient_birth_date || "")
      ? study.patient_birth_date.split("-").reverse().join("/") : study?.patient_birth_date, study?.patient_dob),
    patientGender: sourcedText(study?.patient_gender === "unknown" ? null
      : ({ female: "Nữ", male: "Nam", other: "Khác" }[study?.patient_gender] ?? study?.patient_gender)),
    orderName: sourcedText(study?.order_name),
    clinicalDiagnosis: sourcedText(study?.clinical_diagnosis, study?.clinical_indication),
    technique: sourcedText(study?.technique),
    r_size: formatSideSize(rightEntry, rightValues),
    r_lesion: sourcedText(rightEntry?.image?.review?.morphology_description, rightEntry?.image?.review?.lesion_type),
    r_measure: rightEntry ? formatSideMeasure(rightValues) : "Chưa có ảnh khám",
    r_doppler: rightEntry?.image?.review?.doppler_score != null
      ? `Điểm Doppler: ${rightEntry.image.review.doppler_score}`
      : "Chưa ghi nhận",
    l_size: formatSideSize(leftEntry, leftValues),
    l_note: sourcedText(leftEntry?.image?.review?.morphology_description, leftEntry?.image?.review?.lesion_type),
    douglas: sourcedText(study?.douglas_findings, study?.cul_de_sac_findings),
    douglasStatus: sourcedText(study?.douglas_status),
    c1: savedConclusion || "Chưa ghi nhận",
    c2: sourcedText(study?.contralateral_findings),
    follow: sourcedText(study?.follow_up_recommendation, study?.follow_up, banXemXet?.follow_up_recommendation),
    signDate: formatSignDate(study?.signed_at, study?.study_date || banXemXet?.reviewed_at || study?.created_at),
    doctorTitle: (typeof (study?.reviewer_title || study?.doctor_title || (typeof state !== "undefined" && state?.user?.title ? state.user.title : null)) === "string" && (study?.reviewer_title || study?.doctor_title || state?.user?.title).trim())
      ? (study?.reviewer_title || study?.doctor_title || state?.user?.title).trim()
      : "Bác sĩ chuyên khoa Chẩn đoán hình ảnh",
    doctorName: formatDoctorWithTitle(
      [
        study?.reviewer_name,
        study?.doctor_name,
        study?.assignee_name,
        banXemXet?.doctor_name,
        banXemXet?.reviewer_name,
        typeof state !== "undefined" && state?.user?.full_name ? state.user.full_name : null,
        typeof state !== "undefined" && state?.user?.username && state?.user?.role === "DOCTOR" ? state.user.username : null,
      ].find((v) => typeof v === "string" && v.trim() && v !== "Chưa ghi nhận" && !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(v.trim())),
      study?.reviewer_title || study?.doctor_title || (typeof state !== "undefined" && state?.user?.title ? state.user.title : null),
    ) || "Chưa ghi nhận",
    right_raw: rightEntry?.assets?.[0] || "",
    right_mask: rightEntry?.assets?.[1] || "",
    left_raw: leftEntry?.assets?.[0] || "",
    left_mask: leftEntry?.assets?.[1] || "",
  };
}

export function renderVinmecCard(cur, side, kind, title, sub) {
  const src = cur[`${side}_${kind}`];
  return `<div class="vinmec-card ${src ? "" : "noimg"}" data-card-side="${side}" data-card-kind="${kind}">
    <div class="vinmec-cap"><span>${title}</span><em>${sub}</em></div>
    <div class="vinmec-ph">${src ? `<img alt="${title} - ${side === "right" ? "buồng trứng phải" : "buồng trứng trái"}" src="${src}">` : '<div class="vinmec-empty">Chưa có ảnh</div>'}</div>
  </div>`;
}

export function renderVinmecReportMarkup(data) {
  return `
    <header class="vinmec-head">
      ${VINMEC_SVG_LOGO}
      <div class="vinmec-hosp"><b id="vm_hospitalName">${esc(data.hospitalName)}</b><span id="vm_departmentName">${esc(data.departmentName)}</span></div>
      <div class="vinmec-rpid">Mã phiếu<b id="vm_rpid">${esc(data.rpid)}</b></div>
    </header>


    <h1 id="vm_reportTitle">${esc(data.reportTitle)}</h1>
    <div class="vinmec-times">Chỉ định: <span id="vm_orderDate">${esc(data.orderDate)}</span> &nbsp;•&nbsp; Thực hiện: <span id="vm_completedDate">${esc(data.completedDate)}</span></div>

    <section class="vinmec-pt">
      <div class="vinmec-kv vinmec-name"><i>Họ và tên</i><b id="vm_patientName">${esc(data.patientName)}</b></div>
      <div class="vinmec-kv"><i>Mã người bệnh</i><b id="vm_patientId">${esc(data.patientId)}</b></div>
      <div class="vinmec-kv"><i>Ngày sinh</i><b id="vm_patientDob">${esc(data.patientDob)}</b></div>
      <div class="vinmec-kv"><i>Giới tính</i><b id="vm_patientGender">${esc(data.patientGender)}</b></div>
    </section>

    <h2>Thông tin chỉ định</h2>
    <div class="vinmec-ind">
      <p><i>Chỉ định:</i> <span id="vm_orderName">${esc(data.orderName)}</span></p>
      <p><i>Lý do khám / chẩn đoán lâm sàng:</i> <span id="vm_clinicalDiagnosis">${esc(data.clinicalDiagnosis)}</span></p>
      <p><i>Kỹ thuật:</i> <span id="vm_technique">${esc(data.technique)}</span></p>
    </div>

    <h2>Mô tả hình ảnh</h2>
    <div class="vinmec-find">
      <div class="vinmec-row">
        <div class="vinmec-lab">Buồng trứng phải<small>${data.right_raw ? "Có khám" : "Chưa có ảnh"}</small></div>
        <div class="vinmec-txt">
          <ul>
            <li><i>Kích thước</i><span id="vm_r_size">${esc(data.r_size)}</span></li>
            <li><i>Tổn thương</i><span id="vm_r_lesion">${esc(data.r_lesion)}</span></li>
            <li><i>Số đo</i><span class="vinmec-hl" id="vm_r_measure">${esc(data.r_measure)}</span></li>
            <li><i>Doppler màu</i><span id="vm_r_doppler">${esc(data.r_doppler)}</span></li>
          </ul>
        </div>
      </div>
      <div class="vinmec-row">
        <div class="vinmec-lab">Buồng trứng trái<small>${data.left_raw ? "Có khám" : "Chưa có ảnh"}</small></div>
        <div class="vinmec-txt">
          <ul>
            <li><i>Kích thước</i><span id="vm_l_size">${esc(data.l_size)}</span></li>
            <li><i>Nhận xét</i><span id="vm_l_note">${esc(data.l_note)}</span></li>
          </ul>
        </div>
      </div>
      <div class="vinmec-row">
        <div class="vinmec-lab">Túi cùng Douglas &amp; tiểu khung<small>${esc(data.douglasStatus)}</small></div>
        <div class="vinmec-txt">
          <ul>
            <li><span id="vm_douglas">${esc(data.douglas)}</span></li>
          </ul>
        </div>
      </div>
    </div>

    <h2>Hình ảnh siêu âm</h2>
    <div class="vinmec-side-label ${data.right_raw || data.right_mask ? "" : "noimg"}" id="vm_lbl_right">Buồng trứng phải</div>
    <div class="vinmec-imgs" id="vm_g_right">
      ${renderVinmecCard(data, "right", "raw", "Ảnh siêu âm gốc", "B-mode")}
      ${renderVinmecCard(data, "right", "mask", "Mask bác sĩ đã rà soát", "Nguồn theo hồ sơ rà soát")}
    </div>
    <div class="vinmec-side-label ${data.left_raw || data.left_mask ? "" : "noimg"}" id="vm_lbl_left">Buồng trứng trái</div>
    <div class="vinmec-imgs" id="vm_g_left">
      ${renderVinmecCard(data, "left", "raw", "Ảnh siêu âm gốc", "B-mode")}
      ${renderVinmecCard(data, "left", "mask", "Mask bác sĩ đã rà soát", "Nguồn theo hồ sơ rà soát")}
    </div>
    <p class="vinmec-note">Ảnh và kết quả lấy từ bản rà soát đã lưu trên máy chủ. Mọi hiệu chỉnh cần được lưu tại hệ thống trước khi in.</p>

    <section class="vinmec-concl">
      <h2>Kết luận</h2>
      <ol>
        <li id="vm_c1">${esc(data.c1)}</li>
        <li id="vm_c2">${esc(data.c2)}</li>
      </ol>
      <div class="vinmec-follow" id="vm_follow">${esc(data.follow)}</div>
    </section>

    <section class="vinmec-sign">
      <div>
        <div class="vinmec-d" id="vm_signDate">${esc(data.signDate)}</div>
        <div id="vm_doctorTitle">${esc(data.doctorTitle)}</div>
        <div class="vinmec-sp"></div>
        <b id="vm_doctorName">${esc(data.doctorName)}</b>
      </div>
    </section>
  `;
}

function attachVinmecEditor(container, initialData, onPrint) {
  let cur = { ...initialData };

  const updateFields = () => {
    VINMEC_TEXT_FIELDS.forEach((key) => {
      const el = container.querySelector(`#vm_${key}`);
      if (el) el.textContent = cur[key] || "";
    });
    ["right", "left"].forEach((side) => {
      const gEl = container.querySelector(`#vm_g_${side}`);
      if (gEl) {
        gEl.innerHTML =
          renderVinmecCard(cur, side, "raw", "Ảnh siêu âm gốc", "B-mode") +
          renderVinmecCard(cur, side, "mask", "Mask bác sĩ đã rà soát", "Nguồn theo hồ sơ rà soát");
      }
      const lbl = container.querySelector(`#vm_lbl_${side}`);
      if (lbl) {
        lbl.classList.toggle("noimg", !(cur[`${side}_raw`] || cur[`${side}_mask`]));
      }
    });
    wireUploads();
  };

  const wireUploads = () => {
    container.querySelectorAll(".vinmec-up").forEach((inp) => {
      inp.onchange = () => {
        const tep = inp.files && inp.files[0];
        if (!tep) return;
        if (!tep.type.startsWith("image/")) {
          toast("Vui lòng chọn tệp hình ảnh.", true);
          return;
        }
        const side = inp.getAttribute("data-upload-side");
        const kind = inp.getAttribute("data-upload-kind");
        const reader = new FileReader();
        reader.onload = () => {
          cur[`${side}_${kind}`] = reader.result;
          updateFields();
        };
        reader.readAsDataURL(tep);
      };
    });
  };

  const modal = container.querySelector("#vinmecModal");
  const modalBody = container.querySelector("#vinmecModalBody");

  const openModal = () => {
    if (!modal || !modalBody) return;
    modalBody.innerHTML = VINMEC_TEXT_FIELDS.map((key) => {
      const isWide = VINMEC_WIDE_FIELDS.includes(key);
      const nhan = VINMEC_LABELS[key] || key;
      const val = esc(cur[key] || "");
      return `<div class="${isWide ? "vinmec-w" : ""}"><label for="in_vm_${key}">${esc(nhan)}</label><input id="in_vm_${key}" value="${val}"></div>`;
    }).join("");
    modal.classList.add("on");
  };

  const closeModal = () => {
    modal?.classList.remove("on");
  };

  const applyModal = () => {
    VINMEC_TEXT_FIELDS.forEach((key) => {
      const input = container.querySelector(`#in_vm_${key}`);
      if (input) cur[key] = input.value;
    });
    updateFields();
    closeModal();
    toast("Đã cập nhật nội dung phiếu kết quả.");
  };

  container.querySelectorAll("[data-action=edit-vinmec-inner]").forEach((btn) => {
    btn.onclick = openModal;
  });
  container.querySelectorAll("[data-action=close-vinmec-modal]").forEach((btn) => {
    btn.onclick = closeModal;
  });
  container.querySelectorAll("[data-action=apply-vinmec-modal]").forEach((btn) => {
    btn.onclick = applyModal;
  });
  container.querySelectorAll("[data-action=print-vinmec-inner]").forEach((btn) => {
    btn.onclick = () => {
      if (typeof onPrint === "function") onPrint();
    };
  });

  wireUploads();

  return {
    openModal,
    getData: () => cur,
  };
}

export async function hienThiBaoCao(root, id) {
  const rawId = String(id || "").split("?")[0];
  const studyId = decodeURIComponent(rawId);
  const options = new URLSearchParams(location.hash.split("?")[1] || "");
  const shouldAutoPrint = options.get("print") === "1";
  const requiredRevision = options.has("revision") ? Number(options.get("revision")) : null;

  root.innerHTML =
    `<header class="report-workspace-heading">
      <div class="report-workspace-title">
        <h1>Phiếu kết quả</h1>
        <p class="muted">Kết quả từng bên được lưu riêng và cần bác sĩ xác nhận.</p>
      </div>
      <div class="report-workspace-actions">
        ${button("← Quay lại hệ thống", "back-to-viewer", "quiet")}
        ${button("Chỉnh sửa nội dung", "edit-vinmec", "secondary", "edit")}
        <span class="report-export-notice muted small" role="note">Xuất tham khảo đang khóa: cần phê duyệt, consent và khử định danh.</span>
        ${button("In / Lưu PDF", "print", "primary", "file")}
      </div>
    </header>
    <div id="reportData">${loading()}</div>`;
  const target = root.querySelector("#reportData"),
    identity = state.user?.id,
    sessionVersion = state.sessionVersion;
  let disposed = false, printTimer;
  const active = () => !disposed && root.isConnected && target.isConnected && root.contains(target) && identity === state.user?.id && sessionVersion === state.sessionVersion;
  const printBtn = root.querySelector("[data-action=print]");
  const backBtn = root.querySelector("[data-action=back-to-viewer]");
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
    const c = await layCaBenh(studyId);
    if (!active()) return;
    if (!c.images || c.images.length === 0) {
      throw Error("Ca khám chưa có ảnh siêu âm. Vui lòng tải ảnh trong phần Tiếp nhận trước khi xuất phiếu.");
    }
    const readiness = reportReadiness(c, requiredRevision, hasUnsavedReportChanges(c));
    {
      for (const i of c.images) {
        if (i.review && (i.review.max_diameter_mm != null || i.review.ortho_diameter_mm != null || i.review.total_area_cm2 != null)) {
          i.measurements = savedReviewMeasurements(i);
        } else {
          let liveM;
          try {
            liveM = await request(
              "/api/images/" + i.image_id + "/measurements",
              { method: "POST", body: { rle_mask: i.review?.verified_mask_rle || i.prediction?.rle_mask || { shape: [512, 512], first_val: 0, counts: [262144] } } },
            );
          } catch (measurementError) {
            // Measurements are optional; their failure must not hide the clinician's saved report text.
            if (measurementError?.name === "AbortError") throw measurementError;
            liveM = unavailableMeasurements(i.prediction?.measurements, i.pixel_spacing_mm);
          }
          if (!active()) return;
          // Review without stored physical units stays uncalibrated; do not retrofit
          // a subsequently changed image calibration into the saved review.
          i.measurements = {
            ...liveM,
            ...(i.review ? { calibrated: false, max_diameter_mm: null, ortho_diameter_mm: null, total_area_cm2: null } : {}),
          };
        }
      }
    }
    const assets = await mapWithConcurrency(c.images, REPORT_IMAGE_CONCURRENCY, reportImages);
    if (!active()) return;

    const orderedImages = c.images
      .map((anh, index) => ({ image: anh, assets: assets[index] }))
      .sort((a, b) => {
        const rank = (side) => (side === "L" ? 0 : side === "R" ? 1 : 2);
        return rank(a.image.laterality) - rank(b.image.laterality);
      })
      .map((entry, index) => ({ ...entry, imageNumber: index + 1 }));

    const initialVinmecData = buildVinmecReportData(c, assets, orderedImages);

    target.innerHTML = `
      <section class="banner report-readiness ${readiness.canPrint ? "" : "warning"}" role="status" data-report-state="${readiness.code}">
        <strong>${readiness.canPrint ? "Phiếu đã sẵn sàng" : "Cần hoàn tất rà soát"}</strong>
        <p>${esc(readiness.message)}</p>
        ${readiness.code === "revision-conflict" ? '<button type="button" class="btn small" data-action="current-report">Xem phiên bản hiện tại</button>' : ""}
      </section>
      <div class="report-preview-label"><h2>Bản xem trước</h2><span>Khổ giấy A4</span></div>
      <div class="vinmec-view-wrapper" id="vinmecReportWrapper">
        <article class="vinmec-page" id="vinmecPage" aria-label="Nội dung phiếu kết quả">
          ${renderVinmecReportMarkup(initialVinmecData)}
        </article>
      </div>
      <div class="vinmec-modal" id="vinmecModal">
        <div class="vinmec-mc">
          <div class="vinmec-mh"><span>Chỉnh sửa nội dung phiếu</span><button type="button" class="btn small" data-action="close-vinmec-modal">Đóng</button></div>
          <div class="vinmec-mb" id="vinmecModalBody"></div>
          <div class="vinmec-mf"><button type="button" class="btn" data-action="close-vinmec-modal">Hủy</button><button type="button" class="btn primary" data-action="apply-vinmec-modal">Cập nhật</button></div>
        </div>
      </div>
    `;
    const currentReport = target.querySelector('[data-action="current-report"]');
    if (currentReport) currentReport.onclick = () => {
      location.hash = "#report/" + encodeURIComponent(studyId);
    };

    const triggerPrint = async () => {
      if (!active() || printBtn.disabled) return;
      printBtn.disabled = true;
      try {
        if (!(await verifyEnvironment())) {
          if (active()) showEnvironmentBlock();
          return;
        }
        if (!active()) return;
        const fresh = await layCaBenh(studyId);
        if (!active()) return;
        const current = reportReadiness(fresh, c.review_revision, hasUnsavedReportChanges(fresh));
        if (!current.canPrint || fresh.images.length !== c.images.length ||
            c.images.some(image => !fresh.images.some(candidate => candidate.image_id === image.image_id &&
              candidate.review?.review_id === image.review?.review_id))) {
          target.querySelector('[data-report-state]').textContent = current.canPrint
            ? "Dữ liệu rà soát đã thay đổi. Tải lại phiếu trước khi in."
            : current.message;
          return;
        }
        if (state.capabilities?.case_workflow === true) {
          await request(
            "/api/workspace/cases/" + c.study_id + "/report-export",
            { method: "POST", body: { version: c.version } },
          );
        }
        document.getElementById("printRoot")?.remove();
        const print = document.createElement("div");
        print.id = "printRoot";
        print.hidden = true;
        if (!active()) return;
        const vinmecReport = target.querySelector("#vinmecPage")?.cloneNode(true);
        if (!vinmecReport) throw new Error("Không tìm thấy mẫu phiếu Vinmec để in. Vui lòng tải lại phiếu.");
        print.append(vinmecReport);
        document.body.append(print);
        await Promise.all(
          [...print.querySelectorAll("img")].map((i) => i.decode().catch(() => {})),
        );
        if (!active()) { print.remove(); return; }
        fitPrintRootToOnePage(print);
        window.print();
      } catch (e) {
        if (active()) toast(e.message, true);
      } finally {
        if (active() && (target.querySelector("#vinmecPage") || target.querySelector(".report"))) printBtn.disabled = !readiness.canPrint;
      }
    };

    printBtn.disabled = !readiness.canPrint;
    printBtn.onclick = triggerPrint;

    const editor = attachVinmecEditor(target, initialVinmecData, triggerPrint);
    const editBtn = root.querySelector("[data-action=edit-vinmec]");
    if (editBtn) {
      editBtn.onclick = () => editor.openModal();
    }
    if (shouldAutoPrint) {
      printTimer = setTimeout(() => {
        if (active() && !printBtn.disabled) {
          printBtn.click();
        }
      }, 350);
    }
    return () => { disposed = true; clearTimeout(printTimer); document.getElementById("printRoot")?.remove(); };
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
