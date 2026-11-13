const assert = require('node:assert/strict');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { signInWithGoogle } = require('./helpers/google_auth_e2e.cjs');

(async () => {
  const isolated = await startIsolatedBrowser();
  try {
    const page = await isolated.browser.newPage({ viewport: { width: 1440, height: 900 } });
    await signInWithGoogle(page, isolated.base, 'doctor');

    const csrfToken = await page.evaluate(() => decodeURIComponent(
      document.cookie.split(';').map(value => value.trim())
        .find(value => value.startsWith('ova_csrf_token='))?.split('=').slice(1).join('=') || '',
    ));
    const exposure = await page.evaluate(() => ({
      sessionStorageToken: sessionStorage.getItem('ova.token'),
      visibleAccessCookie: document.cookie.split(';').some(cookie => cookie.trim().startsWith('ova_access_token=')),
      csrfCookieVisible: document.cookie.split(';').some(cookie => cookie.trim().startsWith('ova_csrf_token=')),
    }));
    assert.deepEqual(exposure, {
      sessionStorageToken: null,
      visibleAccessCookie: false,
      csrfCookieVisible: true,
    });

    const refresh = await page.request.post(`${isolated.base}/api/auth/refresh`, {
      headers: { 'X-Auth-Mode': 'cookie', 'X-CSRF-Token': csrfToken },
    });
    assert.equal(refresh.status(), 200, await refresh.text());
    assert.deepEqual(await refresh.json().then(({ access_token, token_type }) => ({ access_token, token_type })), {
      access_token: null,
      token_type: 'cookie',
    });
    const refreshedCsrfToken = await page.evaluate(() => decodeURIComponent(
      document.cookie.split(';').map(value => value.trim())
        .find(value => value.startsWith('ova_csrf_token='))?.split('=').slice(1).join('=') || '',
    ));
    assert.ok(refreshedCsrfToken && refreshedCsrfToken !== csrfToken);

    const logout = await page.request.post(`${isolated.base}/api/auth/logout`, {
      headers: { 'X-Auth-Mode': 'cookie', 'X-CSRF-Token': refreshedCsrfToken },
    });
    assert.equal(logout.status(), 200, await logout.text());
    assert.equal((await page.request.get(`${isolated.base}/api/auth/current-user`)).status(), 401);
    console.log('PASS: Google session refresh rotates its CSRF cookie and logout revokes the HttpOnly session');
  } finally {
    await isolated.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
