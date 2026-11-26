import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { chromium } from "playwright-core";

const chromePath = process.env.CHROME_PATH || [
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  path.join(process.env.LOCALAPPDATA || "", "ms-playwright/chromium-1248/chrome-win64/chrome.exe"),
  path.join(process.env.LOCALAPPDATA || "", "ms-playwright/chromium-1243/chrome-win64/chrome.exe"),
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
].find(candidate => fs.existsSync(candidate));

async function openIntake(t, { warnRight, dicomSides = {} }) {
  const browser = await chromium.launch({ headless: true, executablePath: chromePath });
  t.after(() => browser.close());
  const page = await browser.newPage();
  const calls = { reservations: 0, pipeline: [] };
  page.setDefaultTimeout(8000);
  let acknowledged = false, revision = 2;
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.route("http://localhost/**", async route => {
    const url = new URL(route.request().url());
    const json = body => route.fulfill({ json: body });
    if (url.pathname === "/api/intake/extract-metadata") {
      const name = /filename="([^"]+)"/.exec(route.request().postDataBuffer().toString("latin1"))?.[1];
      const value = dicomSides[name];
      const preview = url.searchParams.has("include_preview")
        ? /\r\n\r\n([^]*?)\r\n--/.exec(route.request().postDataBuffer().toString("latin1"))?.[1]
        : null;
      return json({ metadata: value ? { laterality: { value, source: "dicom" } } : {},
        ...(preview ? { preview_png: Buffer.from(preview, "latin1").toString("base64") } : {}) });
    }
    if (url.pathname.endsWith("/lease")) return json({ granted: true, lease_token: "synthetic-lease-token-000000000000", expected_review_revision: 2 });
    if (url.pathname === "/api/intake/cases") {
      assert.match(route.request().postDataBuffer().toString("latin1"), /name="study_id"\r\n\r\ns1\r\n/);
      calls.reservations++;
      return json({ study_id: "s1", visit_no: "000091", review_revision: 2,
        images: [{ image_id: "left-image", laterality: "L" }, { image_id: "right-image", laterality: "R" }] });
    }
    if (url.pathname === "/api/validate-image") {
      const id = url.searchParams.get("image_id");
      calls.pipeline.push(["quality", id]);
      return json({ is_acceptable: true, warning_override_required: warnRight && id === "right-image" && !acknowledged });
    }
    if (url.pathname === "/api/images/right-image/iqa-override") {
      calls.pipeline.push(["override"]);
      acknowledged = true;
      return json({ review_revision: ++revision });
    }
    if (url.pathname.startsWith("/api/predict/")) {
      const id = url.pathname.split("/").at(-1);
      calls.pipeline.push(["predict", id]);
      revision = Number(route.request().headers()["x-case-expected-revision"]) + 1;
      return json({ prediction_id: `pred-${id}`, review_revision: revision, rle_mask: { shape: [512, 512], first_val: 0, counts: [262144] } });
    }
    if (url.pathname.startsWith("/api/hitl/")) return route.fulfill({ status: 503, json: {} });
    if (url.pathname === "/") return route.fulfill({ contentType: "text/html", body: '<div id="page"></div><dialog id="modal"></dialog><div id="toasts"></div>' });
    const filename = path.resolve(".", "." + url.pathname.replace(/^\/static\//, "/frontend/"));
    if (!filename.startsWith(path.resolve("frontend") + path.sep)) return route.abort();
    return route.fulfill({ contentType: "text/javascript", body: fs.readFileSync(filename) });
  });
  await page.goto("http://localhost/");
  await page.evaluate(async () => {
    const { state } = await import("/frontend/app/state.js");
    state.user = { id: "doc", role: "DOCTOR" };
    state.capabilities = { synthetic_demo_mode: false, case_leases: true, iqa_override: true };
    const { renderExamIntake } = await import("/frontend/app/intake.js");
    renderExamIntake(document.querySelector("#page"), {
      study_id: "s1", patient_directory_id: "p1", visit_no: "000091", exam_status: "IN_PROGRESS", review_revision: 1,
    });
  });
  const pixels = await page.evaluate(() => ["white", "black"].map(color => {
    const canvas = document.createElement("canvas"), context = canvas.getContext("2d");
    context.fillStyle = color; context.fillRect(0, 0, 8, 8);
    return canvas.toDataURL("image/png").split(",")[1];
  }));
  return { page, calls, errors, pixels };
}

async function chooseBothSides(page, pixels) {
  for (const [index, side, name] of [[0, "L", "left"], [1, "R", "right"]]) {
    await page.locator(`[data-file=${side}]`).setInputFiles({ name: `scan-${name}.png`, mimeType: "image/png", buffer: Buffer.from(pixels[index], "base64") });
  }
}

test("matched filenames require an explicit bilateral confirmation before intake and AI", async t => {
  const { page, calls, errors, pixels } = await openIntake(t, { warnRight: false });
  await chooseBothSides(page, pixels);
  await page.locator("#startSegmentationBtn:enabled").waitFor();
  assert.deepEqual(await page.locator("[data-confirm-file]").evaluateAll(inputs => inputs.map(input => input.checked)), [false, false]);
  assert.equal(calls.reservations, 0);
  assert.deepEqual(calls.pipeline, []);
  const submitted = page.waitForRequest(request => new URL(request.url()).pathname === "/api/intake/cases");
  await page.locator("#startSegmentationBtn").click();
  const payload = (await submitted).postDataBuffer().toString("latin1");
  for (const [index, side] of ["L", "R"].entries()) {
    const digest = createHash("sha256").update(Buffer.from(pixels[index], "base64")).digest("hex");
    assert.ok(payload.includes(`name="laterality_confirmations"\r\n\r\n${side}:${digest}\r\n`));
  }
  await page.waitForURL("**/#viewer/s1");
  assert.equal(calls.reservations, 1);
  assert.deepEqual(calls.pipeline, [["quality", "left-image"], ["quality", "right-image"], ["predict", "left-image"], ["predict", "right-image"]]);
  assert.deepEqual(errors, []);
});

test("bilateral drop waits for explicit confirmation when filenames have no side", async t => {
  const { page, calls, errors, pixels } = await openIntake(t, { warnRight: false });
  await page.locator('[data-side="L"]').evaluate((zone, pngs) => {
    const transfer = new DataTransfer();
    pngs.forEach((png, index) => {
      const bytes = Uint8Array.from(atob(png), byte => byte.charCodeAt(0));
      transfer.items.add(new File([bytes], `scan-${index + 1}.png`, { type: "image/png" }));
    });
    zone.dispatchEvent(new DragEvent("drop", { bubbles: true, cancelable: true, dataTransfer: transfer }));
  }, pixels);
  await page.locator("#files-L").getByText("scan-1.png").waitFor();
  await page.locator("#files-R").getByText("scan-2.png").waitFor();
  assert.equal(await page.locator("#files-L [data-confirm-file]").isChecked(), false);
  assert.equal(await page.locator("#files-R [data-confirm-file]").isChecked(), false);
  await page.locator("#files-L [data-confirm-file]").check();
  assert.equal(calls.reservations, 0);
  await page.locator("#files-R [data-confirm-file]").check();
  await page.waitForURL("**/#viewer/s1");
  assert.equal(calls.reservations, 1);
  assert.deepEqual(errors, []);
});

test("recovery accepts a single-frame DICOM selection and keeps metadata laterality confirmation", async t => {
  const name = "scan-left.dcm";
  const { page, calls, errors, pixels } = await openIntake(t, {
    warnRight: false, dicomSides: { [name]: "R" },
  });
  await page.locator("[data-file=L]").setInputFiles({
    name, mimeType: "application/dicom", buffer: Buffer.from(pixels[0], "base64"),
  });
  const fileCard = page.locator("#files-L");
  await fileCard.getByText("DICOM gợi ý bên R, khác bên L.", { exact: false }).waitFor();
  await fileCard.getByRole("img").waitFor();
  assert.equal(await fileCard.getByText("DICOM: máy chủ hiện chỉ nhận ảnh siêu âm một khung.", { exact: false }).count(), 1);
  assert.equal(await fileCard.locator("[data-confirm-file]").isChecked(), false);
  assert.equal(calls.reservations, 0);
  assert.deepEqual(errors, []);
});

test("a quality warning on one side holds back only that image and keeps the override flow", async t => {
  const { page, calls, errors, pixels } = await openIntake(t, { warnRight: true });
  await chooseBothSides(page, pixels);
  await page.locator("#startSegmentationBtn").click();
  await page.locator("[data-action=iqa-override]").waitFor();
  assert.deepEqual(calls.pipeline, [["quality", "left-image"], ["quality", "right-image"], ["predict", "left-image"]]);
  await page.waitForTimeout(300);
  assert.equal(calls.pipeline.length, 3, "an error must not trigger another automatic run");
  await page.locator("[data-action=iqa-override]").click();
  await page.locator("#modal [name=reason]").fill("Đã kiểm tra ảnh tổng hợp");
  await page.locator("#modal button[type=submit]").click();
  await page.waitForURL("**/#viewer/s1");
  assert.deepEqual(calls.pipeline.slice(3), [["override"], ["quality", "right-image"], ["predict", "right-image"]]);
  assert.equal(calls.reservations, 1, "retry reuses the committed upload");
  assert.deepEqual(errors, []);
});
