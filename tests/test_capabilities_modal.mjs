import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const rootDir = path.resolve(__dirname, "..");

test("frontend/app/navigation.js exposes capabilities modal trigger with accessible label", () => {
  const navCode = fs.readFileSync(path.join(rootDir, "frontend/app/navigation.js"), "utf8");

  // Verify import
  assert.match(
    navCode,
    /import\s*\{\s*showCapabilitiesModal\s*\}\s*from\s*"\.\/capabilities-modal\.js";/,
    "navigation.js must import showCapabilitiesModal"
  );

  // Verify trigger button presence in navigation
  assert.match(
    navCode,
    /id="capabilitiesTrigger"/,
    "navigation.js must contain #capabilitiesTrigger"
  );
  assert.match(
    navCode,
    /title="Năng lực AI & Trích dẫn khoa học"/,
    "capabilitiesTrigger must have title tooltip"
  );
  assert.match(
    navCode,
    /aria-label="Năng lực AI & Trích dẫn khoa học"/,
    "capabilitiesTrigger must have accessible aria-label"
  );

  // Verify click listener attached
  assert.match(
    navCode,
    /\$\("#capabilitiesTrigger"\)\?\.addEventListener\("click",\s*\(\)\s*=>\s*\{\s*showCapabilitiesModal\(\);?\s*\}\)/,
    "capabilitiesTrigger click listener must invoke showCapabilitiesModal()"
  );

  // Verify capabilities route handling
  assert.match(
    navCode,
    /route\s*===\s*"capabilities"/,
    "navigation.js must support capabilities hash route"
  );
});

test("frontend/css workspace stylesheets style .sidebar .sidebar-action properly", () => {
  const wsCss = fs.readFileSync(path.join(rootDir, "frontend/css/workspace.css"), "utf8");
  assert.match(wsCss, /\.sidebar\s+\.sidebar-action/, "workspace.css must style .sidebar .sidebar-action");

  const premiumCss = fs.readFileSync(path.join(rootDir, "frontend/css/workstation-premium.css"), "utf8");
  assert.match(premiumCss, /\.sidebar\s+\.sidebar-action/, "workstation-premium.css must style .sidebar .sidebar-action");
});
