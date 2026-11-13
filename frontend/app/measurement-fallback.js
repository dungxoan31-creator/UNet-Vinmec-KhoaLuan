// Worker geometry uses a different method from the server's minAreaRect.
// Keep manual caliper calibration but never substitute worker proxy values.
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
      !Number.isFinite(phanHoi.pixel_spacing_mm) || phanHoi.pixel_spacing_mm <= 0) {
    throw new Error("Máy chủ chưa xác nhận hiệu chuẩn hợp lệ cho ảnh này.");
  }
  anh.pixel_spacing_mm = phanHoi.pixel_spacing_mm;
  if (anh.measurements) {
    anh.measurements.calibrated = true;
    anh.measurements.calibration_source = "MANUAL";
    anh.measurements.pixel_spacing_mm = phanHoi.pixel_spacing_mm;
  }
}
