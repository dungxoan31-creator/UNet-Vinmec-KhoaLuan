// Worker geometry uses a different method from the server's minAreaRect.
// Keep manual caliper calibration but never substitute worker proxy values.

export const hasTrustedCalibrationSource = source => ["MANUAL", "manual_caliper", "MANUAL_CALIPER", "DICOM"].includes(source);
export function unavailableMeasurements(danhSachPhepDo, imageSpacing) {
  const spacing = danhSachPhepDo?.pixel_spacing_mm ?? imageSpacing;
  const calibrated = Boolean(danhSachPhepDo?.calibrated) && Number.isFinite(spacing) && spacing > 0;
  return {
    max_diameter_px: null,
    ortho_diameter_px: null,
    total_area_px: null,
    max_diameter_mm: null,
    ortho_diameter_mm: null,
    total_area_cm2: null,
    calibrated,
    calibration_source: danhSachPhepDo?.calibration_source,
    pixel_spacing_mm: calibrated ? spacing : null,
  };
}

export function manualCaliperLength(caliper, physical, spacing) {
  const diemAnh = Math.hypot(
    caliper.points[1][0] - caliper.points[0][0],
    caliper.points[1][1] - caliper.points[0][1],
  );
  if (!physical) return diemAnh;
  return Number.isFinite(spacing) && spacing > 0 ? diemAnh * spacing : null;
}

export function applyCalibrationAck(anh, phanHoi) {
  if (!anh || phanHoi?.image_id !== anh.image_id ||
      !hasTrustedCalibrationSource(phanHoi.calibration_source) ||
      !Number.isFinite(phanHoi.pixel_spacing_mm) || phanHoi.pixel_spacing_mm <= 0) {
    throw new Error("Máy chủ chưa xác nhận hiệu chuẩn hợp lệ cho ảnh này.");
  }
  const dicomChosen = phanHoi.calibration_source === "DICOM";
  anh.pixel_spacing_mm = phanHoi.pixel_spacing_mm;
  anh.calibration_source = phanHoi.calibration_source;
  const conflict = phanHoi.calibration_conflict ?? null;
  if (conflict) anh.dicom_pixel_spacing_mm = conflict.dicom_pixel_spacing_mm;
  anh.calibration_conflict = dicomChosen ? null : conflict;
  if (anh.measurements) {
    anh.measurements.calibrated = true;
    anh.measurements.calibration_source = anh.calibration_source;
    anh.measurements.pixel_spacing_mm = phanHoi.pixel_spacing_mm;
  }
}

// Mirrors NGUONG_LECH_HIEU_CHUAN_PCT in backend/services/source_measurements.py.
export const CALIBRATION_CONFLICT_PCT = 5;

/** Both scales when a manual mm/pixel value differs from the image's DICOM scale by more than 5%, else null. */
export function calibrationConflict(anh, manualSpacing) {
  const dicom = Number(anh?.dicom_pixel_spacing_mm ?? (anh?.calibration_source === "DICOM" ? anh?.pixel_spacing_mm : NaN));
  if (!(dicom > 0) || !(manualSpacing > 0)) return null;
  const pct = Math.round((Math.abs(manualSpacing - dicom) / dicom) * 1000) / 10;
  return pct > CALIBRATION_CONFLICT_PCT ? { dicom, manual: manualSpacing, pct } : null;
}
