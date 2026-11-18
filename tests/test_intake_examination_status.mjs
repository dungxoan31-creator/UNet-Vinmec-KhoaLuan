import assert from "node:assert/strict";
import test from "node:test";
import { startIsolatedBrowser } from "./helpers/isolated_browser.cjs";
import { signInWithGoogle } from "./helpers/google_auth_e2e.cjs";

test("intake shows waiting patients and renders view-case action for examined patients", { timeout: 120000 }, async () => {
  const server = await startIsolatedBrowser();
  try {
    const page = await server.browser.newPage();
    await signInWithGoogle(page, server.base, "doctor");
    await page.route("**/api/patient-directory?*", route => route.fulfill({
      json: {
        total: 2,
        items: [
          { id: "waiting", responsible_doctor_id: "e2e-doctor-user", display_name: "Synthetic Waiting", examination_status: "WAITING" },
          { id: "examined", display_name: "Synthetic Examined", examination_status: "EXAMINED", study_id: "study-123" },
        ],
      },
    }));
    await page.evaluate(() => { location.hash = "#intake"; });
    await page.locator(".intake-patient-list").waitFor();
    assert.equal(await page.locator(".panel-head h2").textContent(), "Danh sách bệnh nhân");
    const waiting = page.locator("tr").filter({ hasText: "Synthetic Waiting" });
    const examined = page.locator("tr").filter({ hasText: "Synthetic Examined" });
    assert.equal(await waiting.locator('[data-label="Trạng thái"]').textContent(), "Đang chờ khám");
    assert.equal(await waiting.locator("[data-select]").isEnabled(), true);
    assert.equal(await examined.locator('[data-label="Trạng thái"]').textContent(), "Đã khám");
    assert.equal(await examined.locator("[data-select]").count(), 0);
    assert.equal(await examined.locator("[data-edit-patient]").count(), 0);
    assert.equal(await waiting.locator("[data-edit-patient]").count(), 1);
    const viewBtn = examined.locator("[data-view-case]");
    assert.equal(await viewBtn.count(), 1);
    assert.match(await viewBtn.textContent(), /Xem kết quả/);
    await viewBtn.click();
    const hash = await page.evaluate(() => location.hash);
    assert.equal(hash, "#viewer/study-123");
  } finally {
    await server.close();
  }
});
