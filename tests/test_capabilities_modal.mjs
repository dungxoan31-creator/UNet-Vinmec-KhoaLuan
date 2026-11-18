import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const thuMucGoc = path.resolve(__dirname, "..");

test("navigation omits capabilities and evaluation menu entries while preserving direct routes", () => {
  const navCode = fs.readFileSync(path.join(thuMucGoc, "frontend/app/navigation.js"), "utf8");

  // Verify import
  assert.match(
    navCode,
    /import\s*\{\s*showCapabilitiesModal\s*\}\s*from\s*"\.\/capabilities-modal\.js";/,
    "navigation.js must import showCapabilitiesModal"
  );

  assert.doesNotMatch(navCode, /capabilitiesTrigger/);
  const menuRoutes = navCode.match(/const routes = \{([\s\S]*?)\};/)[1];
  assert.doesNotMatch(menuRoutes, /evaluation\s*:/);
  assert.match(navCode, /renderEvaluation\(root\)/);

  // Verify capabilities route handling
  assert.match(
    navCode,
    /route\s*===\s*"capabilities"/,
    "navigation.js must support capabilities hash route"
  );
});

test("frontend/css workspace stylesheets style .sidebar .sidebar-action properly", () => {
  const wsCss = fs.readFileSync(path.join(thuMucGoc, "frontend/css/workspace.css"), "utf8");
  assert.match(wsCss, /\.sidebar\s+\.sidebar-action/, "workspace.css must style .sidebar .sidebar-action");

  const premiumCss = fs.readFileSync(path.join(thuMucGoc, "frontend/css/workstation-premium.css"), "utf8");
  assert.match(premiumCss, /\.sidebar\s+\.sidebar-action/, "workstation-premium.css must style .sidebar .sidebar-action");
});
