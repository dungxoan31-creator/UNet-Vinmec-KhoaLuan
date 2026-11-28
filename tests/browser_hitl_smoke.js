/* Browser smoke for the current modular workstation; never creates a case. */
const assert = require('node:assert/strict');
const { ensureSyntheticFixtures } = require('./helpers/synthetic_fixtures.cjs');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { signInWithGoogle } = require('./helpers/google_auth_e2e.cjs');

async function main() {
    const fixtures = ensureSyntheticFixtures();
    const leftImage = fixtures.left;
    const rightImage = fixtures.right;
    const server = await startIsolatedBrowser({ syntheticFixtureDir: fixtures.directory });
    const baseUrl = server.base;
    const browser = server.browser;
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const pageErrors = [];
    const consoleErrors = [];
    const blockedApiWrites = [];
    page.on('pageerror', error => pageErrors.push(error.message));
    page.on('console', message => {
        if (message.type() === 'error') consoleErrors.push(message.text());
    });
    await page.route('**/api/**', async route => {
        const request = route.request();
        const method = request.method();
        const pathname = new URL(request.url()).pathname;
        const allowedPosts = new Set([
            '/api/auth/google/callback',
            '/api/auth/logout',
            '/api/cases/search', // Read-only search uses POST for its filter payload.
            '/api/intake/extract-metadata', // Read-only metadata inspection uses POST for multipart file payload.
        ]);
        if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method) && !allowedPosts.has(pathname)) {
            blockedApiWrites.push(`${method} ${pathname}`);
            await route.abort('blockedbyclient');
            return;
        }
        await route.continue();
    });

    try {
        const healthResponse = await page.request.get(`${baseUrl}/api/health`);
        assert.equal(healthResponse.status(), 200);
        const health = await healthResponse.json();
        assert.equal(health.clinical_status, 'RESEARCH_USE_ONLY');
        assert.equal(health.capabilities.manual_review, true);

        await signInWithGoogle(page, baseUrl, 'doctor');
        await page.locator('#accountMenu').waitFor({ state: 'visible' });
        await page.locator('#page h1').getByText('Tổng quan').waitFor();

        await page.locator('a[href="#intake"]').first().click();
        await page.locator('#page [data-select="0"]').click();
        const intakeHint = page.locator('#intakeHint');
        await intakeHint.waitFor();
        assert.match(await intakeHint.textContent(), /chọn ít nhất/i);

        await page.locator('[data-file="L"]').setInputFiles(leftImage);
        await page.locator('#stage-L').getByText('Ảnh sẵn sàng').waitFor();
        assert.deepEqual(blockedApiWrites, [], 'One image without a contralateral status cannot start intake');

        await page.locator('[name="study-date"]').fill('');
        await page.locator('[data-file="R"]').setInputFiles(rightImage);
        await page.locator('#stage-R').getByText('Ảnh sẵn sàng').waitFor();
        for (const side of ['L', 'R']) {
            await page.locator(`#files-${side} [data-confirm-file]`).check();
        }
        await intakeHint.getByText(/ngày giờ khám hợp lệ/i).waitFor();

        const confirmations = page.locator('[data-confirm-file]');
        assert.equal(await confirmations.count(), 2);
        for (const checkbox of await confirmations.all()) {
            await checkbox.uncheck();
        }
        await page.locator('[name="study-date"]').fill('2026-10-01T08:30');
        assert.match(await intakeHint.textContent(), /chưa xác nhận/i);
        assert.deepEqual(blockedApiWrites, [], 'Unconfirmed image sides must prevent clinical API writes');

        await page.locator('#accountMenu').click();
        await page.locator('[data-action="logout"]').click();
        await page.locator('#googleSignInMount').waitFor();
        assert.equal(await page.evaluate(() => sessionStorage.getItem('ova.token')), null,
            'Logout clears the browser session token');
        assert.deepEqual(pageErrors, [], pageErrors.join('\n'));
        assert.deepEqual(consoleErrors, [], consoleErrors.join('\n'));

        console.log(JSON.stringify({
            status: 'PASS',
            flow: 'current modular workstation authentication and intake preflight',
            imageSource: 'artifacts/synthetic_fixtures/',
            researchUseOnly: true,
            bothImagesAndStudyDateRequired: true,
            blockedApiWrites: blockedApiWrites.length,
            logoutClearsSession: true,
            pageErrors: pageErrors.length,
            consoleErrors: consoleErrors.length,
        }));
    } finally {
        await server.close();
    }
}

main().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
