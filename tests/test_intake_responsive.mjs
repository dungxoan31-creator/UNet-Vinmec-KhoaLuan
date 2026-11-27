import assert from "node:assert/strict";
import test from "node:test";
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { startIsolatedBrowser } from "./helpers/isolated_browser.cjs";
import { openBusinessSession } from "./helpers/business_session.cjs";

test("patient directory fits its container and retains all fields and actions", { timeout: 120000 }, async () => {
  const server = await startIsolatedBrowser();
  try {
    const page = await server.browser.newPage();
    await openBusinessSession(page, server, "doctor");
    const name = "Nguyễn Thị Hoàng Phương Anh";
    const doctor = "PGS.TS.BS. Nguyễn Thị Thanh Huyền Trang";
    const items = [
      { id: "waiting", patient_code: "PID-0000001234", visit_no: "V000123", display_name: name,
        birth_date: "1990-09-21", birth_year: 1990, phone: "0912345678", received_at: "2026-11-15T08:30:15+07:00",
        received_by: doctor, exam_status: "WAITING", responsible_doctor_id: "e2e-doctor-user" },
      { id: "examined", patient_code: "PID-0000001235", visit_no: "VISIT-20261115-0000000123456789", display_name: "Trần Ngọc Ánh",
        birth_year: 1985, received_by: doctor, exam_status: "COMPLETED", study_id: "study-123",
        responsible_doctor_id: "e2e-doctor-user" },
    ];
    const respondWithDirectory = route => {
      const params = new URL(route.request().url()).searchParams;
      const search = route.request().method() === "POST" ? route.request().postDataJSON().search_text : "";
      const status = params.get("exam_status") || params.get("examination_status");
      const filtered = items.filter(item => (!search || item.display_name.includes(search)) &&
        (!status || item.exam_status === status));
      return route.fulfill({ json: { items: filtered, total: filtered.length } });
    };
    await page.route("**/api/patient-directory?*", respondWithDirectory);
    await page.route("**/api/patient-directory/search?*", respondWithDirectory);
    await page.route("**/api/patient-directory/doctors", route => route.fulfill({ json: [] }));
    await page.evaluate(() => { location.hash = "#intake"; });
    await page.locator(".intake-patient-list tbody tr").first().waitFor();
    const headers = await page.locator(".intake-patient-list th").allTextContents();
    assert.deepEqual(headers.map(text => text.replace(/\s+[↕↑↓]$/u, "")),
      ["Mã bệnh nhân", "Mã ca khám", "Họ tên", "Ngày sinh (Tuổi)", "SĐT", "Ngày tiếp nhận", "Bác sĩ phụ trách", "Trạng thái", "Thao tác"]);
    assert.equal(await page.locator(".intake-datetime").getAttribute("datetime"), items[0].received_at);
    const reports = [];
    for (const [width, height] of [[1920,1080], [1440,900], [1366,768], [1280,720], [1024,768], [768,1024], [390,844]]) {
      await page.setViewportSize({ width, height });
      const longVisit = page.locator(".intake-visit-code").last();
      await longVisit.focus();
      assert.equal(await longVisit.evaluate(element => getComputedStyle(element, "::after").content),
        `"${items[1].visit_no}"`, "keyboard focus reveals the full visit identifier");
      const report = await page.locator(".intake-patient-list").evaluate(container => {
        const table = container.querySelector("table");
        const main = document.querySelector(".main");
        const code = table.querySelector(".intake-visit-code:focus");
        const style = getComputedStyle(code, "::after");
        const bounds = code.getBoundingClientRect();
        const outerWidth = parseFloat(style.width) + parseFloat(style.paddingLeft) + parseFloat(style.paddingRight) +
          parseFloat(style.borderLeftWidth) + parseFloat(style.borderRightWidth);
        const left = style.left === "auto" ? bounds.right - outerWidth : bounds.left + parseFloat(style.left);
        const panel = container.getBoundingClientRect();
        const tooltipFits = left >= panel.left - 1 && left + outerWidth <= panel.right + 1;
        // The tooltip intentionally overlays neighboring cells; measure ordinary cells after dismissing it.
        code.blur();
        return {
          viewportWidth: innerWidth, documentWidth: document.documentElement.scrollWidth,
          tableWidth: table.getBoundingClientRect().width, containerWidth: container.clientWidth,
          containerScrollWidth: container.scrollWidth, mainWidth: main.clientWidth, mainScrollWidth: main.scrollWidth,
          mode: getComputedStyle(table.querySelector("tbody tr")).display,
          fieldsVisible: [...table.querySelectorAll("td")].every(cell => {
            const bounds = cell.getBoundingClientRect();
            return bounds.width > 0 && bounds.height > 0 && getComputedStyle(cell).visibility === "visible";
          }),
          tooltipFits,
          cellsFit: [...table.querySelectorAll("td")].every(cell => cell.scrollWidth <= cell.clientWidth + 1),
          buttonsFit: [...table.querySelectorAll("tbody button")].every(button => {
            const bounds = button.getBoundingClientRect();
            const cell = button.closest("td").getBoundingClientRect();
            return bounds.width >= 32 && bounds.height >= 32 && bounds.left >= cell.left && bounds.right <= cell.right + 1;
          }),
        };
      });
      reports.push(report);
      for (const button of await page.locator(".intake-actions button").all()) await button.click({ trial: true });
      assert.equal(await page.locator(".intake-patient-list tbody tr").first().locator("td").count(), 9);
      assert.equal(await page.locator(".intake-patient-name").first().textContent(), name);
      assert.equal(await page.locator(".intake-doctor").first().textContent(), doctor);
      await longVisit.evaluate(element => element.blur());
      await page.locator(".main").evaluate(main => { main.scrollTop = 0; });
      await page.screenshot({ path: join(server.runtime, `intake-compact-${width}.png`), fullPage: true });
    }
    writeFileSync(join(server.runtime, "intake-compact-measurements.json"), JSON.stringify(reports, null, 2));
    console.table(reports);
    for (const report of reports) {
      assert(report.documentWidth <= report.viewportWidth, `page overflow at ${report.viewportWidth}`);
      assert(report.mainScrollWidth <= report.mainWidth + 1, `main overflow at ${report.viewportWidth}`);
      assert(report.tableWidth <= report.containerWidth + 1, `table overflow at ${report.viewportWidth}`);
      assert(report.containerScrollWidth <= report.containerWidth + 1, `container overflow at ${report.viewportWidth}`);
      assert(report.cellsFit && report.buttonsFit && report.fieldsVisible, `content or actions clipped at ${report.viewportWidth}`);
      assert(report.tooltipFits, `full visit identifier tooltip clipped at ${report.viewportWidth}`);
      if (report.viewportWidth >= 1280) assert.equal(report.mode, "table-row");
    }
    // A full queue adds a vertical scrollbar; its width must not break the laptop table.
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.locator(".main").evaluate(main => { main.style.overflowY = "scroll"; });
    assert(await page.locator(".intake-patient-list").evaluate(container =>
      container.scrollWidth <= container.clientWidth + 1 && [...container.querySelectorAll("td")].every(cell =>
        cell.scrollWidth <= cell.clientWidth + 1)));
    await page.locator(".main").evaluate(main => { main.style.overflowY = ""; });
    assert.equal(await page.locator('[data-edit-patient="examined"]').count(), 0);
    assert.equal(await page.locator('[data-select="1"]').count(), 0);
    await page.locator('[data-edit-patient="waiting"]').click();
    await page.locator('#modal[open]').waitFor();
    await page.keyboard.press("Escape");
    await page.locator('[data-select="0"]').click();
    await page.locator('#modal[open]').waitFor();
    await page.keyboard.press("Escape");
    await page.locator('#modal').waitFor({ state: "hidden" });
    await page.locator("#patientSearch").fill(name);
    await page.waitForFunction(() => document.querySelectorAll(".intake-patient-list tbody tr").length === 1);
    await page.locator('[data-action="clear-patient-filters"]').click();
    await page.locator('[data-patient-filter="examination_status"]').selectOption("COMPLETED");
    await page.waitForFunction(() => document.querySelectorAll(".intake-status-pill").length === 1 &&
      document.querySelector(".intake-status-pill")?.textContent === "Khám xong");
    await page.locator('[data-view-case="study-123"]').click();
    assert.equal(await page.evaluate(() => location.hash), "#viewer/study-123");
  } finally {
    await server.close();
  }
});
