import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import test from "node:test";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const helperPath = fileURLToPath(new URL("./helpers/google_auth_e2e.cjs", import.meta.url));

function loadGoogleAuthHelper() {
  assert.ok(existsSync(helperPath), "the isolated Google authentication helper must exist");
  return require(helperPath);
}

test("Google callback fixture matches the GIS CSRF cookie and body values", () => {
  const { buildGoogleCallbackFixture } = loadGoogleAuthHelper();
  const fixture = buildGoogleCallbackFixture(
    "http://127.0.0.1:49152",
    "doctor",
    "isolated-csrf-token",
  );

  assert.equal(fixture.cookie, "g_csrf_token=isolated-csrf-token");
  assert.equal(fixture.form.g_csrf_token, "isolated-csrf-token");
  assert.equal(fixture.form.credential, "e2e-fixture:doctor");
  assert.equal(fixture.callbackUrl, "http://127.0.0.1:49152/api/auth/google/callback");
});

test("Google E2E helper only selects configured fixture subjects", () => {
  const { resolveGoogleFixture } = loadGoogleAuthHelper();

  assert.equal(resolveGoogleFixture("doctor").subject, "e2e-doctor-subject");
  assert.equal(resolveGoogleFixture("admin").subject, "e2e-admin-subject");
  assert.throws(() => resolveGoogleFixture("unconfigured"), /configured Google fixture/i);
});

test("Google E2E helper rejects non-loopback application URLs", () => {
  const { assertIsolatedBaseURL } = loadGoogleAuthHelper();

  assert.equal(assertIsolatedBaseURL("http://127.0.0.1:49152").hostname, "127.0.0.1");
  assert.throws(() => assertIsolatedBaseURL("https://app.example.com"), /isolated loopback/i);
  assert.throws(() => assertIsolatedBaseURL("http://127.0.0.1.example.com:49152"), /isolated loopback/i);
});
