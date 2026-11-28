import { acquireLease } from "./leases.js";
import { classificationText } from "./image-classification.js";
import { aiMeasurementsMarkup, FOLLICLE_MAX_MM, isFollicleSized, resolvedScale, trustedCalibration } from "./viewer-ai-measurements.js";
import { logout } from "./auth.js";
import { state, hasRole, setBusy, saveDraft, saveMaskDraft, restoreMaskDrafts, keepServerVersion, draftKey } from "./state.js";
import { bindExamActions, caseActions, changeExamStatus, hasCaseWriteAccess, isReportFinal, moCaBenh, renderCaseDetail } from "./cases.js";
import { renderExamIntake } from "./intake.js?v=20261123-retired-workflows";
import { nhanBanGhiBenhNhan } from "./patient-labels.js";
import { protectedImage, request, taiLenTep, writeOutcomeUncertain } from "./api.js";

export function predictionRetryKey(attempts, image, revision) {
  let attempt = attempts.get(image);
  if (!attempt || attempt.revision !== revision) {
    attempt = { revision, key: crypto.randomUUID() };
    attempts.set(image, attempt);
  }
  return attempt.key;
}

export function recoveredCalibration(fresh, studyId, imageId, revision, spacing, source) {
  if (fresh?.study_id !== studyId || fresh.review_revision !== revision + 1) return null;
  const image = fresh.images?.find(item => item.image_id === imageId);
  if (image?.calibrated !== true || image.pixel_spacing_mm !== spacing || image.calibration_source !== source) return null;
  return { ...image, review_revision: fresh.review_revision, measurements: image.prediction?.measurements };
}
import { letterbox, screenToModel, moHinhThanhNguon, nguonThanhMoHinh, encode, decode } from "./coordinates.js";
import { donDepMatNa, components } from "./mask-tools.js";
import {
  $,
  $$,
  esc,
  button,
  icon,
  badge,
  loading,
  errorBox,
  toast,
  xacNhanHanhDong,
  modal,
  field,
  download,
} from "./ui.js";
import { saveResearchReview } from "./review.js";
import { tracker } from "./hitl-tracker.js";
import { imageSourceBitmap } from "./image-source.js";
import { applyCalibrationAck, calibrationConflict, manualCaliperLength as measuredCaliperLength, unavailableMeasurements, hasTrustedCalibrationSource } from "./measurement-fallback.js";
import { HangDoiPhepDoMoiNhat } from "./latest-measurement-queue.js";
import { bindResearchCandidate, researchCandidateMarkup } from "./research-candidate.js";
import { rangBuocBanXemXetVung } from "./region-review.js";
import { getReportShortcutHash, getOradsShortcutValue, isAutoZoomShortcut, isUndoShortcut } from "./viewer-shortcuts.js";
import { expandDraftPhrase } from "./draft-phrases.js";
import { reviewWarnings, consistencyKey } from "./review-content.js";
let active = null;
const ORADS1_OPTION_LABEL =
  "O-RADS 1 - Không có tổn thương hoặc nang sinh lý do bác sĩ xác định (tiền mãn kinh: nang noãn/nang đơn giản ≤ 30 mm; hoàng thể ≤ 30 mm)";
const ORADS0_OPTION_LABEL =
  "O-RADS 0 - Đánh giá chưa đầy đủ do yếu tố kỹ thuật (chưa phân tầng nguy cơ)";
// Echo/wall descriptors; "Thành mỏng, nhẵn" is the wall descriptor the simple-cyst O-RADS rule needs.
const ECHO_CHIPS = ["Dạng nang", "Dạng đặc", "Hỗn hợp", "Bóng cản âm", "Có vách", "Phản âm bên trong", "Thành mỏng, nhẵn", "Thành không đều"];
// Selected chips are stored as the saved morphology description ("; "-joined), an existing persisted field.
export function echoFeaturesOf(image) {
  return (image?.morphologyDesc || "").split(";").map((value) => value.trim()).filter(Boolean);
}

export function currentViewer() {
  return active;
}

export function savedFollicleBundlePath(image) {
  if (!image?.image_id) return null;
  const query = new URLSearchParams();
  if (image.review?.review_id) {
    query.set("kind", "reviewed");
    query.set("review_id", image.review.review_id);
  } else if (image.prediction?.prediction_id) {
    query.set("kind", "ai");
    query.set("prediction_id", image.prediction.prediction_id);
  } else return null;
  return `/api/images/${encodeURIComponent(image.image_id)}/follicles.zip?${query}`;
}
export function follicleCountDisplay(follicles, calibrated = false) {
  const failed = follicles?.analysis_status === "FAILED";
  const valid = (!follicles?.analysis_status || follicles.analysis_status === "SUCCEEDED") &&
    Number.isInteger(follicles?.count) && follicles.count >= 0;
  const available = valid && follicles.region_semantics === "CONFIRMED";
  const unavailable = failed ? "Phân tích nang thất bại" : valid
    ? "Tạm dừng số đếm tự động. Bác sĩ có thể rà soát ảnh và mask."
    : "Chưa có kết quả đếm nang đã xác nhận";
  const count = available ? String(follicles.count) : "—";
  const inRange = available && calibrated && Number.isInteger(follicles.count_in_range) &&
    follicles.count_in_range >= 0 && follicles.count_in_range <= follicles.count
    ? String(follicles.count_in_range) : "—";
  return {
    available, count, inRange,
    total: available ? `${count} nang · Bác sĩ đã xác nhận` : unavailable,
    range: inRange !== "—" ? `${inRange} nang · Bác sĩ đã xác nhận`
      : !available || calibrated ? "Chưa có kết quả đã xác nhận" : "Chưa hiệu chuẩn mm",
    empty: available ? (follicles.count === 0 ? "Số nang đã xác nhận: 0" : "Chưa có chi tiết từng nang") : unavailable,
  };
}
export function groundTruthSnapshotMatches(caseState, image, snapshot, dirty) {
  if (dirty || caseState !== snapshot.caseState || image !== snapshot.image ||
      !caseState?.images?.includes(image) || caseState.review_revision !== snapshot.revision ||
      image?.review?.review_id !== snapshot.reviewId || !image.mask || !image.review?.verified_mask_rle) return false;
  try {
    const mask = JSON.stringify(encode(image.mask));
    return mask === snapshot.mask &&
      mask === JSON.stringify(encode(decode(image.review.verified_mask_rle)));
  } catch {
    return false;
  }
}

export function setAiFollicles(image, measurements, box) {
  const items = measurements?.follicles?.items;
  if (!Array.isArray(items) || !items.length) return;
  const toSource = measurements.coordinate_space === "decoded-source-image"
    ? (x, y) => [x, y]
    : (x, y) => {
      const point = moHinhThanhNguon(x, y, box);
      return [point.x, point.y];
    };
  image.confirmFollicles = false;
  image.aiFollicleOutlines = new Map();
  image.manualFollicles = [];
  const isPoint = (point) => Array.isArray(point) && point.length === 2 && point.every(Number.isFinite);
  const scale = resolvedScale(measurements, image);
  const spacing = scale.spacing;
  const scaledMeasurements = scale.provisional && measurements?.calibration_source !== "auto_scalebar"
    ? { ...measurements, calibration_source: "auto_scalebar", detected_pixel_spacing_mm: spacing }
    : measurements;
  for (const [index, item] of items.entries()) {
    if (!item || item.low_solidity || !isFollicleSized(scaledMeasurements, item, index)) continue;
    const center = isPoint(item.inner_center) ? item.inner_center : item.center;
    if (!isPoint(center)) continue;
    const [cx, cy] = center;
    const diameter = Number.isFinite(item.diameter_px) && item.diameter_px > 0 ? item.diameter_px : 8;
    const radius = Math.max(2, diameter / 2);
    const mark = {
      points: [toSource(cx - radius, cy), toSource(cx + radius, cy)],
      coordinate_space: "decoded-source-image",
    };
    const [a, b] = mark.points;
    // Lesion-sized structures (> FOLLICLE_MAX_MM) belong to O-RADS assessment, not the follicle count.
    if (Number.isFinite(item.diameter_px) && spacing > 0 && Math.hypot(b[0] - a[0], b[1] - a[1]) * spacing > FOLLICLE_MAX_MM) continue;
    const outline = item.outline;
    if (Array.isArray(outline) && outline.length >= 3 && outline.every(isPoint)) {
      image.aiFollicleOutlines.set(JSON.stringify(mark.points), outline.map(([x, y]) => toSource(x, y)));
    }
    image.manualFollicles.push(mark);
  }
  image.aiFollicleMarks = JSON.stringify(image.manualFollicles);
}

// Working (not yet confirmed) follicle marks: AI estimate until the physician changes them.
// Diameters use the image's trusted calibration only; otherwise the 2–9 mm count stays unknown.
export function follicleMarksSummary(image, measurements) {
  const marks = image?.manualFollicles ?? [];
  const scale = resolvedScale(measurements, image);
  const spacing = (scale.trusted || scale.provisional) && Number.isFinite(scale.spacing) && scale.spacing > 0 ? scale.spacing : null;
  const diametersPx = marks.map(({ points: [a, b] }) => Math.hypot(b[0] - a[0], b[1] - a[1]));
  return {
    count: marks.length,
    spacing,
    provisionalScale: scale.provisional,
    diametersPx,
    inRange: spacing ? diametersPx.filter((px) => px * spacing >= 2 && px * spacing <= 9).length : null,
    source: image?.aiFollicleMarks != null && JSON.stringify(marks) === image.aiFollicleMarks ? "AI ước tính" : "Đang rà soát",
  };
}

function savedFollicleMarks(image) {
  const review = image?.review;
  const saved = review?.follicle_review ?? review?.hitl_feedback?.follicle_review;
  if (review?.review_status !== "COMPLETED" || review.disposition === "EXCLUDED" || image.disposition === "EXCLUDED" ||
      !saved?.confirmed || !image.confirmFollicles ||
      JSON.stringify(saved.marks) !== JSON.stringify(image.manualFollicles)) return null;
  return saved;
}
function trustedPhysicalMeasurements(measurements) {
  return measurements?.calibrated === true && hasTrustedCalibrationSource(measurements.calibration_source);
}

export function reviewedFollicleCountDisplay(image, measurements) {
  const saved = savedFollicleMarks(image);
  const spacing = saved?.pixel_spacing_mm;
  const calibrated = hasTrustedCalibrationSource(saved?.calibration_source) && Number.isFinite(spacing) && spacing > 0;
  if (!saved) return follicleCountDisplay({ ...measurements?.follicles, region_semantics: "UNCONFIRMED" });
  const count = saved.marks.length;
  const countInRange = calibrated ? saved.marks.filter(({points: [a, b]}) => {
    const mm = Math.hypot(b[0] - a[0], b[1] - a[1]) * spacing;
    return mm >= 2 && mm <= 9;
  }).length : null;
  return follicleCountDisplay({
    region_semantics: "CONFIRMED", count, count_in_range: countInRange,
  }, calibrated);
}

// Places the system description draft in the single notes field without touching physician text:
// it replaces its own previous draft verbatim, or starts a field that holds nothing but the system
// volume line. Returns the new notes, or null when the physician's text must be left alone.
export function mergeAutoDraft(current, previous, text, systemLine = null) {
  if (previous && current.includes(previous))
    return text ? current.replace(previous, text) : current.replace(previous, "").replace(/^\n+|\n+$/g, "");
  if (previous || !text) return null;
  const body = current.trim();
  if (!body) return text;
  return systemLine && body === systemLine.trim() ? `${text}\n${current}` : null;
}

export function applyAssessmentDraft(image, response) {
  const fields = {};
  const morphology = response.morphology?.value;
  if (morphology && !image.iotaEdited && (!image.morphology || image._autoFilledIota)) {
    image.morphology = morphology;
    image._autoFilledIota = true;
    fields.iotaMorphology = morphology;
  }
  const orads = response.orads?.value;
  if (orads && !image.oradsEdited && (!image.orads || image._autoFilledOrads)) {
    image.orads = orads;
    image._autoFilledOrads = true;
    fields.oradsScore = orads;
  }
  const echoFeatures = Array.isArray(response.echo_features)
    ? response.echo_features.map((item) => (typeof item === "string" ? item.trim() : "")).filter(Boolean)
    : [];
  if (echoFeatures.length && !image.morphologyEdited && (!image.morphologyDesc || image._autoFilledEcho)) {
    const joined = echoFeatures.join("; ");
    image.morphologyDesc = joined;
    image.autoMorphologyDesc = joined;
    image._autoFilledEcho = true;
    fields.morphology = joined;
  }
  image._autoAssessmentApplied = image.prediction?.prediction_id || true;
  image._autoAssessmentResult = response;
  return fields;
}

function acknowledgeSavedReviewRevision(lease, caseState, outcome) {
  if (
    !caseState ||
    outcome?.status !== "saved" ||
    outcome.studyId !== caseState.study_id ||
    !Number.isInteger(outcome.revision) ||
    outcome.revision < 0
  ) return false;
  const currentRevision = lease?.expectedRevision?.();
  if (Number.isInteger(currentRevision) && outcome.revision < currentRevision)
    return false;
  caseState.review_revision = outcome.revision;
  return lease?.acknowledgeRevision?.(outcome.revision) === true;
}
export async function saveReviewAndAcknowledge(lease, caseState, options) {
  const outcome = await saveResearchReview(options);
  acknowledgeSavedReviewRevision(lease, caseState, outcome);
  return outcome;
}
export async function renderViewer(root, id, { readonly = false } = {}) {
  root.innerHTML = loading();
  let caseLoaded = false;
  let disposed = false,
    cleanup = () => {};
  try {
    const c = await moCaBenh(id);
    caseLoaded = true;
    if (!root.isConnected) return;
    if (restoreMaskDrafts(c).length) {
      toast("Đã phục hồi bản nháp chưa lưu gần nhất");
    }
    if (state.unattributedMaskDraft) {
      toast("Phát hiện bản nháp mask cũ không ghi nhận người tạo; hệ thống không khôi phục để tránh dùng nhầm. Dữ liệu cũ vẫn được giữ trên thiết bị.", true);
    }
    if (!c.images.length) {
      if (!readonly && hasCaseWriteAccess(c) && !isReportFinal(c) &&
          (c.exam_status === "IN_PROGRESS" || (c.exam_status === "WAITING" && c.assignee_id === state.user?.id)))
        return renderExamIntake(root, c);
      return renderCaseDetail(root, c.study_id);
    }
    readonly = readonly || !hasCaseWriteAccess(c) || c.exam_status !== "IN_PROGRESS" || isReportFinal(c);
    readonly = readonly || state.draftConflict?.caseId === c.study_id;
    let lease = null;
    if (!readonly) {
      lease = await acquireLease(c.study_id, (message) => {
        readonly = true;
        if (state.editing?.caseId === c.study_id) state.editing.allowed = false;
        toast(message, true);
        window.dispatchEvent(new CustomEvent("ova:lease-lost"));
      });
      readonly = !lease.editable;
    }
    if (!root.isConnected) {
      lease?.release();
      return;
    }
    state.editing = {
      caseId: c.study_id,
      allowed: !readonly,
      leaseToken: lease?.leaseToken?.() ?? null,
      pageInstanceId: lease?.pageInstanceId ?? null,
    };
    if (lease?.editable) {
      const telemetryLeaseHeaders = {
        "X-Case-Lease-Token": lease.leaseToken(),
        "X-Case-Page-Instance-Id": lease.pageInstanceId,
      };
      tracker
        .flushPendingEvents(c.study_id, telemetryLeaseHeaders, state.user?.id)
        .then(({ replayedEventCount, skippedSessionCount }) => {
          if (state.pendingReviewTelemetryAck?.studyId === c.study_id)
            state.pendingReviewTelemetryAck = null;
          if (replayedEventCount > 0)
            toast("Đã khôi phục và đồng bộ nhật ký HITL của phiên trước.");
          if (skippedSessionCount > 0)
            console.warn("Pending HITL events belong to another signed-in user.");
        })
        .catch((error) => {
          if (error?.name === "AbortError") return;
          console.warn("Pending HITL telemetry replay failed:", error);
          toast("Nhật ký HITL của phiên trước chưa đồng bộ; thử lại khi mở lại ca.", true);
        });
    }
    const toolButtonMarkup = (tools) =>
      tools
        .map(
          ([action, glyph, nhan]) =>
            '<button type="button" class="icon-btn" data-tool="' +
            action +
            '" title="' +
            esc(nhan) +
            '" aria-label="' +
            esc(nhan) +
            '">' +
            icon(glyph) +
            "</button>",
        )
        .join("");
    const primaryTools = [
      ["brush", "brush", "Cọ vẽ (B)"],
      ["erase", "erase", "Tẩy (E)"],
      ["auto-zoom", "zoom", "Auto-Zoom tổn thương (A)"],
      ["caliper-d1", "ruler", "Caliper D1 (C)"],
      ["caliper-d2", "ruler2", "Caliper D2"],
      ["pan", "hand", "Di chuyển (H)"],
      ["fit", "fit", "Vừa khung (0)"],
    ];
    const historyTools = [
      ["undo", "undo", "Hoàn tác"],
      ["redo", "redo", "Làm lại"],
      ["reset", "history", "Khôi phục mask ban đầu (R)"],
    ];
    const advancedTools = [
      ["polygon", "polygon", "Đa giác (L · G hoàn tất)"],
      ["fill", "plus", "Lấp lỗ"],
      ["smooth", "settings", "Làm trơn (S)"],
      ["small", "grid", "Xóa mảnh nhỏ"],
      ["clear", "close", "Xóa toàn bộ mask"],
      ["fullscreen", "expand", "Toàn màn hình (F)"],
    ];
    root.innerHTML = `<div id="caseReadOnlyNotice" class="banner info small" role="status" ${readonly ? "" : "hidden"}>Hồ sơ chỉ xem · Không thể chỉnh sửa dữ liệu lâm sàng</div><div class="viewer-head">
      <div class="viewer-id">
        <a class="icon-btn" href="#cases" aria-label="Về danh sách">${ icon("list")}</a>
        <div class="viewer-case-meta">
          <strong class="case-code">${ esc(c.visit_no || "Chưa cấp")}</strong>
          <span class="muted small case-pid">${esc(nhanBanGhiBenhNhan(c))}</span>
        </div>
        ${ badge(c.exam_status)}
      </div>
      <div class="side-switch" role="group" aria-label="Buồng trứng đang xem">
        ${ button("Trái (T)", "side-L", "small primary")}
        ${ button("Phải (P)", "side-R", "small")}
        <label class="visually-hidden" for="viewerImageSelect">Ảnh hoặc mặt cắt đang xem</label>
        <span class="viewer-image-select-wrap" data-multiple="${c.images.filter((i) => i.laterality === (state.side || "L")).length > 1}">
          <span id="viewerImageSelectCurrent" class="viewer-image-select-current" aria-hidden="true"></span>
          <select id="viewerImageSelect" aria-label="Ảnh hoặc mặt cắt đang xem"></select>
        </span>
        ${button("Tải ảnh khác", "add-viewer-image", "small quiet", "upload")}
        <span id="imageStatusBadge" class="badge small" style="margin-left:6px; font-size:11px; vertical-align:middle; display:none;"></span>
      </div>
      <div class="viewer-head-actions actions">
        <span id="viewerCaseActions">${caseActions(c, { inViewer: true })}</span>
        ${ button("Lưu rồi in", "quick-print", "small quiet viewer-quick-print-action", "print")}
        ${ button("Xem phiếu", "report", "small quiet viewer-report-action")}
        ${ button("?", "shortcuts-help", "small quiet viewer-help-action")}
        <div class="viewer-save-action">
          ${ button("Lưu bản nháp", "save-draft", "quiet")}
          ${ button("Hoàn tất ca khám", "save-review", "primary")}
          <kbd>Ctrl+S</kbd>
        </div>
        <details class="viewer-more-actions">
          <summary class="icon-btn" aria-label="Thao tác khác" title="Thao tác khác">${ icon("menu")}</summary>
          <div class="viewer-more-menu">
            ${ button("Tải gói mask đã lưu", "download-follicle-masks", "small")}
          </div>
        </details>
        ${ button("Lâm sàng", "panel-toggle", "small viewer-panel-toggle", "users")}
      </div>
    </div>
    <div class="viewer-grid">
      <section class="viewer-center">
        <div class="viewport-wrap">
          <div class="canvas-pane" id="pane">
            <p id="viewerImageSummary" class="visually-hidden" role="status" aria-live="polite"></p>
            <div id="brushCursorV2" class="brush-cursor" hidden></div>
            <canvas id="viewport" tabindex="0" aria-describedby="viewerImageSummary" aria-label="Khung ảnh phân đoạn, phím B vẽ, E tẩy, H di chuyển"></canvas>
          </div>
          <div class="canvas-pane" id="secondPane" hidden>
            <canvas id="secondViewport" aria-describedby="viewerImageSummary" aria-label="Ảnh gốc đối chiếu"></canvas>
            <span class="canvas-label">Đối chiếu ảnh gốc</span>
          </div>
          <aside class="toolrail" aria-label="Công cụ chỉnh mask">
            <div class="tool-group" role="group" aria-label="Công cụ chính">${ toolButtonMarkup(primaryTools)}</div>
            <div class="tool-group" role="group" aria-label="Lịch sử chỉnh sửa">${ toolButtonMarkup(historyTools)}</div>
            <details class="tool-more">
              <summary class="icon-btn" aria-label="Công cụ nâng cao" title="Công cụ nâng cao">${ icon("settings")}</summary>
              <div class="tool-more-menu">${ toolButtonMarkup(advancedTools)}</div>
            </details>
          </aside>
          <div class="viewer-hud" aria-label="Thông tin ảnh">
            <span class="canvas-label" id="sideLabel">Buồng trứng trái · giữ Space xem ảnh gốc</span>
          </div>
        </div>
        <div class="viewer-controls">
          <div class="layer-controls" role="group" aria-label="Chế độ xem ảnh">
            ${ ["Ảnh gốc", "Vùng phân đoạn", "Ảnh và phân đoạn"].map((nhan, index) => button(nhan, "layer-" + index, "small")).join("")}
            <button type="button" class="btn small" data-action="overlay-visibility" aria-label="Hiện hoặc ẩn đường viền phân đoạn" aria-pressed="false" title="Hiện hoặc ẩn đường viền phân đoạn">Đường viền</button>
            <button type="button" class="btn small primary" data-action="follicle-visibility" id="btnToggleFollicles" aria-pressed="true" title="Hiện hoặc ẩn dấu nang do bác sĩ đo" hidden>Dấu nang</button>
            <button type="button" class="btn small" data-action="calibrate" aria-pressed="false" title="Hiệu chuẩn thước đo cho ảnh hiện tại" disabled>Hiệu chuẩn</button>
            <button type="button" class="btn small" data-action="rerun-ai-model" id="btnRerunAI" title="Phân tích lại ảnh hiện tại">Phân tích lại</button>
            <span class="small" id="viewerAiStatus" role="status"></span>
          </div>
          <details class="viewer-mask-actions">
            <summary class="btn small">Thao tác mask</summary>
            <div class="view-more-menu">
              ${ button("Không có vùng tổn thương", "no-lesion", "small")}
              ${ button("Xóa phân đoạn và vẽ lại", "manual", "small")}
            </div>
          </details>
          <details class="view-more">
            <summary class="btn small">Đối chiếu</summary>
            <div class="view-more-menu">
              ${ button("Đường viền", "contour", "small")}
              ${ button("Đối chiếu gốc", "compare", "small")}
              ${ button("Hai bên", "bilateral", "small")}
              ${ button("Mask ban đầu", "ai-compare", "small")}
            </div>
          </details>
          <details class="viewer-adjustments" id="viewerAdjustments">
            <summary class="btn small">Điều chỉnh</summary>
            <div class="viewer-adjustments-popover" id="viewerAdjustmentsPopover">
              <label class="range-row">Cọ <input type="range" id="brushSize" min="2" max="64" value="16" aria-label="Cỡ cọ"><output id="brushOutput">16</output></label>
              <label class="range-row">Độ mờ<input id="opacity" type="range" min="0" max="100" value="35" aria-label="Độ mờ lớp phủ"></label>
              <label class="range-row">Sáng<input type="range" id="brightness" min="50" max="180" value="100"></label>
              <label class="range-row">Tương phản<input type="range" id="contrast" min="50" max="180" value="100"></label>
              <label class="range-row toggle-row" style="display:flex;align-items:center;gap:6px;cursor:pointer;">
                <input type="checkbox" id="caliperDenoiseToggle">
                <span>Lọc đốm để đối chiếu (chỉ hiển thị)</span>
              </label>
              ${ button("Mặc định", "image-reset", "small")}
              <span class="muted small" id="draftStatus">Bản nháp trên thiết bị</span>
            </div>
          </details>
        </div>
      </section>
      <aside class="viewer-panel" aria-label="Thông tin lâm sàng">
        <header class="clinical-panel-head">
          <h3>Thông tin lâm sàng</h3>
          <span id="assessmentSaveStatus" class="small" role="status" aria-label="Trạng thái đánh giá" aria-live="polite">Chưa lưu</span>
        </header>
        <section class="viewer-tabpanel" id="clinicalPanel" aria-label="Thông tin lâm sàng">
          <div class="clinical-panel-notices">
            <div id="leaseLostNotice" class="banner warning small lease-lost-notice" ${lease && !lease.editable ? "" : "hidden"} role="alert" aria-live="assertive">
              <span>${lease && !lease.editable ? esc(lease.label) : "Mất kết nối hoặc quyền chỉnh sửa đã hết hạn."} Bản nháp vẫn giữ trên thiết bị.</span>
              ${button("Tải lại ca và thử tiếp", "lease-reload", "small")}
            </div>
            ${ (!lease || lease.editable) && c.report_status === "LOCKED" ? '<div class="banner info small" role="status">Ca khám đã được khóa hồ sơ lâm sàng. Dữ liệu và hình ảnh ở chế độ chỉ đọc.</div>' : ""}
            ${ c.reason ? '<div class="banner warning small">Yêu cầu sửa: ' + esc(c.reason) + "</div>" : ""}
            ${ state.draftConflict ? `
            <div class="banner warning small conflict-banner" role="alert">
              <div class="conflict-body">
                <strong>⚠️ Xung đột bản nháp cục bộ</strong>
                <p class="conflict-desc">Bản nháp trên thiết bị này khác với bản trên máy chủ. Đang hiển thị bản máy chủ; chỉnh sửa tạm khóa để bảo vệ dữ liệu.</p>
              </div>
              <div class="conflict-actions">
                <button type="button" class="btn small primary" data-action="keep-server">Dùng bản máy chủ</button>
                <button type="button" class="btn small" data-action="download-conflict">Tải bản nháp</button>
              </div>
            </div>` : ""}
          </div>
          <div id="viewerWarnings"></div>
          <section id="assessmentSummary" class="clinical-card clinical-ai-card" aria-labelledby="aiMeasurementsHeading">
            <div class="clinical-card-heading">
              <h4 id="aiMeasurementsHeading">Kết quả trên ảnh</h4>
              <span id="calibrationBadge" class="badge small" hidden></span>
            </div>
            <p class="muted small">AI đề xuất phân đoạn và số đo để bác sĩ rà soát. Kết quả phục vụ nghiên cứu.</p>
            <dl id="assessmentSummaryList" class="small ai-measurement-primary"></dl>
            <div class="clinical-ai-classification">
              <span class="muted small">Phân loại của mô hình AI</span>
              <p id="imageClassification" role="status"></p>
            </div>
            <div id="pcomSectionRule" class="small" hidden>
              <p id="pcomSectionStatus" role="status"></p>
              <label hidden>
                <input type="checkbox" id="pcomSectionEligible" aria-describedby="pcomSectionConditions">
                Xác nhận đủ điều kiện dùng ngưỡng PCOM theo mặt cắt
                <span id="pcomSectionConditions" class="muted">Người trưởng thành, mặt cắt đủ rõ để đếm nang và không thể đếm toàn bộ buồng trứng do hạn chế thiết bị, chất lượng ảnh hoặc đường siêu âm qua bụng.</span>
              </label>
            </div>
            <p id="oradsAiReference" class="muted small" hidden></p>
            <div id="aiMeasurements"></div>
          </section>
          <section class="clinical-card" aria-labelledby="doctorAssessmentHeading">
            <h4 id="doctorAssessmentHeading">Chẩn đoán</h4>
            <label class="field"><span>Hình thái tổn thương</span>
              <select id="iotaMorphology" aria-describedby="iotaSelectedDetail">
                <option value="">-- Chọn hình thái --</option>
                <option value="Nang đơn thùy dịch trong" label="Nang đơn thùy, dịch trong">Nang đơn thùy, dịch trong (Unilocular anechoic)</option>
                <option value="Nang đơn thùy" label="Nang đơn thùy">Nang đơn thùy (dịch chưa xác định là trong)</option>
                <option value="Nang nhiều thùy" label="Nang nhiều thùy">Nang nhiều thùy (Multilocular)</option>
                <option value="Nang đơn thùy có phần đặc" label="Nang đơn thùy có phần đặc">Nang đơn thùy có phần đặc (Unilocular-solid)</option>
                <option value="Nang nhiều thùy có phần đặc" label="Nang nhiều thùy có phần đặc">Nang nhiều thùy có phần đặc (Multilocular-solid)</option>
                <option value="Khối u đặc" label="Khối đặc">Khối đặc (Solid tumor)</option>
              </select>
            </label>
            <p id="iotaSelectedDetail" class="clinical-option-detail muted small" hidden></p>
            <label class="field"><span>ACR O-RADS</span>
              <select id="oradsScore" aria-describedby="oradsHelp oradsSelectedDetail">
                <option value="">-- Chọn phân tầng --</option>
                <option value="O-RADS 1">O-RADS 1 · Bình thường</option>
                <option value="O-RADS 2" label="O-RADS 2 · &lt;1%">O-RADS 2 · Gần như chắc chắn lành tính (&lt;1%)</option>
                <option value="O-RADS 3" label="O-RADS 3 · 1–&lt;10%">O-RADS 3 · Nguy cơ thấp (1–&lt;10%)</option>
                <option value="O-RADS 4" label="O-RADS 4 · 10–&lt;50%">O-RADS 4 · Nguy cơ trung bình (10–&lt;50%)</option>
                <option value="O-RADS 5" label="O-RADS 5 · ≥50%">O-RADS 5 · Nguy cơ cao (≥50%)</option>
              </select>
            </label>
            <p id="oradsSelectedDetail" class="clinical-option-detail muted small" hidden></p>
            <p id="oradsHelp" class="visually-hidden">Tự tính khi đủ mô tả hình thái (ACR O-RADS US v2022); bác sĩ có thể chọn lại. Để trống khi chưa đủ thông tin.</p>
            <details id="follicleReference">
              <summary>Điều kiện áp dụng O-RADS với nang đơn giản</summary>
              <p class="muted small">Bác sĩ xác nhận nang một thùy, dịch trống âm, thành trong nhẵn và tình trạng mãn kinh trước khi phân tầng.</p>
              <ul class="small">
                <li>≤30 mm: trước mãn kinh, O-RADS 1 nếu xác định là nang noãn sinh lý. Sau mãn kinh, O-RADS 2.</li>
                <li>&gt;30 mm đến dưới 100 mm: O-RADS 2.</li>
                <li>≥100 mm: O-RADS 3.</li>
              </ul>
              <p class="muted small">Để trống khi chưa đủ thông tin. <a href="https://www.acr.org/Clinical-Resources/Clinical-Tools-and-Reference/Reporting-and-Data-Systems/O-RADS/Ultrasound" target="_blank" rel="noopener noreferrer">Tài liệu ACR O-RADS US v2022</a></p>
            </details>
            <div class="field">
              <span class="assessment-field-label">Đặc điểm âm vang / kèm theo</span>
              <div class="chips clinical-morphology-chips" role="group" aria-label="Đặc điểm âm vang">${ ECHO_CHIPS.map((nhan) => '<button type="button" class="chip" aria-pressed="false" data-chip="' + esc(nhan) + '">' + esc(nhan) + "</button>").join("")}<span id="customChipsWrap"></span><button type="button" class="chip chip-add" data-action="add-chip" title="Thêm đặc điểm mới">+ Thêm</button></div>
            </div>
            <label class="field"><span>Mô tả và nhận định lâm sàng <span class="required-mark" aria-hidden="true">*</span></span>
              <textarea id="notes" rows="3" required aria-required="true" aria-describedby="clinicalDraftNotice" placeholder="Âm vang, tính chất vách, dịch ổ bụng, nhận định..."></textarea>
              <span id="clinicalDraftNotice" class="muted small" role="status" hidden></span>
              <span class="muted small">Bắt buộc</span>
            </label>
            <label class="field" id="morphologyField" hidden>Mô tả hình thái đã lưu trước đây
              <textarea id="morphology" rows="2" maxlength="100"></textarea>
            </label>
            <div id="reviewContentWarning" class="banner warning small" hidden>
              <p id="reviewContentWarningText" role="alert"></p>
              <label id="reviewContentAckLabel"><input type="checkbox" id="reviewContentAck"> Tôi đã kiểm tra nhận định và bối cảnh của ghi chú/O-RADS.</label>
            </div>
            <p id="saveReviewHint" class="muted small" aria-live="polite"></p>
            <p id="regionCaliperStatus" class="muted small" role="status" aria-live="polite"></p>
            <button id="regionCaliperRetry" class="btn small" type="button" hidden>Thử lưu lại caliper chưa xác nhận</button>
          </section>
          <details id="additionalTools" class="clinical-card">
            <summary>Công cụ bổ sung</summary>
            <div class="additional-tools-layout">
              <div class="additional-tools-nav" role="tablist" aria-label="Công cụ bổ sung">
                <button type="button" id="additionalTabFeatures" class="additional-tool-tab" role="tab" aria-selected="true" aria-controls="additionalPanelFeatures" tabindex="0">Đối chiếu vùng</button>
                <button type="button" id="additionalTabFollicles" class="additional-tool-tab" role="tab" aria-selected="false" aria-controls="additionalPanelFollicles" tabindex="-1">Đếm nang noãn</button>
                <button type="button" id="additionalTabVolume" class="additional-tool-tab" role="tab" aria-selected="false" aria-controls="additionalPanelVolume" tabindex="-1">Thể tích buồng trứng</button>
                <button type="button" id="additionalTabImage" class="additional-tool-tab" role="tab" aria-selected="false" aria-controls="additionalPanelImage" tabindex="-1">Tùy chọn ảnh</button>
              </div>
              <div class="additional-tools-content">
                <section id="additionalPanelFeatures" class="additional-tool-panel" role="tabpanel" aria-labelledby="additionalTabFeatures">
                  <div id="regionReviewMount"></div>
                </section>
                <section id="additionalPanelFollicles" class="additional-tool-panel" role="tabpanel" aria-labelledby="additionalTabFollicles" hidden>
                  <section id="folliclePanel" aria-label="Đếm nang noãn">
            <div class="follicle-panel-content" style="padding:6px 0;font-size:12px;">
              <button type="button" class="btn small" id="addFollicleMark">Đánh dấu nang</button>
              <button type="button" class="btn small" id="undoFollicleMark" disabled>Hoàn tác dấu nang</button>
              <label><input type="checkbox" id="confirmFollicleMarks"> Xác nhận danh sách nang trên lát cắt này</label>
              <p class="muted" id="follicleEditStatus" role="status"></p>
              <div class="follicle-count-summary">
                <div><span>Số nang trên lát cắt</span><strong id="folliclePanelTotal">—</strong></div>
                <div><span>Nang 2–9 mm</span><strong id="folliclePanelRange">—</strong></div>
              </div>
              <button type="button" class="btn small" id="follicleCalibrate" hidden>Hiệu chuẩn mm để đếm nang 2–9 mm</button>
              <div id="follicleListWrap" style="max-height:130px;overflow-y:auto;border:1px solid rgba(255,255,255,0.1);border-radius:4px;padding:4px;margin-top:6px;background:rgba(0,0,0,0.15);">
                <table style="width:100%;font-size:11px;border-collapse:collapse;text-align:left;">
                  <thead>
                    <tr style="color:#888;border-bottom:1px solid rgba(255,255,255,0.1);">
                      <th style="padding:2px 4px;">#</th>
                      <th style="padding:2px 4px;">Đường kính</th>
                      <th style="padding:2px 4px;">2–9 mm</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody id="follicleTableBody">
                  <tr><td colspan="4" style="text-align:center;padding:4px;">—</td></tr>
                  </tbody>
                </table>
              </div>
              <p class="muted small" style="margin-top:6px;font-size:11px;line-height:1.35;">
                Một nang có thể xuất hiện trên nhiều lát cắt. Số nang đã xác nhận chỉ áp dụng cho ảnh này.
              </p>
            </div>
                  </section>
                </section>
                <section id="additionalPanelVolume" class="additional-tool-panel" role="tabpanel" aria-labelledby="additionalTabVolume" hidden>
                  <section id="ovaryVolumePanel" aria-label="Thể tích buồng trứng">
                    <p id="ovaryVolumeResult" class="small" role="status" aria-live="polite"></p>
                    <p id="ovaryVolumeHint" class="muted small"></p>
                    <label class="field">Ảnh ghép đôi<select id="ovaryVolumeD3"></select></label>
                    <p class="muted small" title="D1, D2: mặt cắt dọc; D3: D1 của mặt cắt ngang cùng bên, cùng lượt khám">V = π/6 × D1 × D2 × D3 (mm) ÷ 1.000</p>
                  </section>
                </section>
                <section id="additionalPanelImage" class="additional-tool-panel" role="tabpanel" aria-labelledby="additionalTabImage" hidden>
                  <label class="check-row"><input id="manualReviewMode" type="checkbox"> Rà soát thủ công (không dùng kết quả AI trong bản rà soát)</label>
                  <label class="check-row"><input id="excludeReviewImage" type="checkbox"> Loại ảnh khỏi kết luận</label>
                  <label class="field" id="reviewExclusionReasonField" hidden><span>Lý do loại ảnh <span class="required-mark" aria-hidden="true">*</span></span><textarea id="reviewExclusionReason" rows="2" maxlength="1000"></textarea></label>
                  <details>
                    <summary>Lịch sử chỉnh sửa trong phiên</summary>
                    <ol id="historyList" class="small"></ol>
                  </details>
                </section>
              </div>
            </div>
          </details>
          <div id="viewerInternalData" hidden aria-hidden="true" inert>
            <div id="researchCandidateMount"></div>
          </div>
        </section>
      </aside>
    </div>`;
    const additionalTabs = [
      ["additionalTabFeatures", "additionalPanelFeatures"],
      ["additionalTabFollicles", "additionalPanelFollicles"],
      ["additionalTabVolume", "additionalPanelVolume"],
      ["additionalTabImage", "additionalPanelImage"],
    ].map(([tabId, panelId]) => ({ tab: $("#" + tabId), panel: $("#" + panelId) }));
    const selectAdditionalTool = (index, focus = false) => {
      additionalTabs.forEach(({ tab, panel }, current) => {
        const selected = current === index;
        tab.setAttribute("aria-selected", String(selected));
        tab.tabIndex = selected ? 0 : -1;
        panel.hidden = !selected;
      });
      if (focus) additionalTabs[index].tab.focus();
    };
    additionalTabs.forEach(({ tab }, index) => {
      tab.addEventListener("click", () => selectAdditionalTool(index));
      tab.addEventListener("keydown", (event) => {
        const next = event.key === "ArrowDown" || event.key === "ArrowRight" ? (index + 1) % additionalTabs.length
          : event.key === "ArrowUp" || event.key === "ArrowLeft" ? (index + additionalTabs.length - 1) % additionalTabs.length
          : event.key === "Home" ? 0 : event.key === "End" ? additionalTabs.length - 1 : -1;
        if (next < 0) return;
        event.preventDefault();
        selectAdditionalTool(next, true);
      });
    });
    const orads1Option = $("#oradsScore").querySelector('option[value="O-RADS 1"]');
    if (orads1Option) orads1Option.textContent = ORADS1_OPTION_LABEL;
    if (orads1Option) orads1Option.label = "O-RADS 1";
    const orads0Option = new Option(ORADS0_OPTION_LABEL, "O-RADS 0");
    orads0Option.label = "O-RADS 0 · Chưa đầy đủ";
    $("#oradsScore").add(orads0Option, 1);
    const oradsSelect = $("#oradsScore");
    oradsSelect.title = $("#oradsHelp").textContent;
    const syncContentWarning = () => {
      const warnings = reviewWarnings(anh);
      $("#reviewContentWarning").hidden = warnings.length === 0;
      $("#reviewContentWarningText").textContent = warnings.join(" ");
      $("#reviewContentAckLabel").hidden = warnings.some(text => text.includes("chỗ trống"));
      $("#reviewContentAck").checked = anh?.consistencyAcknowledgement === consistencyKey(anh);
      $("#reviewContentAck").disabled = readonly || state.busy;
    };
    $("#reviewContentAck").onchange = event => {
      if (!anh || readonly || state.busy) return syncContentWarning();
      anh.consistencyAcknowledgement = event.target.checked ? consistencyKey(anh) : null;
    };
    if (hasRole("DOCTOR")) {
      $("#researchCandidateMount").innerHTML = researchCandidateMarkup();
    }
    if (state.draftConflict) {
      $("[data-action=download-conflict]").onclick = () =>
        download(
          "ban-nhap-xung-dot.json",
          JSON.stringify(state.draftConflict.draft, null, 2),
          "application/json",
        );
      $("[data-action=keep-server]").onclick = () => {
        keepServerVersion();
        toast("Đã chuyển sang bản máy chủ. Đang mở khóa chỉnh sửa...");
        window.dispatchEvent(new CustomEvent("ova:rerender"));
      };
    }
    const canvas = $("#viewport"),
      ctx = canvas.getContext("2d"),
      second = $("#secondViewport"),
      secondCtx = second.getContext("2d");
    const canReviewFullCase = () =>
      c.images.length > 0 &&
      c.images.every((item) => item.seen) &&
      (c.ovary_side !== "BOTH" || ["L", "R"].every((side) => c.images.some((item) => item.laterality === side)));
    let view = { x: 0, y: 0, scale: 1 },
      tool = "brush",
      brush = 16,
      layer = 2,
      layerBeforeOverlay = 0,
      contour = true,
      showFollicles = true,
      peek = false,
      comparison = false,
      compareKind = "original",
      brightness = 100,
      contrast = 100,
      opacity = 0.35,
      caliperDenoise = false,
      draw = false,
      pan = false,
      activePointerId = null,
      fitAfterPointer = false,
      last = null,
      polygon = [],
      pendingCaliper = null,
      caliperPreviewPoint = null,
      toolBeforeCalibration = null,
      editingFollicleIndex = null,
      ovaryVolumeD3Id = null,
      serial = 0,
      timer = null,
      frame = 0;
    const presetLabel = document.createElement("label");
    presetLabel.className = "range-row";
    presetLabel.innerHTML =
      'Hiển thị <select id="displayPreset" aria-label="Thiết lập sáng và tương phản"><option value="normal">Mặc định</option><option value="dim">Ít chói</option><option value="contrast">Tăng tương phản</option></select>';
    $("#viewerAdjustmentsPopover").prepend(presetLabel);
    const abort = new AbortController(),
      events = { signal: abort.signal };
    const popovers = $$(
      "details.viewer-more-actions, details.tool-more, details.view-more, details.viewer-adjustments",
      root,
    );
    root.addEventListener(
      "click",
      (event) => {
        const target = event.target;
        if (!(target instanceof Element)) return;
        for (const popover of popovers) {
          if (
            popover.open &&
            (!popover.contains(target) || target.closest("button"))
          )
            popover.open = false;
        }
      },
      events,
    );
    const worker = new Worker("/static/app/measure-worker.js", {
      type: "module",
    });
    const measurementQueue = new HangDoiPhepDoMoiNhat();
    const nguon = document.createElement("canvas");
    nguon.width = nguon.height = 512;
    const sourceCtx = nguon.getContext("2d");
    const maskCanvas = document.createElement("canvas");
    maskCanvas.width = maskCanvas.height = 512;
    const maskCtx = maskCanvas.getContext("2d");
    const regionHighlightCanvas = document.createElement("canvas");
    regionHighlightCanvas.width = regionHighlightCanvas.height = 512;
    const regionHighlightCtx = regionHighlightCanvas.getContext("2d");
    let regionGroupsByIndex = new Map(),
      highlightedRegionIndex = null,
      activeRegionContext = null,
      pendingRegionCaliperRequest = null;
    const outline = document.createElement("canvas");
    outline.width = outline.height = 512;
    const outlineCtx = outline.getContext("2d");
    const diemAnhMatNa = maskCtx.createImageData(512, 512),
      edgePixels = outlineCtx.createImageData(512, 512);
    const compareCanvas = document.createElement("canvas");
    compareCanvas.width = compareCanvas.height = 512;
    let anh = null,
      box = null,
      selecting = true,
      comparisonSerial = 0,
      selectionSerial = 0,
      selectionActive = false;
    const syncDraftNotice = () => {
      const status = $('#assessmentSaveStatus');
      if (status && status.dataset.saving !== 'true') {
        if (status.dataset.error === 'true') status.textContent = 'Lưu không thành công';
        else if (state.dirty && state.pendingReview?.caseId === c.study_id && state.pendingReview?.userId === state.user?.id &&
                 state.pendingReview?.revision === (c.review_revision ?? 0))
          status.textContent = 'Bản nháp chờ đồng bộ';
        else if (state.dirty) status.textContent = 'Chưa lưu trên máy chủ';
        else if (anh?.review?.review_id) status.textContent = anh.review.review_status === 'DRAFT'
          ? 'Bản nháp đã lưu trên máy chủ' : 'Đã hoàn tất rà soát';
        else if (status.dataset.error !== 'true') status.textContent = 'Chưa lưu';
      }
      updateAssessmentSummary();
    };
    const syncClinicalInputs = () => {
      syncDraftNotice();
      const editable = canEditCanvas();
      root.classList.toggle("viewer-readonly", !editable);
      const blocked = !editable || state.busy || selecting || !anh || disposed;
      $("[data-action=save-draft]").disabled = blocked;
      $("#manualReviewMode").checked = Boolean(anh?.manualReview || !anh?.prediction?.prediction_id);
      $("#manualReviewMode").disabled = blocked || !anh?.prediction?.prediction_id;
      const resetTool = $('[data-tool="reset"]');
      if (resetTool) resetTool.disabled = blocked || !anh?.prediction?.prediction_id;
      $("#excludeReviewImage").checked = anh?.disposition === "EXCLUDED";
      $("#excludeReviewImage").disabled = blocked;
      $("#reviewExclusionReason").disabled = blocked;
      $("#reviewExclusionReasonField").hidden = !$("#excludeReviewImage").checked;
      if (document.activeElement !== $("#reviewExclusionReason")) $("#reviewExclusionReason").value = anh?.exclusionReason || "";
      const filterToggle = $("#caliperDenoiseToggle");
      if (filterToggle) filterToggle.disabled = state.busy || selecting || !anh || disposed;
      const rerun = $("#btnRerunAI");
      if (rerun) {
        $("#viewerAiStatus").textContent = anh?.aiStatus || "";
        rerun.disabled = blocked || state.dirty || Boolean(anh?.review);
        rerun.title = state.dirty || anh?.review
          ? "Giữ nguyên mask đã rà soát hoặc bản nháp đang chỉnh sửa."
          : "Phân tích lại ảnh hiện tại.";
      }
      for (const [id, detailId] of [
        ["iotaMorphology", "iotaSelectedDetail"],
        ["oradsScore", "oradsSelectedDetail"],
      ]) {
        const option = $("#" + id).selectedOptions[0];
        const detail = $("#" + detailId);
        detail.textContent = option?.value && option.label !== option.textContent ? option.textContent : "";
        detail.hidden = !detail.textContent;
      }
      for (const id of ["notes", "morphology", "iotaMorphology", "oradsScore", "reviewContentAck"])
        if ($("#" + id)) $("#" + id).disabled = blocked;
      $("[data-action=quick-print]").disabled = blocked;
      $("[data-action=save-review]").disabled = blocked || !c.images.every(i => i.seen);
      $("[data-action=save-review]").title = !canReviewFullCase()
        ? (c.ovary_side === 'BOTH' ? 'Vui lòng hoàn tất đánh giá hai bên trước khi tiếp tục.' : 'Vui lòng xem đủ ảnh trước khi lưu.') : '';
      const unseen = c.images.filter(i => !i.seen).length;
      $("#saveReviewHint").textContent = unseen ? `Còn ${unseen}/${c.images.length} ảnh chưa xem` : $("[data-action=save-review]").title;
      $("[data-action=manual]").hidden = !editable;
      $("[data-action=no-lesion]").hidden = !editable;
      $("[data-action=manual]").disabled = blocked;
      $("[data-action=no-lesion]").disabled = blocked;
      $('[data-action="manual"]').hidden = !editable;
      $('[data-action="no-lesion"]').hidden = !editable;
      $$('[data-chip]').forEach((button) => { button.disabled = blocked; });
      const addChipBtnTop = $("[data-action=add-chip]");
      if (addChipBtnTop) addChipBtnTop.disabled = blocked;
      $$('[data-remove-chip]').forEach((button) => { button.disabled = blocked; });
      syncCaseActions();
    };
    const canEditCanvas = () =>
      !disposed &&
      !readonly &&
      state.editing?.caseId === c.study_id &&
      state.editing.allowed &&
      c.exam_status === "IN_PROGRESS" && !isReportFinal(c);
    const canCalibrate = () =>
      Boolean(anh?.image_id && state.editing?.leaseToken) && canEditCanvas() && !selecting && !state.busy;
    function renderClassification() {
      const result = anh?.prediction?.ai_diagnosis;
      const pcosResult = anh?.prediction?.pcos_classification;
      const predWithScale = anh?.prediction?.measurements && !anh.prediction.measurements.detected_pixel_spacing_mm &&
        anh.calibration_source === "auto_scalebar" && anh.detected_pixel_spacing_mm
        ? {
            ...anh.prediction,
            measurements: {
              ...anh.prediction.measurements,
              calibration_source: "auto_scalebar",
              detected_pixel_spacing_mm: anh.detected_pixel_spacing_mm,
            },
          }
        : anh?.prediction;
      $("#aiMeasurements").innerHTML = aiMeasurementsMarkup(predWithScale);
      const classification = $("#imageClassification");
      if (classification) {
        classification.textContent = classificationText(result, pcosResult);
        // No classifier output at all: hide the row instead of announcing an empty suggestion.
        classification.closest(".clinical-ai-classification").hidden = classificationText(null) === classification.textContent;
      }
      renderOradsReference(anh);
    }
    function renderOradsReference(image) {
      const reference = $("#oradsAiReference");
      const suggestion = image?._autoAssessmentApplied === image?.prediction?.prediction_id
        ? image?._autoAssessmentResult?.orads : null;
      const meta = image?._calculatedOradsMeta || suggestion || null;
      const score = image?._calculatedOrads || suggestion?.value || null;
      const missing = Array.isArray(meta?.missing) ? meta.missing : [];
      const scale = resolvedScale(image?.measurements, image);
      if (score) {
        reference.textContent = scale.provisional
          ? `O-RADS tự tính: ${score} (thước AI ước tính) · chờ bác sĩ duyệt`
          : `O-RADS tự tính: ${score} · chờ bác sĩ duyệt`;
      } else if ((image?.morphology || image?.prediction?.ai_diagnosis?.status === "PREDICTED") && missing.includes("calibrated_max_diameter_mm")) {
        reference.textContent = "O-RADS tự tính: cần hiệu chuẩn mm để phân tầng theo kích thước";
      } else if ((image?.morphology || image?.prediction?.ai_diagnosis?.status === "PREDICTED") && missing.includes("menopausal_status")) {
        reference.textContent = "O-RADS tự tính: nang ≤30 mm, cần ghi nhận tình trạng mãn kinh";
      } else {
        reference.textContent = "";
      }
      reference.hidden = !reference.textContent;
    }
    function applySuggestion(image, res, isCurrent) {
      if (!res || !image) return;
      const fields = applyAssessmentDraft(image, res);
      if (res.notes?.text && !image.notesEdited && (!image.notes || image._autoFilledNotes)) {
        image.notes = res.notes.text;
        image._autoFilledNotes = true;
        image.autoNotesDesc = res.notes.text;
        image._clinicalDraft = { key: "auto_assessment", text: res.notes.text };
      }
      if (!isCurrent) return;
      for (const [id, value] of Object.entries(fields)) {
        const field = $("#" + id);
        if (!field) continue;
        field.value = value;
        field.dispatchEvent(new CustomEvent(id === "notes" || id === "morphology" ? "input" : "change", {
          detail: { source: "ai_suggested_autofill", system: true },
        }));
      }
      if (image._autoFilledNotes && image.notes) {
        const notesEl = $("#notes");
        if (notesEl && notesEl.value !== image.notes) {
          notesEl.value = image.notes;
          notesEl.dispatchEvent(new CustomEvent("input", {
            detail: { source: "ai_suggested_autofill", system: true },
          }));
        }
      }
      renderOradsReference(image);
      syncEchoChips();
      refreshClinicalDraft();
      if (res.status === "suggested" && (Object.keys(fields).length || res.notes?.text)) {
        toast("Đã tự động chọn hình thái, đặc điểm âm vang, phân tầng O-RADS và soạn thảo nhận định để bác sĩ rà soát.");
      }
    }
    async function triggerAutoAssessment(image) {
      if (!image || !canEditCanvas() || state.busy || readonly || disposed) return;
      if (image.review) return;
      const pred = image.prediction;
      if (!pred || !pred.prediction_id) return;
      if (image._autoAssessmentApplied === pred.prediction_id) return;

      const seq = (image._autoAssessmentSeq = (image._autoAssessmentSeq || 0) + 1);
      const targetStudyId = c.study_id;
      const targetImageId = image.image_id;

      try {
        const res = await request(
          `/api/v1/cases/${encodeURIComponent(targetStudyId)}/assessment-suggestions?image_id=${encodeURIComponent(targetImageId)}&include_notes=true`,
          { method: "GET" }
        );

        if (disposed || !root.isConnected || state.case !== c || c.study_id !== targetStudyId ||
            state.busy || image.review) return;
        if (seq !== image._autoAssessmentSeq) return;
        if (anh?.image_id !== targetImageId) {
          applySuggestion(image, res, false);
          return;
        }
        if (!canEditCanvas()) return;

        applySuggestion(image, res, true);
      } catch (err) {
        console.warn("Auto assessment fetch notice:", err);
      }
    }
    const syncToolButtons = () => {
      root.classList.toggle("viewer-readonly", !canEditCanvas());
      $$('[data-tool]').forEach((button) => {
        const viewOnlyTool = ['fit', 'pan', 'fullscreen'].includes(button.dataset.tool);
        button.disabled = !anh || selecting || state.busy || (!canEditCanvas() && !viewOnlyTool);
      });
      const blocked = !anh || selecting || state.busy || !canEditCanvas();
      $('[data-action="calibrate"]').disabled = !canCalibrate();
      $("#addFollicleMark").disabled = blocked;
      $("#undoFollicleMark").disabled = blocked || !anh?.follicleHistory?.length;
      $("#confirmFollicleMarks").disabled = blocked || anh.disposition === "EXCLUDED";
      $$("#follicleTableBody button").forEach((button) => { button.disabled = blocked; });
    };
    const syncCaseActions = () => {
      const wrap = $("#viewerCaseActions");
      if (!wrap) return;
      wrap.innerHTML = caseActions(c, { inViewer: true });
      bindExamActions(wrap, c, () => {
        if (!disposed && state.case === c) window.dispatchEvent(new HashChangeEvent("hashchange"));
      }, {
        headers: lease?.editable ? {
          "X-Case-Lease-Token": lease.leaseToken(),
          "X-Case-Page-Instance-Id": lease.pageInstanceId,
        } : undefined,
        beforeComplete: () => {
          if (!state.busy && !state.dirty) return true;
          toast("Lưu thay đổi đang chỉnh sửa trước khi hoàn tất khám.", true);
          return false;
        },
      });
    };
    syncCaseActions();
    const addImageButton = $("[data-action=add-viewer-image]");
    addImageButton.title = "Tải ảnh khác";
    const canAddImage = () => state.case === c && canEditCanvas() && c.images.length < 2;
    let closeAddImageDialog;
    const updateImagePicker = () => {
      const picker = $("#viewerImageSelect");
      const side = anh?.laterality || state.side;
      const multipleOnSide = c.images.filter((img) => img.laterality === side).length > 1;
      const wrap = $(".viewer-image-select-wrap");
      if (wrap) {
        wrap.dataset.multiple = String(multipleOnSide);
        wrap.classList.toggle("has-multiple-images", multipleOnSide);
      }
      picker.innerHTML = c.images.map((candidate, index) => {
        const sideLabel = candidate.laterality === "L" ? "Trái" : candidate.laterality === "R" ? "Phải" : "Chưa rõ bên";
        return `<option value="${esc(candidate.image_id)}" title="${esc(candidate.filename || candidate.image_id)}">${sideLabel} · Ảnh ${index + 1}</option>`;
      }).join("");
      picker.value = anh?.image_id ?? "";
      const currentOption = picker.selectedOptions[0];
      picker.setAttribute("aria-label", currentOption?.textContent || "Ảnh hoặc mặt cắt đang xem");
      picker.title = currentOption?.title || "";
      $("#viewerImageSelectCurrent").textContent = currentOption ? `Ảnh ${picker.selectedIndex + 1}` : "";
    };
    const syncImageSelectionControls = () => {
      $$('[data-action^=side-]').forEach((button) => {
        button.disabled = selecting || state.busy;
      });
      const imageSelect = $('#viewerImageSelect');
      if (imageSelect) imageSelect.disabled = selecting || state.busy;
      const uploadAllowed = canAddImage();
      addImageButton.hidden = !uploadAllowed;
      addImageButton.disabled = !uploadAllowed || !["L", "R"].includes(anh?.laterality) || selecting || state.busy;
      if (!uploadAllowed) closeAddImageDialog?.();
    };
    syncClinicalInputs();
    syncToolButtons();
    syncImageSelectionControls();
    root.addEventListener("ova:review-lock-changed", () => {
      syncClinicalInputs();
      syncToolButtons();
      syncImageSelectionControls();
    }, events);
    window.addEventListener("ova:busy-changed", () => {
      syncClinicalInputs();
      syncToolButtons();
      syncImageSelectionControls();
    }, events);
    window.addEventListener("ova:review-draft-state-changed", () => {
      syncDraftNotice();
      if (anh) displayMeasurements(anh.measurements);
      schedule();
    }, events);
    const canEditRegion = () =>
      hasRole("DOCTOR") &&
      !disposed &&
      !state.busy &&
      canEditCanvas() &&
      !selecting &&
      !!anh &&
      !!state.editing.leaseToken;
    let regionCaliperController = null;
    // Shows the saved D1/D2 of the selected confirmed region on the canvas.
    const loadRegionCalipers = (selected) => {
      regionCaliperController?.abort();
      regionCaliperController = null;
      if (!selected || disposed) return;
      const controller = (regionCaliperController = new AbortController());
      const query = new URLSearchParams({
        assignment_request_id: selected.assignmentRequestId,
        review_id: selected.reviewId,
        mask_sha256: selected.maskSha256,
      });
      request(`/api/cases/${encodeURIComponent(selected.studyId)}/images/${encodeURIComponent(selected.imageId)}/regions/${encodeURIComponent(selected.regionId)}/calipers?${query}`, { signal: controller.signal })
        .then((snapshot) => {
          if (controller.signal.aborted || disposed || !snapshot?.current) return;
          if (!activeRegionContext || snapshot.region_id !== activeRegionContext.regionId ||
              snapshot.assignment_request_id !== activeRegionContext.assignmentRequestId || !anh ||
              anh.image_id !== activeRegionContext.imageId) return;
          anh.regionCalipers = snapshot.measurements || {};
          const describe = (nhan) => {
            const item = anh.regionCalipers[nhan];
            if (!item) return "";
            return item.diameter_mm == null
              ? `${nhan}: ${Number(item.diameter_px).toFixed(1)} px`
              : `${nhan}: ${Number(item.diameter_mm).toFixed(1)} mm`;
          };
          $("#regionCaliperStatus").textContent = [describe("D1"), describe("D2")].filter(Boolean).join(" · ");
          schedule();
        })
        .catch((error) => {
          if (error?.name === "AbortError" || disposed) return;
          $("#regionCaliperStatus").textContent = error?.message || "Không tải được số đo của vùng.";
        });
    };
    const schedule = () => {
      if (!frame)
        frame = requestAnimationFrame(() => {
          frame = 0;
          render();
        });
    };
    const overlayVisibilityButton = $(`[data-action="overlay-visibility"]`);
    const syncOverlayVisibility = () => {
      const visible = layer === 2 && !peek;
      overlayVisibilityButton.setAttribute("aria-pressed", String(visible));
      overlayVisibilityButton.classList.toggle("primary", visible);
    };
    const setLayer = (nextLayer) => {
      if (nextLayer !== layer) {
        if (layer === 2) layerBeforeOverlay = nextLayer;
        else if (nextLayer === 2) layerBeforeOverlay = layer;
      }
      layer = nextLayer;
      syncOverlayVisibility();
      schedule();
    };
    const toggleOverlayVisibility = () =>
      setLayer(layer === 2 ? layerBeforeOverlay : 2);
    const render = () => {
      syncOverlayVisibility();
      if (disposed || !anh) return;
      for (const [target, context, isSecond] of [
        [canvas, ctx, false],
        [second, secondCtx, true],
      ]) {
        const r = target.getBoundingClientRect(),
          dpr = window.devicePixelRatio || 1;
        if (
          target.width !== Math.round(r.width * dpr) ||
          target.height !== Math.round(r.height * dpr)
        ) {
          target.width = Math.round(r.width * dpr);
          target.height = Math.round(r.height * dpr);
        }
        context.setTransform(dpr, 0, 0, dpr, 0, 0);
        context.fillStyle = "#20262c";
        context.fillRect(0, 0, r.width, r.height);
        context.translate(view.x, view.y);
        context.scale(view.scale, view.scale);
        context.imageSmoothingEnabled = true;
        if (layer !== 1 || peek || isSecond) {
          let filterStr = `brightness(${brightness}%) contrast(${contrast}%)`;
          context.filter = filterStr;
          context.drawImage(
            isSecond && compareKind !== "original" ? compareCanvas : nguon,
            0,
            0,
          );
          context.filter = "none";
        }
        if (!peek && !isSecond && layer !== 0) {
          context.globalAlpha = contour ? 1 : opacity;
          context.imageSmoothingEnabled = false;
          context.drawImage(contour ? outline : maskCanvas, 0, 0);
          context.globalAlpha = 1;
        }
        if (!peek && !isSecond && highlightedRegionIndex != null &&
            regionGroupsByIndex.has(highlightedRegionIndex)) {
          context.save();
          context.globalAlpha = 0.72;
          context.imageSmoothingEnabled = false;
          context.drawImage(regionHighlightCanvas, 0, 0);
          context.restore();
        }
        const danhSachPhepDo = anh?.measurements;
        const measuredLesion =
          danhSachPhepDo?.lesions?.[0] || danhSachPhepDo?.filtered_components?.[0];
        if (
          !peek &&
          !isSecond &&
          layer === 2 &&
          danhSachPhepDo?.coordinate_space === "decoded-source-image" &&
          measuredLesion
        ) {
          context.save();
          context.lineCap = "round";
          context.lineJoin = "round";
          context.font = `${12 / view.scale}px system-ui, sans-serif`;
          context.textAlign = "left";
          context.textBaseline = "bottom";
          for (const [nhan, points] of [
            ["d₁", measuredLesion.viewer_caliper_dmax_points],
            ["d₂", measuredLesion.viewer_caliper_dorth_points],
          ]) {
            if (
              !Array.isArray(points) ||
              points.length !== 2 ||
              points.some(
                (point) =>
                  !Array.isArray(point) ||
                  point.length < 2 ||
                  !Number.isFinite(point[0]) ||
                  !Number.isFinite(point[1]),
              )
            )
              continue;
            context.beginPath();
            context.moveTo(points[0][0], points[0][1]);
            context.lineTo(points[1][0], points[1][1]);
            context.strokeStyle = "#101820";
            context.lineWidth = 4 / view.scale;
            context.stroke();
            context.strokeStyle = "#ffd166";
            context.lineWidth = 2 / view.scale;
            context.stroke();
            for (const [x, y] of points) {
              context.beginPath();
              context.arc(x, y, 3 / view.scale, 0, Math.PI * 2);
              context.fillStyle = "#101820";
              context.fill();
              context.beginPath();
              context.arc(x, y, 1.8 / view.scale, 0, Math.PI * 2);
              context.fillStyle = "#ffd166";
              context.fill();
            }
            const midX = (points[0][0] + points[1][0]) / 2;
            const midY = (points[0][1] + points[1][1]) / 2;
            context.lineWidth = 3 / view.scale;
            context.strokeStyle = "#101820";
            context.strokeText(nhan, midX + 4 / view.scale, midY - 4 / view.scale);
            context.fillStyle = "#ffd166";
            context.fillText(nhan, midX + 4 / view.scale, midY - 4 / view.scale);
          }
          context.restore();
        }
        const follicleItems = anh?.manualFollicles || [];
        if (!peek && !isSecond && showFollicles && follicleItems.length > 0) {
          context.save();
          context.lineCap = "round";
          context.lineJoin = "round";
          for (const [index, item] of follicleItems.entries()) {
            const [a, b] = item.points.map(([x, y]) => nguonThanhMoHinh(x, y, box));
            const center = [(a.x + b.x) / 2, (a.y + b.y) / 2];
            const radius = Math.hypot(b.x - a.x, b.y - a.y) / 2;
            const cx = center[0];
            const cy = center[1];
            const r = Math.max(radius, 4 / view.scale);

            context.beginPath();
            const outline = anh.aiFollicleOutlines?.get(JSON.stringify(item.points));
            if (outline) {
              outline.forEach(([x, y], i) => {
                const p = nguonThanhMoHinh(x, y, box);
                if (i === 0) context.moveTo(p.x, p.y); else context.lineTo(p.x, p.y);
              });
              context.closePath();
              context.strokeStyle = "rgba(255, 209, 102, 0.9)";
              context.lineWidth = 1.5 / view.scale;
            } else {
              context.arc(cx, cy, r, 0, Math.PI * 2);
              context.strokeStyle = "rgba(255, 209, 102, 0.55)";
              context.lineWidth = 1.2 / view.scale;
              context.setLineDash([5 / view.scale, 4 / view.scale]);
            }
            context.stroke();
            context.setLineDash([]);

            // Number badge circle at center
            const badgeRadius = Math.max(8 / view.scale, 7);
            context.beginPath();
            context.arc(cx, cy, badgeRadius, 0, Math.PI * 2);
            context.fillStyle = "rgba(16, 24, 32, 0.85)";
            context.fill();
            context.strokeStyle = "#ffd166";
            context.lineWidth = 1.2 / view.scale;
            context.stroke();

            // Number text
            context.font = `bold ${Math.max(10 / view.scale, 9)}px system-ui, sans-serif`;
            context.textAlign = "center";
            context.textBaseline = "middle";
            context.fillStyle = "#ffffff";
            context.fillText(String(index + 1), cx, cy + 0.5 / view.scale);
          }
          context.restore();
        }
        if (!peek && !isSecond && anh?.manualCalipers?.length) {
          context.save();
          context.lineCap = "round";
          context.lineJoin = "round";
          context.font = `${12 / view.scale}px system-ui, sans-serif`;
          context.textAlign = "left";
          context.textBaseline = "bottom";
          const chieuRong = anh.dimensions?.[0] || anh.width || 512;
          const chieuCao = anh.dimensions?.[1] || anh.height || 512;
          for (const caliper of anh.manualCalipers) {
            if (!Array.isArray(caliper?.points) || caliper.points.length !== 2 ||
                caliper.points.some(point => !Array.isArray(point) || point.length !== 2 || !point.every(Number.isFinite))) continue;
            const points = caliper.points.map(([x, y]) => [
              box.left + x * box.width / chieuRong,
              box.top + y * box.height / chieuCao,
            ]);
            context.beginPath();
            context.moveTo(points[0][0], points[0][1]);
            context.lineTo(points[1][0], points[1][1]);
            context.strokeStyle = "#101820";
            context.lineWidth = 4 / view.scale;
            context.stroke();
            context.strokeStyle = "#ffbf47";
            context.lineWidth = 2 / view.scale;
            context.stroke();
            for (const [x, y] of points) {
              context.beginPath();
              context.arc(x, y, 3 / view.scale, 0, Math.PI * 2);
              context.fillStyle = "#101820";
              context.fill();
              context.beginPath();
              context.arc(x, y, 1.8 / view.scale, 0, Math.PI * 2);
              context.fillStyle = "#ffbf47";
              context.fill();
            }
            const midX = (points[0][0] + points[1][0]) / 2;
            const midY = (points[0][1] + points[1][1]) / 2;
            context.lineWidth = 3 / view.scale;
            context.strokeStyle = "#101820";
            context.strokeText(`BS · ${caliper.label}`, midX + 4 / view.scale, midY - 4 / view.scale);
            context.fillStyle = "#ffbf47";
            context.fillText(`BS · ${caliper.label}`, midX + 4 / view.scale, midY - 4 / view.scale);
          }
          context.restore();
        }
        if (!peek && !isSecond && activeRegionContext && anh?.regionCalipers) {
          context.save();
          context.lineCap = "round";
          context.lineJoin = "round";
          context.font = `${12 / view.scale}px system-ui, sans-serif`;
          context.textAlign = "left";
          context.textBaseline = "bottom";
          const chieuRong = anh.dimensions?.[0] || anh.width || 512;
          const chieuCao = anh.dimensions?.[1] || anh.height || 512;
          for (const nhan of ["D1", "D2"]) {
            const caliper = anh.regionCalipers[nhan];
            if (!Array.isArray(caliper?.points) || caliper.points.length !== 2 ||
                caliper.points.some(point => !Array.isArray(point) || point.length !== 2 || !point.every(Number.isFinite))) continue;
            const points = caliper.points.map(([x, y]) => [
              box.left + x * box.width / chieuRong,
              box.top + y * box.height / chieuCao,
            ]);
            context.beginPath();
            context.moveTo(points[0][0], points[0][1]);
            context.lineTo(points[1][0], points[1][1]);
            context.strokeStyle = "#071b26";
            context.lineWidth = 4 / view.scale;
            context.stroke();
            context.strokeStyle = nhan === "D1" ? "#62e9e0" : "#ff9f68";
            context.lineWidth = 2 / view.scale;
            context.stroke();
            for (const [x, y] of points) {
              context.beginPath();
              context.arc(x, y, 3 / view.scale, 0, Math.PI * 2);
              context.fillStyle = "#071b26";
              context.fill();
              context.beginPath();
              context.arc(x, y, 1.8 / view.scale, 0, Math.PI * 2);
              context.fillStyle = nhan === "D1" ? "#62e9e0" : "#ff9f68";
              context.fill();
            }
            const midX = (points[0][0] + points[1][0]) / 2;
            const midY = (points[0][1] + points[1][1]) / 2;
            const displayed = caliper.diameter_mm == null
              ? `${nhan} ${Number(caliper.diameter_px).toFixed(1)} px`
              : `${nhan} ${Number(caliper.diameter_mm).toFixed(1)} mm`;
            context.lineWidth = 3 / view.scale;
            context.strokeStyle = "#071b26";
            context.strokeText(displayed, midX + 4 / view.scale, midY - 4 / view.scale);
            context.fillStyle = nhan === "D1" ? "#62e9e0" : "#ff9f68";
            context.fillText(displayed, midX + 4 / view.scale, midY - 4 / view.scale);
          }
          context.restore();
        }
        if (!peek && !isSecond && pendingCaliper) {
          context.save();
          context.beginPath();
          context.arc(pendingCaliper.point.x, pendingCaliper.point.y, 5 / view.scale, 0, Math.PI * 2);
          context.fillStyle = "#ffbf47";
          context.strokeStyle = "#101820";
          context.lineWidth = 2 / view.scale;
          context.fill();
          context.stroke();
          if (caliperPreviewPoint) {
            context.beginPath();
            context.setLineDash([5 / view.scale, 4 / view.scale]);
            context.moveTo(pendingCaliper.point.x, pendingCaliper.point.y);
            context.lineTo(caliperPreviewPoint.x, caliperPreviewPoint.y);
            context.stroke();
          }
          context.restore();
        }
        if (!isSecond && polygon.length) {
          context.strokeStyle = "#62e9e0";
          context.lineWidth = 1 / view.scale;
          context.beginPath();
          polygon.forEach((p, i) =>
            i ? context.lineTo(p.x, p.y) : context.moveTo(p.x, p.y),
          );
          context.stroke();
        }
        const spacingMm = trustedPhysicalMeasurements(anh.measurements)
          ? anh.measurements.pixel_spacing_mm ?? anh.pixel_spacing_mm : null;
        if (!isSecond && !peek && box?.width && Number.isFinite(spacingMm) && spacingMm > 0) {
          // Scale bar: largest 1/2/5 x 10^n mm that fits in ~120 screen px.
          const mmPerScreenPx = spacingMm * (anh.dimensions?.[0] || anh.width || 512) / box.width / view.scale;
          const maxMm = 120 * mmPerScreenPx;
          const power = 10 ** Math.floor(Math.log10(maxMm));
          const barMm = [5, 2, 1].map((k) => k * power).find((value) => value <= maxMm);
          // Top-right: the tool palette covers the bottom-left corner.
          const barPx = barMm / mmPerScreenPx, x0 = r.width - 16 - barPx, y0 = 40;
          context.save();
          context.setTransform(dpr, 0, 0, dpr, 0, 0);
          context.strokeStyle = "#101820";
          context.lineWidth = 4;
          context.beginPath();
          context.moveTo(x0, y0 - 5); context.lineTo(x0, y0); context.lineTo(x0 + barPx, y0); context.lineTo(x0 + barPx, y0 - 5);
          context.stroke();
          context.strokeStyle = "#f5f7fa";
          context.lineWidth = 2;
          context.stroke();
          context.font = "12px system-ui, sans-serif";
          context.textBaseline = "bottom";
          context.lineWidth = 3;
          context.strokeStyle = "#101820";
          context.strokeText(`${barMm} mm`, x0 + 4, y0 - 6);
          context.fillStyle = "#f5f7fa";
          context.fillText(`${barMm} mm`, x0 + 4, y0 - 6);
          context.restore();
        }
      }
    };
    const refreshMask = (vung = null) => {
      const data = diemAnhMatNa,
        edge = edgePixels,
        minX = Math.max(0, (vung?.x0 ?? 0) - 1),
        maxX = Math.min(511, (vung?.x1 ?? 511) + 1),
        minY = Math.max(0, (vung?.y0 ?? 0) - 1),
        maxY = Math.min(511, (vung?.y1 ?? 511) + 1);
      for (let y = minY; y <= maxY; y++)
        for (let x = minX; x <= maxX; x++) {
          const p = y * 512 + x,
            i = p * 4,
            v = anh.mask[p],
            boundary =
              v &&
              (x === 0 ||
                y === 0 ||
                x === 511 ||
                y === 511 ||
                !anh.mask[p - 1] ||
                !anh.mask[p + 1] ||
                !anh.mask[p - 512] ||
                !anh.mask[p + 512]);
          data.data.set([98, 233, 224, v ? 255 : 0], i);
          edge.data.set([98, 233, 224, boundary ? 255 : 0], i);
        }
      maskCtx.putImageData(
        data,
        0,
        0,
        minX,
        minY,
        maxX - minX + 1,
        maxY - minY + 1,
      );
      outlineCtx.putImageData(
        edge,
        0,
        0,
        minX,
        minY,
        maxX - minX + 1,
        maxY - minY + 1,
      );
      schedule();
    };
    const fit = () => {
      const r = canvas.getBoundingClientRect();
      view.scale = Math.min(r.width / 512, r.height / 512) * 0.94;
      view.x = (r.width - 512 * view.scale) / 2;
      view.y = (r.height - 512 * view.scale) / 2;
      schedule();
    };
    const autoZoomLesion = () => {
      if (!anh.mask) return fit();
      let minX = 512, minY = 512, maxX = 0, maxY = 0, hasPixels = false;
      for (let y = 0; y < 512; y++) {
        for (let x = 0; x < 512; x++) {
          if (anh.mask[y * 512 + x] > 0) {
            hasPixels = true;
            if (x < minX) minX = x;
            if (x > maxX) maxX = x;
            if (y < minY) minY = y;
            if (y > maxY) maxY = y;
          }
        }
      }
      if (!hasPixels || (maxX - minX < 8 && maxY - minY < 8)) return fit();
      const r = canvas.getBoundingClientRect();
      const lesionW = Math.max(maxX - minX + 1, 40);
      const lesionH = Math.max(maxY - minY + 1, 40);
      const centerX = (minX + maxX) / 2;
      const centerY = (minY + maxY) / 2;
      const targetScale = Math.min(r.width / (lesionW * 2.2), r.height / (lesionH * 2.2));
      view.scale = Math.max(0.6, Math.min(targetScale, 3.5));
      view.x = r.width / 2 - centerX * view.scale;
      view.y = r.height / 2 - centerY * view.scale;
      schedule();
    };
    const updateAccessibleImageSummary = (m) => {
      const summary = $("#viewerImageSummary");
      if (!summary || !m) return;
      const hasMarkedPixels = anh.mask?.some((value) => value > 0) ?? false;
      const side = state.side === "L" ? "trái" : "phải";
      const index = c.images.indexOf(anh);
      const status = anh.review?.review_id
        ? (anh.review.review_status === "DRAFT" ? "Bản nháp đã lưu" : "Đã rà soát")
        : anh.disposition === "EXCLUDED" ? "Đã loại khỏi kết luận" : "Chưa lưu";
      const maskStatus = hasMarkedPixels ? "Có vùng được đánh dấu." : "Chưa có vùng được đánh dấu.";
      summary.textContent = `Ảnh siêu âm buồng trứng ${side}, ảnh ${index + 1}/${c.images.length}. ${status}. ${maskStatus} ` +
        (typeof m.warning === "string" ? m.warning : "");
    };
    const updateImageStatusBadge = () => {
      const badgeEl = $("#imageStatusBadge");
      if (!badgeEl || !anh) return;
      badgeEl.style.display = "inline-block";
      if (anh.review?.review_status === "DRAFT") {
        badgeEl.textContent = "Bản nháp đã lưu";
        badgeEl.className = "badge warning small";
        badgeEl.title = "Đã lưu trên máy chủ; chưa hoàn tất rà soát";
      } else if (anh.review?.review_id) {
        badgeEl.textContent = anh.review.result_source === "MANUAL" ? "Đã hoàn tất · thủ công" : "Đã hoàn tất · có hỗ trợ phân tích";
        badgeEl.className = "badge info small";
        badgeEl.title = anh.review.disposition === "EXCLUDED" ? "Ảnh bị loại khỏi kết luận" : "Bản rà soát đã lưu trên máy chủ";
      } else if (anh.userEdited) {
        badgeEl.textContent = "Bác sĩ đã chỉnh sửa";
        badgeEl.className = "badge warning small";
        badgeEl.title = "Bác sĩ đã chỉnh sửa kết quả trên ảnh này";
      } else if (!anh.prediction?.prediction_id || anh.manualReview) {
        badgeEl.textContent = "Thủ công · chưa hoàn tất";
        badgeEl.className = "badge small";
        badgeEl.title = "Có thể lưu bản nháp lên máy chủ khi chưa có kết quả phân tích";
      } else if (anh.orads || anh.seen) {
        badgeEl.textContent = "Đã xem · chờ hoàn tất";
        badgeEl.className = "badge info small";
        badgeEl.title = "Bác sĩ đã rà soát ảnh này";
      } else {
        badgeEl.textContent = "Chưa rà soát";
        badgeEl.className = "badge small";
        badgeEl.title = "Kết quả phân đoạn ban đầu; cần bác sĩ rà soát";
      }
    };
    const updateViewerWarnings = () => {
      const uf = anh?.prediction?.unified_findings;
      const ufOvary = (uf?.tier_2_anatomy_physiology?.structures || [])
        .find((item) => item?.code === "ovary");
      const nonOvCheck = uf?.tier_1_image_quality?.non_ovarian_ultrasound_check;
      const warnings = [
        anh.iqa?.is_acceptable === false ? "Chất lượng ảnh thấp" : "",
        nonOvCheck?.non_ovarian_detected === true
          ? "Cảnh báo nghiên cứu: ảnh có thể không thuộc vùng siêu âm buồng trứng — bác sĩ vui lòng kiểm tra lại" : "",
        typeof anh.measurements?.warning === "string" ? anh.measurements.warning : "",
        anh.workerMeas?.touches ? "Mask chạm biên ảnh" : "",
        anh.measurements?.lesion_caliper_reliability?.status === "MANUAL_CALIPER_RECOMMENDED" && !anh.manualCalipers?.length
          ? "Nên đặt caliper thủ công: mask kém tin cậy cho đo D1/D2" : "",
        ufOvary?.details?.outlier_lesion_warning
          ? "Vùng phân đoạn nằm ngoài ranh giới buồng trứng dự đoán (tham khảo giải phẫu)" : "",
      ].filter((value, index, all) => value && all.indexOf(value) === index);
      const host = $("#viewerWarnings");
      const html = warnings.length
        ? `<div class="viewer-warning-summary" role="status"><ul>${warnings.map((value) => `<li>${esc(value)}</li>`).join("")}</ul></div>`
        : "";
      if (host.dataset.html === html) return;
      host.dataset.html = html;
      host.innerHTML = html;
    };
    // The findings/impression paragraph is written by the server (local LLM, validated, template fallback)
    // from the viewer's current findings; a draft is reused while its inputs are unchanged.
    let clinicalDraftTimer = null, clinicalDraftAbort = null, clinicalDraftPending = null, lastAutoFillArgs = null;
    function showClinicalDraftNotice(message) {
      const notice = $("#clinicalDraftNotice", root);
      if (notice.textContent !== message) notice.textContent = message;
      notice.hidden = !message;
    }
    const scheduleClinicalDraft = (image, key, findings, delayMs = 600) => {
      const pendingKey = `${image.image_id}|${key}`;
      if (clinicalDraftPending === pendingKey) return;
      clearTimeout(clinicalDraftTimer);
      clinicalDraftAbort?.abort();
      clinicalDraftPending = pendingKey;
      clinicalDraftTimer = setTimeout(async () => {
        const abort = clinicalDraftAbort = new AbortController();
        try {
          const res = await request(`/api/v1/cases/${encodeURIComponent(c.study_id)}/assessment-suggestions`, {
            method: "POST",
            body: { image_id: image.image_id, clinical_findings: findings },
            signal: abort.signal,
            timeoutMs: 45000,
          });
          if (abort.signal.aborted || disposed || state.case !== c || clinicalDraftPending !== pendingKey ||
              state.busy || image.review) return;
          const previousOrads = image.orads || "";
          applyCalculatedOrads(image, res?.orads?.value || "", res?.orads || null);
          const resolvedOrads = image.orads || "";
          const settledKey = resolvedOrads !== previousOrads
            ? JSON.stringify({ ...findings, orads: resolvedOrads || undefined })
            : key;
          image._clinicalDraft = { key: settledKey, text: res?.notes?.text || "", fallback: res?.notes?.status === "template_fallback" };
          image._clinicalDraftErrorKey = null;
          if (anh === image) refreshClinicalDraft();
        } catch {
          if (!abort.signal.aborted && !disposed && state.case === c && clinicalDraftPending === pendingKey) {
            image._clinicalDraftErrorKey = key;
            if (anh === image) refreshClinicalDraft();
          }
        } finally {
          if (clinicalDraftPending === pendingKey) clinicalDraftPending = null;
        }
      }, delayMs);
    };
    // Descriptor-rule O-RADS fills the select until the physician picks one; a stale calculated value is cleared.
    const applyCalculatedOrads = (image, value, meta = null) => {
      image._calculatedOrads = value;
      image._calculatedOradsMeta = meta;
      if (image.oradsEdited || image.review || (image.orads && !image._autoFilledOrads) || (image.orads || "") === value) {
        if (anh === image) renderOradsReference(image);
        return;
      }
      image.orads = value;
      image._autoFilledOrads = Boolean(value);
      if (anh !== image) return;
      const select = $("#oradsScore");
      select.value = value;
      select.dispatchEvent(new CustomEvent("change", { detail: { source: "ai_suggested_autofill", system: true } }));
      renderOradsReference(image);
    };
    function syncEchoChips() {
      const selected = new Set(echoFeaturesOf(anh));
      // Composition implied by the IOTA class is shown, not stored, so it never repeats the morphology.
      const iota = anh?.morphology || "";
      const implied = !iota ? null : iota === "Khối u đặc" ? "Dạng đặc" : iota.includes("đặc") ? "Hỗn hợp" : "Dạng nang";
      $$(".clinical-morphology-chips [data-chip]").forEach((button) => {
        const on = selected.has(button.dataset.chip);
        button.setAttribute("aria-pressed", String(on));
        button.classList.toggle("selected", on || button.dataset.chip === implied);
        button.title = !on && button.dataset.chip === implied ? "Suy ra từ hình thái IOTA" : "";
      });
      const field = $("#morphologyField");
      if (field) field.hidden = echoFeaturesOf(anh).every((tag) => tag.length <= 30);
    }
    // Re-runs the draft for the current image with its last measured values (O-RADS changes skip re-measuring).
    const refreshClinicalDraft = () => {
      if (lastAutoFillArgs?.image === anh) autoFillMorphology(...lastAutoFillArgs.args);
      else if (anh?.measurements) displayMeasurements(anh.measurements);
    };
    const autoFillMorphology = (m, d1, d2, area) => {
      lastAutoFillArgs = { image: anh, args: [m, d1, d2, area] };
      const notes = $("#notes");
      if (!notes || !anh || !m || m._pending || document.activeElement === notes) return;
      if (!canEditCanvas() || state.busy || selecting || anh.review || anh.disposition === "EXCLUDED") return;
      const regions = anh.regionCount ?? 0;
      const scale = resolvedScale(m, anh);
      const canMeasureMm = scale.trusted || scale.provisional;
      // Calipers that feed the ovary volume measure the ovary, so the lesion size then comes from the mask.
      const round1 = (value) => Math.round(value * 10) / 10;
      const maskD1Mm = scale.trusted ? m.max_diameter_mm
        : scale.provisional && Number.isFinite(m.max_diameter_px) ? m.max_diameter_px * scale.spacing : null;
      const maskD2Mm = scale.trusted ? m.ortho_diameter_mm
        : scale.provisional && Number.isFinite(m.ortho_diameter_px) ? m.ortho_diameter_px * scale.spacing : null;
      const lesion = anh._caliperIsOvary ? [maskD1Mm, maskD2Mm] : [d1, d2];
      const sizes = canMeasureMm && (regions > 0 || (anh.manualCalipers?.length && !anh._caliperIsOvary))
        ? lesion.filter((value) => Number.isFinite(value) && value > 0).map(round1) : [];
      const follicles = follicleMarksSummary(anh, m);
      const echoFeatures = echoFeaturesOf(anh);
      const physicianPcom = anh.morphologyEdited === true &&
        echoFeatures.some(feature => feature.toLocaleLowerCase("vi") === "hình thái buồng trứng đa nang");
      const findings = {
        d1_mm: sizes[0], d2_mm: sizes[1],
        iota: anh.morphology || undefined,
        orads: anh.orads || undefined,
        echo_features: echoFeatures,
        ovary_dims_mm: anh._ovaryVolume?.dims,
        ovary_volume_ml: anh._ovaryVolume?.ml,
        // Confirmed marks describe follicles on this slice, never an entire-ovary PCOM count.
        region_count: follicles.count > 0 ? undefined : regions,
        follicle_count: follicles.count > 0 ? follicles.count : undefined,
        follicles_2_9mm: follicles.count > 0 && canMeasureMm ? follicles.inRange ?? undefined : undefined,
        physician_pcom_confirmed: physicianPcom || undefined,
        manual_review: Boolean(anh.manualReview),
      };
      const key = JSON.stringify(findings);
      if (anh._clinicalDraft?.key !== key) {
        const stale = Boolean(anh.autoNotesDesc && anh.notes?.includes(anh.autoNotesDesc));
        const failed = anh._clinicalDraftErrorKey === key;
        showClinicalDraftNotice(failed
          ? stale ? "Bản nháp lỗi thời. Không tạo được bản mới; hãy cập nhật nhận định." : "Không tạo được bản nháp. Bạn vẫn có thể nhập nhận định."
          : stale ? "Bản nháp lỗi thời. Đang cập nhật theo dữ liệu mới." : "");
        const autoStartup = !anh._clinicalDraft && !anh.iotaEdited && !anh.oradsEdited && !anh.morphologyEdited;
        if (!failed) scheduleClinicalDraft(anh, key, findings, autoStartup ? 0 : 600);
        return;
      }
      showClinicalDraftNotice(anh._clinicalDraft.fallback ? "Dùng mẫu nhận định từ dữ liệu đã ghi. Vui lòng rà soát." : "");
      const text = anh._clinicalDraft.text;
      const next = mergeAutoDraft(anh.notes || "", anh.autoNotesDesc, text, anh.autoVolumeNote);
      if (next === null) return;
      anh.autoNotesDesc = text || null;
      if (next === (anh.notes || "")) return;
      notes.value = next;
      // CustomEvent: a plain Event drops `detail`, which would mark the auto-draft as a doctor edit.
      notes.dispatchEvent(new CustomEvent("input", { bubbles: true, detail: { system: true } }));
    };
    function currentImageDiameters(image, measurements) {
      const scale = resolvedScale(measurements, image);
      const physical = scale.trusted || scale.provisional;
      const manual = image?.manualCalipers ?? [];
      const spacing = scale.spacing;
      const autoD1 = scale.trusted ? measurements?.max_diameter_mm
        : scale.provisional && Number.isFinite(measurements?.max_diameter_px) ? measurements.max_diameter_px * spacing
        : measurements?.max_diameter_px;
      const autoD2 = scale.trusted ? measurements?.ortho_diameter_mm
        : scale.provisional && Number.isFinite(measurements?.ortho_diameter_px) ? measurements.ortho_diameter_px * spacing
        : measurements?.ortho_diameter_px;
      const values = [
        ["D1", autoD1],
        ["D2", autoD2],
      ].map(([label, automatic]) => {
        const caliper = manual.find(item => item.label === label);
        return caliper ? measuredCaliperLength(caliper, physical, spacing) : manual.length ? null : automatic;
      });
      return { physical, trusted: scale.trusted, provisional: scale.provisional, spacing, d1Num: values[0], d2Num: values[1] };
    }
    function updateAssessmentSummary() {
      const list = $("#assessmentSummaryList");
      const follicles = reviewedFollicleCountDisplay(anh, anh?.measurements);
      const working = follicleMarksSummary(anh, anh?.measurements);
      const { physical, trusted, provisional, d1Num, d2Num } = currentImageDiameters(anh, anh?.measurements);
      const hasMask = anh?.mask?.some(Boolean);
      const unit = physical ? "mm" : "px";
      const size = hasMask || anh?.manualCalipers?.length
        ? [["D1", d1Num], ["D2", d2Num]]
          .filter(([, value]) => Number.isFinite(value) && value > 0)
          .map(([label, value]) => `${label} ${value.toFixed(physical ? 1 : 0).replace(".", ",")} ${unit}`).join(" × ")
        : "";
      const ownerTag = anh?.manualCalipers?.length ? "caliper bác sĩ" : anh?.userEdited || anh?.manualReview ? "mask bác sĩ" : "";
      const scaleTag = provisional ? "thước AI ước tính · chờ xác nhận" : "";
      const sourceParts = [ownerTag, scaleTag].filter(Boolean);
      const sizeSource = sourceParts.length ? ` (${sourceParts.join(" · ")})` : "";
      const regionCount = anh?.regionCount ?? 0;
      const follicleText = follicles.available ? `${follicles.count} · bác sĩ đã xác nhận`
        : working.count ? `${working.count} · ${working.source}` : "";
      const ufFollicle = !follicleText
        ? (anh?.prediction?.unified_findings?.tier_2_anatomy_physiology?.structures || [])
            .find((item) => item?.code === "follicle" && item?.details?.count > 0)
        : null;
      const coexistingFollicleText = ufFollicle
        ? `${ufFollicle.details.count} · gợi ý đi kèm`
        : "";
      // Rows without data are omitted rather than shown as "missing".
      const rows = !anh ? [] : [
        ["Kích thước", size && size + sizeSource],
        ["Vùng phân đoạn", hasMask ? (regionCount ? String(regionCount) : "Có") : "Không có"],
        ["Số nang trên ảnh", follicleText],
        ["Nang noãn đi kèm", coexistingFollicleText],
      ].filter(([, value]) => value);
      const html = rows.map(([label, value]) => `<div><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`).join("");
      if (list.dataset.html !== html) {
        list.dataset.html = html;
        list.innerHTML = html;
      }
      const pcomRule = $("#pcomSectionRule");
      pcomRule.hidden = !anh || anh.disposition === "EXCLUDED" || anh.review?.disposition === "EXCLUDED" ||
        (!follicles.available && working.count === 0);
      const pcomEligible = $("#pcomSectionEligible");
      const count = follicles.inRange === "—" ? null : Number(follicles.inRange);
      const canConfirm = !pcomRule.hidden && count !== null && hasRole("DOCTOR");
      const imageId = anh?.image_id ?? "";
      if (!canConfirm || pcomEligible.dataset.imageId !== imageId) pcomEligible.checked = false;
      pcomEligible.dataset.imageId = imageId;
      pcomEligible.disabled = !canConfirm;
      pcomEligible.closest("label").hidden = !canConfirm;
      let pcomMessage = "";
      if (!pcomRule.hidden) {
        if (count === null) {
          pcomMessage = trusted ? "PCOM theo mặt cắt: cần lưu số đếm nang 2–9 mm đã xác nhận."
            : "PCOM theo mặt cắt: cần hiệu chuẩn mm để đếm nang 2–9 mm.";
        } else if (!pcomEligible.checked) {
          pcomMessage = "PCOM theo mặt cắt: cần bác sĩ xác nhận điều kiện áp dụng.";
        } else {
          const status = count >= 10 ? "Đạt ngưỡng" : "Dưới ngưỡng";
          pcomMessage = `${status} đếm PCOM theo mặt cắt: ${count} nang 2–9 mm đã xác nhận (ngưỡng ≥10).`;
        }
      }
      const pcomStatus = $("#pcomSectionStatus");
      if (pcomStatus.textContent !== pcomMessage) pcomStatus.textContent = pcomMessage;
      const badgeEl = $("#calibrationBadge");
      badgeEl.hidden = !physical;
      badgeEl.textContent = trusted
        ? `mm · ${anh.measurements?.calibration_source === "DICOM" ? "DICOM" : "hiệu chuẩn thủ công"}`
        : provisional ? "mm · thước AI (chờ xác nhận)" : "";
    }
    $("#pcomSectionEligible").addEventListener("change", updateAssessmentSummary, events);
    const displayMeasurements = (m) => {
      if (!m) return;
      const { physical, trusted, provisional, spacing: scaleSpacing, d1Num, d2Num } = currentImageDiameters(anh, m);
      const areaNum = trusted ? m.total_area_cm2
        : provisional && Number.isFinite(m.total_area_px) && Number.isFinite(scaleSpacing)
          ? m.total_area_px * (scaleSpacing ** 2) / 100
          : m.total_area_px;
      anh.regionCount = anh.mask ? components(anh.mask).length : 0;
      updateImageStatusBadge();
      const marks = anh.manualFollicles ?? [];
      const saved = savedFollicleMarks(anh);
      const working = follicleMarksSummary(anh, m);
      // Confirmed marks keep the spacing saved with them; working marks use the current trusted or provisional calibration.
      const spacing = saved ? saved.pixel_spacing_mm : working.spacing;
      const calibratedFollicles = (saved ? hasTrustedCalibrationSource(saved.calibration_source) : true) &&
        Number.isFinite(spacing) && spacing > 0;
      const diameters = working.diametersPx;
      const inRange = (px) => calibratedFollicles && px * spacing >= 2 && px * spacing <= 9;
      const follicleDisplay = reviewedFollicleCountDisplay(anh, m);
      $("#btnToggleFollicles").hidden = marks.length === 0;
      $("#confirmFollicleMarks").checked = anh.confirmFollicles === true;
      $("#follicleEditStatus").textContent = follicleDisplay.available ? "Bác sĩ đã xác nhận"
        : anh.confirmFollicles ? "Sẽ xác nhận khi lưu đánh giá"
          : marks.length ? working.source : "";

      const fPanelTotal = $("#folliclePanelTotal");
      const fPanelRange = $("#folliclePanelRange");
      const rangeText = follicleDisplay.available ? (calibratedFollicles ? follicleDisplay.inRange : "—")
        : marks.length && calibratedFollicles
          ? (working.provisionalScale ? `${working.inRange} · thước AI` : String(working.inRange))
          : "—";
      if (fPanelTotal) fPanelTotal.textContent = follicleDisplay.available ? follicleDisplay.count
        : marks.length ? `${marks.length} · ${working.source}` : "—";
      if (fPanelRange) {
        fPanelRange.textContent = rangeText;
        fPanelRange.title = marks.length && !calibratedFollicles
          ? "Cần tỷ lệ mm của ảnh (DICOM hoặc hiệu chuẩn)"
          : working.provisionalScale ? "Ước tính từ thước đo tự động trên ảnh · chờ bác sĩ xác nhận" : "";
      }
      const folCalBtn = $("#follicleCalibrate");
      folCalBtn.hidden = !(marks.length && (!calibratedFollicles || working.provisionalScale) && canCalibrate());
      folCalBtn.textContent = working.provisionalScale
        ? "Xác nhận / hiệu chuẩn lại mm"
        : "Hiệu chuẩn mm để đếm nang 2–9 mm";

      const fTbody = $("#follicleTableBody");
      if (fTbody) {
        if (marks.length === 0) {
          fTbody.innerHTML = `<tr><td colspan="4" style="text-align:center;padding:4px;">${esc(follicleDisplay.available ? follicleDisplay.empty : "—")}</td></tr>`;
        } else {
          fTbody.innerHTML = diameters.map((px, index) => {
            const diam = calibratedFollicles ? `${(px * spacing).toFixed(1)} mm` : `${px.toFixed(0)} px`;
            return `<tr style="border-bottom:1px solid rgba(255,255,255,0.05);">
              <td style="padding:2px 4px;font-weight:bold;color:#ffd166;">Nang ${index + 1}</td>
              <td style="padding:2px 4px;">${diam}</td>
              <td style="padding:2px 4px;">${!calibratedFollicles ? "—" : inRange(px) ? "Có" : "Không"}</td>
              <td><button type="button" class="btn small" data-follicle-edit="${index}">Đặt lại</button>
                <button type="button" class="btn small" data-follicle-delete="${index}">Xóa</button></td>
            </tr>`;
          }).join("");
        }
      }
      syncToolButtons();
      updateAccessibleImageSummary(m);
      updateViewerWarnings();
      renderOvaryVolume();
      autoFillMorphology(m, d1Num, d2Num, areaNum);
      updateAssessmentSummary();
    };
    const itemAxisMm = (item, nhan) => {
      const scale = resolvedScale(item?.measurements, item);
      if (!scale.trusted && !scale.provisional) return null;
      const caliper = item.manualCalipers?.find((value) => value.label === nhan);
      if (caliper) {
        const value = measuredCaliperLength(caliper, true, scale.spacing);
        return Number.isFinite(value) && value > 0 ? { mm: value, estimated: scale.provisional, fromMask: false } : null;
      }
      if (item.manualCalipers?.length) return null;
      const meas = item.measurements || item.prediction?.measurements;
      if (!meas) return null;
      const rawMm = scale.trusted ? (nhan === "D1" ? meas.max_diameter_mm : meas.ortho_diameter_mm) : null;
      const rawPx = nhan === "D1" ? meas.max_diameter_px : meas.ortho_diameter_px;
      const mm = Number.isFinite(rawMm) && rawMm > 0 ? rawMm
        : Number.isFinite(rawPx) && rawPx > 0 ? rawPx * scale.spacing : null;
      return Number.isFinite(mm) && mm > 0 ? { mm, estimated: true, fromMask: true } : null;
    };
    const renderOvaryVolume = () => {
      const select = $("#ovaryVolumeD3"), result = $("#ovaryVolumeResult");
      if (!select || !anh) return;
      const sameSide = c.images.filter((item) => item !== anh && item.laterality === anh.laterality);
      const pairOf = (item) => {
        const d1 = itemAxisMm(item, "D1"), d2 = itemAxisMm(item, "D2");
        return d1 && d2 ? { d1: d1.mm, d2: d2.mm, estimated: d1.estimated || d2.estimated, fromMask: d1.fromMask || d2.fromMask } : null;
      };
      // The image carrying D1+D2 is the longitudinal view; a same-side image with only its D1 gives D3.
      // When the current image has only D1, it is the transverse view of a same-side D1+D2 image.
      const ownPair = pairOf(anh), ownD1 = itemAxisMm(anh, "D1");
      const candidates = ownPair
        ? sameSide.map((item) => {
            const d3 = itemAxisMm(item, "D1");
            return d3 ? { item, ...ownPair, longitudinal: anh, d3: d3.mm, estimated: ownPair.estimated || d3.estimated, fromMask: ownPair.fromMask || d3.fromMask } : null;
          }).filter(Boolean)
        : ownD1 == null ? []
        : sameSide.map((item) => {
            const pair = pairOf(item);
            return pair ? { item, ...pair, longitudinal: item, d3: ownD1.mm, estimated: pair.estimated || ownD1.estimated, fromMask: pair.fromMask || ownD1.fromMask } : null;
          }).filter(Boolean);
      select.innerHTML = '<option value="">-- Chọn ảnh ghép đôi --</option>' + candidates
        .map(({ item, d1, d2, d3 }) => `<option value="${esc(item.image_id)}">Ảnh ${c.images.indexOf(item) + 1} · ${ownPair ? `D3 ${d3.toFixed(1)}` : `D1 ${d1.toFixed(1)} × D2 ${d2.toFixed(1)}`} mm</option>`)
        .join("");
      // Max 2 images per side, so the same-side candidate is unambiguous; doctor can still change it.
      select.value = candidates.some((value) => value.item.image_id === ovaryVolumeD3Id) ? ovaryVolumeD3Id : (candidates[0]?.item.image_id ?? "");
      select.onchange = () => { ovaryVolumeD3Id = select.value || null; renderOvaryVolume(); };
      select.closest("label").hidden = candidates.length < 2;
      const chosen = candidates.find((value) => value.item.image_id === select.value);
      const d1 = chosen?.d1, d2 = chosen?.d2;
      // Prolate ellipsoid V = pi/6 * D1 * D2 * D3, mm^3 -> mL.
      const volume = chosen ? (Math.PI / 6) * d1 * d2 * chosen.d3 / 1000 : null;
      const ownScale = resolvedScale(anh.measurements, anh);
      const hasAnyScale = ownScale.trusted || ownScale.provisional;
      result.textContent = volume != null
        ? `V = π/6 × ${d1.toFixed(1)} × ${d2.toFixed(1)} × ${chosen.d3.toFixed(1)} mm ≈ ${volume.toFixed(2)} mL${chosen.estimated ? " (AI ước tính · chờ bác sĩ xác nhận)" : ""}`
        : "—";
      $("#ovaryVolumeHint").textContent = volume != null
        ? (chosen.estimated ? "Ước tính từ mask AI / thước đo tự động; đặt caliper hoặc hiệu chuẩn để xác nhận chính thức." : "")
        : !hasAnyScale ? "Cần tỷ lệ mm của ảnh (DICOM hoặc hiệu chuẩn)."
        : !ownPair && ownD1 == null ? "Đặt caliper D1, D2 lên buồng trứng ở mặt cắt dọc."
        : ownPair ? "Cần ảnh mặt cắt ngang cùng bên có caliper D1."
        : "Cần D2 trên ảnh này hoặc ảnh mặt cắt dọc cùng bên có D1, D2.";
      // The validated volume belongs to the longitudinal (D1+D2) image of the pair, so it is stated once per side.
      const round1 = (value) => Math.round(value * 10) / 10;
      const ovary = volume == null ? null
        : { dims: [d1, d2, chosen.d3].map(round1), ml: round1(volume), sameSide: chosen.item.image_id };
      const owner = ovary ? chosen.longitudinal : ownPair && !ownPair.fromMask ? anh : null;
      const manualCalipersUsed = Boolean(ovary && !chosen.fromMask);
      anh._caliperIsOvary = manualCalipersUsed;
      if (manualCalipersUsed) chosen.longitudinal._caliperIsOvary = chosen.item._caliperIsOvary = true;
      if (owner && JSON.stringify(owner._ovaryVolume ?? null) !== JSON.stringify(ovary)) {
        owner._ovaryVolume = ovary;
        refreshClinicalDraft();
      }
    };
    const sendPendingRegionCaliper = async () => {
      const pending = pendingRegionCaliperRequest;
      const retryButton = $("#regionCaliperRetry");
      if (!pending || pending.sending) return;
      pending.sending = true;
      retryButton.disabled = true;
      $("#regionCaliperStatus").textContent = `Đang lưu ${pending.payload.label} theo vùng ${pending.payload.region_id.slice(0, 8)}…`;
      try {
        const phanHoi = await request(pending.endpoint, {
          method: "POST",
          body: pending.payload,
          signal: abort.signal,
        });
        if (phanHoi.current === false) {
          if (pendingRegionCaliperRequest !== pending) return;
          pendingRegionCaliperRequest = null;
          retryButton.hidden = true;
          retryButton.disabled = false;
          if (activeRegionContext) {
            $("#regionCaliperStatus").textContent =
              "Caliper này không còn hiện hành. Đang tải lại D1/D2 mới nhất; hãy kiểm tra trước khi tiếp tục.";
            loadRegionCalipers(activeRegionContext);
          } else {
            $("#regionCaliperStatus").textContent =
              phanHoi.stale_reason || "Caliper này không còn hiện hành; hãy tải lại vùng trước khi tiếp tục.";
          }
          return;
        }
        if (pendingRegionCaliperRequest !== pending) return;
        pendingRegionCaliperRequest = null;
        retryButton.hidden = true;
        retryButton.disabled = false;
        const isActive = activeRegionContext &&
          activeRegionContext.assignmentRequestId === phanHoi.assignment_request_id &&
          activeRegionContext.regionId === phanHoi.region_id &&
          anh?.image_id === pending.imageId;
        if (isActive) {
          anh.regionCalipers ??= {};
          anh.regionCalipers[phanHoi.label] = phanHoi;
          schedule();
          loadRegionCalipers(activeRegionContext);
        }
        $("#regionCaliperStatus").textContent = phanHoi.diameter_mm == null
          ? `${phanHoi.label} đã lưu: ${Number(phanHoi.diameter_px).toFixed(1)} px`
          : `${phanHoi.label} đã lưu: ${Number(phanHoi.diameter_mm).toFixed(1)} mm`;
      } catch (error) {
        if (error?.name === "AbortError" && disposed) return;
        if (pendingRegionCaliperRequest === pending) {
          pending.sending = false;
          retryButton.hidden = false;
          retryButton.disabled = false;
          $("#regionCaliperStatus").textContent = `${error?.message || "Không lưu được caliper."} Dùng nút thử lại để gửi cùng request ID.`;
          if (error?.status === 409) {
            pendingRegionCaliperRequest = null;
            retryButton.hidden = true;
            if (activeRegionContext) loadRegionCalipers(activeRegionContext);
          }
        }
      }
    };
    $("#regionCaliperRetry").addEventListener("click", sendPendingRegionCaliper, events);
    const saveSelectedRegionCaliper = (nhan, points) => {
      const selected = activeRegionContext;
      if (!selected || !canEditRegion()) {
        toast("Chọn một vùng đã xác nhận và có lease bác sĩ trước khi đo.", true);
        return;
      }
      if (pendingRegionCaliperRequest) {
        toast("Có caliper chưa được xác nhận bởi máy chủ. Thử lưu lại request đó trước.", true);
        return;
      }
      const current = anh.regionCalipers?.[nhan];
      const payload = {
        request_id: crypto.randomUUID(),
        expected_revision: current?.measurement_revision || 0,
        assignment_request_id: selected.assignmentRequestId,
        review_id: selected.reviewId,
        region_id: selected.regionId,
        mask_sha256: selected.maskSha256,
        label: nhan,
        points,
        coordinate_space: "decoded-source-image",
        lease_token: state.editing?.leaseToken,
        page_instance_id: state.editing?.pageInstanceId,
      };
      const endpoint = `/api/cases/${encodeURIComponent(selected.studyId)}/images/${encodeURIComponent(selected.imageId)}/regions/${encodeURIComponent(selected.regionId)}/calipers`;
      pendingRegionCaliperRequest = { payload, endpoint, studyId: selected.studyId, imageId: selected.imageId, sending: false };
      void sendPendingRegionCaliper();
    };
    const measure = () => {
      clearTimeout(timer);
      const current = ++serial;
      let hasPixels = false;
      if (anh.mask) {
        for (let idx = 0; idx < anh.mask.length; idx++) {
          if (anh.mask[idx]) {
            hasPixels = true;
            break;
          }
        }
      }
      if (!hasPixels) {
        const emptyMeas = {
          max_diameter_px: null,
          ortho_diameter_px: null,
          total_area_px: null,
          max_diameter_mm: null,
          ortho_diameter_mm: null,
          total_area_cm2: null,
          calibrated: Boolean(anh.measurements?.calibrated),
          calibration_source: anh.measurements?.calibration_source,
          pixel_spacing_mm: anh.measurements?.pixel_spacing_mm ?? anh.pixel_spacing_mm,
          follicles: { count: 0, count_in_range: anh.measurements?.calibrated ? 0 : null, items: [] },
        };
        anh.measurements = emptyMeas;
        displayMeasurements(emptyMeas);
      } else {
        // UAT-07: Immediately clear stale physical (mm/cm²) measurements while API
        // request is in-flight so old values are never shown after a mask change.
        const wasCalibrated = Boolean(anh.measurements?.calibrated);
        const calSource = anh.measurements?.calibration_source;
        const interimMeas = {
          max_diameter_px: null,
          ortho_diameter_px: null,
          total_area_px: null,
          max_diameter_mm: null,
          ortho_diameter_mm: null,
          total_area_cm2: null,
          calibrated: wasCalibrated,
          calibration_source: calSource,
          pixel_spacing_mm: anh.measurements?.pixel_spacing_mm ?? anh.pixel_spacing_mm,
          follicles: { count: 0, count_in_range: anh.measurements?.calibrated ? 0 : null, items: [] },
          _pending: true,
        };
        anh.measurements = interimMeas;
        updateAccessibleImageSummary(interimMeas);
      }
      timer = setTimeout(async () => {
        if (current !== serial || disposed) return;
        worker.postMessage({ mask: anh.mask, box, serial: current });
        if (anh.image_id) {
          measurementQueue.submit(async () => {
          if (current !== serial || disposed) return;
          try {
            const m = await request(
              "/api/images/" +
                encodeURIComponent(anh.image_id) +
                "/measurements",
              {
                method: "POST",
                body: { rle_mask: encode(anh.mask) },
                signal: abort.signal,
              },
            );
            if (current === serial) {
              anh.measurements = m;
              displayMeasurements(m);
              schedule();
            }
          } catch (e) {
            if (e.name !== "AbortError" && current === serial && !disposed) {
              $("#draftStatus").textContent =
                "Chưa cập nhật được số đo máy chủ.";
              if (current === serial) {
                const fallbackMeas = unavailableMeasurements(anh.measurements, anh.pixel_spacing_mm);
                anh.measurements = fallbackMeas;
                displayMeasurements(fallbackMeas);
                schedule();
              }
            }
          }
          });
        }
      }, 180);
    };
    worker.onmessage = ({ data: m }) => {
      if (m.serial !== serial) return;
      anh.workerMeas = m;
      if (m.area === 0) {
        const emptyMeas = {
          max_diameter_px: 0,
          ortho_diameter_px: 0,
          total_area_px: 0,
          max_diameter_mm: anh.measurements?.calibrated ? 0 : null,
          ortho_diameter_mm: anh.measurements?.calibrated ? 0 : null,
          total_area_cm2: anh.measurements?.calibrated ? 0 : null,
          calibrated: Boolean(anh.measurements?.calibrated),
          calibration_source: anh.measurements?.calibration_source,
          pixel_spacing_mm: anh.measurements?.pixel_spacing_mm ?? anh.pixel_spacing_mm,
          follicles: { count: 0, count_in_range: anh.measurements?.calibrated ? 0 : null, items: [] },
        };
        anh.measurements = emptyMeas;
        displayMeasurements(emptyMeas);
      }
      anh.seen = true;
      $("[data-action=save-review]").disabled =
        readonly || state.busy || !c.images.every((i) => i.seen);

      updateViewerWarnings();
    };
    const lichSu = () => {
      const html = (anh?.history || []).map((_, i) => `<li>Thao tác ${i + 1}</li>`).join("");
      $("#historyList").innerHTML = html;
      $("#historyList").closest("details").hidden = !html;
    };
    const beforeEdit = () => {
      // Only explain the reset when a selected region (and its calipers) was actually dropped.
      $("#regionCaliperStatus").textContent = activeRegionContext ? "Mask đã thay đổi; chọn lại vùng sau khi lưu." : "";
      activeRegionContext = null;
      if (anh) anh.regionCalipers = {};
      loadRegionCalipers(null);
      regionReviewUI.setContext({
        studyId: c.study_id,
        imageId: anh?.image_id ?? null,
        reviewId: anh?.review?.review_id ?? null,
        reviewRevision: c.review_revision ?? 0,
        maskMatchesReview: false,
        canEdit: hasRole("DOCTOR") && canEditCanvas(),
        leaseToken: state.editing?.leaseToken ?? null,
        pageInstanceId: state.editing?.pageInstanceId ?? null,
      });
      anh.history ??= [];
      anh.redo ??= [];
      anh.history.push(encode(anh.mask));
      if (anh.history.length > 50) anh.history.shift();
      anh.redo = [];
      tracker.startStroke(anh.image_id);
    };
    const changed = ({
      refreshMeasurements = true,
      persistDraft = true,
      system = false,
      toolName = tool,
      changedPixels = 0,
      candidateParameters = null,
      candidateProvenance = null,
    } = {}) => {
      if (!system) {
        tracker.commitEdit(anh.image_id, {
          tool: toolName,
          changed_pixels: changedPixels,
          candidate_parameters: candidateParameters,
          candidate_provenance: candidateProvenance,
        });
      }
      root.dispatchEvent(new CustomEvent("ova:mask-changed"));
      if (persistDraft && !system) {
        saveDraft();
        saveMaskDraft(c, anh);
      }
      syncClinicalInputs();
      syncContentWarning();
      if (!system) {
        $("#draftStatus").textContent = persistDraft
          ? state.online
            ? "Bản nháp đã lưu trên thiết bị"
            : "Chưa đồng bộ – bản nháp trên thiết bị"
          : "Chưa lưu rà soát";
        anh.userEdited = true;
        if (c.report_status === "REVIEWED") c.report_status = "PENDING_RECONFIRMATION";
      }
      updateImageStatusBadge();
      lichSu();
      if (refreshMeasurements) measure();
    };
    const canApplyResearchCandidate = () =>
      canEditRegion() && Boolean(anh?.prediction?.prediction_id);
    const researchCandidateUI = bindResearchCandidate(root, {
      getContext: () => ({
        studyId: c.study_id ?? null,
        imageId: anh?.image_id ?? null,
        predictionId: anh?.prediction?.prediction_id ?? null,
        side: state.side ?? null,
        currentMask: anh?.mask ?? null,
        aiMask: anh?.aiMask ?? null,
        sourceCanvas: nguon,
      }),
      canEdit: canApplyResearchCandidate,
      signal: abort.signal,
      onApply: ({ mask: matNa, changedPixels, parameters, provenance }) => {
        if (
          !canApplyResearchCandidate() ||
          !(matNa instanceof Uint8Array) ||
          matNa.length !== 512 * 512
        ) return false;
        beforeEdit();
        anh.mask = matNa.slice();
        refreshMask();
        changed({
          toolName: "candidate_apply",
          changedPixels,
          candidateParameters: parameters,
          candidateProvenance: provenance,
        });
        return true;
      },
    });
    const regionReviewUI = rangBuocBanXemXetVung(root, {
      request,
      signal: abort.signal,
      getContext: () => ({
        studyId: c.study_id,
        imageId: anh?.image_id ?? null,
        reviewId: anh?.review?.review_id ?? null,
        reviewRevision: c.review_revision ?? 0,
        maskMatchesReview: Boolean(anh?.review?.verified_mask_rle) &&
          JSON.stringify(encode(anh.mask)) === JSON.stringify(anh.review.verified_mask_rle),
        canEdit: hasRole("DOCTOR") && state.editing?.caseId === c.study_id && state.editing.allowed,
        leaseToken: state.editing?.leaseToken ?? null,
        pageInstanceId: state.editing?.pageInstanceId ?? null,
      }),
      onSaved: (result) => {
        acknowledgeSavedReviewRevision(lease, c, {
          status: "saved",
          studyId: result.study_id,
          revision: result.review_revision,
        });
      },
      onSelectRegion: (selectedRegion) => {
        activeRegionContext = selectedRegion;
        if (anh) anh.regionCalipers = {};
        $("#regionCaliperStatus").textContent = `Đang tải phép đo cho vùng ${selectedRegion.regionId.slice(0, 8)}…`;
        loadRegionCalipers(selectedRegion);
        schedule();
      },
      onCandidates: (candidateSet) => {
        regionGroupsByIndex = new Map();
        regionHighlightCtx.clearRect(0, 0, 512, 512);
        highlightedRegionIndex = null;
        if (candidateSet == null) { schedule(); return true; }
        if (!anh?.mask || candidateSet.mask_sha256 == null) return false;
        const bySeed = new Map();
        for (const group of components(anh.mask)) {
          let seed = Infinity;
          for (const pixel of group) if (pixel < seed) seed = pixel;
          if (Number.isFinite(seed)) bySeed.set(seed, group);
        }
        for (const candidate of candidateSet.components) {
          const seed = candidate.seed_xy[1] * 512 + candidate.seed_xy[0];
          const group = bySeed.get(seed);
          if (!group || group.length !== candidate.pixel_count) return false;
          regionGroupsByIndex.set(candidate.component_index, group);
        }
        schedule();
        return true;
      },
      onHighlight: (componentIndex) => {
        highlightedRegionIndex = Number.isInteger(componentIndex) && regionGroupsByIndex.has(componentIndex)
          ? componentIndex
          : null;
        regionHighlightCtx.clearRect(0, 0, 512, 512);
        if (highlightedRegionIndex != null) {
          const diemAnh = regionHighlightCtx.createImageData(512, 512);
          for (const index of regionGroupsByIndex.get(highlightedRegionIndex)) {
            const offset = index * 4;
            diemAnh.data[offset] = 30;
            diemAnh.data[offset + 1] = 220;
            diemAnh.data[offset + 2] = 255;
            diemAnh.data[offset + 3] = 180;
          }
          regionHighlightCtx.putImageData(diemAnh, 0, 0);
        }
        if (canvas) canvas.dataset.highlightedRegion = highlightedRegionIndex == null ? "" : String(highlightedRegionIndex);
        schedule();
      },
    });
    window.addEventListener("ova:busy-changed", () => {
      const editable = canEditCanvas() && !state.busy && !selecting;
      regionReviewUI.setEditable(hasRole("DOCTOR") && editable);
    }, events);
    let renderCustomChips = () => {};
    const select = async (side, maAnh = null) => {
      if (draw || pan || state.busy || selectionActive) return;
      const item = maAnh
        ? c.images.find((i) => i.image_id === maAnh && i.laterality === side)
        : c.images.find((i) => i.laterality === side);
      if (!item) return toast("Ca chưa có ảnh bên này.", true);
      if (side === state.side && item.image_id === anh?.image_id) return;
      const previousImage = anh;
      const previousSide = state.side;
      if (tool === "caliper-calibrate") void act(toolBeforeCalibration);
      const version = ++selectionSerial;
      ++serial;
      clearTimeout(timer);
      ++comparisonSerial;
      selecting = true;
      selectionActive = true;
      syncToolButtons();
      syncImageSelectionControls();
      regionReviewUI.setContext(null);
      activeRegionContext = null;
      if (anh) anh.regionCalipers = {};
      $("#regionCaliperStatus").textContent = "";
      syncClinicalInputs();
      researchCandidateUI.resetForSide();
      polygon = [];
      pendingCaliper = null;
      caliperPreviewPoint = null;
      editingFollicleIndex = null;
      if (tool === "caliper-follicle") tool = "pan";
      let bitmap;
      let decodedSourceUrl = null;
      let sourceIsModel = item.sourceIsModel;
      try {
        let anhNguon = item.source;
        if (!anhNguon || sourceIsModel) {
          decodedSourceUrl = await protectedImage(
            "/api/images/" + encodeURIComponent(item.image_id) + "/source.png",
          );
          anhNguon = decodedSourceUrl;
          sourceIsModel = false;
        }
        bitmap = await imageSourceBitmap(anhNguon);
      } catch (error) {
        if (decodedSourceUrl) URL.revokeObjectURL(decodedSourceUrl);
        if (version === selectionSerial && !disposed) {
          selecting = false;
          selectionActive = false;
          updateImagePicker();
          syncClinicalInputs();
          syncToolButtons();
          syncImageSelectionControls();
        }
        if (!anh) throw error;
        if (error.name !== "AbortError") toast(error.message, true);
        return;
      }
      if (version !== selectionSerial || disposed) {
        bitmap.close();
        if (decodedSourceUrl) URL.revokeObjectURL(decodedSourceUrl);
        if (version === selectionSerial) {
          selecting = false;
          selectionActive = false;
          syncClinicalInputs();
          syncToolButtons();
          syncImageSelectionControls();
        }
        return;
      }
      const imageSelect = $("#viewerImageSelect");
      try {
        anh = item;
        showClinicalDraftNotice("");
        ++viewerPreprocessSequence;
        caliperDenoise = false;
        $("#caliperDenoiseToggle").checked = false;
        anh.manualCalipers ??= Array.isArray(anh.review?.hitl_feedback?.manual_calipers)
          ? anh.review.hitl_feedback.manual_calipers.map((caliper) => ({ label: caliper.label, points: caliper.points }))
          : [];
        state.side = side;
        try {
          const k = "ova.side." + (state.user?.id || "") + "." + c.study_id;
          sessionStorage.setItem(k, side);
        } catch {}
        regionReviewUI.setContext({
          studyId: c.study_id,
          imageId: anh.image_id,
          reviewId: anh.review?.review_id ?? null,
          reviewRevision: c.review_revision ?? 0,
          maskMatchesReview: Boolean(anh.review?.verified_mask_rle) &&
            JSON.stringify(encode(anh.mask)) === JSON.stringify(anh.review.verified_mask_rle),
          canEdit: hasRole("DOCTOR") && state.editing?.caseId === c.study_id && state.editing.allowed,
          leaseToken: state.editing?.leaseToken ?? null,
          pageInstanceId: state.editing?.pageInstanceId ?? null,
        });
        updateImagePicker();
        researchCandidateUI.resetForSide();
        sourceCtx.clearRect(0, 0, 512, 512);
        const dims = anh.dimensions || [
          anh.width || bitmap.width,
          anh.height || bitmap.height,
        ];
        box = letterbox(dims[0], dims[1]);
        if (sourceIsModel) sourceCtx.drawImage(bitmap, 0, 0, 512, 512);
        else
          sourceCtx.drawImage(bitmap, box.left, box.top, box.width, box.height);
        anh.seen = true;
        tracker.track(anh.image_id, "PREDICTION_VIEWED");
      } catch (error) {
        if (version === selectionSerial && !disposed) {
          selecting = false;
          selectionActive = false;
          anh = null;
          renderClassification();
          lichSu();
          $("#viewerWarnings").replaceChildren();
          delete $("#viewerWarnings").dataset.html;
          state.side = previousSide;
          activeRegionContext = null;
          regionReviewUI.setContext(null);
          regionReviewUI.setEditable(false);
          sourceCtx.clearRect(0, 0, 512, 512);
          maskCtx.clearRect(0, 0, 512, 512);
          outlineCtx.clearRect(0, 0, 512, 512);
          regionHighlightCtx.clearRect(0, 0, 512, 512);
          $("#secondPane").hidden = true;
          $("#sideLabel").textContent = "Ảnh chưa hiển thị";
          $("#viewerImageSummary").textContent = "Không hiển thị được ảnh. Chọn lại ảnh để thử.";
          const imageSelect = $("#viewerImageSelect");
          if (imageSelect) {
            imageSelect.value = previousImage?.image_id ?? "";
            imageSelect.disabled = state.busy;
          }
          syncClinicalInputs();
          syncToolButtons();
          syncImageSelectionControls();
          for (const currentSide of ["L", "R"])
            $(`[data-action=side-${currentSide}]`).classList.toggle("primary", currentSide === previousSide);
        }
        throw error;
      } finally {
        bitmap.close();
        if (decodedSourceUrl) URL.revokeObjectURL(decodedSourceUrl);
      }
      anh.mask ??= new Uint8Array(262144);
      anh.aiMask ??= anh.mask.slice();
      if (anh.manualFollicles == null) setAiFollicles(anh, anh.prediction?.measurements, box);
      $("#sideLabel").textContent =
        `Buồng trứng ${side === "L" ? "trái" : "phải"} · giữ Space xem ảnh gốc`;
      renderClassification();
      $("#notes").value = anh.notes || "";
      // The description now lives in notes; an unsaved system draft left in the old field is dropped,
      // unless it was explicitly generated by AI as structured echo chips for doctor review.
      if (!anh.review && !anh.morphologyEdited && !anh._autoFilledEcho && anh.morphologyDesc === anh.autoMorphologyDesc) anh.morphologyDesc = "";
      $("#morphology").value = anh.morphologyDesc || "";
      syncEchoChips();
      renderCustomChips();
      if ($("#iotaMorphology")) $("#iotaMorphology").value = anh.morphology || "";
      if ($("#oradsScore")) $("#oradsScore").value = anh.orads || "";
      if (anh.prediction?.prediction_id) {
        triggerAutoAssessment(anh);
      }
      selecting = false;
      selectionActive = false;
      if (imageSelect) imageSelect.disabled = state.busy;
      syncClinicalInputs();
      syncToolButtons();
      syncImageSelectionControls();
      updateImageStatusBadge();
      for (const s of ["L", "R"])
        $(`[data-action=side-${s}]`).classList.toggle("primary", s === side);
      $("[data-action=save-review]").disabled =
        readonly || state.busy || !c.images.every((i) => i.seen);
      syncContentWarning();
      refreshMask();
      fit();
      lichSu();
      if (!anh.measurements && anh.prediction?.measurements && !anh.userEdited) {
        anh.measurements = anh.prediction.measurements;
        displayMeasurements(anh.measurements);
      }
      measure();
      if (comparison && compareKind !== "original")
        await setComparison(compareKind);
    };
    const paint = (p, q = p) => {
      const radius = brush / 2;
      const steps = Math.max(1, Math.ceil(Math.hypot(p.x - q.x, p.y - q.y)));
      for (let step = 0; step <= steps; step++) {
        const cx = q.x + ((p.x - q.x) * step) / steps,
          cy = q.y + ((p.y - q.y) * step) / steps;
        for (
          let y = Math.max(box.top, Math.floor(cy - radius));
          y < Math.min(box.top + box.height, cy + radius);
          y++
        )
          for (
            let x = Math.max(box.left, Math.floor(cx - radius));
            x < Math.min(box.left + box.width, cx + radius);
            x++
          )
            if ((x - cx) ** 2 + (y - cy) ** 2 <= radius ** 2)
              anh.mask[y * 512 + x] = tool === "erase" ? 0 : 1;
      }
      refreshMask({
        x0: Math.floor(Math.min(p.x, q.x) - radius),
        x1: Math.ceil(Math.max(p.x, q.x) + radius),
        y0: Math.floor(Math.min(p.y, q.y) - radius),
        y1: Math.ceil(Math.max(p.y, q.y) + radius),
      });
    };
    const point = (e) =>
      screenToModel(e.clientX, e.clientY, canvas.getBoundingClientRect(), view);
    canvas.addEventListener(
      "pointerdown",
      (e) => {
        if (activePointerId !== null || !e.isPrimary) return;
        canvas.focus();
        canvas.setPointerCapture(e.pointerId);
        activePointerId = e.pointerId;
        if (e.button === 1 || tool === "pan") {
          pan = true;
          last = { x: e.clientX, y: e.clientY };
          e.preventDefault();
          return;
        }
        if (!canEditCanvas() || selecting || state.busy || e.button !== 0 || peek)
          return;
        const p = point(e);
        if (["caliper-d1", "caliper-d2", "caliper-follicle", "caliper-calibrate"].includes(tool)) {
          const calibration = tool === "caliper-calibrate";
          const nhan = calibration ? "hiệu chuẩn" : tool === "caliper-follicle" ? "nang" : tool === "caliper-d1" ? "D1" : "D2";
          if (!pendingCaliper || pendingCaliper.label !== nhan) {
            pendingCaliper = { label: nhan, point: p };
            caliperPreviewPoint = null;
            $("#viewerImageSummary").textContent = `Caliper ${nhan}: chọn điểm thứ hai.`;
            schedule();
            return;
          }
          const chieuRong = anh.dimensions?.[0] || anh.width || 512;
          const chieuCao = anh.dimensions?.[1] || anh.height || 512;
          const toSource = (point) => {
            const { x, y } = moHinhThanhNguon(point.x, point.y, box);
            return [x, y];
          };
          const points = [toSource(pendingCaliper.point), toSource(p)];
          pendingCaliper = null;
          caliperPreviewPoint = null;
          if (points.some(([x, y]) => x < 0 || y < 0 || x >= chieuRong || y >= chieuCao)) {
            toast("Đặt hai đầu caliper bên trong vùng ảnh nguồn.", true);
            schedule();
            return;
          }
          if (Math.hypot(points[1][0] - points[0][0], points[1][1] - points[0][1]) < 1) {
            toast("Hai đầu caliper cần cách nhau ít nhất một pixel.", true);
            schedule();
            return;
          }
          if (calibration) {
            void act(toolBeforeCalibration);
            openCalibrationModal(anh, points);
            return;
          }
          if (tool === "caliper-follicle") {
            const marks = [...(anh.manualFollicles ?? [])];
            marks[editingFollicleIndex ?? marks.length] = { points, coordinate_space: "decoded-source-image" };
            rememberFollicleEdit();
            anh.manualFollicles = marks;
            anh.confirmFollicles = false;
            void act("pan");
            saveFollicleEdit();
            return;
          }
          if (activeRegionContext) {
            saveSelectedRegionCaliper(nhan, points);
            schedule();
            return;
          }
          anh.manualCalipers = (anh.manualCalipers || []).filter((caliper) => caliper.label !== nhan);
          anh.manualCalipers.push({ label: nhan, points });
          anh.userEdited = true;
          if (c.report_status === "REVIEWED") c.report_status = "PENDING_RECONFIRMATION";
          state.dirty = true;
          saveDraft();
          saveMaskDraft(c, anh);
          syncDraftNotice();
          displayMeasurements(anh.measurements);
          updateImageStatusBadge();
          schedule();
          return;
        }
        if (tool === "polygon") {
          polygon.push(p);
          schedule();
          return;
        }
        beforeEdit();
        draw = true;
        last = p;
        document.body.classList.add("drawing");
        paint(p);
      },
      events,
    );
    canvas.addEventListener(
      "pointermove",
      (e) => {
        if (activePointerId !== null && e.pointerId !== activePointerId) return;
        const rect = canvas.getBoundingClientRect(),
          cursor = $("#brushCursorV2");
        cursor.hidden = readonly || !["brush", "erase"].includes(tool) || peek;
        cursor.style.width = cursor.style.height = brush * view.scale + "px";
        cursor.style.left = e.clientX - rect.left + "px";
        cursor.style.top = e.clientY - rect.top + "px";
        if (pan) {
          view.x += e.clientX - last.x;
          view.y += e.clientY - last.y;
          last = { x: e.clientX, y: e.clientY };
          schedule();
        } else if (draw) {
          const p = point(e);
          paint(p, last);
          last = p;
        } else if (pendingCaliper) {
          caliperPreviewPoint = point(e);
          schedule();
        }
      },
      events,
    );
    const end = (e) => {
      if (e && (activePointerId === null || e.pointerId !== activePointerId)) return;
      activePointerId = null;
      if (draw) {
        draw = false;
        changed();
      }
      pan = false;
      document.body.classList.remove("drawing");
      if (fitAfterPointer) {
        fitAfterPointer = false;
        fit();
      }
    };
    canvas.addEventListener(
      "pointerleave",
      () => {
        $("#brushCursorV2").hidden = true;
      },
      events,
    );
    canvas.addEventListener("pointerup", end, events);
    canvas.addEventListener("pointercancel", end, events);
    canvas.addEventListener("lostpointercapture", end, events);
    const completePolygon = () => {
      if (
        tool !== "polygon" ||
        polygon.length < 3 ||
        !canEditCanvas() ||
        state.busy
      )
        return false;
      beforeEdit();
      const temp = document.createElement("canvas");
      temp.width = temp.height = 512;
      const g = temp.getContext("2d");
      g.beginPath();
      polygon.forEach((p, i) =>
        i ? g.lineTo(p.x, p.y) : g.moveTo(p.x, p.y),
      );
      g.closePath();
      g.fill();
      const diemAnh = g.getImageData(0, 0, 512, 512).data;
      for (let y = box.top; y < box.top + box.height; y++)
        for (let x = box.left; x < box.left + box.width; x++)
          if (diemAnh[(y * 512 + x) * 4 + 3]) anh.mask[y * 512 + x] = 1;
      polygon = [];
      refreshMask();
      changed();
      return true;
    };
    canvas.addEventListener(
      "dblclick",
      () => {
        if (!completePolygon()) fit();
      },
      events,
    );
    canvas.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        if (e.altKey) {
          brush = Math.min(64, Math.max(2, brush + (e.deltaY < 0 ? 2 : -2)));
          $("#brushSize").value = brush;
          $("#brushOutput").value = brush;
          const cur = $("#brushCursorV2");
          if (cur) cur.style.width = cur.style.height = brush * view.scale + "px";
          return;
        }
        const p = point(e),
          rect = canvas.getBoundingClientRect();
        view.scale = Math.min(
          12,
          Math.max(0.1, view.scale * (e.deltaY < 0 ? 1.12 : 0.89)),
        );
        view.x = e.clientX - rect.left - p.x * view.scale;
        view.y = e.clientY - rect.top - p.y * view.scale;
        schedule();
      },
      { ...events, passive: false },
    );
    const act = async (action) => {
      if (selecting || state.busy) return;
      if (["brush", "erase", "polygon", "pan", "caliper-d1", "caliper-d2", "caliper-follicle", "caliper-calibrate"].includes(action)) {
        if (action !== "pan" && !canEditCanvas()) return;
        if (tool === "caliper-calibrate" && anh?.measurements) updateAccessibleImageSummary(anh.measurements);
        tool = action;
        pendingCaliper = null;
        caliperPreviewPoint = null;
        $$("[data-tool]").forEach(
          (b) => (
            b.classList.toggle("active", b.dataset.tool === tool),
            b.setAttribute("aria-pressed", String(b.dataset.tool === tool))
          ),
        );
        canvas.style.cursor = tool === "pan" ? "grab" : tool.startsWith("caliper") ? "copy" : "crosshair";
        const calibration = tool === "caliper-calibrate";
        const calibrateButton = $('[data-action="calibrate"]');
        calibrateButton.setAttribute("aria-pressed", String(calibration));
        calibrateButton.classList.toggle("primary", calibration);
        schedule();
        return;
      }
      if (action === "fit") return fit();
      if (action === "auto-zoom") return autoZoomLesion();
      if (action === "fullscreen") {
        if (document.fullscreenElement) document.exitFullscreen();
        else root.requestFullscreen();
        return;
      }
      if (!canEditCanvas()) return;
      if (action === "undo") {
        const previous = anh.history.pop();
        if (previous) {
          anh.redo.push(encode(anh.mask));
          anh.mask = decode(previous);
          tracker.track(anh.image_id, "UNDO");
        }
      } else if (action === "redo") {
        const next = anh.redo.pop();
        if (next) {
          anh.history.push(encode(anh.mask));
          anh.mask = decode(next);
          tracker.track(anh.image_id, "REDO");
        }
      } else if (["clear", "reset"].includes(action)) {
        // The R shortcut bypasses the disabled button; a manual image has no AI mask to restore.
        if (action === "reset" && !anh.prediction?.prediction_id) {
          toast("Ảnh này chưa có kết quả AI nên không có mask AI để khôi phục.", true);
          return;
        }
        if (
          !(await xacNhanHanhDong(
            action === "clear" ? "Xóa toàn bộ mask?" : "Khôi phục mask AI?",
            "Thao tác có thể hoàn tác. Không thay đổi ảnh gốc.",
          ))
        ) {
          return;
        }
        beforeEdit();
        anh.mask =
          action === "clear" ? new Uint8Array(262144) : anh.aiMask.slice();
        tracker.track(
          anh.image_id,
          action === "clear" ? "CLEAR_MASK" : "RESET_AI",
        );
      } else {
        beforeEdit();
        anh.mask = donDepMatNa(anh.mask, action);
      }
      refreshMask();
      changed();
    };
    $$("[data-tool]").forEach((b) => {
      b.onclick = () => act(b.dataset.tool);
    });
    syncToolButtons();
    $$("[data-action^=side-]").forEach(
      (b) =>
        (b.onclick = () =>
          select(b.dataset.action.slice(-1)).catch((e) =>
            { if (e.name !== "AbortError") toast(e.message, true); },
          )),
    );
    $("#viewerImageSelect").onchange = (event) => {
      const selectedImage = c.images.find((candidate) => candidate.image_id === event.target.value);
      if (selectedImage) select(selectedImage.laterality, selectedImage.image_id).catch((error) => {
        if (error.name !== "AbortError") toast(error.message, true);
      });
    };
    addImageButton.onclick = () => {
      if (addImageButton.disabled || !canAddImage() || draw || pan) return;
      if (state.dirty) return toast("Hãy lưu thay đổi đang làm trước khi tải ảnh khác.", true);
      const side = anh.laterality;
      const sideLabel = side === "L" ? "trái" : "phải";
      let attempt;
      const dialog = modal(
        "Tải ảnh khác",
        `<p>Ảnh sẽ được thêm vào buồng trứng ${sideLabel} của ca đang mở.</p>
        <label class="field">Chọn tệp siêu âm
          <input type="file" accept=".png,.jpg,.jpeg,.dcm" required>
          <small>PNG, JPG, JPEG hoặc DICOM · tối đa 20 MiB</small>
        </label>
        <p class="small" role="status" hidden></p>
        <div class="actions"><button type="submit" class="btn primary">Xác nhận bên ${sideLabel} và tải ảnh</button></div>`,
        async () => {
          if (state.busy || !canAddImage() || state.dirty) return;
          const file = input.files[0];
          if (!file || !file.size || file.size > 20 * 1024 * 1024) {
            showStatus("Chọn tệp có dữ liệu và dung lượng tối đa 20 MiB.");
            return;
          }
          const leaseToken = lease?.leaseToken();
          if (!leaseToken || !Number.isInteger(lease.expectedRevision())) {
            showStatus("Chưa xác nhận được quyền chỉnh sửa ca. Hãy mở lại ca để thử.");
            return;
          }
          attempt ??= { key: crypto.randomUUID(), revision: lease.expectedRevision() };
          setBusy(true);
          input.disabled = submit.disabled = close.disabled = true;
          showStatus("Đang tải ảnh…");
          let uploadedImage;
          try {
            const result = await taiLenTep(file, c.study_id, side, () => {}, abort.signal, {
              "X-Case-Lease-Token": leaseToken,
              "X-Case-Page-Instance-Id": lease.pageInstanceId,
              "X-Case-Expected-Revision": String(attempt.revision),
            }, attempt.key);
            if (disposed || state.case !== c) return;
            if (!lease.acknowledgeRevision(result.review_revision))
              throw new Error("Máy chủ chưa xác nhận bản sửa đổi sau khi tải ảnh.");
            c.review_revision = result.review_revision;
            uploadedImage = { ...result, manualReview: true, history: [], redo: [] };
            c.images.push(uploadedImage);
            updateImagePicker();
            tracker.startTask(uploadedImage.image_id, null);
            dialog.close();
          } catch (error) {
            if (!disposed && error.name !== "AbortError") showStatus(error.message || "Không thể tải ảnh.");
          } finally {
            if (!disposed && state.case === c) setBusy(false);
            input.disabled = submit.disabled = close.disabled = false;
          }
          if (uploadedImage && !disposed && state.case === c) {
            try {
              await select(side, uploadedImage.image_id);
            } catch (error) {
              if (error.name !== "AbortError") toast(error.message, true);
            }
          }
        },
      );
      const input = $('input[type="file"]', dialog);
      const submit = $('button[type="submit"]', dialog);
      const close = $('button[value="cancel"]', dialog);
      const status = $('[role="status"]', dialog);
      const showStatus = (message) => {
        status.textContent = message;
        status.hidden = !message;
      };
      input.onchange = () => {
        attempt = null;
        showStatus("");
      };
      closeAddImageDialog = () => {
        if (dialog.contains(input) && dialog.open) dialog.close();
      };
      const preventCancel = (event) => {
        if (submit.disabled) event.preventDefault();
      };
      dialog.addEventListener("cancel", preventCancel, events);
      dialog.addEventListener("close", () => {
        dialog.removeEventListener("cancel", preventCancel);
        if (!dialog.open) closeAddImageDialog = null;
      }, { ...events, once: true });
    };
    $$("[data-action^=layer-]").forEach(
      (b) =>
        (b.onclick = () => {
          layer = Number(b.dataset.action.slice(-1));
          schedule();
        }),
    );
    $$("[data-action^=layer-]").forEach(
      (b) => (b.onclick = () => setLayer(Number(b.dataset.action.slice(-1)))),
    );
    overlayVisibilityButton.onclick = toggleOverlayVisibility;
    const follicleVisibilityButton = $(`[data-action="follicle-visibility"]`);
    if (follicleVisibilityButton) {
      follicleVisibilityButton.onclick = () => {
        showFollicles = !showFollicles;
        follicleVisibilityButton.setAttribute("aria-pressed", String(showFollicles));
        follicleVisibilityButton.classList.toggle("primary", showFollicles);
        schedule();
      };
    }
    $("[data-action=contour]").onclick = () => {
      contour = !contour;
      schedule();
    };
    const setComparison = async (kind) => {
      const comparisonId = ++comparisonSerial,
        selected = anh;
      compareKind = kind;
      comparison = true;
      if (kind !== "original") {
        const other =
          kind === "bilateral" ? c.images.find((i) => i !== anh) : anh;
        if (!other) return toast("Chưa có ảnh bên còn lại.", true);
        let decodedSourceUrl = null;
        let anhNguon = other.source;
        let sourceIsModel = other.sourceIsModel;
        if (!anhNguon || sourceIsModel) {
          decodedSourceUrl = await protectedImage(
            "/api/images/" + encodeURIComponent(other.image_id) + "/source.png",
          );
          anhNguon = decodedSourceUrl;
          sourceIsModel = false;
        }
        let bitmap;
        try {
          bitmap = await imageSourceBitmap(anhNguon);
        } catch (error) {
          if (decodedSourceUrl) URL.revokeObjectURL(decodedSourceUrl);
          throw error;
        }
        if (
          disposed ||
          comparisonId !== comparisonSerial ||
          selected !== anh
        ) {
          bitmap.close();
          if (decodedSourceUrl) URL.revokeObjectURL(decodedSourceUrl);
          return;
        }
        let g;
        try {
          g = compareCanvas.getContext("2d");
          g.clearRect(0, 0, 512, 512);
          const b = letterbox(
            other.width || other.dimensions?.[0] || bitmap.width,
            other.height || other.dimensions?.[1] || bitmap.height,
          );
          g.drawImage(
            bitmap,
            sourceIsModel ? 0 : b.left,
            sourceIsModel ? 0 : b.top,
            sourceIsModel ? 512 : b.width,
            sourceIsModel ? 512 : b.height,
          );
        } finally {
          bitmap.close();
          if (decodedSourceUrl) URL.revokeObjectURL(decodedSourceUrl);
        }
        const temp = document.createElement("canvas");
        temp.width = temp.height = 512;
        const tc = temp.getContext("2d"),
          diemAnh = tc.createImageData(512, 512),
          values = kind === "ai" ? other.aiMask : other.mask;
        for (let n = 0; n < values.length; n++)
          if (values[n]) diemAnh.data.set([98, 233, 224, 90], n * 4);
        tc.putImageData(diemAnh, 0, 0);
        g.drawImage(temp, 0, 0);
      }
      $("#secondPane .canvas-label").textContent =
        kind === "bilateral"
          ? "Bên còn lại · chỉ xem"
          : kind === "ai"
            ? "Mask AI gốc"
            : "Ảnh gốc";
      $("#secondPane").hidden = false;
      fit();
    };
    $("[data-action=compare]").onclick = () => {
      if (comparison && compareKind === "original") {
        comparison = false;
        $("#secondPane").hidden = true;
        fit();
      } else setComparison("original").catch((e) => toast(e.message, true));
    };
    for (const [action, kind] of [
      ["bilateral", "bilateral"],
      ["ai-compare", "ai"],
    ])
      $("[data-action=" + action + "]").onclick = () =>
        setComparison(kind).catch((e) => toast(e.message, true));
    $("#brushSize").oninput = (e) => {
      brush = Number(e.target.value);
      $("#brushOutput").value = brush;
    };
    $("#opacity").oninput = (e) => {
      opacity = Number(e.target.value) / 100;
      schedule();
    };
    $("#displayPreset").onchange = (e) => {
      const values = {
        normal: [100, 100],
        dim: [85, 105],
        contrast: [100, 140],
      }[e.target.value];
      [brightness, contrast] = values;
      $("#brightness").value = brightness;
      $("#contrast").value = contrast;
      schedule();
    };
    for (const id of ["brightness", "contrast"])
      $("#" + id).oninput = (e) => {
        if (id === "brightness") brightness = Number(e.target.value);
        else contrast = Number(e.target.value);
        schedule();
      };
    const caliperDenoiseButton = $(`[data-action="toggle-caliper-denoise"]`);
    const caliperDenoiseCheckbox = $(`#caliperDenoiseToggle`);
    let viewerPreprocessSequence = 0;
    const setCaliperDenoise = (activeState) => {
      caliperDenoise = Boolean(activeState);
      if (caliperDenoiseButton) {
        caliperDenoiseButton.setAttribute("aria-pressed", String(caliperDenoise));
        caliperDenoiseButton.classList.toggle("primary", caliperDenoise);
      }
      if (caliperDenoiseCheckbox) {
        caliperDenoiseCheckbox.checked = caliperDenoise;
      }
      toast(
        caliperDenoise
          ? "Đang tải ảnh lọc đốm để đối chiếu…"
          : "Đang khôi phục ảnh hiển thị mặc định…"
      );

      // Live Backend Integration: Fetch enhanced / original image from API with race condition protection (F04)
      if (anh?.image_id) {
        const targetImage = anh;
        const seq = ++viewerPreprocessSequence;
        const query = caliperDenoise
          ? "?enable_caliper_removal=false&denoise_method=lee"
          : "?enable_caliper_removal=false&denoise_method=none";
        request(`/api/images/${encodeURIComponent(anh.image_id)}/viewer-source${query}`)
          .then(async (res) => {
            if (seq !== viewerPreprocessSequence || disposed || anh !== targetImage) return;
            if (res?.original_image_base64) {
              const enhancedBitmap = await imageSourceBitmap(res.original_image_base64);
              try {
                if (seq === viewerPreprocessSequence && !disposed && anh === targetImage) {
                  sourceCtx.clearRect(0, 0, 512, 512);
                  sourceCtx.drawImage(enhancedBitmap, 0, 0, 512, 512);
                  schedule();
                  if (caliperDenoise) {
                    toast("Đã áp dụng lọc đốm âm học thành công.");
                  }
                }
              } finally {
                enhancedBitmap.close?.();
              }
            }
          })
          .catch((err) => {
            if (seq === viewerPreprocessSequence) {
              console.warn("Lỗi cập nhật ảnh tiền xử lý:", err);
              toast("Lỗi tiền xử lý ảnh: " + (err.message || err), true);
              schedule();
            }
          });
      } else {
        schedule();
      }
    };

    if (caliperDenoiseButton) {
      caliperDenoiseButton.onclick = () => setCaliperDenoise(!caliperDenoise);
    }
    if (caliperDenoiseCheckbox) {
      caliperDenoiseCheckbox.onchange = (e) => setCaliperDenoise(e.target.checked);
    }

    const chooseCalibrationSource = (conflict) => new Promise((resolve) => {
      const dialog = modal(
        "Tỷ lệ hiệu chuẩn lệch so với DICOM",
        `<p>Hai tỷ lệ chênh ${conflict.pct}%. Kiểm tra rồi chọn tỷ lệ cho ảnh này.</p>
         <div class="actions">
           <button class="btn" value="cancel">Hủy</button>
           <button class="btn" value="MANUAL">Nhập tay · ${conflict.manual.toFixed(4)} mm/px</button>
           <button class="btn primary" value="DICOM">DICOM · ${conflict.dicom.toFixed(4)} mm/px</button>
         </div>`,
      );
      dialog.returnValue = "cancel";
      dialog.addEventListener("close", () => resolve(dialog.returnValue), { once: true });
    });

    const openCalibrationModal = (image, [first, second]) => {
      if (!canCalibrate()) return;
      const pixels = Math.hypot(second[0] - first[0], second[1] - first[1]);
      modal(
        "Hiệu chuẩn thước đo",
        `<p>Hai vạch đã chọn cách nhau ${pixels.toFixed(2)} px trên ảnh gốc.</p>` +
          field("Khoảng cách thực giữa hai vạch (mm)", "mm", "number", "", 'min="0.01" step="any" required') +
          '<div class="actions"><button class="btn" value="cancel">Hủy</button><button class="btn primary" type="submit">Áp dụng</button></div>',
        async (event, dialog) => {
          if (!canCalibrate() || anh !== image) return;
          const spacing = Math.round((Number(new FormData(event.target).get("mm")) / pixels) * 1e4) / 1e4;
          if (!Number.isFinite(spacing) || spacing <= 0) {
            toast("Khoảng cách nhập vào không cho tỷ lệ hiệu chuẩn hợp lệ.", true);
            return;
          }
          dialog.close();
          const conflict = calibrationConflict(image, spacing);
          const choice = conflict ? await chooseCalibrationSource(conflict) : null;
          if (choice === "cancel" || !canCalibrate() || anh !== image) return;
          const expectedRevision = lease?.expectedRevision?.();
          if (!Number.isInteger(expectedRevision)) {
            toast("Máy chủ chưa xác nhận revision hiện tại của ca.", true);
            return;
          }
          const query = new URLSearchParams({ pixel_spacing_mm: String(spacing) });
          if (choice) query.set("calibration_choice", choice);
          setBusy(true);
          try {
            const result = await request(`/api/images/${encodeURIComponent(image.image_id)}/calibrate?${query}`, {
              method: "POST",
              headers: {
                "X-Case-Lease-Token": state.editing.leaseToken,
                "X-Case-Page-Instance-Id": state.editing.pageInstanceId,
                "X-Case-Expected-Revision": String(expectedRevision),
              },
            }).then(ack => {
              if (ack?.image_id !== image.image_id || ack.review_revision !== expectedRevision + 1 ||
                  !hasTrustedCalibrationSource(ack.calibration_source) ||
                  !Number.isFinite(ack.pixel_spacing_mm) || ack.pixel_spacing_mm <= 0)
                throw new Error("Phản hồi hiệu chuẩn chưa đầy đủ.");
              return ack;
            }).catch(async error => {
              if (!writeOutcomeUncertain(error) || disposed || state.case !== c) throw error;
              const fresh = await request("/api/cases/" + encodeURIComponent(c.study_id)).catch(() => null);
              if (disposed || state.case !== c) throw error;
              const recovered = recoveredCalibration(fresh, c.study_id, image.image_id, expectedRevision,
                choice === "DICOM" ? conflict.dicom : spacing, choice === "DICOM" ? "DICOM" : "manual_caliper");
              if (recovered) return recovered;
              window.dispatchEvent(new CustomEvent("ova:lease-lost"));
              const message = "Chưa xác minh được tỷ lệ sau khi hiệu chuẩn. Tải lại ca trước khi sử dụng số đo.";
              $("#leaseLostNotice span").textContent = message;
              throw new Error(message);
            });
            if (!lease?.acknowledgeRevision?.(result?.review_revision))
              throw new Error("Máy chủ không trả revision mới sau khi hiệu chuẩn.");
            c.review_revision = result.review_revision;
            if (disposed || state.case !== c || anh !== image) return;
            applyCalibrationAck(image, result);
            if (!image.review && image.prediction && result.measurements) image.prediction.measurements = result.measurements;
            // Untouched AI marks are re-derived so lesion-sized candidates leave the follicle list once mm is known.
            if (image.aiFollicleMarks != null && JSON.stringify(image.manualFollicles ?? []) === image.aiFollicleMarks)
              setAiFollicles(image, { ...image.prediction?.measurements, calibrated: image.measurements?.calibrated,
                calibration_source: image.measurements?.calibration_source, pixel_spacing_mm: image.measurements?.pixel_spacing_mm }, box);
            if (c.report_status === "REVIEWED") c.report_status = "PENDING_RECONFIRMATION";
            state.dirty = true;
            measure();
            renderClassification();
            schedule();
            toast(result.message || "Đã hiệu chuẩn thước đo cho ảnh hiện tại.");
          } catch (error) {
            if (!disposed) toast(error.message || "Không lưu được hiệu chuẩn.", true);
          } finally {
            setBusy(false);
          }
        },
      );
    };
    $('[data-action="calibrate"]').onclick = () => {
      if (!canCalibrate()) return;
      if (tool === "caliper-calibrate") return void act(toolBeforeCalibration);
      toolBeforeCalibration = tool;
      void act("caliper-calibrate");
      setLayer(0);
      toast("Chọn hai vạch thước có khoảng cách đã biết trên ảnh. Nhấn Esc để hủy.");
    };

    const btnRerunAI = $(`[data-action="rerun-ai-model"]`);
    if (btnRerunAI) {
      const predictionAttempts = new WeakMap();
      btnRerunAI.onclick = async () => {
        if (!anh?.image_id) return toast("Chưa chọn ảnh để chạy dự đoán.", true);
        if (state.busy) return toast("Hệ thống đang xử lý tác vụ khác, vui lòng chờ giây lát.", true);
        if (!canEditCanvas() || selecting || state.dirty || anh.review) return;
        const targetImage = anh;
        setBusy(true);
        const query = "?generate_overlay=true&use_gradient_watershed=true";
        const showAiStatus = message => {
          targetImage.aiStatus = message;
          if (!disposed && anh === targetImage) $("#viewerAiStatus").textContent = message;
        };
        showAiStatus("Đang phân tích ảnh…");
        try {
          const expectedRevision = lease?.expectedRevision?.();
          if (!Number.isInteger(expectedRevision))
            throw new Error("Máy chủ chưa xác nhận revision hiện tại của ca.");
          const headers = { "Idempotency-Key": predictionRetryKey(predictionAttempts, targetImage, expectedRevision) };
          if (state.editing?.leaseToken) {
            headers["X-Case-Lease-Token"] = state.editing.leaseToken;
            headers["X-Case-Page-Instance-Id"] = state.editing.pageInstanceId;
          }
          headers["X-Case-Expected-Revision"] = String(expectedRevision);
          const pred = await request(`/api/predict/${encodeURIComponent(anh.image_id)}${query}`, {
            method: "POST",
            timeoutMs: 120_000,
            headers,
          });
          if (!pred || !lease?.acknowledgeRevision?.(pred.review_revision))
            throw new Error("Máy chủ không trả revision mới sau khi lưu dự đoán.");
          c.review_revision = pred.review_revision;
          predictionAttempts.delete(targetImage);
          if (pred && !disposed && anh === targetImage && canEditCanvas()) {
            ++viewerPreprocessSequence;
            caliperDenoise = false;
            $("#caliperDenoiseToggle").checked = false;
            anh.prediction = pred;
            renderClassification();
            triggerAutoAssessment(anh);
            if (pred.rle_mask) {
              const decodedMask = decode(pred.rle_mask);
              anh.mask = decodedMask;
              anh.aiMask = decodedMask.slice();
            }
            if (pred.measurements) {
              setAiFollicles(anh, pred.measurements, box);
              anh.measurements = pred.measurements;
              displayMeasurements(pred.measurements);
            }
            if (pred.original_image_base64) {
              const bmp = await imageSourceBitmap(pred.original_image_base64);
              try {
                if (!disposed && anh === targetImage) {
                  sourceCtx.clearRect(0, 0, 512, 512);
                  sourceCtx.drawImage(bmp, 0, 0, 512, 512);
                }
              } finally { bmp.close?.(); }
            }
            schedule();
            showAiStatus("Đề xuất AI đã cập nhật. Kiểm tra ảnh trước khi lưu.");
          }
        } catch (err) {
          if (!writeOutcomeUncertain(err)) predictionAttempts.delete(targetImage);
          showAiStatus(err.message || "Không thể phân tích ảnh. Có thể tiếp tục bằng tay.");
        } finally {
          setBusy(false);
        }
      };
    }

    $("[data-action=image-reset]").onclick = () => {
      brightness = contrast = 100;
      $("#brightness").value = $("#contrast").value = 100;
      if (caliperDenoise) {
        caliperDenoise = false;
        if (caliperDenoiseButton) {
          caliperDenoiseButton.setAttribute("aria-pressed", "false");
          caliperDenoiseButton.classList.remove("primary");
        }
        if (caliperDenoiseCheckbox) caliperDenoiseCheckbox.checked = false;
        if (anh?.image_id) {
          const resetSeq = ++viewerPreprocessSequence;
          request(`/api/images/${encodeURIComponent(anh.image_id)}/viewer-source?enable_caliper_removal=false&denoise_method=none`)
            .then(async (res) => {
              if (resetSeq !== viewerPreprocessSequence || disposed) return;
              if (res?.original_image_base64) {
                const rawBitmap = await imageSourceBitmap(res.original_image_base64);
                try {
                  if (resetSeq === viewerPreprocessSequence && !disposed) {
                    sourceCtx.clearRect(0, 0, 512, 512);
                    sourceCtx.drawImage(rawBitmap, 0, 0, 512, 512);
                    schedule();
                  }
                } finally {
                  rawBitmap.close?.();
                }
              }
            })
            .catch((err) => {
              if (resetSeq === viewerPreprocessSequence) {
                toast("Lỗi khôi phục ảnh: " + (err.message || err), true);
                schedule();
              }
            });
        }
      }
      schedule();
    };
    for (const id of ["notes", "morphology"])
      $("#" + id).oninput = (e) => {
        if (id === "notes") {
          const isBoundaryInput =
            e.inputType === "insertFromPaste" ||
            e.inputType === "insertLineBreak" ||
            e.inputType === "insertParagraph" ||
            (typeof e.data === "string" &&
              /^[\s.,;:!?()[\]{}]+$/u.test(e.data));
          if (isBoundaryInput) {
            const expansion = expandDraftPhrase(
              e.target.value,
              e.target.selectionStart,
              e.target.selectionEnd,
              {
                isComposing: e.isComposing,
                readOnly: state.busy || readonly || selecting || !anh || !state.editing?.allowed,
              },
            );
            if (expansion.expanded) {
              e.target.value = expansion.text;
              e.target.setSelectionRange(
                expansion.selectionStart,
                expansion.selectionStart,
              );
            }
          }
        }
        if (state.busy || !canEditCanvas() || selecting || !anh) {
          e.target.value = (id === "morphology" ? anh?.morphologyDesc : anh?.[id]) || "";
          return;
        }
        if (id === "morphology") {
          anh.morphologyDesc = e.target.value;
          if (!e.detail?.system && e.detail?.source !== "ai_suggested_autofill") {
            anh.morphologyEdited = true;
            anh._autoFilledEcho = false;
          }
        } else {
          anh[id] = e.target.value;
          if (id === "notes" && !e.detail?.system && e.detail?.source !== "ai_suggested_autofill") {
            anh.notesEdited = true;
          }
        }
        changed({
          refreshMeasurements: id !== "notes" && id !== "morphology" && !e.detail?.system,
          system: Boolean(e.detail?.system),
        });
      };
    if ($("#iotaMorphology")) {
      const handleIota = (e) => {
        if (state.busy || !canEditCanvas() || selecting || !anh) {
          if (anh) e.target.value = anh.morphology || "";
          return;
        }
        const isSystem = Boolean(e.detail?.system || e.detail?.source === "ai_suggested_autofill");
        if (anh) {
          anh.morphology = e.target.value;
          if (!isSystem) {
            anh.iotaEdited = true;
          }
        }
        if (!isSystem) state.dirty = true;
        changed({
          system: isSystem,
          persistDraft: !isSystem,
        });
        syncEchoChips();
        refreshClinicalDraft();
      };
      $("#iotaMorphology").onchange = handleIota;
      $("#iotaMorphology").oninput = handleIota;
    }
    if ($("#oradsScore")) {
      const handleOrads = (e) => {
        if (state.busy || !canEditCanvas() || selecting || !anh) {
          if (anh) e.target.value = anh.orads || "";
          return;
        }
        const isSystem = Boolean(e.detail?.system || e.detail?.source === "ai_suggested_autofill");
        if (anh) {
          anh.orads = e.target.value;
          if (!isSystem) {
            anh.oradsEdited = true;
          }
        }
        if (!isSystem) state.dirty = true;
        changed({
          refreshMeasurements: false,
          system: isSystem,
          persistDraft: !isSystem && e.detail?.source !== "quick-pick",
        });
        refreshClinicalDraft();
      };
      $("#oradsScore").onchange = handleOrads;
      $("#oradsScore").oninput = handleOrads;
    }
    // Chips toggle structured echo findings, never the IOTA class or the notes text; the draft paragraph states them.
    const toggleEchoFeature = (chip) => {
      const list = echoFeaturesOf(anh);
      const next = list.includes(chip) ? list.filter((value) => value !== chip) : [...list, chip];
      if (next.join("; ").length > 100) return toast("Đã đạt giới hạn 100 ký tự cho đặc điểm âm vang.", true);
      anh.morphologyDesc = next.join("; ");
      anh.morphologyEdited = true;
      anh._autoFilledEcho = false;
      $("#morphology").value = anh.morphologyDesc;
      changed({ refreshMeasurements: false });
      syncEchoChips();
      refreshClinicalDraft();
    };
    renderCustomChips = () => {
      const wrap = $("#customChipsWrap");
      if (!wrap) return;
      const chipBlocked = !canEditCanvas() || state.busy || selecting || !anh || disposed;
      // Saved custom descriptors come back as chips; longer legacy text stays in the legacy field.
      const customChips = [...new Set([...(anh?.customChips || []),
        ...echoFeaturesOf(anh).filter((tag) => !ECHO_CHIPS.includes(tag) && tag.length <= 30)])];
      wrap.innerHTML = customChips.map((tag) =>
        `<span class="chip-custom-wrap"><button type="button" class="chip custom" aria-pressed="false" data-chip="${esc(tag)}">${esc(tag)}</button><button type="button" class="chip-remove" data-remove-chip="${esc(tag)}" title="Xóa đặc điểm" aria-label="Xóa ${esc(tag)}">×</button></span>`
      ).join("");
      wrap.querySelectorAll("[data-chip]").forEach((b) => {
        b.disabled = chipBlocked;
        b.onclick = () => {
          if (state.busy || !canEditCanvas() || selecting || !anh) return;
          toggleEchoFeature(b.dataset.chip);
        };
      });
      wrap.querySelectorAll("[data-remove-chip]").forEach((btn) => {
        btn.disabled = chipBlocked;
        btn.onclick = () => {
          if (state.busy || !canEditCanvas() || selecting || !anh) return;
          const toRemove = btn.dataset.removeChip;
          anh.customChips = (anh.customChips || []).filter(c => c !== toRemove);
          if (echoFeaturesOf(anh).includes(toRemove)) toggleEchoFeature(toRemove);
          renderCustomChips();
        };
      });
      syncEchoChips();
    };

    const addChipBtn = $("[data-action=add-chip]");
    if (addChipBtn) {
      addChipBtn.disabled = !canEditCanvas() || state.busy || selecting || !anh || disposed;
      addChipBtn.onclick = () => {
        if (state.busy || !canEditCanvas() || selecting || !anh) return;
        modal(
          "Thêm đặc điểm lâm sàng",
          `<label class="field">Tên đặc điểm mới<input name="custom_tag" type="text" maxlength="30" placeholder="VD: Vách dày, Dịch vẩn..." required></label><div class="actions"><button class="btn" value="cancel">Hủy</button><button class="btn primary" type="submit">Thêm đặc điểm</button></div>`,
          (event, dialog) => {
            const data = Object.fromEntries(new FormData(event.target));
            const tag = String(data.custom_tag || "").trim();
            if (tag) {
              anh.customChips = anh.customChips || [];
              if (!anh.customChips.includes(tag)) {
                anh.customChips.push(tag);
                renderCustomChips();
              }
            }
            dialog.close();
          }
        );
      };
    }
    renderCustomChips();

    $$(".clinical-morphology-chips > [data-chip]").forEach((b) => {
      b.disabled = readonly;
      b.onclick = () => {
        if (state.busy || !canEditCanvas() || selecting || !anh) return;
        toggleEchoFeature(b.dataset.chip);
      };
    });
    $("[data-action=save-review]").hidden = !hasRole("DOCTOR");
    $("[data-action=save-draft]").hidden = !hasRole("DOCTOR");
    $("[data-action=save-draft]").onclick = async () => {
      const outcome = await saveReviewAndAcknowledge(lease, c, { draft: true });
      // A confirmed server save supersedes an earlier failure label.
      if (outcome?.status === 'saved' && outcome.clean === true) $('#assessmentSaveStatus').dataset.error = '';
      syncClinicalInputs();
    };
    $("#manualReviewMode").onchange = (event) => {
      anh.manualReview = event.target.checked;
      state.dirty = true; saveDraft(); syncClinicalInputs();
    };
    $("#excludeReviewImage").onchange = (event) => {
      anh.disposition = event.target.checked ? "EXCLUDED" : "INCLUDED";
      state.dirty = true; saveDraft(); syncClinicalInputs();
      displayMeasurements(anh.measurements);
    };
    $("#reviewExclusionReason").oninput = (event) => {
      anh.exclusionReason = event.target.value;
      state.dirty = true; saveDraft();
    };
    $("[data-action=manual]").hidden = $("[data-action=no-lesion]").hidden = readonly;
    $("[data-action=manual]").onclick = () => act("clear");
    $("[data-action=no-lesion]").onclick = async () => {
      await act("clear");
    };
    // A pre-send validation block sent nothing: it is not a failed save. Show the normal draft
    // notice and open the image whose warning needs the physician, so its checkbox is visible.
    const showSaveOutcome = (saveStatus, outcome, confirmedText) => {
      if (outcome?.status === 'blocked') {
        saveStatus.dataset.error = '';
        saveStatus.dataset.saving = 'false';
        syncDraftNotice();
        if (outcome.imageId && outcome.imageId !== anh?.image_id) {
          void select(outcome.laterality, outcome.imageId).then(() => $("#reviewContentAck")?.focus());
        } else if (outcome.imageId) $("#reviewContentAck")?.focus();
        return;
      }
      const confirmed = outcome?.status === 'saved' && outcome.clean === true;
      saveStatus.textContent = confirmed ? confirmedText : 'Lưu không thành công';
      saveStatus.dataset.error = confirmed ? '' : 'true';
    };
    const saveCurrentReview = async () => {
      const savedCase = state.case;
      if (!savedCase || state.busy) return;
      if (savedCase.report_status === "REVIEWED" && !state.dirty) return;
      const saveStatus = $('#assessmentSaveStatus');
      saveStatus.dataset.saving = 'true'; saveStatus.dataset.error = '';
      saveStatus.textContent = 'Đang lưu';
      const savePromise = saveReviewAndAcknowledge(lease, c);
      root.dispatchEvent(new CustomEvent("ova:review-lock-changed"));
      try {
        const outcome = await savePromise;
        showSaveOutcome(saveStatus, outcome, 'Đã lưu');
        return outcome;
      } finally {
        saveStatus.dataset.saving = 'false';
        root.dispatchEvent(new CustomEvent("ova:review-lock-changed"));
      }
    };
    async function finishCase() {
      if (!canEditCanvas()) return;
      const savedCase = state.case;
      if (!savedCase || state.busy) return;
      modal(
        "Hoàn tất ca khám",
        `<p>Lưu kết quả đã rà soát và chuyển ca sang Khám xong. Sau đó, chỉ quản trị viên có thể mở lại.</p><div class="actions"><button class="btn" type="button" value="cancel">Quay lại</button><button class="btn primary" type="submit">Hoàn tất ca khám</button></div>`,
        async (e, d) => {
          d.close();
          const saveStatus = $('#assessmentSaveStatus');
          saveStatus.dataset.saving = 'true'; saveStatus.dataset.error = '';
          saveStatus.textContent = 'Đang lưu';
          const completeExam = Boolean(c.patient_linked && !c.is_demo);
          // Save and complete in one server transaction when linked; the changeExamStatus call below is only a fallback.
          const savePromise = saveReviewAndAcknowledge(lease, c, { completeExam });
          root.dispatchEvent(new CustomEvent("ova:review-lock-changed"));
          let outcome;
          try {
            outcome = await savePromise;
            showSaveOutcome(saveStatus, outcome, 'Đã hoàn tất rà soát');
          } finally {
            saveStatus.dataset.saving = 'false';
            root.dispatchEvent(new CustomEvent("ova:review-lock-changed"));
          }
          if (outcome?.status === "saved" && outcome.clean && c.exam_status === "COMPLETED") {
            window.dispatchEvent(new HashChangeEvent("hashchange"));
          } else if (completeExam && outcome?.status === "saved" && outcome.clean && hasCaseWriteAccess(c) && c.exam_status === "IN_PROGRESS") {
            try {
              const headers = lease?.editable ? {
                "X-Case-Lease-Token": lease.leaseToken(),
                "X-Case-Page-Instance-Id": lease.pageInstanceId,
              } : {};
              await changeExamStatus(c, "complete", { headers });
              window.dispatchEvent(new HashChangeEvent("hashchange"));
            } catch (error) {
              syncCaseActions();
              toast(error.message, true);
            }
          }
        }
      );
    }
    $("[data-action=save-review]").disabled = true;
    $("[data-action=save-review]").onclick = finishCase;
    const shortcutsBtn = $("[data-action=shortcuts-help]");
    if (shortcutsBtn) shortcutsBtn.onclick = () => { location.hash = "#help/shortcuts"; };
    const logoutBtn = $("[data-action=logout]");
    if (logoutBtn) logoutBtn.onclick = logout;
    const panelToggle = $("[data-action=panel-toggle]");
    panelToggle.setAttribute("aria-controls", "clinicalPanel");
    panelToggle.setAttribute("aria-expanded", "false");
    panelToggle.onclick = () =>
      panelToggle.setAttribute(
        "aria-expanded",
        String(document.body.classList.toggle("panel-open")),
      );
    const triggerQuickPrint = async () => {
      if (state.busy || !canEditCanvas() || selecting || !anh || state.case !== c) return;
      const unseen = c.images.find(img => !img.seen);
      if (unseen) {
        toast("Xem đủ hai bên trước khi lưu rồi in. Dùng Xem phiếu để xem trước kết quả.", true);
        $(`[data-action=side-${unseen.laterality}]`)?.focus();
        return;
      }
      const printButton = $("[data-action=quick-print]");
      printButton.disabled = true;
      try {
        const outcome = await saveReviewAndAcknowledge(lease, c);
        if (outcome?.status !== "saved" || !outcome.clean || state.case !== c ||
            state.dirty || disposed || !root.isConnected || outcome.studyId !== c.study_id) return;
        // Printing never locks the case.
        location.hash = "#report/" + encodeURIComponent(c.study_id) + "?print=1&revision=" + outcome.revision;
      } finally {
        if (!disposed && root.isConnected) printButton.disabled = !canEditCanvas();
      }
    };
    $("[data-action=quick-print]").disabled = !canEditCanvas();
    $("[data-action=quick-print]").onclick = triggerQuickPrint;
    $("[data-action=report]").onclick = () => {
      location.hash = "#report/" + encodeURIComponent(c.study_id);
    };
    const canEditFollicles = () => anh && canEditCanvas() && !selecting && !state.busy;
    const rememberFollicleEdit = () => {
      anh.follicleHistory ??= [];
      anh.follicleHistory.push({ marks: anh.manualFollicles ?? null, confirmed: anh.confirmFollicles === true });
      if (anh.follicleHistory.length > 32) anh.follicleHistory.shift();
    };
    const saveFollicleEdit = () => {
      anh.userEdited = true;
      state.dirty = true;
      if (c.report_status === "REVIEWED") c.report_status = "PENDING_RECONFIRMATION";
      saveDraft();
      syncDraftNotice();
      displayMeasurements(anh.measurements);
      syncToolButtons();
      schedule();
    };
    const startFollicleMark = (index = null) => {
      if (!canEditFollicles()) return;
      if (index === null && (anh.manualFollicles?.length ?? 0) >= 128)
        return toast("Đã đạt tối đa 128 dấu nang trên ảnh.", true);
      editingFollicleIndex = index;
      showFollicles = true;
      $("#btnToggleFollicles").setAttribute("aria-pressed", "true");
      $("#btnToggleFollicles").classList.add("primary");
      void act("caliper-follicle");
      toast("Chọn hai đầu đường kính nang trên ảnh.");
    };
    $("#addFollicleMark").onclick = () => startFollicleMark();
    $("#undoFollicleMark").onclick = () => {
      if (!canEditFollicles()) return;
      const previous = anh.follicleHistory?.pop();
      if (!previous) return;
      void act("pan");
      anh.manualFollicles = previous.marks;
      anh.confirmFollicles = previous.confirmed;
      saveFollicleEdit();
    };
    $("#confirmFollicleMarks").onchange = (event) => {
      if (!canEditFollicles() || anh.disposition === "EXCLUDED") return;
      if (event.target.checked && !anh.manualFollicles?.length &&
          !window.confirm("Xác nhận bác sĩ đã rà soát lát cắt này và ghi nhận 0 nang?")) {
        event.target.checked = false;
        return;
      }
      anh.manualFollicles ??= [];
      anh.confirmFollicles = event.target.checked;
      saveFollicleEdit();
    };
    $("#follicleCalibrate").onclick = () => $('[data-action="calibrate"]').click();
    $("#follicleTableBody").onclick = (event) => {
      const button = event.target.closest("button");
      if (!button || !canEditFollicles()) return;
      if (button.dataset.follicleEdit !== undefined) startFollicleMark(Number(button.dataset.follicleEdit));
      if (button.dataset.follicleDelete === undefined) return;
      void act("pan");
      rememberFollicleEdit();
      anh.manualFollicles = anh.manualFollicles.filter((_, index) => index !== Number(button.dataset.follicleDelete));
      anh.confirmFollicles = false;
      saveFollicleEdit();
    };
    $("[data-action=download-follicle-masks]").onclick = async (event) => {
      const selectedImage = anh;
      const selectedCase = state.case;
      const path = savedFollicleBundlePath(selectedImage);
      if (!path) return toast("Chưa có mask đã lưu để tải.", true);
      if (state.dirty) return toast("Hãy lưu thay đổi mask trước khi tải.", true);
      const downloadButton = event.currentTarget;
      downloadButton.disabled = true;
      let objectUrl;
      try {
        objectUrl = await protectedImage(path);
        if (disposed || state.case !== selectedCase || anh !== selectedImage || state.dirty || savedFollicleBundlePath(anh) !== path) {
          if (!disposed && state.case === selectedCase)
            toast("Ảnh hoặc bản rà soát đã thay đổi trong lúc tải. Chọn lại ảnh và thử lại.", true);
          return;
        }
        const anchor = document.createElement("a");
        anchor.href = objectUrl;
        anchor.download = "follicle_masks.zip";
        document.body.append(anchor);
        anchor.click();
        anchor.remove();
      } catch (error) {
        toast(error.message || "Không thể tải gói mask.", true);
      } finally {
        if (objectUrl) setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
        downloadButton.disabled = false;
      }
    };
    const key = (e) => {
      if (document.querySelector("dialog[open]")) return;
      if (e.isComposing || e.keyCode === 229) return;
      const maBamBaoCao = getReportShortcutHash(e, c.study_id, c.review_revision);
      if (maBamBaoCao) {
        e.preventDefault();
        // Ctrl+P explicitly opens a labelled draft, without saving or marking images seen.
        if (!state.busy && !selecting) location.hash = maBamBaoCao;
        return;
      }
      if (state.busy || selecting) return;
      if (
        (e.ctrlKey || e.metaKey || e.altKey) &&
        String(e.key).toLowerCase() === "p"
      )
        return;
      if (e.target?.closest?.("input,textarea,select,[contenteditable],button,a,summary,[role=button],[role=menuitem]")) return;
      if (e.code === "Space") {
        e.preventDefault();
        peek = true;
        syncOverlayVisibility();
        schedule();
        return;
      }
      if (
        (e.ctrlKey || e.metaKey) &&
        ["s", "enter"].includes(e.key.toLowerCase())
      ) {
        e.preventDefault();
        const saveButton = $("[data-action=save-review]");
        if (!saveButton.hidden && !saveButton.disabled) saveCurrentReview();
        return;
      }
      if (isUndoShortcut(e)) {
        e.preventDefault();
        act(e.shiftKey || (e.ctrlKey && e.key.toLowerCase() === "y") ? "redo" : "undo");
        return;
      }
      if (isAutoZoomShortcut(e)) {
        e.preventDefault();
        act("auto-zoom");
        return;
      }
      const oradsVal = getOradsShortcutValue(e);
      if (oradsVal) {
        e.preventDefault();
        const oradsSelect = $("#oradsScore");
        if (oradsSelect && !oradsSelect.disabled) {
          oradsSelect.value = oradsVal;
          if (anh) {
            anh.orads = oradsVal;
            anh.oradsEdited = true;
          }
          changed();
          saveDraft();
          toast(`Đã gán nhanh ${oradsVal}`);
        }
        return;
      }
      if (
        (e.ctrlKey || e.metaKey) &&
        ["z", "y"].includes(e.key.toLowerCase())
      ) {
        e.preventDefault();
        act(e.key.toLowerCase() === "y" || e.shiftKey ? "redo" : "undo");
        return;
      }
      const k = e.key.toLowerCase();
      const map = {
        b: "brush",
        e: "erase",
        c: anh.manualCalipers?.some((caliper) => caliper.label === "D1") ? "caliper-d2" : "caliper-d1",
        h: "pan",
        l: "polygon",
        s: "smooth",
        r: e.shiftKey ? "clear" : "reset",
        f: "fullscreen",
        0: "fit",
      };
      if (map[k]) {
        e.preventDefault();
        act(map[k]);
      } else if (k === "x") act(tool === "erase" ? "brush" : "erase");
      else if (k === "escape" && tool === "caliper-calibrate") void act(toolBeforeCalibration);
      else if (k === "escape" && pendingCaliper) {
        pendingCaliper = null;
        caliperPreviewPoint = null;
        schedule();
      } else if (k === "backspace" && ["caliper-d1", "caliper-d2"].includes(tool)) {
        e.preventDefault();
        const nhan = tool === "caliper-d1" ? "D1" : "D2";
        anh.manualCalipers = (anh.manualCalipers || []).filter((caliper) => caliper.label !== nhan);
        anh.userEdited = true;
        if (c.report_status === "REVIEWED") c.report_status = "PENDING_RECONFIRMATION";
        state.dirty = true;
        saveDraft();
        saveMaskDraft(c, anh);
        syncDraftNotice();
        displayMeasurements(anh.measurements);
        updateImageStatusBadge();
        schedule();
      }
      else if (k === "g") {
        e.preventDefault();
        if (!document.querySelector("#modal[open]")) completePolygon();
      }
      else if (k === "o") {
        e.preventDefault();
        toggleOverlayVisibility();
      }
      else if (["1", "2", "3"].includes(k)) {
        setLayer(Number(k) - 1);
      } else if (k === "k") {
        contour = !contour;
        schedule();
      } else if (k === "c") $("[data-action=compare]").click();
      else if (k === "[" || k === "]") {
        brush = Math.max(2, Math.min(64, brush + (k === "]" ? 2 : -2)));
        $("#brushSize").value = brush;
        $("#brushOutput").value = brush;
        const cur = $("#brushCursorV2");
        if (cur) cur.style.width = cur.style.height = brush * view.scale + "px";
      } else if (["arrowleft", "arrowright"].includes(k)) {
        e.preventDefault();
        select(k === "arrowleft" ? "L" : "R");
      } else if (k === "t" || (k === "p" && !e.shiftKey)) {
        e.preventDefault();
        select(k === "t" ? "L" : "R");
      } else if (k === "n" || (k === "p" && e.shiftKey)) {
        e.preventDefault();
        window.dispatchEvent(
          new CustomEvent("ova:next-case", { detail: k === "n" ? 1 : -1 }),
        );
      } else if (k === "?") location.hash = "#help/shortcuts";
    };
    window.addEventListener("keydown", key, events);
    window.addEventListener(
      "keyup",
      (e) => {
        if (e.code !== "Space" || !peek) return;
        peek = false;
        syncOverlayVisibility();
        schedule();
      },
      events,
    );
    window.addEventListener(
      "blur",
      () => {
        peek = false;
        syncOverlayVisibility();
        end();
        schedule();
      },
      events,
    );
    const observer = new ResizeObserver(() => {
      if (activePointerId !== null) {
        fitAfterPointer = true;
        return;
      }
      fit();
    });
    observer.observe($("#pane"));
    window.addEventListener(
      "ova:lease-lost",
      () => {
        readonly = true;
        $("#leaseLostNotice").hidden = false;
        syncToolButtons();
        researchCandidateUI.resetForSide();
        end();
        state.editing = { caseId: c.study_id, allowed: false };
        syncImageSelectionControls();
        for (const action of [
          "sign",
          "quick-print",
          "save-review",
          "manual",
          "no-lesion",
        ]) {
          const b = $("[data-action=" + action + "]");
          if (b) b.disabled = true;
        }
        $("#notes").disabled = $("#morphology").disabled = true;
        if ($("#iotaMorphology")) $("#iotaMorphology").disabled = true;
        if ($("#oradsScore")) $("#oradsScore").disabled = true;
        $$("[data-chip]").forEach((b) => (b.disabled = true));
      },
      events,
    );
    $("[data-action=lease-reload]").addEventListener("click", () => {
      saveDraft();
      if (anh) saveMaskDraft(c, anh);
      window.location.reload();
    });
    const onVisibilityChange = () => {
      if (!anh) return;
      if (document.hidden) tracker.recordPause(anh.image_id);
      else tracker.recordResume(anh.image_id);
    };
    document.addEventListener("visibilitychange", onVisibilityChange);
    active = {
      select,
      act,
      render: schedule,
      retryPendingReview: async () => {
        const pending = state.pendingReview;
        if (!pending?.draft || pending.caseId !== c.study_id || pending.userId !== state.user?.id ||
            pending.revision !== (c.review_revision ?? 0) || selecting || !navigator.onLine || state.draftConflict) return;
        const outcome = await saveReviewAndAcknowledge(lease, c, { draft: true });
        // The automatic resend must clear the failure shown by the original offline attempt.
        const saveStatus = $('#assessmentSaveStatus');
        if (saveStatus && outcome?.status === 'saved' && outcome.clean === true) {
          saveStatus.dataset.error = '';
          syncDraftNotice();
        }
        return outcome;
      },
    };
    const release = () => {
      disposed = true;
      clearTimeout(clinicalDraftTimer);
      clinicalDraftAbort?.abort();
      closeAddImageDialog?.();
      regionCaliperController?.abort();
      researchCandidateUI.destroy();
      regionReviewUI.destroy();
      document.removeEventListener("visibilitychange", onVisibilityChange);
      if (state.editing?.caseId === c.study_id) state.editing = null;
      lease?.release();
      abort.abort();
      observer.disconnect();
      worker.terminate();
      measurementQueue.dispose();
      for (const item of c.images || []) {
        if (!item.sourceIsObjectUrl || !item.source?.startsWith("blob:")) continue;
        URL.revokeObjectURL(item.source);
        item.source = null;
        item.sourceIsObjectUrl = false;
      }
      clearTimeout(timer);
      cancelAnimationFrame(frame);
      active = null;
      document.body.classList.remove("drawing", "panel-open");
    };
    cleanup = release;
    state.cleanup = release;
    if (state.preferences.layout === "side") {
      comparison = true;
      $("#secondPane").hidden = false;
    }
    if (
      lease?.editable &&
      hasRole("DOCTOR") &&
      (tracker.getStudyId() !== c.study_id || !tracker.getSessionId() || tracker.isComplete())
    ) {
      try {
        const session = await tracker.startSession(
          c.study_id,
          {
            participant_code: state.user.id,
            participant_role: "clinician",
            data_origin: "live",
            local_owner_id: state.user.id,
          },
          {
            "X-Case-Lease-Token": lease.leaseToken(),
            "X-Case-Page-Instance-Id": lease.pageInstanceId,
          },
        );
        state.hitl_session = session.id;
        for (const anh of c.images)
          tracker.startTask(anh.image_id, anh.prediction?.prediction_id ?? null);
      } catch (error) {
        console.warn("HITL session restore notice:", error);
      }
    }
    const initialSide =
      state.side && c.images.some((i) => i.laterality === state.side)
        ? state.side
        : c.images.some((i) => i.laterality === "L")
          ? "L"
          : c.images[0]?.laterality;
    await select(initialSide);
    if (state.dirty) void active?.retryPendingReview();
    return release;
  } catch (e) {
    cleanup();
    const caseNotFound = !caseLoaded && (
      e?.status === 404 || String(e?.message || "").includes("404") || e?.statusText === "Not Found"
    );
    let draftContent = null;
    try {
      draftContent = caseNotFound ? localStorage.getItem(draftKey(id)) : null;
    } catch {
      draftContent = null;
    }
    if (draftContent) {
      root.innerHTML = `<div class="banner warning" role="alert" style="margin:20px;">
        <p><strong>Ca này không còn được phân công cho bạn; bản nháp chưa lưu vẫn ở trên thiết bị.</strong></p>
        <button class="btn small" data-action="download-conflict">Tải bản nháp cục bộ</button>
      </div>` + errorBox(e.message);
      $("[data-action=download-conflict]", root)?.addEventListener("click", () => {
        download(`ban-nhap-ca-${id}.json`, draftContent, "application/json");
      });
    } else {
      root.innerHTML = errorBox(e.message);
    }
    $("[data-action=retry]", root)?.addEventListener("click", () =>
      renderViewer(root, id, { readonly }),
    );
  }
}
