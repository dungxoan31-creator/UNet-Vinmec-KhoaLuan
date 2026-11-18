const assert = require('node:assert/strict');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { signInWithGoogle } = require('./helpers/google_auth_e2e.cjs');

(async () => {
  const isolated = await startIsolatedBrowser();
  try {
    const page = await isolated.browser.newPage({ viewport: { width: 1440, height: 900 } });
    const apiResponses = [];
    const pageErrors = [];
    page.on('response', (phanHoi) => {
      if (/\/api\/(?:auth\/users|admin\/google\/links)/.test(phanHoi.url()))
        apiResponses.push({ url: new URL(phanHoi.url()).pathname, status: phanHoi.status() });
    });
    page.on('pageerror', (error) => pageErrors.push(error.message));
    await signInWithGoogle(page, isolated.base, 'admin');
    assert.equal(await page.locator('.topbar #activeContext').count(), 0);
    await page.evaluate(() => { location.hash = '#preferences'; });
    const contextSelect = page.locator('#activeContext');
    await contextSelect.waitFor();
    assert.equal(await contextSelect.inputValue(), 'doctor');
    await contextSelect.selectOption('admin');
    await page.evaluate(() => { location.hash = '#admin/users'; });
    const row = page.locator('tr').filter({ hasText: 'Synthetic Test Doctor' });
    try {
      await row.waitFor({ timeout: 8000 });
    } catch (error) {
      console.error(JSON.stringify({ page: await page.locator('body').innerText(), apiResponses, pageErrors }));
      throw error;
    }
    assert.match(await row.innerText(), /Synthetic Test Doctor/);
    assert.match(await row.innerText(), /(?:Đã liên kết|Chờ duyệt|Chưa liên kết)/);
    assert.match(await page.getByRole('note').innerText(), /Chỉ quản trị viên toàn cục/);
    await row.getByRole('button', { name: 'Sửa', exact: true }).click();
    const dialog = page.getByRole('dialog');
    assert.equal(await dialog.locator('[name="full_name"]').inputValue(), 'Synthetic Test Doctor');
    const facilitySelect = dialog.locator('select[name="facility_id"]');
    const facilityId = await facilitySelect.inputValue();
    const destination = await facilitySelect.locator('option').evaluateAll((options, current) => {
      const option = options.find((entry) => entry.value && entry.value !== current);
      return option ? { id: option.value, name: option.textContent } : null;
    }, facilityId);
    assert.ok(destination, 'fixture must contain another facility');

    await dialog.getByRole('button', { name: 'Đóng' }).click();
    await page.evaluate(() => { location.hash = '#admin/departments'; });
    await page.locator('[data-department-facility]').selectOption(destination.id);
    await page.getByRole('button', { name: 'Thêm khoa / phòng' }).click();
    await dialog.locator('[name="id"]').fill('department-destination');
    await dialog.locator('[name="name"]').fill('Khoa thử nghiệm cơ sở mới');
    await dialog.getByRole('button', { name: 'Lưu' }).click();
    await dialog.waitFor({ state: 'hidden' });
    await page.getByText('Khoa thử nghiệm cơ sở mới', { exact: true }).waitFor();

    await page.evaluate(() => { location.hash = '#admin/users'; });
    await row.getByRole('button', { name: 'Sửa', exact: true }).click();
    const deptLocator = dialog.locator('[name="department"]');
    assert.equal(await deptLocator.getByRole('option', { name: 'Khoa thử nghiệm cơ sở mới' }).count(), 0);
    await facilitySelect.selectOption(destination.id);
    assert.equal(await deptLocator.inputValue(), '');
    await deptLocator.selectOption({ label: 'Khoa thử nghiệm cơ sở mới' });
    await dialog.getByRole('button', { name: 'Lưu thay đổi' }).click();
    await page.getByRole('dialog').waitFor({ state: 'hidden' });
    await row.filter({ hasText: 'Khoa thử nghiệm cơ sở mới' }).waitFor();
    assert.ok((await row.innerText()).includes(destination.name));
    assert.deepEqual(pageErrors, []);
    console.log('PASS: user edit dialog saves department and refreshes the user row');
  } finally {
    await isolated.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
