import assert from "node:assert/strict";
import test from "node:test";
import { startIsolatedBrowser } from "./helpers/isolated_browser.cjs";
import { openBusinessSession } from "./helpers/business_session.cjs";

test("patient form requires demographics and retains an existing protected CCCD", { timeout: 120000 }, async () => {
  const server = await startIsolatedBrowser();
  try {
    const page = await server.browser.newPage();
    await openBusinessSession(page, server, "doctor");
    await page.evaluate(() => { location.hash = "#intake"; });
    const start = page.locator('[data-action="start-exam"]');
    await start.waitFor();
    assert.equal(await page.locator('#page [data-action="add-patient"], #page [data-action="existing-patient"]').count(), 0);
    await start.click();
    await page.getByRole("heading", { name: "Tiếp nhận bệnh nhân", exact: true }).filter({ visible: true }).last().waitFor();
    assert.equal(await page.locator("#modal .intake-choice").count(), 2);
    assert.equal(await page.locator("#modal input").count(), 0);
    await page.keyboard.press("Escape");
    await page.locator("#modal").waitFor({ state: "hidden" });
    await start.click();
    await page.locator('#modal [data-action="existing-patient"]').click();
    await page.getByRole("searchbox", { name: "Tìm theo họ tên, CCCD hoặc PID" }).waitFor();
    await page.locator('#modal [data-action="back-to-intake-choice"]').click();
    await page.locator('#modal [data-action="add-patient"]').click();
    const values = {
      display_name: "Synthetic Required Patient", birth_date: "2004-05-06",
      national_id: "000000000001", phone: "0900000000",
    };
    for (const name of Object.keys(values)) {
      assert.equal(await page.locator(`#modal [name="${name}"]`).evaluate(input => input.required), true, name);
    }
    // Ovarian ultrasound intake: gender is a fixed hidden field (female), not a required physician input.
    assert.equal(await page.locator('#modal [name="gender"]').inputValue(), "female");
    assert.equal(await page.locator('#modal [name="gender"]').evaluate(input => input.required), false);
    assert.doesNotMatch(await page.locator("#modal").innerText(), /không bắt buộc/);
    const fillDemographics = async () => {
      for (const [name, value] of Object.entries(values)) {
        await page.locator(`#modal [name="${name}"]`).fill(value);
      }
    };
    await fillDemographics();
    let submissions = 0;
    page.on("request", request => {
      if (request.method() === "POST" && new URL(request.url()).pathname === "/api/patient-directory") submissions++;
    });
    for (const name of ["display_name", "birth_date", "national_id", "phone"]) {
      const input = page.locator(`#modal [name="${name}"]`);
      await input.fill("");
      await page.locator('#modal button[type="submit"]').click();
      assert.equal(await input.evaluate(element => element.validity.valid), false, name);
      assert.equal(submissions, 0);
      await input.fill(values[name]);
    }
    const createdResponse = page.waitForResponse(response => response.request().method() === "POST" &&
      new URL(response.url()).pathname === "/api/patient-directory");
    await page.locator('#modal button[type="submit"]').click();
    const response = await createdResponse;
    assert.equal(response.status(), 201, await response.text());
    const registered = await response.json();
    assert.equal(registered.has_national_id, true);
    assert.ok(registered.study_id);
    assert.ok(registered.visit_no);
    await page.locator("[data-visit-no]").getByText(registered.visit_no).waitFor();
    await page.locator('[data-action="change-patient"]').click();

    await start.click();
    await page.locator('#modal [data-action="add-patient"]').click();
    await fillDemographics();
    await page.locator('#modal button[type="submit"]').click();
    await page.locator("#modal").getByText(/CCCD đã có trong danh sách/i).waitFor();
    await page.getByRole("button", { name: "Sử dụng hồ sơ hiện có" }).click();
    await page.locator('#modal [data-action="continue-exam"]').waitFor();
    await page.locator('#modal [data-action="continue-exam"]').click();
    await page.locator("[data-visit-no]").getByText(registered.visit_no).waitFor();
    await page.locator('[data-action="change-patient"]').click();
    await start.click();
    await page.locator('#modal [data-action="existing-patient"]').click();
    for (const term of [values.display_name, registered.patient_code, values.national_id]) {
      const searched = page.waitForResponse(res => new URL(res.url()).pathname === "/api/patient-directory/search" &&
        res.request().postDataJSON().search_text === term);
      await page.getByRole("searchbox", { name: "Tìm theo họ tên, CCCD hoặc PID" }).fill(term);
      const result = await searched;
      assert.equal(new URL(result.url()).searchParams.has("search"), false);
      assert.deepEqual((await result.json()).items.map(patient => patient.id), [registered.id]);
    }
    const cases = () => page.evaluate(async () =>
      (await (await fetch("/api/cases")).json()).map(study => study.study_id || study.id));
    await page.locator("#modal [data-select-patient]").click();
    await page.locator("#modal [name=intake_case]").waitFor();
    assert.equal(await page.locator("#modal [name=intake_case]").count(), 1);
    assert.deepEqual(await cases(), [registered.study_id]);
    await page.locator('#modal [data-action="continue-exam"]').click();
    await page.locator("[data-visit-no]").getByText(registered.visit_no).waitFor();
    await page.locator('[data-action="change-patient"]').click();
    await start.click();
    await page.locator('#modal [data-action="existing-patient"]').click();
    await page.getByRole("searchbox", { name: "Tìm theo họ tên, CCCD hoặc PID" }).fill(registered.patient_code);
    await page.locator("#modal [data-select-patient]").click();
    await page.locator('#modal [data-action="create-exam"]').click();
    await page.locator("#modal").getByText("Xác nhận tạo thêm ca khám").waitFor();
    assert.deepEqual(await cases(), [registered.study_id]);
    await page.locator("#modal").getByRole("button", { name: "Quay lại", exact: true }).click();
    assert.deepEqual(await cases(), [registered.study_id]);
    await page.locator('#modal [data-action="create-exam"]').click();
    const createdCase = page.waitForResponse(res => new URL(res.url()).pathname === "/api/cases" &&
      res.request().method() === "POST");
    await page.locator('#modal [data-action="confirm-exam"]').click();
    const next = await (await createdCase).json();
    assert.equal(next.patient_directory_id, registered.id);
    assert.notEqual(next.study_id, registered.study_id);
    assert.notEqual(next.visit_no, registered.visit_no);
    await page.locator("[data-visit-no]").getByText(next.visit_no).waitFor();
    assert.deepEqual(new Set(await cases()), new Set([registered.study_id, next.study_id]));
    await page.locator('[data-action="change-patient"]').click();

    await page.locator("[data-edit-patient]").click();
    await page.locator("[data-edit-demographics]").click();
    await page.locator('#modal [name="national_id"]').waitFor();
    // Reassignment belongs to the assignment dialog, so demographics keep the current doctor read-only.
    const doctorSelect = page.locator('#modal [name="responsible_doctor_id"]');
    assert.equal(await doctorSelect.evaluate(input => input.disabled), true);
    const selectedDoctorId = await doctorSelect.inputValue();
    assert.ok(selectedDoctorId, "editing preselects the patient's current doctor");
    assert.equal(await page.locator('#modal [name="national_id"]').evaluate(input => input.required), false);
    await page.locator('#modal [name="display_name"]').fill("Synthetic Required Patient Updated");
    const updatedResponse = page.waitForResponse(response => response.request().method() === "PUT" &&
      response.url().includes("/api/patient-directory/"));
    await page.locator('#modal button[type="submit"]').click();
    const updated = await updatedResponse;
    assert.equal(updated.status(), 200, await updated.text());
    assert.equal((await updated.json()).has_national_id, true);
    assert.equal((await updated.json()).responsible_doctor_id, selectedDoctorId);
    await page.locator("#modal").waitFor({ state: "hidden" });
    await page.locator("[data-edit-patient]").click();
    await page.locator("#modal[open]").waitFor();
    assert.equal(await page.locator('#modal [name="responsible_doctor_id"]').inputValue(), selectedDoctorId);
  } finally {
    await server.close();
  }
});
