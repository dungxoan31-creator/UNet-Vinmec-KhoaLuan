import { request } from "./api.js";

const STATUS_LABELS = {
  PCOM_CRITERIA_MET: "Đạt tiêu chí hình thái PCOM",
  PCOM_CRITERIA_NOT_MET: "Chưa đạt tiêu chí hình thái PCOM",
  INSUFFICIENT_DATA: "Chưa đủ dữ liệu đánh giá PCOM",
};

function validSpacing(value) {
  const spacing = Number(value);
  return Number.isFinite(spacing) && spacing > 0 ? spacing : null;
}

function criterionLabel(value) {
  return value === true ? "Có" : value === false ? "Không" : "Chưa đánh giá";
}

export function pcomAssessmentMarkup(disabled = false) {
  return [
    '<details id="pcomAssessmentPanel">',
    "<summary>Đối chiếu hình thái PCOM (RUO)</summary>",
    '<div style="padding:6px 0;font-size:12px;">',
    '<p class="muted small">Công cụ RUO chỉ đối chiếu tiêu chí hình thái PCOM cho một bên buồng trứng. Phân tích PCOS đa phương thức chưa tích hợp; không chẩn đoán PCOS từ ảnh. Kết quả chỉ hiển thị tạm thời và không tự lưu vào hồ sơ.</p>',
    '<form id="pcomAssessmentForm">',
    '<fieldset id="pcomAssessmentFields"' + (disabled ? " disabled" : "") + ' style="border:0;padding:0;margin:0;">',
    '<p id="pcomAssessmentSide" class="muted small" role="status">Chưa chọn buồng trứng.</p>',
    '<p class="muted small">D1, D2, D3 phải là ba trục trực giao của buồng trứng do bác sĩ đo/xác nhận; không dùng caliper tự động của tổn thương.</p>',
    '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px;">',
    '<label class="field" for="pcomD1">D1 dài (mm)<input id="pcomD1" name="d1_mm" type="number" min="0.1" max="300" step="any" inputmode="decimal" autocomplete="off"></label>',
    '<label class="field" for="pcomD2">D2 cao (mm)<input id="pcomD2" name="d2_mm" type="number" min="0.1" max="300" step="any" inputmode="decimal" autocomplete="off"></label>',
    '<label class="field" for="pcomD3">D3 rộng (mm)<input id="pcomD3" name="d3_mm" type="number" min="0.1" max="300" step="any" inputmode="decimal" autocomplete="off"></label>',
    "</div>",
    '<label class="field small" for="pcomDimensionsConfirmed"><input id="pcomDimensionsConfirmed" type="checkbox"> Tôi xác nhận ba số đo là kích thước buồng trứng theo ba trục trực giao.</label>',
    '<p id="pcomCalibrationNote" class="muted small" role="status">Thể tích chỉ được tính khi ảnh có hiệu chuẩn mm/px hợp lệ.</p>',
    '<label class="field" for="pcomFnpoCount">FNPO 2–9 mm do bác sĩ xác nhận trên toàn thể tích buồng trứng',
    '<input id="pcomFnpoCount" name="follicle_count_2_9mm" type="number" min="0" max="500" step="1" inputmode="numeric" autocomplete="off">',
    "</label>",
    '<label class="field small" for="pcomFnpoConfirmed"><input id="pcomFnpoConfirmed" type="checkbox"> Tôi xác nhận đã khảo sát đầy đủ thể tích buồng trứng và số trên là FNPO đã được bác sĩ kiểm tra.</label>',
    '<p class="muted small">Không nhập số FNPS tự động từ một lát cắt vào ô FNPO. Có thể để trống FNPO nếu chỉ đối chiếu thể tích.</p>',
    '<div class="actions">',
    '<button id="pcomEvaluate" class="btn small primary" type="submit">Đối chiếu PCOM</button>',
    '<button id="pcomReset" class="btn small quiet" type="reset">Xóa dữ liệu</button>',
    "</div>",
    "</fieldset>",
    "</form>",
    '<p id="pcomAccessHint" class="muted small" hidden></p>',
    '<div id="pcomAssessmentResult" class="banner info small" data-status="NOT_EVALUATED" role="status" aria-live="polite" style="white-space:pre-wrap;">Chưa đối chiếu. Nhập ba kích thước đã hiệu chuẩn hoặc FNPO đã xác nhận.</div>',
    "</div>",
    "</details>",
  ].join("");
}

export function bindPcomAssessment(root, { getContext, canEvaluate, routeSignal } = {}) {
  const form = root?.querySelector?.("#pcomAssessmentForm");
  const noop = {
    resetForSide() {},
    setContext() {},
    setEditable() {},
    disable() {},
    destroy() {},
  };
  if (!form || typeof getContext !== "function" || typeof canEvaluate !== "function")
    return noop;

  const fields = form.querySelector("#pcomAssessmentFields");
  const submitButton = form.querySelector("#pcomEvaluate");
  const result = root.querySelector("#pcomAssessmentResult");
  const sideLabel = root.querySelector("#pcomAssessmentSide");
  const calibrationNote = root.querySelector("#pcomCalibrationNote");
  const accessHint = root.querySelector("#pcomAccessHint");
  const fnpoCount = form.querySelector("#pcomFnpoCount");
  const fnpoConfirmed = form.querySelector("#pcomFnpoConfirmed");
  const dimensionsConfirmed = form.querySelector("#pcomDimensionsConfirmed");
  const dimensions = ["pcomD1", "pcomD2", "pcomD3"].map((id) => form.querySelector("#" + id));
  const listeners = new AbortController();
  let context = null;
  let editable = false;
  let requestController = null;
  let requestSequence = 0;

  const showStatus = (message, status = "NOT_EVALUATED") => {
    result.dataset.status = status;
    result.textContent = message;
    result.setAttribute("aria-busy", "false");
  };

  const cancelRequest = () => {
    requestSequence += 1;
    requestController?.abort();
    requestController = null;
  };

  const setEditable = (value) => {
    editable = Boolean(value);
    const allowed = editable && canEvaluate();
    fields.disabled = !allowed;
    submitButton.disabled = !allowed;
    accessHint.hidden = allowed;
    accessHint.textContent = allowed
      ? ""
      : "Chỉ bác sĩ đang có quyền chỉnh sửa ca và lease còn hạn mới được đối chiếu.";
  };

  const resetForSide = (side) => {
    cancelRequest();
    form.reset();
    submitButton.textContent = "Đối chiếu PCOM";
    sideLabel.textContent = side === "L"
      ? "Buồng trứng trái"
      : side === "R"
        ? "Buồng trứng phải"
        : "Chưa xác định bên buồng trứng.";
    showStatus("Chưa đối chiếu. Nhập ba kích thước đã hiệu chuẩn hoặc FNPO đã xác nhận.");
  };

  const setContext = (nextContext) => {
    const next = nextContext && typeof nextContext === "object" ? nextContext : null;
    const previousSpacing = validSpacing(context?.pixelSpacingMm);
    const nextSpacing = validSpacing(next?.pixelSpacingMm);
    const changed =
      (context?.imageId ?? null) !== (next?.imageId ?? null) ||
      (context?.side ?? null) !== (next?.side ?? null) ||
      previousSpacing !== nextSpacing;
    if (changed) resetForSide(next?.side);
    context = next;
    sideLabel.textContent = next?.side === "L"
      ? "Buồng trứng trái"
      : next?.side === "R"
        ? "Buồng trứng phải"
        : "Chưa xác định bên buồng trứng.";
    calibrationNote.textContent = nextSpacing
      ? "Ảnh có hiệu chuẩn mm/px. Chỉ nhập kích thước buồng trứng đã được bác sĩ đo/xác nhận."
      : "Chưa có hiệu chuẩn mm/px hợp lệ. Không thể tính thể tích; FNPO vẫn cần bác sĩ xác nhận toàn thể tích.";
    setEditable(editable);
  };

  const renderEvaluation = (evaluation, submittedFnpo) => {
    const morphology = evaluation?.pcom_morphology;
    if (!morphology || typeof morphology !== "object") {
      showStatus("Phản hồi PCOM không hợp lệ; chưa hiển thị kết quả.", "ERROR");
      return;
    }
    const thresholds = morphology.thresholds || {};
    const criteria = morphology.criteria_met || {};
    const volume = Number.isFinite(evaluation.volume_ml)
      ? evaluation.volume_ml.toFixed(2) + " mL"
      : "Chưa tính";
    const lines = [
      STATUS_LABELS[morphology.status] || "Chưa đủ dữ liệu đánh giá PCOM",
      "Bên: " + (evaluation.laterality === "LEFT" ? "Trái" : evaluation.laterality === "RIGHT" ? "Phải" : "Chưa xác định"),
      "Thể tích: " + volume,
      "Tiêu chí thể tích ≥ " + (thresholds.volume_threshold_ml ?? 10) + " mL: " + criterionLabel(criteria.volume_threshold_met),
      "FNPO đã xác nhận: " + (submittedFnpo == null ? "Không cung cấp" : submittedFnpo + " nang"),
      "Tiêu chí số nang ≥ " + (thresholds.follicle_count_threshold ?? 20) + ": " + criterionLabel(criteria.follicle_count_threshold_met),
      morphology.clinical_disclaimer || "Kết quả chỉ ghi nhận hình thái PCOM; bác sĩ đánh giá bối cảnh lâm sàng.",
    ];
    showStatus(lines.join("\n"), morphology.status || "NOT_EVALUATED");
  };

  const onSubmit = async (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    if (!editable || !canEvaluate()) {
      showStatus("Quyền chỉnh sửa ca không còn hiệu lực. Tải lại ca để tiếp tục.");
      return;
    }

    const current = getContext();
    const side = current?.side;
    if (side !== "L" && side !== "R") {
      showStatus("Cần xác định bên buồng trứng trước khi đối chiếu.");
      return;
    }
    const values = dimensions.map((input) => input.value.trim() === "" ? null : Number(input.value));
    const dimensionsEntered = values.filter((value) => value !== null).length;
    if (dimensionsEntered !== 0 && dimensionsEntered !== dimensions.length) {
      showStatus("Nhập đủ cả D1, D2, D3 hoặc xóa cả ba kích thước.");
      return;
    }
    const hasDimensions = dimensionsEntered === dimensions.length;
    if (hasDimensions && !dimensionsConfirmed.checked) {
      showStatus("Cần xác nhận D1–D3 là ba trục trực giao của buồng trứng trước khi tính thể tích.");
      return;
    }
    const spacing = validSpacing(current?.pixelSpacingMm);
    if (hasDimensions && spacing === null) {
      showStatus("Ảnh chưa có hiệu chuẩn mm/px hợp lệ. Hiệu chuẩn trước khi tính thể tích, hoặc xóa D1–D3 để chỉ dùng FNPO đã xác nhận.");
      return;
    }

    const countRaw = fnpoCount.value.trim();
    const count = countRaw === "" ? null : Number(countRaw);
    if (count !== null && !fnpoConfirmed.checked) {
      showStatus("Cần xác nhận khảo sát đầy đủ và FNPO do bác sĩ kiểm tra trước khi dùng số nang.");
      return;
    }
    if (!hasDimensions && count === null) {
      showStatus("Nhập D1–D3 đã hiệu chuẩn hoặc FNPO đã xác nhận.");
      return;
    }

    cancelRequest();
    const sequence = requestSequence;
    requestController = new AbortController();
    const abortForRoute = () => requestController?.abort();
    routeSignal?.addEventListener("abort", abortForRoute, { once: true });
    fields.disabled = true;
    submitButton.textContent = "Đang đối chiếu…";
    result.setAttribute("aria-busy", "true");
    showStatus("Đang đối chiếu dữ liệu PCOM…");
    result.setAttribute("aria-busy", "true");
    try {
      const evaluation = await request("/api/ovarian-volume/evaluate", {
        method: "POST",
        signal: requestController.signal,
        body: {
          laterality: side === "L" ? "LEFT" : "RIGHT",
          d1_mm: hasDimensions ? values[0] : null,
          d2_mm: hasDimensions ? values[1] : null,
          d3_mm: hasDimensions ? values[2] : null,
          follicle_count_2_9mm: count,
          pixel_spacing_mm: spacing,
          guideline: "monash_2018_2023",
        },
      });
      if (sequence !== requestSequence || routeSignal?.aborted) return;
      renderEvaluation(evaluation, count);
    } catch (error) {
      if (error?.name !== "AbortError" && sequence === requestSequence)
        showStatus(error?.message || "Không thể đối chiếu PCOM lúc này.", "ERROR");
    } finally {
      routeSignal?.removeEventListener("abort", abortForRoute);
      if (sequence === requestSequence) {
        requestController = null;
        submitButton.textContent = "Đối chiếu PCOM";
        result.setAttribute("aria-busy", "false");
        setEditable(editable);
      }
    }
  };

  form.addEventListener("submit", onSubmit, { signal: listeners.signal });
  form.addEventListener("reset", () => {
    cancelRequest();
    showStatus("Chưa đối chiếu. Nhập ba kích thước đã hiệu chuẩn hoặc FNPO đã xác nhận.");
  }, { signal: listeners.signal });
  routeSignal?.addEventListener("abort", () => {
    cancelRequest();
    listeners.abort();
  }, { once: true });
  setContext(getContext());

  return {
    resetForSide,
    setContext,
    setEditable,
    disable() {
      cancelRequest();
      setEditable(false);
    },
    destroy() {
      cancelRequest();
      listeners.abort();
    },
  };
}
