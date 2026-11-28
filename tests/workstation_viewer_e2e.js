/* Browser E2E for the modular workstation. Clinical endpoints use synthetic fixtures. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const net = require("node:net");
const { spawn } = require("node:child_process");
const { chromium } = require(process.env.PLAYWRIGHT_CORE_PATH || "playwright-core");
const { ensureSyntheticFixtures } = require("./helpers/synthetic_fixtures.cjs");
const { signInWithGoogle } = require("./helpers/google_auth_e2e.cjs");

const root = path.resolve(__dirname, "..");
const caseId = "synthetic-ui-e2e-study";
const python = process.env.PYTHON || path.join(
  root,
  process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python",
);
const chromePath = process.env.CHROME_PATH ||
  [
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    path.join(process.env.LOCALAPPDATA || "", "ms-playwright/chromium-1248/chrome-win64/chrome.exe"),
    path.join(process.env.LOCALAPPDATA || "", "ms-playwright/chromium-1243/chrome-win64/chrome.exe"),
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  ].find(candidate => fs.existsSync(candidate));
const pngTongHop = "data:image/png;base64," + fs.readFileSync(ensureSyntheticFixtures().left).toString("base64");
const letterboxPngTongHop = "data:image/png;base64," + fs.readFileSync(ensureSyntheticFixtures().letterbox).toString("base64");
const syntheticColorDopplerPng = fs.readFileSync(ensureSyntheticFixtures().colorDoppler);
const calls = { clinicalDrafts: [], measurements: [], calibrations: [], calibrationRevisions: [], candidates: [], hitlEvents: [], mockedWrites: [], blockedWrites: [] };
const congChanBatchBanXemXet = {
  enabled: false,
  started: null,
  notifyStarted: null,
  response: null,
  release: null,
  payload: null,
};

function waitForChildExit(child, timeoutMs) {
  if (child.exitCode !== null || child.signalCode !== null) return Promise.resolve(true);
  return new Promise((resolve) => {
    const onExit = () => {
      clearTimeout(timer);
      resolve(true);
    };
    const timer = setTimeout(() => {
      child.off("exit", onExit);
      resolve(child.exitCode !== null || child.signalCode !== null);
    }, timeoutMs);
    child.once("exit", onExit);
  });
}

async function stopChild(child) {
  if (child.exitCode !== null || child.signalCode !== null) return;
  const exited = waitForChildExit(child, 3000);
  child.kill();
  if (await exited) return;
  const forceExited = waitForChildExit(child, 3000);
  child.kill("SIGKILL");
  if (!(await forceExited)) throw new Error("Workstation E2E server did not exit; runtime data was retained.");
}

function goMoiTruongChay(runtime) {
  const absolute = path.resolve(runtime);
  const tempRoot = path.resolve(os.tmpdir());
  const relative = path.relative(tempRoot, absolute);
  if (path.isAbsolute(relative) || relative.startsWith("..") || path.dirname(relative) !== "." ||
      !path.basename(absolute).startsWith("clinical-workstation-e2e-")) {
    throw new Error("Refusing to remove a runtime outside the exact workstation E2E temp directory.");
  }
  fs.rmSync(absolute, { recursive: true, force: true, maxRetries: 10, retryDelay: 250 });
  if (fs.existsSync(absolute)) throw new Error("Workstation E2E runtime remains after cleanup.");
}
const errors = [];
const apiTrace = [];
const assessmentResponses = new Map();
function clinicalApiCallsSince(startIndex) {
  return apiTrace.slice(startIndex).filter((entry) =>
    !/^\w+ \/api\/workspace\/cases\/[^/]+\/lease$/.test(entry));
}
const calibratedImages = new Set();
let banSuaDoiBanXemXetMayChu = 0;
let singleSideUploadCase = false;
let banChupBaoCaoSanSang = false;
let rejectNextCalibration = false;
let loiHttpHieuChuanKyVong = false;

function rectangleMaskRle(x0 = 224, y0 = 224, x1 = 288, y1 = 288) {
  const matNa = new Uint8Array(512 * 512);
  for (let y = y0; y < y1; y++) matNa.fill(1, y * 512 + x0, y * 512 + x1);
  const counts = [];
  let value = 0;
  let run = 0;
  for (const pixel of matNa) {
    if (pixel === value) run++;
    else {
      counts.push(run);
      value = pixel;
      run = 1;
    }
  }
  counts.push(run);
  return { shape: [512, 512], counts, first_val: 0, encoding: "standard_rle" };
}

function giaiMaRleMatNa(rle) {
  const matNa = new Uint8Array(512 * 512);
  let offset = 0;
  let value = rle.first_val;
  for (const count of rle.counts) {
    if (value) matNa.fill(1, offset, offset + count);
    offset += count;
    value = 1 - value;
  }
  return matNa;
}

function maHoaRleMatNa(matNa) {
  const counts = [];
  let value = matNa[0];
  let run = 0;
  for (const pixel of matNa) {
    if (pixel === value) run++;
    else {
      counts.push(run);
      value = pixel;
      run = 1;
    }
  }
  counts.push(run);
  return { shape: [512, 512], counts, first_val: matNa[0], encoding: "standard_rle" };
}

function rleMatNaUngVien() {
  const matNa = giaiMaRleMatNa(rectangleMaskRle());
  matNa[224 * 512 + 224] = 0;
  return maHoaRleMatNa(matNa);
}

function caBenhTongHop() {
  return {
    study_id: caseId,
    study_code: "E2E-SYNTHETIC-01",
    study_date: "2026-10-24",
    // Doctors may only edit cases assigned to them (strict_medical_ai §4); the viewer enforces it.
    assignee_id: "e2e-doctor-user",
    status: "ANALYZED",
    exam_status: "IN_PROGRESS",
    report_status: "PENDING",
    version: 1,
    review_revision: banSuaDoiBanXemXetMayChu,
    images: (singleSideUploadCase ? ["R"] : ["L", "R"]).map((laterality) => ({
      image_id: `synthetic-image-${laterality}`,
      laterality,
      width: laterality === "L" ? 640 : 512,
      height: laterality === "L" ? 480 : 512,
      source: laterality === "L" ? letterboxPngTongHop : pngTongHop,
      sourceIsModel: true,
      prediction: {
        prediction_id: `synthetic-prediction-${laterality}`,
        rle_mask: rectangleMaskRle(),
        measurements: null,
        provenance: { checkpoint_sha256: "synthetic-fixture-only" },
        uncertainty_map_base64: null,
      },
      review: banChupBaoCaoSanSang
        ? {
          review_id: `synthetic-review-${laterality}`,
          doctor_id: "synthetic-doctor",
          verified_mask_rle: rectangleMaskRle(),
        }
        : null,
    })),
  };
}

function json(route, data, status = 200) {
  return route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(data),
  });
}

async function freePort() {
  const listener = net.createServer();
  await new Promise((resolve, reject) => {
    listener.once("error", reject);
    listener.listen(0, "127.0.0.1", resolve);
  });
  const { port } = listener.address();
  await new Promise((resolve, reject) => listener.close((error) => error ? reject(error) : resolve()));
  return port;
}

async function startIsolatedServer() {
  assert.ok(fs.existsSync(python), `Python runner not found: ${python}`);
  const runtime = fs.mkdtempSync(path.join(os.tmpdir(), "clinical-workstation-e2e-"));
  const port = await freePort();
  const child = spawn(python, ["tests/serve_isolated_app.py"], {
    cwd: root,
    env: {
      ...process.env,
      APP_DATA_DIR: runtime,
      APP_DB_PATH: path.join(runtime, "workstation-e2e.sqlite3"),
      APP_JWT_SECRET: "synthetic-ui-e2e-jwt-secret-2026-10-24",
      APP_PATIENT_PID_HMAC_SECRET: "synthetic-ui-e2e-pid-hmac-secret-2026-10-24",
      APP_ADMIN_EMAIL: "admin@example.test",
      GOOGLE_CLIENT_ID: "isolated-e2e-google-client",
      HOST: "127.0.0.1",
      PORT: String(port),
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let serverOutput = "";
  child.stdout.on("data", (chunk) => { serverOutput = (serverOutput + chunk).slice(-6000); });
  child.stderr.on("data", (chunk) => { serverOutput = (serverOutput + chunk).slice(-6000); });

  const baseUrl = `http://127.0.0.1:${port}`;
  const deadline = Date.now() + 90_000;
  try {
    while (Date.now() < deadline) {
      if (child.exitCode !== null)
        throw new Error(`Isolated app exited before readiness.\n${serverOutput}`);
      try {
        const phanHoi = await fetch(`${baseUrl}/api/health/live`);
        if (phanHoi.ok) return { child, baseUrl, runtime };
      } catch {
        // Wait for the isolated test server to bind its local port.
      }
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
    throw new Error(`Isolated app did not become ready.\n${serverOutput}`);
  } catch (error) {
    try {
      await stopChild(child);
      goMoiTruongChay(runtime);
    } catch (cleanupError) {
      throw new AggregateError([error, cleanupError], "Workstation E2E setup and cleanup both failed.");
    }
    throw error;
  }
}

async function waitForPaint(page) {
  await page.evaluate(() => new Promise((resolve) =>
    requestAnimationFrame(() => requestAnimationFrame(resolve)),
  ));
}

async function test_research_candidate_preview_apply_undo(page, calls, apiTrace) {
  if (!(await page.locator('#assessmentAdvanced').count())) {
    assert.equal(await page.locator('#viewerInternalData').isVisible(), false);
    assert.equal(await page.locator('#researchCandidateMount').isVisible(), false);
    assert.doesNotMatch(await page.locator('#clinicalPanel').innerText(), /Chi tiết nâng cao/);
    console.log('PASS: removed advanced controls are absent from the visible and interactive viewer');
    return;
  }
  const baseline = await page.evaluate(() => {
    const state = window.__e2eState;
    const anh = state.case.images.find((item) => item.laterality === state.side);
    return {
      mask: Array.from(anh.mask),
      prediction: JSON.stringify(anh.prediction.rle_mask),
      historyLength: anh.history.length,
    };
  });
  const writesBefore = calls.mockedWrites.length;
  const requestsBefore = apiTrace.length;

  await page.locator("#clinicalPanel").waitFor({ state: "visible" });
  assert.deepEqual(await page.locator('.assessment-group > h3').allTextContents(), [
    'Đánh giá tổn thương', 'Ghi chú lâm sàng', 'Phân tích hình ảnh AI',
  ]);
  await page.locator('#assessmentAdvanced').evaluate(element => { element.open = true; });
  const panel = page.locator("#researchCandidatePanel");
  await panel.locator("summary").click();
  const preview = page.locator("#researchCandidatePreview");
  assert.equal(await preview.isDisabled(), true, "all candidate parameters start unanswered");
  await page.locator('[name="min_component_area"]').selectOption("0");
  await page.locator('[name="closing_kernel_size"]').selectOption("0");
  await page.locator('[name="fill_holes"]').selectOption("false");
  await page.locator('[name="smoothing_kernel_size"]').selectOption("none");
  assert.equal(await preview.isEnabled(), true);
  await preview.click();
  await page.locator('#researchCandidateStatus[data-status="PREVIEW"]').waitFor();
  assert.equal(await page.locator("#researchCandidateBaseline").isVisible(), true);
  assert.equal(await page.locator("#researchCandidateCandidate").isVisible(), true);
  assert.equal(await page.locator("#researchCandidateApply").isEnabled(), true);
  const maskPreviewPixels = await page.evaluate(() => {
    const pixel = (selector) => Array.from(document.querySelector(selector)
      .getContext("2d").getImageData(224, 224, 1, 1).data);
    return {
      baseline: pixel("#researchCandidateBaseline"),
      candidate: pixel("#researchCandidateCandidate"),
    };
  });
  assert.notDeepEqual(maskPreviewPixels.baseline, maskPreviewPixels.candidate,
    "mask thumbnails show the candidate difference over the original B-mode image");

  const requested = calls.candidates.at(-1);
  assert.deepEqual(requested, {
    study_id: caseId,
    image_id: "synthetic-image-L",
    prediction_id: "synthetic-prediction-L",
    min_component_area: 0,
    closing_kernel_size: 0,
    fill_holes: false,
    smoothing_kernel_size: null,
  });
  assert.equal("baseline_mask_rle" in requested, false, "client cannot supply its own baseline");
  assert.equal("patient_id" in requested, false, "candidate request contains no patient identifier");

  const previewMask = await page.evaluate(() => {
    const anh = window.__e2eState.case.images.find((item) => item.laterality === window.__e2eState.side);
    return Array.from(anh.mask);
  });
  assert.deepEqual(previewMask, baseline.mask, "preview does not mutate the editable mask");

  await page.locator("#researchCandidateApply").click();
  const afterApply = await page.evaluate(() => {
    const anh = window.__e2eState.case.images.find((item) => item.laterality === window.__e2eState.side);
    return {
      mask: Array.from(anh.mask),
      prediction: JSON.stringify(anh.prediction.rle_mask),
      historyLength: anh.history.length,
    };
  });
  assert.equal(afterApply.mask[224 * 512 + 224], 0, "explicit apply copies the candidate into the editable mask");
  assert.equal(afterApply.historyLength, baseline.historyLength + 1, "candidate apply creates one undo snapshot");
  assert.equal(afterApply.prediction, baseline.prediction, "stored AI prediction remains unchanged");
  const newServerPosts = calls.mockedWrites.slice(writesBefore).filter((entry) => !entry.endsWith("/measurements"));
  assert.deepEqual(newServerPosts, [], "candidate preview/apply issues no clinical persistence request");
  assert.equal(calls.mockedWrites.some((entry) => entry.includes("/reviews/")), false);
  assert.equal(calls.mockedWrites.some((entry) => entry.includes("confirm")), false);

  await page.keyboard.press("Control+z");
  assert.deepEqual(await page.evaluate(() => {
    const anh = window.__e2eState.case.images.find((item) => item.laterality === window.__e2eState.side);
    return Array.from(anh.mask);
  }), baseline.mask, "undo restores the exact baseline bytes");
  await page.keyboard.press("Control+y");
  assert.deepEqual(await page.evaluate(() => {
    const anh = window.__e2eState.case.images.find((item) => item.laterality === window.__e2eState.side);
    return Array.from(anh.mask);
  }), afterApply.mask, "redo restores the exact candidate bytes");
  await page.keyboard.press("Control+z");

  congChanBatchBanXemXet.enabled = true;
  congChanBatchBanXemXet.payload = null;
  congChanBatchBanXemXet.started = new Promise((resolve) => { congChanBatchBanXemXet.notifyStarted = resolve; });
  congChanBatchBanXemXet.response = new Promise((resolve) => { congChanBatchBanXemXet.release = resolve; });
  const batchStarted = congChanBatchBanXemXet.started;
  await page.locator('[data-action="save-review"]').click();
  await batchStarted;
  await page.waitForFunction(() => window.__e2eState.busy === true);
  const duringSave = await page.evaluate(() => {
    const anh = window.__e2eState.case.images.find((item) => item.laterality === window.__e2eState.side);
    return { mask: Array.from(anh.mask), historyLength: anh.history.length };
  });
  assert.equal(await page.locator("#researchCandidateApply").isDisabled(), true,
    "candidate Apply is visibly locked while the clinical review snapshot is being saved");
  await page.locator("#researchCandidateApply").evaluate((button) =>
    button.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true })),
  );
  assert.deepEqual(await page.evaluate(() => {
    const anh = window.__e2eState.case.images.find((item) => item.laterality === window.__e2eState.side);
    return { mask: Array.from(anh.mask), historyLength: anh.history.length };
  }), duringSave, "even a dispatched click cannot change the mask after the save snapshot");
  const blockedDrawPoint = await page.locator("#viewport").evaluate((canvas, target) => {
    const transform = canvas.getContext("2d").getTransform();
    const dpr = devicePixelRatio || 1;
    const scale = transform.a / dpr;
    const rect = canvas.getBoundingClientRect();
    return { x: rect.left + transform.e / dpr + target.x * scale,
      y: rect.top + transform.f / dpr + target.y * scale };
  }, { x: 100, y: 100 });
  await page.mouse.click(blockedDrawPoint.x, blockedDrawPoint.y);
  assert.deepEqual(await page.evaluate(() => {
    const anh = window.__e2eState.case.images.find((item) => item.laterality === window.__e2eState.side);
    return { mask: Array.from(anh.mask), historyLength: anh.history.length };
  }), duringSave, "a browser pointer click during the pending save cannot mutate the snapshotted mask");
  assert.deepEqual(congChanBatchBanXemXet.payload.reviews[0].verified_mask_rle,
    maHoaRleMatNa(duringSave.mask), "the delayed save retains the exact snapshotted mask bytes");

  const telemetry = calls.hitlEvents.flat().find((event) =>
    event.event_type === "EDIT_COMMITTED" && event.payload?.tool === "candidate_apply",
  );
  assert.ok(telemetry, "candidate apply is represented in HITL telemetry before review acknowledgement");
  assert.deepEqual({
    algorithm: telemetry.payload.candidate_algorithm,
    version: telemetry.payload.candidate_algorithm_version,
    predictionId: telemetry.payload.candidate_prediction_id,
    modelVersion: telemetry.payload.candidate_model_version,
    minComponentArea: telemetry.payload.candidate_min_component_area,
    closingKernelSize: telemetry.payload.candidate_closing_kernel_size,
    fillHoles: telemetry.payload.candidate_fill_holes,
    smoothingKernelSize: telemetry.payload.candidate_smoothing_kernel_size,
  }, {
    algorithm: "explicit_morphology_candidate",
    version: "1.0.0",
    predictionId: "synthetic-prediction-L",
    modelVersion: "synthetic-e2e-v1",
    minComponentArea: 0,
    closingKernelSize: 0,
    fillHoles: false,
    smoothingKernelSize: null,
  }, "saved HITL provenance identifies the transform and source prediction");
  const candidateWatermark = congChanBatchBanXemXet.payload.telemetry_tasks.find((item) =>
    item.task_id === telemetry.task_id,
  );
  assert.ok(candidateWatermark && candidateWatermark.last_seq >= telemetry.seq,
    "review save watermark includes the candidate, undo and redo audit sequence");

  congChanBatchBanXemXet.release({ status: 200, body: { status: "SUCCESS", reviews: [] } });
  await page.waitForFunction(() => window.__e2eState.busy === false);
  congChanBatchBanXemXet.enabled = false;

  const candidateTrace = apiTrace.slice(requestsBefore).filter((entry) => entry.includes("/api/v1/segment/candidate"));
  assert.deepEqual(candidateTrace, ["POST /api/v1/segment/candidate"]);
  console.log("PASS: RUO candidate preview stays read-only; explicit apply is undoable and does not persist the AI prediction");
}

async function test_orads_quick_pick_is_empty_by_default_and_updates_existing_draft(page, calls) {
  const quickPicks = page.locator('[data-action="orads-quick-pick"]');
  assert.equal(await quickPicks.count(), 0, 'Only one editable O-RADS control');
  assert.deepEqual(await page.locator('#oradsScore option').evaluateAll(options => options.map(option => option.value)), ['', 'O-RADS 0', 'O-RADS 1', 'O-RADS 2', 'O-RADS 3', 'O-RADS 4', 'O-RADS 5']);
  assert.equal(await page.locator("#oradsScore").inputValue(), "", "no category is preselected");
  assert.deepEqual(
    await quickPicks.evaluateAll((buttons) => buttons.map((button) => button.getAttribute("aria-pressed"))),
    [],
  );

  const localDraftBefore = await page.evaluate(() => {
    const state = window.__e2eState;
    return localStorage.getItem(`ova.draft.live.${state.user?.id}.${state.case.study_id}`);
  });
  const writesBefore = calls.mockedWrites.length;
  const requestsBefore = apiTrace.length;
  await page.locator('#oradsScore').selectOption('O-RADS 3');
  assert.equal(await page.locator("#oradsScore").inputValue(), "O-RADS 3");
  assert.deepEqual(await page.evaluate(() => {
    const state = window.__e2eState;
    const anh = state.case.images.find((item) => item.laterality === state.side);
    return { value: anh.orads, dirty: state.dirty };
  }), { value: "O-RADS 3", dirty: true }, "selection reuses the clinician draft change path");
  await page.waitForTimeout(250);
  assert.equal(await page.evaluate(() => {
    const state = window.__e2eState;
    const saved = JSON.parse(localStorage.getItem(`ova.draft.live.${state.user?.id}.${state.case.study_id}`));
    return saved?.images?.some(anh => anh.orads === 'O-RADS 3');
  }), true, "dropdown preserves the local draft without a server write");
  assert.equal(calls.mockedWrites.length, writesBefore, "draft selection does not persist before review save");
  assert.deepEqual(clinicalApiCallsSince(requestsBefore), [], "draft selection starts no clinical API request");
}

async function test_orads_quick_pick_respects_readonly_and_does_not_write(page, calls) {
  const selected = await page.locator("#oradsScore").inputValue();
  const writesBefore = calls.mockedWrites.length;
  await page.evaluate(() => window.dispatchEvent(new CustomEvent("ova:lease-lost")));
  await page.waitForFunction(() => {
    const select = document.querySelector("#oradsScore");
    const buttons = [...document.querySelectorAll('[data-action="orads-quick-pick"]')];
    return select?.disabled && buttons.length === 0;
  });
  assert.equal(await page.locator("#oradsScore").inputValue(), selected, "lease loss preserves the existing clinician choice");
  assert.equal(calls.mockedWrites.length, writesBefore, "readonly transition issues no clinical write");
}

async function test_descriptor_orads_autofills_and_physician_override_wins(page, calls) {
  // O-RADS is calculated server-side from observed descriptors (IOTA + wall chip + calibrated D1 + menopause),
  // fills the empty select, recalculates when descriptors change, and never replaces a physician choice.
  assert.equal(await page.locator("#btnApplyAutoAssessment").count(), 0, "no redundant bulk-apply button");
  const side = await page.evaluate(() => window.__e2eState.side);
  const stashed = await page.evaluate((s) => {
    const anh = window.__e2eState.case.images.find((item) => item.laterality === s);
    const saved = { review: anh.review, orads: anh.orads, oradsEdited: anh.oradsEdited, morphology: anh.morphology,
      morphologyDesc: anh.morphologyDesc, notes: anh.notes, iotaEdited: anh.iotaEdited };
    Object.assign(anh, { review: null, orads: "", oradsEdited: false, _autoFilledOrads: false, notes: "",
      autoNotesDesc: null, _clinicalDraft: null, morphologyDesc: "" });
    return saved;
  }, side);
  const other = side === "L" ? "R" : "L";
  const reselect = async () => {
    await page.locator(`[data-action="side-${other}"]`).click();
    await page.waitForFunction((s) => window.__e2eState.side === s, other);
    await page.locator(`[data-action="side-${side}"]`).click();
    await page.waitForFunction((s) => window.__e2eState.side === s, side);
  };
  await reselect();
  await page.locator("#iotaMorphology").selectOption("Nang đơn thùy dịch trong");
  assert.equal(await page.locator('[data-chip="Dạng nang"]').evaluate((b) => b.classList.contains("selected")), true,
    "the composition implied by IOTA is shown without being stored");
  assert.equal(await page.locator("#oradsScore").inputValue(), "", "no O-RADS without the observed wall descriptor");
  await page.locator('[data-chip="Thành mỏng, nhẵn"]').click();
  assert.equal(await page.locator('[data-chip="Thành mỏng, nhẵn"]').getAttribute("aria-pressed"), "true");
  await page.waitForFunction(() => document.querySelector("#oradsScore").value === "O-RADS 2", null, { timeout: 10000 });
  await page.getByText("O-RADS tự tính: O-RADS 2 · chờ bác sĩ duyệt").waitFor();
  const sent = calls.clinicalDrafts.at(-1).clinical_findings;
  assert.deepEqual(sent.echo_features, ["Thành mỏng, nhẵn"], "chips reach the draft as structured findings");
  assert.doesNotMatch(await page.locator("#notes").inputValue(), /Thành mỏng, nhẵn;|Gợi ý/, "chips are not pasted into the notes");
  await page.waitForFunction(() => document.querySelector("#notes").value.includes("O-RADS 2"), null, { timeout: 10000 });

  // Removing the descriptor withdraws the calculated (unapproved) category.
  await page.locator('[data-chip="Thành mỏng, nhẵn"]').click();
  await page.waitForFunction(() => document.querySelector("#oradsScore").value === "", null, { timeout: 10000 });

  // A physician choice is never replaced by a recalculation.
  await page.locator("#oradsScore").selectOption("O-RADS 3");
  await page.locator('[data-chip="Thành mỏng, nhẵn"]').click();
  await page.waitForTimeout(1500);
  assert.equal(await page.locator("#oradsScore").inputValue(), "O-RADS 3", "physician override wins");
  await reselect();
  assert.equal(await page.locator("#oradsScore").inputValue(), "O-RADS 3", "override survives side changes");

  await page.evaluate(({ s, saved }) => {
    const anh = window.__e2eState.case.images.find((item) => item.laterality === s);
    Object.assign(anh, saved, { _autoFilledOrads: false, _calculatedOrads: null, autoNotesDesc: null, _clinicalDraft: null });
  }, { s: side, saved: stashed });
  await reselect();
  console.log("PASS: descriptor O-RADS auto-fills, recalculates, and a physician override survives side changes");
}

async function test_notes_paragraph_auto_drafts_and_never_overwrites_physician_text(page, calls) {
  // The findings paragraph comes from the server draft (LLM or template) for the viewer's current findings;
  // it is regenerated when findings change and never replaces text the physician wrote.
  const reselect = async () => {
    await page.locator('[data-action="side-L"]').click();
    await page.waitForFunction(() => window.__e2eState.side === "L");
    await page.locator('[data-action="side-R"]').click();
    await page.waitForFunction(() => window.__e2eState.side === "R");
  };
  const stashed = await page.evaluate(() => {
    const right = window.__e2eState.case.images.find((anh) => anh.laterality === "R");
    const saved = { review: right.review, notes: right.notes, orads: right.orads };
    Object.assign(right, { review: null, notes: "", orads: "", autoNotesDesc: null, _clinicalDraft: null });
    return saved;
  });
  const before = calls.clinicalDrafts.length;
  await reselect();
  await page.waitForFunction(() => document.querySelector("#notes").value.startsWith("Buồng trứng phải"), null, { timeout: 10000 });
  const draft = calls.clinicalDrafts.at(-1);
  assert.ok(calls.clinicalDrafts.length > before, "the viewer requests a findings-aware draft");
  assert.equal(draft.image_id, "synthetic-image-R");
  assert.equal(draft.clinical_findings.d1_mm, undefined, "uncalibrated pixel sizes are never sent as findings");
  assert.doesNotMatch(await page.locator("#notes").inputValue(), /Gợi ý|AI|px/);

  calls.clinicalDraftMode = "fallback";
  await page.locator("#oradsScore").selectOption("O-RADS 2");
  await page.getByText(/Bản nháp lỗi thời/).waitFor();
  await page.waitForFunction(() => document.querySelector("#notes").value.includes("O-RADS 2"), null, { timeout: 10000 });
  await page.getByText("Dùng mẫu nhận định từ dữ liệu đã ghi. Vui lòng rà soát.", { exact: true }).waitFor();
  assert.equal(calls.clinicalDrafts.at(-1).clinical_findings.orads, "O-RADS 2", "an O-RADS change regenerates the paragraph");

  await page.locator("#notes").fill("Nhận định riêng của bác sĩ.");
  await page.locator("#notes").blur();
  calls.clinicalDraftMode = "failure";
  await page.locator("#oradsScore").selectOption("O-RADS 3");
  const failureNotice = page.getByText("Không tạo được bản nháp. Bạn vẫn có thể nhập nhận định.", { exact: true });
  await failureNotice.waitFor();
  assert.equal(await failureNotice.count(), 1);
  assert.equal(await page.locator("#notes").inputValue(), "Nhận định riêng của bác sĩ.",
    "physician-written notes are never overwritten by a regenerated draft");
  calls.clinicalDraftMode = null;

  await page.evaluate((saved) => {
    const right = window.__e2eState.case.images.find((anh) => anh.laterality === "R");
    Object.assign(right, saved, { autoNotesDesc: null, _clinicalDraft: null, oradsEdited: false });
  }, stashed);
  await reselect();
  console.log("PASS: notes paragraph auto-drafts from current findings and never overwrites physician text");
}

async function test_neutral_note_phrases_are_local_and_restore_caret(page, calls) {
  await page.waitForTimeout(250);
  const notes = page.locator("#notes");
  const requestsBefore = apiTrace.length;
  const writesBefore = calls.mockedWrites.length;
  await notes.fill(".obs");
  assert.equal(await notes.inputValue(), ".obs", "typing a token alone does not expand a longer word prefix");
  await notes.press("Space");
  assert.equal(await notes.inputValue(), "Mô tả:  ", "a neutral token expands when followed by a boundary");
  assert.equal(
    await notes.evaluate((element) => element.selectionStart),
    "Mô tả:  ".length,
    "the caret remains after the inserted phrase and original delimiter",
  );
  assert.deepEqual(await page.evaluate(() => {
    const state = window.__e2eState;
    const anh = state.case.images.find((item) => item.laterality === state.side);
    return { note: anh.notes, dirty: state.dirty };
  }), { note: "Mô tả:  ", dirty: true }, "the expanded text follows the existing doctor draft path");
  await page.waitForTimeout(250);
  assert.deepEqual(clinicalApiCallsSince(requestsBefore), [], "note typing and expansion do not call clinical APIs");
  assert.equal(calls.mockedWrites.length, writesBefore, "phrase expansion causes no API write");
  await notes.fill("");
}

async function test_overlay_visibility_button_and_o_shortcut_preserve_mask_and_dirty_state(page, calls) {
  const toggle = page.locator('[data-action="overlay-visibility"]');
  assert.equal(await toggle.count(), 1, "the accessible overlay control is present");
  assert.equal(await toggle.getAttribute("aria-label"), "Hiện hoặc ẩn đường viền phân đoạn");

  const waitForOverlay = async (visible) => {
    await page.waitForFunction(
      (expected) => document.querySelector('[data-action="overlay-visibility"]')?.getAttribute("aria-pressed") === String(expected),
      visible,
    );
    await waitForPaint(page);
  };
  const centerPixel = () => page.evaluate(() => {
    const canvas = document.querySelector("#viewport");
    return Array.from(canvas.getContext("2d").getImageData(Math.floor(canvas.width / 2), Math.floor(canvas.height / 2), 1, 1).data);
  });
  const matNaDangHoatDong = () => page.evaluate(() => {
    const state = window.__e2eState;
    const anh = state.case.images.find((item) => item.laterality === state.side);
    return { mask: Array.from(anh.mask), dirty: state.dirty };
  });

  await page.locator("#viewport").focus();
  await page.keyboard.press("k");
  await page.locator('[data-action="layer-0"]').click();
  await waitForOverlay(false);
  const baseline = await matNaDangHoatDong();
  const writesBefore = calls.mockedWrites.length;
  const rawPixel = await centerPixel();
  await toggle.click();
  await waitForOverlay(true);
  const overlayPixel = await centerPixel();
  assert.notDeepEqual(overlayPixel.slice(0, 3), rawPixel.slice(0, 3), "toggle displays the overlay pixels");
  assert.deepEqual(await matNaDangHoatDong(), baseline, "view-only toggle preserves mask bytes and dirty state");
  await toggle.click();
  await waitForOverlay(false);
  assert.deepEqual(await centerPixel(), rawPixel, "second toggle restores the prior raw layer");
  assert.deepEqual(await matNaDangHoatDong(), baseline);

  await page.locator("#viewport").evaluate((element) => {
    element.focus();
    element.dispatchEvent(new KeyboardEvent("keydown", { key: "o", bubbles: true }));
  });
  await waitForOverlay(true);
  assert.equal(await page.locator("#viewport").evaluate((element) => document.activeElement === element), true,
    "O changes the view without moving keyboard focus");
  await page.locator("#notes").evaluate((element) => {
    element.focus();
    element.dispatchEvent(new KeyboardEvent("keydown", { key: "o", bubbles: true }));
  });
  assert.equal(await toggle.getAttribute("aria-pressed"), "true", "O does not hijack note editing");
  await page.locator("#oradsScore").evaluate((element) => {
    element.focus();
    element.dispatchEvent(new KeyboardEvent("keydown", { key: "o", bubbles: true }));
  });
  assert.equal(await toggle.getAttribute("aria-pressed"), "true", "O does not hijack select controls");

  await page.evaluate(() => document.querySelector("#modal").showModal());
  await page.locator("#modal").evaluate((element) =>
    element.dispatchEvent(new KeyboardEvent("keydown", { key: "o", bubbles: true })),
  );
  assert.equal(await toggle.getAttribute("aria-pressed"), "true", "O is ignored while a dialog is open");
  await page.evaluate(() => document.querySelector("#modal").close());
  await page.locator("#viewport").evaluate((element) => {
    const event = new KeyboardEvent("keydown", { key: "o", bubbles: true });
    Object.defineProperty(event, "isComposing", { value: true });
    element.dispatchEvent(event);
  });
  assert.equal(await toggle.getAttribute("aria-pressed"), "true", "O is ignored during IME composition");
  assert.equal(calls.mockedWrites.length, writesBefore, "overlay controls issue no API writes");

  await page.locator('[data-action="layer-1"]').click();
  await waitForOverlay(false);
  await page.locator("#viewport").focus();
  await page.keyboard.down("Space");
  await page.keyboard.press("o");
  await waitForPaint(page);
  assert.deepEqual(await centerPixel(), rawPixel, "Space still peeks the unmodified source while O changes the underlying view");
  await page.keyboard.up("Space");
  await waitForOverlay(true);
  await toggle.focus();
  await page.keyboard.press("Tab");
  assert.notEqual(await page.evaluate(() => document.activeElement?.dataset?.action), "overlay-visibility",
    "Tab retains native focus navigation");
  const beforeSideChange = await matNaDangHoatDong();
  const startingSide = await page.evaluate(() => window.__e2eState.side);
  const otherSide = startingSide === "L" ? "R" : "L";
  const rightMeasurement = page.waitForResponse((phanHoi) =>
    new URL(phanHoi.url()).pathname === `/api/images/synthetic-image-${otherSide}/measurements` &&
    phanHoi.request().method() === "POST",
  );
  await page.locator(`[data-action="side-${otherSide}"]`).click();
  await page.waitForFunction((side) => window.__e2eState.side === side, otherSide);
  await rightMeasurement;
  const alternateBaseline = await matNaDangHoatDong();
  const alternateWritesBefore = calls.mockedWrites.length;
  await toggle.click();
  await waitForOverlay(false);
  assert.deepEqual(await matNaDangHoatDong(), alternateBaseline, "side change cannot apply a stale or mutate a current mask");
  assert.equal(calls.mockedWrites.length, alternateWritesBefore,
    `side-specific overlay toggle issues no API writes: ${calls.mockedWrites.slice(alternateWritesBefore).join(", ")}`);
  await page.locator(`[data-action="side-${startingSide}"]`).click();
  await page.waitForFunction((side) => window.__e2eState.side === side, startingSide);
  assert.deepEqual(await matNaDangHoatDong(), beforeSideChange, "returning to the prior side restores its unchanged mask");
  await page.keyboard.press("k");
}

function armReviewBatchGate() {
  congChanBatchBanXemXet.enabled = true;
  congChanBatchBanXemXet.payload = null;
  congChanBatchBanXemXet.started = new Promise((resolve) => { congChanBatchBanXemXet.notifyStarted = resolve; });
  congChanBatchBanXemXet.response = new Promise((resolve) => { congChanBatchBanXemXet.release = resolve; });
  return { started: congChanBatchBanXemXet.started, release: congChanBatchBanXemXet.release };
}

function completeReviewAck(payload) {
  return {
    status: "SUCCESS",
    study_id: payload.study_id,
    review_revision: payload.expected_revision + 1,
    reviews: payload.reviews.map((banXemXet) => ({
      image_id: banXemXet.image_id,
      prediction_id: banXemXet.prediction_id,
      doctor_action: banXemXet.doctor_action,
      review_status: banXemXet.review_status,
      disposition: banXemXet.disposition,
      exclusion_reason: banXemXet.exclusion_reason,
      review_id: `synthetic-review-${banXemXet.image_id}`,
    })),
  };
}

async function advanceRevisionViaLease(page, expectedRevision) {
  const calibrate = page.getByRole("button", { name: "Hiệu chuẩn", exact: true });
  assert.equal(await calibrate.evaluate((button) => button.nextElementSibling.id), "btnRerunAI");
  await page.locator('[data-tool="fit"]').click();
  await calibrate.click();
  assert.equal(await calibrate.getAttribute("aria-pressed"), "true");
  const canvas = await page.locator("#viewport").boundingBox();
  const scale = Math.min(canvas.width / 512, canvas.height / 512) * 0.94;
  const x = canvas.x + canvas.width / 2;
  const y = canvas.y + canvas.height / 2;
  await page.mouse.click(x, y);
  await page.keyboard.press("Escape");
  assert.equal(await calibrate.getAttribute("aria-pressed"), "false");

  await calibrate.click();
  await page.mouse.click(x, y);
  await page.mouse.click(x + 80 * scale, y);
  const dialog = page.locator("#modal").filter({ has: page.getByRole("heading", { name: "Hiệu chuẩn thước đo" }) });
  await dialog.getByLabel("Khoảng cách thực giữa hai vạch (mm)").fill("50");
  const responsePromise = page.waitForResponse((phanHoi) =>
    phanHoi.request().method() === "POST" &&
    new URL(phanHoi.url()).pathname.endsWith("/calibrate"),
  );
  await dialog.getByRole("button", { name: "Áp dụng" }).click();
  const phanHoi = await responsePromise;
  assert.equal(phanHoi.status(), 200, await phanHoi.text());
  assert.equal(new URL(phanHoi.url()).pathname, "/api/images/synthetic-image-L/calibrate");
  assert.ok(Math.abs(calls.calibrations.at(-1) - 0.5) < 0.01, "Distance is measured in source pixels");
  assert.equal(calls.calibrationRevisions.at(-1), String(expectedRevision),
    "The next lease-protected write uses the expected review revision");
  await page.waitForFunction((revision) =>
    window.__e2eState.case.review_revision === revision + 1 &&
    window.__e2eState.case.images[0].calibration_source === "manual_caliper" &&
    window.__e2eState.busy === false,
  expectedRevision);
}

async function test_online_retry_updates_live_viewer_lease(page) {
  await page.locator('[data-action="side-L"]').click();
  async function queueDraft(note) {
    await page.evaluate(() => {
      Object.defineProperty(navigator, "onLine", { configurable: true, value: false });
    });
    await page.locator("#notes").fill(note);
    await page.locator('[data-action="save-draft"]').click();
    await page.getByText(/Bản nháp chờ đồng bộ/).first().waitFor();
    const snapshot = await page.evaluate(() => {
      const state = window.__e2eState;
      return { pending: state.pendingReview, caseId: state.case.study_id,
        userId: state.user.id, revision: state.case.review_revision };
    });
    assert.deepEqual(snapshot.pending, {
      caseId: snapshot.caseId, userId: snapshot.userId, revision: snapshot.revision, draft: true,
    });
    return snapshot;
  }
  const offline = await queueDraft("Synthetic offline review note");
  assert.equal(offline.revision, banSuaDoiBanXemXetMayChu);

  await page.evaluate(() => {
    Object.defineProperty(navigator, "onLine", { configurable: true, value: true });
  });
  const failedGate = armReviewBatchGate();
  const failedRequest = page.waitForRequest((request) =>
    request.method() === "POST" && new URL(request.url()).pathname === "/api/reviews/batch",
  );
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await failedRequest;
  await failedGate.started;
  assert.equal(congChanBatchBanXemXet.payload.expected_revision, offline.revision);
  failedGate.release({
    status: 200,
    body: {
      status: "FAILURE",
      study_id: offline.caseId,
      review_revision: offline.revision,
      reviews: [],
    },
  });
  await page.waitForFunction(() => window.__e2eState.busy === false);
  const afterFailure = await page.evaluate(() => ({
    revision: window.__e2eState.case.review_revision,
    dirty: window.__e2eState.dirty,
  }));
  assert.equal(afterFailure.revision, offline.revision,
    "A failed online retry must not acknowledge a case revision");
  assert.equal(afterFailure.dirty, true, "The unsaved review draft remains dirty after failure");
  congChanBatchBanXemXet.enabled = false;

  // This lease-protected write proves the failed retry left the live lease at the same revision.
  await advanceRevisionViaLease(page, offline.revision);
  const revisionAfterFailureProbe = offline.revision + 1;

  const retriedDraft = await queueDraft("Synthetic offline review note at the current revision");
  assert.equal(retriedDraft.revision, revisionAfterFailureProbe);
  await page.evaluate(() => {
    Object.defineProperty(navigator, "onLine", { configurable: true, value: true });
  });
  const successGate = armReviewBatchGate();
  const successRequest = page.waitForRequest((request) =>
    request.method() === "POST" && new URL(request.url()).pathname === "/api/reviews/batch",
  );
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await successRequest;
  await successGate.started;
  const successPayload = congChanBatchBanXemXet.payload;
  assert.equal(successPayload.expected_revision, revisionAfterFailureProbe);
  assert.equal(successPayload.review_status, "DRAFT");
  assert.equal(successPayload.complete_exam ?? false, false);
  successGate.release({ status: 200, body: completeReviewAck(successPayload) });
  await page.waitForFunction((revision) =>
    window.__e2eState.busy === false && window.__e2eState.case.review_revision === revision,
  revisionAfterFailureProbe + 1);
  assert.equal(banSuaDoiBanXemXetMayChu, revisionAfterFailureProbe + 1,
    "The synthetic server records the acknowledged review revision");
  congChanBatchBanXemXet.enabled = false;

  // A completed exam moves to COMPLETED / REVIEWED; existing rules then lock clinical writes.
  await page.evaluate(() => {
    if (window.__e2eState.case.report_status !== "PARTIALLY_REVIEWED")
      throw new Error("A saved draft changed the report to an invalid state.");
    window.__e2eState.case.exam_status = "COMPLETED";
    window.__e2eState.case.report_status = "REVIEWED";
    document.querySelector("#page")?.dispatchEvent(new CustomEvent("ova:review-lock-changed"));
  });
  const afterSuccess = await page.evaluate(() => {
    return {
      report_status: window.__e2eState.case.report_status,
      exam_status: window.__e2eState.case.exam_status,
      readOnlyLayout: Boolean(document.querySelector(".viewer-readonly")),
    };
  });
  assert.deepEqual(afterSuccess, { report_status: "REVIEWED", exam_status: "COMPLETED", readOnlyLayout: true },
    "After a completed review the layout is read-only");
  const addImageButton = page.locator('[data-action="add-viewer-image"]');
  assert.equal(await addImageButton.isVisible(), false, "Examined cases hide the upload button");
  assert.equal(await addImageButton.isDisabled(), true, "Examined cases disable the upload action");
  assert.equal(await page.locator("#viewerImageSelect").isEnabled(), true, "Examined cases can still switch between saved images");
  console.log("PASS: online review retry preserves the live lease on failure and advances it after success");
}

async function main() {
  const server = await startIsolatedServer();
  let browser;
  try {
    browser = await chromium.launch({ headless: true, ...(chromePath ? { executablePath: chromePath } : {}) });
    const context = await browser.newContext({
      viewport: { width: 1440, height: 960 },
      hasTouch: true,
      bypassCSP: process.env.UI_AXE_PROBE === '1',
    });
    const page = await context.newPage();
    let simulatedUpload;
    let observedInjectedDraftFailure = 0;
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (message) => {
      if (message.type() === "error") {
        const expected409 = "Failed to load resource: the server responded with a status of 409 (Conflict)";
        if (loiHttpHieuChuanKyVong && message.text() === expected409) {
          loiHttpHieuChuanKyVong = false;
          return;
        }
        const expected502 = "Failed to load resource: the server responded with a status of 502 (Bad Gateway)";
        if (calls.clinicalDraftMode === "failure" && message.text() === expected502 &&
            message.location().url.endsWith(`/api/v1/cases/${caseId}/assessment-suggestions`)) {
          observedInjectedDraftFailure += 1;
          return;
        }
        errors.push([message.text(), message.location().url].filter(Boolean).join(" · "));
      }
    });

    await page.route("**/api/**", async (route) => {
      const request = route.request();
      const method = request.method();
      const url = new URL(request.url());
      const pathName = url.pathname;
      apiTrace.push(`${method} ${pathName}`);
      const maAnh = pathName.match(/^\/api\/images\/(synthetic-image-(?:[LR]|new))\/(.+)$/);

      if (pathName === "/api/upload" && method === "POST") {
        const headers = request.headers();
        assert.equal(headers["x-case-lease-token"], "synthetic-lease-token");
        assert.ok(headers["x-case-page-instance-id"]);
        assert.ok(headers["idempotency-key"]);
        assert.ok(request.postData().includes(`name="study_id"\r\n\r\n${caseId}`));
        assert.ok(request.postData().includes('name="laterality"\r\n\r\nR'));
        if (!simulatedUpload) {
          assert.equal(headers["x-case-expected-revision"], String(banSuaDoiBanXemXetMayChu));
          simulatedUpload = {
            idempotencyKey: headers["idempotency-key"],
            previousRevision: banSuaDoiBanXemXetMayChu++,
          };
          return route.fulfill({ status: 200, body: "" });
        }
        assert.equal(headers["idempotency-key"], simulatedUpload.idempotencyKey);
        assert.equal(headers["x-case-expected-revision"], String(simulatedUpload.previousRevision));
        return json(route, {
          study_id: caseId, image_id: "synthetic-image-new", laterality: "R",
          dimensions: [512, 512], review_revision: banSuaDoiBanXemXetMayChu,
        });
      }

      // Synthetic reviews exist only in this harness, so the region-matching reads are served here too.
      const regionRead = pathName.match(/^\/api\/cases\/[^/]+\/images\/([^/]+)\/(?:reviews\/([^/]+)\/)?(region-candidates|region-assignments|region-proposals)$/);
      if (regionRead && method === "GET") {
        const [, imageId, reviewId, kind] = regionRead;
        if (kind === "region-assignments") return json(route, { image_id: imageId, assignment: null, stale: false });
        const common = { study_id: caseId, image_id: imageId, review_id: reviewId, mask_sha256: "synthetic", algorithm: "synthetic" };
        return json(route, kind === "region-candidates" ? { ...common, components: [] }
          : { ...common, unambiguous: [], ambiguous: [], new_components: [], missing_previous_ids: [] });
      }
      if (pathName === `/api/v1/cases/${caseId}/assessment-suggestions` && method === "POST") {
        const body = request.postDataJSON();
        calls.clinicalDrafts.push(body);
        if (calls.clinicalDraftMode === "failure")
          return json(route, { detail: "Synthetic provider error" }, 502);
        const findings = body.clinical_findings || {};
        const orads = findings.orads;
        const side = body.image_id.endsWith("-L") ? "trái" : "phải";
        // Synthetic stand-in for the descriptor rule: simple cyst + smooth thin wall -> O-RADS 2.
        const calculated = findings.iota === "Nang đơn thùy dịch trong" &&
          (findings.echo_features || []).includes("Thành mỏng, nhẵn") ? "O-RADS 2" : null;
        return json(route, { status: "suggested", morphology: { value: null }, orads: { value: calculated },
          notes: { text: `Buồng trứng ${side} có nang đơn thùy.${orads ? ` ${orads}.` : ""}`,
            status: calls.clinicalDraftMode === "fallback" ? "template_fallback" : "suggested", is_ai_draft: true } });
      }
      if (pathName === `/api/v1/cases/${caseId}/assessment-suggestions` && method === "GET")
        return json(route, assessmentResponses.get(url.searchParams.get("image_id")) ??
          { status: "insufficient_data", orads: { value: null } });
      if (pathName === `/api/cases/${caseId}` && method === "GET")
        return json(route, caBenhTongHop());
      if (pathName === `/api/workspace/cases/${caseId}/lease` && method === "POST") {
        return json(route, {
          granted: true,
          lease_token: "synthetic-lease-token",
          expected_review_revision: banSuaDoiBanXemXetMayChu,
          expires_at: "2099-01-01T00:00:00Z",
        });
      }
      if (pathName === `/api/workspace/cases/${caseId}/lease` && method === "DELETE") {
        return route.fulfill({ status: 204, body: "" });
      }
      if (pathName === "/api/hitl/sessions" && method === "POST") {
        calls.mockedWrites.push(`${method} ${pathName}`);
        return json(route, { id: "synthetic-hitl-session" });
      }
      if (pathName === "/api/hitl/sessions/synthetic-hitl-session/events" && method === "POST") {
        calls.hitlEvents.push(request.postDataJSON()?.events || []);
        calls.mockedWrites.push(`${method} ${pathName}`);
        return json(route, { accepted: true, count: 1 });
      }
      if (pathName === "/api/reviews/batch" && method === "POST" && congChanBatchBanXemXet.enabled) {
        congChanBatchBanXemXet.payload = request.postDataJSON();
        congChanBatchBanXemXet.notifyStarted?.();
        const phanHoi = await congChanBatchBanXemXet.response;
        if (phanHoi.body?.status === "SUCCESS" && Number.isInteger(phanHoi.body.review_revision))
          banSuaDoiBanXemXetMayChu = phanHoi.body.review_revision;
        return json(route, phanHoi.body, phanHoi.status);
      }
      if (maAnh?.[2] === "viewer-source" && method === "GET")
        return json(route, { image_id: maAnh[1], original_image_base64: maAnh[1].endsWith("-L") ? letterboxPngTongHop : pngTongHop });
      if (maAnh?.[2] === "source.png" && method === "GET")
        return route.fulfill({ contentType: "image/png", body: maAnh[1].endsWith("-L")
          ? syntheticColorDopplerPng
          : Buffer.from(pngTongHop.split(",")[1], "base64") });
      if (maAnh?.[2] === "measurements" && method === "POST") {
        const payload = request.postDataJSON();
        calls.measurements.push({ imageId: maAnh[1], hasMask: Array.isArray(payload.rle_mask?.counts) });
        calls.mockedWrites.push(`${method} ${pathName}`);
        return json(route, {
          max_diameter_px: 64,
          ortho_diameter_px: 64,
          total_area_px: 4096,
          max_diameter_mm: calibratedImages.has(maAnh[1]) ? 32 : null,
          ortho_diameter_mm: calibratedImages.has(maAnh[1]) ? 32 : null,
          total_area_cm2: calibratedImages.has(maAnh[1]) ? 10.24 : null,
          pixel_spacing_mm: calibratedImages.has(maAnh[1]) ? 0.5 : null,
          calibration_source: calibratedImages.has(maAnh[1]) ? "MANUAL" : null,
          calibrated: calibratedImages.has(maAnh[1]),
          coordinate_space: "decoded-source-image",
          lesions: [],
        });
      }
      if (maAnh?.[2] === "calibrate" && method === "POST") {
        const requestedSpacing = Number(url.searchParams.get("pixel_spacing_mm"));
        calls.calibrations.push(requestedSpacing);
        const expectedRevision = request.headers()["x-case-expected-revision"];
        calls.calibrationRevisions.push(expectedRevision);
        calls.mockedWrites.push(`${method} ${pathName}`);
        if (Number(expectedRevision) !== banSuaDoiBanXemXetMayChu)
          return json(route, { detail: "Synthetic stale calibration revision." }, 409);
        if (rejectNextCalibration) {
          rejectNextCalibration = false;
          return json(route, { detail: "Synthetic calibration rejected: invalid stored provenance." }, 409);
        }
        calibratedImages.add(maAnh[1]);
        banSuaDoiBanXemXetMayChu += 1;
        return json(route, {
          status: "CALIBRATED",
          image_id: maAnh[1],
          review_revision: banSuaDoiBanXemXetMayChu,
          pixel_spacing_mm: requestedSpacing,
          calibration_source: "manual_caliper",
        });
      }
      if (pathName === "/api/v1/segment/candidate" && method === "POST") {
        const payload = request.postDataJSON();
        calls.candidates.push(payload);
        return json(route, {
          success: true,
          baseline_mask_rle: rectangleMaskRle(),
          candidate_mask_rle: rleMatNaUngVien(),
          candidate_parameters: {
            min_component_area: payload.min_component_area,
            closing_kernel_size: payload.closing_kernel_size,
            fill_holes: payload.fill_holes,
            smoothing_kernel_size: payload.smoothing_kernel_size,
          },
          provenance: {
            prediction_id: payload.prediction_id,
            model_version: "synthetic-e2e-v1",
            checkpoint_sha256: null,
            algorithm: "explicit_morphology_candidate",
            algorithm_version: "1.0.0",
          },
        });
      }

      const allowedServerRequests = new Set([
        "POST /api/auth/google/callback",
        "POST /api/auth/logout",
        "POST /api/cases/search", // Read-only paginated case search.
      ]);
      if (["POST", "PUT", "PATCH", "DELETE"].includes(method) && !allowedServerRequests.has(`${method} ${pathName}`)) {
        calls.blockedWrites.push(`${method} ${pathName}`);
        return route.abort("blockedbyclient");
      }
      return route.continue();
    });

    assert.equal(await page.locator(".ruo-safety-banner").count(), 0);
    await signInWithGoogle(page, server.baseUrl, "doctor");
    await page.evaluate((id) => { window.__e2eStudyId = id; }, caseId);
    await page.evaluate(async () => {
      window.__e2eState = (await import("/static/app/state.js")).state;
    });
    await page.evaluate((id) => { location.hash = `#viewer/${id}`; }, caseId);
    const canvas = page.locator("#viewport");
    try {
      await canvas.waitFor({ state: "visible", timeout: 10000 });
    } catch (error) {
      console.error(JSON.stringify({
        location: await page.evaluate(() => location.href),
        pageText: (await page.locator("#page").innerText()).slice(0, 1800),
        apiTrace,
        errors,
      }, null, 2));
      throw error;
    }
    try {
      await page.waitForFunction(() => {
        const canvas = document.querySelector('#viewport');
        const selector = document.querySelector('#viewerImageSelect');
        const rect = canvas?.getBoundingClientRect();
        const dpr = window.devicePixelRatio || 1;
        return window.__e2eState?.case?.study_id === window.__e2eStudyId &&
          window.__e2eState.case.images.find((anh) => anh.laterality === "L")?.seen === true &&
          selector?.disabled === false && selector.value === 'synthetic-image-L' &&
          canvas?.width === Math.round(rect.width * dpr) &&
          canvas?.height === Math.round(rect.height * dpr);
      });
    } catch (error) {
      console.error(JSON.stringify({
        initialViewerState: await page.evaluate(() => ({
          route: window.__e2eState?.route,
          side: window.__e2eState?.side,
          images: window.__e2eState?.case?.images?.map((anh) => ({
            image_id: anh.image_id,
            seen: anh.seen,
            sourceIsModel: anh.sourceIsModel,
            sourcePrefix: anh.source?.slice(0, 32),
          })),
          selectedImage: document.querySelector("#viewerImageSelect")?.value,
          summary: document.querySelector("#viewerImageSummary")?.textContent,
          toast: document.querySelector(".toast")?.textContent,
        })),
        apiTrace: apiTrace.slice(-12),
        errors,
        timeout: error.message,
      }, null, 2));
      throw error;
    }
    if (process.argv.includes("--pcom-section-only")) {
      const status = page.locator("#pcomSectionStatus");
      const eligibility = page.locator("#pcomSectionEligible");
      const setMarks = (count, saved, { calibrated = saved, outsideRange = 0 } = {}) => page.evaluate(({ count, saved, calibrated, outsideRange }) => {
        const image = window.__e2eState.case.images.find(({ laterality }) => laterality === "L");
        const marks = Array.from({ length: count + outsideRange }, (_, i) => ({
          points: [[20, 20 + i], [i < count ? 40 : 75, 20 + i]],
        }));
        image.manualFollicles = marks;
        image.confirmFollicles = saved;
        image.measurements = calibrated ? { calibrated: true, calibration_source: "MANUAL_CALIPER", pixel_spacing_mm: 0.2 } : null;
        image.review = saved ? { review_status: "COMPLETED", follicle_review: {
          confirmed: true, marks, calibration_source: "MANUAL_CALIPER", pixel_spacing_mm: 0.2,
        } } : null;
        document.querySelector("#page").dispatchEvent(new CustomEvent("ova:review-lock-changed"));
      }, { count, saved, calibrated, outsideRange });
      await setMarks(13, false);
      assert.match(await status.textContent({ timeout: 3000 }), /hiệu chuẩn mm/);
      assert.equal(await eligibility.isVisible(), false);
      await setMarks(13, false, { calibrated: true });
      assert.match(await status.textContent(), /cần lưu số đếm.*đã xác nhận/);
      assert.equal(await eligibility.isVisible(), false);
      await setMarks(9, true);
      assert.match(await status.textContent(), /xác nhận điều kiện/);
      await eligibility.check();
      assert.match(await status.textContent(), /Dưới ngưỡng.*9 nang/);
      await setMarks(10, true, { outsideRange: 3 });
      assert.match(await status.textContent(), /Đạt ngưỡng.*10 nang/);
      await setMarks(13, false);
      assert.equal(await eligibility.isChecked(), false);
      assert.match(await status.textContent(), /hiệu chuẩn mm/);
      assert.deepEqual(errors, [], errors.join("\n"));
      console.log("PASS: PCOM section threshold requires calibrated and confirmed marks plus clinician eligibility");
      return;
    }
    if (process.argv.includes("--calibration-only")) {
      await advanceRevisionViaLease(page, banSuaDoiBanXemXetMayChu);
      assert.deepEqual(errors, [], errors.join("\n"));
      console.log("PASS: workstation calibration button, cancellation, source pixels and revision acknowledgement");
      return;
    }
    assert.ok(apiTrace.includes("GET /api/images/synthetic-image-L/source.png"),
      "Viewer must load the decoded source image, not the grayscale model-preprocessed payload");
    assert.equal(await page.evaluate(() => window.__e2eState.case.images[0].sourceIsModel), true,
      "Full-resolution decoded sources must be discarded after drawing instead of cached for the whole case");
    const dopplerCanvasProbe = await page.evaluate(() => {
      const canvas = document.querySelector("#viewport");
      const rect = canvas.getBoundingClientRect();
      const scale = Math.min(rect.width / 512, rect.height / 512) * 0.94;
      const modelX = 80;
      const modelY = 176;
      const dpr = window.devicePixelRatio || 1;
      const x = Math.round(((rect.width - 512 * scale) / 2 + modelX * scale) * dpr);
      const y = Math.round(((rect.height - 512 * scale) / 2 + modelY * scale) * dpr);
      return {
        pixel: Array.from(canvas.getContext("2d").getImageData(x, y, 1, 1).data),
        rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
        bitmap: { width: canvas.width, height: canvas.height },
        sample: { x, y, modelX, modelY, scale, dpr },
        side: window.__e2eState.side,
        label: document.querySelector('#sideLabel')?.textContent,
      };
    });
    assert.ok(dopplerCanvasProbe.pixel[0] > dopplerCanvasProbe.pixel[2] + 100,
      `Raw color source must preserve the synthetic Doppler color on Canvas: ${JSON.stringify(dopplerCanvasProbe)}`);
    assert.equal(await page.locator("[data-macro]").count(), 0,
      "Unvalidated one-click templates must not overwrite clinical assessment or follow-up");
    // The calibration badge only names a trusted mm scale; an uncalibrated image shows no badge text.
    await page.locator("#calibrationBadge").waitFor({ state: "attached" });
    assert.equal((await page.locator("#calibrationBadge").textContent()).trim(), "", "uncalibrated image shows no mm badge");
    const initialReviewState = await page.evaluate(() => {
      const { state } = { state: window.__e2eState };
      return {
        sides: state.case.images.map((anh) => ({ laterality: anh.laterality, seen: anh.seen ?? null })),
        saveDisabled: document.querySelector('[data-action="save-review"]').disabled,
      };
    });
    assert.equal(await page.locator('[data-action="save-review"]').isDisabled(), true,
      "Review remains disabled until both sides are visibly reviewed");
    assert.equal(await page.locator('[data-action="sign"]').count(), 0,
      "Preliminary sign-off is absent before review");

    const rightSideMeasurement = page.waitForResponse((phanHoi) =>
      new URL(phanHoi.url()).pathname === "/api/images/synthetic-image-R/measurements" &&
      phanHoi.request().method() === "POST",
    );
    await page.locator('[data-action="side-R"]').click();
    await page.waitForFunction(() =>
      window.__e2eState?.side === "R" && window.__e2eState.case.images.every((anh) => anh.seen === true),
    );
    await rightSideMeasurement;
    // The save state updates after the measurement response; poll instead of sampling once.
    await page.waitForFunction(() => !document.querySelector('[data-action="save-review"]').disabled);
    assert.equal(await page.locator('[data-action="save-review"]').isEnabled(), true);
    assert.equal(await page.locator('[data-action="sign"]').count(), 0,
      "Preliminary sign-off is absent after both sides are reviewed");
    assert.equal(calls.mockedWrites.some((entry) => entry.includes("/sign-off")), false,
      "RUO mode must not submit a preliminary sign-off");

    await test_orads_quick_pick_is_empty_by_default_and_updates_existing_draft(page, calls);
    await test_overlay_visibility_button_and_o_shortcut_preserve_mask_and_dirty_state(page, calls);
    await test_notes_paragraph_auto_drafts_and_never_overwrites_physician_text(page, calls);
    await test_descriptor_orads_autofills_and_physician_override_wins(page, calls);
    await test_neutral_note_phrases_are_local_and_restore_caret(page, calls);
    console.log("PASS: bilateral review gate and retired preliminary sign-off");

    await page.locator('[data-action="side-L"]').click();
    await page.locator("#clinicalPanel").waitFor({ state: "visible" });
    await test_research_candidate_preview_apply_undo(page, calls, apiTrace);
    assert.equal(await page.locator("#doctorConclusion").count(), 0);
    assert.equal(await page.locator("#adnexPanel, #cdssPanel, #pcomAssessmentPanel").count(), 0,
      "Manual ADNEX/CDSS/PCOM forms are removed from the clinical panel");
    console.log("PASS: collapsed assessment group is removed; no manual ADNEX/CDSS/PCOM forms");

    await page.locator("#clinicalPanel").waitFor({ state: "visible" });
    assert.equal(await page.locator("#clinicalPanel").isVisible(), true);
    assert.equal(await page.locator(".viewer-more-actions").evaluate((element) => element.open), false,
      "Outside interaction dismisses the open action menu");
    await page.locator('[data-action="side-R"]').click();
    await page.waitForFunction(() => window.__e2eState.side === "R");
    await page.locator("#notes").fill("Synthetic right-side note");
    await page.locator('[data-action="side-L"]').click();
    await page.waitForFunction(() => window.__e2eState.side === "L");
    await page.locator("#notes").fill("Synthetic E2E note only");
    await page.locator("#iotaMorphology").selectOption("Nang nhiều thùy");
    await page.locator("#oradsScore").selectOption("O-RADS 3");
    // Echo chips are structured findings (saved description field), never pasted into the physician's notes.
    await page.locator('[data-chip="Bóng cản âm"]').click();
    assert.equal(await page.locator('[data-chip="Bóng cản âm"]').getAttribute("aria-pressed"), "true");
    assert.equal(await page.locator("#morphology").inputValue(), "Bóng cản âm");
    assert.equal(await page.locator("#notes").inputValue(), "Synthetic E2E note only");
    assert.equal(await page.locator("#oradsScore").inputValue(), "O-RADS 3");
    const draftBeforeReselect = await page.evaluate(() => [
      document.querySelector("#notes").value,
      document.querySelector("#iotaMorphology").value,
      document.querySelector("#oradsScore").value,
      document.querySelector("#morphology").value,
    ]);
    await page.locator('[data-action="side-L"]').click();
    assert.deepEqual(await page.evaluate(() => [
      document.querySelector("#notes").value,
      document.querySelector("#iotaMorphology").value,
      document.querySelector("#oradsScore").value,
      document.querySelector("#morphology").value,
    ]), draftBeforeReselect, "reselecting the active side preserves all visible clinical inputs");
    await page.locator('[data-action="side-R"]').click();
    await page.waitForFunction(() => window.__e2eState.side === "R");
    assert.equal(await page.locator("#notes").inputValue(), "Synthetic right-side note",
      "The right-side note remains intact after editing the left-side note");
    await page.locator('[data-action="side-L"]').click();
    await page.waitForFunction(() => window.__e2eState.side === "L");
    assert.equal(await page.locator("#notes").inputValue(), "Synthetic E2E note only");
    console.log("PASS: clinician-entered descriptors and side-specific notes");

    await page.locator(".view-more summary").click();
    await page.locator('[data-action="contour"]').click();
    await page.locator('[data-action="layer-1"]').click();
    await waitForPaint(page);
    const centerPixel = () => page.evaluate(() => {
      const element = document.querySelector("#viewport");
      const context = element.getContext("2d");
      return Array.from(context.getImageData(Math.floor(element.width / 2), Math.floor(element.height / 2), 1, 1).data);
    });
    const maskPixel = await centerPixel();
    assert.ok(maskPixel[1] > 100 && maskPixel[2] > 100,
      "Mask layer displays the synthetic lesion overlay at the active opacity");
    await page.locator("#viewport").focus();
    await page.keyboard.down("Space");
    await waitForPaint(page);
    const rawPixel = await centerPixel();
    await page.keyboard.up("Space");
    assert.notDeepEqual(rawPixel.slice(0, 3), maskPixel.slice(0, 3), "Space is a momentary raw-image peek, not approval");
    assert.ok(rawPixel.slice(0, 3).every((channel) => channel < 60),
      "the known synthetic lesion center remains aligned under the 640×480 source's 512×512 letterbox");
    assert.equal(calls.mockedWrites.some((entry) => entry.includes("/reviews/")), false);
    assert.equal(calls.mockedWrites.some((entry) => entry.includes("/sign-off")), false);
    await page.locator('[data-action="layer-2"]').click();
    await waitForPaint(page);
    await page.evaluate(() => {
      const slider = document.querySelector("#opacity");
      slider.value = "0";
      slider.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await waitForPaint(page);
    const noOverlayPixel = await centerPixel();
    await page.evaluate(() => {
      const slider = document.querySelector("#opacity");
      slider.value = "50";
      slider.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await waitForPaint(page);
    const overlayPixel = await centerPixel();
    assert.notDeepEqual(overlayPixel.slice(0, 3), noOverlayPixel.slice(0, 3));
    assert.equal(await page.locator("#uncertaintyToggle").count(), 0,
      "Uncertainty toggle is absent from the viewer");
    console.log("PASS: raw/mask/overlay layers, Space peek, and opacity");

    const rangeValue = (selector) => page.locator(selector).evaluate((element) => element.value);
    await page.locator("#viewport").focus();
    await page.keyboard.press("b");
    assert.equal(await page.locator('[data-tool="brush"]').getAttribute("aria-pressed"), "true");
    await page.keyboard.press("]");
    assert.equal(await rangeValue("#brushSize"), "18");
    await page.keyboard.press("[");
    assert.equal(await rangeValue("#brushSize"), "16");
    await page.keyboard.press("e");
    assert.equal(await page.locator('[data-tool="erase"]').getAttribute("aria-pressed"), "true");

    const maskCount = () => page.evaluate(async () => {
      const { state } = await import("/static/app/state.js");
      return state.case.images.find((anh) => anh.laterality === state.side).mask.reduce((sum, value) => sum + value, 0);
    });
    const setMaskFixture = (pattern) => page.evaluate((name) => {
      const anh = window.__e2eState.case.images.find((item) => item.laterality === window.__e2eState.side);
      anh.mask.fill(0);
      if (name === "single") anh.mask[200 * 512 + 200] = 1;
      if (name === "ring") {
        for (let y = 100; y < 112; y++)
          for (let x = 100; x < 112; x++)
            if (x < 103 || x >= 109 || y < 103 || y >= 109) anh.mask[y * 512 + x] = 1;
      }
    }, pattern);

    const touchCdp = await context.newCDPSession(page);
    const touchScreenPoint = (target) => page.locator("#viewport").evaluate((canvas, modelPoint) => {
      const transform = canvas.getContext("2d").getTransform();
      const dpr = devicePixelRatio || 1;
      const rect = canvas.getBoundingClientRect();
      return {
        x: rect.left + transform.e / dpr + modelPoint.x * transform.a / dpr,
        y: rect.top + transform.f / dpr + modelPoint.y * transform.d / dpr,
      };
    }, target);
    const waitForCanvasFit = () => page.waitForFunction(() => {
      const canvas = document.querySelector("#viewport");
      const transform = canvas.getContext("2d").getTransform();
      const dpr = devicePixelRatio || 1;
      const rect = canvas.getBoundingClientRect();
      const scale = Math.min(rect.width / 512, rect.height / 512) * 0.94;
      const x = (rect.width - 512 * scale) / 2;
      const y = (rect.height - 512 * scale) / 2;
      return Math.abs(transform.a / dpr - scale) < 0.01 &&
        Math.abs(transform.d / dpr - scale) < 0.01 &&
        Math.abs(transform.e / dpr - x) < 1 &&
        Math.abs(transform.f / dpr - y) < 1;
    }, null, { timeout: 5000 });
    const dispatchTouch = (type, points) => touchCdp.send("Input.dispatchTouchEvent", {
      type,
      touchPoints: points.map(({ id, point }) => ({
        id,
        x: point.x,
        y: point.y,
        radiusX: 1,
        radiusY: 1,
        force: 1,
      })),
    });

    await page.locator("#viewport").evaluate((canvas) => {
      window.__touchPointerTrace = [];
      for (const type of ["pointerdown", "pointermove", "pointerup", "pointercancel", "lostpointercapture"])
        canvas.addEventListener(type, (event) => window.__touchPointerTrace.push({
          type,
          id: event.pointerId,
          pointerType: event.pointerType,
          isPrimary: event.isPrimary,
          x: event.clientX,
          y: event.clientY,
        }));
    });
    await setMaskFixture("empty");
    await page.locator('[data-tool="brush"]').click();
    await page.locator('[data-tool="fit"]').click();
    await waitForCanvasFit();
    const primaryTouchStart = await touchScreenPoint({ x: 120, y: 120 });
    const primaryTouchIndex = 120 * 512 + 180;
    await dispatchTouch("touchStart", [{ id: 1, point: primaryTouchStart }]);
    assert.equal(await page.locator("body").evaluate((body) => body.classList.contains("drawing")), true,
      "primary touch starts a brush gesture");
    const pane = page.locator("#pane");
    const paneLayout = await pane.evaluate((element) => ({ flex: element.style.flex, width: element.getBoundingClientRect().width }));
    const matrixBeforeResize = await page.locator("#viewport").evaluate((canvas) => {
      const transform = canvas.getContext("2d").getTransform();
      return transform.e / (devicePixelRatio || 1);
    });
    await pane.evaluate((element) => { element.style.flex = "0 0 60vw"; });
    await page.waitForFunction((chieuRong) => Math.abs(document.querySelector("#pane").getBoundingClientRect().width - chieuRong) > 80,
      paneLayout.width, { timeout: 5000 });
    await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    const matrixDuringResize = await page.locator("#viewport").evaluate((canvas) => {
      const transform = canvas.getContext("2d").getTransform();
      return transform.e / (devicePixelRatio || 1);
    });
    assert.ok(Math.abs(matrixDuringResize - matrixBeforeResize) < 1,
      "pane resize defers auto-fit while a pointer owns the brush gesture");
    const secondaryTouchStart = await touchScreenPoint({ x: 360, y: 360 });
    const primaryTouchEnd = await touchScreenPoint({ x: 180, y: 120 });
    await dispatchTouch("touchStart", [
      { id: 1, point: primaryTouchStart },
      { id: 2, point: secondaryTouchStart },
    ]);
    assert.equal(await page.locator("body").evaluate((body) => body.classList.contains("drawing")), true,
      "secondary touch does not replace the primary brush gesture");
    await dispatchTouch("touchEnd", [{ id: 2, point: secondaryTouchStart }]);
    assert.equal(await page.locator("body").evaluate((body) => body.classList.contains("drawing")), true,
      "secondary pointerup does not end the primary brush gesture");
    await dispatchTouch("touchMove", [{ id: 1, point: primaryTouchEnd }]);
    assert.equal(await page.evaluate((index) => window.__e2eState.case.images
      .find((anh) => anh.laterality === window.__e2eState.side).mask[index], primaryTouchIndex), 1,
    "primary touch keeps painting after secondary pointerup");
    await dispatchTouch("touchEnd", [{ id: 1, point: primaryTouchEnd }]);
    await pane.evaluate((element, flex) => { element.style.flex = flex; }, paneLayout.flex);
    await waitForCanvasFit();
    await waitForPaint(page);
    const touchPointerTrace = await page.evaluate(() => window.__touchPointerTrace);
    const maskAfterSecondaryTouch = await page.evaluate((index) => {
      const anh = window.__e2eState.case.images.find((item) => item.laterality === window.__e2eState.side);
      return anh.mask[index];
    }, primaryTouchIndex);
    const touchDowns = touchPointerTrace.filter((event) => event.type === "pointerdown");
    const secondaryPointerUp = touchPointerTrace.findIndex((event) =>
      event.type === "pointerup" && event.id === touchDowns[1]?.id);
    const primaryMoveAfterSecondaryUp = touchPointerTrace.findIndex((event, index) =>
      index > secondaryPointerUp && event.type === "pointermove" && event.id === touchDowns[0]?.id);
    assert.equal(touchDowns.length, 2, "the touch input produces two distinct browser pointerdown events");
    assert.equal(touchDowns[0].isPrimary, true);
    assert.equal(touchDowns[1].isPrimary, false);
    assert.ok(secondaryPointerUp >= 0 && primaryMoveAfterSecondaryUp > secondaryPointerUp,
      `the secondary pointer ends before the primary continues: ${JSON.stringify(touchPointerTrace)}`);
    assert.equal(maskAfterSecondaryTouch, 1,
      `ending a secondary touch cannot cancel the primary brush stroke: ${JSON.stringify(touchPointerTrace)}`);
    console.log("PASS: touch brush drag keeps the owning pointer through secondary touch end");

    await setMaskFixture("empty");
    await page.locator('[data-tool="fit"]').click();
    await waitForCanvasFit();
    const cancelPoint = await touchScreenPoint({ x: 240, y: 240 });
    await dispatchTouch("touchStart", [{ id: 3, point: cancelPoint }]);
    await dispatchTouch("touchCancel", []);
    await waitForPaint(page);
    const cancelledPointerTrace = await page.evaluate(() => window.__touchPointerTrace);
    const cancelledDown = [...cancelledPointerTrace].reverse().find((event) => event.type === "pointerdown");
    assert.ok(cancelledDown && cancelledPointerTrace.some((event) =>
      event.type === "pointercancel" && event.id === cancelledDown.id),
    `touch cancellation reaches the owning pointer: ${JSON.stringify(cancelledPointerTrace)}`);
    assert.equal(await page.locator("body").evaluate((body) => body.classList.contains("drawing")), false,
      "pointer cancellation ends the active drawing gesture");
    assert.equal(await page.evaluate((index) => window.__e2eState.case.images
      .find((anh) => anh.laterality === window.__e2eState.side).mask[index], 240 * 512 + 240), 1,
    "the partial stroke before pointer cancellation remains in the draft");
    console.log("PASS: pointercancel ends the partial touch stroke and clears drawing state");

    await setMaskFixture("empty");
    await page.locator('[data-tool="fit"]').click();
    await waitForCanvasFit();
    const penStart = await touchScreenPoint({ x: 280, y: 280 });
    const penEnd = await touchScreenPoint({ x: 340, y: 280 });
    const dispatchPen = (type, point, buttons) => touchCdp.send("Input.dispatchMouseEvent", {
      type,
      x: point.x,
      y: point.y,
      button: type === "mouseMoved" ? "none" : "left",
      buttons,
      pointerType: "pen",
      force: buttons ? 0.7 : 0,
    });
    await dispatchPen("mouseMoved", penStart, 0);
    await dispatchPen("mousePressed", penStart, 1);
    await dispatchPen("mouseMoved", penEnd, 1);
    await dispatchPen("mouseReleased", penEnd, 0);
    await waitForPaint(page);
    const penTrace = await page.evaluate(() => window.__touchPointerTrace.filter((event) => event.pointerType === "pen"));
    assert.ok(penTrace.some((event) => event.type === "pointerdown") &&
      penTrace.some((event) => event.type === "pointermove") &&
      penTrace.some((event) => event.type === "pointerup"),
    `stylus input produces a complete pen pointer stroke: ${JSON.stringify(penTrace)}`);
    assert.equal(await page.evaluate((index) => window.__e2eState.case.images
      .find((anh) => anh.laterality === window.__e2eState.side).mask[index], 280 * 512 + 340), 1,
    "stylus drag paints the expected model coordinate");
    console.log("PASS: pen pointer drag paints the expected source-mask coordinate");

    const initialMaskCount = await maskCount();
    const box = await page.locator("#viewport").boundingBox();
    const point = { x: box.x + box.width * 0.72, y: box.y + box.height * 0.72 };
    await page.locator('[data-tool="brush"]').click();
    await page.mouse.click(point.x, point.y);
    const paintedMaskCount = await maskCount();
    assert.ok(paintedMaskCount > initialMaskCount, "Brush changes the active side mask");
    await page.keyboard.press("Control+z");
    assert.equal(await maskCount(), initialMaskCount, "Undo restores the prior mask");
    await page.keyboard.press("Control+Shift+z");
    assert.equal(await maskCount(), paintedMaskCount, "Redo restores the edited mask");
    await page.locator('[data-tool="erase"]').click();
    await page.mouse.click(point.x, point.y);
    assert.ok(await maskCount() < paintedMaskCount, "Eraser removes mask pixels");

    const transformedTarget = { x: 100, y: 100 };
    await page.locator('[data-tool="fit"]').click();
    await waitForPaint(page);
    const fitScale = await page.locator("#viewport").evaluate((element) => {
      const transform = element.getContext("2d").getTransform();
      return transform.a / (devicePixelRatio || 1);
    });
    const canvasBox = await page.locator("#viewport").boundingBox();
    const zoomAt = { x: canvasBox.x + canvasBox.width * 0.4, y: canvasBox.y + canvasBox.height * 0.4 };
    await page.mouse.move(zoomAt.x, zoomAt.y);
    await page.mouse.wheel(0, -360);
    await waitForPaint(page);
    const zoomScale = await page.locator("#viewport").evaluate((element) => {
      const transform = element.getContext("2d").getTransform();
      return transform.a / (devicePixelRatio || 1);
    });
    assert.ok(zoomScale > fitScale, "wheel zoom increases the view transform before drawing");
    await page.locator('[data-tool="pan"]').click();
    const panStart = { x: canvasBox.x + canvasBox.width * 0.55, y: canvasBox.y + canvasBox.height * 0.55 };
    await page.mouse.move(panStart.x, panStart.y);
    await page.mouse.down();
    await page.mouse.move(panStart.x + 31, panStart.y + 23, { steps: 3 });
    await page.mouse.up();
    await waitForPaint(page);
    await page.locator('[data-tool="brush"]').click();
    const transformedScreenPoint = await page.locator("#viewport").evaluate((element, target) => {
      const transform = element.getContext("2d").getTransform();
      const dpr = devicePixelRatio || 1;
      const scale = transform.a / dpr;
      const rect = element.getBoundingClientRect();
      return { x: rect.left + transform.e / dpr + target.x * scale,
        y: rect.top + transform.f / dpr + target.y * scale, scale };
    }, transformedTarget);
    const transformedTargetIndex = transformedTarget.y * 512 + transformedTarget.x;
    assert.equal(await page.evaluate((index) => window.__e2eState.case.images
      .find((anh) => anh.laterality === window.__e2eState.side).mask[index], transformedTargetIndex), 0,
    "the chosen transformed test coordinate starts outside the lesion mask");
    const transformedBaseline = await maskCount();
    await page.mouse.click(transformedScreenPoint.x, transformedScreenPoint.y);
    assert.equal(await page.evaluate((index) => window.__e2eState.case.images
      .find((anh) => anh.laterality === window.__e2eState.side).mask[index], transformedTargetIndex), 1,
    `brush edits the model pixel beneath the cursor after zoom/pan; viewScale=${transformedScreenPoint.scale}`);
    await page.locator('[data-tool="erase"]').click();
    await waitForPaint(page);
    await page.mouse.click(transformedScreenPoint.x, transformedScreenPoint.y);
    await waitForPaint(page);
    assert.equal(await page.evaluate((index) => window.__e2eState.case.images
      .find((anh) => anh.laterality === window.__e2eState.side).mask[index], transformedTargetIndex), 0,
    "eraser removes pixels at the same source coordinate after zoom/pan");
    assert.equal(await maskCount(), transformedBaseline,
      "zoom/pan drawing and erasing do not leave stray mask pixels");

    const sourceImageDimensions = await page.evaluate(() => {
      const anh = window.__e2eState.case.images.find((item) => item.laterality === window.__e2eState.side);
      return [anh.width, anh.height];
    });
    assert.deepEqual(sourceImageDimensions, [640, 480], "the caliper fixture must retain its decoded non-square dimensions");
    const expectedSourcePoints = [[120, 160], [420, 160]];
    const letterbox = { left: 0, top: 64, width: 512, height: 384 };
    const expectedModelPoints = expectedSourcePoints.map(([x, y]) => [
      letterbox.left + x * letterbox.width / sourceImageDimensions[0],
      letterbox.top + y * letterbox.height / sourceImageDimensions[1],
    ]);
    const transformedSourcePoint = (modelPoint) => page.locator("#viewport").evaluate((element, target) => {
      const transform = element.getContext("2d").getTransform();
      const dpr = devicePixelRatio || 1;
      const rect = element.getBoundingClientRect();
      return {
        x: rect.left + transform.e / dpr + target[0] * transform.a / dpr,
        y: rect.top + transform.f / dpr + target[1] * transform.d / dpr,
      };
    }, modelPoint);
    const sourceCaliperScreenPoints = await Promise.all(expectedModelPoints.map(transformedSourcePoint));
    const sourceCaliperCanvas = await page.locator("#viewport").boundingBox();
    for (const point of sourceCaliperScreenPoints) {
      assert.ok(point.x > sourceCaliperCanvas.x && point.x < sourceCaliperCanvas.x + sourceCaliperCanvas.width &&
        point.y > sourceCaliperCanvas.y && point.y < sourceCaliperCanvas.y + sourceCaliperCanvas.height,
      `the non-square caliper point must remain visible after zoom/pan: ${JSON.stringify(point)}`);
    }
    await page.locator('[data-tool="caliper-d1"]').click();
    await page.mouse.click(sourceCaliperScreenPoints[0].x, sourceCaliperScreenPoints[0].y);
    await page.mouse.click(sourceCaliperScreenPoints[1].x, sourceCaliperScreenPoints[1].y);
    const persistedSourceCaliper = await page.evaluate(() => {
      const anh = window.__e2eState.case.images.find((item) => item.laterality === window.__e2eState.side);
      return anh.manualCalipers?.find((caliper) => caliper.label === "D1") || null;
    });
    assert.ok(persistedSourceCaliper, "the D1 caliper must be retained in the active image draft");
    assert.deepEqual(persistedSourceCaliper.points.map((point) => point.map(Math.round)), expectedSourcePoints,
      "caliper clicks on a 640×480 image must persist decoded-source coordinates after zoom/pan and letterboxing");
    assert.ok(Math.abs(Math.hypot(
      persistedSourceCaliper.points[1][0] - persistedSourceCaliper.points[0][0],
      persistedSourceCaliper.points[1][1] - persistedSourceCaliper.points[0][1],
    ) - 300) < 1, "the non-square source-coordinate caliper length must remain 300 px");
    console.log("PASS: 640×480 source caliper preserves source coordinates and length through letterbox, zoom and pan");

    await page.locator('[data-tool="pan"]').click();
    assert.equal(await page.locator("#viewport").evaluate((element) => getComputedStyle(element).cursor), "grab");
    await page.locator('[data-tool="fit"]').click();

    await page.locator(".tool-more > summary").click();
    await setMaskFixture("single");
    await page.locator('[data-tool="small"]').click();
    assert.equal(await maskCount(), 0, "Small-component cleanup removes an isolated pixel");
    await page.locator(".tool-more > summary").click();
    await setMaskFixture("ring");
    await page.locator('[data-tool="fill"]').click();
    assert.equal(await page.evaluate(() => window.__e2eState.case.images.find((anh) => anh.laterality === "L").mask[105 * 512 + 105]), 1,
      "Fill closes an enclosed hole without changing the source image");
    await setMaskFixture("single");
    await page.locator(".tool-more > summary").click();
    await page.locator('[data-tool="smooth"]').click();
    assert.equal(await maskCount(), 0, "Smoothing removes an isolated one-pixel spike");

    await setMaskFixture("empty");
    await page.locator(".tool-more > summary").click();
    await page.locator('[data-tool="polygon"]').click();
    const polygonBox = await page.locator("#viewport").boundingBox();
    const polygonPoint = (x, y) => ({ x: polygonBox.x + polygonBox.width * x, y: polygonBox.y + polygonBox.height * y });
    for (const [x, y] of [[0.34, 0.38], [0.48, 0.38], [0.48, 0.54]]) {
      const p = polygonPoint(x, y);
      await page.mouse.click(p.x, p.y);
    }
    await page.keyboard.press("g");
    const polygonMaskCount = await maskCount();
    assert.ok(polygonMaskCount > 0, "G completes and fills the clinician-drawn polygon");
    await page.keyboard.press("Control+z");
    assert.equal(await maskCount(), 0, "Undo restores the mask before polygon fill");
    await page.keyboard.press("Control+y");
    assert.equal(await maskCount(), polygonMaskCount, "Redo restores the clinician-drawn polygon fill");
    await page.keyboard.press("Control+z");
    for (const [x, y] of [[0.34, 0.38], [0.48, 0.38], [0.48, 0.54]]) {
      const p = polygonPoint(x, y);
      await page.mouse.click(p.x, p.y);
    }
    const closePoint = polygonPoint(0.34, 0.38);
    await page.mouse.dblclick(closePoint.x, closePoint.y);
    assert.ok(await maskCount() > 0, "Double-click polygon completion remains available");
    await page.locator(".tool-more > summary").click();
    await page.locator('[data-tool="clear"]').click();
    await page.locator('#modal button[value="confirm"]').click();
    await page.waitForFunction(() => window.__e2eState.case.images.find(
      item => item.laterality === window.__e2eState.side,
    )?.mask?.every(value => value === 0));
    assert.equal(await maskCount(), 0, "Clear requires explicit confirmation");
    await page.locator(".tool-more > summary").click();
    await page.locator('[data-tool="reset"]').click();
    await page.locator('#modal button[value="confirm"]').click();
    await page.waitForFunction(() => window.__e2eState.case.images.find(
      item => item.laterality === window.__e2eState.side,
    )?.mask?.reduce((sum, value) => sum + value, 0) === 4096);
    assert.equal(await maskCount(), 4096, "Reset restores the original AI mask");
    await page.locator('.viewer-mask-actions > summary').click();
    await page.locator('[data-action="no-lesion"]').click();
    await page.locator('#modal button[value="confirm"]').click();
    await page.waitForFunction(() => window.__e2eState.case.images.find(
      item => item.laterality === window.__e2eState.side,
    )?.mask?.every(value => value === 0));
    assert.equal(await maskCount(), 0, "No-lesion action only clears the current mask");
    await page.locator('[data-action="manual"]').click();
    await page.locator('#modal button.btn[value="cancel"]').click();
    console.log("PASS: Brush/Eraser, polygon, fill, small, smooth, clear/reset, B/E/[ / ], Undo/Redo, Pan/Fit");

    await page.locator(".tool-more > summary").click();
    await page.locator('[data-tool="fullscreen"]').click();
    await page.waitForFunction(() => document.fullscreenElement !== null);
    await page.locator(".tool-more > summary").click();
    await page.locator('[data-tool="fullscreen"]').click();
    await page.waitForFunction(() => document.fullscreenElement === null);

    await page.locator("#viewerAdjustments > summary").click();
    await page.evaluate(() => {
      const slider = document.querySelector("#displayPreset");
      slider.value = "contrast";
      slider.dispatchEvent(new Event("change", { bubbles: true }));
    });
    assert.equal(await rangeValue("#brightness"), "100");
    assert.equal(await rangeValue("#contrast"), "140");
    await page.locator('[data-action="image-reset"]').click();
    assert.equal(await rangeValue("#contrast"), "100");
    console.log("PASS: image adjustments and reset");

    await page.locator(".tool-more > summary").click();
    await page.locator('[data-tool="reset"]').click();
    await page.locator('#modal button[value="confirm"]').click();
    await page.locator(".tool-more > summary").click();
    assert.equal(await maskCount(), 4096, "The reset tool restores the synthetic mask.");

    await test_online_retry_updates_live_viewer_lease(page);

    await page.locator("#viewerAdjustments > summary").click();
    await page.locator(".view-more summary").click();
    await page.evaluate(() => {
      const createImageBitmap = window.createImageBitmap.bind(window);
      window.__comparisonBitmapCreateCount = 0;
      window.__restoreComparisonBitmapProbe = () => { window.createImageBitmap = createImageBitmap; };
      window.createImageBitmap = async (...args) => {
        window.__comparisonBitmapCreateCount += 1;
        return createImageBitmap(...args);
      };
    });
    await page.locator('[data-action="bilateral"]').click();
    await page.waitForTimeout(750);
    const comparisonEarlyState = await page.evaluate(() => ({
      hidden: document.querySelector('#secondPane')?.hidden,
      bitmapCreates: window.__comparisonBitmapCreateCount,
      toast: document.querySelector('#toasts')?.innerText,
      menuOpen: document.querySelector('.view-more')?.open,
    }));
    if (comparisonEarlyState.hidden)
      console.log(`DIAGNOSTIC bilateral comparison pending after click: ${JSON.stringify(comparisonEarlyState)}`);
    await page.locator("#secondPane").waitFor({ state: "visible" }).catch(async error => {
      const debug = await page.evaluate(async () => {
        const { state } = await import('/static/app/state.js');
        return {
          route: state.route,
          side: state.side,
          selectedImageId: document.querySelector('#viewerImageSelect')?.value,
          images: state.case?.images?.map(anh => ({ id: anh.image_id, side: anh.laterality,
            hasSource: Boolean(anh.source), width: anh.width, height: anh.height })),
          secondPaneHidden: document.querySelector('#secondPane')?.hidden,
          secondPaneLabel: document.querySelector('#secondPane .canvas-label')?.textContent,
          toast: document.querySelector('.toast')?.textContent,
          alerts: Array.from(document.querySelectorAll('[role="alert"], .toast, .banner'))
            .map(node => node.textContent.trim()).filter(Boolean),
          comparisonBitmapCreateCount: window.__comparisonBitmapCreateCount,
          comparisonMenuOpen: document.querySelector('.view-more')?.open,
        };
      });
      throw new Error(`Bilateral comparison did not render: ${JSON.stringify({ debug, errors, apiTrace: apiTrace.slice(-12), timeout: error.message })}`);
    });
    await page.evaluate(() => window.__restoreComparisonBitmapProbe());
    assert.equal(await page.locator("#secondPane .canvas-label").textContent(), "Bên còn lại · chỉ xem");
    await page.locator(".view-more summary").click();
    await page.locator('[data-action="compare"]').click();
    assert.equal(await page.locator("#secondPane .canvas-label").textContent(), "Ảnh gốc");
    await page.locator(".view-more summary").click();
    await page.locator('[data-action="compare"]').click();
    await page.waitForFunction(() => document.querySelector("#secondPane").hidden);
    await page.evaluate(() => {
      const createImageBitmap = window.createImageBitmap.bind(window);
      const drawImage = CanvasRenderingContext2D.prototype.drawImage;
      const close = ImageBitmap.prototype.close;
      const bitmaps = new WeakSet();
      window.__comparisonBitmapProbe = { bitmaps, createCount: 0, closeCount: 0, failNextDraw: true };
      window.createImageBitmap = async (...args) => {
        const bitmap = await createImageBitmap(...args);
        window.__comparisonBitmapProbe.createCount += 1;
        bitmaps.add(bitmap);
        return bitmap;
      };
      CanvasRenderingContext2D.prototype.drawImage = function (nguon, ...args) {
        if (bitmaps.has(nguon) && window.__comparisonBitmapProbe.failNextDraw) {
          window.__comparisonBitmapProbe.failNextDraw = false;
          throw new Error("Injected comparison draw failure.");
        }
        return drawImage.call(this, nguon, ...args);
      };
      ImageBitmap.prototype.close = function (...args) {
        if (bitmaps.has(this)) window.__comparisonBitmapProbe.closeCount += 1;
        return close.apply(this, args);
      };
      window.__restoreComparisonBitmapProbe = () => {
        window.createImageBitmap = createImageBitmap;
        CanvasRenderingContext2D.prototype.drawImage = drawImage;
        ImageBitmap.prototype.close = close;
      };
    });
    await page.locator(".view-more summary").click();
    await page.locator('[data-action="bilateral"]').click();
    await page.locator(".toast").filter({ hasText: "Injected comparison draw failure." }).waitFor();
    const failedComparisonState = await page.evaluate(() => ({
      created: window.__comparisonBitmapProbe.createCount,
      closed: window.__comparisonBitmapProbe.closeCount,
      secondPaneHidden: document.querySelector("#secondPane")?.hidden,
    }));
    assert.deepEqual(failedComparisonState, { created: 1, closed: 1, secondPaneHidden: true },
      "A failed comparison draw must close its bitmap and leave the comparison pane hidden");
    await page.evaluate(() => window.__restoreComparisonBitmapProbe());
    console.log("PASS: comparison bitmap is closed and the pane stays hidden after a draw failure");
    await page.locator(".view-more summary").click();
    await page.locator('[data-action="bilateral"]').click();
    await page.locator("#secondPane").waitFor({ state: "visible" });
    await page.locator(".view-more summary").click();
    await page.locator('[data-action="compare"]').click();
    await page.locator(".view-more summary").click();
    await page.locator('[data-action="compare"]').click();
    await page.waitForFunction(() => document.querySelector("#secondPane").hidden);
    assert.equal(await page.locator("#researchTab, #researchPanel, #clinicalTab").count(), 0);
    assert.equal(await page.locator("#clinicalPanel").isVisible(), true);
    console.log("PASS: same-screen bilateral reference and unified clinical panel without extension tab");

    if (process.env.E2E_SCREENSHOT_DIR) {
      fs.mkdirSync(process.env.E2E_SCREENSHOT_DIR, { recursive: true });
      await page.locator("#clinicalPanel").waitFor({ state: "visible" });
      if (await page.locator('#assessmentAdvanced').count())
        await page.locator('#assessmentAdvanced').evaluate(element => { element.open = false; });
      await page.locator('.viewer-panel').evaluate(element => { element.scrollTop = 0; });
      await page.locator('#toasts').evaluate(element => { element.replaceChildren(); });
    }
    for (const chieuRong of [1440, 1366, 1024, 768, 390]) {
      await page.setViewportSize({ width: chieuRong, height: 900 });
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true,
        `No horizontal overflow at ${chieuRong}px`);
      assert.equal(await page.locator("#viewport").isVisible(), true);
      if (chieuRong === 390) {
        assert.ok((await page.locator("#viewerImageSelect").boundingBox()).width >= 60,
          "The image selector must retain space for its selected image label");
        assert.equal(await page.locator("#viewerImageSelectCurrent").textContent(), "Ảnh 1");
        assert.equal(await page.locator("#viewerImageSelectCurrent").isVisible(), false,
          "The duplicate visual label must not cover the selected option");
        assert.equal(await page.locator("#viewerImageSelect").getAttribute("aria-label"), "Trái · Ảnh 1");
        assert.match(await page.locator("#viewerImageSelect").getAttribute("title"), /synthetic-image-L/,
          "The technical file name stays available as a tooltip");
        for (const action of ["panel-toggle", "quick-print"]) {
          const button = page.locator(`[data-action="${action}"]`);
          const rect = await button.boundingBox();
          assert.ok(rect && rect.x >= 0 && rect.x + rect.width <= chieuRong,
            `${action} must remain reachable within the mobile viewport`);
        }
        await page.locator('[data-action="panel-toggle"]').click();
        assert.equal(await page.locator(".viewer-panel").isVisible(), true);
        // By this point the exam was completed earlier in the run: a completed exam is read-only and
        // hides its save action; an editable exam keeps the single save action reachable.
        if (await page.locator(".viewer-readonly").count()) {
          assert.equal(await page.locator('[data-action="save-review"]').isVisible(), false,
            "A completed (read-only) exam offers no save action");
        } else {
          await page.locator('[data-action="save-review"]').scrollIntoViewIfNeeded();
          const panelSaveRect = await page.locator('[data-action="save-review"]').boundingBox();
          assert.ok(panelSaveRect && panelSaveRect.x >= 0 && panelSaveRect.x + panelSaveRect.width <= chieuRong,
            'The single save action is reachable inside the clinical panel');
        }
        if (process.env.E2E_SCREENSHOT_DIR)
          await page.locator('.viewer-panel').evaluate(element => { element.scrollTop = 0; });
        if (process.env.E2E_SCREENSHOT_DIR)
          await page.screenshot({ path: path.join(process.env.E2E_SCREENSHOT_DIR, 'clinical-panel-mobile-open.png') });
        await page.locator('[data-action="panel-toggle"]').click();
      }
      if (process.env.E2E_SCREENSHOT_DIR && [1440, 1366, 768, 390].includes(chieuRong))
        await page.screenshot({ path: path.join(process.env.E2E_SCREENSHOT_DIR, `workstation-${chieuRong}.png`) });
      if (chieuRong === 1440 && process.env.UI_AXE_PROBE === '1') {
        await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
        const result = await page.evaluate(() => window.axe.run(document, { runOnly: ['color-contrast'] }));
        fs.writeFileSync(path.join(process.env.E2E_SCREENSHOT_DIR, 'workstation-axe-color-contrast-2026-10-29.json'), JSON.stringify({ violations: result.violations, incomplete: result.incomplete, passes: result.passes.length }, null, 2));
        console.log(`Axe workstation color contrast: ${result.violations.length} violations, ${result.incomplete.length} incomplete`);
      }
    }
    await page.setViewportSize({ width: 1440, height: 960 });
    await test_orads_quick_pick_respects_readonly_and_does_not_write(page, calls);
    await page.locator("#viewport").focus();
    banChupBaoCaoSanSang = true;
    await page.keyboard.press("Control+p");
    await page.waitForFunction(() => location.hash.startsWith(`#report/${window.__e2eStudyId}`));
    // The report template is the Vinmec page (article#vinmecPage); the legacy .report article is gone.
    await page.locator("#reportData #vinmecPage").waitFor();
    banChupBaoCaoSanSang = false;
    singleSideUploadCase = true;
    await page.evaluate((id) => { location.hash = `#viewer/${id}`; }, caseId);
    const imagePicker = page.locator("#viewerImageSelect");
    await imagePicker.selectOption("synthetic-image-R");
    await page.waitForFunction(() => window.__e2eState.side === "R" &&
      !document.querySelector("#viewerImageSelect").disabled);
    await page.locator('[data-action="add-viewer-image"]').click({ timeout: 3000 });
    const imageDialog = page.locator("#modal");
    assert.match(await imageDialog.innerText(), /buồng trứng phải/i);
    await imageDialog.locator('input[type="file"]').setInputFiles(ensureSyntheticFixtures().right);
    const submitUpload = imageDialog.getByRole("button", { name: "Xác nhận bên phải và tải ảnh" });
    await submitUpload.click();
    await imageDialog.getByText("Phản hồi tải ảnh không hợp lệ.").waitFor();
    await submitUpload.click();
    await page.waitForFunction(() => {
      const picker = document.querySelector("#viewerImageSelect");
      return picker?.value === "synthetic-image-new" && !picker.disabled;
    });
    assert.equal(await imagePicker.locator("option").count(), 2);
    assert.equal(await page.locator('[data-action="add-viewer-image"]').isVisible(), false);
    await imagePicker.selectOption("synthetic-image-R");
    await page.waitForFunction(() => document.querySelector("#viewerImageSelect")?.value === "synthetic-image-R" &&
      !document.querySelector("#viewerImageSelect").disabled);
    console.log("PASS: select a new file for the current side and return to the previous image in the same viewer");

    assert.equal(observedInjectedDraftFailure, 1, "Only the one injected Ollama transport failure is expected");
    assert.deepEqual(errors, [], errors.join("\n"));
    assert.deepEqual(calls.blockedWrites, [], calls.blockedWrites.join("\n"));
    assert.equal(calls.measurements.length > 0, true, "Viewer measurement calls were exercised");
    console.log("PASS: responsive viewports, report shortcut and no browser/runtime errors");

    await page.evaluate((id) => { location.hash = `#report/${id}`; }, caseId);
    await page.locator("#accountMenu").click();
    await page.locator('[data-action="logout"]').click();
    await page.locator("#googleSignInMount").waitFor();
    assert.deepEqual(errors, [], errors.join("\n"));
    console.log(JSON.stringify({
      status: "PASS",
      flow: "synthetic-only modular workstation viewer E2E",
      checkedViewports: [1440, 1024, 768, 390],
      mockedClinicalWrites: calls.mockedWrites.length,
      blockedUnexpectedWrites: calls.blockedWrites.length,
      measurementCalls: calls.measurements.length,
      calibrationCalls: calls.calibrations.length,
      calibrationRevisions: calls.calibrationRevisions,
      pageErrors: errors.length,
      runtime: server.runtime,
    }));
  } finally {
    try {
      await browser?.close();
    } finally {
      await stopChild(server.child);
      goMoiTruongChay(server.runtime);
      assert.equal(fs.existsSync(server.runtime), false,
        "The synthetic workstation database, uploads, and reports must be removed after the test.");
    }
  }
}

main().catch((error) => {
  console.error(error.stack || error);
  process.exitCode = 1;
});
