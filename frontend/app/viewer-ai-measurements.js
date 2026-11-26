import { hasTrustedCalibrationSource } from "./measurement-fallback.js";
import { esc } from "./ui.js";

const number = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 3 });
const clinicalNumber = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 });
const spacingNumber = new Intl.NumberFormat("vi-VN", { maximumSignificantDigits: 6 });

// Antral/dominant follicle counting covers small structures; anything larger is a cystic lesion
// for O-RADS assessment, not a follicle.
export const FOLLICLE_MAX_MM = 10;

export const trustedCalibration = (m) => m?.calibrated === true && hasTrustedCalibrationSource(m.calibration_source);

/** Physical diameter of an AI follicle candidate in mm, or null when the scale is not trusted. */
export function follicleCandidateMm(measurements, item, index = -1) {
  if (!trustedCalibration(measurements)) return null;
  const mm = item?.diameter_mm ?? measurements.follicles?.diameters_mm?.[index];
  if (Number.isFinite(mm)) return mm;
  const spacing = measurements.pixel_spacing_mm;
  // Pixel diameters convert only when they are on the source grid the spacing refers to.
  return measurements.coordinate_space === "decoded-source-image" && Number.isFinite(item?.diameter_px) &&
    Number.isFinite(spacing) && spacing > 0 ? item.diameter_px * spacing : null;
}

export const isFollicleSized = (measurements, item, index) => !(follicleCandidateMm(measurements, item, index) > FOLLICLE_MAX_MM);

// Unknown values are omitted (null), never shown as zero or as a "missing" label.
function format(value, unit = "", formatter = number) {
  if (!Number.isFinite(value) || value < 0) return null;
  return [formatter.format(value), unit].filter(Boolean).join(" ");
}


// Equivalent-area circle diameter: 2·sqrt(A/π).
const equivalentDiameter = area => Number.isFinite(area) && area > 0 ? 2 * Math.sqrt(area / Math.PI) : null;

const rows = entries => {
  const known = entries.filter(([, value]) => value != null && value !== "");
  return known.length ? `<dl class="ai-measurement-list">${known.map(([label, value]) =>
    `<div><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>` : "";
};

const cards = (items, label, entries) => items.map((item, index) =>
  `<div class="ai-measurement-card"><h5>${label} ${index + 1}</h5>${rows(entries(item, index))}</div>`).join("");

// D1/D2 and the region count live in the panel's primary summary; this block holds the follicle
// estimate and, collapsed, the secondary measurements and technical details.
export function aiMeasurementsMarkup(prediction) {
  const m = prediction?.measurements;
  if (!m || !Object.keys(m).length) return "";

  const physical = trustedCalibration(m);
  const calibrated = value => physical ? value : null;
  // With a trusted scale only physical values are shown (1 decimal); pixels only without one.
  const measurement = (physicalValue, unit, pixels, pixelUnit = "px") =>
    physical ? format(physicalValue, unit, clinicalNumber) : format(pixels, pixelUnit, clinicalNumber);
  const spacing = calibrated(m.pixel_spacing_mm ?? prediction.provenance?.pixel_spacing_mm);
  const source = m.calibration_source === "DICOM" ? "DICOM" : "Hiệu chuẩn thủ công";
  const reliability = {
    AUTO_CALIPER_ACCEPTABLE: "Đạt ngưỡng kiểm tra tự động",
    MANUAL_CALIPER_RECOMMENDED: "Nên kiểm tra lại bằng caliper thủ công",
  }[m.lesion_caliper_reliability?.status] || null;
  const diameter = (data, key) => measurement(calibrated(data[key + "_mm"]), "mm", data[key + "_px"]);
  const eqDiameter = data => measurement(
    calibrated(equivalentDiameter(Number.isFinite(data.area_cm2) ? data.area_cm2 * 100 : null)), "mm",
    equivalentDiameter(data.area_px));
  const confidence = prediction.confidence_score;
  const noRegion = m.total_lesions === 0;
  const secondary = rows([
    ...(noRegion ? [] : [
      ["Tổng diện tích vùng", measurement(calibrated(m.total_area_cm2), "cm²", m.total_area_px, "px²")],
      ["D3", format(calibrated(m.d3_mm), "mm", clinicalNumber)],
      ["Tổng thể tích vùng", format(calibrated(m.total_volume_cm3), "cm³", clinicalNumber)],
    ]),
    ["Hiệu chuẩn", physical ? source : null],
    ["Tỷ lệ hiệu chuẩn ảnh nguồn", Number.isFinite(spacing) && spacing > 0 ? format(spacing, "mm/px", spacingNumber) : null],
    ["Độ tin cậy của mask", Number.isFinite(confidence) && confidence >= 0 && confidence <= 1
      ? format(confidence * 100, "%", clinicalNumber) : null],
    ["Điểm chất lượng ảnh (IQA)", format(prediction.iqa?.iqa_score ?? prediction.iqa_score)],
    ["Kiểm tra số đo D1/D2", reliability],
  ]);

  const regionRows = region => [
    ["D1", diameter(region, "max_diameter")],
    ["D2", diameter(region, "ortho_diameter")],
    ["Đường kính tương đương", eqDiameter(region)],
    ["Diện tích", measurement(calibrated(region.area_cm2), "cm²", region.area_px, "px²")],
    ["Chu vi", measurement(calibrated(region.perimeter_mm), "mm", region.perimeter_px)],
    ["D3", format(calibrated(region.d3_mm), "mm", clinicalNumber)],
    ["Thể tích", format(calibrated(region.volume_cm3), "cm³", clinicalNumber)],
  ];

  // The follicle count and per-follicle list already live in the primary summary and the
  // "Đếm nang noãn" tool; here only what the doctor must act on: analysis warnings and the 2–9 mm count.
  const f = m.follicles;
  const detected = f && f.analysis_status !== "FAILED";
  const allItems = detected ? Array.from({
    length: Math.max(f.items?.length ?? 0, f.diameters_px?.length ?? 0, physical ? (f.diameters_mm?.length ?? 0) : 0),
  }, (_, index) => ({ item: f.items?.[index] ?? {}, index })) : [];
  // Every candidate was lesion-sized: this image has no follicle estimate to show.
  const onlyLargeStructures = allItems.length > 0 && !allItems.some(({ item, index }) => isFollicleSized(m, item, index));
  const follicleSection = !f || onlyLargeStructures ? "" : [
    f.analysis_status === "FAILED" ? '<p class="small">AI chưa tách được các vùng nghi nang noãn trên ảnh này.</p>' : "",
    f.ambiguity_flags?.includes("AMBIGUOUS_STRUCTURE") ? '<p class="small">Có cấu trúc khó phân biệt nang noãn, cần rà soát trên ảnh.</p>' : "",
    rows([["Nang noãn 2–9 mm (AI ước tính)", format(detected ? calibrated(f.count_in_range) : null)]]),
  ].join("");
  const details = [
    secondary,
    m.lesions?.length ? `<h4>Số đo từng vùng phân đoạn</h4>${cards(m.lesions, "Vùng", regionRows)}` : "",
    m.filtered_components?.length ? `<h4>Thành phần đã lọc</h4>${cards(m.filtered_components, "Thành phần", regionRows)}` : "",
  ].join("");
  return `${follicleSection}
    ${details ? `<details class="ai-measurement-details"><summary>Chi tiết kỹ thuật</summary>${details}</details>` : ""}`;
}
