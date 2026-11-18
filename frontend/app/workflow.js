import { state, hasRole } from "./state.js";
import { getCasesPage } from "./cases.js";
import { toast } from "./ui.js";
export async function nextCase(direction = 1) {
  if (state.busy) return toast("Đang lưu hoặc xử lý. Vui lòng chờ.");
  if (!hasRole("DOCTOR")) return;
  try {
    let ids = state.queue;
    if (!ids?.length) {
      const { items } = await getCasesPage(
        { statuses: ["PENDING", "ANALYZED", "PARTIALLY_REVIEWED", "REVIEWED"] },
        { limit: 50 },
      );
      ids = items.map((c) => c.study_id);
    }
    if (!ids.length) return toast("Không có ca tiếp theo trong hàng chờ.");
    const current = ids.indexOf(state.case?.study_id),
      index = current < 0 ? 0 : current + direction;
    if (index < 0 || index >= ids.length)
      return toast(
        direction > 0 ? "Đã đến cuối hàng chờ." : "Đã đến đầu hàng chờ.",
      );
    location.hash = "#viewer/" + ids[index];
  } catch (e) {
    if (e?.name === "AbortError") return;
    toast(e.message, true);
  }
}

export const caTiepTheo = nextCase;
