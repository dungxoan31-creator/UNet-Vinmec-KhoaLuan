import assert from "node:assert/strict";
import test from "node:test";
import { applyAssessmentDraft } from "../frontend/app/viewer.js";

// Simulate the viewer autofill engine logic in isolation
function createAutofillHarness() {
  let sequence = 0;
  const state = {
    case: { study_id: "CASE-1", exam_status: "IN_PROGRESS" },
    busy: false,
    currentImageId: "IMG-1",
  };

  function canEditCanvas() {
    return state.case?.exam_status === "IN_PROGRESS" && !state.busy;
  }

  function applySuggestionToImageAndDom(image, res, dom) {
    if (!res || !image) return;
    const isCurrent = state.currentImageId === image.image_id;

    const fields = applyAssessmentDraft(image, res);
    if (!isCurrent) return;
    for (const [id, value] of Object.entries(fields)) {
      if (dom?.[id]) dom[id].value = value;
    }
  }

  function applySuggestionToImageObject(image, res) {
    if (res && image) applyAssessmentDraft(image, res);
  }

  async function triggerAutoAssessment(image, dom, fetchFn) {
    if (!image || !canEditCanvas() || image.review) return;
    const pred = image.prediction;
    if (!pred || !pred.prediction_id) return;
    if (image._autoAssessmentApplied === pred.prediction_id) return;

    const seq = ++sequence;
    const targetStudyId = state.case.study_id;
    const targetImageId = image.image_id;

    try {
      const res = await fetchFn(targetStudyId, targetImageId);
      if (state.case?.study_id !== targetStudyId) return;
      if (seq !== sequence) return;
      if (state.currentImageId !== targetImageId) {
        applySuggestionToImageObject(image, res);
        return;
      }
      if (!canEditCanvas()) return;
      applySuggestionToImageAndDom(image, res, dom);
    } catch {
      // Ignored gracefully without breaking form
    }
  }

  return { state, triggerAutoAssessment };
}

test("1. AI returns morphology, O-RADS, and notes -> morphology and O-RADS are autofilled; notes come from the findings-aware draft", async () => {
  const { triggerAutoAssessment } = createAutofillHarness();
  const image = { image_id: "IMG-1", prediction: { prediction_id: "PRED-1" } };
  const dom = { iotaMorphology: { value: "" }, oradsScore: { value: "" }, notes: { value: "" } };

  await triggerAutoAssessment(image, dom, async () => ({
    status: "suggested",
    morphology: { value: "Nang đơn thùy dịch trong", status: "suggested" },
    orads: { value: "O-RADS 1", status: "suggested" },
    notes: { text: "Gợi ý AI: Nang đơn thùy buồng trứng phải.", status: "suggested" },
  }));

  assert.equal(dom.iotaMorphology.value, "Nang đơn thùy dịch trong");
  assert.equal(dom.oradsScore.value, "O-RADS 1");
  assert.equal(dom.notes.value, "");
  assert.equal(image.notes, undefined);
  assert.equal(image.orads, "O-RADS 1");
  assert.equal(image._autoAssessmentApplied, "PRED-1");
});

test("2. AI returns null morphology & null O-RADS (insufficient data) -> leaves fields empty", async () => {
  const { triggerAutoAssessment } = createAutofillHarness();
  const image = { image_id: "IMG-1", prediction: { prediction_id: "PRED-2" } };
  const dom = { iotaMorphology: { value: "" }, oradsScore: { value: "" }, notes: { value: "" } };

  await triggerAutoAssessment(image, dom, async () => ({
    status: "insufficient_data",
    morphology: { value: null, status: "insufficient_data" },
    orads: { value: null, status: "insufficient_data" },
    notes: { text: null, status: "insufficient_data" },
  }));

  assert.equal(dom.iotaMorphology.value, "");
  assert.equal(dom.oradsScore.value, "");
  assert.equal(dom.notes.value, "");
});

test("3. Doctor manually typed notes and chose O-RADS before AI returns -> fields are NEVER overwritten", async () => {
  const { triggerAutoAssessment } = createAutofillHarness();
  const image = {
    image_id: "IMG-1",
    prediction: { prediction_id: "PRED-3" },
    notes: "Bác sĩ tự ghi nhận xét riêng.",
    notesEdited: true, // marked by input handler
    orads: "O-RADS 2",
    oradsEdited: true,
  };
  const dom = {
    iotaMorphology: { value: "" },
    oradsScore: { value: "O-RADS 2" },
    notes: { value: "Bác sĩ tự ghi nhận xét riêng." },
  };

  await triggerAutoAssessment(image, dom, async () => ({
    status: "suggested",
    morphology: { value: "Nang nhiều thùy", status: "suggested" },
    orads: { value: "O-RADS 3", status: "suggested" },
    notes: { text: "Gợi ý AI mới...", status: "suggested" },
  }));

  // Morphology filled, physician O-RADS and notes protected!
  assert.equal(dom.iotaMorphology.value, "Nang nhiều thùy");
  assert.equal(dom.oradsScore.value, "O-RADS 2");
  assert.equal(dom.notes.value, "Bác sĩ tự ghi nhận xét riêng.");
  assert.equal(image.notes, "Bác sĩ tự ghi nhận xét riêng.");
  assert.equal(image.orads, "O-RADS 2");
});

test("4. Doctor cleared notes manually -> empty field is protected from re-autofill", async () => {
  const { triggerAutoAssessment } = createAutofillHarness();
  const image = {
    image_id: "IMG-1",
    prediction: { prediction_id: "PRED-4" },
    notes: "",
    notesEdited: true, // doctor intentionally cleared notes
  };
  const dom = { iotaMorphology: { value: "" }, oradsScore: { value: "" }, notes: { value: "" } };

  await triggerAutoAssessment(image, dom, async () => ({
    status: "suggested",
    notes: { text: "AI cố gắng điền đè...", status: "suggested" },
  }));

  assert.equal(dom.notes.value, "");
  assert.equal(image.notes, "");
});

test("5. Doctor switched image while API in-flight -> late response does not corrupt active image", async () => {
  const { state, triggerAutoAssessment } = createAutofillHarness();
  const image1 = { image_id: "IMG-1", prediction: { prediction_id: "PRED-1" } };
  const image2 = { image_id: "IMG-2", prediction: { prediction_id: "PRED-2" } };
  const dom = {
    iotaMorphology: { value: "" },
    oradsScore: { value: "" },
    notes: { value: "" },
  };

  // Start request for image1
  let resolveImg1;
  const img1Promise = new Promise((resolve) => { resolveImg1 = resolve; });

  const p1 = triggerAutoAssessment(image1, dom, () => img1Promise);

  // Doctor switches to IMG-2 before IMG-1 finishes
  state.currentImageId = "IMG-2";

  // Now IMG-1 completes
  resolveImg1({
    status: "suggested",
    morphology: { value: "Khối u đặc", status: "suggested" },
    orads: { value: "O-RADS 4", status: "suggested" },
    notes: { text: "Gợi ý ảnh 1", status: "suggested" },
  });
  await p1;

  // DOM for active image (IMG-2) remains untouched!
  assert.equal(dom.iotaMorphology.value, "");
  assert.equal(dom.oradsScore.value, "");
  assert.equal(dom.notes.value, "");

  // But background image1 object saved the suggestion
  assert.equal(image1.morphology, "Khối u đặc");
  assert.equal(image1.orads, "O-RADS 4");
  assert.equal(image1._autoAssessmentResult.orads.value, "O-RADS 4");
});

test("6. Two requests return out-of-order -> only the latest sequence takes effect", async () => {
  const { triggerAutoAssessment } = createAutofillHarness();
  const image = { image_id: "IMG-1", prediction: { prediction_id: "PRED-REQ-1" } };
  const dom = { iotaMorphology: { value: "" }, oradsScore: { value: "" }, notes: { value: "" } };

  let resolveOld, resolveNew;
  const pOld = new Promise((r) => { resolveOld = r; });
  const pNew = new Promise((r) => { resolveNew = r; });

  // Req 1
  const t1 = triggerAutoAssessment(image, dom, () => pOld);
  // Doctor retries AI -> Req 2
  delete image._autoAssessmentApplied;
  image.prediction = { prediction_id: "PRED-REQ-2" };
  const t2 = triggerAutoAssessment(image, dom, () => pNew);

  // New finishes first
  resolveNew({
    status: "suggested",
    morphology: { value: "Nang nhiều thùy", status: "suggested" },
    orads: { value: "O-RADS 3", status: "suggested" },
    notes: { text: "Bản mới", status: "suggested" },
  });
  await t2;
  assert.equal(dom.notes.value, "");
  assert.equal(dom.oradsScore.value, "O-RADS 3");

  // Old finishes late
  resolveOld({
    status: "suggested",
    morphology: { value: "Khối u đặc", status: "suggested" },
    orads: { value: "O-RADS 4", status: "suggested" },
    notes: { text: "Bản cũ đến muộn", status: "suggested" },
  });
  await t1;

  // Still has the newer version!
  assert.equal(dom.notes.value, "");
  assert.equal(dom.morphology ? dom.morphology.value : undefined, undefined);
  assert.equal(dom.oradsScore.value, "O-RADS 3");
});

test("7. API failure or network error -> handled silently without breaking DOM or state", async () => {
  const { triggerAutoAssessment } = createAutofillHarness();
  const image = { image_id: "IMG-1", prediction: { prediction_id: "PRED-ERR" } };
  const dom = { iotaMorphology: { value: "" }, oradsScore: { value: "" }, notes: { value: "Ghi chú hiện có" } };

  await triggerAutoAssessment(image, dom, async () => {
    throw new Error("HTTP 500 Network failure");
  });

  // State preserved, no throw
  assert.equal(dom.notes.value, "Ghi chú hiện có");
});

test("8. Image with previously confirmed review -> autofill does not run", async () => {
  const { triggerAutoAssessment } = createAutofillHarness();
  const image = {
    image_id: "IMG-1",
    prediction: { prediction_id: "PRED-1" },
    review: { review_id: "REV-1" }, // already reviewed
  };
  const dom = { iotaMorphology: { value: "" }, oradsScore: { value: "" }, notes: { value: "" } };
  let called = false;

  await triggerAutoAssessment(image, dom, async () => {
    called = true;
    return {};
  });

  assert.equal(called, false);
});

test("9. AI returns echo_features -> autofills morphologyDesc when unedited and preserves physician chip edits", async () => {
  const { triggerAutoAssessment } = createAutofillHarness();
  const image = { image_id: "IMG-1", prediction: { prediction_id: "PRED-9" } };
  const dom = { iotaMorphology: { value: "" }, oradsScore: { value: "" }, morphology: { value: "" }, notes: { value: "" } };

  await triggerAutoAssessment(image, dom, async () => ({
    status: "suggested",
    morphology: { value: "Nang đơn thùy dịch trong", status: "suggested" },
    orads: { value: null, status: "insufficient_data" },
    echo_features: ["Thành mỏng, nhẵn"],
  }));

  assert.equal(image.morphologyDesc, "Thành mỏng, nhẵn");
  assert.equal(image._autoFilledEcho, true);
  assert.equal(dom.morphology.value, "Thành mỏng, nhẵn");

  // Physician edits echo chips manually -> subsequent AI response must never overwrite it
  const editedImage = {
    image_id: "IMG-2",
    prediction: { prediction_id: "PRED-10" },
    morphologyDesc: "Có vách",
    morphologyEdited: true,
  };
  const editedDom = { iotaMorphology: { value: "" }, oradsScore: { value: "" }, morphology: { value: "Có vách" }, notes: { value: "" } };
  await triggerAutoAssessment(editedImage, editedDom, async () => ({
    status: "suggested",
    morphology: { value: "Nang đơn thùy dịch trong", status: "suggested" },
    echo_features: ["Thành mỏng, nhẵn"],
  }));

  assert.equal(editedImage.morphologyDesc, "Có vách");
  assert.equal(editedDom.morphology.value, "Có vách");
});
