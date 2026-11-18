export function nhanBanGhiBenhNhan(banGhi) {
  const name = String(banGhi?.patient_name || "").trim();
  if (name) return `Hồ sơ tại cơ sở: ${name}`;
  const researchId = String(banGhi?.patient_id || "").trim();
  if (researchId) return `Mã nghiên cứu (giả danh): ${researchId}`;
  return banGhi?.patient_linked === true
    ? "Hồ sơ bệnh nhân đã liên kết; mã định danh chưa thể hiển thị"
    : "Không gắn hồ sơ bệnh nhân";
}

export function nhanMaNghienCuu(researchId) {
  return researchId
    ? `Mã nghiên cứu (giả danh): ${researchId}`
    : "Chưa cấp mã nghiên cứu";
}

export const researchIdentifierLabel = nhanMaNghienCuu;
