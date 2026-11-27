import assert from "node:assert/strict";
import test from "node:test";
import { startIsolatedBrowser } from "./helpers/isolated_browser.cjs";
import { openBusinessSession } from "./helpers/business_session.cjs";

test("patient directory demographics persist across browser sessions without local PID or demographic cache", { timeout: 120000 }, async () => {
  const server = await startIsolatedBrowser();
  try {
    const first = await server.browser.newPage();
    const firstErrors = [];
    first.on("pageerror", error => firstErrors.push(error.message));
    await openBusinessSession(first, server, "doctor");
    await first.evaluate(() => { location.hash = "#intake"; });
    await first.locator(".intake-patient-list").waitFor();
    assert.equal(await first.locator("[data-select]").count(), 0, "a new facility has an empty directory");
    assert.equal(await first.locator("[name=pid]").count(), 0, "intake does not ask for or generate a patient ID");

    await first.locator('[data-action="start-exam"]').click();
    await first.locator('#modal [data-action="add-patient"]').click();
    await first.locator('#modal [name="display_name"]').waitFor();
    assert.equal(await first.locator('#modal [name="birth_date"]').evaluate(input => input.required), true);
    assert.equal(await first.locator('#modal [name="patient_code"]').count(), 0);
    assert.equal(await first.locator('#modal [name="national_id"]').count(), 1);
    // A new record defaults to female (ovarian ultrasound specialty); the clinician can edit if needed.
    assert.equal(await first.locator('#modal [name="gender"]').inputValue(), 'female');
    await first.locator('#modal [name="gender"]').selectOption('female');
    await first.locator('#modal [name="phone"]').fill('0900000000');
    await first.locator('#modal [name="display_name"]').fill("Synthetic Directory Patient");
    await first.locator('#modal [name="birth_date"]').fill("1994-01-15");
    await first.locator('#modal [name="national_id"]').fill("000000000002");
    const createDirectoryResponse = first.waitForResponse(phanHoi =>
      new URL(phanHoi.url()).pathname === "/api/patient-directory" && phanHoi.request().method() === "POST",
    );
    await first.locator('#modal button[type=submit]').click();
    const directoryResponse = await createDirectoryResponse;
    assert.equal(directoryResponse.status(), 201);
    const registered = await directoryResponse.json();
    assert.equal(registered.exam_status, "WAITING");
    const createdDirectoryId = registered.id;
    const expectedAge = String(new Date().getFullYear() - 1994);
    assert.ok(createdDirectoryId);
    await first.locator("[data-visit-no]").waitFor();
    assert.equal(await first.locator("[name=pid]").count(), 0);
    assert.equal(await first.locator("[data-visit-no]").innerText(), registered.visit_no);
    const createdCase = await first.evaluate(async studyId => {
      const { request } = await import("/static/app/api.js");
      return request(`/api/cases/${studyId}`);
    }, registered.study_id);
    assert.equal(createdCase.patient_directory_id, createdDirectoryId);
    assert.equal(createdCase.patient_name, "Synthetic Directory Patient");
    assert.equal(createdCase.patient_age, expectedAge);
    const studyId = createdCase.study_id;
    await first.locator('[data-action="change-patient"]').click();
    await first.locator("[data-edit-patient]").waitFor();
    const maBenhNhan = await first.locator("[data-edit-patient]").getAttribute("data-edit-patient");
    assert.equal(maBenhNhan, createdDirectoryId);
    assert.ok(maBenhNhan);
    assert.equal(await first.evaluate(() => Object.values(localStorage).some(value => value.includes("Synthetic Directory Patient"))), false);

    const second = await server.browser.newPage();
    const secondErrors = [];
    second.on("pageerror", error => secondErrors.push(error.message));
    await openBusinessSession(second, server, "doctor");
    await second.evaluate(() => { location.hash = "#intake"; });
    const patientRow = second.locator(".intake-patient-list tr").filter({ hasText: "Synthetic Directory Patient" });
    await patientRow.waitFor();
    await patientRow.locator("[data-edit-patient]").click();
    await second.locator("[data-edit-demographics]").click();
    assert.equal(await second.locator('#modal [name="phone"]').inputValue(), '0900000000');
    await second.locator('#modal [name="display_name"]').fill("Synthetic Directory Patient Updated");
    await second.locator('#modal button[type=submit]').click();
    await second.locator(".intake-patient-list").getByText("Synthetic Directory Patient Updated").waitFor();
    const updatedRow = second.locator(".intake-patient-list tr").filter({ hasText: "Synthetic Directory Patient Updated" });
    assert.equal(await updatedRow.locator("[data-delete-patient]").count(), 0);
    const directLookup = await second.evaluate(async id => {
      const phanHoi = await fetch(`/api/patient-directory/${encodeURIComponent(id)}`);
      return phanHoi.status;
    }, maBenhNhan);
    assert.equal(directLookup, 200, "patient records remain available without a delete action");
    const preservedCase = await second.evaluate(async id => {
      const phanHoi = await fetch(`/api/cases/${encodeURIComponent(id)}`);
      return { status: phanHoi.status, body: await phanHoi.json() };
    }, studyId);
    assert.equal(preservedCase.status, 200);
    assert.equal(preservedCase.body.patient_directory_id, maBenhNhan);
    assert.equal(preservedCase.body.patient_age, expectedAge);
    assert.equal(await updatedRow.locator("strong.intake-patient-name").textContent(), "Synthetic Directory Patient Updated");
    assert.equal(await updatedRow.getByRole("link", { name: /Xem lịch sử/ }).count(), 0);
    await second.evaluate(id => { location.hash = "#intake/" + encodeURIComponent(id); }, maBenhNhan);
    await second.waitForFunction(() => location.hash === "#intake");
    await updatedRow.waitFor();
    const legacyKey = await second.evaluate(async () => {
      const nguoiDung = await fetch("/api/auth/current-user").then(phanHoi => phanHoi.json());
      const key = `ova.demo-patients.v1.${encodeURIComponent(nguoiDung.id)}`;
      localStorage.setItem(key, JSON.stringify([{ name: "Legacy synthetic record", national_id: "synthetic-only" }]));
      localStorage.setItem("ova.preference.audit-test", "keep");
      return key;
    });
    await second.locator("#accountMenu").click();
    await second.locator('[data-action="logout"]').click();
    await second.waitForFunction(() => location.hash === "#login");
    assert.equal(await second.evaluate(key => localStorage.getItem(key), legacyKey), null);
    assert.equal(await second.evaluate(() => localStorage.getItem("ova.preference.audit-test")), "keep");
    assert.deepEqual(firstErrors, []);
    assert.deepEqual(secondErrors, []);
  } finally {
    await server.close();
  }
});
