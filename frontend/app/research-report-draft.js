const disclosure =
  "Bản nháp nghiên cứu RUO; nội dung cần bác sĩ kiểm tra và xác nhận.";

const textValue = (...values) =>
  values.find((value) => typeof value === "string" && value.trim())?.trim() ||
  null;

const numberValue = (value) =>
  typeof value === "number" && Number.isFinite(value) ? value : null;

const formatNumber = (value) => value.toFixed(2);

export function buildResearchDraft({ studyCode, image: anh } = {}) {
  const lines = [];
  const missingFields = [];
  const code = textValue(studyCode);
  const laterality =
    anh?.laterality === "L"
      ? "Buồng trứng trái"
      : anh?.laterality === "R"
        ? "Buồng trứng phải"
        : null;
  const banXemXet = anh?.review || {};

  if (code) lines.push(`Mã ca: ${code}`);
  else missingFields.push("Mã ca");
  if (laterality) lines.push(`Bên: ${laterality}`);
  else missingFields.push("Bên khảo sát");

  const orads = textValue(banXemXet.orads_score, banXemXet.orads, anh?.orads);
  const morphology = textValue(
    banXemXet.morphology_description,
    anh?.morphologyDesc,
  );
  const notes = textValue(banXemXet.clinical_notes, anh?.notes);

  if (orads)
    lines.push(`O-RADS do bác sĩ ghi nhận: ${orads}`);
  else missingFields.push("O-RADS do bác sĩ ghi nhận");
  if (morphology)
    lines.push(`Mô tả hình thái do bác sĩ ghi nhận: ${morphology}`);
  else missingFields.push("Mô tả hình thái do bác sĩ ghi nhận");
  if (notes)
    lines.push(`Ghi chú lâm sàng do bác sĩ ghi nhận: ${notes}`);
  else missingFields.push("Ghi chú lâm sàng do bác sĩ ghi nhận");

  const danhSachPhepDo = anh?.measurements || {};
  const manual = anh?.review?.hitl_feedback?.manual_measurements || {};
  const hasManualCalipers = Object.keys(manual).some((key) => ["D1", "D2"].includes(key));
  const calibrated = danhSachPhepDo.calibrated === true ||
    (hasManualCalipers && Object.values(manual).some((value) => value?.calibrated === true));
  const diameterUnit = calibrated ? "mm" : "px";
  const areaUnit = calibrated ? "cm²" : "px²";
  const d1 = numberValue(hasManualCalipers
    ? (calibrated ? manual.D1?.diameter_mm : manual.D1?.diameter_px)
    : (calibrated ? danhSachPhepDo.max_diameter_mm : danhSachPhepDo.max_diameter_px));
  const d2 = numberValue(hasManualCalipers
    ? (calibrated ? manual.D2?.diameter_mm : manual.D2?.diameter_px)
    : (calibrated ? danhSachPhepDo.ortho_diameter_mm : danhSachPhepDo.ortho_diameter_px));
  const area = numberValue(
    calibrated ? danhSachPhepDo.total_area_cm2 : danhSachPhepDo.total_area_px,
  );

  if (d1 !== null && d2 !== null)
    lines.push(
      `Kích thước: ${formatNumber(d1)} × ${formatNumber(d2)} ${diameterUnit}`,
    );
  else
    missingFields.push(
      `Kích thước d₁ × d₂ (${diameterUnit})`,
    );
  if (area !== null)
    lines.push(`Diện tích: ${formatNumber(area)} ${areaUnit}`);
  else missingFields.push(`Diện tích (${areaUnit})`);
  if (typeof danhSachPhepDo.warning === "string" && danhSachPhepDo.warning.trim())
    lines.push(`Ghi chú đo lường: ${danhSachPhepDo.warning.trim()}`);

  if (calibrated) {
    const volume = numberValue(danhSachPhepDo.total_volume_cm3);
    if (volume !== null)
      lines.push(`Thể tích: ${formatNumber(volume)} cm³`);
    else missingFields.push("Thể tích (cm³)");
    const nguon = textValue(danhSachPhepDo.calibration_source);
    if (nguon) lines.push(`Hiệu chuẩn: ${nguon}`);
  } else {
    missingFields.push("Thể tích (cần hiệu chuẩn)");
  }

  if (missingFields.length)
    lines.push(`Nội dung cần bổ sung: ${missingFields.join("; ")}`);

  return {
    text: lines.join("\n"),
    missingFields,
    disclosure: calibrated
      ? disclosure
      : `${disclosure} Đơn vị hiển thị: px/px²; quy đổi sang đơn vị thực cần thông số hiệu chuẩn.`,
  };
}
