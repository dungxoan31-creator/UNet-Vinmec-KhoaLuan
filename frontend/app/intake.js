import { kiemTraDicom } from "./dicom-inspect.js";
import { getLateralityHint, suggestLaterality } from "./laterality-hint.js";
import { createIntakeSession, planBilateralDrop } from "./intake-session.js?v=20261104-directory";
import { autofillState, state } from "./state.js";
import { esc, button, field, modal, pageHead, icon, toast } from "./ui.js";
import { batDauHaiBen } from "./upload.js?v=20261104-directory";
import { request } from "./api.js";
import { DEMO_PATIENTS, khoaTimKiemBenhNhan } from "./demo-patients.js";
import { validateFullName, validateBirthYear, validatePhone, attachInlineValidation } from "./form-validator.js";

const PAGE_SIZE = 20;
const SYNTHETIC_FIXTURE_PATIENTS = DEMO_PATIENTS.map((benhNhan, index) => ({
  id: `test-fixture-${index + 1}`,
  patient_code: benhNhan.patient_code || `PID-DEMO-${String(index + 1).padStart(4, "0")}`,
  name: benhNhan.name,
  age: benhNhan.age,
  synthetic: true,
}));

export function renderIntake(root) {
  let cleanupUpload, search = "", page = 0, sequence = 0, searchTimer;
  const identity = state.user?.id;
  const active = () => root.isConnected && identity === state.user?.id;
  const isSynthetic = () => state.capabilities?.synthetic_demo_mode === true;

  const renderList = async ({ focusSearch = false } = {}) => {
    cleanupUpload?.();
    cleanupUpload = null;
    if (!active()) return;
    const requestId = ++sequence;
    let danhSachBenhNhan, total;
    if (isSynthetic()) {
      const filtered = SYNTHETIC_FIXTURE_PATIENTS.filter(benhNhan =>
        khoaTimKiemBenhNhan(benhNhan.name).includes(khoaTimKiemBenhNhan(search.trim())) ||
        (benhNhan.patient_code && benhNhan.patient_code.toLowerCase().includes(search.trim().toLowerCase()))
      );
      total = filtered.length;
      danhSachBenhNhan = filtered.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);
    } else {
      const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(page * PAGE_SIZE) });
      if (search.trim()) params.set("search", search.trim());
      // Replacing the page would destroy the search input and drop keystrokes typed while
      // the request is in flight; keep it and only show the full loader on first render.
      const liveSearch = root.querySelector("#patientSearch");
      if (liveSearch) root.querySelector(".intake-patient-list")?.setAttribute("aria-busy", "true");
      else root.innerHTML = pageHead("Bắt đầu khảo sát", "Chọn hồ sơ có sẵn hoặc bắt đầu ca nghiên cứu không định danh.") +
        '<div class="banner info" role="status">Đang tải danh bạ của cơ sở hiện tại…</div>';
      try {
        const result = await request(`/api/patient-directory?${params}`);
        if (!active() || requestId !== sequence) return;
        danhSachBenhNhan = result.items.map(benhNhan => ({ ...benhNhan, name: benhNhan.display_name }));
        total = result.total;
      } catch (error) {
        if (!active() || requestId !== sequence || error?.name === "AbortError") return;
        root.innerHTML = pageHead("Bắt đầu khảo sát", "Không tải được danh bạ của cơ sở hiện tại.") +
          `<div class="banner danger" role="alert">${esc(error.message)}</div>${button("Thử lại", "retry-directory", "primary")}`;
        root.querySelector('[data-action="retry-directory"]').onclick = () => renderList({ focusSearch });
        return;
      }
    }

    const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
    if (page >= pageCount) {
      page = pageCount - 1;
      return renderList({ focusSearch });
    }
    const notice = isSynthetic()
      ? '<div class="banner warning" role="status">Danh sách chỉ là dữ liệu tổng hợp cục bộ; ca tạo từ lựa chọn này không được gắn với hồ sơ bệnh nhân.</div>'
      : '<div class="banner info" role="status">Danh bạ hồ sơ và thông tin tiếp nhận tại cơ sở.</div>';
    const actions = isSynthetic() ? "" :
      button("Tạo hồ sơ", "add-patient", "small", "plus") + button("Khảo sát không định danh", "anonymous-study", "primary");
    root.innerHTML = pageHead("Bắt đầu khảo sát", "Chọn hồ sơ có sẵn hoặc bắt đầu ca nghiên cứu không định danh.", actions) + notice +
      `<label class="field"><span>Tìm theo tên hoặc mã bệnh nhân (PID)</span><input id="patientSearch" type="search" placeholder="Nhập tên bệnh nhân hoặc mã PID..." value="${esc(search)}"></label>` +
      `<section class="panel"><div class="panel-head"><h2>${isSynthetic() ? "Hồ sơ mẫu" : "Danh bạ bệnh nhân"}</h2><span class="badge">${total} hồ sơ</span></div><div class="table-wrap intake-patient-list" role="region" aria-label="Danh sách bệnh nhân" tabindex="0"><table><thead><tr><th>Mã BN (PID)</th><th>Mã Visit</th><th>Khách hàng</th><th>${isSynthetic() ? "Tuổi mẫu" : "Ngày sinh / Năm sinh (Tuổi)"}</th><th>SĐT</th><th>Ngày tiếp nhận</th><th>Bác sĩ phụ trách</th><th>Thao tác</th></tr></thead><tbody>${danhSachBenhNhan.map((benhNhan, index) => {
        const patientPid = benhNhan.patient_code || "Chưa ghi nhận";
        const ageDisplay = benhNhan.birth_date ? benhNhan.birth_date.split("-").reverse().join("/") : isSynthetic() ? `${benhNhan.age} tuổi` : (benhNhan.birth_year ? `${benhNhan.birth_year} (${new Date().getFullYear() - benhNhan.birth_year} tuổi)` : "Chưa ghi nhận");
        return `<tr><td data-label="Mã BN"><span class="badge secondary mono">${esc(patientPid)}</span></td><td data-label="Mã Visit">${esc(benhNhan.visit_no || "—")}</td><td data-label="Khách hàng"><strong>${esc(benhNhan.name)}</strong></td><td data-label="Năm sinh (Tuổi)">${esc(ageDisplay)}</td><td data-label="SĐT">${esc(benhNhan.phone || "—")}</td><td data-label="Ngày tiếp nhận">${esc(benhNhan.received_at ? new Date(benhNhan.received_at).toLocaleString("vi-VN") : "—")}</td><td data-label="Bác sĩ phụ trách">${esc(benhNhan.received_by || "—")}</td><td data-label="Thao tác"><div class="table-actions-compact"><button class="btn small primary" type="button" data-select="${index}">Chọn hồ sơ</button>${isSynthetic() ? "" : `<button class="btn small icon-only" type="button" data-edit-patient="${esc(benhNhan.id)}" title="Sửa hồ sơ" aria-label="Sửa thông tin ${esc(benhNhan.name)}">${icon("edit", 16)}</button>`}</div></td></tr>`;
      }).join("")}</tbody></table>${danhSachBenhNhan.length ? "" : `<p class="muted">${search.trim() ? "Không tìm thấy hồ sơ phù hợp." : "Chưa có hồ sơ trong danh bạ."}</p>`}</div></section>` +
      `<div class="actions"><button type="button" class="btn small" id="patientPrev" ${page === 0 ? "disabled" : ""}>Trang trước</button><span role="status">Trang ${page + 1} / ${pageCount}</span><button type="button" class="btn small" id="patientNext" ${page + 1 >= pageCount ? "disabled" : ""}>Trang sau</button></div>`;

    const searchInput = root.querySelector("#patientSearch");
    searchInput.oninput = event => {
      search = event.target.value;
      page = 0;
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => renderList({ focusSearch: true }), 180);
    };
    if (focusSearch) {
      searchInput.focus();
      searchInput.setSelectionRange(searchInput.value.length, searchInput.value.length);
    }
    root.querySelector("#patientPrev").onclick = () => { page--; renderList(); };
    root.querySelector("#patientNext").onclick = () => { page++; renderList(); };
    const open = benhNhan => {
      if (!active()) return;
      cleanupUpload?.();
      cleanupUpload = hienThiTaiLen(root, benhNhan, () => renderList());
    };
    root.querySelector('[data-action="anonymous-study"]')?.addEventListener("click", () => {
      open({ id: null, name: "Ca nghiên cứu không định danh" });
    });
    root.querySelectorAll("[data-select]").forEach(element => {
      element.onclick = () => open(danhSachBenhNhan[Number(element.dataset.select)]);
    });

    const openPatientModal = async existingPatient => {
      const editing = Boolean(existingPatient);
      let doctors = [];
      if (!editing) {
        try {
          doctors = await request("/api/patient-directory/doctors");
        } catch (error) {
          if (active()) toast(`Không tải được danh sách bác sĩ: ${error.message}`);
          return;
        }
        if (!active()) return;
      }
      const currentYear = new Date().getFullYear();
      const title = editing ? `Sửa hồ sơ · ${esc(existingPatient.name)}` : "Tạo hồ sơ bệnh nhân";
      modal(title,
        '<p class="small muted">Lưu thông tin định danh và năm sinh phục vụ quản lý hồ sơ tại cơ sở y tế.</p>' +
        (editing ? `<p class="small">Mã hồ sơ: ${esc(existingPatient.patient_code || "—")}</p>` : "") +
        field("Họ và tên", "display_name", "text", existingPatient?.name || "", 'required maxlength="120" autocomplete="name"') +
        (!editing ? `<label class="field">Bác sĩ phụ trách<select name="responsible_doctor_id" required><option value="">${doctors.length ? "Chọn bác sĩ phụ trách" : "Chưa có bác sĩ đang hoạt động tại cơ sở"}</option>${doctors.map(doctor => `<option value="${esc(doctor.id)}"${doctor.id === state.user.id ? " selected" : ""}>${esc(doctor.full_name)}</option>`).join("")}</select></label>` : "") +
        `<label class="field"><span>Năm sinh (không bắt buộc)</span><input name="birth_year" type="number" value="${esc(existingPatient?.birth_year || "")}" min="1900" max="${currentYear}"><small class="muted">Hệ thống sẽ tự động tính tuổi bệnh nhân từ năm sinh.</small></label>` +
        field("Ngày sinh (không bắt buộc)", "birth_date", "date", existingPatient?.birth_date || "", `min="1900-01-01" max="${new Date().getFullYear()}-12-31"`) +
        field("CCCD (không bắt buộc)", "national_id", "text", "", `inputmode="numeric" pattern="[0-9]{12}" maxlength="12" autocomplete="off" placeholder="${existingPatient?.has_national_id ? "Đã ghi nhận; để trống để giữ nguyên" : "12 chữ số"}"`) +
        '<p class="small muted">CCCD chỉ lưu mã bảo vệ; không thể xem lại số gốc.</p>' +
        field("Số điện thoại (không bắt buộc)", "phone", "tel", existingPatient?.phone || "", 'maxlength="13" pattern="[+]?[0-9]{9,12}" autocomplete="tel"') +
        `<label class="field"><span>Giới tính</span><select name="gender">${[["female", "Nữ"], ["male", "Nam"], ["other", "Khác"], ["unknown", "Chưa ghi nhận"]].map(([value, label]) => `<option value="${value}" ${(existingPatient?.gender || "female") === value ? "selected" : ""}>${label}</option>`).join("")}</select></label>` +
        '<p class="form-error" data-patient-error role="alert" hidden></p><div class="actions"><button class="btn" value="cancel">Hủy</button><button class="btn primary" type="submit">' + (editing ? "Lưu thay đổi" : "Tạo và tiếp tục") + "</button></div>",
        async (event, dialog) => {
          if (!active()) return dialog.close();
          const data = Object.fromEntries(new FormData(event.target));
          const nameResult = validateFullName(data.display_name);
          const birthYear = String(data.birth_year || "").trim();
          const phoneResult = data.phone ? validatePhone(data.phone) : { valid: true };
          const yearResult = birthYear ? validateBirthYear(birthYear, currentYear) : { valid: true };
          const error = dialog.querySelector("[data-patient-error]");
          if (!nameResult.valid || !yearResult.valid || !phoneResult.valid) {
            error.textContent = nameResult.error || yearResult.error || phoneResult.error;
            error.hidden = false;
            return;
          }
          const submit = dialog.querySelector('button[type="submit"]');
          submit.disabled = true;
          error.hidden = true;
          try {
            const result = await request(editing ? `/api/patient-directory/${encodeURIComponent(existingPatient.id)}` : "/api/patient-directory", {
              method: editing ? "PUT" : "POST",
              body: {
                display_name: String(data.display_name).trim(),
                birth_date: data.birth_date || null,
                phone: data.phone || null,
                gender: data.gender,
                ...(!editing ? { responsible_doctor_id: data.responsible_doctor_id } : {}),
                ...(data.national_id ? { national_id: data.national_id } : {}),
                birth_year: data.birth_date ? Number(data.birth_date.slice(0, 4)) : birthYear ? Number(birthYear) : null,
                ...(editing ? { expected_version: existingPatient.version } : {}),
              },
            });
            if (!active()) return dialog.close();
            const benhNhan = { ...result, name: result.display_name };
            dialog.close();
            if (editing) {
              toast("Đã lưu hồ sơ trong danh bạ của cơ sở.");
              await renderList();
            } else {
              toast("Đã tạo hồ sơ trong danh bạ của cơ sở.");
              open(benhNhan);
            }
          } catch (requestError) {
            submit.disabled = false;
            error.textContent = requestError.status === 409
              ? "Hồ sơ đã thay đổi ở phiên khác. Tải lại danh bạ rồi mở lại trước khi sửa."
              : requestError.message;
            error.hidden = false;
          }
        });
      attachInlineValidation(document.querySelector("#modal form"), {
        display_name: value => validateFullName(value),
        phone: value => String(value).trim() ? validatePhone(value) : { valid: true, error: null },
        birth_year: value => String(value).trim() ? validateBirthYear(value, currentYear) : { valid: true, error: null },
      });
      const birthDateInput = document.querySelector('#modal [name="birth_date"]');
      const birthYearInput = document.querySelector('#modal [name="birth_year"]');
      const syncBirthYear = () => {
        birthYearInput.readOnly = Boolean(birthDateInput.value);
        if (birthDateInput.value) birthYearInput.value = birthDateInput.value.slice(0, 4);
      };
      birthDateInput.addEventListener("input", syncBirthYear);
      syncBirthYear();
    };

    root.querySelectorAll("[data-edit-patient]").forEach(element => {
      element.onclick = () => {
        const benhNhan = danhSachBenhNhan.find(row => row.id === element.dataset.editPatient);
        if (benhNhan) openPatientModal(benhNhan);
      };
    });
    root.querySelector("[data-action=add-patient]")?.addEventListener("click", () => openPatientModal(null));
  };

  renderList();
  return () => { clearTimeout(searchTimer); sequence++; cleanupUpload?.(); };
}
function nowLocal() {
  const d = new Date(), two = n => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`;
}
function hienThiTaiLen(root, benhNhan, onBack) {
  const syntheticDemoMode = Boolean(state.capabilities?.synthetic_demo_mode);
  const session = createIntakeSession(() => `${state.user?.id ?? ""}:${state.sessionVersion}`);
  const intakeRequestId = crypto.randomUUID();
  let preparedVisit = null, visitPayload = null, creatingVisit = false;
  let visitRetryTimer, visitRetryCount = 0, visitError = "";
  const active = () => session.active() && root.isConnected;
  const q = selector => root.querySelector(selector);
  const danhSachTep = { L: [], R: [] }, unavailableStatus = { L: null, R: null };
  const urls = new Set();
  let running = false, assigning = false, selecting = 0, selectionOrder = 0;
  const choiceQueue = [];
  let activeChoices = 0;
  const contentDigests = new WeakMap();
  const contentDigest = tep => {
    if (!globalThis.crypto?.subtle?.digest) return Promise.resolve(null);
    if (!contentDigests.has(tep)) contentDigests.set(tep, tep.arrayBuffer()
      .then(bytes => crypto.subtle.digest("SHA-256", bytes))
      .then(bytes => Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, "0")).join(""))
      .catch(() => null));
    return contentDigests.get(tep);
  };
  const currentYear = new Date().getFullYear();
  const defaultAge = benhNhan.birth_year
    ? String(currentYear - Number(benhNhan.birth_year))
    : (benhNhan.age ? String(benhNhan.age) : "");

  const reasonField = '<label class="field"><span>Lý do khảo sát</span><select name="reason"><option value="">Chưa ghi nhận</option><option value="Theo dõi hình thái">Theo dõi hình thái</option><option value="Khảo sát định kỳ">Khảo sát định kỳ</option></select></label>';
  const ageField = `<label class="field"><span>Tuổi bệnh nhân</span><input name="patient-age" type="number" min="0" max="120" step="1" inputmode="numeric" value="${esc(defaultAge)}">${benhNhan.birth_year ? `<small class="muted">Tự động tính từ năm sinh ${benhNhan.birth_year}</small>` : '<small class="muted">Nhập tuổi tại ngày khảo sát (tuỳ chọn)</small>'}</label>`;
  autofillState.reset(); root.classList.add("intake-workspace");
  root.innerHTML = `<div class="intake-identity intake-identity-card banner info">
    <div class="intake-patient-meta">
      <span class="intake-patient-name"><strong>${esc(benhNhan.name)}</strong></span>
      <span class="badge secondary">${benhNhan.id && !benhNhan.synthetic ? "Hồ sơ cơ sở" : "Không gắn hồ sơ"}</span>
      ${defaultAge ? `<span class="badge info">${defaultAge} tuổi</span>` : ""}
      ${benhNhan.birth_year ? `<span class="badge secondary">Năm sinh: ${benhNhan.birth_year}</span>` : ""}
      <span class="badge secondary">Bác sĩ phụ trách: ${esc(benhNhan.received_by || state.user.full_name || state.user.username)}</span>
      <span class="intake-visit-tag">Visit No <strong class="mono" data-visit-no aria-live="polite">Đang cấp…</strong></span>
    </div>
    <div class="intake-identity-actions">
      ${button("Đổi bên ảnh (Trái ⇄ Phải)", "swap-sides", "small", "refresh")}
      ${button("← Chọn bệnh nhân khác", "change-patient", "small")}
    </div>
  </div>` +
    pageHead("Khảo sát buồng trứng", "Kiểm tra thông tin ca khám và chọn ảnh siêu âm hai bên buồng trứng.") +
    `<section class="panel intake-metadata"><div class="panel-body grid-2">
      <label class="field"><span>Ngày giờ khảo sát</span><div class="intake-date"><input type="datetime-local" name="study-date" value="${nowLocal()}" required>${button("Hiện tại", "set-now", "small")}</div></label>
      ${ageField}
      ${reasonField}
      <div id="metadataProposals" class="intake-metadata-proposals" role="status" aria-live="polite"></div></div></section>
    <details class="intake-privacy"><summary>Thông tin về ảnh DICOM</summary><p class="small muted">Không cần nhập mã bệnh nhân gốc (PID nguồn). Với DICOM, máy chủ lọc một số metadata văn bản và thay UID nguồn (ví dụ xóa tên, mã, ngày sinh trong phần header), nhưng không làm sạch pixel ảnh. Máy chủ chỉ nhận DICOM khai báo BurnedInAnnotation = NO; tuy vậy, cờ BurnedInAnnotation không xác nhận ảnh sạch vì đây chỉ là khai báo của thiết bị. Không tải ảnh có chữ định danh (tên, mã, ngày sinh) hiện trên ảnh. Metadata chỉ là gợi ý và cần được kiểm tra trước khi áp dụng.</p></details>
    <div class="intake-action-bar"><p class="small" id="intakeHint" role="status">Chọn ít nhất một ảnh siêu âm.</p><button type="button" class="btn primary" id="startSegmentationBtn" data-action="start-segmentation" aria-describedby="intakeHint" disabled>${icon("arrow")} Phân tích ảnh AI</button></div>
    <p class="small muted">Ảnh mới bắt đầu ở trạng thái chờ bác sĩ đánh giá. IQA hỗ trợ kiểm tra đầu vào nhưng không tự đặt trạng thái cần chụp lại.</p>
    <div class="grid-2 intake-images">${["L", "R"].map(side => `<section class="upload-card side-${side}"><h2><span class="badge side-${side}">${side === "L" ? "T" : "P"}</span>Buồng trứng ${side === "L" ? "trái (L)" : "phải (R)"}</h2>
      <div class="dropzone" data-side="${side}">${icon("upload", 24)}<p>Kéo thả ảnh vào bên ${side === "L" ? "trái" : "phải"}</p><small class="muted">Tối đa 20 ảnh · PNG, JPG, JPEG, DICOM · tối đa 20 MB/ảnh</small><label class="btn small">Chọn ảnh ${side === "L" ? "trái" : "phải"}<input type="file" data-file="${side}" accept=".png,.jpg,.jpeg,.dcm" multiple class="visually-hidden"></label></div>
      <div id="files-${side}" class="intake-file-list" aria-live="polite"><p class="small muted">Chưa chọn ảnh</p></div>
      <label class="intake-side-unavailable"><input type="checkbox" data-unavailable="${side}"> Đã phẫu thuật cắt bỏ / Không khảo sát được</label>
      <label class="field small" data-unavailable-wrap="${side}" hidden><span>Tình trạng bên không có ảnh</span><select data-unavailable-status="${side}" disabled><option value="">Chọn tình trạng</option><option value="SURGICALLY_ABSENT">Đã phẫu thuật cắt bỏ</option><option value="NOT_VISUALIZED">Không quan sát được</option></select></label>
      <progress id="progress-${side}" max="100" value="0" aria-label="Tiến trình tải ảnh ${side}"></progress><p id="stage-${side}" class="small" role="status">Chờ ảnh</p></section>`).join("")}</div>
    <div class="stepper"><span class="current"><b>1</b>Tải ảnh</span><span><b>2</b>Kiểm tra chất lượng</span><span><b>3</b>Phân đoạn</span><span><b>4</b>Đo kích thước</span></div>
    <div id="intakeError" role="alert"></div><div id="intakeRecovery" class="actions intake-recovery" hidden>${button("Thử lại quá trình", "retry-upload")}${button("Dừng chờ phản hồi", "cancel-upload")}</div>`;
  const hasImages = () => ["L", "R"].some(side => danhSachTep[side].length > 0);
  const sideIsConfirmed = side => danhSachTep[side].length > 0
    ? danhSachTep[side].every(entry => entry.confirmed)
    : ["SURGICALLY_ABSENT", "NOT_VISUALIZED"].includes(unavailableStatus[side]);
  const ready = () => active() && Boolean(preparedVisit) && !state.busy && !creatingVisit && !running && !assigning && !selecting && hasImages() && ["L", "R"].every(sideIsConfirmed) && q("[name=study-date]").validity.valid && q("[name=study-date]").value && (!q("[name=patient-age]") || q("[name=patient-age]").validity.valid);
  const updateStatus = () => {
    if (!active()) return;
    const recoveryDiv = q("#intakeRecovery");
    if (recoveryDiv) {
      recoveryDiv.hidden = !running;
    }
    const visitSpan = q("[data-visit-no]");
    if (visitSpan) {
      visitSpan.textContent = preparedVisit?.visit_no || (creatingVisit ? "Đang cấp…" : visitError || "Đang chờ cấp lại…");
      visitSpan.setAttribute("aria-busy", String(creatingVisit || Boolean(visitRetryTimer)));
    }
    const imageSides = ["L", "R"].filter(side => danhSachTep[side].length > 0);
    const imageCount = imageSides.reduce((total, side) => total + danhSachTep[side].length, 0);
    const unconfirmedSide = imageSides.find(side => danhSachTep[side].some(entry => !entry.confirmed));
    const unreportedSide = ["L", "R"].find(side => !sideIsConfirmed(side));
    const hasError = Boolean(q("#intakeError")?.querySelector('[role="alert"]'));
    const missingSide = imageSides.length === 1 ? (imageSides[0] === "L" ? "R" : "L") : null;
    const unavailableLabel = unavailableStatus[missingSide] === "SURGICALLY_ABSENT" ? "đã phẫu thuật cắt bỏ" : "không quan sát được";
    const readyMessage = imageSides.length === 1
      ? `${imageCount} ảnh đã xác nhận bên. Khảo sát một bên; bên ${missingSide === "L" ? "trái" : "phải"} được ghi nhận ${unavailableLabel}. Sẵn sàng phân đoạn từng ảnh.`
      : `${imageCount} ảnh đã xác nhận bên. Sẵn sàng phân tích AI.`;
    q("#startSegmentationBtn").disabled = !ready();
    q("#startSegmentationBtn").innerHTML = running ? "Đang phân tích ảnh…" : `${icon("arrow")} Phân tích ảnh AI`;
    q("#startSegmentationBtn").setAttribute("aria-busy", String(running));
    q("#intakeHint").textContent = running ? "Đang xử lý; có thể dừng chờ phản hồi." : selecting ? "Đang kiểm tra ảnh…" : !imageSides.length ? "Chọn ít nhất một ảnh siêu âm hai bên buồng trứng." : unconfirmedSide ? `Có ảnh bên ${unconfirmedSide === "L" ? "trái" : "phải"} chưa xác nhận. Kiểm tra từng ảnh.` : unreportedSide ? "Ghi nhận bên không có ảnh và chọn đúng tình trạng trước khi tiếp tục." : !q("[name=study-date]").value || !q("[name=study-date]").validity.valid ? "Chọn ngày giờ khảo sát hợp lệ." : readyMessage;
    if (hasError && !running) q("#intakeHint").textContent = "AI chưa tạo được kết quả mới. Xem thông báo bên dưới để thử lại hoặc tiếp tục bằng vẽ tay.";
    q("[data-action=retry-upload]").disabled = !ready();
    q("[data-action=swap-sides]").disabled = running || Boolean(state.busy) || Boolean(selecting);
    q("[data-action=change-patient]").disabled = creatingVisit || running || Boolean(state.busy);
    const imageListLocked = q(".dropzone")?.dataset.uploadLocked === "true";
    root.querySelectorAll("[data-file], [data-confirm-file], [data-remove-file], [data-unavailable]").forEach(input => { input.disabled = running || assigning || Boolean(state.busy) || (imageListLocked && (input.matches("[data-file], [data-remove-file], [data-unavailable]"))); });
    for (const side of ["L", "R"]) {
      const checkbox = q(`[data-unavailable="${side}"]`);
      const select = q(`[data-unavailable-status="${side}"]`);
      const wrapper = q(`[data-unavailable-wrap="${side}"]`);
      checkbox.checked = Boolean(unavailableStatus[side]) || (checkbox.checked && !select.value);
      checkbox.disabled = running || assigning || Boolean(state.busy) || danhSachTep[side].length > 0;
      wrapper.hidden = !checkbox.checked;
      select.disabled = running || Boolean(state.busy) || !checkbox.checked || danhSachTep[side].length > 0;
    }
    root.querySelectorAll('[name=study-date], [name=patient-age], [name=reason], [data-action=set-now]').forEach(input => {
      const syntheticReasonLocked = syntheticDemoMode && input.name === "reason";
      input.disabled = Boolean(visitPayload) || running || Boolean(state.busy) || syntheticReasonLocked;
    });
  };
  const renderProposals = () => {
    if (!active()) return;
    const target = q("#metadataProposals"); target.replaceChildren();
    const pendingActions = [];
    for (const side of ["L", "R"]) for (const anh of danhSachTep[side]) {
      const proposal = anh.proposal;
      if (!proposal) continue;
      for (const [key, nhan, name] of [["study_date", "Ngày DICOM", "study-date"]]) {
        const candidate = proposal[key];
        if (!candidate?.value || candidate.source !== "dicom" || String(candidate.value) === q(`[name=${name}]`).value) continue;
        const row = document.createElement("div"), caption = document.createElement("span"), apply = document.createElement("button");
        row.className = "small"; caption.textContent = `${nhan} (${side}, ${anh.file.name}): ${candidate.value} `;
        apply.type = "button"; apply.className = "btn small"; apply.textContent = "Áp dụng";
        const doApply = () => {
          if (!active() || !anh.selection.current() || state.busy || running) return;
          const input = q(`[name=${name}]`); if (input.disabled || input.readOnly) return;
          const value = String(candidate.value).trim();
          const previous = input.value;
          input.value = value;
          if (!input.value || !input.validity.valid) {
            input.value = previous;
            return toast("Gợi ý metadata không đúng định dạng trường. Kiểm tra nguồn trước khi nhập.", true);
          }
          const fieldName = "studyDate";
          autofillState.set(fieldName, input.value, "dicom", candidate.confidence); autofillState.confirm(fieldName);
          renderProposals(); updateStatus();
        };
        apply.onclick = doApply;
        pendingActions.push(doApply);
        row.append(caption, apply); target.append(row);
      }
    }
    if (pendingActions.length >= 2) {
      const bulkRow = document.createElement("div");
      bulkRow.className = "proposals-bulk-action small";
      bulkRow.style.marginTop = "6px";
      const bulkBtn = document.createElement("button");
      bulkBtn.type = "button";
      bulkBtn.className = "btn small primary";
      bulkBtn.textContent = "Áp dụng tất cả gợi ý DICOM";
      bulkBtn.onclick = () => {
        if (!active() || state.busy || running) return;
        for (const action of [...pendingActions]) action();
      };
      bulkRow.append(bulkBtn);
      target.append(bulkRow);
    }
  };
  const renderFiles = side => {
    const target = q(`#files-${side}`);
    target.replaceChildren();
    if (!danhSachTep[side].length) {
      const empty = document.createElement("p"); empty.className = "small muted"; empty.textContent = "Chưa chọn ảnh"; target.append(empty); return;
    }
    danhSachTep[side].forEach((anh, index) => {
      const row = document.createElement("article"); row.className = "intake-file-item";
      if (anh.url) { const preview = document.createElement("img"); preview.src = anh.url; preview.alt = `Ảnh ${index + 1}, buồng trứng ${side === "L" ? "trái" : "phải"}`; row.append(preview); }
      const details = document.createElement("div"); details.className = "intake-file-details";
      const name = document.createElement("strong"); name.textContent = anh.file.name;
      const size = document.createElement("small"); size.className = "muted"; size.textContent = `${Math.max(1, Math.round(anh.file.size / 1024))} KB · ${anh.dicom?.label || "Ảnh tĩnh"}`;
      const confirmLabel = document.createElement("label"); confirmLabel.className = "intake-side-confirm";
      const confirm = document.createElement("input"); confirm.type = "checkbox"; confirm.checked = anh.confirmed; confirm.disabled = running || assigning || Boolean(state.busy); confirm.dataset.confirmFile = anh.id;
      const confirmText = document.createElement("span"); confirmText.textContent = `Xác nhận ảnh này thuộc bên ${side === "L" ? "trái" : "phải"}`;
      confirmLabel.append(confirm, confirmText);
      const hint = document.createElement("small"); hint.className = anh.confirmed ? "muted" : "form-error"; hint.textContent = anh.hint;
      const removeButton = document.createElement("button"); removeButton.type = "button"; removeButton.className = "btn small quiet"; removeButton.textContent = "Bỏ ảnh"; removeButton.dataset.removeFile = anh.id; removeButton.disabled = running || assigning || Boolean(state.busy);
      details.append(name, size, confirmLabel, hint, removeButton); row.append(details); target.append(row);
    });
  };
  const remove = (side, anh) => {
    anh.controller.abort();
    if (anh.url) { URL.revokeObjectURL(anh.url); urls.delete(anh.url); }
    danhSachTep[side] = danhSachTep[side].filter(item => item !== anh);
    if (!danhSachTep[side].length) {
      q(`#stage-${side}`).textContent = "Chờ ảnh"; q(`#progress-${side}`).value = 0;
    }
    renderFiles(side); q(`[data-file=${side}]`).value = ""; q("#intakeError").replaceChildren();
    renderProposals(); updateStatus();
  };
  const metadata = async (side, anh) => {
    if (syntheticDemoMode || state.capabilities.feature_autofill === false) return;
    try {
      const form = new FormData(); form.append("file", anh.file);
      const data = await request("/api/intake/extract-metadata", { method: "POST", body: form, signal: anh.selection.signal, timeoutMs: 12000 });
      if (!anh.selection.current() || !active()) return;
      anh.proposal = data.metadata;
      const sourceSide = data.metadata?.laterality?.value;
      if ((sourceSide === "L" || sourceSide === "R") && sourceSide !== side && data.metadata.laterality.source === "dicom") {
        anh.confirmed = false;
        anh.hint = `DICOM gợi ý bên ${sourceSide}, khác bên ${side}. Kiểm tra ảnh và xác nhận.`;
      }
      renderFiles(side); renderProposals(); updateStatus();
    } catch (error) {
      if (error.name !== "AbortError" && anh.selection.current() && active()) {
        anh.hint = "Không lấy được gợi ý metadata; kiểm tra ảnh và xác nhận bên."; anh.confirmed = false;
        renderFiles(side); updateStatus();
      }
    }
  };
  const processChoice = async (side, tep, needsConfirmation = false) => {
    if (!active() || state.busy || running || !tep) return;
    const ext = tep.name.split(".").pop().toLowerCase();
    if (!["png", "jpg", "jpeg", "dcm"].includes(ext) || tep.size > 20 * 1024 * 1024 || !tep.size) return toast("Ảnh cần đúng định dạng và không vượt quá 20 MB.", true);
    if (danhSachTep[side].length >= 20) return toast(`Mỗi bên chỉ nhận tối đa 20 ảnh.`, true);
    const anh = { id: crypto.randomUUID(), file: tep, selectionOrder: selectionOrder++, confirmed: false, hint: "Đang kiểm tra ảnh…", dicom: null, proposal: null, url: null, contentSha256: null, controller: new AbortController() };
    anh.side = side;
    anh.selection = { signal: anh.controller.signal, current: () => active() && danhSachTep[anh.side].includes(anh) && !anh.controller.signal.aborted };
    danhSachTep[side].push(anh); selecting++; renderFiles(side); updateStatus();
    try {
      const fingerprint = await contentDigest(tep);
      if (fingerprint) {
        anh.contentSha256 = fingerprint;
        const earlierCandidates = ["L", "R"].flatMap(candidateSide => danhSachTep[candidateSide])
          .filter(candidate => candidate !== anh && candidate.selectionOrder < anh.selectionOrder && candidate.file.size === tep.size);
        for (const candidate of earlierCandidates) {
          if (!candidate.selection.current()) continue;
          const candidateFingerprint = candidate.contentSha256 || await contentDigest(candidate.file);
          if (anh.selection.current() && candidate.selection.current() && candidateFingerprint === fingerprint) {
            remove(side, anh);
            toast("Ảnh có cùng nội dung đã được thêm vào ca khảo sát.", true);
            return;
          }
        }
      }
      if (!anh.selection.current() || !active()) return;
      if (ext === "dcm") {
        const info = await kiemTraDicom(tep, side); if (!anh.selection.current() || !active()) return; anh.dicom = info;
      } else {
        const bitmap = await createImageBitmap(tep); bitmap.close(); if (!anh.selection.current() || !active()) return;
        anh.url = URL.createObjectURL(tep); urls.add(anh.url);
      }
      const hint = getLateralityHint(tep.name, side);
      anh.confirmed = !needsConfirmation && !hint?.mismatch;
      anh.hint = hint?.message || (needsConfirmation ? "Không có cặp gợi ý L/R duy nhất. Kiểm tra và xác nhận bên đã chọn." : "Bên được chọn trong thẻ ảnh; tên tệp chỉ là gợi ý.");
      unavailableStatus[side] = null;
      q(`[data-unavailable="${side}"]`).checked = false;
      q(`[data-unavailable-status="${side}"]`).value = "";
      q(`[data-unavailable-wrap="${side}"]`).hidden = true;
      q(`#stage-${side}`).textContent = "Ảnh sẵn sàng"; renderFiles(side);
      await metadata(side, anh);
    } catch (error) {
      if (anh.selection.current() && active()) {
        remove(side, anh);
        toast(ext === "dcm" ? error.message : "Không giải mã được ảnh.", true);
      }
    } finally { selecting--; updateStatus(); }
  };
  const pumpChoiceQueue = () => {
    while (activeChoices < 2 && choiceQueue.length) {
      const job = choiceQueue.shift();
      activeChoices++;
      processChoice(job.side, job.file, job.needsConfirmation)
        .catch(error => {
          if (active() && error?.name !== "AbortError")
            toast("Không thể kiểm tra ảnh đã chọn. Thử lại hoặc chọn tệp khác.", true);
        })
        .finally(() => {
          activeChoices--;
          job.resolve();
          pumpChoiceQueue();
        });
    }
  };
  const choose = (side, tep, needsConfirmation = false) => new Promise(resolve => {
    choiceQueue.push({ side, file: tep, needsConfirmation, resolve });
    pumpChoiceQueue();
  });
  const createVisit = async () => {
    if (!active() || creatingVisit || preparedVisit) return;
    visitRetryTimer = null;
    if (state.busy) {
      visitRetryTimer = setTimeout(createVisit, 1000);
      return;
    }
    if (!q("[name=study-date]").reportValidity()) return;
    visitPayload ??= {
      patient_directory_id: !syntheticDemoMode && benhNhan.id ? benhNhan.id : null,
      patient_age: syntheticDemoMode ? null : (q("[name=patient-age]")?.value ? q("[name=patient-age]").value : (defaultAge || null)),
      study_date: q("[name=study-date]")?.value || nowLocal(),
      clinical_notes: syntheticDemoMode ? null : (q("[name=reason]")?.value || null),
      active_ovary_side: "UNKNOWN",
      contralateral_status: "UNKNOWN",
    };
    creatingVisit = true;
    visitError = "";
    updateStatus();
    try {
      const result = await request("/api/cases", {
        method: "POST",
        body: visitPayload,
        headers: { "Idempotency-Key": intakeRequestId },
      });
      if (!active()) return;
      preparedVisit = result;
      const visitSpan = q("[data-visit-no]");
      if (visitSpan) visitSpan.textContent = result.visit_no || "Chưa cấp";
    } catch (error) {
      if ([400, 403, 422].includes(error.status)) visitPayload = null;
      if (active() && error?.name !== "AbortError") {
        if (!error.status || [408, 429].includes(error.status) || error.status >= 500) {
          visitRetryTimer = setTimeout(createVisit, Math.min(1000 * 2 ** visitRetryCount++, 15000));
        } else {
          visitError = "Chưa cấp được Visit";
          toast(error.message, true);
        }
      }
    } finally {
      creatingVisit = false;
      updateStatus();
    }
  };
  const run = async () => {
    if (!ready()) return toast("Kiểm tra đủ ảnh, ngày khảo sát và xác nhận bên trước khi chạy.", true);
    running = true; updateStatus();
    const activeSide = danhSachTep.L.length && danhSachTep.R.length ? "BOTH" : danhSachTep.L.length ? "LEFT" : "RIGHT";
    const missingSide = danhSachTep.L.length ? "R" : "L";
    try {
      await batDauHaiBen(danhSachTep, {
        patient_directory_id: !syntheticDemoMode && benhNhan.id ? benhNhan.id : null,
        patient_age: syntheticDemoMode ? null : (q("[name=patient-age]")?.value || null),
        reason: q("[name=reason]").value,
        idempotency_key: intakeRequestId,
        prepared_case: preparedVisit,
        active_ovary_side: activeSide,
        contralateral_status: danhSachTep.L.length && danhSachTep.R.length ? "UNKNOWN" : unavailableStatus[missingSide],
        study_date: q("[name=study-date]").value, participant_code: state.user.username,
        participant_role: syntheticDemoMode ? "technical_tester" : "clinician",
        data_origin: syntheticDemoMode ? "demo" : "live",
        onRetry: run, isCurrent: active });
    } finally { running = false; updateStatus(); }
  };
  for (const side of ["L", "R"]) {
    q(`[data-file=${side}]`).onchange = async event => {
      if (assigning) return;
      const selected = Array.from(event.target.files || []); event.target.value = "";
      await Promise.all(selected.map(tep => choose(side, tep)));
    };
    q(`#files-${side}`).addEventListener("change", event => {
      const confirm = event.target.closest("[data-confirm-file]");
      if (!confirm || state.busy || running) return;
      const anh = danhSachTep[side].find(item => item.id === confirm.dataset.confirmFile);
      if (!anh) return;
      anh.confirmed = confirm.checked;
      anh.hint = confirm.checked
        ? `Bác sĩ xác nhận ảnh này thuộc bên ${side === "L" ? "trái" : "phải"}. Metadata chỉ là gợi ý.`
        : "Cần kiểm tra ảnh và xác nhận bên trước khi tiếp tục.";
      renderFiles(side); updateStatus();
    });
    q(`#files-${side}`).addEventListener("click", event => {
      const removeButton = event.target.closest("[data-remove-file]");
      if (!removeButton || state.busy || running) return;
      const anh = danhSachTep[side].find(item => item.id === removeButton.dataset.removeFile);
      if (anh) remove(side, anh);
    });
    q(`[data-unavailable=${side}]`).onchange = event => {
      if (state.busy || running || danhSachTep[side].length) { event.target.checked = !event.target.checked; return; }
      const wrapper = q(`[data-unavailable-wrap="${side}"]`);
      const select = q(`[data-unavailable-status="${side}"]`);
      if (!event.target.checked) {
        unavailableStatus[side] = null;
        select.value = "";
      }
      wrapper.hidden = !event.target.checked;
      select.disabled = !event.target.checked;
      updateStatus();
    };
    q(`[data-unavailable-status=${side}]`).onchange = event => {
      if (state.busy || running || danhSachTep[side].length) return;
      unavailableStatus[side] = ["SURGICALLY_ABSENT", "NOT_VISUALIZED"].includes(event.target.value) ? event.target.value : null;
      updateStatus();
    };
    const zone = q(`[data-side=${side}]`);
    zone.ondragover = event => { event.preventDefault(); zone.classList.add("drag"); }; zone.ondragleave = () => zone.classList.remove("drag");
    zone.ondrop = async event => {
      event.preventDefault(); zone.classList.remove("drag"); if (running || assigning || state.busy || selecting) return;
      const dropped = Array.from(event.dataTransfer.files);
      if (!dropped.length) return;
      if (dropped.length === 2 && !danhSachTep.L.length && !danhSachTep.R.length) {
        const plan = planBilateralDrop(dropped, suggestLaterality);
        assigning = true; updateStatus();
        try { await Promise.all(plan.map(item => choose(item.side, item.file, item.needsConfirmation))); }
        finally { assigning = false; updateStatus(); }
        if (active()) toast(plan.some(item => item.needsConfirmation) ? "Kiểm tra từng ảnh và xác nhận bên trước khi phân đoạn." : "Kiểm tra đề xuất phân bổ theo tên tệp trước khi phân đoạn.");
        return;
      }
      if (danhSachTep[side].length + dropped.length > 20) return toast("Mỗi bên chỉ nhận tối đa 20 ảnh.", true);
      assigning = true; updateStatus();
      try { await Promise.all(dropped.map(tep => choose(side, tep))); }
      finally { assigning = false; updateStatus(); }
    };
  }
  q("[data-action=swap-sides]").onclick = async () => {
    if (state.busy || running || selecting) return;
    if (q(".dropzone")?.dataset.uploadLocked === "true") return toast("Ca đã được tạo trên máy chủ; không thể đổi bên ảnh. Hãy tạo ca mới.", true);
    const oldLeft = danhSachTep.L, oldRight = danhSachTep.R;
    const oldUnavailable = { ...unavailableStatus };
    danhSachTep.L = oldRight; danhSachTep.R = oldLeft;
    unavailableStatus.L = oldUnavailable.R; unavailableStatus.R = oldUnavailable.L;
    q('[data-unavailable-status="L"]').value = unavailableStatus.L || "";
    q('[data-unavailable-status="R"]').value = unavailableStatus.R || "";
    assigning = true;
    for (const anh of danhSachTep.L) { anh.side = "L"; anh.confirmed = false; anh.hint = "Đã đổi bên; xác nhận lại."; }
    for (const anh of danhSachTep.R) { anh.side = "R"; anh.confirmed = false; anh.hint = "Đã đổi bên; xác nhận lại."; }
    renderFiles("L"); renderFiles("R"); updateStatus();
    try { }
    finally { assigning = false; updateStatus(); }
    if (active()) toast("Đã đổi bên cho toàn bộ ảnh. Xác nhận lại từng ảnh trước khi phân đoạn.");
  };
  q("[name=patient-age]")?.addEventListener("input", updateStatus);
  q("[name=study-date]").addEventListener("input", () => {
    autofillState.set("studyDate", q("[name=study-date]").value, "manual"); renderProposals(); updateStatus();
  });
  q("[data-action=set-now]").onclick = () => {
    if (state.busy || running) return; q("[name=study-date]").value = nowLocal();
    autofillState.set("studyDate", q("[name=study-date]").value, "manual"); renderProposals(); updateStatus();
  };
  q("[data-action=change-patient]").onclick = () => { if (!running && !state.busy) onBack(); };
  q("[data-action=start-segmentation]").onclick = run; q("[data-action=retry-upload]").onclick = run;
  q("[data-action=cancel-upload]").onclick = () => state.controller?.abort();
  updateStatus();
  void createVisit();
  return () => { clearTimeout(visitRetryTimer); session.dispose(); state.controller?.abort(); for (const side of ["L", "R"]) for (const anh of danhSachTep[side]) anh.controller.abort(); for (const url of urls) URL.revokeObjectURL(url); root.classList.remove("intake-workspace"); };
}
