import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { startIsolatedBrowser } from "./helpers/isolated_browser.cjs";
import { signInWithGoogle } from "./helpers/google_auth_e2e.cjs";

test("intake sends combined filters, preserves typing and clears filters", { timeout: 120000 }, async () => {
  const server = await startIsolatedBrowser();
  try {
    const page = await server.browser.newPage();
    await signInWithGoogle(page, server.base, "doctor");
    const requests = [];
    await page.route("**/api/patient-directory?*", async route => {
      requests.push(new URL(route.request().url()).searchParams);
      await route.fulfill({ json: { total: 0, items: [] } });
    });
    await page.evaluate(() => { location.hash = "#intake"; });
    const details = page.locator(".intake-filter-details");
    await details.locator("summary").click();
    const pid = page.locator('[data-patient-filter="patient_code"]');
    await pid.fill("PID-123");
    await page.waitForFunction(() => document.activeElement?.dataset.patientFilter === "patient_code" &&
      !document.querySelector('.intake-patient-list[aria-busy="true"]'));
    await page.locator('[data-patient-filter="examination_status"]').selectOption("COMPLETED");
    await page.waitForResponse(response => response.url().includes("exam_status=COMPLETED"));
    await page.waitForFunction(() => !document.querySelector('.intake-patient-list[aria-busy="true"]'));
    const clearResponse = page.waitForResponse(response => response.url().includes("/api/patient-directory") && !response.url().includes("patient_code"));
    await page.locator('[data-action="clear-patient-filters"]').click();
    await clearResponse;
    await page.waitForFunction(() => document.querySelector('[data-patient-filter="patient_code"]')?.value === "");
    assert(requests.some(params => params.get("patient_code") === "PID-123" && params.get("exam_status") === "COMPLETED"));
    assert.equal(requests.at(-1).has("patient_code"), false);
    assert.equal(requests.at(-1).has("exam_status"), false);
    assert.equal(await details.getAttribute("open"), "");
    assert.equal(await page.locator("thead input, thead select").count(), 0);
    for (const width of [1440, 1024, 768, 390]) {
      await page.setViewportSize({ width, height: 900 });
      assert.equal(await pid.isVisible(), true);
      const layout = await page.locator(".intake-filters").evaluate(panel => {
        const bounds = panel.getBoundingClientRect();
        return {
          fits: panel.scrollWidth <= panel.clientWidth,
          fieldsFit: [...panel.querySelectorAll("input, select, label > span")].every(element => {
            const rect = element.getBoundingClientRect();
            return rect.left >= bounds.left && rect.right <= bounds.right && element.scrollWidth <= element.clientWidth + 1;
          }),
        };
      });
      assert.deepEqual(layout, { fits: true, fieldsFit: true }, `filters must not clip at ${width}px`);
      if (width === 1440 || width === 390) await page.screenshot({ path: `reports/intake-filters-${width}.png`, fullPage: true });
    }
    await details.locator("summary").click();
    assert.equal(await pid.isVisible(), false);
    assert.equal(await page.locator('[data-patient-filter="examination_status"]').isVisible(), true);
  } finally {
    await server.close();
  }
});

test("intake has one entry: search list + 'Bệnh nhân mới', no chooser modal", () => {
  const code = fs.readFileSync(path.resolve("frontend/app/intake.js"), "utf8");
  assert.doesNotMatch(code, /Chọn hình thức tiếp nhận|Khách hàng cũ|Khách hàng mới/);
  assert.match(code, /button\("Bệnh nhân mới", "add-patient"/);
  assert.match(code, /data-create-visit/);
});
