import assert from "node:assert/strict";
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

async function openIntake(t, { warnRight }) {
  const browser = await chromium.launch({ headless: true, executablePath: chromePath });
  t.after(() => browser.close());
  const page = await browser.newPage();
  const calls = { reservations: 0, pipeline: [], transitions: [] };
  let acknowledged = false, revision = 2;
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.route("http://localhost/**", async route => {
    const url = new URL(route.request().url());
    const json = body => route.fulfill({ json: body });
    if (url.pathname === "/api/patient-directory") return json({ items: [{ id: "p1", display_name: "Synthetic Patient", responsible_doctor_id: "doc" }], total: 1 });
    if (url.pathname === "/api/cases") return json({ study_id: "s1", visit_no: "000091", exam_status: "WAITING", review_revision: 0 });
    if (url.pathname === "/api/cases/s1/exam-status") {
      calls.transitions.push(route.request().postDataJSON());
      return json({ study_id: "s1", exam_status: "IN_PROGRESS", review_revision: 1 });
    }
    if (url.pathname === "/api/intake/extract-metadata") return json({ metadata: {} });
    if (url.pathname.endsWith("/lease")) return json({ granted: true, lease_token: "synthetic-lease-token-000000000000", expected_review_revision: 2 });
    if (url.pathname === "/api/intake/cases") {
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
    const { renderIntake } = await import("/frontend/app/intake.js");
    renderIntake(document.querySelector("#page"));
  });
  await page.locator('[data-select="0"]').click();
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

test("AI starts by itself once the exam is started and both sides are confirmed", async t => {
  const { page, calls, errors, pixels } = await openIntake(t, { warnRight: false });
  await chooseBothSides(page, pixels);
  await page.waitForTimeout(300);
  assert.equal(calls.reservations, 0, "no upload before the doctor starts the exam");
  await page.locator("[data-action=start-reserved-exam]").click();
  await page.waitForURL("**/#viewer/s1");
  assert.deepEqual(calls.transitions, [{ action: "start", expected_revision: 0 }]);
  assert.equal(calls.reservations, 1);
  assert.deepEqual(calls.pipeline, [["quality", "left-image"], ["quality", "right-image"], ["predict", "left-image"], ["predict", "right-image"]]);
  assert.deepEqual(errors, []);
});

test("a quality warning on one side holds back only that image and keeps the override flow", async t => {
  const { page, calls, errors, pixels } = await openIntake(t, { warnRight: true });
  await chooseBothSides(page, pixels);
  await page.locator("[data-action=start-reserved-exam]").click();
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
