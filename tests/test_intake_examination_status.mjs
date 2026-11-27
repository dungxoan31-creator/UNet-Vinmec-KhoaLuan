import assert from "node:assert/strict";
import test from "node:test";
import { startIsolatedBrowser } from "./helpers/isolated_browser.cjs";
import { openBusinessSession } from "./helpers/business_session.cjs";

test("intake filter offers two business statuses and matches the actions to the current exam", { timeout: 120000 }, async () => {
  const server = await startIsolatedBrowser();
  try {
    const page = await server.browser.newPage();
    await openBusinessSession(page, server, "doctor");
    await page.route("**/api/patient-directory?*", route => route.fulfill({
      json: {
        total: 3,
        items: [
          { id: "waiting", responsible_doctor_id: "e2e-doctor-user", display_name: "Synthetic Waiting", exam_status: "WAITING", study_id: "waiting-study" },
          { id: "progress", responsible_doctor_id: "e2e-doctor-user", display_name: "Synthetic Active", exam_status: "IN_PROGRESS", study_id: "active-study" },
          { id: "examined", responsible_doctor_id: "e2e-doctor-user", display_name: "Synthetic Examined", exam_status: "COMPLETED", study_id: "study-123" },
        ],
      },
    }));
    await page.evaluate(() => { location.hash = "#intake"; });
    await page.locator(".intake-patient-list").waitFor();
    assert.equal(await page.locator(".panel-head h2").textContent(), "Danh sách bệnh nhân");

    const filterOptions = await page.locator('[data-patient-filter="examination_status"] option').allInnerTexts();
    assert.deepEqual(filterOptions, ["Tất cả", "Chưa khám xong", "Khám xong"]);
    const waiting = page.locator("tr").filter({ hasText: "Synthetic Waiting" });
    const active = page.locator("tr").filter({ hasText: "Synthetic Active" });
    const examined = page.locator("tr").filter({ hasText: "Synthetic Examined" });
    assert.equal(await waiting.locator('[data-label="Trạng thái"]').textContent(), "Chờ khám");
    assert.equal(await waiting.locator("[data-select]").isEnabled(), true);
    assert.equal(await waiting.locator("[data-select]").textContent(), "Mở ca khám");
    assert.equal(await active.locator('[data-label="Trạng thái"]').textContent(), "Đang khám");
    assert.equal(await active.locator("[data-select]").textContent(), "Tiếp tục khám");
    assert.equal(await examined.locator('[data-label="Trạng thái"]').textContent(), "Khám xong");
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
