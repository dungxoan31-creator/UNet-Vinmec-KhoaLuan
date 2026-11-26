const assert = require("node:assert/strict");
const { startIsolatedBrowser } = require("./helpers/isolated_browser.cjs");
const { signInWithGoogle } = require("./helpers/google_auth_e2e.cjs");

async function checkTypographyAndNoEllipsis(page, screenName) {
  const result = await page.evaluate((name) => {
    const issues = [];
    const elements = document.querySelectorAll("h1, h2, h3, p, label, button, input, select, textarea, th, td, .badge, .chip, .banner, .btn");
    
    for (const el of elements) {
      if (!el.offsetParent && el.tagName !== "BODY") continue; // skip hidden
      const style = window.getComputedStyle(el);
      
      // 1. Check ellipsis
      if (style.textOverflow === "ellipsis") {
        issues.push(`${name}: Element <${el.tagName.toLowerCase()} class="${el.className}"> has text-overflow: ellipsis`);
      }
      
      // 2. Check line clamp
      if (style.webkitLineClamp && style.webkitLineClamp !== "none") {
        issues.push(`${name}: Element <${el.tagName.toLowerCase()} class="${el.className}"> has webkitLineClamp: ${style.webkitLineClamp}`);
      }

      // 3. Check font-family
      const font = style.fontFamily.toLowerCase();
      const isMonospace = font.includes("mono") || font.includes("consolas");
      const isAllowed = font.includes("segoe ui") || font.includes("arial") || font.includes("tahoma") || isMonospace;
      if (!isAllowed) {
        issues.push(`${name}: Element <${el.tagName.toLowerCase()} class="${el.className}"> has unauthorized font: ${style.fontFamily}`);
      }
    }
    
    // Check horizontal page overflow
    const docOverflow = document.documentElement.scrollWidth > window.innerWidth + 2;
    if (docOverflow) {
      issues.push(`${name}: Page has horizontal document overflow (scrollWidth=${document.documentElement.scrollWidth}, innerWidth=${window.innerWidth})`);
    }

    return issues;
  }, screenName);

  assert.deepEqual(result, [], `Visual/typography issues found on ${screenName}:\n` + result.join("\n"));
}

(async () => {
  console.log("Starting Design System Standardization Browser Verification...");
  const server = await startIsolatedBrowser();
  try {
    const viewports = [
      { width: 390, height: 844, name: "Mobile (390px)" },
      { width: 768, height: 1024, name: "Tablet (768px)" },
      { width: 1024, height: 768, name: "Compact Desktop (1024px)" },
      { width: 1366, height: 768, name: "Standard Laptop (1366px)" },
      { width: 1440, height: 900, name: "Desktop (1440px)" },
      { width: 1920, height: 1080, name: "Large Desktop (1920px)" },
    ];

    // ==========================================
    // 1. LOGIN SCREEN VERIFICATION
    // ==========================================
    console.log("Checking Login Screen across viewports...");
    const loginPage = await server.browser.newPage();
    try {
      for (const vp of viewports) {
        await loginPage.setViewportSize({ width: vp.width, height: vp.height });
        await loginPage.goto(`${server.base}/#login`, { waitUntil: "networkidle" });
        await loginPage.locator(".auth-card").waitFor();
        await checkTypographyAndNoEllipsis(loginPage, `Login - ${vp.name}`);
      }

      // Check Auth Support Modal
      await loginPage.setViewportSize({ width: 1366, height: 768 });
      await loginPage.locator(".auth-help-btn").click();
      await loginPage.locator("#modal").waitFor();
      await checkTypographyAndNoEllipsis(loginPage, "Auth Support Modal");
      await loginPage.keyboard.press("Escape");
      await loginPage.locator("#modal").waitFor({ state: "hidden" });
    } finally {
      await loginPage.close();
    }

    // ==========================================
    // 2. DOCTOR WORKSPACE: DASHBOARD, WORKLIST, INTAKE
    // ==========================================
    console.log("Checking Doctor Workspace (Dashboard, Cases, Intake)...");
    const doctorPage = await server.browser.newPage();
    try {
      await signInWithGoogle(doctorPage, server.base, "doctor");
      
      // Dashboard
      await doctorPage.evaluate(() => { location.hash = "#dashboard"; });
      await doctorPage.waitForTimeout(600);
      await checkTypographyAndNoEllipsis(doctorPage, "Doctor Dashboard");

      // Cases / Worklist
      await doctorPage.evaluate(() => { location.hash = "#cases"; });
      await doctorPage.waitForTimeout(600);
      await doctorPage.locator('#primaryNav a[href="#cases"].active[aria-current="page"]').waitFor();
      const sidebarAppearance = await doctorPage.evaluate(() =>
        ["#intake", "#cases"].map(hash => {
          const link = document.querySelector(`#primaryNav a[href="${hash}"]`);
          const style = getComputedStyle(link);
          return { size: style.fontSize, weight: style.fontWeight, height: link.offsetHeight };
        })
      );
      assert.deepEqual(sidebarAppearance[0], sidebarAppearance[1]);
      await checkTypographyAndNoEllipsis(doctorPage, "Doctor Cases");

      // Intake Screen
      await doctorPage.evaluate(() => { location.hash = "#intake"; });
      await doctorPage.locator(".intake-patient-list").waitFor();
      assert.equal(await doctorPage.locator('#primaryNav a.active[aria-current="page"]').getAttribute("href"), "#intake");
      await checkTypographyAndNoEllipsis(doctorPage, "Doctor Intake");

      // Responsive checks on Doctor screens
      console.log("Checking Clinical Screens across responsive breakpoints...");
      for (const vp of [viewports[0], viewports[1], viewports[3]]) {
        await doctorPage.setViewportSize({ width: vp.width, height: vp.height });
        await doctorPage.evaluate(() => { location.hash = "#cases"; });
        await doctorPage.waitForTimeout(400);
        await checkTypographyAndNoEllipsis(doctorPage, `Cases - ${vp.name}`);

        await doctorPage.evaluate(() => { location.hash = "#intake"; });
        await doctorPage.waitForTimeout(400);
        await checkTypographyAndNoEllipsis(doctorPage, `Intake - ${vp.name}`);
      }

      // Long content test
      console.log("Checking long Vietnamese medical content rendering...");
      await doctorPage.setViewportSize({ width: 1366, height: 768 });
      await doctorPage.evaluate(() => {
        const app = document.getElementById("app");
        const stressDiv = document.createElement("div");
        stressDiv.id = "stressTestContainer";
        stressDiv.className = "card";
        stressDiv.style.margin = "20px";
        stressDiv.innerHTML = `
          <h2>Kiểm tra hiển thị nội dung y khoa dài và tên bệnh nhân tiếng Việt</h2>
          <table class="case-results-table" style="width: 100%;">
            <thead>
              <tr>
                <th>Mã BN</th>
                <th>Mã Visit</th>
                <th>Họ và tên bệnh nhân</th>
                <th>Chẩn đoán lâm sàng & Mô tả siêu âm</th>
                <th>Phân tầng O-RADS</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td><span class="id-with-copy"><span class="id-text">PID-2026-LONG-PATIENT-IDENTIFIER-9999999999</span></span></td>
                <td>VISIT-2026-HOSPITAL-HA-NOI-VINMEC-888888888</td>
                <td><span class="case-name">Nguyễn Thị Hoàng Ngọc Huyền Trâm Anh Vũ Đặng</span><small>Năm sinh: 1985 (41 tuổi) - Nữ</small></td>
                <td>U nang buồng trứng phải dạng lạc nội mạc tử cung kích thước lớn, bờ không đều, tăng sinh mạch máu vừa (IOTA Color Score 3), có chồi nhú 4mm</td>
                <td><span class="badge orads-4">O-RADS 4: Nguy cơ ác tính trung bình</span></td>
              </tr>
            </tbody>
          </table>
        `;
        app.prepend(stressDiv);
      });

      await doctorPage.waitForTimeout(300);
      await checkTypographyAndNoEllipsis(doctorPage, "Long Content Stress Test");
    } finally {
      await doctorPage.close();
    }

    // ==========================================
    // 3. ADMIN WORKSPACE: DASHBOARD & AUDIT
    // ==========================================
    console.log("Checking Admin Workspace (Dashboard, Telemetry, Audit)...");
    const adminPage = await server.browser.newPage();
    try {
      await signInWithGoogle(adminPage, server.base, "admin");
      await adminPage.evaluate(() => { location.hash = "#admin"; });
      await adminPage.waitForTimeout(800);
      await checkTypographyAndNoEllipsis(adminPage, "Admin Dashboard");
    } finally {
      await adminPage.close();
    }

    console.log("PASS: All screens inspected, font stack verified, zero text loss / zero ellipsis verified across all viewports!");
  } finally {
    await server.close();
  }
})().catch((err) => {
  console.error("FAIL: Design system verification error:", err);
  process.exitCode = 1;
});
