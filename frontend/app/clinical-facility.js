import { state, activeContext, hasRole, datNguCanhDangHoatDong, setBusy } from "./state.js";
import { request } from "./api.js";
import { $, esc, pageHead, loading, errorBox } from "./ui.js";

export function canChooseClinicalFacility() {
  return hasRole("ADMIN") && state.user?.is_global_admin === true && activeContext() === "doctor";
}

export function shouldShowClinicalFacility() {
  return activeContext() === "doctor";
}

export function clinicalFacilityHeader() {
  return shouldShowClinicalFacility()
    ? '<label class="header-clinical-facility"><select id="headerFacility" aria-label="Cơ sở công tác" aria-describedby="headerFacilityStatus" title="Cơ sở công tác" disabled><option>Đang tải cơ sở…</option></select><span id="headerFacilityStatus" role="status"></span></label>'
    : "";
}

export async function bindClinicalFacilityHeader(root, onContinue) {
  const select = $("#headerFacility", root);
  if (!select || !shouldShowClinicalFacility()) return;
  const user = state.user;
  const status = $("#headerFacilityStatus", root);
  const showAssignedFacility = (facilityName) => {
    const department = user.department?.trim();
    const label = department ? `${facilityName} — ${department}` : facilityName;
    select.innerHTML = `<option value="${esc(user.facility_id || "")}">${esc(label)}</option>`;
    select.value = user.facility_id || "";
    select.disabled = true;
    select.title = `${label} — Cơ sở công tác (cố định)`;
  };
  const updateSelectTooltip = () => {
    if (select.options && select.selectedIndex >= 0) {
      const selected = select.options[select.selectedIndex];
      select.title = selected && selected.value ? selected.text : "Cơ sở công tác";
    }
  };
  let facilities;
  try {
    facilities = (await request("/api/v1/facilities")).filter(facility => facility.is_active !== false);
  } catch (error) {
    if (!canChooseClinicalFacility() && root.isConnected && state.user === user) {
      const fallbackName = user.hospital || (user.facility_id ? user.facility_id : "Cơ sở công tác");
      showAssignedFacility(fallbackName);
      return;
    }
    if (error.name !== "AbortError" && root.isConnected) status.textContent = error.message;
    return;
  }
  if (!root.isConnected || state.user !== user) return;

  if (!canChooseClinicalFacility()) {
    const assignedFacility = facilities.find(facility => facility.id === user.facility_id);
    const facilityName = assignedFacility?.name || user.hospital || (user.facility_id ? user.facility_id : "Chưa phân công cơ sở");
    showAssignedFacility(facilityName);
    return;
  }

  select.innerHTML = '<option value="">Chọn cơ sở</option>' + facilities.map(facility =>
    `<option value="${esc(facility.id)}" title="${esc(facility.name)}">${esc(facility.name)}</option>`).join("");
  select.value = user.facility_id || "";
  select.disabled = !facilities.length;
  updateSelectTooltip();
  if (!facilities.length) status.textContent = "Chưa có cơ sở đang hoạt động.";
  select.onchange = async () => {
    const facilityId = select.value;
    const restore = () => {
      select.value = user.facility_id || "";
      updateSelectTooltip();
    };
    status.textContent = "";
    if (state.busy || state.dirty) {
      restore();
      status.textContent = "Lưu hoặc hoàn tất thao tác hiện tại trước khi đổi cơ sở.";
      return;
    }
    if (!canChooseClinicalFacility() || state.user !== user ||
        facilityId === user.facility_id || !facilities.some(facility => facility.id === facilityId)) {
      restore();
      return;
    }
    select.disabled = true;
    setBusy(true);
    try {
      await request(`/api/admin/users/${encodeURIComponent(user.id)}`, {
        method: "PATCH", body: { facility_id: facilityId }, signal: null,
      });
      if (state.user !== user) return;
      user.facility_id = facilityId;
      updateSelectTooltip();
      state.case = null;
      setBusy(false);
      onContinue();
    } catch (error) {
      restore();
      if (error.name !== "AbortError") status.textContent = error.message;
    } finally {
      setBusy(false);
      select.disabled = false;
    }
  };
}

export function needsClinicalFacility(route) {
  if (["viewer", "case", "report"].includes(route) && hasRole("ADMIN")) return false;
  return canChooseClinicalFacility() && !state.user?.facility_id &&
    ["dashboard", "intake", "cases", "viewer", "case", "report", "notifications"].includes(route);
}

export async function renderClinicalFacility(root, onContinue) {
  const user = state.user;
  const heading = pageHead("Chọn cơ sở công tác", "Vai trò bác sĩ cần một cơ sở công tác để tiếp nhận và xem hồ sơ bệnh nhân.");
  if (!hasRole("ADMIN", user) || user.is_global_admin !== true) {
    root.innerHTML = heading + '<section class="panel"><div class="panel-body"><p>Vui lòng liên hệ quản trị viên để được gán cơ sở y tế, sau đó đăng nhập lại.</p></div></section>';
    return;
  }
  root.innerHTML = heading + loading();
  let facilities;
  try {
    facilities = (await request("/api/v1/facilities")).filter(facility => facility.is_active !== false);
  } catch (error) {
    if (error.name === "AbortError" || !root.isConnected) return;
    root.innerHTML = heading + errorBox(error.message);
    $("#retry", root).onclick = () => renderClinicalFacility(root, onContinue);
    return;
  }
  if (!root.isConnected || state.user !== user) return;
  root.innerHTML = heading + `<section class="panel"><div class="panel-body"><p>Chọn cơ sở bạn làm việc với vai trò bác sĩ. Quyền quản trị toàn hệ thống được giữ nguyên.</p>${facilities.length ? `<form id="clinicalFacilityForm"><label class="field">Cơ sở y tế<select id="clinicalFacility" required><option value="">Chọn cơ sở</option>${facilities.map(facility => `<option value="${esc(facility.id)}" title="${esc(facility.name)}">${esc(facility.name)}</option>`).join("")}</select></label><p id="clinicalFacilityError" class="form-error" role="alert"></p><button class="btn primary" type="submit">Lưu và tiếp tục</button></form>` : '<p>Chưa có cơ sở y tế đang hoạt động. Liên hệ người vận hành để thiết lập cơ sở.</p>'}<a class="btn" id="clinicalFacilityAdmin" href="#admin/users">Về quản trị</a></div></section>`;
  $("#clinicalFacilityAdmin", root).onclick = () => {
    datNguCanhDangHoatDong("admin");
  };
  if (!facilities.length) return;
  $("#clinicalFacilityForm", root).onsubmit = async event => {
    event.preventDefault();
    const submit = event.submitter;
    if (submit.disabled || state.busy) return;
    const facilityId = $("#clinicalFacility", root).value;
    if (!facilities.some(facility => facility.id === facilityId)) return;
    submit.disabled = true;
    setBusy(true);
    const errorNode = $("#clinicalFacilityError", root);
    errorNode.textContent = "";
    try {
      await request(`/api/admin/users/${encodeURIComponent(user.id)}`, {
        method: "PATCH", body: { facility_id: facilityId },
      });
      if (!root.isConnected || state.user !== user) return;
      user.facility_id = facilityId;
      setBusy(false);
      onContinue();
    } catch (error) {
      if (error.name !== "AbortError") errorNode.textContent = error.message;
    } finally {
      setBusy(false);
      submit.disabled = false;
    }
  };
}
