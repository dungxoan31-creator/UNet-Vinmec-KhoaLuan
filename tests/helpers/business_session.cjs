const { randomBytes } = require('node:crypto');
const { assertIsolatedBaseURL, fixtureBearerToken } = require('./google_auth_e2e.cjs');

async function seedBusinessSession(context, server, actor) {
  const url = assertIsolatedBaseURL(server.base).origin;
  if (!server.runtime) throw new Error('An isolated browser runtime is required');
  const csrf = randomBytes(32).toString('base64url');
  await context.addCookies([
    { url, name: 'ova_access_token', value: fixtureBearerToken(server, actor), httpOnly: true, sameSite: 'Strict' },
    { url, name: 'ova_csrf_token', value: csrf, sameSite: 'Strict' },
  ]);
  return { 'X-CSRF-Token': csrf };
}

async function openBusinessSession(page, server, actor) {
  await seedBusinessSession(page.context(), server, actor);
  await page.goto(server.base + '/#dashboard');
  await page.locator('#page > *').first().waitFor();
}

module.exports = { openBusinessSession, seedBusinessSession };
