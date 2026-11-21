import { kiemTraDicom } from "./dicom-inspect.js";
import { getLateralityHint, suggestLaterality } from "./laterality-hint.js";
import { createIntakeSession, planBilateralDrop } from "./intake-session.js?v=20261104-directory";
import { autofillState, state, hasRole } from "./state.js";
import { esc, badge, button, field, modal, pageHead, icon, toast } from "./ui.js";
import { batDauHaiBen } from "./upload.js?v=20261121-intake";
import { request } from "./api.js";
import { changeExamStatus, getCasesPage } from "./cases.js";
import { examStatusFilters, examStatusLabels } from "./i18n.js";
import { openCaseAssignment } from "./case-assignment.js";
import { DEMO_PATIENTS, khoaTimKiemBenhNhan } from "./demo-patients.js";
import { validateFullName, validateBirthYear, validatePhone, validateBirthDate, validateNationalId, attachInlineValidation, ageOn } from "./form-validator.js";

const PAGE_SIZE = 20;
const WAIT_WARNING_MS = 24 * 60 * 60 * 1000;
let lastIntakeList;
const PATIENT_FILTERS = [
  ["patient_code", "Mã BN (PID)", "search"], ["visit_no", "Mã Visit", "search"],
  ["display_name", "Bệnh nhân", "search"], ["birth_year", "Năm sinh", "number"],
  ["birth_date", "Ngày sinh", "date"], ["phone", "SĐT", "search"],
  ["received_date", "Ngày tiếp nhận", "date"], ["received_by", "Bác sĩ phụ trách", "search"],
];
// Offline fixtures enter the waiting queue in source order (FIFO).
const SYNTHETIC_FIXTURE_PATIENTS = DEMO_PATIENTS.map((benhNhan, index) => ({
  id: `test-fixture-${index + 1}`,
  patient_code: benhNhan.patient_code || `PID-2611-${String(index + 1).padStart(4, "0")}`,
  name: benhNhan.name,
  age: benhNhan.age,
  exam_status: "WAITING",
  synthetic: true,
}));

function formatDateTime(isoString) {
  if (!isoString) return { date: "—", time: "" };
  const d = new Date(isoString);
  if (isNaN(d.getTime())) return { date: "—", time: "" };
  const pad = n => String(n).padStart(2, "0");
  const date = `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()}`;
  const time = `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  return { date, time };
}

export function formatPatientCode(code) {
  if (!code) return "Chưa ghi nhận";
  const str = String(code).trim();
  if (str.startsWith("BN-2026-")) {
    return "PID-2610-" + str.slice(8);
  }
  if (str.startsWith("BN-")) {
    return "PID-" + str.slice(3);
  }
  return str;
}

function lockIntakeDialog(dialog) {
  const controls = [...dialog.querySelectorAll("button, input, select")].filter(control => !control.disabled);
  const preventCancel = event => event.preventDefault();
  controls.forEach(control => { control.disabled = true; });
  dialog.addEventListener("cancel", preventCancel);
  dialog.setAttribute("aria-busy", "true");
  return () => {
    controls.forEach(control => { control.disabled = false; });
    dialog.removeEventListener("cancel", preventCancel);
    dialog.removeAttribute("aria-busy");
  };
}

export function renderIntake(root) {
  const identity = state.user?.id;
  const sessionVersion = state.sessionVersion;
  const saved = lastIntakeList?.identity === identity && lastIntakeList?.sessionVersion === sessionVersion
    ? lastIntakeList : null;
  lastIntakeList = null;
  let cleanupUpload, sequence = 0, searchTimer;
  let search = saved?.search ?? "", page = saved?.page ?? 0;
  let filters = saved?.filters ?? {}, filtersExpanded = saved?.filtersExpanded ?? false;
  let doctorScope = saved?.doctorScope ?? "mine", sort = saved?.sort ?? "", direction = saved?.direction ?? "asc";
  let disposed = false, intakeDialog;
  const active = () => !disposed && root.isConnected && identity === state.user?.id && sessionVersion === state.sessionVersion;
  const isSynthetic = () => state.capabilities?.synthetic_demo_mode === true;

  const renderList = async ({ focusSearch = false, focusFilter = "", focusSort = "" } = {}) => {
    cleanupUpload?.();
    cleanupUpload = null;
    if (!active()) return;
    const requestId = ++sequence;
    const title = "Tiếp nhận bệnh nhân";
    const description = "Danh sách bệnh nhân và ca khám buồng trứng tại cơ sở y tế.";
    const actions = isSynthetic() ? "" : button("Bắt đầu khám", "start-intake", "primary", "plus");
    const bindChoice = () => {
      root.querySelector("[data-action=start-intake]")?.addEventListener("click", openStartIntake);
    };
    let danhSachBenhNhan, total;
    if (isSynthetic()) {
      const filtered = SYNTHETIC_FIXTURE_PATIENTS.filter(benhNhan => {
        const matches = (value, term) => khoaTimKiemBenhNhan(value || "").includes(khoaTimKiemBenhNhan(term.trim()));
        return (matches(benhNhan.name, search) || matches(benhNhan.patient_code, search)) &&
          Object.entries(filters).every(([key, value]) => {
            if (!value) return true;
            if (key === "examination_status") {
              if (value === "OPEN") return ["WAITING", "IN_PROGRESS"].includes(benhNhan.exam_status);
              return benhNhan.exam_status === value;
            }
            return matches(key === "display_name" ? benhNhan.name : benhNhan[key], value);
          });
      });
      total = filtered.length;
      danhSachBenhNhan = filtered.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);
    } else {
      const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(page * PAGE_SIZE), prefer_active: "true" });
      if (doctorScope === "mine") params.set("doctor_scope", doctorScope);
      if (sort) {
        params.set("sort", sort);
        params.set("direction", direction);
      }
      const term = search.trim();
      Object.entries(filters).forEach(([key, value]) => { if (value.trim()) params.set(key === "examination_status" ? "exam_status" : key, value.trim()); });
      // Replacing the page would destroy the search input and drop keystrokes typed while
      // the request is in flight; keep it and only show the full loader on first render.
      const liveSearch = root.querySelector("#patientSearch");
      if (liveSearch) root.querySelector(".intake-patient-list")?.setAttribute("aria-busy", "true");
      else {
        root.innerHTML = pageHead(title, description, actions) +
          '<div class="banner info" role="status">Đang tải danh sách của cơ sở hiện tại…</div>';
        bindChoice();
      }
      try {
        const result = term
          ? await request(`/api/patient-directory/search?${params}`, { method: "POST", body: { search_text: term } })
          : await request(`/api/patient-directory?${params}`);
        if (!active() || requestId !== sequence) return;
        // Keep the server's priority order; it is applied before pagination.
        danhSachBenhNhan = result.items.map(benhNhan => ({ ...benhNhan, name: benhNhan.display_name }));
        total = result.total;
      } catch (error) {
        if (!active() || requestId !== sequence || error?.name === "AbortError") return;
        const retry = `<div class="banner danger" role="alert">${esc(error.message)}</div>${button("Thử lại", "retry-directory", "primary")}`;
        const results = root.querySelector(".intake-patient-list");
        if (results) {
          results.removeAttribute("aria-busy");
          results.innerHTML = retry;
        } else {
          root.innerHTML = pageHead(title, "Không tải được danh sách của cơ sở hiện tại.", actions) + retry;
          bindChoice();
        }
        root.querySelector('[data-action="retry-directory"]').onclick = () => renderList({ focusSearch, focusFilter, focusSort });
        return;
      }
    }

    const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
    if (page >= pageCount) {
      page = pageCount - 1;
      return renderList({ focusSearch, focusFilter, focusSort });
    }
    const notice = isSynthetic()
      ? '<div class="banner warning" role="status">Danh sách chỉ là dữ liệu tổng hợp cục bộ; ca tạo từ lựa chọn này không được gắn với hồ sơ bệnh nhân.</div>'
      : "";
    const filterInput = key => {
      const [, label, type] = PATIENT_FILTERS.find(([name]) => name === key);
      return `<label class="intake-filter-field"><span>${label}</span><input data-patient-filter="${key}" aria-label="Lọc ${label}" type="${type}" value="${esc(filters[key] || "")}"${type === "number" ? ' min="1900" max="2100" step="1" placeholder="VD: 1990"' : type === "search" ? ` maxlength="${key === "phone" ? 30 : 120}" placeholder="${key === "display_name" ? "Nhập họ và tên" : key === "received_by" ? "Nhập tên bác sĩ" : key === "phone" ? "Nhập số điện thoại" : "Nhập mã"}"` : ""}></label>`;
    };
    const detailCount = PATIENT_FILTERS.filter(([key]) => filters[key]?.trim()).length;
    const filterBar = `<section class="intake-filters" aria-label="Bộ lọc bệnh nhân">
      <div class="intake-filters-main">
        <label class="intake-filter-field intake-filter-search"><span>Tìm bệnh nhân</span><input id="patientSearch" type="search" maxlength="120" autocomplete="off" placeholder="${isSynthetic() ? "Nhập tên hoặc mã PID" : "Nhập họ tên, CCCD hoặc PID"}" value="${esc(search)}"></label>
        <label class="intake-filter-field"><span>Trạng thái</span><select data-patient-filter="examination_status" aria-label="Lọc trạng thái">${examStatusFilters.map(([value, label]) => `<option value="${value}"${filters.examination_status === value ? " selected" : ""}>${label}</option>`).join("")}</select></label>
        ${isSynthetic() ? "" : `<label class="intake-filter-field"><span>Bác sĩ</span><select id="intakeDoctorScope"><option value="mine"${doctorScope === "mine" ? " selected" : ""}>Ca của tôi</option><option value="all"${doctorScope === "all" ? " selected" : ""}>Tất cả bác sĩ</option></select></label>`}
        <button type="button" class="btn small" data-action="clear-patient-filters">Xóa bộ lọc</button>
      </div>
      <details class="intake-filter-details"${filtersExpanded ? " open" : ""}><summary>Lọc chi tiết${detailCount ? ` <span class="badge secondary">${detailCount}</span>` : ""}</summary><div class="intake-filter-grid">${PATIENT_FILTERS.map(([key]) => filterInput(key)).join("")}</div></details>
    </section>`;
    const sortHeader = (label, key) => isSynthetic()
      ? `<th scope="col">${label}</th>`
      : `<th scope="col"${sort === key ? ` aria-sort="${direction === "asc" ? "ascending" : "descending"}"` : ""}><button type="button" class="intake-sort" data-intake-sort="${key}" aria-label="Sắp xếp theo ${label.toLowerCase()}">${label} <span aria-hidden="true">${sort !== key ? "↕" : direction === "asc" ? "↑" : "↓"}</span></button></th>`;
    const filterHeaders = sortHeader("Mã BN", "patient_code") + '<th scope="col">Mã Visit</th>' +
      sortHeader("Họ tên", "display_name") + `<th scope="col">${isSynthetic() ? "Tuổi mẫu" : "Ngày sinh (Tuổi)"}</th><th scope="col">SĐT</th>` +
      sortHeader("Ngày tiếp nhận", "received_at") + '<th scope="col">Bác sĩ phụ trách</th><th scope="col">Trạng thái</th><th scope="col">Thao tác</th>';
    root.innerHTML = pageHead(title, description, actions) + notice +
      filterBar +
      `<section class="panel intake-list-panel"><div class="panel-head"><h2>${isSynthetic() ? "Hồ sơ mẫu" : "Danh sách bệnh nhân"}</h2><span class="badge">${total} hồ sơ</span></div><div class="table-wrap intake-patient-list" role="region" aria-label="Danh sách bệnh nhân" tabindex="0"><table role="table" aria-label="Danh sách bệnh nhân"><colgroup>${["pid", "visit", "name", "dob", "phone", "received", "doctor", "status", "actions"].map(column => `<col class="intake-col-${column}">`).join("")}</colgroup><thead role="rowgroup"><tr role="row">${filterHeaders}</tr></thead><tbody role="rowgroup">${danhSachBenhNhan.map((benhNhan, index) => {
        const examined = benhNhan.exam_status === "COMPLETED";
        const patientPid = formatPatientCode(benhNhan.patient_code);
        let dobDateText = "";
        let dobAgeText = "";
        if (isSynthetic()) {
          dobDateText = `${benhNhan.age} tuổi`;
        } else if (benhNhan.birth_date) {
          dobDateText = benhNhan.birth_date.split("-").reverse().join("/");
          const age = ageOn(benhNhan.birth_date);
          if (age != null) {
            dobAgeText = `(${age} tuổi)`;
          }
        } else if (benhNhan.birth_year) {
          dobDateText = String(benhNhan.birth_year);
          dobAgeText = `(${new Date().getFullYear() - Number(benhNhan.birth_year)} tuổi)`;
        } else {
          dobDateText = "Chưa ghi nhận";
        }
        const dobDisplay = dobAgeText
          ? `<span class="intake-dob"><span class="intake-dob-date">${esc(dobDateText)}</span><span class="intake-dob-age">${esc(dobAgeText)}</span></span>`
          : `<span class="intake-dob${dobDateText === "Chưa ghi nhận" ? " muted" : ""}"><span class="intake-dob-date">${esc(dobDateText)}</span></span>`;
        const canSelect = isSynthetic() || benhNhan.responsible_doctor_id === identity;
        const choosePatient = `<button class="btn small primary intake-btn-action" type="button" data-select="${index}">${!benhNhan.study_id ? "Chọn hồ sơ" : examined ? "Xem kết quả" : benhNhan.exam_status === "WAITING" ? "Bắt đầu khám" : "Tiếp tục khám"}</button>`;
        const actionButton = examined && canStartVisit(benhNhan.responsible_doctor_id)
          ? `<button class="btn small intake-btn-action intake-btn-view" type="button" data-view-case="${esc(benhNhan.study_id || "")}" title="Xem lại kết quả ca khám">${icon("eye", 14)} <span>Xem kết quả</span></button>`
          : canSelect ? choosePatient
          : `<button class="btn small intake-btn-action" type="button" data-view-patient="${index}">Chỉ xem</button>`;
        const { date: receivedDate, time: receivedTime } = formatDateTime(benhNhan.received_at);
        const receivedDisplay = receivedTime
          ? `<time class="intake-datetime" datetime="${esc(benhNhan.received_at)}" title="${esc(benhNhan.received_at)}"><span class="intake-date">${esc(receivedDate)}</span><span class="intake-time">${esc(receivedTime)}</span></time>`
          : esc(receivedDate);
        const waitWarning = benhNhan.exam_status === "WAITING" &&
          Date.now() - Date.parse(benhNhan.received_at) > WAIT_WARNING_MS
          ? '<span class="badge warning">Chờ trên 24 giờ</span>' : "";
        return `<tr role="row"><td role="cell" data-label="Mã BN"><span class="badge secondary mono intake-pid-badge">${esc(patientPid)}</span></td><td role="cell" data-label="Mã Visit"><span class="intake-visit-code" tabindex="0" title="${esc(benhNhan.visit_no || "—")}"><span>${esc(benhNhan.visit_no || "—")}</span></span></td><td role="cell" data-label="Bệnh nhân">${isSynthetic() ? `<strong class="intake-patient-name">${esc(benhNhan.name)}</strong>` : `<a class="intake-patient-name" href="#intake/${encodeURIComponent(benhNhan.id)}" aria-label="Xem lịch sử của ${esc(benhNhan.name)}">${esc(benhNhan.name)}</a>`}</td><td role="cell" data-label="Ngày sinh (Tuổi)">${dobDisplay}</td><td role="cell" data-label="SĐT"><span class="intake-phone">${esc(benhNhan.phone || "—")}</span></td><td role="cell" data-label="Ngày tiếp nhận">${receivedDisplay}</td><td role="cell" data-label="Bác sĩ phụ trách"><span class="intake-doctor">${esc(benhNhan.received_by || "—")}</span></td><td role="cell" data-label="Trạng thái">${badge(benhNhan.exam_status, "intake-status-pill")}${waitWarning}</td><td role="cell" data-label="Thao tác"><div class="table-actions-compact intake-actions">${actionButton}${isSynthetic() || examined || !canEditDirectory(benhNhan) ? "" : `<button class="btn small icon-only intake-btn-edit" type="button" data-edit-patient="${esc(benhNhan.id)}" title="Sửa hồ sơ" aria-label="Sửa thông tin ${esc(benhNhan.name)}">${icon("edit", 15)}</button>`}</div></td></tr>`;
      }).join("")}</tbody></table>${danhSachBenhNhan.length ? "" : `<p class="muted">${search.trim() || Object.values(filters).some(Boolean) ? "Không tìm thấy hồ sơ phù hợp." : "Chưa có hồ sơ trong danh sách."}</p>`}</div></section>` +
      `<div class="actions"><button type="button" class="btn small" id="patientPrev" ${page === 0 ? "disabled" : ""}>Trang trước</button><span role="status">Trang ${page + 1} / ${pageCount}</span><button type="button" class="btn small" id="patientNext" ${page + 1 >= pageCount ? "disabled" : ""}>Trang sau</button></div>`;

    const searchInput = root.querySelector("#patientSearch");
    root.querySelector(".intake-filter-details").addEventListener("toggle", event => {
      filtersExpanded = event.target.open;
    });
    searchInput.oninput = event => {
      search = event.target.value;
      page = 0;
      sequence++;
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => renderList({ focusSearch: true }), 180);
    };
    if (focusSearch) {
      searchInput.focus();
      searchInput.setSelectionRange(searchInput.value.length, searchInput.value.length);
    }
    root.querySelectorAll("[data-patient-filter]").forEach(input => {
      input.addEventListener(input.tagName === "SELECT" || input.type === "date" ? "change" : "input", () => {
        if (!input.checkValidity()) return;
        filters[input.dataset.patientFilter] = input.value;
        page = 0;
        sequence++;
        clearTimeout(searchTimer);
        searchTimer = setTimeout(() => renderList({ focusFilter: input.dataset.patientFilter }), 250);
      });
    });
    if (focusFilter) {
      const input = root.querySelector(`[data-patient-filter="${focusFilter}"]`);
      input?.focus();
      if (input?.type === "search") input.setSelectionRange(input.value.length, input.value.length);
    }
    const scopeSelect = root.querySelector("#intakeDoctorScope");
    if (scopeSelect) scopeSelect.onchange = () => {
      doctorScope = scopeSelect.value;
      page = 0;
      clearTimeout(searchTimer);
      renderList().then(() => root.querySelector("#intakeDoctorScope")?.focus());
    };
    root.querySelectorAll("[data-intake-sort]").forEach(header => {
      header.onclick = () => {
        const key = header.dataset.intakeSort;
        if (sort === key && direction === "desc") {
          sort = "";
          direction = "asc";
        } else {
          direction = sort === key ? "desc" : "asc";
          sort = key;
        }
        page = 0;
        clearTimeout(searchTimer);
        renderList({ focusSort: key });
      };
    });
    if (focusSort) root.querySelector(`[data-intake-sort="${focusSort}"]`)?.focus();
    root.querySelector('[data-action="clear-patient-filters"]').onclick = () => {
      clearTimeout(searchTimer);
      filters = {};
      search = "";
      doctorScope = "mine";
      sort = "";
      direction = "asc";
      page = 0;
      renderList({ focusSearch: true });
    };
    root.querySelector("#patientPrev").onclick = () => { page--; renderList(); };
    root.querySelector("#patientNext").onclick = () => { page++; renderList(); };
    root.querySelectorAll("[data-select]").forEach(element => {
      element.onclick = async () => {
        const benhNhan = danhSachBenhNhan[Number(element.dataset.select)];
        if (!benhNhan.study_id) return openUpload(benhNhan);
        try { await continueExam(benhNhan); }
        catch (error) { if (active()) toast(error.message, true); }
      };
    });
    root.querySelectorAll("[data-view-case]").forEach(button => {
      button.onclick = () => { location.hash = `#viewer/${encodeURIComponent(button.dataset.viewCase)}`; };
    });
    root.querySelectorAll("[data-view-patient]").forEach(button => {
      button.onclick = () => {
        const row = danhSachBenhNhan[Number(button.dataset.viewPatient)];
        intakeDialog = modal("Xem thông tin tiếp nhận", `<p><strong>${esc(row.name)}</strong></p><p>${esc(formatPatientCode(row.patient_code))} · ${esc(row.visit_no || "Chưa có mã ca")}</p><p>${esc(row.received_by || "Chưa phân công")} · ${esc(examStatusLabels[row.exam_status] || "")}</p><button class="btn" value="cancel">Đóng</button>`);
      };
    });

    bindChoice();
    root.querySelectorAll("[data-edit-patient]").forEach(element => {
      element.onclick = () => {
        const benhNhan = danhSachBenhNhan.find(row => row.id === element.dataset.editPatient);
        if (benhNhan) openPatientModal(benhNhan);
      };
    });
  };

  const canStartVisit = doctorId => doctorId === identity || (hasRole("DOCTOR") && hasRole("ADMIN"));
  const canCreateExam = patient => canStartVisit(patient.intake_doctor_id ?? patient.directory_doctor_id);
  const canEditDirectory = patient => canStartVisit(patient.directory_doctor_id || patient.responsible_doctor_id);
  function openUpload(benhNhan, study = null) {
    clearTimeout(searchTimer);
    sequence++;
    cleanupUpload?.();
    cleanupUpload = hienThiTaiLen(root, benhNhan, () => renderList(), study);
  }
  async function startAndOpen(study, benhNhan = null) {
    if (study.assignee_id === state.user?.id && study.exam_status === "WAITING") {
      await changeExamStatus(study, "start");
      location.hash = "#viewer/" + encodeURIComponent(study.study_id);
    } else {
      openUpload(benhNhan || study, study);
    }
  }
  async function continueExam(benhNhan) {
    const study = await request(`/api/cases/${encodeURIComponent(benhNhan.study_id)}`);
    if (!active()) return;
    if (study.exam_status === "WAITING") await changeExamStatus(study, "start");
    if (!active()) return;
    if (study.exam_status === "IN_PROGRESS" && !study.images?.length) {
      openUpload(benhNhan, study);
    } else {
      location.hash = `#viewer/${encodeURIComponent(benhNhan.study_id)}`;
    }
  }
  const openAssignmentModal = existingPatient => openCaseAssignment(existingPatient.study_id, {
    active, onSaved: () => renderList(), onConflict: () => renderList(),
    onEditDemographics: canEditDirectory(existingPatient) ? () => openPatientModal(existingPatient, true) : null,
  });
  const openPatientModal = async (existingPatient, demographicsOnly = false) => {
    if (existingPatient?.study_id && !demographicsOnly && canStartVisit(existingPatient.responsible_doctor_id)) {
      return openAssignmentModal(existingPatient);
    }
    if (!existingPatient || existingPatient.exam_status === "COMPLETED" || !canEditDirectory(existingPatient)) return;
    const doctorLocked = demographicsOnly || !hasRole("ADMIN");
    let doctors;
    try {
      doctors = await request("/api/patient-directory/doctors");
    } catch (error) {
      if (active()) toast(`Không tải được danh sách bác sĩ: ${error.message}`, true);
      return;
    }
    if (!active()) return;
    const formDialog = intakeDialog = modal(`Sửa hồ sơ · ${existingPatient.name}`,
      `<p class="small">Mã hồ sơ: ${esc(formatPatientCode(existingPatient.patient_code) || "—")}</p>` +
      patientFormFields(existingPatient, doctors, doctorLocked) +
      '<p class="form-error" data-patient-error role="alert" hidden></p><div class="actions">' +
      '<button class="btn" value="cancel">Hủy</button><button class="btn primary" type="submit">Lưu thay đổi</button></div>',
      async (event, dialog) => {
        if (!active()) return dialog.close();
        const { body, error: invalid } = patientRequestBody(Object.fromEntries(new FormData(event.target)), doctorLocked);
        const error = dialog.querySelector("[data-patient-error]");
        if (invalid) {
          error.textContent = invalid;
          error.hidden = false;
          return;
        }
        const unlock = lockIntakeDialog(dialog);
        error.hidden = true;
        try {
          await request(`/api/patient-directory/${encodeURIComponent(existingPatient.id)}`, {
            method: "PUT",
            body: { ...body, expected_version: existingPatient.version },
          });
          if (!active()) return dialog.close();
          dialog.close();
          toast("Đã lưu hồ sơ trong danh sách của cơ sở.");
          await renderList();
        } catch (requestError) {
          error.textContent = requestError.message;
          error.hidden = false;
        } finally { unlock(); }
      });
    attachPatientValidation(formDialog.querySelector("form"));
  };

  // One dialog for the whole intake: each step only swaps the body, so nothing stacks or navigates away.
  function openStartIntake() {
    const w = { step: "choose", history: [], term: "", results: null, total: 0, patient: null, cases: [], form: {},
      candidates: [], hard: false, ackSignature: "", attemptedSignature: "", confirmNewCase: false,
      confirmClose: false, busy: false, searchSeq: 0, doctors: null, key: crypto.randomUUID(), caseKey: null };
    let searchTimer;
    const listeners = new AbortController();
    const dialog = intakeDialog = modal("Tiếp nhận khách hàng",
      '<div class="intake-wizard"><div class="intake-wizard-nav"><button type="button" class="btn small" data-action="intake-back">← Quay lại</button>' +
      '<strong data-wizard-step aria-live="polite"></strong></div><div data-wizard-body></div>' +
      '<p class="form-error" data-wizard-error role="alert" hidden></p><div class="actions intake-wizard-footer" data-wizard-footer></div></div>',
      () => {
        if (w.busy) return;
        if (w.step === "form") saveNew();
        else if (w.step === "search") { clearTimeout(searchTimer); runSearch(); }
      });
    const $ = selector => dialog.querySelector(selector);
    dialog.classList.add("intake-wizard-dialog");
    dialog.addEventListener("cancel", event => { event.preventDefault(); requestClose(); }, { signal: listeners.signal });
    dialog.addEventListener("close", () => {
      clearTimeout(searchTimer);
      w.searchSeq++;
      dialog.classList.remove("intake-wizard-dialog");
      listeners.abort();
    }, { signal: listeners.signal });
    $(".dialog-head [value=cancel]").onclick = requestClose;
    $("[data-action=intake-back]").onclick = back;

    const live = () => active() && dialog.open && dialog.classList.contains("intake-wizard-dialog");
    const showError = message => {
      const target = $("[data-wizard-error]");
      target.textContent = message || "";
      target.hidden = !message;
    };
    const signature = () => JSON.stringify(w.form);
    const dirty = () => Boolean(w.term.trim()) ||
      ["display_name", "birth_date", "national_id", "phone"].some(name => String(w.form[name] || "").trim());
    function saveForm() {
      if (w.step === "form" && $("[name=display_name]")) w.form = Object.fromEntries(new FormData($("form")));
    }
    function go(step) {
      saveForm();
      w.history.push(w.step);
      w.step = step;
      render();
    }
    function back() {
      if (w.busy || !w.history.length) return;
      saveForm();
      w.step = w.history.pop();
      render();
    }
    function requestClose() {
      if (w.busy) return;
      saveForm();
      if (!dirty() || w.confirmClose) return dialog.close("cancel");
      w.confirmClose = true;
      renderFooter();
    }
    async function busy(task) {
      w.busy = true;
      showError("");
      const unlock = lockIntakeDialog(dialog);
      try { await task(); }
      catch (error) { if (live() && error?.name !== "AbortError") showError(error.message); }
      finally { w.busy = false; unlock(); }
    }
    const footerButton = (label, action, kind = "") =>
      `<button type="${action === "submit" ? "submit" : "button"}" class="btn ${kind}" data-wizard-action="${action}">${esc(label)}</button>`;
    function renderFooter() {
      const footer = $("[data-wizard-footer]");
      if (w.confirmClose) {
        footer.innerHTML = '<p class="small" role="alert">Thông tin chưa lưu sẽ bị mất khi đóng.</p>' +
          footerButton("Tiếp tục chỉnh sửa", "keep-editing", "primary") + footerButton("Hủy thay đổi và đóng", "discard");
      } else if (w.step === "form") {
        footer.innerHTML = footerButton("Hủy", "close") + footerButton("Lưu và bắt đầu khám", "submit", "primary");
      } else if (w.step === "similar" && !w.hard) {
        footer.innerHTML = footerButton("Sửa thông tin", "back") + footerButton("Đây là khách hàng khác, tiếp tục lưu", "save-anyway");
      } else {
        footer.innerHTML = footerButton("Hủy", "close");
      }
      footer.querySelectorAll("[data-wizard-action]").forEach(control => {
        const action = control.dataset.wizardAction;
        if (action === "submit") return;
        control.onclick = {
          "keep-editing": () => { w.confirmClose = false; renderFooter(); },
          discard: () => dialog.close("cancel"),
          close: requestClose,
          back,
          "save-anyway": () => { w.ackSignature = signature(); saveNew(); },
        }[action];
      });
    }
    const describePatient = patient => {
      const parts = [formatPatientCode(patient.patient_code)];
      if (patient.birth_year) parts.push(`Năm sinh ${patient.birth_year}`);
      parts.push(GENDER_LABELS[patient.gender] || "Chưa rõ giới tính");
      parts.push(patient.has_national_id ? "CCCD đã ghi nhận" : "Chưa có CCCD");
      if (patient.phone) parts.push(`SĐT ${maskPhone(patient.phone)}`);
      return parts.map(esc).join(" · ");
    };
    const patientRow = (patient, index, label) => `<li><button type="button" class="btn intake-wizard-row" data-pick="${index}">` +
      `<span><strong>${esc(patient.display_name)}</strong><small>${describePatient(patient)}</small></span>` +
      `<span class="intake-wizard-row-end">${["WAITING", "IN_PROGRESS"].includes(patient.exam_status) && patient.study_id ? badge(patient.exam_status) : ""}<span class="btn small primary">${label}</span></span></button></li>`;

    function render() {
      if (!live()) return;
      w.confirmClose = false;
      $("[data-wizard-step]").textContent = WIZARD_STEPS[w.step];
      $("[data-action=intake-back]").hidden = !w.history.length;
      showError("");
      const body = $("[data-wizard-body]");
      if (w.step === "choose") {
        const option = (action, symbol, label, description) =>
          `<button class="btn intake-choice" type="button" data-action="${action}" aria-describedby="intake-choice-${action}">${icon(symbol, 24)}<span><strong>${label}</strong><small id="intake-choice-${action}">${description}</small></span></button>`;
        body.innerHTML = "<p>Bạn muốn bắt đầu khám cho khách hàng nào?</p><div class=\"intake-choices\">" +
          option("existing-patient", "users", "Khách hàng cũ", "Khách hàng đã có hồ sơ. Tìm kiếm để tiếp tục ca khám hoặc tạo ca khám mới.") +
          option("new-patient", "plus", "Khách hàng mới", "Khách hàng chưa có hồ sơ. Nhập thông tin để đăng ký và bắt đầu khám.") + "</div>";
        $("[data-action=existing-patient]").onclick = () => go("search");
        $("[data-action=new-patient]").onclick = () => go("form");
      } else if (w.step === "search") {
        body.innerHTML = '<label class="field"><span>Tìm theo họ tên, CCCD hoặc mã hồ sơ (PID)</span>' +
          `<input id="intakeWizardSearch" type="search" maxlength="120" autocomplete="off" value="${esc(w.term)}"></label>` +
          '<div data-search-results aria-live="polite"></div>';
        const input = $("#intakeWizardSearch");
        input.oninput = () => {
          w.term = input.value;
          w.searchSeq++;
          clearTimeout(searchTimer);
          searchTimer = setTimeout(runSearch, 250);
        };
        input.focus();
        renderResults();
      } else if (w.step === "patient") {
        renderPatient();
      } else if (w.step === "form") {
        renderForm();
      } else if (w.step === "similar") {
        body.innerHTML = (w.hard
          ? '<div class="banner warning" role="alert">Đã có hồ sơ trùng CCCD hoặc trùng họ tên, ngày sinh và số điện thoại. Không tạo hồ sơ thứ hai; chọn hồ sơ hiện có để tiếp tục.</div>'
          : '<div class="banner warning" role="alert">Phát hiện hồ sơ có thông tin tương tự. Đối chiếu trước khi lưu; hệ thống không tự hợp nhất hay ghi đè hồ sơ.</div>') +
          (w.candidates.length
            ? `<ul class="intake-wizard-list">${w.candidates.map((patient, index) => patientRow(patient, index, "Sử dụng hồ sơ hiện có")).join("")}</ul>`
            : '<p class="muted">Hồ sơ trùng nằm ngoài phạm vi bạn được xem. Liên hệ quản trị viên để xác minh.</p>');
        body.querySelectorAll("[data-pick]").forEach(control => {
          control.onclick = () => selectPatient(w.candidates[Number(control.dataset.pick)]);
        });
      }
      renderFooter();
    }

    function renderResults() {
      const target = $("[data-search-results]");
      if (!target) return;
      const term = w.term.trim();
      if (!term) {
        target.innerHTML = '<p class="small muted">Nhập họ tên, số CCCD (12 chữ số) hoặc PID để tìm hồ sơ.</p>';
        return;
      }
      if (!w.results) {
        target.innerHTML = '<p class="small" role="status">Đang tìm kiếm…</p>';
        return;
      }
      if (!w.results.length) {
        target.innerHTML = '<p><strong>Không tìm thấy hồ sơ phù hợp</strong></p><div class="actions">' +
          button("Thử tìm kiếm lại", "retry-search") + button("Tạo hồ sơ khách hàng mới", "search-to-new", "primary") + "</div>";
        target.querySelector("[data-action=retry-search]").onclick = () => { $("#intakeWizardSearch").select(); };
        target.querySelector("[data-action=search-to-new]").onclick = () => {
          // Reuse the query only where it unambiguously is that field; never invent identity data.
          if (/^\d{12}$/.test(term)) w.form.national_id ||= term;
          else if (!/^(PID|BN)-/i.test(term) && !/\d/.test(term)) w.form.display_name ||= term;
          go("form");
        };
        return;
      }
      // shortcut: first page only; refining the query narrows long lists. Add paging if facilities outgrow it.
      target.innerHTML = `<ul class="intake-wizard-list">${w.results.map((patient, index) => patientRow(patient, index, "Chọn hồ sơ")).join("")}</ul>` +
        (w.total > w.results.length ? `<p class="small muted">Hiển thị ${w.results.length} / ${w.total} hồ sơ. Nhập thêm thông tin để thu hẹp.</p>` : "");
      target.querySelectorAll("[data-pick]").forEach(control => {
        control.onclick = () => selectPatient(w.results[Number(control.dataset.pick)]);
      });
    }
    async function runSearch() {
      const term = w.term.trim();
      const requestId = ++w.searchSeq;
      w.results = null;
      renderResults();
      if (!term) return;
      try {
        const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: "0", prefer_active: "true" });
        const result = await request(`/api/patient-directory/search?${params}`, { method: "POST", body: { search_text: term } });
        if (!live() || requestId !== w.searchSeq) return;
        w.results = result.items;
        w.total = result.total;
        renderResults();
      } catch (error) {
        if (!live() || requestId !== w.searchSeq || error?.name === "AbortError") return;
        $("[data-search-results]").innerHTML = `<div class="banner danger" role="alert">${esc(error.message)}</div>${button("Thử lại", "retry-search")}`;
        $("[data-action=retry-search]").onclick = runSearch;
      }
    }

    function selectPatient(patient) {
      w.patient = patient;
      w.cases = null;
      w.confirmNewCase = false;
      w.caseKey = crypto.randomUUID();
      if (w.step !== "patient") go("patient");
      else renderPatient();
      busy(async () => {
        // Re-read the record and its open cases: the search row may be stale.
        const [fresh, open] = await Promise.all([
          request(`/api/patient-directory/${encodeURIComponent(patient.id)}`),
          getCasesPage({ patient_directory_id: patient.id, status: "OPEN" }, { limit: 20 }),
        ]);
        if (!live() || w.patient !== patient) return;
        w.patient = fresh;
        w.cases = open.items;
        // Case search is scoped to the user's own cases; still surface another doctor's open case read-only.
        if (fresh.study_id && fresh.exam_status !== "COMPLETED" && !w.cases.some(item => item.study_id === fresh.study_id)) {
          w.cases.push({ study_id: fresh.study_id, visit_no: fresh.visit_no, exam_status: fresh.exam_status,
            assignee_id: fresh.responsible_doctor_id, assigned_physician_name: fresh.received_by, created_at: fresh.received_at });
        }
        renderPatient();
      }).then(() => {
        if (live() && w.patient === patient && !w.cases) {
          $("[data-wizard-body]").insertAdjacentHTML("beforeend", button("Thử lại", "retry-patient"));
          $("[data-action=retry-patient]").onclick = () => selectPatient(patient);
        }
      });
    }
    function renderPatient() {
      const patient = w.patient;
      const body = $("[data-wizard-body]");
      if (!w.cases) {
        body.innerHTML = `<section class="intake-wizard-summary"><strong>${esc(patient.display_name)}</strong><p class="small">${describePatient(patient)}</p></section>` +
          '<p class="small" role="status">Đang kiểm tra hồ sơ và ca khám…</p>';
        return;
      }
      const createAllowed = canCreateExam(patient);
      const caseRow = (item, index) => {
        const { date, time } = formatDateTime(item.created_at);
        const mine = item.assignee_id === identity;
        return `<li class="intake-wizard-case"><span><strong class="mono">${esc(item.visit_no || "Chưa cấp mã ca")}</strong>` +
          `<small>Tạo ${esc(date)} ${esc(time)} · Bác sĩ phụ trách: ${esc(item.assigned_physician_name || "Chưa phân công")}</small></span>` +
          `<span class="intake-wizard-row-end">${badge(item.exam_status)}${mine
            ? `<button type="button" class="btn small primary" data-continue="${index}">Tiếp tục ca khám</button>`
            : '<span class="small muted">Bác sĩ khác đang phụ trách</span>'}</span></li>`;
      };
      body.innerHTML = `<section class="intake-wizard-summary"><strong>${esc(patient.display_name)}</strong><p class="small">${describePatient(patient)}</p></section>` +
        (w.cases.length ? `<h3>Ca khám đang thực hiện</h3><ul class="intake-wizard-list">${w.cases.map(caseRow).join("")}</ul>`
          : '<p>Khách hàng chưa có ca khám đang thực hiện.</p>') +
        (w.confirmNewCase ? `<div class="banner warning" role="alert">Khách hàng đang có ${w.cases.length} ca chưa hoàn tất. Chỉ tạo thêm ca khi đây là lần khám khác.</div>` : "") +
        (!createAllowed ? '<p class="small muted">Chỉ bác sĩ phụ trách hồ sơ được tạo ca khám mới.</p>'
          : `<div class="actions">${w.confirmNewCase
            ? footerButton("Không tạo", "cancel-new-case") + footerButton("Vẫn tạo ca khám mới", "create-case", "primary")
            : footerButton("+ Tạo ca khám mới", "create-case", w.cases.some(item => item.assignee_id === identity) ? "" : "primary")}</div>`);
      body.querySelectorAll("[data-continue]").forEach(control => {
        control.onclick = () => busy(async () => {
          const item = w.cases[Number(control.dataset.continue)];
          await continueExam({ ...patient, name: patient.display_name, study_id: item.study_id, received_by: item.assigned_physician_name });
          if (dialog.open) dialog.close();
        });
      });
      const cancelNew = body.querySelector("[data-wizard-action=cancel-new-case]");
      if (cancelNew) cancelNew.onclick = () => { w.confirmNewCase = false; renderPatient(); };
      const create = body.querySelector("[data-wizard-action=create-case]");
      if (create) create.onclick = () => {
        if (w.cases.length && !w.confirmNewCase) {
          w.confirmNewCase = true;
          return renderPatient();
        }
        busy(async () => {
          const study = await request("/api/cases", {
            method: "POST",
            headers: { "Idempotency-Key": w.caseKey },
            body: { patient_directory_id: patient.id, study_date: nowLocal() },
          });
          if (!active()) return;
          if (dialog.open) dialog.close();
          await startAndOpen(study, { ...patient, name: patient.display_name, received_by: null });
        });
      };
    }

    async function renderForm() {
      const body = $("[data-wizard-body]");
      if (!w.doctors) {
        body.innerHTML = '<p class="small" role="status">Đang tải biểu mẫu…</p>';
        try { w.doctors = await request("/api/patient-directory/doctors"); }
        catch (error) {
          if (!live() || w.step !== "form") return;
          body.innerHTML = `<div class="banner danger" role="alert">Không tải được danh sách bác sĩ: ${esc(error.message)}</div>${button("Thử lại", "retry-form")}`;
          $("[data-action=retry-form]").onclick = renderForm;
          return;
        }
        if (!live() || w.step !== "form") return;
      }
      body.innerHTML = '<p class="small muted">Mã hồ sơ (PID) và mã ca khám do hệ thống tự cấp khi lưu.</p>' +
        patientFormFields(null, w.doctors, false);
      for (const [name, value] of Object.entries(w.form)) {
        const input = body.querySelector(`[name="${name}"]`);
        if (input) input.value = value;
      }
      attachPatientValidation($("form"));
      body.querySelector("[name=display_name]").focus();
    }
    async function lookupSimilar(form) {
      const searches = [request("/api/patient-directory/search?limit=20", { method: "POST", body: { search_text: form.display_name.trim() } })];
      if (form.national_id) searches.push(request("/api/patient-directory/search?limit=5", { method: "POST", body: { search_text: form.national_id } }));
      const [byName, byNationalId] = await Promise.all(searches);
      const sameName = patient => khoaTimKiemBenhNhan(patient.display_name) === khoaTimKiemBenhNhan(form.display_name.trim());
      const hard = new Map((byNationalId?.items || []).map(patient => [patient.id, patient]));
      const suspected = new Map();
      for (const patient of byName.items.filter(sameName)) {
        const sameBirth = patient.birth_date === form.birth_date;
        if (sameBirth && patient.phone === form.phone) hard.set(patient.id, patient);
        else if (sameBirth || patient.phone === form.phone || patient.birth_year === Number(form.birth_date.slice(0, 4))) suspected.set(patient.id, patient);
      }
      return hard.size ? { hard: true, candidates: [...hard.values()] } : { hard: false, candidates: [...suspected.values()] };
    }
    function saveNew() {
      saveForm();
      const { body, error } = patientRequestBody(w.form, false);
      if (error) {
        if (w.step !== "form") { w.history.pop(); w.step = "form"; render(); }
        return showError(error);
      }
      busy(async () => {
        const current = signature();
        // A retry after an unknown outcome replays the same idempotency key; skip the pre-check so the
        // server can return the record it may already have created instead of flagging it as a duplicate.
        if (current !== w.attemptedSignature && current !== w.ackSignature) {
          const similar = await lookupSimilar(w.form);
          if (!live()) return;
          if (similar.candidates.length) {
            Object.assign(w, similar);
            if (w.step !== "similar") go("similar"); else render();
            return;
          }
        }
        w.attemptedSignature = current;
        let result;
        try {
          result = await request("/api/patient-directory?start_exam=true", {
            method: "POST", headers: { "Idempotency-Key": w.key }, body,
          });
        } catch (error) {
          if (error?.status === 409 && /trùng/.test(error.message)) {
            w.attemptedSignature = "";
            const similar = await lookupSimilar(w.form);
            if (!live()) return;
            Object.assign(w, similar, { hard: true });
            if (w.step !== "similar") go("similar"); else render();
            return;
          }
          if (![0, 408].includes(error?.status) && error?.status < 500) w.attemptedSignature = "";
          if (w.step !== "form") { w.history.pop(); w.step = "form"; render(); }
          throw error;
        }
        if (!active()) return;
        if (dialog.open) dialog.close();
        toast("Đã tạo hồ sơ và ca khám.");
        await startAndOpen({ ...result, assignee_id: result.responsible_doctor_id, review_revision: result.assignment_revision },
          { ...result, name: result.display_name });
      });
    }

    render();
  }

  renderList();
  return () => {
    lastIntakeList = { identity, sessionVersion, search, page, filters, filtersExpanded, doctorScope, sort, direction };
    disposed = true;
    clearTimeout(searchTimer);
    sequence++;
    if (intakeDialog?.open) intakeDialog.close();
    cleanupUpload?.();
  };
}
const GENDER_LABELS = { female: "Nữ", male: "Nam", other: "Khác" };
const WIZARD_STEPS = {
  choose: "Chọn hình thức tiếp nhận", search: "Tìm kiếm khách hàng", patient: "Hồ sơ và ca khám",
  form: "Thông tin khách hàng mới", similar: "Kiểm tra hồ sơ trùng",
};
const maskPhone = phone => phone && phone.length > 6
  ? phone.slice(0, 3) + "*".repeat(phone.length - 6) + phone.slice(-3) : phone || "—";

// The one patient form, shared by the intake window (create) and the edit dialog.
function patientFormFields(existingPatient, doctors, doctorLocked) {
  const selectedDoctorId = existingPatient
    ? existingPatient.directory_doctor_id || existingPatient.responsible_doctor_id
    : state.user.id;
  const selectedGender = existingPatient?.gender || "female";
  return '<p class="small muted">Lưu thông tin định danh và năm sinh phục vụ quản lý hồ sơ tại cơ sở y tế.</p>' +
    field("Họ và tên", "display_name", "text", existingPatient?.name || "", 'required maxlength="120" autocomplete="name"') +
    `<label class="field">Bác sĩ phụ trách<select name="responsible_doctor_id" ${doctorLocked ? "disabled" : "required"}><option value="">${doctors.length ? "Chọn bác sĩ phụ trách" : "Chưa có bác sĩ đang hoạt động tại cơ sở"}</option>${doctors.filter(doctor => hasRole("ADMIN") || doctor.id === state.user.id || doctor.id === selectedDoctorId).map(doctor => `<option value="${esc(doctor.id)}"${doctor.id === selectedDoctorId ? " selected" : ""}>${esc(doctor.full_name)}</option>`).join("")}</select></label>` +
    field("Ngày sinh", "birth_date", "date", existingPatient?.birth_date || "", `required min="1900-01-01" max="${new Date().toLocaleDateString("en-CA")}"`) +
    field("CCCD", "national_id", "text", "", `${existingPatient?.has_national_id ? "" : "required"} inputmode="numeric" pattern="[0-9]{12}" maxlength="12" autocomplete="off" placeholder="${existingPatient?.has_national_id ? "Đã ghi nhận; để trống để giữ nguyên" : "12 chữ số"}"`) +
    '<p class="small muted">CCCD chỉ lưu mã bảo vệ; không thể xem lại số gốc.</p>' +
    field("Số điện thoại", "phone", "tel", existingPatient?.phone || "", 'required maxlength="13" pattern="[+]?[0-9]{9,12}" autocomplete="tel"') +
    `<label class="field"><span>Giới tính</span><select name="gender" required><option value="">Chọn giới tính</option>${[["female", "Nữ"], ["male", "Nam"], ["other", "Khác"]].map(([value, label]) => `<option value="${value}" ${selectedGender === value ? "selected" : ""}>${label}</option>`).join("")}</select></label>`;
}
function patientRequestBody(data, doctorLocked) {
  const birthYear = String(data.birth_date || "").slice(0, 4);
  const results = [validateFullName(data.display_name), validateBirthYear(birthYear, new Date().getFullYear()), validatePhone(data.phone)];
  const invalid = results.find(result => !result.valid);
  if (invalid) return { error: invalid.error };
  return {
    body: {
      display_name: String(data.display_name).trim(),
      birth_date: data.birth_date || null,
      phone: data.phone || null,
      gender: data.gender,
      ...(!doctorLocked ? { responsible_doctor_id: data.responsible_doctor_id } : {}),
      ...(data.national_id ? { national_id: data.national_id } : {}),
      birth_year: Number(birthYear),
    },
  };
}
const attachPatientValidation = form => attachInlineValidation(form, {
  display_name: value => validateFullName(value),
  phone: value => validatePhone(value),
  birth_date: value => validateBirthDate(value),
  national_id: (value, input) => validateNationalId(value, { required: input?.required }),
});
function nowLocal() {
  const d = new Date(), two = n => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`;
}
export function renderExamIntake(root, study) {
  return hienThiTaiLen(root, {
    id: study.patient_directory_id,
    name: study.patient_name || "Ca khám",
  }, () => { location.hash = "#intake"; }, study);
}

function hienThiTaiLen(root, benhNhan, onBack, study = null) {
  const syntheticDemoMode = Boolean(state.capabilities?.synthetic_demo_mode);
  const session = createIntakeSession(() => `${state.user?.id ?? ""}:${state.sessionVersion}`);
  const intakeRequestId = crypto.randomUUID();
  let visitNo = study?.visit_no ?? null, intakeLocked = false;
  const caseKey = crypto.randomUUID();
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
  const defaultAge = study?.patient_age ?? (benhNhan.birth_date
    ? String(ageOn(benhNhan.birth_date, studyDate || new Date()) ?? "")
    : (benhNhan.birth_year
      ? String(currentYear - Number(benhNhan.birth_year))
      : (benhNhan.age ? String(benhNhan.age) : "")));
  const studyDate = study?.study_date;
  const dateInputValue = studyDate?.length === 10 ? `${studyDate}T00:00` : studyDate?.replace(" ", "T") || nowLocal();

  const ageField = `<label class="field"><span>Tuổi bệnh nhân</span><input name="patient-age" type="number" min="0" max="120" step="1" inputmode="numeric" value="${esc(defaultAge)}">${benhNhan.birth_year ? `<small class="muted">Tự động tính từ năm sinh ${benhNhan.birth_year}</small>` : '<small class="muted">Nhập tuổi tại ngày khám (tuỳ chọn)</small>'}</label>`;
  const menopausalField = `<label class="field"><span>Tình trạng mãn kinh</span><select name="menopausal-status"><option value="">Chưa rõ</option><option value="PRE"${study?.menopausal_status === "PRE" ? " selected" : ""}>Tiền mãn kinh</option><option value="POST"${study?.menopausal_status === "POST" ? " selected" : ""}>Sau mãn kinh</option></select><small class="muted">Cần cho phân tầng O-RADS nang ≤30 mm</small></label>`;
  autofillState.reset(); root.classList.add("intake-workspace");
  root.innerHTML = `<div class="intake-identity intake-identity-card banner info">
    <div class="intake-patient-meta">
      <span class="intake-patient-name"><strong>${esc(benhNhan.name)}</strong></span>
      ${benhNhan.id && !benhNhan.synthetic ? "" : '<span class="badge secondary">Không gắn hồ sơ</span>'}
      ${defaultAge ? `<span class="badge info">${esc(defaultAge)} tuổi</span>` : ""}
      ${benhNhan.birth_year ? `<span class="badge secondary">Năm sinh: ${benhNhan.birth_year}</span>` : ""}
      <span class="badge secondary">Bác sĩ phụ trách: ${esc(benhNhan.received_by || state.user.full_name || state.user.username)}</span>
      <span class="intake-visit-tag">Visit No <strong class="mono" data-visit-no aria-live="polite">${esc(visitNo || "Chưa cấp")}</strong></span>
    </div>
    <div class="intake-identity-actions">
      ${button("Đổi bên ảnh (Trái ⇄ Phải)", "swap-sides", "small", "refresh")}
      ${button("← Chọn bệnh nhân khác", "change-patient", "small")}
    </div>
  </div>` +
    pageHead("Khám buồng trứng", "Kiểm tra thông tin ca khám và chọn ảnh siêu âm hai bên buồng trứng.") +
    `<section class="panel intake-metadata"><div class="panel-body grid-2">
      <label class="field"><span>Ngày giờ khám</span><div class="intake-date"><input type="datetime-local" name="study-date" value="${esc(dateInputValue)}" required>${button("Hiện tại", "set-now", "small")}</div></label>
      ${ageField}
      ${menopausalField}
      <div id="metadataProposals" class="intake-metadata-proposals" role="status" aria-live="polite"></div></div></section>
    <div class="intake-action-bar"><p class="small" id="intakeHint" role="status">Chọn ít nhất một ảnh siêu âm.</p>${!study || (study.exam_status === "WAITING" && study.assignee_id === state.user?.id) ? button("Bắt đầu khám", "start-reserved-exam", "primary") : ""}<button type="button" class="btn primary" id="startSegmentationBtn" data-action="start-segmentation" aria-describedby="intakeHint" disabled>${icon("arrow")} Phân tích ảnh AI</button></div>
    <p class="small muted">Ảnh mới bắt đầu ở trạng thái chờ bác sĩ đánh giá. IQA hỗ trợ kiểm tra đầu vào nhưng không tự đặt trạng thái cần chụp lại.</p>
    <div class="grid-2 intake-images">${["L", "R"].map(side => `<section class="upload-card side-${side}"><h2><span class="badge side-${side}">${side === "L" ? "T" : "P"}</span>Buồng trứng ${side === "L" ? "trái (L)" : "phải (R)"}</h2>
      <div class="dropzone" data-side="${side}">${icon("upload", 24)}<p>Kéo thả ảnh vào bên ${side === "L" ? "trái" : "phải"}</p><small class="muted">Tối đa 2 ảnh mỗi ca · PNG, JPG, JPEG, DICOM · tối đa 20 MB/ảnh</small><label class="btn small">Chọn ảnh ${side === "L" ? "trái" : "phải"}<input type="file" data-file="${side}" accept=".png,.jpg,.jpeg,.dcm" multiple class="visually-hidden"></label></div>
      <div id="files-${side}" class="intake-file-list" aria-live="polite"><p class="small muted">Chưa chọn ảnh</p></div>
      <label class="intake-side-unavailable"><input type="checkbox" data-unavailable="${side}"> Đã phẫu thuật cắt bỏ / Không khám được</label>
      <label class="field small" data-unavailable-wrap="${side}" hidden><span>Tình trạng bên không có ảnh</span><select data-unavailable-status="${side}" disabled><option value="">Chọn tình trạng</option><option value="SURGICALLY_ABSENT">Đã phẫu thuật cắt bỏ</option><option value="NOT_VISUALIZED">Không quan sát được</option></select></label>
      <progress id="progress-${side}" max="100" value="0" aria-label="Tiến trình tải ảnh ${side}"></progress><p id="stage-${side}" class="small" role="status">Chờ ảnh</p></section>`).join("")}</div>
    <div class="stepper"><span class="current"><b>1</b>Tải ảnh</span><span><b>2</b>Kiểm tra chất lượng</span><span><b>3</b>Phân đoạn</span><span><b>4</b>Đo kích thước</span></div>
    <div id="intakeError"></div><div id="intakeRecovery" class="actions intake-recovery" hidden>${button("Thử lại quá trình", "retry-upload")}${button("Dừng chờ phản hồi", "cancel-upload")}</div>`;
  const hasImages = () => ["L", "R"].some(side => danhSachTep[side].length > 0);
  const sideIsConfirmed = side => danhSachTep[side].length > 0
    ? danhSachTep[side].every(entry => entry.confirmed)
    : ["SURGICALLY_ABSENT", "NOT_VISUALIZED"].includes(unavailableStatus[side]);
  const ready = () => active() && study?.exam_status === "IN_PROGRESS" && !state.busy && !running && !assigning && !selecting && hasImages() && ["L", "R"].every(sideIsConfirmed) && q("[name=study-date]").validity.valid && q("[name=study-date]").value && (!q("[name=patient-age]") || q("[name=patient-age]").validity.valid);
  const updateStatus = () => {
    if (!active()) return;
    const recoveryDiv = q("#intakeRecovery");
    if (recoveryDiv) {
      recoveryDiv.hidden = !running;
    }
    const visitSpan = q("[data-visit-no]");
    if (visitSpan) {
      visitSpan.textContent = visitNo || (running ? "Đang cấp…" : intakeLocked ? "Chờ đối soát" : "Chưa cấp");
      visitSpan.setAttribute("aria-busy", String(running && !visitNo));
    }
    const imageSides = ["L", "R"].filter(side => danhSachTep[side].length > 0);
    const imageCount = imageSides.reduce((total, side) => total + danhSachTep[side].length, 0);
    const unconfirmedSide = imageSides.find(side => danhSachTep[side].some(entry => !entry.confirmed));
    const unreportedSide = ["L", "R"].find(side => !sideIsConfirmed(side));
    const hasError = Boolean(q("#intakeError")?.querySelector('[role="alert"]'));
    const missingSide = imageSides.length === 1 ? (imageSides[0] === "L" ? "R" : "L") : null;
    const unavailableLabel = unavailableStatus[missingSide] === "SURGICALLY_ABSENT" ? "đã phẫu thuật cắt bỏ" : "không quan sát được";
    const readyMessage = imageSides.length === 1
      ? `${imageCount} ảnh đã xác nhận bên. Khám một bên; bên ${missingSide === "L" ? "trái" : "phải"} được ghi nhận ${unavailableLabel}. Sẵn sàng phân đoạn từng ảnh.`
      : `${imageCount} ảnh đã xác nhận bên. Sẵn sàng phân tích AI.`;
    const hasStarted = study?.exam_status === "IN_PROGRESS";
    const startButton = q("[data-action=start-reserved-exam]");
    if (startButton) startButton.hidden = hasStarted;
    q("#startSegmentationBtn").hidden = !hasStarted;
    q("#startSegmentationBtn").disabled = !ready();
    q("#startSegmentationBtn").innerHTML = running ? "Đang phân tích ảnh…" : `${icon("arrow")} Phân tích ảnh AI`;
    q("#startSegmentationBtn").setAttribute("aria-busy", String(running));
    q("#intakeHint").textContent = running ? "Đang xử lý; có thể dừng chờ phản hồi." : selecting ? "Đang kiểm tra ảnh…" : !imageSides.length ? "Chọn ít nhất một ảnh siêu âm hai bên buồng trứng." : unconfirmedSide ? `Có ảnh bên ${unconfirmedSide === "L" ? "trái" : "phải"} chưa xác nhận. Kiểm tra từng ảnh.` : unreportedSide ? "Ghi nhận bên không có ảnh và chọn đúng tình trạng trước khi tiếp tục." : !q("[name=study-date]").value || !q("[name=study-date]").validity.valid ? "Chọn ngày giờ khám hợp lệ." : readyMessage;
    if (!hasStarted) q("#intakeHint").textContent = "Bác sĩ phụ trách bắt đầu khám trước khi phân tích ảnh.";
    if (hasError && !running) q("#intakeHint").textContent = "AI chưa tạo được kết quả mới. Xem thông báo bên dưới để thử lại hoặc tiếp tục bằng vẽ tay.";
    q("[data-action=retry-upload]").disabled = !ready();
    q("[data-action=swap-sides]").disabled = intakeLocked || running || Boolean(state.busy) || Boolean(selecting);
    q("[data-action=change-patient]").disabled = running || Boolean(state.busy);
    const imageListLocked = intakeLocked || q(".dropzone")?.dataset.uploadLocked === "true";
    root.querySelectorAll("[data-file], [data-confirm-file], [data-remove-file], [data-unavailable]").forEach(input => { input.disabled = running || assigning || Boolean(state.busy) || (imageListLocked && (input.matches("[data-file], [data-remove-file], [data-unavailable]"))); });
    for (const side of ["L", "R"]) {
      const checkbox = q(`[data-unavailable="${side}"]`);
      const select = q(`[data-unavailable-status="${side}"]`);
      const wrapper = q(`[data-unavailable-wrap="${side}"]`);
      checkbox.checked = Boolean(unavailableStatus[side]) || (checkbox.checked && !select.value);
      checkbox.disabled = imageListLocked || running || assigning || Boolean(state.busy) || danhSachTep[side].length > 0;
      wrapper.hidden = !checkbox.checked;
      select.disabled = imageListLocked || running || Boolean(state.busy) || !checkbox.checked || danhSachTep[side].length > 0;
    }
    root.querySelectorAll('[name=study-date], [name=patient-age], [name=menopausal-status], [data-action=set-now]').forEach(input => {
      input.disabled = intakeLocked || running || Boolean(state.busy);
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
    if (danhSachTep.L.length + danhSachTep.R.length >= 2) return toast("Mỗi ca khám chỉ được tải tối đa 2 ảnh.", true);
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
            toast("Ảnh có cùng nội dung đã được thêm vào ca khám.", true);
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
        toast(ext === "dcm" ? error.message : `Không giải mã được ảnh “${tep.name}”. Chọn tệp PNG/JPG/DICOM khác.`, true);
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
  const run = async () => {
    if (!ready()) return toast("Kiểm tra đủ ảnh, ngày khám và xác nhận bên trước khi chạy.", true);
    running = true; updateStatus();
    const activeSide = danhSachTep.L.length && danhSachTep.R.length ? "BOTH" : danhSachTep.L.length ? "LEFT" : "RIGHT";
    const missingSide = danhSachTep.L.length ? "R" : "L";
    try {
      await batDauHaiBen(danhSachTep, {
        patient_directory_id: !syntheticDemoMode && benhNhan.id ? benhNhan.id : null,
        study_id: study?.study_id,
        expected_revision: study?.review_revision,
        patient_age: syntheticDemoMode ? null : (q("[name=patient-age]")?.value || null),
        menopausal_status: q("[name=menopausal-status]")?.value || null,
        reason: "",
        idempotency_key: intakeRequestId,
        onCommitUncertain: () => {
          intakeLocked = true;
          root.querySelectorAll(".intake-images .dropzone").forEach(zone => { zone.dataset.uploadLocked = "true"; });
        },
        onIntakeRejected: () => {
          intakeLocked = false;
          root.querySelectorAll(".intake-images .dropzone").forEach(zone => { delete zone.dataset.uploadLocked; });
        },
        onCaseReady: number => {
          intakeLocked = true;
          visitNo = number;
          updateStatus();
        },
        active_ovary_side: activeSide,
        contralateral_status: danhSachTep.L.length && danhSachTep.R.length ? "UNKNOWN" : unavailableStatus[missingSide],
        study_date: q("[name=study-date]").value, participant_code: state.user.username,
        participant_role: syntheticDemoMode ? "technical_tester" : "clinician",
        data_origin: syntheticDemoMode ? "demo" : "live",
        onRetry: run, isCurrent: active });
    } finally { running = false; updateStatus(); }
  };
  const startButton = q("[data-action=start-reserved-exam]");
  if (startButton) startButton.onclick = async () => {
    startButton.disabled = true;
    try {
      if (!study) {
        study = await request("/api/cases", {
          method: "POST",
          headers: { "Idempotency-Key": caseKey },
          body: {
            study_date: q("[name=study-date]").value,
            ...(!benhNhan.synthetic && benhNhan.id ? { patient_directory_id: benhNhan.id } : {}),
          },
        });
      }
      if (!active()) return;
      await changeExamStatus(study, "start");
      visitNo = study.visit_no;
      updateStatus();
    } catch (error) {
      if (active()) toast(error.message, true);
    } finally {
      startButton.disabled = false;
    }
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
      event.preventDefault(); zone.classList.remove("drag"); if (intakeLocked || running || assigning || state.busy || selecting) return;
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
      if (danhSachTep.L.length + danhSachTep.R.length + dropped.length > 2) return toast("Mỗi ca khám chỉ được tải tối đa 2 ảnh.", true);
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
  return () => { session.dispose(); state.controller?.abort(); for (const side of ["L", "R"]) for (const anh of danhSachTep[side]) anh.controller.abort(); for (const url of urls) URL.revokeObjectURL(url); root.classList.remove("intake-workspace"); };
}
