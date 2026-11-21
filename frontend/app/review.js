import { state, hasRole, clearDraft, setBusy } from "./state.js";
import { request } from "./api.js";

import { encode } from "./coordinates.js";
import { $, esc, modal, toast } from "./ui.js";
import { tracker } from "./hitl-tracker.js";
import { matchesSubmittedReview, isCompleteReviewAck, hasUnresolvedReviewWarning, clinicianDiagnosisOverrides, draftSignoffConclusion } from "./review-content.js";
import { dinhDangBen } from "./laterality-hint.js";
const blocked = (reason, message) => {
  toast(message, true);
  return { status: "blocked", reason };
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
  const c = state.case,
    identity = state.user?.id,
    sessionVersion = state.sessionVersion,
    tenDangNhap = state.user?.username;
  if (
    !c ||
    !hasRole("DOCTOR") ||
    state.busy ||
    state.editing?.caseId !== c.study_id ||
    !state.editing.allowed ||
    ["LOCKED", "APPROVED", "SIGNED_PRELIM"].includes(c.report_status)
  )
    return { status: "blocked", reason: "not-editable" };
  if (!c.images.length || (!draft && (c.images.some(anh => !anh.seen) ||
      (c.ovary_side === "BOTH" && !["L", "R"].every(side => c.images.some(i => i.laterality === side))))))
    return blocked("unseen-image", "Xem toàn bộ ảnh và xác nhận bên khám trước khi lưu rà soát.");
  if (!draft && c.images.some(hasUnresolvedReviewWarning))
    return blocked("content-warning", "Kiểm tra cảnh báo mô tả/O-RADS và hoàn tất các chỗ trống trước khi lưu.");
  if (!draft && c.images.some(i => i.disposition === "EXCLUDED" && !i.exclusionReason?.trim()))
    return blocked("exclusion-reason", "Ghi lý do cho từng ảnh bị loại khỏi kết luận trước khi hoàn tất.");
  if (!navigator.onLine) {
    state.pendingReview = { caseId: c.study_id, userId: identity, draft };
    toast(
      "Chưa đồng bộ. Bản rà soát sẽ gửi lại khi có mạng trong phiên này.",
    );
    return { status: "offline", studyId: c.study_id };
  }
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
        doctor_id: tenDangNhap,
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
        orads: i.orads || null,
        orads_score: i.orads || null,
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
        doctor_id: tenDangNhap,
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
        toast(draft ? "Đã lưu bản nháp trên máy chủ." : savedReviewMessage(snapshots.map(({ image: anh }) => anh)));
      } else {
        // Retain unpersisted edits made after snapshot
        state.dirty = true;
        c.report_status = draft ? "PARTIALLY_REVIEWED" : "REVIEWED";
        notifyReviewDraftStateChanged();
        toast("Đã lưu bản rà soát trước đó. Có thay đổi mới chưa lưu.");
      }
    }

    // The committed review is the clinical write. Keep telemetry queued/retryable
    // without holding the viewer's save lock on a separate network request.
    if (!draft) void flushReviewAcknowledgements();
    return { status: "saved", studyId: c.study_id, revision: c.review_revision, clean: !state.dirty };
  } catch (e) {
    if (e?.status === 409 || !e?.status || e?.status === 0 || e?.name === "TypeError" || e?.name === "ApiError") {
      try {
        const fresh = await request("/api/cases/" + encodeURIComponent(c.study_id));
        const persistedImages = new Map(
          (Array.isArray(fresh?.images) ? fresh.images : []).map((img) => [img.image_id, img]),
        );
        if (
          fresh?.latest_review_request_id === requestId &&
          fresh.review_revision === expectedRevision + 1 &&
          snapshots.every(({ image: anh }) => persistedImages.get(anh.image_id)?.review?.doctor_id === tenDangNhap)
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
              toast(savedReviewMessage(snapshots.map(({ image: anh }) => anh)));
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
    toast(e.message, true);
    return { status: e?.status === 409 ? "conflict" : "failed", studyId: c.study_id, message: e.message };
  } finally {
    if (state.operation === operation) setBusy(false);
  }
}
export function openSignoff() {
  const c = state.case,
    identity = state.user?.id,
    sessionVersion = state.sessionVersion;
  const canSignCompleted = () => c?.exam_status === "COMPLETED" && hasRole("DOCTOR") &&
    (c.assignee_id === state.user?.id || hasRole("ADMIN"));
  if (state.busy || !canSignCompleted()) return;
  if (!state.capabilities?.case_workflow)
    return toast("Tính năng quy trình hai cấp (Ký sơ bộ / Chuyển duyệt) chưa được kích hoạt trên hệ thống.", true);
  if (
    !hasRole("DOCTOR") ||
    !c ||
    !c.images.length ||
    !c.images.every((anh) => anh.seen) ||
    (c.ovary_side === "BOTH" && !["L", "R"].every((side) => c.images.some((anh) => anh.laterality === side)))
  )
    return toast("Cần xem toàn bộ ảnh và xác nhận đủ bên của ca trước khi ký.", true);
  if (["SIGNED_PRELIM", "APPROVED", "LOCKED"].includes(c.report_status)) return;
  if (c.report_status !== "REVIEWED" || state.dirty)
    return toast("Lưu toàn bộ rà soát trước khi ký sơ bộ.", true);
  const expectedRevision = c.review_revision;
  if (!Number.isInteger(expectedRevision)) return toast("Tải lại ca để xác nhận phiên bản trước khi ký.", true);
  const sameSession = () =>
    state.user?.id === identity && state.sessionVersion === sessionVersion && state.case === c;
  const conclusionDraft = draftSignoffConclusion(c.images).slice(0, 2000);
  const d = modal(
    "Ký sơ bộ ca khám",
    `<p>Kiểm tra ghi chú của ${c.images.length} ảnh đã lưu trước khi chuyển duyệt.</p>
    <div class="grid-2">${c.images.map((image, index) => `<section class="panel"><div class="panel-body">
      <h3>Buồng trứng ${dinhDangBen(image.laterality)} · ảnh ${index + 1}</h3>
      <p>${image.manualReview || !image.prediction?.prediction_id ? "Mask vẽ tay" : "Rà soát phân đoạn AI"}</p>
      <p>${esc(image.notes || "Không có ghi chú")}</p>
    </div></section>`).join("")}</div>
    <label class="field">Kết luận chuyên môn<textarea name="conclusion" required maxlength="2000">${esc(conclusionDraft)}</textarea></label>
    ${conclusionDraft ? '<p class="small muted">Bản nháp tạo từ rà soát bác sĩ đã lưu (hình thái, O-RADS đã chọn). Kiểm tra và chỉnh sửa trước khi ký.</p>' : ""}
    <label class="field">Đề nghị theo dõi hoặc xử trí<textarea name="recommendations" maxlength="1000"></textarea></label>
    <p class="form-error" id="signError" role="alert"></p>
    <div class="actions"><button class="btn" value="cancel">Tiếp tục rà soát</button><button class="btn primary" type="submit">Ký sơ bộ và chuyển duyệt</button></div>`,
    async (e, dialog) => {
      const btn = e.submitter;
      btn.disabled = true;
      setBusy(true);
      try {
        if (!sameSession() || state.dirty || c.review_revision !== expectedRevision ||
            !canSignCompleted())
          throw Error("Phiên hoặc bản rà soát đã thay đổi. Kiểm tra lại ca trước khi ký.");
        const form = Object.fromEntries(new FormData(e.target));
        const conclusion = form.conclusion.trim();
        if (!conclusion) throw Error("Cần nhập kết luận chuyên môn trước khi ký.");
        const result = await request("/api/cases/" + encodeURIComponent(c.study_id) + "/sign-off", {
          method: "POST",
          body: {
            conclusion,
            recommendations: form.recommendations.trim() || null,
            final_status: "SIGNED_PRELIM",
            expected_revision: expectedRevision,
          },
        });
        if (!sameSession()) throw Error("Phiên hoặc ca đã thay đổi. Mở lại ca để kiểm tra kết quả.");
        if (result.status !== "SIGNED_PRELIM" || result.study_id !== c.study_id ||
            result.review_revision !== expectedRevision + 1)
          throw Error("Máy chủ chưa xác nhận ký sơ bộ.");
        c.report_status = result.status;
        c.review_revision = result.review_revision;
        dialog.close();
        toast("Đã ký sơ bộ và chuyển duyệt.");
        location.hash = "#case/" + encodeURIComponent(c.study_id);
      } catch (err) {
        $("#signError").textContent = err.message;
      } finally {
        btn.disabled = false;
        setBusy(false);
      }
    },
  );
  return d;
}

export const thongDiepDanhGiaDaLuu = savedReviewMessage;
export const luuDanhGiaNghienCuu = saveResearchReview;
export const moKyXacNhan = openSignoff;
