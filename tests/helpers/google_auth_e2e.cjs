const { createHmac, randomBytes } = require('node:crypto');

const GOOGLE_GIS_SCRIPT = 'https://accounts.google.com/gsi/client';
const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1', '[::1]']);
const GOOGLE_FIXTURES = Object.freeze({
  doctor: Object.freeze({
    subject: 'e2e-doctor-subject',
    email: 'doctor@example.test',
    username: 'doctor',
    userId: 'e2e-doctor-user',
    credential: 'e2e-fixture:doctor',
  }),
  doctor_b: Object.freeze({
    subject: 'e2e-doctor-b-subject',
    email: 'doctor-b@example.test',
    username: 'doctor-b',
    userId: 'e2e-doctor-b-user',
    credential: 'e2e-fixture:doctor-b',
  }),
  admin: Object.freeze({
    subject: 'e2e-admin-subject',
    email: 'admin@example.test',
    username: 'admin',
    userId: 'e2e-admin-user',
    credential: 'e2e-fixture:admin',
  }),
});

function assertIsolatedBaseURL(value) {
  let url;
  try {
    url = new URL(value);
  } catch {
    throw new TypeError('Google E2E authentication requires an isolated loopback base URL.');
  }
  if (
    url.protocol !== 'http:'
    || !LOOPBACK_HOSTS.has(url.hostname.toLowerCase())
    || !url.port
    || url.username
    || url.password
    || url.pathname !== '/'
    || url.search
    || url.hash
  ) {
    throw new TypeError('Google E2E authentication requires an isolated loopback base URL.');
  }
  return url;
}

function resolveGoogleFixture(name) {
  const fixture = GOOGLE_FIXTURES[name];
  if (!fixture) throw new TypeError('Choose a configured Google fixture: doctor or admin.');
  return fixture;
}

function buildGoogleCallbackFixture(baseURL, name = 'doctor', csrfToken = randomBytes(32).toString('base64url')) {
  const origin = assertIsolatedBaseURL(baseURL).origin;
  const account = resolveGoogleFixture(name);
  if (typeof csrfToken !== 'string' || !/^[A-Za-z0-9_-]{16,128}$/.test(csrfToken)) {
    throw new TypeError('Google E2E CSRF token must be a bounded URL-safe value.');
  }
  return {
    account: name,
    subject: account.subject,
    email: account.email,
    username: account.username,
    userId: account.userId,
    callbackUrl: `${origin}/api/auth/google/callback`,
    credential: account.credential,
    csrfToken,
    cookie: `g_csrf_token=${csrfToken}`,
    form: { credential: account.credential, g_csrf_token: csrfToken },
  };
}

function googleIdentityScript(fixture) {
  const serialized = JSON.stringify({
    credential: fixture.credential,
    csrfToken: fixture.csrfToken,
    cookie: fixture.cookie,
  });
  return `(() => {
    const fixture = ${serialized};
    let loginUri = null;
    const render = (target, uri) => {
      if (!target || !uri) return;
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.googleE2eSignin = 'true';
      button.textContent = 'With Google';
      button.addEventListener('click', () => {
        const callback = new URL(uri, window.location.href);
        if (callback.origin !== window.location.origin || callback.pathname !== '/api/auth/google/callback') {
          throw new Error('Google E2E callback must remain on the isolated application origin.');
        }
        document.cookie = fixture.cookie + '; Path=/; SameSite=Strict';
        const form = document.createElement('form');
        form.method = 'POST';
        form.action = callback.href;
        form.enctype = 'application/x-www-form-urlencoded';
        for (const [name, value] of Object.entries({
          credential: fixture.credential,
          g_csrf_token: fixture.csrfToken,
        })) {
          const input = document.createElement('input');
          input.type = 'hidden';
          input.name = name;
          input.value = value;
          form.append(input);
        }
        document.body.append(form);
        form.submit();
      });
      target.replaceChildren(button);
    };
    window.google = { accounts: { id: {
      initialize: (options) => { loginUri = options.login_uri; },
      renderButton: (target) => render(target, loginUri),
    } } };
    const declarativeConfig = document.getElementById('g_id_onload');
    const declarativeButton = document.querySelector('.g_id_signin');
    if (declarativeConfig && declarativeButton) {
      render(declarativeButton, declarativeConfig.dataset.login_uri);
    }
  })();`;
}

const activePageStubs = new WeakMap();

async function installGoogleIdentityStub(page, baseURL, name = 'doctor', csrfToken) {
  assertIsolatedBaseURL(baseURL);
  const fixture = buildGoogleCallbackFixture(baseURL, name, csrfToken);
  const existing = activePageStubs.get(page);
  if (existing) {
    existing.fixture = fixture;
    return fixture;
  }
  const entry = { fixture };
  activePageStubs.set(page, entry);
  await page.route(GOOGLE_GIS_SCRIPT, (route) => route.fulfill({
    status: 200,
    headers: { 'Cache-Control': 'no-store' },
    contentType: 'application/javascript; charset=utf-8',
    body: googleIdentityScript(entry.fixture),
  }));
  return fixture;
}

async function signInWithGoogle(page, baseURL, name = 'doctor') {
  const fixture = await installGoogleIdentityStub(page, baseURL, name);
  const origin = assertIsolatedBaseURL(baseURL).origin;
  const loginUrl = `${origin}/#login`;
  if (page.url() === loginUrl || page.url().startsWith(`${origin}/#`)) {
    await page.goto('about:blank', { waitUntil: 'domcontentloaded' });
  }
  await page.goto(loginUrl, { waitUntil: 'domcontentloaded' });
  const button = page.locator('#googleSignInMount [data-google-e2e-signin="true"]');
  await button.waitFor({ state: 'visible', timeout: 45000 });
  const callbackResponses = [];
  const captureCallback = (response) => {
    if (new URL(response.url()).pathname === '/api/auth/google/callback') {
      callbackResponses.push({
        status: response.status(),
        location: response.headers()['location'] || null,
      });
    }
  };
  page.on('response', captureCallback);
  await button.click();
  try {
    await page.waitForFunction(
      () => Boolean(document.querySelector('#accountMenu')) || location.hash.startsWith('#login?auth_error='),
      null,
      { timeout: 15000 },
    );
  } catch (error) {
    const pageText = await page.locator('body').innerText().catch(() => '');
    throw new Error(`Google fixture callback did not complete: ${JSON.stringify({
      url: page.url(), callbackResponses, pageText,
    })}`, { cause: error });
  } finally {
    page.off('response', captureCallback);
  }
  if (await page.evaluate(() => location.hash.startsWith('#login?auth_error='))) {
    throw new Error(`Isolated Google sign-in failed for configured fixture: ${name}.`);
  }
  await page.locator('#accountMenu').waitFor({ state: 'visible', timeout: 15000 });
  return fixture;
}

function fixtureBearerToken(server, name = 'doctor', { tokenVersion = 1, expiresInSeconds = 3600 } = {}) {
  const fixture = resolveGoogleFixture(name);
  const secret = server?.jwtSecret;
  if (typeof secret !== 'string' || Buffer.byteLength(secret, 'utf8') < 32) {
    throw new TypeError('The isolated server must provide its test-only JWT signing key.');
  }
  const issuedAt = Math.floor(Date.now() / 1000);
  const header = Buffer.from(JSON.stringify({ alg: 'HS256', typ: 'JWT' })).toString('base64url');
  const payload = Buffer.from(JSON.stringify({
    sub: fixture.username,
    uid: fixture.userId,
    token_version: tokenVersion,
    purpose: 'access',
    type: 'access',
    iat: issuedAt,
    exp: issuedAt + expiresInSeconds,
  })).toString('base64url');
  const signingInput = `${header}.${payload}`;
  const signature = createHmac('sha256', secret).update(signingInput).digest('base64url');
  return `${signingInput}.${signature}`;
}

module.exports = {
  GOOGLE_FIXTURES,
  assertIsolatedBaseURL,
  buildGoogleCallbackFixture,
  fixtureBearerToken,
  installGoogleIdentityStub,
  resolveGoogleFixture,
  signInWithGoogle,
};
