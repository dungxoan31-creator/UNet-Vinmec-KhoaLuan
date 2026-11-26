const LABELS = {
  chocolate_cyst: "Nang lạc nội mạc tử cung",
  serous_cystadenoma: "U nang tuyến thanh dịch",
  teratoma: "U quái",
  theca_cell_tumor: "U tế bào vỏ",
  simple_cyst: "Nang đơn giản",
  mucinous_cystadenoma: "U nang tuyến nhầy",
  high_grade_serous_cystadenocarcinoma: "Ung thư biểu mô tuyến thanh dịch độ cao",
};

export function classificationText(result, pcosResult = null) {
  const pcos = pcosResult || result?.pcos_classification;
  if (!result && !pcos) return "Chưa có gợi ý phân loại";

  // Both normal ovary identification and polycystic ovarian morphology (PCOM) evaluation
  // lack validated evidence on an independent patient cohort with physician-verified reference standard.
  // Diagnostic suggestions are withheld and the warning banner is strictly enforced.
  if (
    result?.suggested_label === "normal_ovary" ||
    result?.reason === "NORMAL_OVARY_OUTSIDE_CLINICAL_SCOPE" ||
    pcos?.suggested_label === "PCOS" ||
    pcos?.suggested_label === "Normal" ||
    pcos?.reason === "PCOM_OUTSIDE_CLINICAL_SCOPE"
  ) {
    if (!result || !result.suggested_label || result.suggested_label === "normal_ovary" || result.status === "ABSTAIN") {
      return "Chưa đủ cơ sở phân loại buồng trứng bình thường hoặc hình thái đa nang";
    }
  }

  if (result?.status && !['PREDICTED', 'ABSTAIN'].includes(result.status))
    return "Chưa có gợi ý phân loại";

  const labelVi = result?.suggested_label_vi || LABELS[result?.suggested_label] || (result?.suggested_label ? String(result.suggested_label) : 'Chưa xác định');
  if (result?.status === 'ABSTAIN' || !result?.suggested_label) {
    if (pcos) {
      return "Chưa đủ cơ sở phân loại buồng trứng bình thường hoặc hình thái đa nang";
    }
    return "Chưa đủ cơ sở để đưa ra gợi ý";
  }
  return labelVi;
}

// A deliberate reviewer action adds provenance without replacing their findings.
export function classificationNote(result, existing = "") {
  const nhan = LABELS[result?.suggested_label];
  if (result?.status !== 'PREDICTED' || !nhan) return null;
  const line = `${nhan}.`;
  if (existing.includes(line)) return existing;
  return existing.trim() ? `${existing}\n${line}` : line;
}
