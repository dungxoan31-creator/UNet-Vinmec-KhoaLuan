import { encode } from "./coordinates.js";

function nonemptyClinicalValue(value, key) {
  if (typeof value !== "string") return null;
  const normalized = value.trim();
  if (!normalized) return null;
  if (key === "lesion_type" && ["chưa đánh giá", "unspecified"].includes(normalized.toLocaleLowerCase("vi")))
    return null;
  return normalized;
}

export function clinicianDiagnosisOverrides(anh) {
  const previous = anh?.review || {};
  const previousFeedback = previous.hitl_feedback || {};
  const currentValues = {
    lesion_type: anh?.morphology,
    orads: physicianOrads(anh),
    morphology_description: anh?.morphologyDesc,
  };
  const previousValues = {
    lesion_type: previous.lesion_type,
    orads: previous.orads || previous.orads_score || previousFeedback.orads || previousFeedback.orads_score,
    morphology_description: previous.morphology_description || previousFeedback.morphologyDesc || previousFeedback.morphology_description,
  };
  const overrides = {};
  for (const [key, currentValue] of Object.entries(currentValues)) {
    const current = nonemptyClinicalValue(currentValue, key);
    const baseline = nonemptyClinicalValue(previousValues[key], key);
    if (current !== baseline && (current !== null || baseline !== null))
      overrides[key] = current;
  }
  return overrides;
}

export function matchesSubmittedReview(anh, body) {
  return anh.image_id === body.image_id &&
    (anh.manualReview ? null : (anh.prediction?.prediction_id ?? null)) === body.prediction_id &&
    (anh.disposition || "INCLUDED") === (body.disposition || "INCLUDED") &&
    (anh.exclusionReason || null) === (body.exclusion_reason || null) &&
    JSON.stringify(encode(anh.mask)) === JSON.stringify(body.verified_mask_rle) &&
    JSON.stringify(anh.manualCalipers || []) === JSON.stringify(body.manual_calipers || []) &&
    JSON.stringify(anh.manualFollicles ?? null) === JSON.stringify(body.manual_follicles ?? null) &&
    (body.review_status === "DRAFT" || body.disposition === "EXCLUDED" ||
      Boolean(anh.confirmFollicles) === Boolean(body.confirm_follicles)) &&
    physicianOrads(anh) === (body.orads || "") &&
    (anh.morphology || "Chưa đánh giá") === (body.lesion_type || "Chưa đánh giá") &&
    (anh.morphologyDesc || "") === (body.morphology_description || "") &&
    (anh.notes || "") === (body.clinical_notes || "");
}

export function isCompleteReviewAck(result, studyId, expectedRevision, bodies) {
  return result?.status === "SUCCESS" && result.study_id === studyId &&
    result.review_revision === expectedRevision + 1 && Array.isArray(result.reviews) &&
    result.reviews.length === bodies.length &&
    new Set(result.reviews.map(banXemXet => banXemXet.review_id)).size === bodies.length &&
    new Set(result.reviews.map(banXemXet => banXemXet.image_id)).size === bodies.length &&
    bodies.every(body => result.reviews.some(banXemXet =>
      typeof banXemXet.review_id === "string" && banXemXet.review_id.length > 0 &&
      banXemXet.image_id === body.image_id && (banXemXet.prediction_id ?? null) === (body.prediction_id ?? null) &&
      (banXemXet.review_status || "COMPLETED") === (body.review_status || "COMPLETED") &&
      (banXemXet.disposition || "INCLUDED") === (body.disposition || "INCLUDED") &&
      (banXemXet.exclusion_reason || null) === (body.exclusion_reason || null) &&
      banXemXet.doctor_action === body.doctor_action));
}

export const AI_ORADS_UNCONFIRMED_WARNING =
  "O-RADS đang là gợi ý AI suy ra từ nhãn phân loại ảnh, chưa được bác sĩ xác nhận theo mô tả ACR O-RADS.";

function aiOradsPending(anh) {
  return Boolean(anh?.orads && anh._autoFilledOrads && !anh.oradsEdited);
}

// The physician's O-RADS: an auto-filled AI value counts only after the physician changes it or
// acknowledges it; until then it is never saved, compared or reported as the physician's choice.
export function physicianOrads(anh) {
  if (aiOradsPending(anh) && anh.consistencyAcknowledgement !== consistencyKey(anh)) return "";
  return anh?.orads || "";
}

export function reviewWarnings(anh) {
  const text = `${anh?.morphologyDesc || ""}\n${anh?.notes || ""}`;
  const notesCategories = [...text.matchAll(/O[\s-]*RADS\s*([0-5])\b/giu)].map(match => match[1]);
  const selected = anh?.orads?.match(/O[\s-]*RADS\s*([0-5])\b/iu)?.[1];
  const warnings = [];
  if (notesCategories.some(category => !selected || category !== selected))
    warnings.push("Ghi chú/mô tả có O-RADS khác hoặc chưa có lựa chọn tương ứng. Kiểm tra nhận định và bối cảnh trước khi lưu.");
  if (aiOradsPending(anh)) warnings.push(AI_ORADS_UNCONFIRMED_WARNING);
  if (/\[(?:cần|bác sĩ)[^\]]*\]/iu.test(text))
    warnings.push("Mẫu mô tả còn chỗ trống cần bác sĩ điền hoặc xóa trước khi lưu.");
  return warnings;
}

export function consistencyKey(anh) {
  return JSON.stringify([anh?.image_id, anh?.orads || "", anh?.morphologyDesc || "", anh?.notes || ""]);
}

export function hasUnresolvedReviewWarning(anh) {
  const warnings = reviewWarnings(anh);
  // Placeholders must be resolved, not acknowledged as complete observations.
  return warnings.length > 0 && (warnings.some(text => text.includes("chỗ trống")) ||
    anh.consistencyAcknowledgement !== consistencyKey(anh));
}
