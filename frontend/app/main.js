import { applyBrandIdentity } from "./branding.js";
applyBrandIdentity();
import { restoreSession, sessionMonitor } from "./auth.js?v=20261113-google-button";
import { bindGlobal, navigate } from "./navigation.js?v=20261123-retired-workflows";
import { nextCase } from "./workflow.js";
import { currentViewer } from "./viewer.js?v=20261123-retired-workflows";
window.addEventListener("ova:next-case", (e) => nextCase(e.detail));
import { state } from "./state.js";
import { request } from "./api.js";
import { updateEnvironmentNotices } from "./environment-notices.js?v=20261113-environment-check-v2";
document.querySelector(".skip-link").addEventListener("click", (e) => {
  e.preventDefault();
  document.querySelector("#main")?.focus();
});
window.addEventListener("online", () => {
  if (
    state.pendingReview?.userId === state.user?.id &&
    state.pendingReview?.caseId === state.case?.study_id
  )
    currentViewer()?.retryPendingReview?.();
});
bindGlobal();
updateEnvironmentNotices(true);
try {
  const health = await request("/api/health", { signal: null, timeoutMs: 5000 });
  if (health?.capabilities) {
    state.capabilities = { ...state.capabilities, ...health.capabilities };
  }
  updateEnvironmentNotices();
} catch {
  // Keep safety gates closed, but end the pending notice on failure or timeout.
} finally {
  updateEnvironmentNotices();
}
await restoreSession();
updateEnvironmentNotices();
await navigate();
sessionMonitor();
