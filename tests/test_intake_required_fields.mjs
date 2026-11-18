import assert from "node:assert/strict";
import test from "node:test";
import { startIsolatedBrowser } from "./helpers/isolated_browser.cjs";
import { signInWithGoogle } from "./helpers/google_auth_e2e.cjs";

test("patient form requires demographics and retains an existing protected CCCD", { timeout: 120000 }, async () => {
  const server = await startIsolatedBrowser();
  try {
    const page = await server.browser.newPage();
    await signInWithGoogle(page, server.base, "doctor");
    await page.evaluate(() => { location.hash = "#intake"; });
    await page.locator('[data-action="add-patient"]').click();
    const values = {
      display_name: "Synthetic Required Patient", birth_date: "2004-05-06",
      national_id: "000000000001", phone: "0900000000", gender: "female",
    };
    for (const name of Object.keys(values)) {
      assert.equal(await page.locator(`#modal [name="${name}"]`).evaluate(input => input.required), true, name);
    }
    assert.equal(await page.locator('#modal [name="gender"]').inputValue(), "female");
    assert.doesNotMatch(await page.locator("#modal").innerText(), /không bắt buộc/);
    for (const [name, value] of Object.entries(values)) {
      if (name === "gender") await page.locator(`#modal [name="${name}"]`).selectOption(value);
      else await page.locator(`#modal [name="${name}"]`).fill(value);
    }
    let submissions = 0;
    page.on("request", request => {
      if (request.method() === "POST" && new URL(request.url()).pathname === "/api/patient-directory") submissions++;
    });
    for (const name of ["display_name", "birth_date", "national_id", "phone", "gender"]) {
      const input = page.locator(`#modal [name="${name}"]`);
      if (name === "gender") await input.selectOption("");
      else await input.fill("");
      await page.locator('#modal button[type="submit"]').click();
      assert.equal(await input.evaluate(element => element.validity.valid), false, name);
      assert.equal(submissions, 0);
      if (name === "gender") await input.selectOption(values[name]);
      else await input.fill(values[name]);
    }
    const createdResponse = page.waitForResponse(response => response.request().method() === "POST" &&
      new URL(response.url()).pathname === "/api/patient-directory");
    await page.locator('#modal button[type="submit"]').click();
    const response = await createdResponse;
    assert.equal(response.status(), 201, await response.text());
    assert.equal((await response.json()).has_national_id, true);
    await page.locator('[data-action="change-patient"]').click();
    await page.locator("[data-edit-patient]").click();
    // A patient with a case opens the assignment dialog; demographics are edited from its own button.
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
    await page.locator("[data-edit-demographics]").click();
    assert.equal(await page.locator('#modal [name="responsible_doctor_id"]').inputValue(), selectedDoctorId);
  } finally {
    await server.close();
  }
});
