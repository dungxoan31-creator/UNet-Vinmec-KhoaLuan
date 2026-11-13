import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { chromium } from "playwright-core";

const css = fs.readFileSync(new URL("../frontend/css/workspace.css", import.meta.url), "utf8");
const chromePath = process.env.CHROME_PATH || [
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  path.join(process.env.LOCALAPPDATA || "", "ms-playwright/chromium-1248/chrome-win64/chrome.exe"),
  path.join(process.env.LOCALAPPDATA || "", "ms-playwright/chromium-1243/chrome-win64/chrome.exe"),
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
].find(candidate => fs.existsSync(candidate));

test("settled intake recovery controls are visually hidden when hidden is set", async t => {
  assert.ok(chromePath, "A local Chromium-compatible browser is required for the CSS behavior test.");
  const browser = await chromium.launch({ headless: true, executablePath: chromePath });
  t.after(() => browser.close());

  const page = await browser.newPage();
  await page.setContent('<div id="intakeRecovery" class="actions intake-recovery" hidden><button>Retry</button></div>');
  await page.addStyleTag({ content: css });

  const recovery = await page.locator("#intakeRecovery").evaluate(element => ({
    hidden: element.hidden,
    display: getComputedStyle(element).display,
    width: element.getBoundingClientRect().width,
    height: element.getBoundingClientRect().height,
  }));

  assert.equal(recovery.hidden, true);
  assert.equal(recovery.display, "none", `hidden recovery row remains rendered: ${JSON.stringify(recovery)}`);
  assert.equal(recovery.width, 0);
  assert.equal(recovery.height, 0);
});
