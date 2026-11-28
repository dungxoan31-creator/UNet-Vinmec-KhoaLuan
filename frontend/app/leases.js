import { state } from "./state.js";
import { cookieSessionHeaders, request } from "./api.js";
let tabId = (() => {
  try {
    let id = sessionStorage.getItem("ova.tab_id");
    if (!id) {
      id = crypto.randomUUID();
      sessionStorage.setItem("ova.tab_id", id);
    }
    return id;
  } catch {
    return crypto.randomUUID();
  }
})();
const pageInstanceId = (() => {
  const key = "ova.page_instance_id";
  const navigation = performance.getEntriesByType?.("navigation")?.[0]?.type;
  try {
    const prior = sessionStorage.getItem(key);
    if (prior && navigation === "reload") return prior;
    const id = crypto.randomUUID();
    sessionStorage.setItem(key, id);
    return id;
  } catch {
    return crypto.randomUUID();
  }
})();
const reloadGraceMs = 10000;
const MAX_CONSECUTIVE_RENEW_FAILURES = 2;
const pendingReleases = new Map();

// sessionStorage survives reloads and may also be cloned when a tab is duplicated.
// The page instance id and local lease record distinguish those live documents.

const read = (key) => {
  try {
    return JSON.parse(localStorage.getItem(key));
  } catch {
    return null;
  }
};
const heldByAnotherPage = (banGhi) =>
  Boolean(
    banGhi &&
      banGhi.expires_at > Date.now() + reloadGraceMs &&
      (banGhi.tab_id !== tabId || banGhi.instance_id !== pageInstanceId),
  );
// A cross-tab guard supplements a server lease; it cannot protect other devices.
export async function acquireLease(maCaBenh, onLost) {
  if (pendingReleases.has(maCaBenh)) await pendingReleases.get(maCaBenh);
  const key = "ova.lease." + "live." + maCaBenh,
    existing = read(key);
  if (heldByAnotherPage(existing))
    return {
      editable: false,
      label: "Ca đang mở ở cửa sổ/thiết bị khác của bạn",
      release: () => {},
    };
  const session = {
      user: state.user?.id,
      version: state.sessionVersion,
    },
    remote = state.capabilities.case_leases === true;
  let serverLease = null,
    stopped = false,
    timer,
    renewing = false,
    consecutiveRenewFailures = 0;
  const current = () =>
    session.user === state.user?.id && session.version === state.sessionVersion;
  if (remote) {
    let priorToken = null;
    try {
      priorToken = sessionStorage.getItem("ova.server-lease." + maCaBenh);
    } catch {}
    let phanHoi;
    try {
      phanHoi = await request(
        "/api/workspace/cases/" + encodeURIComponent(maCaBenh) + "/lease",
        {
          method: "POST",
          body: {
            tab_id: tabId,
            page_instance_id: pageInstanceId,
            ...(priorToken ? { lease_token: priorToken } : {}),
          },
        },
      );
      // A stored token can have expired while the page was closed. A fresh
      // acquire is separate from renewal and remains subject to server exclusivity.
      if (!phanHoi.granted && priorToken && current()) {
        try { sessionStorage.removeItem("ova.server-lease." + maCaBenh); } catch {}
        phanHoi = await request(
          "/api/workspace/cases/" + encodeURIComponent(maCaBenh) + "/lease",
          { method: "POST", body: { tab_id: tabId, page_instance_id: pageInstanceId } },
        );
      }
    } catch {
      onLost("Máy chủ chưa xác nhận quyền chỉnh sửa; phiên này chỉ xem.");
      return {
        editable: false,
        label: "Không thể xác nhận quyền chỉnh sửa với máy chủ.",
        release: () => {},
      };
    }
    if (!phanHoi.granted)
      return {
        editable: false,
        label: phanHoi.owner_is_self
          ? "Ca đang mở ở cửa sổ/thiết bị khác của bạn"
          : "Ca đang được người khác chỉnh. Phiên này chỉ xem.",
        release: () => {},
      };
    serverLease = phanHoi;
    try {
      sessionStorage.setItem("ova.server-lease." + maCaBenh, phanHoi.lease_token);
    } catch {}
  }
  function lose() {
    if (stopped) return;
    stopped = true;
    clearInterval(timer);
    onLost(
      "Mất quyền giữ phiên chỉnh sửa. Bản nháp được giữ; chuyển sang chỉ xem.",
    );
  }
  function write() {
    const other = read(key);
    if (heldByAnotherPage(other)) {
      lose();
      return;
    }
    try {
      localStorage.setItem(
        key,
        JSON.stringify({
          tab_id: tabId,
          instance_id: pageInstanceId,
          owner: session.user,
          expires_at: Date.now() + 45000,
        }),
      );
    } catch {
      lose();
    }
  }
  const storage = (e) => {
    if (e.key === key) {
      const other = read(key);
      if (heldByAnotherPage(other)) lose();
    }
  };
  const onPageHide = () => {
    try {
      const cur = read(key);
      if (cur && cur.tab_id === tabId && cur.instance_id === pageInstanceId) {
        cur.expires_at = Date.now() + 5000;
        localStorage.setItem(key, JSON.stringify(cur));
      }
    } catch {}
  };
  const onPageShow = () => {
    const other = read(key);
    if (heldByAnotherPage(other)) lose();
  };
  window.addEventListener("pagehide", onPageHide);
  window.addEventListener("pageshow", onPageShow);

  write();
  window.addEventListener("storage", storage);
  timer = setInterval(async () => {
    if (stopped || renewing) return;
    if (!current()) {
      lose();
      return;
    }
    renewing = true;
    try {
    if (remote)
      try {
        const next = await request(
          "/api/workspace/cases/" + encodeURIComponent(maCaBenh) + "/lease",
          {
            method: "POST",
            body: {
              lease_token: serverLease.lease_token,
              tab_id: tabId,
              page_instance_id: pageInstanceId,
            },
          },
        );
        if (stopped || !current()) return;
        if (!next.granted) {
          lose();
          return;
        }
        consecutiveRenewFailures = 0;
        serverLease = { ...next, expected_review_revision: serverLease.expected_review_revision };
        try {
          sessionStorage.setItem("ova.server-lease." + maCaBenh, next.lease_token);
        } catch {}
      } catch {
        consecutiveRenewFailures += 1;
        if (consecutiveRenewFailures >= MAX_CONSECUTIVE_RENEW_FAILURES) {
          lose();
          return;
        }
      }
    if (!stopped && current()) write();
    } finally {
      renewing = false;
    }
  }, 15000);
  function release() {
    if (pendingReleases.has(maCaBenh)) return pendingReleases.get(maCaBenh);
    stopped = true;
    clearInterval(timer);
    window.removeEventListener("storage", storage);
    window.removeEventListener("pagehide", onPageHide);
    window.removeEventListener("pageshow", onPageShow);
    const currentLease = read(key);
    if (
      currentLease?.tab_id === tabId &&
      currentLease?.instance_id === pageInstanceId
    )
      localStorage.removeItem(key);
    if (remote && serverLease) {
      const releaseRequest = fetch("/api/workspace/cases/" + encodeURIComponent(maCaBenh) + "/lease", {
        method: "DELETE",
        headers: {
          ...cookieSessionHeaders("DELETE"),
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          lease_token: serverLease.lease_token,
          page_instance_id: pageInstanceId,
        }),
        keepalive: true,
        signal: AbortSignal.timeout(10000),
      }).then(response => {
        if (!response.ok) return;
        const key = "ova.server-lease." + maCaBenh;
        if (sessionStorage.getItem(key) === serverLease.lease_token)
          sessionStorage.removeItem(key);
      }).catch(() => {}).finally(() => pendingReleases.delete(maCaBenh));
      pendingReleases.set(maCaBenh, releaseRequest);
      return releaseRequest;
    }
  }
  function handoff() {
    stopped = true;
    clearInterval(timer);
    window.removeEventListener("storage", storage);
    window.removeEventListener("pagehide", onPageHide);
    window.removeEventListener("pageshow", onPageShow);
  }
  return {
    editable: !stopped,
    leaseToken: () => serverLease?.lease_token ?? null,
    expectedRevision: () => Number.isInteger(serverLease?.expected_review_revision)
      ? serverLease.expected_review_revision
      : null,
    acknowledgeRevision: (revision) => {
      if (!serverLease || !Number.isInteger(revision) || revision < 0) return false;
      serverLease = { ...serverLease, expected_review_revision: revision };
      return true;
    },
    pageInstanceId,
    label: "",
    handoff,
    release,
  };
}
