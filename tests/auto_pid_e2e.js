/* Verify that normal intake creates facility-directory records without inventing patient IDs. */
const assert = require('node:assert/strict');
const {startIsolatedBrowser} = require('./helpers/isolated_browser.cjs');
const {signInWithGoogle} = require('./helpers/google_auth_e2e.cjs');

(async () => {
  const server = await startIsolatedBrowser();
  try {
    const page = await server.browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await signInWithGoogle(page, server.base, 'doctor');
    await page.evaluate(() => {location.hash = '#intake';});
    await page.locator('.intake-patient-list').waitFor();
    assert.equal(await page.locator('[data-select]').count(), 0);
    assert.equal(await page.locator('[name=pid]').count(), 0);
    assert.equal(await page.locator('body').innerText().then(text => /100000001|900000001/.test(text)), false);
    await page.locator('[data-action="start-exam"]').click();
    await page.locator('#modal [data-action=add-patient]').click();
    await page.locator('#modal [name="display_name"]').waitFor();
    assert.equal(await page.locator('#modal [name=pid]').count(), 0);
    // Data minimization: collect only the required directory demographics.
    assert.equal(await page.locator('#modal [name=nationality], #modal [name=hometown]').count(), 0);
    for (const name of ['phone', 'national_id', 'birth_date']) {
      assert.equal(await page.locator(`#modal [name=${name}]`).count(), 1, name);
      assert.equal(await page.locator(`#modal [name=${name}]`).evaluate(input => input.required), true, name);
    }
    assert.equal(await page.locator('#modal [name=national_id]').inputValue(), '',
      'A CCCD is never prefilled; only its protected hash is stored.');
    assert.equal(errors.length, 0, errors.join('\n'));
    console.log('PASS: empty facility directory, no fake PID, required demographics, and no additional identity fields.');
  } finally {await server.close();}
})().catch(error => {console.error(error.stack || error); process.exitCode = 1;});
