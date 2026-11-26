import { encode, decode } from "./coordinates.js";
import { matchesSubmittedReview } from "./review-content.js";
import { toast } from "./ui.js";
const read = (key, fallback) => {
  try {
    return typeof localStorage !== "undefined"
      ? (JSON.parse(localStorage.getItem(key)) ?? fallback)
      : fallback;
  } catch {
    return fallback;
  }
};
export const autofillState = {
  fields: {
    pid: { value: "", source: "manual", confidence: 1.0, confirmed: false, updatedAt: null },
    studyDate: { value: "", source: "manual", confidence: 1.0, confirmed: false, updatedAt: null },
    patientAge: { value: "", source: "manual", confidence: 1.0, confirmed: false, updatedAt: null },
    laterality: { value: "", source: "manual", confidence: 1.0, confirmed: false, updatedAt: null },
    pixelSpacing: { value: null, source: "manual", confidence: 1.0, confirmed: false, updatedAt: null },
    deviceVendor: { value: "", source: "manual", confidence: 1.0, confirmed: false, updatedAt: null },
  },
  set(field, value, nguon = "manual", doTinCay = 1.0) {
    if (!this.fields[field]) {
      this.fields[field] = { value: null, source: "manual", confidence: 1.0, confirmed: false, updatedAt: null };
    }
    this.fields[field].value = value;
    this.fields[field].source = nguon;
    this.fields[field].confidence = Number(doTinCay);
    this.fields[field].confirmed = (nguon === "user" || nguon === "manual");
    this.fields[field].updatedAt = Date.now();
  },
  confirm(field) {
    if (this.fields[field]) {
      this.fields[field].confirmed = true;
    }
  },
  get(field) {
    return this.fields[field]?.value ?? null;
  },
  provenance(field) {
    return this.fields[field] ?? null;
  },
  reset() {
    for (const key of Object.keys(this.fields)) {
      this.fields[key] = { value: "", source: "manual", confidence: 1.0, confirmed: false, updatedAt: null };
    }
  },
};

export const viewState = {
  activeSide: "L",
  brushSize: 15,
  activeTool: "brush",
  zoom: 1.0,
  panX: 0,
  panY: 0,
  overlayOpacity: 0.45,
  showUncertainty: false,
  showMorphology: true,
  reset() {
    this.zoom = 1.0;
    this.panX = 0;
    this.panY = 0;
  },
};

export const caseState = {
  get activeCase() {
    return state.case;
  },
  set activeCase(val) {
    state.case = val;
  },
  get isDirty() {
    return state.dirty;
  },
  set isDirty(val) {
    state.dirty = val;
  },
  get session() {
    return state.hitl_session;
  },
  set session(val) {
    state.hitl_session = val;
  },
};

export const state = {
  user: null,
  sessionVersion: 0,
  pendingVerificationEmail: "",
  route: "",
  contextSelection: null,
  online: typeof navigator !== "undefined" ? navigator.onLine : true,
  case: null,
  hitl_session: null,
  side: "L",
  dirty: false,
  unattributedMaskDraft: false,
  busy: false,
  pendingReviewTelemetryAck: null,
  controller: null,
  capabilities: {},
  preferences: {
    theme: "system",
    language: "vi",
    layout: "single",
    ...read("ova.preferences", {}),
  },
  notifications: [],
  cleanup: () => {},
  autofillState,
  viewState,
  caseState,
};
export function setBusy(value) {
  const busy = Boolean(value);
  if (state.busy === busy) return;
  state.busy = busy;
  if (typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
    const BusyEvent = window.Event || globalThis.Event;
    if (typeof BusyEvent === "function")
      window.dispatchEvent(new BusyEvent("ova:busy-changed"));
  }
}
export const roleLabels = {
  DOCTOR: "Bác sĩ",
  ADMIN: "Quản trị viên",
};
export const userRoles = (nguoiDung = state.user) => {
  const assigned = Array.isArray(nguoiDung?.roles) ? nguoiDung.roles : [nguoiDung?.role];
  return Object.keys(roleLabels).filter((value) => assigned.includes(value));
};
export const hasRole = (name, nguoiDung = state.user) => userRoles(nguoiDung).includes(name);
export const role = (nguoiDung = state.user) =>
  hasRole("ADMIN", nguoiDung) ? roleLabels.ADMIN : hasRole("DOCTOR", nguoiDung) ? roleLabels.DOCTOR : null;
const contextStorageKey = (maNguoiDung) => `ova.context.${encodeURIComponent(String(maNguoiDung))}`;
const danhSachVaiTroNguCanh = { doctor: "DOCTOR", admin: "ADMIN" };
const danhSachNhanNguCanh = { doctor: "Bác sĩ", admin: "Quản trị" };
export const availableContexts = (nguoiDung = state.user) =>
  ["doctor", "admin"].filter((context) => hasRole(danhSachVaiTroNguCanh[context], nguoiDung));
export function activeContext(nguoiDung = state.user) {
  const contexts = availableContexts(nguoiDung);
  const maNguoiDung = nguoiDung?.id == null ? null : String(nguoiDung.id);
  let stored;
  if (maNguoiDung) {
    try { stored = localStorage.getItem(contextStorageKey(maNguoiDung)); } catch {}
  }
  if (!contexts.length) {
    if (maNguoiDung && stored != null) {
      try { localStorage.removeItem(contextStorageKey(maNguoiDung)); } catch {}
    }
    if (state.contextSelection?.userId === maNguoiDung) state.contextSelection = null;
    return null;
  }
  if (contexts.length === 1) {
    if (maNguoiDung && stored != null && !contexts.includes(stored)) {
      try { localStorage.removeItem(contextStorageKey(maNguoiDung)); } catch {}
    }
    if (state.contextSelection?.userId === maNguoiDung &&
        !contexts.includes(state.contextSelection.context))
      state.contextSelection = null;
    return contexts[0];
  }

  if (maNguoiDung && state.contextSelection?.userId === maNguoiDung &&
      contexts.includes(state.contextSelection.context))
    return state.contextSelection.context;

  if (maNguoiDung) {
    if (contexts.includes(stored)) {
      state.contextSelection = { userId: maNguoiDung, context: stored };
      return stored;
    }
    if (stored != null) {
      try { localStorage.removeItem(contextStorageKey(maNguoiDung)); } catch {}
    }
  }

  state.contextSelection = maNguoiDung ? { userId: maNguoiDung, context: "doctor" } : null;
  return "doctor";
}
export const nhanNguCanh = (nguoiDung = state.user) => danhSachNhanNguCanh[activeContext(nguoiDung)] || null;
export function datNguCanhDangHoatDong(context, nguoiDung = state.user) {
  const contexts = availableContexts(nguoiDung);
  if (contexts.length < 2 || !contexts.includes(context)) return false;
  const maNguoiDung = nguoiDung?.id == null ? null : String(nguoiDung.id);
  state.contextSelection = maNguoiDung ? { userId: maNguoiDung, context } : null;
  if (maNguoiDung) {
    try { localStorage.setItem(contextStorageKey(maNguoiDung), context); } catch {}
  }
  return true;
}
export const permissions = {
  DOCTOR: [
    "dashboard",
    "intake",
    "cases",
    "viewer",
    "case",
    "report",
    "notifications",
  ],
  ADMIN: ["admin"],
  SHARED: ["profile", "preferences", "help"],
};
export const can = (route) => {
  if (!userRoles().length) return false;
  if (permissions.SHARED.includes(route)) return true;
  if (["case", "viewer", "report"].includes(route)) return hasRole("DOCTOR");
  const context = activeContext();
  return permissions[context === "doctor" ? "DOCTOR" : "ADMIN"]?.includes(route) ?? false;
};
export function preferences(value) {
  Object.assign(state.preferences, value);
  localStorage.setItem("ova.preferences", JSON.stringify(state.preferences));
}
export function draftKey(id) {
  return `ova.draft.live.${state.user?.id}.${id}`;
}
export function maskDraftKey(studyId, sideOrImageId, maNguoiDung = state.user?.id) {
  if (maNguoiDung == null || studyId == null || sideOrImageId == null) return null;
  return `draft_mask_v2:${JSON.stringify([String(maNguoiDung), String(studyId), String(sideOrImageId)])}`;
}
function removeCaseMaskDrafts(banGhiCaBenh) {
  const maNguoiDung = state.user?.id;
  if (maNguoiDung == null || !banGhiCaBenh?.study_id) return;
  const identifiers = new Set(["L", "R"]);
  for (const anh of banGhiCaBenh.images || []) if (anh?.image_id) identifiers.add(anh.image_id);
  for (const identifier of identifiers) localStorage.removeItem(maskDraftKey(banGhiCaBenh.study_id, identifier, maNguoiDung));
}
function caseMaskDraftSnapshots(banGhiCaBenh) {
  const identifiers = new Set(["L", "R"]);
  for (const anh of banGhiCaBenh.images || []) if (anh?.image_id) identifiers.add(anh.image_id);
  const snapshots = [];
  for (const identifier of identifiers) {
    const key = maskDraftKey(banGhiCaBenh.study_id, identifier);
    const raw = localStorage.getItem(key);
    if (raw == null) continue;
    let draft;
    try { draft = JSON.parse(raw); } catch { draft = null; }
    snapshots.push({ key, raw, draft });
  }
  return snapshots;
}
function archiveDraftConflict(banGhiCaBenh, draft) {
  const prefix = draftKey(banGhiCaBenh.study_id) + ".conflict." + Date.now();
  let key = prefix, suffix = 0;
  while (localStorage.getItem(key) !== null) key = prefix + "." + ++suffix;
  localStorage.setItem(key, JSON.stringify(draft));
  return key;
}
function hasUnattributedMaskDraft(banGhiCaBenh) {
  const identifiers = new Set(["L", "R"]);
  for (const anh of banGhiCaBenh.images || []) if (anh?.image_id) identifiers.add(anh.image_id);
  for (const identifier of identifiers) {
    try {
      if (localStorage.getItem(`draft_mask_${banGhiCaBenh.study_id}_${identifier}`) !== null) return true;
    } catch {
      if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent("ova:storage-error"));
      return false;
    }
  }
  return false;
}
function danhSachCaliperHopLeThuCong(value, anh) {
  if (!Array.isArray(value) || value.length > 2) return false;
  const danhSachNhan = new Set();
  const chieuRong = anh.width || anh.dimensions?.[0] || 512;
  const chieuCao = anh.height || anh.dimensions?.[1] || 512;
  for (const caliper of value) {
    if (!caliper || !["D1", "D2"].includes(caliper.label) || danhSachNhan.has(caliper.label) ||
        (caliper.coordinate_space != null && caliper.coordinate_space !== "decoded-source-image") ||
        !Array.isArray(caliper.points) || caliper.points.length !== 2 ||
        caliper.points.some(point => !Array.isArray(point) || point.length !== 2 ||
          point.some((coordinate, axis) => !Number.isFinite(coordinate) || coordinate < 0 || coordinate >= (axis === 0 ? chieuRong : chieuCao))))
      return false;
    const [a, b] = caliper.points;
    if (Math.hypot(b[0] - a[0], b[1] - a[1]) < 1) return false;
    danhSachNhan.add(caliper.label);
  }
  return true;
}
export function saveMaskDraft(banGhiCaBenh, anh) {
  const side = anh?.laterality;
  const maNguoiDung = state.user?.id;
  if (
    maNguoiDung == null ||
    !banGhiCaBenh?.study_id ||
    !anh?.image_id ||
    !["L", "R"].includes(side) ||
    !(anh.mask instanceof Uint8Array) ||
    anh.mask.length !== 512 * 512 ||
    state.draftConflict?.caseId === banGhiCaBenh.study_id
  ) return false;
  try {
    const key = maskDraftKey(banGhiCaBenh.study_id, anh.image_id, maNguoiDung);
    if (!key) return false;
    localStorage.setItem(
      key,
      JSON.stringify({
        schema_version: 2,
        study_id: banGhiCaBenh.study_id,
        image_id: anh.image_id,
        side,
        base_version: banGhiCaBenh.version ?? null,
        base_review_id: anh.review?.review_id ?? null,
        saved_at: Date.now(),
        mask_rle: encode(anh.mask),
      }),
    );
    return true;
  } catch {
    window.dispatchEvent(new CustomEvent("ova:storage-error"));
    return false;
  }
}
export function restoreMaskDrafts(banGhiCaBenh) {
  state.unattributedMaskDraft = false;
  if (
    state.user?.id == null ||
    !banGhiCaBenh?.study_id ||
    !Array.isArray(banGhiCaBenh.images)
  ) return [];
  state.unattributedMaskDraft = hasUnattributedMaskDraft(banGhiCaBenh);
  const pending = [];
  const restored = [];
  let maskConflict = false;
  for (const anh of banGhiCaBenh.images) {
    const side = anh?.laterality;
    if (!anh?.image_id || !["L", "R"].includes(side)) continue;
    try {
      const sideImages = banGhiCaBenh.images.filter((candidate) => candidate?.laterality === side);
      const imageKey = maskDraftKey(banGhiCaBenh.study_id, anh.image_id);
      const legacyKey = sideImages.length === 1 ? maskDraftKey(banGhiCaBenh.study_id, side) : null;
      const raw = localStorage.getItem(imageKey) ?? (legacyKey ? localStorage.getItem(legacyKey) : null);
      if (!raw) continue;
      const draft = JSON.parse(raw);
      if (
        draft?.schema_version !== 2 ||
        draft.study_id !== banGhiCaBenh.study_id ||
        draft.image_id !== anh.image_id ||
        draft.side !== side
      ) continue;
      if (draft.base_version !== (banGhiCaBenh.version ?? null) ||
          draft.base_review_id !== (anh.review?.review_id ?? null)) {
        maskConflict = true;
        continue;
      }
      pending.push({ image: anh, mask: decode(draft.mask_rle) });
      restored.push(sideImages.length === 1 ? side : `${side}:${anh.image_id}`);
    } catch {
      continue;
    }
  }
  if (maskConflict || state.draftConflict?.caseId === banGhiCaBenh.study_id) {
    const existing = state.draftConflict?.caseId === banGhiCaBenh.study_id ? state.draftConflict : null;
    const conflict = state.draftConflict = {
      caseId: banGhiCaBenh.study_id,
      draft: { ...existing?.draft },
    };
    try {
      conflict.draft.mask_drafts = caseMaskDraftSnapshots(banGhiCaBenh);
      conflict.archiveKey = archiveDraftConflict(banGhiCaBenh, conflict.draft);
    } catch {
      // Keep the conflict blocked and the original keys intact if storage is full.
      if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent("ova:storage-error"));
    }
    return [];
  }
  for (const { image: anh, mask: matNa } of pending) anh.mask = matNa;
  if (restored.length) state.dirty = true;
  return restored;
}
export function saveDraft() {
  if (!state.case || state.draftConflict) return;
  state.dirty = true;
  try {
    const pending = state.pendingReview;
    const pendingSync = pending?.caseId === state.case.study_id &&
      pending.userId === state.user?.id &&
      pending.revision === (state.case.review_revision ?? 0) && pending.draft === true;
    const submitted = pendingSync && pending.submittedImages;
    const requestId = submitted?.length === state.case.images.length &&
      state.case.images.every(image => submitted.some(body => matchesSubmittedReview(image, body)))
      ? pending.requestId : null;
    localStorage.setItem(
      draftKey(state.case.study_id),
      JSON.stringify({
        updated_at: Date.now(),
        base_version: state.case.version ?? null,
        base_revision: state.case.review_revision ?? 0,
        pending_sync: pendingSync,
        ...(requestId ? { request_id: requestId } : {}),
        base_reviews: state.case.images.map((i) => ({
          image_id: i.image_id,
          review_id: i.review?.review_id ?? null,
        })),
        images: state.case.images.map((i) => ({
          image_id: i.image_id,
          notes: i.notes || "",
          morphology: i.morphology || "",
          morphologyDesc: i.morphologyDesc || "",
          morphologyEdited: i.morphologyEdited === true,
          autoMorphologyDesc: i.autoMorphologyDesc ?? null,
          orads: i.orads || "",
          manual_calipers: i.manualCalipers || [],
          manual_follicles: i.manualFollicles ?? null,
          confirm_follicles: i.confirmFollicles === true,
          manualReview: Boolean(i.manualReview),
          disposition: i.disposition || "INCLUDED",
          exclusionReason: i.exclusionReason || "",
        })),
      }),
    );
  } catch {
    window.dispatchEvent(new CustomEvent("ova:storage-error"));
  }
}
function sameSavedMask(mask, image) {
  if (mask == null || !image?.review?.verified_mask_rle) return false;
  try {
    const persisted = decode(image.review.verified_mask_rle);
    const local = Array.isArray(mask) ? mask : decode(mask);
    return local.length === persisted.length && persisted.every((pixel, index) => local[index] === pixel);
  } catch {
    return false;
  }
}

function hasMeaningfulClinicalEdits(draft, c) {
  if (!draft || !Array.isArray(draft.images)) return false;
  for (const saved of draft.images) {
    if (!saved || typeof saved !== "object") continue;
    const current = c.images?.find((anh) => anh.image_id === saved.image_id);
    if ((saved.notes || "").trim() !== (current?.notes || "").trim()) return true;
    if ((saved.morphology || "").trim() !== (current?.morphology || "").trim()) return true;
    if ((saved.morphologyDesc || "").trim() !== (current?.morphologyDesc || "").trim()) return true;
    if ((saved.orads || "").trim() !== (current?.orads || "").trim()) return true;
    if (Array.isArray(saved.manual_calipers) && saved.manual_calipers.length > 0) return true;
    if (Array.isArray(saved.manual_follicles) && saved.manual_follicles.length > 0) return true;
    if (saved.disposition && saved.disposition !== (current?.disposition || "INCLUDED")) return true;
    if ((saved.exclusionReason || "").trim() !== (current?.exclusionReason || "").trim()) return true;
    if (Boolean(saved.manualReview) !== Boolean(current?.manualReview)) return true;
    if (saved.mask != null && !sameSavedMask(saved.mask, current)) return true;
  }
  return false;
}
export function restoreDraft(c) {
  state.draftConflict = null;
  if (!state.user?.id || !c || !Array.isArray(c.images)) return false;
  const draft = read(draftKey(c.study_id), null);
  if (!draft) return false;
  const conflict = () => {
    state.draftConflict = { caseId: c.study_id, draft };
    return false;
  };
  if (typeof draft !== "object" || Array.isArray(draft)) return conflict();
  if (draft.pending_sync === true && typeof draft.request_id === "string" && draft.request_id &&
      Number.isInteger(draft.base_revision) && c.review_revision !== draft.base_revision) {
    if (c.review_revision !== draft.base_revision + 1 || c.latest_review_request_id !== draft.request_id)
      return conflict();
    try {
      const localMasksMatch = caseMaskDraftSnapshots(c).every(({ draft: local }) => {
        const image = c.images.find(item => item.image_id === local?.image_id && item.laterality === local?.side);
        return local?.schema_version === 2 && local.study_id === c.study_id && sameSavedMask(local.mask_rle, image);
      });
      if (!localMasksMatch || !Array.isArray(draft.images) || draft.images.length !== c.images.length ||
        !c.images.every(image => draft.images.filter(saved => saved?.image_id === image.image_id).length === 1) ||
        draft.images.some(saved =>
        saved?.mask != null && !sameSavedMask(saved.mask, c.images.find(image => image.image_id === saved.image_id))))
        return conflict();
    } catch {
      return conflict();
    }
    clearDraft(c);
    state.pendingReview = null;
    if (typeof document !== "undefined" && document.getElementById("toasts"))
      toast("Bản nháp đã được đồng bộ trước đó.");
    return false;
  }
  const versionsMatch =
    Object.hasOwn(draft, "base_version") &&
    draft.base_version === (c.version ?? null) &&
    (!Object.hasOwn(draft, "base_revision") || draft.base_revision === (c.review_revision ?? 0));
  const reviewsMatch =
    Array.isArray(draft.base_reviews) &&
    draft.base_reviews.length === c.images.length &&
    c.images.every((i) =>
      draft.base_reviews.some(
        (v) => v && typeof v === "object" &&
          v.image_id === i.image_id &&
          v.review_id === (i.review?.review_id ?? null),
      ),
    );
  if (!versionsMatch || !reviewsMatch) {
    if (!hasMeaningfulClinicalEdits(draft, c)) {
      try {
        localStorage.removeItem(draftKey(c.study_id));
      } catch {}
      return false;
    }
    return conflict();
  }
  if (!Array.isArray(draft.images) || draft.images.length !== c.images.length) {
    if (!hasMeaningfulClinicalEdits(draft, c)) {
      try {
        localStorage.removeItem(draftKey(c.study_id));
      } catch {}
      return false;
    }
    return conflict();
  }

  const savedById = new Map();
  for (const saved of draft.images) {
    if (
      !saved ||
      typeof saved !== "object" ||
      typeof saved.image_id !== "string" ||
      savedById.has(saved.image_id) ||
      !c.images.some((anh) => anh.image_id === saved.image_id) ||
      ["notes", "morphology", "morphologyDesc", "autoMorphologyDesc", "orads"].some(
        (field) => saved[field] != null && typeof saved[field] !== "string",
      ) || (saved.manual_calipers != null && !danhSachCaliperHopLeThuCong(saved.manual_calipers, c.images.find((anh) => anh.image_id === saved.image_id)))
      || (saved.manual_follicles != null && (!Array.isArray(saved.manual_follicles) || saved.manual_follicles.length > 128 ||
        saved.manual_follicles.some((mark) => !danhSachCaliperHopLeThuCong(
          [{ label: "D1", points: mark?.points }], c.images.find((anh) => anh.image_id === saved.image_id)
        ))))
    )
      return conflict();
    savedById.set(saved.image_id, saved);
  }

  const restored = [];
  try {
    for (const anh of c.images) {
      const saved = savedById.get(anh.image_id);
      if (!saved) return conflict();
      let matNa = anh.mask;
      if (saved.mask != null) {
        if (Array.isArray(saved.mask)) {
          if (
            saved.mask.length !== 512 * 512 ||
            saved.mask.some((value) => value !== 0 && value !== 1)
          )
            return conflict();
          matNa = Uint8Array.from(saved.mask);
        } else {
          matNa = decode(saved.mask);
        }
      }
      restored.push({ image: anh, saved, mask: matNa });
    }
  } catch {
    return conflict();
  }

  for (const { image: anh, saved, mask: matNa } of restored) {
    anh.mask = matNa;
    anh.notes = saved.notes ?? "";
    anh.morphology = saved.morphology ?? "";
    anh.morphologyDesc = saved.morphologyDesc || "";
    anh.morphologyEdited = saved.morphologyEdited === true;
    anh.autoMorphologyDesc = saved.autoMorphologyDesc ?? null;
    anh.orads = saved.orads || "";
    if (Array.isArray(saved.manual_calipers)) anh.manualCalipers = saved.manual_calipers;
    if (Array.isArray(saved.manual_follicles)) {
      anh.manualFollicles = saved.manual_follicles;
      anh.confirmFollicles = saved.confirm_follicles === true;
    }
    anh.manualReview = saved.manualReview ?? anh.manualReview;
    anh.disposition = saved.disposition || "INCLUDED";
    anh.exclusionReason = saved.exclusionReason || "";
  }
  if (draft.pending_sync === true && draft.base_revision === (c.review_revision ?? 0))
    state.pendingReview = { caseId: c.study_id, userId: state.user.id, revision: draft.base_revision,
      draft: true, ...(draft.request_id ? { requestId: draft.request_id } : {}) };
  return true;
}
export function keepServerVersion() {
  if (!state.case || state.draftConflict?.caseId !== state.case.study_id)
    return;
  try {
    const draft = { ...state.draftConflict.draft, mask_drafts: caseMaskDraftSnapshots(state.case) };
    archiveDraftConflict(state.case, draft);
    localStorage.removeItem(draftKey(state.case.study_id));
    removeCaseMaskDrafts(state.case);
  } catch {
    if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent("ova:storage-error"));
    return;
  }
  state.draftConflict = null;
  state.dirty = false;
}
export function clearDraft(study = state.case) {
  try {
    if (study) {
      localStorage.removeItem(draftKey(study.study_id));
      removeCaseMaskDrafts(study);
    }
  } catch {
    // The server ACK remains valid even if a stale local draft cannot be removed.
    window.dispatchEvent(new CustomEvent("ova:storage-error"));
  }
  state.dirty = false;
}

export const nhanVaiTro = roleLabels;
export const vaiTroNguoiDung = userRoles;
export const coVaiTro = hasRole;
export const vaiTro = role;
export const cacNguCanhKhaDung = availableContexts;
export const nguCanhHoatDong = activeContext;
export const quyenHan = permissions;
export const datTrangThaiBan = setBusy;
export const giuPhienBanMayChu = keepServerVersion;
export const xoaBanThao = clearDraft;
export const trangThaiTuDongDien = autofillState;
export const trangThaiXem = viewState;
export const trangThaiCaBenh = caseState;
export const trangThai = state;
