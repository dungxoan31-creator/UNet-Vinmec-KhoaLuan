const LABELS = {
  chocolate_cyst: "Nang lạc nội mạc tử cung",
  serous_cystadenoma: "U nang tuyến thanh dịch",
  teratoma: "U quái",
  theca_cell_tumor: "U tế bào vỏ",
  simple_cyst: "Nang đơn giản",
  mucinous_cystadenoma: "U nang tuyến nhầy",
  high_grade_serous_cystadenocarcinoma: "Ung thư biểu mô tuyến thanh dịch độ cao",
};

export function classificationText(result) {
  if (!result) return "Ảnh chưa có kết quả phân loại. Chạy phân tích AI để cập nhật.";
  if (result.status && !['PREDICTED', 'ABSTAIN'].includes(result.status))
    return "Mô hình phân loại hiện không khả dụng. Kết quả phân đoạn vẫn được giữ.";
  if (result.suggested_label === "normal_ovary" || result.reason === "NORMAL_OVARY_OUTSIDE_CLINICAL_SCOPE")
    return "Chưa đủ cơ sở phân loại. Mô hình chưa được xác thực để xác nhận buồng trứng bình thường hoặc đánh giá hình thái đa nang.";
  const ranked = Object.entries(result.probabilities || {})
    .filter(([key, value]) => LABELS[key] && Number.isFinite(value) && value >= 0 && value <= 1)
    .sort((a, b) => b[1] - a[1]);
  const labelVi = result.suggested_label_vi || LABELS[result.suggested_label] || (result.suggested_label ? String(result.suggested_label) : 'Chưa xác định');
  const categoryStr = result.pathology_category ? ` · ${result.pathology_category}` : '';
  const header = result.status === 'ABSTAIN'
    ? `Chưa đủ tin cậy để đề xuất nhãn${result.abstain_reason ? ` (${result.abstain_reason})` : ''}.`
    : `Nhãn ảnh được đề xuất: ${labelVi}${categoryStr}.`;
  if (!ranked.length && !result.suggested_label) return "Kết quả phân loại không hợp lệ; cần chạy lại.";
  const probStr = ranked.length ? `\nĐiểm các nhóm tổn thương cao nhất: ${ranked.slice(0, 3).map(([key, value]) => `${LABELS[key]}: ${(value * 100).toFixed(1)}%`).join('; ')}.` : '';
  return `${header}${probStr}\nĐiểm AI chưa hiệu chuẩn, không phải xác suất mắc bệnh. Bác sĩ cần đối chiếu ảnh và xác nhận kết quả.`;
}

// A deliberate reviewer action adds provenance without replacing their findings.
export function classificationNote(result, existing = "") {
  const nhan = LABELS[result?.suggested_label];
  if (result?.status !== 'PREDICTED' || !nhan) return null;
  const line = `Gợi ý AI (RUO, chưa xác nhận): ${nhan}.`;
  if (existing.includes(line)) return existing;
  return existing.trim() ? `${existing}\n${line}` : line;
}

// O-RADS stays physician-selected: the bulk AI apply never fills it, and never overwrites entered text.
export function autoAssessmentFill(suggestion, current) {
  const notes = (suggestion?.suggested_notes || "").replace(/\s*O-RADS \d\./g, "");
  const proposed = { iotaMorphology: suggestion?.suggested_iota, morphology: suggestion?.suggested_morphology_desc, notes };
  const fill = {}, kept = [];
  for (const [id, value] of Object.entries(proposed)) {
    if (!value) continue;
    if ((current[id] || "").trim()) kept.push(id);
    else fill[id] = value;
  }
  return { fill, kept, oradsReference: suggestion?.suggested_orads || null };
}
