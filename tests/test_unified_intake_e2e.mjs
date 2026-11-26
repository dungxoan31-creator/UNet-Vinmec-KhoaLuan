import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { execFileSync } from "node:child_process";
import path from "node:path";
import test from "node:test";
import { startIsolatedBrowser } from "./helpers/isolated_browser.cjs";
import { fixtureBearerToken, signInWithGoogle } from "./helpers/google_auth_e2e.cjs";

const profile = {
  display_name: "Đặng Thị Ánh Test Intake",
  birth_date: "1994-03-15",
  national_id: "001234569999",
  phone: "0900001234",
};

function withIsolatedDb(server, script, args) {
  const python = process.env.PYTHON || path.resolve(
    process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python",
  );
  return JSON.parse(execFileSync(python, ["-B", "-c", [
    "import json, sqlite3, sys, tempfile",
    "from pathlib import Path",
    "data = json.load(sys.stdin)",
    "root = Path(data['runtime']).resolve()",
    "assert root.is_relative_to(Path(tempfile.gettempdir()).resolve()) and root.name.startswith('ova-safety-e2e-')",
    "db = sqlite3.connect(root / 'safety.sqlite3', timeout=10)",
    "db.execute('PRAGMA foreign_keys=ON')",
    script,
  ].join("\n")], { input: JSON.stringify({ ...args, runtime: server.runtime }), encoding: "utf8" }));
}

function clinicalSnapshot(server, studyId) {
  return withIsolatedDb(server, `
id = data["studyId"]
images = db.execute("SELECT * FROM hinh_anh WHERE ca_kham_id = ?", (id,)).fetchall()
predictions = db.execute("SELECT * FROM ket_qua_ai WHERE hinh_anh_id IN (SELECT hinh_anh_id FROM hinh_anh WHERE ca_kham_id = ?)", (id,)).fetchall()
reviews = db.execute("SELECT * FROM danh_gia WHERE hinh_anh_id IN (SELECT hinh_anh_id FROM hinh_anh WHERE ca_kham_id = ?)", (id,)).fetchall()
print(json.dumps({"images": images, "predictions": predictions, "reviews": reviews}))
`, { studyId });
}

test("intake search displays stored identifiers and selects the exact same-name patient", { timeout: 60000 }, async () => {
  const server = await startIsolatedBrowser();
  try {
    const page = await server.browser.newPage({ viewport: { width: 390, height: 720 } });
    const searchUrl = server.base + "/api/patient-directory/search?intake=true&include_identity=true";
    assert.equal((await page.request.post(searchUrl, { data: { search_text: profile.national_id } })).status(), 401);
    await signInWithGoogle(page, server.base, "doctor");
    const headers = { Authorization: `Bearer ${fixtureBearerToken(server, "doctor")}` };
    const seed = async values => {
      const response = await page.request.post(server.base + "/api/patient-directory", {
        headers, data: { ...profile, gender: "female", ...values },
      });
      assert.equal(response.status(), 201, await response.text());
      return response.json();
    };
    const first = await seed({});
    const second = await seed({ birth_date: "1994-09-22", national_id: "001234569998", phone: "0900001235" });
    withIsolatedDb(server, `
db.execute("""INSERT INTO benh_nhan
(benh_nhan_id, co_so_y_te_id, ma_benh_nhan, ten_hien_thi, ngay_sinh, gioi_tinh, phien_ban, kich_hoat, tao_luc, cap_nhat_luc)
SELECT ?, co_so_y_te_id, 'PID-LEGACY-TEST', ten_hien_thi, '1994-01-01', 'unknown', 1, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
FROM benh_nhan WHERE benh_nhan_id = ?""", (data["legacy"], data["source"]))
db.commit()
print("null")
`, { legacy: "intake-legacy-example", source: first.id });
    await page.evaluate(() => { location.hash = "#intake"; });
    await page.locator('#page [data-action="start-exam"]').click();
    const dialog = page.locator("#modal");
    await dialog.locator('[data-action="existing-patient"]').click();
    const search = dialog.locator('[name="intake_search"]');
    await search.fill(profile.display_name);
    await dialog.getByText("3 hồ sơ phù hợp.", { exact: true }).waitFor();
    const card = id => dialog.locator(`[data-select-patient="${id}"]`);
    assert.match(await card(first.id).innerText(), /15\/03\/1994/);
    assert.match(await card(first.id).innerText(), /0900001234/);
    assert.match(await card(first.id).innerText(), /Chỉ lưu mã đối chiếu/);
    assert.match(await card(second.id).innerText(), /22\/09\/1994/);
    assert.match(await card(second.id).innerText(), /0900001235/);
    assert.ok((await card(second.id).innerText()).includes(second.patient_code));
    assert.match(await card("intake-legacy-example").innerText(), /1994[\s\S]*Chưa ghi nhận/);
    assert.equal(await dialog.locator("[data-search-results]").evaluate(el => el.scrollWidth <= el.clientWidth), true);
    await search.fill(profile.national_id);
    await dialog.getByText("1 hồ sơ phù hợp.", { exact: true }).waitFor();
    assert.match(await card(first.id).innerText(), /001234569999/);
    assert.equal(await card(second.id).count(), 0);

    await search.fill(profile.display_name);
    await card(second.id).waitFor();
    const selected = page.waitForResponse(response => new URL(response.url()).pathname === `/api/patient-directory/${second.id}`);
    await card(second.id).click();
    assert.equal((await (await selected).json()).id, second.id);
    await dialog.getByText("Chọn ca khám", { exact: true }).waitFor();
    assert.match(await dialog.innerText(), /22\/09\/1994/);
    assert.equal(await page.locator("dialog[open]").count(), 1);
  } finally {
    await server.close();
  }
});

test("one intake window preserves drafts and clinical history through recovery, selection and authorization changes", { timeout: 120000 }, async () => {
  const server = await startIsolatedBrowser();
  const errors = [], failed = [];
  try {
    const page = await server.browser.newPage({ viewport: { width: 390, height: 720 } });
    page.on("pageerror", error => errors.push(error.message));
    page.on("response", response => {
      if (new URL(response.url()).pathname.startsWith("/api/") && response.status() >= 400) {
        failed.push([new URL(response.url()).pathname, response.status()]);
      }
    });
    await signInWithGoogle(page, server.base, "doctor");
    const token = fixtureBearerToken(server, "doctor");
    const api = (endpoint, options = {}) => fetch(server.base + endpoint, {
      ...options,
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", ...options.headers },
    });
    const toIntake = async () => {
      await page.evaluate(() => { location.hash = "#intake"; });
      await page.locator('#page [data-action="start-exam"]').waitFor();
    };
    await toIntake();
    const modal = page.locator("#modal");
    const start = page.getByRole("button", { name: "+ Bắt đầu khám", exact: true });
    const action = name => modal.locator(`[data-action="${name}"]`);
    const input = name => modal.locator(`[name="${name}"]`);
    const search = input("intake_search");
    const submit = modal.getByRole("button", { name: "Lưu và bắt đầu khám", exact: true });
    const selectProfile = async term => {
      await start.click();
      await action("existing-patient").click();
      await search.fill(term);
      await modal.locator("[data-select-patient]").click();
      await modal.getByText("Chọn ca khám", { exact: true }).waitFor();
    };
    assert.equal(await start.count(), 1);
    const close = modal.getByRole("button", { name: "Đóng", exact: true });
    await start.click();
    await action("add-patient").click();
    await input("display_name").fill(profile.display_name);
    await close.click();
    await modal.waitFor({ state: "hidden", timeout: 3000 });
    assert.equal(await start.evaluate(node => node === document.activeElement), true);

    await start.click();
    assert.equal(await page.locator("dialog[open]").count(), 1);
    assert.equal(await modal.locator(".intake-choice").count(), 2);
    await modal.evaluate(node => { window.originalIntakeDialog = node; });
    await action("existing-patient").click();
    assert.equal(await search.evaluate(node => node === document.activeElement), true);
    await search.fill("Hồ sơ thử nghiệm không tồn tại");
    await modal.getByText("Không tìm thấy hồ sơ phù hợp.", { exact: true }).waitFor();
    await action("add-patient").click();
    await input("display_name").fill(profile.display_name);
    await action("back-to-intake-choice").click();
    await action("existing-patient").click();
    assert.equal(await search.inputValue(), "Hồ sơ thử nghiệm không tồn tại");
    await action("add-patient").click();
    assert.equal(await input("display_name").inputValue(), profile.display_name);
    await page.keyboard.press("Escape");
    await modal.getByText("Bạn có thông tin chưa lưu.", { exact: false }).waitFor();
    assert.equal(await modal.evaluate(node => node === window.originalIntakeDialog), true);
    await action("keep-editing").click();
    assert.equal(await input("display_name").inputValue(), profile.display_name);
    await submit.click();
    assert.equal(await input("national_id").getAttribute("aria-invalid"), "true");
    for (const [name, value] of Object.entries(profile)) await input(name).fill(value);

    let registrationRequests = 0;
    let committed;
    let registrationKey;
    await page.route("**/api/patient-directory?start_exam=true&*", async route => {
      registrationRequests++;
      registrationKey = route.request().headers()["idempotency-key"];
      const upstream = await route.fetch();
      assert.equal(upstream.status(), 201, await upstream.text());
      committed = await upstream.json();
      await route.abort("connectionreset");
    });
    await submit.evaluate(button => {
      button.form.requestSubmit(button);
      button.form.requestSubmit(button);
      button.closest("dialog").dispatchEvent(new Event("cancel", { cancelable: true }));
    });
    await action("retry-intake").waitFor();
    assert.equal(registrationRequests, 1);
    assert.equal(await modal.isVisible(), true);
    await page.unroute("**/api/patient-directory?start_exam=true&*");
    const recoveryRoute = "**/api/cases/intake-recovery";
    let releaseRecovery;
    const heldRecovery = new Promise(resolve => { releaseRecovery = resolve; });
    await page.route(recoveryRoute, async route => {
      await heldRecovery;
      await route.continue();
    });
    await action("recover-intake").click();
    await close.click({ timeout: 3000 });
    await modal.waitFor({ state: "hidden", timeout: 3000 });
    releaseRecovery();
    await page.unroute(recoveryRoute);
    await page.reload();
    await start.click();
    await action("open-saved-intake").click();
    await page.waitForURL(`**/#viewer/${committed.study_id}`);
    await page.locator("[data-visit-no]").getByText(committed.visit_no).waitFor();

    const casesForPatient = async () => {
      const result = await api("/api/workspace/cases/search", {
        method: "POST", body: JSON.stringify({ patient_directory_id: committed.id }),
      });
      assert.equal(result.status, 200);
      return (await result.json()).items;
    };
    assert.deepEqual((await casesForPatient()).map(row => row.study_id), [committed.study_id]);
    const matches = await api("/api/patient-directory/search?intake=true", {
      method: "POST", body: JSON.stringify({ search_text: profile.national_id }),
    });
    assert.equal((await matches.json()).total, 1);

    // List button with one resumable case opens the workspace directly: no choice screen, no new case.
    await toIntake();
    const listRow = page.locator("tr", { hasText: committed.visit_no });
    await listRow.locator("[data-select]").dblclick();
    await page.waitForURL(`**/#viewer/${committed.study_id}`);
    assert.equal(await page.locator("dialog[open]").count(), 0);
    assert.equal(await page.getByText("Chọn ca khám", { exact: true }).count(), 0);
    assert.deepEqual((await casesForPatient()).map(row => row.study_id), [committed.study_id]);

    await toIntake();
    await selectProfile("dang thi anh test");
    await action("create-exam").click();
    const createAttempts = [];
    const creationRoute = "**/api/cases?confirm_unfinished=true";
    await page.route(creationRoute, async route => {
      createAttempts.push({ key: route.request().headers()["idempotency-key"], body: route.request().postDataJSON() });
      const upstream = await route.fetch();
      assert.equal(upstream.status(), 200, await upstream.text());
      if (createAttempts.length === 1) await route.abort("connectionreset");
      else await route.fulfill({ response: upstream });
    });
    await action("confirm-exam").click();
    await action("retry-intake").waitFor();
    const created = page.waitForResponse(response => response.request().method() === "POST" &&
      new URL(response.url()).pathname === "/api/cases");
    await action("retry-intake").click();
    const second = await (await created).json();
    await page.unroute(creationRoute);
    assert.equal(createAttempts.length, 2);
    assert.deepEqual(createAttempts[0], createAttempts[1]);
    assert.equal(second.patient_directory_id, committed.id);
    await page.waitForURL(`**/#viewer/${second.study_id}`);
    assert.equal((await casesForPatient()).length, 2);

    // Seed already saved clinical content inside the disposable runtime. The
    // intake path must only open the existing workspace and leave it intact.
    await toIntake();
    withIsolatedDb(server, `
import cv2, numpy as np
id, image, prediction, review = (data[name] for name in ("study", "image", "prediction", "review"))
source = root / "uploads" / "stored-source.png"
source.parent.mkdir(exist_ok=True)
assert cv2.imwrite(str(source), np.zeros((512, 512), dtype=np.uint8))
mask = json.dumps({"shape": [512, 512], "first_val": 0, "counts": [130, 20, 261994]})
db.execute("UPDATE ca_kham SET ben_buong_trung='LEFT', trang_thai_doi_ben='NOT_VISUALIZED', trang_thai_bao_cao='PARTIALLY_REVIEWED' WHERE ca_kham_id = ?", (id,))
db.execute("INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc, ben_ton_thuong, chieu_rong, chieu_cao, trang_thai_chat_luong, tao_luc) VALUES (?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)", (image,id,source.name,str(source),"L",512,512,"ACCEPTED"))
db.execute("INSERT INTO ket_qua_ai (ket_qua_ai_id,hinh_anh_id,phien_ban_mo_hinh,mat_na_rle_goc,thong_so_do_dac_json,tao_luc) VALUES (?,?,?,?,?,CURRENT_TIMESTAMP)", (prediction,image,"TEST-ONLY",mask,"{}"))
feedback = json.dumps({"manual_calipers":[{"label":"Lưu trước","points":[[1,2],[3,4]],"coordinate_space":"decoded-source-image"}]})
db.execute("INSERT INTO danh_gia (danh_gia_id,hinh_anh_id,ket_qua_ai_id,bac_si_id,hanh_dong_bac_si,mat_na_rle_xac_nhan,ghi_chu_lam_sang,phan_hoi_hitl_json,tao_luc) VALUES (?,?,?,'e2e-doctor-user',?,?,?,?,CURRENT_TIMESTAMP)", (review,image,prediction,"MODIFIED",mask,"Đã lưu từ trước",feedback))
db.commit()
print("null")
`, { study: committed.study_id, image: randomUUID(), prediction: randomUUID(), review: randomUUID() });
    const before = clinicalSnapshot(server, committed.study_id);
    assert.equal(before.reviews.length, 1);
    await page.setViewportSize({ width: 1366, height: 768 });
    await selectProfile(committed.patient_code);
    const resume = action("continue-exam");
    assert.equal(await resume.isDisabled(), true);
    await modal.locator(`[value="${committed.study_id}"]`).check();
    await resume.click();
    await page.waitForURL(`**/#viewer/${committed.study_id}`);
    await page.locator("#viewport").waitFor({ timeout: 10000 }).catch(async error => {
      throw new Error(`Saved case workspace did not render: ${await page.locator("#page").innerText()}`, { cause: error });
    });
    assert.deepEqual(clinicalSnapshot(server, committed.study_id), before);
    assert.equal((await casesForPatient()).length, 2);

    await toIntake();
    await selectProfile(committed.patient_code);
    await modal.locator(`[value="${second.study_id}"]`).check();
    withIsolatedDb(server, `
visit = data["study"]
db.execute("INSERT INTO hinh_anh (hinh_anh_id,ca_kham_id,ten_tep,duong_dan_goc,ben_ton_thuong,trang_thai_chat_luong) VALUES (?,?,?,?,'L','ACCEPTED')",
           (data["image"],visit,"stored-source.png",str(root / "uploads" / "stored-source.png")))
db.execute("INSERT INTO danh_gia (danh_gia_id,hinh_anh_id,bac_si_id,hanh_dong_bac_si,mat_na_rle_xac_nhan,tao_luc) VALUES (?,?,'e2e-doctor-user','MODIFIED',?,CURRENT_TIMESTAMP)",
           (data["review"],data["image"],json.dumps({"shape": [512,512], "first_val": 0, "counts": [262144]})))
db.execute("UPDATE ca_kham SET trang_thai_kham='COMPLETED',trang_thai_bao_cao='REVIEWED',ben_buong_trung='LEFT' WHERE ca_kham_id = ?", (visit,))
db.commit()
print("null")
`, { study: second.study_id, image: randomUUID(), review: randomUUID() });
    await resume.click();
    await modal.locator("[data-intake-error]").filter({ hasText: /đã hoàn tất hoặc quyền tiếp tục đã thay đổi/ }).waitFor();
    assert.match(page.url(), /#intake$/);
    await action("back-to-intake-choice").click();
    await modal.locator("[data-select-patient]").click();
    await modal.locator(`[value="${committed.study_id}"]`).waitFor();
    assert.equal(await modal.locator(`[value="${second.study_id}"]`).count(), 0);
    withIsolatedDb(server, `
db.execute("""INSERT INTO nguoi_dung (nguoi_dung_id, email, email_da_xac_thuc, ho_va_ten, co_so_y_te_id, kich_hoat, phien_ban_token, tao_luc)
SELECT 'e2e-doctor-b-user', 'doctor-b@example.test', 1, 'Synthetic Doctor B', co_so_y_te_id, 1, 1, CURRENT_TIMESTAMP
FROM nguoi_dung WHERE nguoi_dung_id = 'e2e-doctor-user'""")
db.execute("INSERT INTO phan_quyen_nguoi_dung (phan_quyen_nguoi_dung_id, nguoi_dung_id, vai_tro, tao_luc) VALUES (?, 'e2e-doctor-b-user', 'DOCTOR', CURRENT_TIMESTAMP)", (data["grant"],))
db.commit()
print("null")
`, { grant: randomUUID() });
    const doctorB = fixtureBearerToken(server, "doctor_b");
    const denied = await api(`/api/cases/${committed.study_id}`, { headers: { Authorization: `Bearer ${doctorB}` } });
    assert.equal(denied.status, 404);
    const forbidden = await api("/api/cases?confirm_unfinished=true", {
      method: "POST",
      headers: { Authorization: `Bearer ${doctorB}`, "Idempotency-Key": randomUUID() },
      body: JSON.stringify({ patient_directory_id: committed.id, study_date: "2026-11-21" }),
    });
    assert.equal(forbidden.status, 409);
    withIsolatedDb(server, `
db.execute("UPDATE ca_kham SET bac_si_phu_trach_id='e2e-doctor-b-user', phien_ban_danh_gia=phien_ban_danh_gia+1 WHERE ca_kham_id = ?", (data["study"],))
db.commit()
print("null")
`, { study: committed.study_id });
    await resume.click();
    await modal.locator("[data-intake-error]").filter({ hasText: "Không tìm thấy ca khám." }).waitFor();
    assert.match(page.url(), /#intake$/);
    const inaccessible = await api("/api/cases/intake-recovery", { headers: { "Idempotency-Key": registrationKey } });
    assert.equal(inaccessible.status, 409);
    assert.equal((await inaccessible.json()).detail.code, "intake_unavailable");
    await page.keyboard.press("Escape");
    await page.evaluate(async key => {
      const { state } = await import("/static/app/state.js");
      sessionStorage.setItem(`ova.intake.pending.${state.user.id}.${state.user.facility_id}`, JSON.stringify({ kind: "case", key }));
    }, createAttempts[0].key);
    await start.click();
    await action("open-saved-intake").click();
    await action("finish-recovery").click();
    await start.click();
    assert.equal(await modal.locator(".intake-choice").count(), 2);
    assert.deepEqual(errors, []);
    assert.deepEqual(failed, [[`/api/cases/${committed.study_id}`, 404]]);
  } finally {
    await server.close();
  }
});
