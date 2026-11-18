import { request } from "./api.js";
import { esc, modal, toast } from "./ui.js";

export async function openCaseAssignment(studyId, { onSaved, onConflict, onEditDemographics, active = () => true } = {}) {
  let current;
  try { current = await request(`/api/cases/${encodeURIComponent(studyId)}/assignment-options`); }
  catch (error) { if (active()) toast(`Không tải được phân công: ${error.message}`, true); return; }
  if (!active()) return;
  const dialog = modal("Sửa hồ sơ",
    `<p class="small">Bác sĩ hiện tại: ${esc(current.assigned_physician_name || "Chưa phân công")}</p>` +
    '<p class="small muted">Hồ sơ được phân công cho bác sĩ khác chỉ được xem. Chọn bác sĩ phụ trách và lưu thay đổi để cập nhật phân công.</p>' +
    `<label class="field">Bác sĩ phụ trách<select name="responsible_doctor_id" required><option value="">Chọn bác sĩ phụ trách</option>${current.doctors.map(doctor => `<option value="${esc(doctor.id)}"${doctor.id === current.assignee_id ? " selected" : ""}>${esc(doctor.full_name)}</option>`).join("")}</select></label>` +
    '<p class="form-error" data-patient-error role="alert" hidden></p><div class="actions"><button class="btn" value="cancel">Hủy</button>' +
    (onEditDemographics ? '<button class="btn" type="button" data-edit-demographics>Sửa thông tin bệnh nhân</button>' : '') +
    '<button class="btn primary" type="submit">Lưu thay đổi</button></div>',
    async (event, popup) => {
      if (!active()) return popup.close();
      const submit = popup.querySelector('button[type="submit"]');
      const error = popup.querySelector('[data-patient-error]');
      submit.disabled = true;
      error.hidden = true;
      try {
        await request(`/api/cases/${encodeURIComponent(studyId)}/assign`, {
          method: "POST", body: { assignee_id: new FormData(event.target).get('responsible_doctor_id'), expected_revision: current.review_revision },
        });
        popup.close();
        if (!active()) return;
        toast("Đã cập nhật bác sĩ phụ trách.");
        await onSaved?.();
      } catch (failure) {
        if (!active()) return popup.close();
        error.textContent = failure.message;
        error.hidden = false;
        submit.disabled = false;
        if ([403, 404, 409].includes(failure.status)) await onConflict?.();
      }
    });
  dialog.querySelector('[data-edit-demographics]')?.addEventListener('click', () => {
    dialog.close();
    onEditDemographics();
  });
}
