import { state, hasRole, clearDraft, saveDraft, setBusy } from "./state.js";
import { request, writeOutcomeUncertain } from "./api.js";

import { encode } from "./coordinates.js";
import { toast } from "./ui.js";
import { tracker } from "./hitl-tracker.js";
import { dinhDangBen } from "./laterality-hint.js";
import { matchesSubmittedReview, isCompleteReviewAck, hasUnresolvedReviewWarning, clinicianDiagnosisOverrides, physicianOrads } from "./review-content.js";
const blocked = (reason, message, extra = {}) => {
  toast(message, true);
  return { status: "blocked", reason, ...extra };
};
const notifyReviewDraftStateChanged = () => {
  if (typeof window !== "undefined")
    window.dispatchEvent(new CustomEvent("ova:review-draft-state-changed"));
};

export function savedReviewMessage(danhSachAnh) {
  const entries = Array.isArray(danhSachAnh) ? danhSachAnh : [];
  const sides = new Set(entries.map((anh) => anh?.laterality).filter((side) => side === "L" || side === "R"));
  const knownSide = sides.size === 1 ? [...sides][0] : null;
  const sideLabel = sides.size === 2
    ? "ở cả hai bên"
    : knownSide && entries.every((anh) => anh?.laterality === knownSide)
      ? (knownSide === "L" ? "bên trái" : "bên phải")
      : "";
  return `Đã lưu rà soát cho ${entries.length} ảnh${sideLabel ? ` ${sideLabel}` : ""}.`;
}

export async function saveResearchReview({ draft = false, completeExam = false } = {}) {
  function notifySaved(images, clean) {
    const message = draft ? "Đã lưu bản nháp trên máy chủ." : savedReviewMessage(images);
    toast(clean ? message : message + " Có thay đổi mới chưa lưu.");
  }
  const c = state.case,
    identity = state.user?.id,
    sessionVersion = state.sessionVersion,
    tenDangNhap = state.user?.username || state.user?.email || state.user?.id;
  if (
    !c ||
    !hasRole("DOCTOR") ||
    state.busy ||
    state.editing?.caseId !== c.study_id ||
    !state.editing.allowed ||
    ["LOCKED", "APPROVED", "SIGNED_PRELIM"].includes(c.report_status)
  )
    return { status: "blocked", reason: "not-editable" };
  const missingClinicalNote = !draft && c.images.find(image => !String(image.notes || "").trim());
  if (missingClinicalNote)
    return blocked("clinical-note-required", `Bổ sung mô tả và nhận định lâm sàng cho ảnh buồng trứng ${dinhDangBen(missingClinicalNote.laterality)} trước khi lưu.`);
  if (!c.images.length || (!draft && (c.images.some(anh => !anh.seen) ||
      (c.ovary_side === "BOTH" && !["L", "R"].every(side => c.images.some(i => i.laterality === side))))))
    return blocked("unseen-image", "Xem toàn bộ ảnh và xác nhận bên khám trước khi lưu rà soát.");
  const warnedImage = draft ? null : c.images.find(hasUnresolvedReviewWarning);
  if (warnedImage)
    return blocked("content-warning",
      `Ảnh buồng trứng ${dinhDangBen(warnedImage.laterality)}: xác nhận cảnh báo mô tả/O-RADS (hoặc chọn lại O-RADS) và hoàn tất các chỗ trống trước khi lưu.`,
      { imageId: warnedImage.image_id, laterality: warnedImage.laterality });
  if (!draft && c.images.some(i => i.disposition === "EXCLUDED" && !i.exclusionReason?.trim()))
    return blocked("exclusion-reason", "Ghi lý do cho từng ảnh bị loại khỏi kết luận trước khi hoàn tất.");
  const keepOfflineDraft = () => {
    const pending = state.pendingReview;
    if (draft && !(pending?.caseId === c.study_id && pending.userId === identity &&
        pending.revision === (c.review_revision ?? 0) && pending.draft === true))
      state.pendingReview = { caseId: c.study_id, userId: identity, revision: c.review_revision ?? 0, draft: true };
    saveDraft();
    toast(draft ? "Bản nháp chờ đồng bộ." : "Chưa hoàn tất ca. Hãy thử lại khi có kết nối.");
    return { status: "offline", studyId: c.study_id };
  };
  if (!navigator.onLine) return keepOfflineDraft();
  const pendingTelemetryAck = state.pendingReviewTelemetryAck;
  if (pendingTelemetryAck?.studyId === c.study_id && !state.dirty) {
    if (
      tracker.getStudyId?.() !== c.study_id ||
      tracker.getSessionId?.() !== pendingTelemetryAck.sessionId
    ) {
      return blocked("telemetry-session", "Rà soát đã lưu; phiên HITL cũ không còn hoạt động để đồng bộ nhật ký.");
    }
    const operation = Symbol("review-telemetry-retry");
    state.operation = operation;
    setBusy(true);
    try {
      await tracker.flush();
      if (state.pendingReviewTelemetryAck === pendingTelemetryAck)
        state.pendingReviewTelemetryAck = null;
      toast("Đã đồng bộ nhật ký HITL cho rà soát đã lưu.");
    } catch {
      toast("Rà soát đã lưu; nhật ký HITL chưa đồng bộ. Hãy thử lại sau.", true);
    } finally {
      if (state.operation === operation) setBusy(false);
    }
    return { status: "saved", studyId: c.study_id, revision: c.review_revision, clean: !state.dirty };
  }
  const expectedRevision = c.review_revision ?? 0;
  const snapshots = c.images.map((i) => {
    const tm = tracker.getTaskMetrics(i.image_id);
    const timeSpent =
      tm && tm.task_total_ms > 0 ? Math.round(tm.task_total_ms / 1000) : null;
    const clinicianOverrides = clinicianDiagnosisOverrides(i);
    return {
      image: i,
      body: {
        study_id: c.study_id,
        image_id: i.image_id,
        prediction_id: i.manualReview ? null : (i.prediction?.prediction_id ?? null),
        doctor_id: identity,
        doctor_action: i.manualReview || !i.prediction?.prediction_id ? "MODIFIED" : i.mask.every((v, n) => v === i.aiMask[n])
          ? "ACCEPTED_RAW"
          : i.mask.some(Boolean)
            ? "MODIFIED"
            : "REJECTED_ALL",
        verified_mask_rle: encode(i.mask),
        manual_calipers: i.manualCalipers || [],
        ...(Array.isArray(i.manualFollicles) ? {
          manual_follicles: i.manualFollicles,
          confirm_follicles: !draft && i.disposition !== "EXCLUDED" && i.confirmFollicles === true,
        } : {}),
        review_status: draft ? "DRAFT" : "COMPLETED",
        disposition: i.disposition || "INCLUDED",
        exclusion_reason: i.exclusionReason || null,
        clinical_notes: i.notes || "",
        lesion_type: i.morphology || "Chưa đánh giá",
        orads: physicianOrads(i) || null,
        orads_score: physicianOrads(i) || null,
        morphology_description: i.morphologyDesc || "",
        ...(Object.keys(clinicianOverrides).length
          ? { clinician_overrides: clinicianOverrides }
          : {}),
        time_spent_seconds: timeSpent,
      },
    };
  });
  const sameSession = () => state.user?.id === identity && state.sessionVersion === sessionVersion && state.case === c;
  const operation = Symbol("review");
  let requestId = null;
  let hitlSessionId = null;
  state.operation = operation;
  setBusy(true);
  const flushReviewAcknowledgements = async () => {
    const pendingAck = hitlSessionId
      ? { studyId: c.study_id, sessionId: hitlSessionId, requestId }
      : null;
    if (pendingAck) state.pendingReviewTelemetryAck = pendingAck;
    try {
      for (const { image: anh } of snapshots) {
        tracker.confirmAck(anh.image_id, requestId, { targetSessionId: hitlSessionId });
      }
      await tracker.flush();
      if (state.pendingReviewTelemetryAck === pendingAck)
        state.pendingReviewTelemetryAck = null;
    } catch (telemetryErr) {
      console.warn("Telemetry flush warning after successful review commit:", telemetryErr);
      toast("Đã lưu rà soát. Nhật ký HITL chưa đồng bộ; phiên tham khảo chưa hoàn tất.", true);
    }
  };
  try {
    const reviewBodies = snapshots.map((s) => s.body);

    // Fingerprint clinical content (excluding volatile elapsed time)
    const clinicalSnapshot = JSON.stringify({
      study_id: c.study_id,
      review_status: draft ? "DRAFT" : "COMPLETED",
      complete_exam: completeExam && !draft,
      expected_revision: expectedRevision,
      reviews: reviewBodies.map((b) => ({
        image_id: b.image_id,
        prediction_id: b.prediction_id,
        review_status: b.review_status,
        disposition: b.disposition,
        exclusion_reason: b.exclusion_reason,
        doctor_action: b.doctor_action,
        verified_mask_rle: b.verified_mask_rle,
        manual_calipers: b.manual_calipers || [],
        manual_follicles: b.manual_follicles,
        confirm_follicles: b.confirm_follicles,
        clinical_notes: b.clinical_notes,
        lesion_type: b.lesion_type,
        orads: b.orads,
        morphology_description: b.morphology_description,
        clinician_overrides: b.clinician_overrides || {},
      })),
    });

    requestId = state.currentReviewRequestId;
    let savedTimeSpent = state.lastReviewTimeSpent;
    if (!requestId || state.lastClinicalSnapshot !== clinicalSnapshot) {
      requestId = crypto.randomUUID();
      state.currentReviewRequestId = requestId;
      state.lastClinicalSnapshot = clinicalSnapshot;
      state.lastReviewTimeSpent = reviewBodies.map((b) => b.time_spent_seconds);
    } else if (savedTimeSpent) {
      // Re-use exact same time_spent_seconds for idempotent retry
      reviewBodies.forEach((b, idx) => {
        b.time_spent_seconds = savedTimeSpent[idx];
      });
    }

    if (!sameSession())
      throw Error("Phiên hoặc ca đã thay đổi. Bản nháp cũ được giữ.");

    for (const { image: anh } of snapshots) {
      tracker.track(anh.image_id, "CONFIRM_ATTEMPT");
    }
    // Telemetry is research logging and must never block a clinical save. Events stay queued
    // in the tracker; an unsynced session is not linked (the server would 404 the batch).
    let telemetrySynced = true;
    try {
      await tracker.flush();
    } catch (telemetryErr) {
      telemetrySynced = false;
      console.warn("HITL telemetry flush failed before review save:", telemetryErr);
    }

    hitlSessionId =
      telemetrySynced && !draft && tracker.getStudyId && tracker.getStudyId() === c.study_id
        ? tracker.getSessionId()
        : null;
    const watermarks = hitlSessionId ? tracker.getWatermarks() : [];

    const batchPayload = {
      study_id: c.study_id,
      review_status: draft ? "DRAFT" : "COMPLETED",
      ...(completeExam && !draft ? { complete_exam: true } : {}),
      expected_revision: expectedRevision,
      request_id: requestId,
      reviews: reviewBodies,
      ...(state.editing?.leaseToken
        ? { lease_token: state.editing.leaseToken }
        : {}),
      ...(state.editing?.pageInstanceId
        ? { page_instance_id: state.editing.pageInstanceId }
        : {}),
      ...(hitlSessionId
        ? { hitl_session_id: hitlSessionId, telemetry_tasks: watermarks }
        : {}),
    };

    if (draft && sameSession()) {
      state.pendingReview = { caseId: c.study_id, userId: identity, revision: expectedRevision,
        draft: true, requestId, submittedImages: reviewBodies };
      saveDraft();
    }
    const result = await request("/api/reviews/batch", {
          method: "POST",
          body: batchPayload,
        });

    if (!isCompleteReviewAck(result, c.study_id, expectedRevision, reviewBodies))
      throw Error("Máy chủ chưa xác nhận toàn bộ bản rà soát.");

    if (!sameSession())
      throw Error("Phiên đã thay đổi sau khi lưu. Mở lại ca để kiểm tra.");

    // Update revision and review record immediately upon successful batch commit
    c.review_revision = result.review_revision;
    if (result.exam_status) c.exam_status = result.exam_status;
    for (const { image: anh, body } of snapshots) {
      const rev = result.reviews.find((r) => r.image_id === anh.image_id);
      anh.review = {
        ...rev,
        doctor_id: rev.doctor_id || identity,
        verified_mask_rle: body.verified_mask_rle,
        clinical_notes: body.clinical_notes,
        lesion_type: body.lesion_type,
        orads: body.orads,
        orads_score: body.orads_score,
        morphology_description: body.morphology_description,
        clinician_overrides: body.clinician_overrides || {},
        follicle_review: rev.follicle_review,
      };
    }
    window.dispatchEvent(new CustomEvent("ova:review-saved", {
      detail: { studyId: c.study_id, imageIds: snapshots.map(({ image: anh }) => anh.image_id) },
    }));

    if (sameSession()) {
      // FE-01: Compare current clinical fields against submitted snapshot before clearing draft
      const hasPendingChangesAfterSnapshot = c.images.length !== snapshots.length ||
        snapshots.some(({ image: anh, body }) => !c.images.includes(anh) || !matchesSubmittedReview(anh, body));

      if (!hasPendingChangesAfterSnapshot) {
        clearDraft();
        state.dirty = false;
        state.pendingReview = null;
        state.currentReviewRequestId = null;
        state.lastReviewPayloadSnapshot = null;
        state.lastClinicalSnapshot = null;
        state.lastReviewTimeSpent = null;
        c.report_status = draft ? "PARTIALLY_REVIEWED" : "REVIEWED";
        notifyReviewDraftStateChanged();
      } else {
        // Retain unpersisted edits made after snapshot
        state.dirty = true;
        c.report_status = draft ? "PARTIALLY_REVIEWED" : "REVIEWED";
        notifyReviewDraftStateChanged();
      }
      notifySaved(snapshots.map(({ image }) => image), !hasPendingChangesAfterSnapshot);
    }

    // The committed review is the clinical write. Keep telemetry queued/retryable
    // without holding the viewer's save lock on a separate network request.
    if (!draft) void flushReviewAcknowledgements();
    return { status: "saved", studyId: c.study_id, revision: c.review_revision, clean: !state.dirty };
  } catch (e) {
    if (sameSession() && requestId && (e?.status === 409 || writeOutcomeUncertain(e))) {
      try {
        const fresh = await request("/api/cases/" + encodeURIComponent(c.study_id));
        const persistedImages = new Map(
          (Array.isArray(fresh?.images) ? fresh.images : []).map((img) => [img.image_id, img]),
        );
        if (
          sameSession() && fresh?.latest_review_request_id === requestId &&
          fresh.review_revision === expectedRevision + 1 &&
          snapshots.every(({ image: anh }) => {
            const doctor = persistedImages.get(anh.image_id)?.review?.doctor_id;
            return Boolean(doctor && (doctor === identity || doctor === tenDangNhap));
          })
        ) {
            c.review_revision = fresh.review_revision;
            if (fresh.exam_status) c.exam_status = fresh.exam_status;
            for (const { image: anh } of snapshots) {
              anh.review = persistedImages.get(anh.image_id).review;
            }
            window.dispatchEvent(new CustomEvent("ova:review-saved", {
              detail: { studyId: c.study_id, imageIds: snapshots.map(({ image: anh }) => anh.image_id) },
            }));
            if (sameSession()) {
              const clean = c.images.length === snapshots.length && snapshots.every(({ image: anh, body }) =>
                c.images.includes(anh) && matchesSubmittedReview(anh, body));
              if (clean) clearDraft();
              else state.dirty = true;
              state.pendingReview = null;
              state.currentReviewRequestId = null;
              state.lastReviewPayloadSnapshot = null;
              state.lastClinicalSnapshot = null;
              state.lastReviewTimeSpent = null;
              c.report_status = draft ? "PARTIALLY_REVIEWED" : "REVIEWED";
              notifyReviewDraftStateChanged();
              notifySaved(snapshots.map(({ image }) => image), clean);
              if (!draft) void flushReviewAcknowledgements();
              return { status: "saved", studyId: c.study_id, revision: c.review_revision, clean };
            }
        }
      } catch {
        // Fall back to standard error reporting
      }
    }
    for (const { image: anh } of snapshots || []) {
      tracker.recordSaveFailure(anh.image_id, {
        error_type: e.name,
        http_status: e.status,
      });
    }
    await tracker.flush().catch(() => {});
    if (draft && sameSession() && (!navigator.onLine || e?.status === 0 || e?.name === "TypeError"))
      return keepOfflineDraft();
    if (draft && sameSession() && e?.status >= 400 && e.status < 500 && e.status !== 408 &&
        state.pendingReview?.requestId === requestId) {
      state.pendingReview = null;
      saveDraft();
    }
    toast(e.message, true);
    return { status: e?.status === 409 ? "conflict" : "failed", studyId: c.study_id, message: e.message };
  } finally {
    if (state.operation === operation) setBusy(false);
  }
}

export const thongDiepDanhGiaDaLuu = savedReviewMessage;
export const luuDanhGiaNghienCuu = saveResearchReview;
