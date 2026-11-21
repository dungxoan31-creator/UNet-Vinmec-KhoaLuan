import { acquireLease } from "./leases.js";
import { organizeAssessment } from "./assessment-layout.js";
import { classificationText, autoAssessmentFill } from "./image-classification.js";
import { logout } from "./auth.js";
import { state, hasRole, setBusy, saveDraft, saveMaskDraft, restoreMaskDrafts, keepServerVersion, draftKey } from "./state.js";
import { bindExamActions, caseActions, changeExamStatus, hasCaseWriteAccess, isReportFinal, moCaBenh, renderCaseDetail } from "./cases.js";
import { renderExamIntake } from "./intake.js?v=20261121-intake";
import { nhanBanGhiBenhNhan } from "./patient-labels.js";
import { protectedImage, request, taiLenTep } from "./api.js";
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
import { openSignoff, saveResearchReview } from "./review.js";
import { tracker, theoDoiSuKienGiaoDien } from "./hitl-tracker.js";
import { imageSourceBitmap } from "./image-source.js";
import { applyCalibrationAck, calibrationConflict, manualCaliperLength as measuredCaliperLength, unavailableMeasurements } from "./measurement-fallback.js";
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

function savedFollicleMarks(image) {
  const review = image?.review;
  const saved = review?.follicle_review ?? review?.hitl_feedback?.follicle_review;
  if (review?.review_status !== "COMPLETED" || review.disposition === "EXCLUDED" || image.disposition === "EXCLUDED" ||
      !saved?.confirmed || !image.confirmFollicles ||
      JSON.stringify(saved.marks) !== JSON.stringify(image.manualFollicles)) return null;
  return saved;
}
// Official ground truth: only the assigned doctor, only for the saved, finalized, unedited mask.
function groundTruthMarkup(anh) {
  const review = anh?.review;
  if (!review?.review_id || state.dirty) return "";
  if (review.ground_truth?.confirmed) return '<span class="badge">Ground truth chính thức</span>';
  if ((review.review_status || "COMPLETED") === "DRAFT" || review.disposition === "EXCLUDED") return "";
  if (!hasRole("DOCTOR") || !state.user?.id || state.case?.assignee_id !== state.user.id)
    return '<span class="muted">Chưa xác nhận ground truth</span>';
  return `<button class="btn small" type="button" data-action="confirm-ground-truth" data-image="${esc(anh.image_id)}" data-review="${esc(review.review_id)}">Xác nhận ground truth</button>`;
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
  let disposed = false,
    cleanup = () => {};
  try {
    const c = await moCaBenh(id);
    if (!root.isConnected) return;
    if (restoreMaskDrafts(c).length) {
      toast("Đã phục hồi bản nháp chưa lưu gần nhất");
    }
    if (state.unattributedMaskDraft) {
      toast("Phát hiện bản nháp mask cũ không ghi nhận người tạo; hệ thống không khôi phục để tránh dùng nhầm. Dữ liệu cũ vẫn được giữ trên thiết bị.", true);
    }
    const recordUiEvent = (...args) => { theoDoiSuKienGiaoDien(...args); };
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
    const workflowEnabled = state.capabilities?.case_workflow === true;
    const workflowStage =
      workflowEnabled
        ? "<li>Ký sơ bộ hai bên</li>"
        : "<li>Lưu kết quả rà soát</li>";
    const signLabel = workflowEnabled ? "Ký sơ bộ" : "Ký sơ bộ (chưa khả dụng)";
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
      ["reset", "history", "Về mask AI (R)"],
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
          ${ button("Hoàn tất ca", "save-review", "primary")}
          <kbd>Ctrl+S</kbd>
        </div>
        <details class="viewer-more-actions">
          <summary class="icon-btn" aria-label="Thao tác khác" title="Thao tác khác">${ icon("menu")}</summary>
          <div class="viewer-more-menu">
            <p class="viewer-export-notice muted small" role="note">Xuất tham khảo đang khóa: cần phê duyệt, consent và khử định danh.</p>
            ${ button("Tải gói mask đã lưu", "download-follicle-masks", "small")}
            ${ button(signLabel, "sign", "small") }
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
          <div class="viewer-hud" aria-label="Thông tin ảnh và số đo">
            <span class="canvas-label" id="sideLabel">Buồng trứng trái · giữ Space xem ảnh gốc</span>
            <div class="measure-strip">
              <div class="measure-values pixel" id="measureValues">
                <div><small>d₁</small><strong id="d1">—</strong></div>
                <div><small>d₂</small><strong id="d2">—</strong></div>
                <div><small>Diện tích</small><strong id="area">—</strong></div>
                <div><small>Nang đã xác nhận</small><strong id="follicleCount" style="color:#ffd166;">—</strong></div>
                <div><small>Nang 2–9 mm</small><strong id="follicleInRange" style="color:#00f0ff;">—</strong></div>
              </div>
              <div class="calibration-controls">
                <span class="badge" id="calibrationBadge" style="display:none"></span>
                ${ button("Hiệu chuẩn thước", "calibrate", "small")}
              </div>
            </div>
          </div>
        </div>
        <div class="viewer-controls">
          <div class="layer-controls" role="group" aria-label="Chế độ xem ảnh">
            ${ ["Gốc", "Mask", "Lớp phủ"].map((nhan, index) => button(nhan, "layer-" + index, "small")).join("")}
            <button type="button" class="btn small" data-action="overlay-visibility" aria-label="Hiện/ẩn lớp phủ AI" aria-pressed="false" title="Hiện hoặc ẩn lớp phủ AI">Lớp phủ AI</button>
            <button type="button" class="btn small primary" data-action="follicle-visibility" id="btnToggleFollicles" aria-pressed="true" hidden>Dấu nang của bác sĩ</button>
            <button type="button" class="btn small" data-action="rerun-ai-model" id="btnRerunAI" title="Chạy suy luận lại bằng mô hình và thiết lập tiền xử lý đã chọn">Chạy lại AI</button>
          </div>
          <details class="view-more">
            <summary class="btn small">Đối chiếu</summary>
            <div class="view-more-menu">
              ${ button("Đường viền", "contour", "small")}
              ${ button("Đối chiếu gốc", "compare", "small")}
              ${ button("Hai bên", "bilateral", "small")}
              ${ button("Mask AI", "ai-compare", "small")}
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
        <div id="groundTruthControl" class="small" aria-live="polite"></div>
        <section class="viewer-tabpanel" id="clinicalPanel" aria-label="Thông tin lâm sàng">
          <div class="clinical-panel-notices">
            <label class="check-row"><input id="manualReviewMode" type="checkbox"> Rà soát thủ công (không dùng kết quả AI)</label>
            <label class="check-row"><input id="excludeReviewImage" type="checkbox"> Loại ảnh này khỏi kết luận</label>
            <label class="field" id="reviewExclusionReasonField" hidden>Lý do loại ảnh<input id="reviewExclusionReason" type="text" maxlength="1000"></label>
            <div id="localReviewDraftNotice" class="banner warning small local-review-draft-notice" ${state.dirty && !state.draftConflict ? "" : "hidden"} role="status" aria-live="polite">
              Bản nháp chưa được lưu lên máy chủ.
            </div>
            <div id="leaseLostNotice" class="banner warning small lease-lost-notice" ${lease && !lease.editable ? "" : "hidden"} role="alert" aria-live="assertive">
              <span>${lease && !lease.editable ? esc(lease.label) : "Mất kết nối hoặc quyền chỉnh sửa đã hết hạn."} Bản nháp vẫn giữ trên thiết bị.</span>
              ${button("Tải lại ca và thử tiếp", "lease-reload", "small")}
            </div>
            ${ (!lease || lease.editable) && c.report_status === "LOCKED" ? '<div class="banner info small" role="status">Ca khám đã được khóa hồ sơ lâm sàng. Dữ liệu và hình ảnh ở chế độ chỉ đọc.</div>' : ""}
            ${ c.reason ? '<div class="banner warning small">Yêu cầu sửa: ' + esc(c.reason) + "</div>" : ""}
            ${ state.draftConflict ? '<div class="banner warning small">Bản nháp cục bộ xung đột (gồm mask nếu có). Đang hiển thị bản máy chủ; chỉnh sửa bị khóa cho đến khi chọn xử lý.' + button("Tải bản nháp cục bộ xung đột", "download-conflict", "small") + button("Dùng bản máy chủ, lưu bản sao cục bộ", "keep-server", "small") + "</div>" : ""}
          </div>
          <div id="viewerWarnings"></div>
          <section id="assessmentSummary" class="assessment-group" aria-label="Tóm tắt kết quả">
            <dl id="assessmentSummaryList" class="small"></dl>
            <p id="imageClassification" class="small" role="status" style="white-space:pre-wrap;overflow-wrap:anywhere"></p>
            <button type="button" id="btnApplyAutoAssessment" class="btn small primary" hidden>⚡ Điền gợi ý AI vào ô trống</button>
          </section>
          <h3>Phân loại hình thái &amp; nguy cơ</h3>
          <label class="field">Hình thái tổn thương
            <select id="iotaMorphology">
              <option value="">-- Chọn hình thái --</option>
              <option value="Nang đơn thùy dịch trong">Nang đơn thùy dịch trong (Unilocular Anechoic)</option>
              <option value="Nang nhiều thùy">Nang nhiều thùy (Multilocular)</option>
              <option value="Nang đơn thùy có phần đặc">Nang đơn thùy có phần đặc (Unilocular-Solid)</option>
              <option value="Nang nhiều thùy có phần đặc">Nang nhiều thùy có phần đặc (Multilocular-Solid)</option>
              <option value="Khối u đặc">Khối u đặc (Solid Tumor)</option>
            </select>
          </label>
          <label class="field">Phân tầng ACR O-RADS do bác sĩ chọn
            <select id="oradsScore" aria-describedby="oradsHelp">
              <option value="">Chưa đánh giá</option>
              <option value="O-RADS 1">O-RADS 1 - Bình thường / Nang sinh lý (≤30 mm, tiền mãn kinh)</option>
              <option value="O-RADS 2">O-RADS 2 - Lành tính (&lt;1% nguy cơ)</option>
              <option value="O-RADS 3">O-RADS 3 - Nguy cơ thấp (1% - &lt;10%)</option>
              <option value="O-RADS 4">O-RADS 4 - Nguy cơ trung bình (10% - &lt;50%)</option>
              <option value="O-RADS 5">O-RADS 5 - Nguy cơ cao (≥50%)</option>
            </select>
          </label>
          <p id="oradsAiReference" class="muted small" hidden></p>
          <p id="oradsHelp" class="visually-hidden">Lựa chọn này do bác sĩ nhập; hệ thống không tự suy luận O-RADS. Để trống khi chưa đủ thông tin.</p>
          <details id="follicleReference"><summary>Điều kiện áp dụng</summary><p class="muted small">Theo ACR O-RADS US v2022, nang đơn giản ≤30 mm: tiền mãn kinh → O-RADS 1, sau mãn kinh → O-RADS 2; &gt;30 đến &lt;100 mm → O-RADS 2; ≥100 mm → O-RADS 3. Cần bác sĩ xác nhận hình thái và tình trạng mãn kinh; thiếu dữ liệu thì chưa phân tầng.</p></details>
          <div class="chips clinical-morphology-chips">${ ["Dạng nang", "Dạng đặc", "Hỗn hợp", "Bóng cản âm"].map((nhan) => '<button type="button" class="chip" data-chip="' + esc(nhan) + '">' + esc(nhan) + "</button>").join("")}<span id="customChipsWrap"></span><button type="button" class="chip chip-add" data-action="add-chip" title="Thêm đặc điểm mới">+ Thêm</button></div>
          <label class="field">Mô tả hình thái
            <input id="morphology" maxlength="100" placeholder="Chi tiết âm vang, vách ngăn...">
          </label>
          <label class="field">Nhận định của bác sĩ
            <textarea id="notes" rows="2" placeholder="Kết luận hoặc lưu ý theo dõi..."></textarea>
          </label>
          <div id="reviewContentWarning" class="banner warning small" hidden>
            <p id="reviewContentWarningText" role="alert"></p>
            <label id="reviewContentAckLabel"><input type="checkbox" id="reviewContentAck"> Tôi đã kiểm tra nhận định và bối cảnh của ghi chú/O-RADS.</label>
          </div>
          <details class="clinical-mask-menu">
            <summary class="btn small" aria-label="Thao tác với mask" title="Thao tác với mask">Mask ▾</summary>
            <div class="clinical-actions">
              ${ button("Không có vùng tổn thương cần phân đoạn", "no-lesion", "small")}
              ${ button("Xóa phân đoạn và vẽ lại", "manual", "small")}
            </div>
          </details>
          <p id="saveReviewHint" class="muted small" aria-live="polite"></p>
          <p id="segmentationState" class="small" role="status"></p>
          <p class="muted small clinical-mask-note">Mask rỗng ghi nhận vùng phân đoạn rỗng; bác sĩ tiếp tục rà soát trên ảnh gốc.</p>
          <div id="researchCandidateMount"></div>
          <div id="regionReviewMount"></div>
          <p id="regionCaliperStatus" class="muted small" role="status" aria-live="polite">Caliper theo vùng chỉ lưu sau khi chọn snapshot vùng đã xác nhận.</p>
          <button id="regionCaliperRetry" class="btn small" type="button" hidden>Thử lưu lại caliper chưa xác nhận</button>
          <details>
            <summary class="small">Nguồn mô hình</summary>
              <p id="modelHash" class="mono"></p>
          </details>
          <details id="folliclePanel">
            <summary>Đếm nang noãn</summary>
            <div class="follicle-panel-content" style="padding:6px 0;font-size:12px;">
              <button type="button" class="btn small" id="addFollicleMark">Đánh dấu nang</button>
              <button type="button" class="btn small" id="undoFollicleMark" disabled>Hoàn tác dấu nang</button>
              <label><input type="checkbox" id="confirmFollicleMarks"> Xác nhận danh sách nang trên lát cắt này</label>
              <p class="muted" id="follicleEditStatus" role="status"></p>
              <div style="display:flex;justify-content:space-between;margin-bottom:4px;">
                <span>Số nang trên lát cắt:</span>
                <strong id="folliclePanelTotal">—</strong>
              </div>
              <div style="display:flex;justify-content:space-between;margin-bottom:4px;">
                <span>Nang 2–9 mm:</span>
                <strong id="folliclePanelRange">—</strong>
              </div>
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
                    <tr><td colspan="4" style="text-align:center;color:#888;padding:4px;">Chưa có dữ liệu nang</td></tr>
                  </tbody>
                </table>
              </div>
              <p class="muted small" style="margin-top:6px;font-size:11px;line-height:1.35;">
                Một nang có thể xuất hiện trên nhiều lát cắt. Số nang đã xác nhận chỉ áp dụng cho ảnh này.
              </p>
            </div>
          </details>
          <details id="ovaryVolumePanel">
            <summary>Thể tích buồng trứng (D₁ × D₂ × D₃)</summary>
            <p class="muted small">Đặt caliper D1, D2 trên buồng trứng ở mặt cắt dọc (ảnh này); D₃ lấy từ caliper D1 của ảnh mặt cắt ngang cùng bên, cùng lượt khám.</p>
            <label class="field">Ảnh lấy D₃<select id="ovaryVolumeD3"></select></label>
            <p id="ovaryVolumeResult" class="small" role="status" aria-live="polite"></p>
          </details>
          <details>
            <summary class="small">Lịch sử chỉnh sửa</summary>
            <ol id="historyList" class="small"></ol>
          </details>
          <h3>Trạng thái rà soát</h3>
          <ol class="timeline"><li>AI đề xuất phân đoạn</li><li>Bác sĩ đã hiệu chỉnh</li>${ workflowStage}</ol>
        </section>
      </aside>
    </div>`;
    organizeAssessment(root);
    const orads1Option = $("#oradsScore").querySelector('option[value="O-RADS 1"]');
    if (orads1Option) orads1Option.textContent = ORADS1_OPTION_LABEL;
    const orads0Option = new Option(ORADS0_OPTION_LABEL, "O-RADS 0");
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
      recordUiEvent(c.study_id, "field_edit", { field: "review_consistency_ack", source: "manual" });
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
        window.dispatchEvent(new CustomEvent("ova:rerender"));
      };
    }
    const canvas = $("#viewport"),
      ctx = canvas.getContext("2d"),
      second = $("#secondViewport"),
      secondCtx = second.getContext("2d");
    const canSign = () => workflowEnabled && hasCaseWriteAccess(c) &&
      c.exam_status === "COMPLETED" && c.report_status === "REVIEWED" &&
      !state.busy && !state.dirty && canReviewFullCase();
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
      editingFollicleIndex = null,
      toolBeforeCalibration = "brush",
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
      const notice = $("#localReviewDraftNotice");
      if (notice) notice.hidden = !state.dirty || Boolean(state.draftConflict);
      const status = $('#assessmentSaveStatus');
      if (status && status.dataset.saving !== 'true') {
        if (status.dataset.error === 'true') status.textContent = 'Lưu không thành công';
        else if (state.dirty) status.textContent = 'Chưa lưu';
        else if (anh?.review?.review_id) status.textContent = anh.review.review_status === 'DRAFT'
          ? 'Bản nháp đã lưu trên máy chủ' : 'Đã hoàn tất rà soát';
        else if (status.dataset.error !== 'true') status.textContent = 'Chưa lưu';
      }
      const gtControl = $('#groundTruthControl');
      if (gtControl) {
        const gtHtml = groundTruthMarkup(anh);
        if (gtControl.dataset.html !== gtHtml) {
          gtControl.dataset.html = gtHtml;
          gtControl.innerHTML = gtHtml;
        }
      }
      const phanDoan = $('#segmentationState');
      if (phanDoan) phanDoan.textContent = anh?.mask?.some(Boolean)
        ? 'Vùng tổn thương: có phân đoạn'
        : 'Chưa có vùng phân đoạn';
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
        rerun.disabled = blocked || state.dirty || Boolean(anh?.review);
        rerun.title = state.dirty || anh?.review
          ? "Giữ nguyên mask đã rà soát hoặc bản nháp đang chỉnh sửa."
          : "Phân tích lại bằng checkpoint đã xác minh, với tiền xử lý mặc định.";
      }
      $("#btnApplyAutoAssessment").disabled = blocked;
      for (const id of ["notes", "morphology", "iotaMorphology", "oradsScore", "reviewContentAck"])
        if ($("#" + id)) $("#" + id).disabled = blocked;
      $("[data-action=quick-print]").disabled = blocked;
      $("[data-action=save-review]").disabled = blocked || !c.images.every(i => i.seen);
      $("[data-action=save-review]").title = !canReviewFullCase()
        ? (c.ovary_side === 'BOTH' ? 'Vui lòng hoàn tất đánh giá hai bên trước khi tiếp tục.' : 'Vui lòng xem đủ ảnh trước khi lưu.') : '';
      const unseen = c.images.filter(i => !i.seen).length;
      $("#saveReviewHint").textContent = unseen ? `Còn ${unseen}/${c.images.length} ảnh chưa xem` : $("[data-action=save-review]").title;
      $("[data-action=calibrate]").disabled = blocked || !state.editing?.leaseToken;
      if ($("[data-action=sign]")) $("[data-action=sign]").disabled = !canSign();
      $("[data-action=manual]").hidden = !editable;
      $("[data-action=no-lesion]").hidden = !editable;
      $("[data-action=manual]").disabled = blocked;
      $("[data-action=no-lesion]").disabled = blocked;
      $(".clinical-mask-menu").hidden = !editable;
      $$('[data-chip]').forEach((button) => { button.disabled = blocked; });
      syncCaseActions();
    };
    const canEditCanvas = () =>
      !disposed &&
      !readonly &&
      state.editing?.caseId === c.study_id &&
      state.editing.allowed &&
      c.exam_status === "IN_PROGRESS" && !isReportFinal(c);
    function renderClassification() {
      const result = anh?.prediction?.ai_diagnosis;
      $("#imageClassification").textContent = result ? classificationText(result) : 'Chưa có kết quả phân tích AI';
      $("#classificationProvenance").textContent = result?.provenance
        ? `Phân loại ảnh: ${result.provenance.model || 'Chưa ghi nhận'} · SHA-256: ${result.provenance.checkpoint_sha256 || 'Chưa ghi nhận'}` : '';
      const savedSuggestion = anh?.prediction?.auto_assessment;
      const goiY = savedSuggestion?.label === "normal_ovary" || result?.suggested_label === "normal_ovary"
        ? null : savedSuggestion;
      const autoApply = $("#btnApplyAutoAssessment");
      autoApply.hidden = !goiY;
      autoApply.classList.toggle("danger", Boolean(goiY?.critical_alert));
      autoApply.title = goiY?.critical_alert ? "CRITICAL_ALERT: AI gợi ý nguy cơ ác tính cao" : "Gợi ý RUO, bác sĩ cần rà soát trước khi lưu";
      const oradsReference = $("#oradsAiReference");
      oradsReference.hidden = !goiY?.suggested_orads;
      oradsReference.textContent = goiY?.suggested_orads
        ? `AI tham khảo (chưa xác nhận): ${goiY.suggested_orads}. Bác sĩ tự chọn phân tầng chính thức.` : "";
      autoApply.onclick = () => {
        if (!goiY || !canEditCanvas() || state.busy || selecting) return;
        const current = Object.fromEntries(["iotaMorphology", "morphology", "notes"].map((id) => [id, $("#" + id).value]));
        const { fill, kept } = autoAssessmentFill(goiY, current);
        const source = "ai_suggested_autofill";
        for (const [id, value] of Object.entries(fill)) {
          const field = $("#" + id);
          field.value = value;
          field.dispatchEvent(new CustomEvent(field.tagName === "SELECT" ? "change" : "input", { detail: { source } }));
        }
        recordUiEvent(c.study_id, "field_edit", { field: "auto_assessment", label: goiY.label, value: goiY.suggested_iota, source });
        const keptNote = kept.length ? " Giữ nguyên ô bác sĩ đã nhập." : "";
        toast((goiY.critical_alert
          ? "CẢNH BÁO: AI gợi ý nguy cơ ác tính cao. Đã điền gợi ý AI vào ô trống; O-RADS do bác sĩ chọn."
          : "Đã điền gợi ý AI vào ô trống; O-RADS do bác sĩ chọn.") + keptNote, Boolean(goiY.critical_alert));
      };
    }
    const syncToolButtons = () => {
      root.classList.toggle("viewer-readonly", !canEditCanvas());
      $$('[data-tool]').forEach((button) => {
        const viewOnlyTool = ['fit', 'pan', 'fullscreen'].includes(button.dataset.tool);
        button.disabled = !anh || selecting || state.busy || (!canEditCanvas() && !viewOnlyTool);
      });
      const blocked = !anh || selecting || state.busy || !canEditCanvas();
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
    const canAddImage = () => state.case === c && canEditCanvas();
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
            if (!item) return `${nhan}: chưa đo`;
            return item.diameter_mm == null
              ? `${nhan}: ${Number(item.diameter_px).toFixed(1)} px · mm chưa khả dụng`
              : `${nhan}: ${Number(item.diameter_mm).toFixed(1)} mm (${Number(item.diameter_px).toFixed(1)} px)`;
          };
          $("#regionCaliperStatus").textContent = `${describe("D1")} · ${describe("D2")}`;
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

            // Follicle boundary circle
            context.beginPath();
            context.arc(cx, cy, r, 0, Math.PI * 2);
            context.strokeStyle = "#101820";
            context.lineWidth = 3.5 / view.scale;
            context.stroke();
            context.strokeStyle = "#ffd166";
            context.lineWidth = 1.8 / view.scale;
            context.stroke();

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
        const spacingMm = anh.measurements?.calibrated === true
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
      const physical = m.calibrated === true;
      const format = (value, unit) =>
        Number.isFinite(value) ? `${value.toFixed(1)} ${unit}` : `chưa có ${unit}`;
      const hasMarkedPixels = anh.mask?.some((value) => value > 0) ?? false;
      const side = state.side === "L" ? "trái" : "phải";
      const maskStatus = hasMarkedPixels
        ? "Mask có vùng được đánh dấu."
        : "Mask rỗng, chưa có vùng được đánh dấu.";
      const measurementStatus = m._pending
        ? "Các số đo đang được cập nhật."
        : anh.manualCalipers?.length
          ? `Caliper bác sĩ đã đặt: ${anh.manualCalipers.map(item => `${item.label} ${format(manualCaliperLength(item, physical), physical ? "milimét" : "pixel")}`).join("; ")}. `
          : `Proxy mask D1 ${format(physical ? m.max_diameter_mm : m.max_diameter_px, physical ? "milimét" : "pixel")}; ` +
          `D2 ${format(physical ? m.ortho_diameter_mm : m.ortho_diameter_px, physical ? "milimét" : "pixel")}; ` +
          `diện tích ${format(physical ? m.total_area_cm2 : m.total_area_px, physical ? "centimét vuông" : "pixel vuông")}.`;
      const calibrationStatus = physical
        ? m.calibration_source === "DICOM"
          ? "Hiệu chuẩn từ DICOM."
          : ["MANUAL", "manual_caliper"].includes(m.calibration_source)
            ? "Hiệu chuẩn nhập tay."
            : "Đã có thang đo; nguồn hiệu chuẩn đang chờ xác nhận."
        : "Hiệu chuẩn px→mm: nhập pixel spacing để xem số đo theo đơn vị thực; hiện hiển thị px.";
      summary.textContent =
        `Ảnh siêu âm buồng trứng ${side}. ${maskStatus} ${measurementStatus} ${calibrationStatus} ` +
        "Mask là phân đoạn hỗ trợ rà soát hình ảnh. " +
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
        badgeEl.textContent = anh.review.result_source === "MANUAL" ? "Đã hoàn tất · thủ công" : "Đã hoàn tất · có AI hỗ trợ";
        badgeEl.className = "badge info small";
        badgeEl.title = anh.review.disposition === "EXCLUDED" ? "Ảnh bị loại khỏi kết luận" : "Bản rà soát đã lưu trên máy chủ";
      } else if (anh.userEdited) {
        badgeEl.textContent = "Bác sĩ đã chỉnh sửa";
        badgeEl.className = "badge warning small";
        badgeEl.title = "Bác sĩ đã chỉnh sửa kết quả trên ảnh này";
      } else if (!anh.prediction?.prediction_id || anh.manualReview) {
        badgeEl.textContent = "Thủ công · chưa hoàn tất";
        badgeEl.className = "badge small";
        badgeEl.title = "Có thể lưu bản nháp lên máy chủ khi chưa có AI";
      } else if (anh.orads || anh.seen) {
        badgeEl.textContent = "Đã xem · chờ hoàn tất";
        badgeEl.className = "badge info small";
        badgeEl.title = "Bác sĩ đã rà soát ảnh này";
      } else {
        badgeEl.textContent = "AI · chưa rà soát";
        badgeEl.className = "badge small";
        badgeEl.title = "Kết quả phân đoạn do AI đề xuất ban đầu";
      }
    };
    const updateViewerWarnings = () => {
      const count = anh.mask ? components(anh.mask).length : 0;
      // Most actionable first; one compact line instead of stacked banners.
      const warnings = [
        anh.iqa?.is_acceptable === false ? "Chất lượng ảnh thấp" : "",
        typeof anh.measurements?.warning === "string" ? anh.measurements.warning : "",
        count > 1 ? `${count} vùng mask tách rời – kiểm tra từng vùng` : "",
        anh.workerMeas?.touches ? "Mask chạm biên ảnh" : "",
      ].filter(Boolean);
      const host = $("#viewerWarnings");
      const html = warnings.length
        ? `<details class="viewer-warning-summary"><summary>${esc(warnings[0])}${warnings.length > 1 ? ` · +${warnings.length - 1}` : ""}</summary><ul>${warnings.map((value) => `<li>${esc(value)}</li>`).join("")}</ul></details>`
        : "";
      if (host.dataset.html === html) return;
      const wasOpen = host.querySelector("details")?.open;
      host.dataset.html = html;
      host.innerHTML = html;
      if (wasOpen && host.querySelector("details")) host.querySelector("details").open = true;
    };
    const autoFillMorphology = (m, d1, d2, area) => {
      const morphology = $("#morphology");
      if (!morphology || !anh || !m || m._pending) return;
      if (!canEditCanvas() || state.busy || selecting || anh.morphologyEdited || anh.review) return;
      if (morphology.value.trim() && morphology.value !== anh.autoMorphologyDesc) return;
      const side = anh.laterality === "L" ? " bên trái" : anh.laterality === "R" ? " bên phải" : "";
      const regions = anh.mask ? components(anh.mask).length : 0;
      const calibrated = m.calibrated === true;
      const unit = calibrated ? "mm" : "px";
      const dimensions = [["D1", d1], ["D2", d2]]
        .filter(([, value]) => Number.isFinite(value) && value > 0)
        .map(([label, value]) => `${label} ${value.toFixed(calibrated ? 1 : 0)} ${unit}`);
      if (Number.isFinite(area) && area > 0)
        dimensions.push(`diện tích ${area.toFixed(calibrated ? 1 : 0)} ${calibrated ? "cm²" : "px²"}`);
      const suggestion = anh.prediction?.auto_assessment;
      const morphologyHint = suggestion?.label !== "normal_ovary" &&
        anh.prediction?.ai_diagnosis?.suggested_label !== "normal_ovary" ? suggestion?.suggested_morphology_desc : null;
      const lines = [];
      const source = anh.manualCalipers?.length ? "caliper bác sĩ" : anh.manualReview ? "từ mask bác sĩ" : "AI";
      if (dimensions.length) lines.push(`Số đo ${source}${side}: ${dimensions.join(" · ")}${calibrated ? "" : " · chưa hiệu chuẩn"}.`);
      if (regions > 1) lines.push(`Mask có ${regions} vùng.`);
      if (!anh.manualReview && typeof morphologyHint === "string" && morphologyHint.trim())
        lines.push(`Gợi ý hình thái AI (RUO, chưa xác nhận): ${morphologyHint}.`);
      const text = lines.join(" ");
      if (morphology.value !== text) {
        morphology.value = anh.morphologyDesc = anh.autoMorphologyDesc = text;
        // CustomEvent: a plain Event drops `detail`, which would mark the auto-draft as a doctor edit.
        morphology.dispatchEvent(new CustomEvent("input", { bubbles: true, detail: { system: true } }));
      }
    };
    const updateAssessmentSummary = () => {
      const list = $("#assessmentSummaryList");
      if (!list || !anh) return;
      const index = c.images.indexOf(anh);
      const count = $("#follicleCount")?.textContent;
      const measured = anh.mask?.some(Boolean) || anh.manualCalipers?.length;
      const size = measured ? [$("#d1").textContent, $("#d2").textContent].filter((v) => v && v !== "—").join(" × ") : "";
      const rows = [
        ["Vị trí", `${anh.laterality === "L" ? "Buồng trứng trái" : anh.laterality === "R" ? "Buồng trứng phải" : "Chưa xác định bên"} · ảnh ${index + 1}/${c.images.length}`],
        ["Tuổi lúc khám", Number.isInteger(c.patient_age) ? `${c.patient_age} tuổi` : ""],
        ["Kích thước", size ? size + (anh.measurements?.calibrated === true ? "" : " (chưa hiệu chuẩn)") : ""],
        ["Phân đoạn", anh.mask?.some(Boolean) ? "Có vùng tổn thương" : "Chưa có vùng phân đoạn"],
        ["Số nang", count && count !== "—" ? count : ""],
        ["Thể tích", $("#ovaryVolumeResult")?.textContent.startsWith("V =") ? $("#ovaryVolumeResult").textContent.split("≈").pop().trim() : ""],
      ].filter(([, value]) => value);
      const html = rows.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("");
      if (list.dataset.html !== html) { list.dataset.html = html; list.innerHTML = html; }
    };
    const displayMeasurements = (m) => {
      if (!m) return;
      const physical = m.calibrated === true;
      const manual = anh.manualCalipers || [];
      const d1 = manual.find((item) => item.label === "D1");
      const d2 = manual.find((item) => item.label === "D2");
      const d1Num = d1 ? manualCaliperLength(d1, physical) : (manual.length ? null : physical ? m.max_diameter_mm : m.max_diameter_px);
      const d2Num = d2 ? manualCaliperLength(d2, physical) : (manual.length ? null : physical ? m.ortho_diameter_mm : m.ortho_diameter_px);
      const areaNum = physical ? m.total_area_cm2 : m.total_area_px;

      if (physical) {
        $("#d1").textContent = Number.isFinite(d1Num) ? `${d1Num.toFixed(1)} mm` : "—";
        $("#d2").textContent = Number.isFinite(d2Num) ? `${d2Num.toFixed(1)} mm` : "—";
        $("#area").textContent = Number.isFinite(areaNum) ? `${areaNum.toFixed(1)} cm²` : "—";
        $("#d1").title = d1 ? "Caliper D1 thủ công (đã hiệu chuẩn)" : "";
        $("#d2").title = d2 ? "Caliper D2 thủ công (đã hiệu chuẩn)" : "";
        $("#area").title = "";
      } else {
        // Pixel values stay visible but are never shown as mm.
        const pxTitle = "Chưa hiệu chuẩn: đơn vị pixel, chưa dùng được làm số đo lâm sàng.";
        $("#d1").textContent = Number.isFinite(d1Num) ? `${d1Num.toFixed(0)} px` : "—";
        $("#d2").textContent = Number.isFinite(d2Num) ? `${d2Num.toFixed(0)} px` : "—";
        $("#area").textContent = Number.isFinite(areaNum) ? `${Math.round(areaNum)} px²` : "—";
        for (const id of ["d1", "d2", "area"]) $("#" + id).title = $("#" + id).textContent === "—" ? "" : pxTitle;
      }
      $("#measureValues").classList.toggle("pixel", !physical);
      updateImageStatusBadge();
      const marks = anh.manualFollicles ?? [];
      const saved = savedFollicleMarks(anh);
      const spacing = saved?.pixel_spacing_mm;
      const calibratedFollicles = Number.isFinite(spacing) && spacing > 0;
      const diameters = marks.map(({points: [a, b]}) => Math.hypot(b[0] - a[0], b[1] - a[1]));
      const inRange = (px) => calibratedFollicles && px * spacing >= 2 && px * spacing <= 9;
      const follicleDisplay = follicleCountDisplay(saved ? {
        region_semantics: "CONFIRMED", count: marks.length, count_in_range: diameters.filter(inRange).length,
      } : m.follicles?.analysis_status === "FAILED" ? m.follicles
        : m.follicles ? { count: 0 } : null, calibratedFollicles);
      $("#btnToggleFollicles").hidden = marks.length === 0;
      $("#confirmFollicleMarks").checked = anh.confirmFollicles === true;
      $("#follicleEditStatus").textContent = !saved && Array.isArray(anh.manualFollicles)
        ? "Hoàn tất rà soát để lưu xác nhận số nang." : "";
      const fCountEl = $("#follicleCount");
      const fRangeEl = $("#follicleInRange");
      if (fCountEl) {
        fCountEl.textContent = follicleDisplay.count;
        fCountEl.title = follicleDisplay.total;
      }
      if (fRangeEl) {
        fRangeEl.textContent = follicleDisplay.inRange;
        fRangeEl.title = follicleDisplay.range;
      }

      const fPanelTotal = $("#folliclePanelTotal");
      const fPanelRange = $("#folliclePanelRange");
      if (fPanelTotal) fPanelTotal.textContent = follicleDisplay.total;
      if (fPanelRange) fPanelRange.textContent = follicleDisplay.range;

      const fTbody = $("#follicleTableBody");
      if (fTbody) {
        if (marks.length === 0) {
          fTbody.innerHTML = `<tr><td colspan="4" style="text-align:center;color:#888;padding:4px;">${esc(follicleDisplay.empty)}</td></tr>`;
        } else {
          fTbody.innerHTML = diameters.map((px, index) => {
            const diam = calibratedFollicles ? `${(px * spacing).toFixed(1)} mm` : `${px.toFixed(0)} px`;
            return `<tr style="border-bottom:1px solid rgba(255,255,255,0.05);">
              <td style="padding:2px 4px;font-weight:bold;color:#ffd166;">Nang ${index + 1}</td>
              <td style="padding:2px 4px;">${diam}</td>
              <td style="padding:2px 4px;">${inRange(px) ? "Có" : "—"}</td>
              <td><button type="button" class="btn small" data-follicle-edit="${index}">Đặt lại</button>
                <button type="button" class="btn small" data-follicle-delete="${index}">Xóa</button></td>
            </tr>`;
          }).join("");
        }
      }
      syncToolButtons();
      const calBadge = $("#calibrationBadge");
      if (calBadge) {
        calBadge.textContent = manual.length
          ? `Caliper bác sĩ · ${physical ? (m.calibration_source === "DICOM" ? "DICOM" : ["MANUAL", "manual_caliper"].includes(m.calibration_source) ? "nhập tay" : "nguồn chưa xác định") : "px"}`
          : physical
          ? m.calibration_source === "DICOM"
            ? "Đã hiệu chuẩn DICOM"
            : ["MANUAL", "manual_caliper"].includes(m.calibration_source) ? "Đã hiệu chuẩn (nhập tay)"
            : m.calibration_source === "auto_scalebar" ? "Thước ảnh tự động · cần xác nhận" : "Nguồn chưa xác định"
          : "Chưa hiệu chuẩn (pixel)";
        // Keep the clinician's choice visible: a manual scale that differs from DICOM shows both values.
        const lech = physical && m.calibration_source !== "DICOM" ? anh?.calibration_conflict : null;
        if (lech) calBadge.textContent += ` · lệch DICOM ${lech.relative_difference_pct}%`;
        calBadge.title = lech
          ? `Nhập tay ${lech.manual_pixel_spacing_mm} mm/pixel; DICOM ${lech.dicom_pixel_spacing_mm} mm/pixel (lệch ${lech.relative_difference_pct}%, ngưỡng ${lech.threshold_pct}%).`
          : "";
        calBadge.style.display = "";
      }
      updateAccessibleImageSummary(m);
      updateViewerWarnings();
      renderOvaryVolume();
      autoFillMorphology(m, d1Num, d2Num, areaNum);
      updateAssessmentSummary();
    };
    const calibratedCaliperMm = (item, nhan) => {
      const caliper = item.manualCalipers?.find((value) => value.label === nhan);
      if (!caliper || item.measurements?.calibrated !== true) return null;
      const value = measuredCaliperLength(caliper, true, item.measurements.pixel_spacing_mm ?? item.pixel_spacing_mm);
      return Number.isFinite(value) && value > 0 ? value : null;
    };
    const renderOvaryVolume = () => {
      const select = $("#ovaryVolumeD3"), result = $("#ovaryVolumeResult");
      if (!select || !anh) return;
      const d1 = calibratedCaliperMm(anh, "D1"), d2 = calibratedCaliperMm(anh, "D2");
      const candidates = c.images
        .filter((item) => item !== anh && item.laterality === anh.laterality)
        .map((item) => ({ item, d3: calibratedCaliperMm(item, "D1") }))
        .filter((value) => value.d3 != null);
      select.innerHTML = '<option value="">-- Chọn ảnh mặt cắt ngang --</option>' + candidates
        .map(({ item, d3 }) => `<option value="${esc(item.image_id)}">Ảnh ${c.images.indexOf(item) + 1} · D1 ${d3.toFixed(1)} mm</option>`)
        .join("");
      // Max 2 images per case, so the same-side candidate is unambiguous; doctor can still change it.
      select.value = candidates.some((value) => value.item.image_id === ovaryVolumeD3Id) ? ovaryVolumeD3Id : (candidates[0]?.item.image_id ?? "");
      select.onchange = () => { ovaryVolumeD3Id = select.value || null; renderOvaryVolume(); updateAssessmentSummary(); };
      const chosen = candidates.find((value) => value.item.image_id === select.value);
      // Prolate ellipsoid V = pi/6 * D1 * D2 * D3, mm^3 -> mL.
      const volume = d1 && d2 && chosen ? (Math.PI / 6) * d1 * d2 * chosen.d3 / 1000 : null;
      result.textContent = volume != null
        ? `V = π/6 × ${d1.toFixed(1)} × ${d2.toFixed(1)} × ${chosen.d3.toFixed(1)} mm ≈ ${volume.toFixed(2)} mL`
        : !(d1 && d2) ? "Cần caliper D1 và D2 đã hiệu chuẩn mm trên ảnh này."
        : candidates.length ? "Chọn ảnh mặt cắt vuông góc để lấy D₃."
        : "Cần một ảnh khác cùng bên có caliper D1 đã hiệu chuẩn mm.";
      // Auto-draft the volume line into notes: replace our own previous line, never re-add one the doctor removed,
      // and skip when the other same-side image already carries a volume line.
      const notes = $("#notes");
      if (volume == null || !canEditCanvas() || state.busy || selecting || document.activeElement === notes) return;
      const text = `Thể tích buồng trứng ${anh.laterality === "L" ? "trái" : "phải"} ≈ ${volume.toFixed(2)} mL ` +
        `(D1 ${d1.toFixed(1)} × D2 ${d2.toFixed(1)} mm ảnh ${c.images.indexOf(anh) + 1}; D3 ${chosen.d3.toFixed(1)} mm ảnh ${c.images.indexOf(chosen.item) + 1}; π/6·D1·D2·D3).`;
      const current = anh.notes || "";
      const hasVolumeLine = (value) => /Thể tích buồng trứng (trái|phải) ≈/.test(value || "");
      let next = null;
      if (anh.autoVolumeNote) {
        if (anh.autoVolumeNote !== text && current.includes(anh.autoVolumeNote)) next = current.replace(anh.autoVolumeNote, text);
      } else if (!anh.review?.review_id && !hasVolumeLine(current) &&!c.images.some((item) => item !== anh && item.laterality === anh.laterality && hasVolumeLine(item.notes))) {
        next = current.trim() ? `${current}\n${text}` : text;
      }
      if (next === null) return;
      anh.autoVolumeNote = text;
      notes.value = anh.notes = next;
    };
    const manualCaliperLength = (caliper, physical) => {
      const spacing = anh.measurements?.pixel_spacing_mm ?? anh.pixel_spacing_mm;
      return measuredCaliperLength(caliper, physical, spacing);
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
          ? `${phanHoi.label} đã lưu: ${Number(phanHoi.diameter_px).toFixed(1)} px; không có hiệu chuẩn mm hợp lệ.`
          : `${phanHoi.label} đã lưu: ${Number(phanHoi.diameter_mm).toFixed(1)} mm (${Number(phanHoi.diameter_px).toFixed(1)} px).`;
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
        // Show "Đang cập nhật..." placeholders immediately
        $("#d1").textContent = "Đang cập nhật…";
        $("#d2").textContent = "Đang cập nhật…";
        $("#area").textContent = "Đang cập nhật…";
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
      if ($("[data-action=sign]")) $("[data-action=sign]").disabled = !canSign();
      $("[data-action=save-review]").disabled =
        readonly || state.busy || !c.images.every((i) => i.seen);

      updateViewerWarnings();
    };
    const lichSu = () => {
      $("#historyList").innerHTML =
        (anh.history || [])
          .map((_, i) => `<li>Thao tác ${i + 1}</li>`)
          .join("") || "<li>Chưa chỉnh sửa</li>";
    };
    const beforeEdit = () => {
      activeRegionContext = null;
      if (anh) anh.regionCalipers = {};
      loadRegionCalipers(null);
      $("#regionCaliperStatus").textContent = "Có thay đổi chưa lưu. Lưu hoặc khôi phục để tiếp tục đo và đánh giá.";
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
    const select = async (side, maAnh = null) => {
      if (draw || pan || state.busy || selectionActive) return;
      const item = maAnh
        ? c.images.find((i) => i.image_id === maAnh && i.laterality === side)
        : c.images.find((i) => i.laterality === side);
      if (!item) return toast("Ca chưa có ảnh bên này.", true);
      if (side === state.side && item.image_id === anh?.image_id) return;
      const previousImage = anh;
      const previousSide = state.side;
      const version = ++selectionSerial;
      ++serial;
      clearTimeout(timer);
      ++comparisonSerial;
      recordUiEvent(c.study_id, "side_switch", { side });
      selecting = true;
      selectionActive = true;
      syncToolButtons();
      syncImageSelectionControls();
      regionReviewUI.setContext(null);
      activeRegionContext = null;
      if (anh) anh.regionCalipers = {};
      $("#regionCaliperStatus").textContent = "Đang đổi ảnh; caliper theo vùng đã bỏ chọn.";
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
      $("#sideLabel").textContent =
        `Buồng trứng ${side === "L" ? "trái" : "phải"} · giữ Space xem ảnh gốc`;
      $("#modelHash").textContent =
        anh.prediction?.provenance?.checkpoint_sha256 ||
        anh.prediction?.provenance?.model_checksum ||
        "Bản ghi chưa cung cấp SHA-256.";
      renderClassification();
      $("#notes").value = anh.notes || "";
      $("#morphology").value = anh.morphologyDesc || "";
      if ($("#iotaMorphology")) $("#iotaMorphology").value = anh.morphology || "";
      if ($("#oradsScore")) $("#oradsScore").value = anh.orads || "";
      selecting = false;
      selectionActive = false;
      if (imageSelect) imageSelect.disabled = state.busy;
      syncClinicalInputs();
      syncToolButtons();
      syncImageSelectionControls();
      updateImageStatusBadge();
      for (const s of ["L", "R"])
        $(`[data-action=side-${s}]`).classList.toggle("primary", s === side);
      if ($("[data-action=sign]")) $("[data-action=sign]").disabled = !canSign();
      $("[data-action=save-review]").disabled =
        readonly || state.busy || !c.images.every((i) => i.seen);
      syncContentWarning();
      refreshMask();
      fit();
      lichSu();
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
        if (tool === "calibrate-ruler") {
          if (!pendingCaliper) {
            pendingCaliper = { label: "CAL", point: p };
            caliperPreviewPoint = null;
            $("#viewerImageSummary").textContent = "Hiệu chuẩn thước: chọn vạch thứ hai.";
            schedule();
            return;
          }
          const chieuRong = anh.dimensions?.[0] || anh.width || 512;
          const chieuCao = anh.dimensions?.[1] || anh.height || 512;
          const [a, b] = [pendingCaliper.point, p].map((value) => [
            (value.x - box.left) * chieuRong / box.width,
            (value.y - box.top) * chieuCao / box.height,
          ]);
          endRulerCalibration();
          const pixels = Math.hypot(b[0] - a[0], b[1] - a[1]);
          if (pixels < 1) return toast("Hai vạch thước cần cách nhau ít nhất một pixel.", true);
          openCalibrationModal(pixels.toFixed(2));
          return;
        }
        if (tool === "caliper-d1" || tool === "caliper-d2" || tool === "caliper-follicle") {
          const nhan = tool === "caliper-follicle" ? "nang" : tool === "caliper-d1" ? "D1" : "D2";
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
          recordUiEvent(c.study_id, "manual_caliper_set", { image_id: anh.image_id, label: nhan });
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
      if (['brush', 'erase', 'polygon', 'caliper-d1', 'caliper-d2', 'caliper-follicle'].includes(action) &&
          !canEditCanvas()) return;
      recordUiEvent(c.study_id, "tool_select", { tool: action });
      if (["brush", "erase", "polygon", "pan", "caliper-d1", "caliper-d2", "caliper-follicle"].includes(action)) {
        tool = action;
        pendingCaliper = null;
        $$("[data-tool]").forEach(
          (b) => (
            b.classList.toggle("active", b.dataset.tool === tool),
            b.setAttribute("aria-pressed", String(b.dataset.tool === tool))
          ),
        );
        canvas.style.cursor = tool === "pan" ? "grab" : tool.startsWith("caliper") ? "copy" : "crosshair";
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
          <small>PNG, JPG, JPEG hoặc DICOM · tối đa 20 MB</small>
        </label>
        <p class="small" role="status" hidden></p>
        <div class="actions"><button type="submit" class="btn primary">Tải và mở ảnh</button></div>`,
        async () => {
          if (state.busy || !canAddImage() || state.dirty) return;
          const file = input.files[0];
          if (!file || !file.size || file.size > 20 * 1024 * 1024) {
            showStatus("Chọn tệp có dữ liệu và dung lượng tối đa 20 MB.");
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
            const result = await taiLenTep(file, c.study_id, side, () => {}, abort.signal, null, {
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

    const btnRerunAI = $(`[data-action="rerun-ai-model"]`);
    if (btnRerunAI) {
      btnRerunAI.onclick = async () => {
        if (!anh?.image_id) return toast("Chưa chọn ảnh để chạy dự đoán.", true);
        if (state.busy) return toast("Hệ thống đang xử lý tác vụ khác, vui lòng chờ giây lát.", true);
        if (!canEditCanvas() || selecting || state.dirty || anh.review) return;
        const targetImage = anh;
        setBusy(true);
        const query = "?generate_overlay=true&use_gradient_watershed=true";
        toast("Đang phân tích lại bằng checkpoint đã xác minh…");
        try {
          const expectedRevision = lease?.expectedRevision?.();
          if (!Number.isInteger(expectedRevision))
            throw new Error("Máy chủ chưa xác nhận revision hiện tại của ca.");
          const headers = { "Idempotency-Key": crypto.randomUUID() };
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
          if (pred && !disposed && anh === targetImage && canEditCanvas()) {
            ++viewerPreprocessSequence;
            caliperDenoise = false;
            $("#caliperDenoiseToggle").checked = false;
            anh.prediction = pred;
            renderClassification();
            if (pred.rle_mask) {
              const decodedMask = decode(pred.rle_mask);
              anh.mask = decodedMask;
              anh.aiMask = decodedMask.slice();
            }
            if (pred.measurements) {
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
            toast("Đã cập nhật đề xuất AI; cần bác sĩ rà soát.");
          }
        } catch (err) {
          toast(err.message || "Lỗi khi chạy dự đoán mô hình.", true);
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
          if (!e.detail?.system) anh.morphologyEdited = true;
        } else anh[id] = e.target.value;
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
        if (anh) anh.morphology = e.target.value;
        state.dirty = true;
        changed();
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
        if (anh) anh.orads = e.target.value;
        state.dirty = true;
        recordUiEvent(c.study_id, "field_edit", { field: "oradsScore", value: $("#oradsScore").value, source: e.detail?.source || "manual" });
        changed({
          refreshMeasurements: false,
          persistDraft: e.detail?.source !== "quick-pick",
        });
      };
      $("#oradsScore").onchange = handleOrads;
      $("#oradsScore").oninput = handleOrads;
    }
    const renderCustomChips = () => {
      const wrap = $("#customChipsWrap");
      if (!wrap) return;
      const customChips = anh?.customChips || [];
      wrap.innerHTML = customChips.map((tag) =>
        `<span class="chip-custom-wrap"><button type="button" class="chip custom" data-chip="${esc(tag)}">${esc(tag)}</button><button type="button" class="chip-remove" data-remove-chip="${esc(tag)}" title="Xóa đặc điểm" aria-label="Xóa ${esc(tag)}">×</button></span>`
      ).join("");
      wrap.querySelectorAll("[data-chip]").forEach((b) => {
        b.disabled = readonly;
        b.onclick = () => {
          if (state.busy || !canEditCanvas() || selecting || !anh) return;
          anh.morphologyEdited = true;
          anh.morphologyDesc = [anh.morphologyDesc, b.dataset.chip]
            .filter(Boolean)
            .join("; ")
            .slice(0, 100);
          $("#morphology").value = anh.morphologyDesc;
          changed();
        };
      });
      wrap.querySelectorAll("[data-remove-chip]").forEach((btn) => {
        btn.onclick = () => {
          const toRemove = btn.dataset.removeChip;
          anh.customChips = (anh.customChips || []).filter(c => c !== toRemove);
          renderCustomChips();
        };
      });
    };

    const addChipBtn = $("[data-action=add-chip]");
    if (addChipBtn) {
      addChipBtn.disabled = readonly;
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

    $$("[data-chip]").forEach((b) => {
      b.disabled = readonly;
      b.onclick = () => {
        if (state.busy || !canEditCanvas() || selecting || !anh) return;
        anh.morphologyEdited = true;
        anh.morphologyDesc = [anh.morphologyDesc, b.dataset.chip]
          .filter(Boolean)
          .join("; ")
          .slice(0, 100);
        $("#morphology").value = anh.morphologyDesc;
        changed();
      };
    });
    if ($("[data-action=sign]")) $("[data-action=sign]").hidden = !hasRole("DOCTOR");
    $("[data-action=save-review]").hidden = !hasRole("DOCTOR");
    $("[data-action=save-draft]").hidden = !hasRole("DOCTOR");
    $("[data-action=save-draft]").onclick = async () => {
      await saveReviewAndAcknowledge(lease, c, { draft: true });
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
    $("[data-action=manual]").hidden = $("[data-action=no-lesion]").hidden =
      $(".clinical-mask-menu").hidden = readonly;
    $("[data-action=manual]").onclick = () => act("clear");
    $("[data-action=no-lesion]").onclick = async () => {
      await act("clear");
    };
    if ($("[data-action=sign]")) $("[data-action=sign]").onclick = () => openSignoff();
    $("#groundTruthControl").onclick = async (event) => {
      const nut = event.target.closest('[data-action="confirm-ground-truth"]');
      const current = state.case;
      if (!nut || nut.disabled || !current || state.dirty) return;
      const target = current.images.find((i) => i.image_id === nut.dataset.image);
      if (!target || target !== anh || selecting || disposed || target.review?.review_id !== nut.dataset.review) return;
      const snapshot = {
        caseState: current, image: target, revision: current.review_revision,
        reviewId: nut.dataset.review, mask: target.mask ? JSON.stringify(encode(target.mask)) : null,
      };
      if (!groundTruthSnapshotMatches(state.case, anh, snapshot, state.dirty)) return;
      // Show the exact saved mask over the decoded source before requesting visual QC.
      peek = false;
      contour = false;
      opacity = 0.4;
      $("#opacity").value = "40";
      highlightedRegionIndex = null;
      showFollicles = false;
      follicleVisibilityButton?.setAttribute("aria-pressed", "false");
      follicleVisibilityButton?.classList.remove("primary");
      setLayer(2);
      refreshMask();
      render();
      if (!(await xacNhanHanhDong(
        "Xác nhận ground truth chính thức",
        "Tôi đã đối chiếu trực quan ảnh siêu âm gốc với mask đã lưu qua lớp phủ bán trong suốt alpha 0,4 và xác nhận chồng khớp chính xác. Xác nhận mask này là ground truth chính thức; nếu sửa mask, phiên bản mới phải được xác nhận lại.",
      ))) return;
      if (disposed || selecting || !groundTruthSnapshotMatches(state.case, anh, snapshot, state.dirty)) {
        toast("Ảnh hoặc mask đã thay đổi; vui lòng đối chiếu và xác nhận lại.", true);
        return;
      }
      nut.disabled = true;
      try {
        const result = await request(
          `/api/cases/${encodeURIComponent(current.study_id)}/images/${encodeURIComponent(target.image_id)}/reviews/${encodeURIComponent(nut.dataset.review)}/ground-truth-confirmation`,
          { method: "POST", body: { overlay_qc_confirmed: true, overlay_alpha: 0.4, coordinate_space: "decoded-source-image" } },
        );
        if (state.case === current && target.review?.review_id === result.review_id) {
          target.review.ground_truth = { confirmed: true, confirmed_by: result.confirmed_by, confirmed_at: result.confirmed_at };
        }
        toast("Đã xác nhận ground truth chính thức.");
      } catch (err) {
        nut.disabled = false;
        toast(err.message, true);
      }
      syncDraftNotice();
    };
    const continueAfterReview = () => {
      // E1: Saving a review never auto-navigates to another patient's case.
      // N / P keyboard shortcuts remain the only way to navigate between cases.
      if (state.capabilities?.case_workflow !== true) return;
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
        const confirmed = outcome?.status === 'saved' && outcome.clean === true;
        saveStatus.textContent = confirmed ? 'Đã lưu' : 'Lưu không thành công';
        saveStatus.dataset.error = confirmed ? '' : 'true';
        if (confirmed) continueAfterReview();
        return outcome;
      } finally {
        saveStatus.dataset.saving = 'false';
        root.dispatchEvent(new CustomEvent("ova:review-lock-changed"));
      }
    };
    async function finishCase() {
      const savedCase = state.case;
      if (!savedCase || state.busy) return;
      modal(
        "Hoàn tất ca khám",
        `<p>Lưu kết quả hai bên và chuyển ca sang Đã khám. Sau khi hoàn tất, chỉ quản trị viên mở lại được.</p><div class="actions"><button class="btn" type="button" value="cancel" onclick="$('#modal').close()">Quay lại</button><button class="btn primary" type="submit">Hoàn tất ca</button></div>`,
        async (e, d) => {
          d.close();
          const saveStatus = $('#assessmentSaveStatus');
          saveStatus.dataset.saving = 'true'; saveStatus.dataset.error = '';
          saveStatus.textContent = 'Đang lưu';
          // Save and complete in one server transaction; the separate call below is only a fallback.
          const savePromise = saveReviewAndAcknowledge(lease, c, { completeExam: c.exam_status === "IN_PROGRESS" });
          root.dispatchEvent(new CustomEvent("ova:review-lock-changed"));
          let outcome;
          try {
            outcome = await savePromise;
            const confirmed = outcome?.status === 'saved' && outcome.clean === true;
            saveStatus.textContent = confirmed ? 'Đã hoàn tất rà soát' : 'Lưu không thành công';
            saveStatus.dataset.error = confirmed ? '' : 'true';
            if (confirmed) continueAfterReview();
          } finally {
            saveStatus.dataset.saving = 'false';
            root.dispatchEvent(new CustomEvent("ova:review-lock-changed"));
          }
          if (outcome?.status === "saved" && outcome.clean && c.exam_status === "COMPLETED") {
            window.dispatchEvent(new HashChangeEvent("hashchange"));
          } else if (outcome?.status === "saved" && outcome.clean && hasCaseWriteAccess(c) && c.exam_status === "IN_PROGRESS") {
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
        recordUiEvent(c.study_id, "print_click");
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
          console.debug("follicle ZIP canceled", {
            disposed,
            caseChanged: state.case !== selectedCase,
            imageChanged: anh !== selectedImage,
            dirty: state.dirty,
            savedVersionChanged: savedFollicleBundlePath(anh) !== path,
          });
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
        console.debug("follicle ZIP failed", error.name, error.status ?? null);
        toast(error.message || "Không thể tải gói mask.", true);
      } finally {
        if (objectUrl) setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
        downloadButton.disabled = false;
      }
    };
    // Resolves "MANUAL" or "DICOM", or null when the clinician cancels; nothing is saved until a source is chosen.
    const chooseCalibrationSource = (conflict) => new Promise((resolve) => {
      const dialog = modal(
        "Tỷ lệ nhập tay lệch so với DICOM",
        `<p>Giá trị nhập tay lệch <strong>${esc(conflict.pct)}%</strong> so với tỷ lệ DICOM của ảnh (ngưỡng cảnh báo 5%). Kiểm tra lại rồi chọn nguồn sử dụng.</p>` +
          `<ul><li>Nhập tay: <strong>${esc(conflict.manual.toFixed(4))} mm/pixel</strong></li><li>DICOM: <strong>${esc(conflict.dicom.toFixed(4))} mm/pixel</strong></li></ul>` +
          '<div class="actions"><button class="btn" value="cancel">Hủy</button><button class="btn" value="MANUAL">Dùng giá trị nhập tay</button><button class="btn primary" value="DICOM">Dùng giá trị DICOM</button></div>',
      );
      dialog.addEventListener("close", () => resolve(["MANUAL", "DICOM"].includes(dialog.returnValue) ? dialog.returnValue : null), { once: true });
    });
    const endRulerCalibration = () => {
      tool = toolBeforeCalibration;
      pendingCaliper = null;
      caliperPreviewPoint = null;
      canvas.style.cursor = tool === "pan" ? "grab" : tool.startsWith("caliper") ? "copy" : "crosshair";
      schedule();
    };
    $("[data-action=calibrate]").onclick = () => {
      if (!canEditCanvas() || state.busy || !state.editing.leaseToken)
        return toast("Ca đang ở chế độ chỉ xem hoặc đang lưu.");
      if (tool !== "calibrate-ruler") toolBeforeCalibration = tool;
      tool = "calibrate-ruler";
      pendingCaliper = null;
      canvas.style.cursor = "copy";
      toast("Chấm 2 vạch thước có khoảng cách đã biết trên ảnh. Esc để hủy.");
    };
    const openCalibrationModal = (pixels) => {
      if (!canEditCanvas() || state.busy || !state.editing.leaseToken)
        return toast("Ca đang ở chế độ chỉ xem hoặc đang lưu.");
      modal(
        "Hiệu chuẩn thước đo",
        field(
          "Khoảng cách trên ảnh gốc (pixel)",
          "pixels",
          "number",
          pixels,
          'min="1" step="any" required',
        ) +
          field(
            "Khoảng cách trên thước (mm)",
            "mm",
            "number",
            "",
            'min="0.01" step="any" required',
          ) +
          '<p class="small muted">Nhập khoảng cách của vạch thước đã biết. Không suy đoán tỷ lệ từ kích thước ảnh.</p><button class="btn primary" type="submit">Áp dụng</button>',
        async (e, d) => {
          if (!canEditCanvas() || !state.editing.leaseToken) {
            toast("Quyền chỉnh sửa ca đã hết hạn. Hãy tải lại ca để tiếp tục.", true);
            return;
          }
          const data = Object.fromEntries(new FormData(e.target)),
            spacing = Number(data.mm) / Number(data.pixels);
          if (!Number.isFinite(spacing) || spacing <= 0) return;
          const conflict = calibrationConflict(anh, spacing);
          const calibrationChoice = conflict ? await chooseCalibrationSource(conflict) : null;
          if (conflict && !calibrationChoice) return;
          const submitButton = e.target.querySelector('button[type="submit"]');
          if (submitButton?.disabled) return;
          if (submitButton) submitButton.disabled = true;
          const targetImage = anh;
          ++serial;
          clearTimeout(timer);
          $("#d1").textContent = "Đang cập nhật…";
          $("#d2").textContent = "Đang cập nhật…";
          $("#area").textContent = "Đang cập nhật…";
          try {
            {
              const expectedRevision = lease?.expectedRevision?.();
              if (!Number.isInteger(expectedRevision))
                throw new Error("Máy chủ chưa xác nhận revision hiện tại của ca.");
              const hieuChuan = await request(
                "/api/images/" +
                  encodeURIComponent(targetImage.image_id) +
                  "/calibrate?pixel_spacing_mm=" +
                  encodeURIComponent(spacing) +
                  (calibrationChoice ? "&calibration_choice=" + calibrationChoice : ""),
                {
                  method: "POST",
                  headers: {
                    "X-Case-Lease-Token": state.editing.leaseToken,
                    "X-Case-Page-Instance-Id": state.editing.pageInstanceId,
                    "X-Case-Expected-Revision": String(expectedRevision),
                  },
                },
              );
              if (!lease?.acknowledgeRevision?.(hieuChuan.review_revision))
                throw new Error("Máy chủ không trả revision mới sau khi hiệu chuẩn.");
              c.review_revision = hieuChuan.review_revision;
              applyCalibrationAck(targetImage, hieuChuan);
              state.dirty = true;
              syncDraftNotice();
              if (!disposed && anh === targetImage) measure();
            }
            d.close();
          } catch (err) {
            if (!disposed && anh === targetImage) measure();
            toast(err.message, true);
          } finally {
            if (submitButton) submitButton.disabled = false;
          }
        },
      );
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
          if (anh) anh.orads = oradsVal;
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
      else if (k === "escape" && tool === "calibrate-ruler") endRulerCalibration();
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
          "calibrate",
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
        const outcome = await saveReviewAndAcknowledge(lease, c, { draft: state.pendingReview?.draft === true });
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
            participant_code: state.user.username,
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
    recordUiEvent(c.study_id, "case_open");
    const initialSide =
      state.side && c.images.some((i) => i.laterality === state.side)
        ? state.side
        : c.images.some((i) => i.laterality === "L")
          ? "L"
          : c.images[0]?.laterality;
    await select(initialSide);
    return release;
  } catch (e) {
    cleanup();
    const isNotFound = e?.status === 404 || String(e?.message || "").includes("404") || e?.statusText === "Not Found";
    let draftContent = null;
    try {
      draftContent = isNotFound ? localStorage.getItem(draftKey(id)) : null;
    } catch {
      draftContent = null;
    }
    if (isNotFound && draftContent) {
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
    $("[data-action=retry]")?.addEventListener("click", () =>
      renderViewer(root, id, { readonly }),
    );
  }
}

export const trinhXemHienTai = currentViewer;
export const luuDanhGiaVaXacNhan = saveReviewAndAcknowledge;
export const hienThiTrinhXem = renderViewer;
