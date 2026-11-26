import { ApiError, request } from "./api.js";
import { changeExamStatus, getCasesPage, hasCaseWriteAccess, isReportFinal } from "./cases.js";
import { ageOn, attachInlineValidation, validateBirthDate, validateFullName, validateGender, validatePhone } from "./form-validator.js";
import { examStatusLabels } from "./i18n.js";
import { hasRole, state } from "./state.js";
import { button, esc, field, icon, modal } from "./ui.js";

const genders = { female: "Nữ", male: "Nam", other: "Khác" };

export const attachPatientValidation = form => attachInlineValidation(form, {
  display_name: validateFullName,
  birth_date: validateBirthDate,
  phone: value => /^\+?[0-9]{9,12}$/.test(value.trim())
    ? validatePhone(value) : { valid: false, error: "Số điện thoại phải có từ 9 đến 12 chữ số." },
  national_id: (value, input) => ({
    valid: (!input.required && !value.trim()) || /^[0-9]{12}$/.test(value.trim()),
    error: "CCCD phải gồm đúng 12 chữ số.",
  }),
  gender: value => genders[value] ? validateGender(value) : { valid: false, error: "Chọn giới tính." },
  responsible_doctor_id: (value, input) => ({ valid: input.disabled || Boolean(value), error: "Chọn bác sĩ phụ trách." }),
});

export function patientFormFields(values, doctors, { doctorLocked = false, hasNationalId = false } = {}) {
  const doctorId = values.responsible_doctor_id || state.user?.id;
  const options = doctors.filter(doctor => hasRole("ADMIN") || doctor.id === state.user.id || doctor.id === doctorId);
  return field("Họ và tên", "display_name", "text", values.display_name, 'required maxlength="120" autocomplete="name"', true) +
    `<label class="field">Bác sĩ phụ trách<select name="responsible_doctor_id" ${doctorLocked ? "disabled" : "required"}><option value="">${doctors.length ? "Chọn bác sĩ phụ trách" : "Chưa có bác sĩ đang hoạt động tại cơ sở"}</option>${options.map(doctor => `<option value="${esc(doctor.id)}"${doctor.id === doctorId ? " selected" : ""}>${esc(doctor.full_name)}</option>`).join("")}</select></label>` +
    field("Ngày sinh", "birth_date", "date", values.birth_date, `required min="1900-01-01" max="${new Date().toLocaleDateString("en-CA")}"`, true) +
    field("CCCD", "national_id", "text", values.national_id, `${hasNationalId ? "" : "required"} inputmode="numeric" pattern="[0-9]{12}" maxlength="12" autocomplete="off" placeholder="${hasNationalId ? "Đã ghi nhận; để trống để giữ nguyên" : "12 chữ số"}"`, !hasNationalId) +
    field("Số điện thoại", "phone", "tel", values.phone, 'required maxlength="13" pattern="[+]?[0-9]{9,12}" autocomplete="tel"', true) +
    `<select name="gender" class="visually-hidden" aria-hidden="true" tabindex="-1"><option value="${esc(values.gender || "female")}" selected>${esc(genders[values.gender] || "Nữ")}</option></select>`;
}

export function patientFormPayload(form) {
  const data = Object.fromEntries(new FormData(form));
  return {
    display_name: data.display_name.trim().replace(/\s+/g, " ").normalize("NFC"),
    birth_date: data.birth_date,
    phone: data.phone.trim(),
    gender: data.gender || "female",
    ...(data.responsible_doctor_id ? { responsible_doctor_id: data.responsible_doctor_id } : {}),
    ...(data.national_id?.trim() ? { national_id: data.national_id.trim() } : {}),
  };
}

const PAGE_SIZE = 12;
const unfinished = study => ["WAITING", "IN_PROGRESS"].includes(study.exam_status) && !isReportFinal(study);
const canResume = study => unfinished(study) && hasCaseWriteAccess(study) &&
  (study.exam_status !== "WAITING" || study.assignee_id === state.user.id);
const casePath = id => `/api/cases/${encodeURIComponent(id)}`;
const pendingStorageKey = () => `ova.intake.pending.${state.user.id}.${state.user.facility_id}`;
const retryable = error => !error.status || error.status === 408 || error.status >= 500 || error.status < 300;

export function openIntakeWindow({ active, formatPatientCode, nowLocal, initialPatientId }) {
  const storageKey = pendingStorageKey();
  let pending;
  try { pending = JSON.parse(sessionStorage.getItem(storageKey)); } catch { /* Storage may be unavailable. */ }
  const storePending = value => {
    pending = value;
    try {
      if (value) sessionStorage.setItem(storageKey, JSON.stringify(value));
      else sessionStorage.removeItem(storageKey);
    } catch { /* The open window still retains the retry key. */ }
  };

  let step, closing = false, busy = false, dirty = false, backFromPatient = "search";
  let term = "", offset = 0, searchTimer, readController;
  let doctors, validation, patient, cases = [], caseOffset = 0, caseTotal = 0, selectedCase;
  let duplicate, attempt, recoveredStudy, unresolved = Boolean(pending);
  let draft = { gender: "female", responsible_doctor_id: state.user.id };
  let finished = false;
  const trigger = document.activeElement;
  const dialog = modal("Tiếp nhận bệnh nhân", "", event => {
    if (step !== "registration" || busy || closing || !validation?.validateAll()) {
      form.querySelector("[aria-invalid=true]")?.focus();
      return;
    }
    void submitRegistration(false);
  });
  dialog.classList.add("unified-intake");
  dialog.setAttribute("aria-labelledby", "intake-window-title");
  const form = dialog.querySelector("form");
  form.noValidate = true;
  const head = dialog.querySelector(".dialog-head");
  const close = head.querySelector("button");
  const title = head.querySelector("h2");
  title.id = "intake-window-title";
  title.insertAdjacentHTML("afterend", '<p class="small muted" data-intake-step tabindex="-1"></p>');
  const heading = title.nextElementSibling;
  head.insertAdjacentHTML("afterbegin", button("Quay lại", "back-to-intake-choice", "small"));
  const back = head.firstElementChild;
  const body = dialog.querySelector(".dialog-body");
  body.insertAdjacentHTML("afterend", '<footer class="dialog-footer actions"></footer>');
  const footer = body.nextElementSibling;
  const alive = () => !finished && dialog.open && active();

  function cancelRead() {
    clearTimeout(searchTimer);
    readController?.abort();
  }
  function finish() {
    if (finished) return;
    finished = true;
    cancelRead();
    dialog.removeEventListener("cancel", cancel);
    dialog.classList.remove("unified-intake");
    dialog.removeAttribute("aria-labelledby");
    dialog.removeAttribute("aria-busy");
    if (dialog.open) dialog.close();
    // Clear the registration fields, including CCCD, from the closed dialog.
    dialog.replaceChildren();
    draft = duplicate = attempt = patient = null;
    const focusTarget = trigger?.isConnected ? trigger : document.querySelector('[data-action="start-exam"]');
    focusTarget?.focus();
  }
  function cancel(event) {
    event.preventDefault();
    if (busy) return;
    if (closing) {
      closing = false;
      restore();
    } else if (dirty || pending) {
      closing = true;
      render("Đóng cửa sổ tiếp nhận", pending
        ? "<p>Kết quả tiếp nhận đang chờ xác nhận. Bạn có thể kiểm tra lại khi mở cửa sổ tiếp nhận.</p>"
        : "<p>Bạn có thông tin chưa lưu. Đóng cửa sổ sẽ bỏ thông tin đã nhập.</p>",
      button("Quay lại", "keep-editing") + button("Đóng tiếp nhận", "discard-intake", "primary"));
      bind("keep-editing", () => { closing = false; restore(); });
      bind("discard-intake", finish);
    } else finish();
  }
  close.onclick = finish;
  dialog.addEventListener("cancel", cancel);
  back.onclick = () => {
    if (step === "patient") return backFromPatient === "duplicate" ? showDuplicate() : showSearch();
    if (step === "duplicate") return showRegistration();
    if (step === "conflict") return showPatient();
    if (step === "search" || step === "registration") return pending ? showRecovery() : showChoice();
  };

  const bind = (action, callback, root = dialog) => {
    root.querySelector(`[data-action="${action}"]`)?.addEventListener("click", callback);
  };
  const message = text => {
    const error = body.querySelector("[data-intake-error]");
    error.textContent = text;
    error.hidden = !text;
  };
  const errorText = error => error.detail?.message || error.message;
  function render(label, content, actions = "", { focus = true } = {}) {
    cancelRead();
    heading.textContent = label;
    back.hidden = closing || !["search", "registration", "duplicate", "patient", "conflict"].includes(step);
    body.innerHTML = content + '<p class="form-error" data-intake-error role="alert" hidden></p>';
    body.scrollTop = 0;
    footer.innerHTML = actions;
    if (focus) heading.focus();
  }
  function read() {
    readController?.abort();
    readController = new AbortController();
    return readController.signal;
  }
  function restore() {
    if (step === "search") return showSearch();
    if (step === "registration") return showRegistration();
    if (step === "patient") return patient ? showPatient() : showSearch();
    if (step === "conflict") return showConflict();
    if (step === "duplicate") return showDuplicate();
    if (step === "recovery") return showRecovery();
    return showChoice();
  }
  function showChoice() {
    step = "choice";
    const option = (action, symbol, label, description) =>
      `<button class="btn intake-choice" type="button" data-action="${action}" aria-label="${label}" aria-describedby="intake-choice-${action}">${icon(symbol, 24)}<span><strong>${label}</strong><small id="intake-choice-${action}">${description}</small></span></button>`;
    render("Chọn hình thức tiếp nhận", '<div class="intake-choices">' +
      option("existing-patient", "search", "Khách hàng cũ", "Đã có hồ sơ. Tìm kiếm để tiếp tục hoặc tạo ca khám mới.") +
      option("add-patient", "plus", "Khách hàng mới", "Chưa có hồ sơ. Đăng ký thông tin để bắt đầu khám.") + "</div>",
    button("Hủy", "cancel-intake"));
    bind("existing-patient", showSearch);
    bind("add-patient", showRegistration);
    bind("cancel-intake", cancel);
  }
  function patientIdentity(row, { fullBirthDate = false } = {}) {
    const phone = row.phone && `SĐT •••• ${row.phone.slice(-4)}`;
    const birth = fullBirthDate && row.birth_date ? row.birth_date.split("-").reverse().join("/") : row.birth_year;
    const details = [formatPatientCode(row.patient_code), birth, genders[row.gender],
      row.has_national_id ? "CCCD ••••••••••••" : null, phone].filter(Boolean).join(" · ");
    return `<strong>${esc(row.display_name)}</strong><small>${esc(details)}</small>`;
  }
  function patientSearchResult(row) {
    const birthDate = typeof row.birth_date === "string" && /^\d{4}-\d{2}-\d{2}$/.test(row.birth_date)
      ? row.birth_date.split("-").reverse().join("/") : "";
    const fields = [
      ["PID", row.patient_code],
      ["Ngày sinh", birthDate || (row.birth_year ? `Năm ${row.birth_year}` : "")],
      ["Giới tính", genders[row.gender]],
      ["CCCD", row.national_id || (row.has_national_id ? "Chỉ lưu mã đối chiếu" : "")],
      ["Số điện thoại", row.phone],
    ];
    const status = row.exam_status !== "COMPLETED" && examStatusLabels[row.exam_status];
    return `<button type="button" class="btn intake-result" data-select-patient="${esc(row.id)}">
      <span class="intake-result-heading">
        <strong>${esc(row.display_name)}</strong>
        ${status ? `<small>${esc(status)}</small>` : ""}
      </span>
      <span class="intake-result-fields">${fields.map(([label, value]) =>
        `<span><small>${label}</small><span>${esc(value || "Chưa ghi nhận")}</span></span>`,
      ).join("")}</span>
    </button>`;
  }
  function pageActions(start, total, action) {
    if (total <= PAGE_SIZE) return "";
    return `<div class="actions intake-pagination"><button class="btn small" type="button" data-page="${action}" value="-1"${start === 0 ? " disabled" : ""}>Trang trước</button><span>Trang ${1 + Math.floor(start / PAGE_SIZE)} / ${Math.ceil(total / PAGE_SIZE)}</span><button class="btn small" type="button" data-page="${action}" value="1"${start + PAGE_SIZE >= total ? " disabled" : ""}>Trang sau</button></div>`;
  }
  function showSearch() {
    step = "search";
    render("Tìm hồ sơ", field("Tìm theo họ tên, CCCD hoặc PID", "intake_search", "search", term,
      'maxlength="120" autocomplete="off"') + '<p data-search-status role="status"></p><div data-search-results></div>',
    pending ? "" : button("Đăng ký khách hàng mới", "add-patient"), { focus: false });
    const input = form.elements.intake_search;
    const results = body.querySelector("[data-search-results]");
    const status = body.querySelector("[data-search-status]");
    const search = async () => {
      const signal = read();
      const query = term.trim().replace(/\s+/g, " ").normalize("NFC");
      results.replaceChildren();
      if (!query) {
        status.textContent = "";
        return;
      }
      status.textContent = "Đang tìm hồ sơ…";
      const params = new URLSearchParams({ intake: true, include_identity: true, prefer_active: true, limit: PAGE_SIZE, offset });
      try {
        const { items, total } = await request(`/api/patient-directory/search?${params}`, {
          method: "POST", body: { search_text: query }, signal,
        });
        if (!alive() || signal.aborted) return;
        status.textContent = total ? `${total} hồ sơ phù hợp.` : "Không tìm thấy hồ sơ phù hợp.";
        results.innerHTML = items.map(patientSearchResult).join("") + pageActions(offset, total, "search");
        results.querySelectorAll("[data-select-patient]").forEach(control => {
          control.onclick = () => choosePatient(control.dataset.selectPatient, "search");
        });
        results.querySelectorAll('[data-page="search"]').forEach(control => {
          control.onclick = () => { offset += Number(control.value) * PAGE_SIZE; void search(); input.focus(); };
        });
      } catch (error) {
        if (!alive() || signal.aborted) return;
        status.textContent = "";
        message(errorText(error));
        results.innerHTML = button("Thử tìm lại", "retry-search");
        bind("retry-search", () => { message(""); void search(); }, results);
      }
    };
    input.oninput = () => {
      cancelRead();
      term = input.value;
      offset = 0;
      results.replaceChildren();
      status.textContent = term.trim() ? "Đang tìm hồ sơ…" : "";
      message("");
      searchTimer = setTimeout(search, 250);
    };
    input.onkeydown = event => {
      if (event.key !== "Enter" || event.isComposing) return;
      event.preventDefault();
      cancelRead();
      message("");
      void search();
    };
    bind("add-patient", showRegistration, footer);
    input.focus();
    void search();
  }

  function showRegistration() {
    step = "registration";
    if (!doctors) {
      render("Đăng ký hồ sơ", '<p role="status">Đang tải danh sách bác sĩ…</p>');
      const signal = read();
      request("/api/patient-directory/doctors", { signal }).then(items => {
        if (!alive() || signal.aborted) return;
        doctors = items;
        showRegistration();
      }).catch(error => {
        if (!alive() || signal.aborted) return;
        render("Đăng ký hồ sơ", "", button("Thử lại", "retry-doctors", "primary"));
        message(errorText(error));
        bind("retry-doctors", showRegistration);
      });
      return;
    }
    render("Đăng ký hồ sơ", `<div class="grid-2" data-registration>${patientFormFields(draft, doctors)}</div>`,
      '<button class="btn primary" type="submit">Lưu và bắt đầu khám</button>', { focus: false });
    validation = attachPatientValidation(body.querySelector("[data-registration]"));
    body.querySelector("[data-registration]").oninput = () => {
      draft = Object.fromEntries(new FormData(form));
      dirty = true;
      message("");
    };
    form.elements.display_name.focus();
  }
  function showDuplicate() {
    step = "duplicate";
    render(duplicate.code === "confirmed_duplicate" ? "Hồ sơ đã tồn tại" : "Kiểm tra hồ sơ tương tự",
      `<p>${esc(duplicate.message)}</p>` + duplicate.patients.map((row, index) =>
        `<div class="intake-match"><div class="intake-result">${patientIdentity(row, { fullBirthDate: true })}</div><button type="button" class="btn" data-use-patient="${index}">Sử dụng hồ sơ hiện có</button></div>`).join(""),
      duplicate.code === "possible_duplicate" ? button("Đã xác minh là người khác, lưu hồ sơ", "confirm-distinct", "primary") : "");
    body.querySelectorAll("[data-use-patient]").forEach(control => {
      control.onclick = () => choosePatient(duplicate.patients[control.dataset.usePatient].id, "duplicate");
    });
    bind("confirm-distinct", () => submitRegistration(true));
  }
  async function choosePatient(id, from, { direct = false } = {}) {
    step = "patient";
    backFromPatient = from;
    patient = null;
    cases = [];
    caseOffset = 0;
    selectedCase = null;
    render("Kiểm tra hồ sơ", '<p role="status">Đang tải hồ sơ và ca khám…</p>');
    const signal = read();
    try {
      const [record, result] = await Promise.all([
        request(`/api/patient-directory/${encodeURIComponent(id)}?intake=true`, { signal }),
        getCasesPage({ patient_directory_id: id, intake_unfinished: true }, { signal, limit: PAGE_SIZE }),
      ]);
      if (!alive() || signal.aborted) return;
      patient = record;
      cases = result.items;
      caseTotal = result.total;
      if (caseTotal === 1 && cases.length === 1 && canResume(cases[0])) selectedCase = cases[0].study_id;
      // From the patient list, a single resumable case opens directly; otherwise the choice screen is needed.
      if (direct && !pending && selectedCase) {
        return void run(() => openStudy(selectedCase, patient.id), error => { showPatient(); message(errorText(error)); });
      }
      showPatient();
    } catch (error) {
      if (!alive() || signal.aborted) return;
      render("Kiểm tra hồ sơ", "", button("Thử lại", "retry-patient", "primary"));
      message(errorText(error));
      bind("retry-patient", () => choosePatient(id, from, { direct }));
    }
  }
  const mayResume = () => !pending && cases.some(canResume);
  function showPatient() {
    step = "patient";
    const choices = cases.map(study => {
      const label = `${study.visit_no || study.study_id} · ${study.study_date.slice(0, 10).split("-").reverse().join("/")} · ${study.assigned_physician_name || "Chưa phân công"} · ${examStatusLabels[study.exam_status]}`;
      return `<label class="intake-case-option"><input type="radio" name="intake_case" value="${esc(study.study_id)}"${selectedCase === study.study_id ? " checked" : ""}${canResume(study) && !pending ? "" : " disabled"}><span>${esc(label)}</span></label>`;
    }).join("");
    render("Chọn ca khám", `<div class="intake-result">${patientIdentity(patient, { fullBirthDate: true })}</div>` +
      (caseTotal ? `<fieldset class="intake-case-list"><legend>Ca khám chưa hoàn tất</legend>${choices}</fieldset>${pageActions(caseOffset, caseTotal, "cases")}`
        : patient.unfinished_exam_confirmation ? ""
          : "<p>Khách hàng chưa có ca khám đang thực hiện.</p>"),
    (mayResume() ? button("Tiếp tục ca khám", "continue-exam", "primary") : "") +
      button("Tạo ca khám mới", "create-exam", mayResume() ? "" : "primary"));
    const resume = footer.querySelector('[data-action="continue-exam"]');
    if (resume) resume.disabled = !selectedCase;
    form.querySelectorAll('input[name="intake_case"]').forEach(input => {
      input.onchange = () => { selectedCase = input.value; resume.disabled = false; };
    });
    bind("continue-exam", () => run(() => openStudy(selectedCase, patient.id)));
    bind("create-exam", () => patient.unfinished_exam_confirmation ? showConflict() : submitCase(false));
    body.querySelectorAll('[data-page="cases"]').forEach(control => {
      control.onclick = async () => {
        const next = caseOffset + Number(control.value) * PAGE_SIZE;
        const signal = read();
        try {
          const result = await getCasesPage({ patient_directory_id: patient.id, intake_unfinished: true },
            { signal, limit: PAGE_SIZE, offset: next });
          if (!alive() || signal.aborted) return;
          cases = result.items;
          caseTotal = result.total;
          caseOffset = next;
          selectedCase = null;
          showPatient();
        } catch (error) {
          if (alive() && !signal.aborted) message(errorText(error));
        }
      };
    });
  }
  function showConflict() {
    step = "conflict";
    render("Xác nhận tạo thêm ca khám", "<p>Hồ sơ có ca khám chưa hoàn tất. Xác nhận nếu cần tạo thêm ca khám.</p>",
      button("+ Tạo ca khám mới", "confirm-exam", "primary"));
    bind("confirm-exam", () => submitCase(true));
  }

  async function openStudy(id, expectedPatient, { created = false } = {}) {
    const study = await request(casePath(id));
    if (!alive()) return;
    if (study.patient_directory_id !== expectedPatient || !unfinished(study) ||
        (!canResume(study) && !(created && study.exam_status === "WAITING" && hasCaseWriteAccess(study)))) {
      throw new ApiError("Ca khám đã hoàn tất hoặc quyền tiếp tục đã thay đổi. Vui lòng kiểm tra lại ca khám.", 409);
    }
    if (study.exam_status === "WAITING" && study.assignee_id === state.user.id) await changeExamStatus(study, "start");
    if (!alive()) return;
    storePending(null);
    finish();
    location.hash = `#viewer/${encodeURIComponent(study.study_id)}`;
  }
  async function run(handler, onError = error => message(errorText(error))) {
    if (busy || !alive()) return;
    busy = true;
    cancelRead();
    message("");
    const controls = [...form.querySelectorAll("button, input, select")]
      .filter(control => control !== close && !control.disabled);
    controls.forEach(control => { control.disabled = true; });
    const progress = document.createElement("span");
    progress.setAttribute("role", "status");
    progress.textContent = "Đang xử lý…";
    footer.prepend(progress);
    dialog.setAttribute("aria-busy", "true");
    try { await handler(); }
    catch (error) { if (alive()) onError(error); }
    finally {
      busy = false;
      progress.remove();
      if (!finished) dialog.removeAttribute("aria-busy");
      controls.forEach(control => { if (control.isConnected) control.disabled = false; });
    }
  }
  function submitRegistration(confirmDistinct) {
    const payload = confirmDistinct ? duplicate.payload : patientFormPayload(form);
    return submit("registration", payload, confirmDistinct, confirmDistinct ? duplicate.confirmation : null);
  }
  function submitCase(confirmUnfinished) {
    const studyDate = pending?.studyDate || nowLocal();
    const age = patient.birth_date ? ageOn(patient.birth_date, studyDate)
      : patient.birth_year ? Math.max(0, Number(studyDate.slice(0, 4)) - patient.birth_year) : null;
    return submit("case", {
      patient_directory_id: patient.id,
      study_date: studyDate,
      ...(age == null ? {} : { patient_age: String(age) }),
    }, confirmUnfinished, patient.unfinished_exam_confirmation);
  }
  function submit(kind, payload, confirmed, confirmation = null) {
    const registration = kind === "registration";
    const url = registration
      ? `/api/patient-directory?start_exam=true&resolve_duplicates=true&confirm_distinct=${confirmed}`
      : `/api/cases?confirm_unfinished=${confirmed}`;
    const key = pending?.key || crypto.randomUUID();
    return run(async () => {
      storePending({ kind, key, ...(registration ? {} : { studyDate: payload.study_date }) });
      attempt = { kind, payload, confirmed, confirmation };
      const headers = { "Idempotency-Key": key };
      if (confirmation) headers["X-Intake-Confirmation"] = confirmation;
      const result = await request(url, { method: "POST", headers, body: payload });
      if (!alive()) return;
      recoveredStudy = { study_id: result.study_id, patient_directory_id: registration ? result.id : result.patient_directory_id };
      await openStudy(recoveredStudy.study_id, recoveredStudy.patient_directory_id, { created: true });
    }, error => {
      if (recoveredStudy || retryable(error) || (unresolved && !error.detail?.code)) {
        unresolved = true;
        showRecovery({ error });
        return;
      }
      storePending(null);
      unresolved = false;
      if (["confirmed_duplicate", "possible_duplicate"].includes(error.detail?.code)) {
        duplicate = { ...error.detail, payload };
        showDuplicate();
      } else if (error.detail?.code === "unfinished_exam") {
        patient.unfinished_exam_confirmation = error.detail.confirmation;
        showConflict();
      } else {
        message(error.status === 422 ? "Kiểm tra lại các trường thông tin trước khi lưu." : errorText(error));
        if (Array.isArray(error.detail)) {
          for (const item of error.detail) {
            const input = form.elements[item.loc?.at(-1)];
            if (input) validation?.validateField(input, "Thông tin không hợp lệ. Vui lòng kiểm tra lại.");
          }
        }
      }
    });
  }
  function showRecovery({ error = null, check = false } = {}) {
    step = "recovery";
    const unavailable = error?.detail?.code === "intake_unavailable" || (recoveredStudy && error && !retryable(error));
    let content = "";
    let actions = button("Về tiếp nhận", "finish-recovery", "primary");
    if (!unavailable && recoveredStudy) {
      content = "<p>Ca khám đã được lưu.</p>";
      actions = button("Mở ca đã lưu", "open-saved-intake", "primary");
    } else if (!unavailable) {
      content = "<p>Kiểm tra yêu cầu trước khi tiếp tục. Nếu đã tải lại trang, bạn có thể nhập lại thông tin tiếp nhận.</p>";
      actions = button("Kiểm tra lại", "recover-intake", "primary") +
        (attempt ? button("Gửi lại yêu cầu", "retry-intake") : button("Nhập lại thông tin", "restore-intake"));
    }
    render("Kiểm tra kết quả tiếp nhận", content, actions);
    if (error) message(errorText(error));
    const recover = () => run(async () => {
      recoveredStudy = await request("/api/cases/intake-recovery", {
        headers: { "Idempotency-Key": pending.key },
      });
      if (alive()) showRecovery();
    }, failure => showRecovery({ error: failure.status === 404
      ? new Error("Chưa xác nhận được ca khám. Bạn có thể kiểm tra lại hoặc thử lại yêu cầu tiếp nhận.")
      : failure }));
    bind("recover-intake", recover);
    bind("open-saved-intake", () => run(
      () => openStudy(recoveredStudy.study_id, recoveredStudy.patient_directory_id, { created: true }),
      failure => showRecovery({ error: failure }),
    ));
    bind("retry-intake", () => submit(attempt.kind, attempt.payload, attempt.confirmed, attempt.confirmation));
    bind("restore-intake", () => pending.kind === "registration" ? showRegistration() : showSearch());
    bind("finish-recovery", () => { storePending(null); finish(); });
    if (check) void recover();
  }

  if (pending) showRecovery({ check: true });
  else if (initialPatientId) void choosePatient(initialPatientId, "search", { direct: true });
  else showChoice();
  return finish;
}
