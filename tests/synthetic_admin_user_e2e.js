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
    assert.match(await page.getByRole('note').innerText(), /Vai trò và cơ sở hiện chưa thể thay đổi/);
    console.log('PASS: synthetic doctor identity, Google link state, and unsupported role/scope controls are clear');
  } finally {
    await isolated.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
