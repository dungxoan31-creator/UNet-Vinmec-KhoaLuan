import { request, protectedImage } from "./api.js";
import { $, $$, esc, loading, errorBox } from "./ui.js";
export async function renderComparison(root, danhSachCaBenh) {
  if (danhSachCaBenh.length < 2) return;
  // Sort chronologically ascending: older study first (Baseline), newer study second (Follow-up)
  const sorted = [...danhSachCaBenh].sort((a, b) =>
    (a.study_date || "").localeCompare(b.study_date || "") ||
    (a.created_at || "").localeCompare(b.created_at || "")
  );
  root.innerHTML = `<h3>So sánh hai lần khám</h3><div class="filters"><label class="field">Lần trước<select id="visitA">${sorted.map((c) => `<option value="${c.study_id}">${esc(c.study_date)} · ${esc(c.visit_no || "Chưa cấp")}</option>`).join("")}</select></label><label class="field">Lần sau<select id="visitB">${sorted.map((c) => `<option value="${c.study_id}">${esc(c.study_date)} · ${esc(c.visit_no || "Chưa cấp")}</option>`).join("")}</select></label><label class="field">Bên<select id="compareSide"><option value="L">Trái</option><option value="R">Phải</option></select></label></div><div id="visitComparison">${loading()}</div>`;
  $("#visitB", root).selectedIndex = 1;
  let generation = 0;
  let urls = [];
  const draw = async () => {
    const target = $("#visitComparison", root),
      version = ++generation;
    urls.forEach(URL.revokeObjectURL);
    urls = [];
    target.innerHTML = loading();
    try {
      const ids = [$("#visitA", root).value, $("#visitB", root).value],
        side = $("#compareSide", root).value;
      if (ids[0] === ids[1]) throw Error("Chọn hai lần khám khác nhau.");
      const studies = await Promise.all(
        ids.map((id) => request("/api/cases/" + encodeURIComponent(id))),
      );
      const anhTheoLan = studies.map((c) => c.images.filter((i) => i.laterality === side));
      if (anhTheoLan.some((images) => !images.length))
        throw Error("Một lần khám chưa có ảnh bên được chọn.");
      if (anhTheoLan.some((images) => images.length > 1))
        throw Error("Có nhiều ảnh cùng bên trong một lần khám. Mở chi tiết từng ca để đối chiếu ảnh.");
      const danhSachAnh = anhTheoLan.map(([image]) => image);
      const results = await Promise.allSettled(danhSachAnh.map((image) =>
        protectedImage("/api/images/" + encodeURIComponent(image.image_id) + "/source.png"),
      ));
      const assets = results.flatMap((result) => result.status === "fulfilled" ? [result.value] : []);
      const failed = results.find((result) => result.status === "rejected");
      if (failed || !root.isConnected || version !== generation) {
        assets.forEach(URL.revokeObjectURL);
        if (failed) throw failed.reason;
        return;
      }
      urls = assets;
      const danhSachPhepDo = danhSachAnh.map((image) =>
        image.review?.disposition === "INCLUDED" ? image.review : null,
      );
      const value = (m, key) => m?.[key + "_mm"];
      const number = (v) => (typeof v === "number" ? v.toFixed(2) : "Chưa có");
      const delta = (key) => {
        const a = value(danhSachPhepDo[0], key),
          b = value(danhSachPhepDo[1], key);
        return typeof a === "number" && typeof b === "number"
          ? (b - a).toFixed(2)
          : "Chưa có";
      };
      target.innerHTML = `<div class="grid-2"><div class="compare-viewport"><img src="${esc(assets[0])}" alt="Ảnh lần trước"><img class="compare-top" src="${esc(assets[1])}" alt="Ảnh lần sau chồng tham chiếu" id="compareOverlay"></div><div><label class="field">Độ mờ lần sau<input id="visitOpacity" type="range" min="0" max="100" value="50"></label><table><thead><tr><th>Số đo</th><th>Trước</th><th>Sau</th><th>Thay đổi</th></tr></thead><tbody>${[
        ["max_diameter", "d₁"],
        ["ortho_diameter", "d₂"],
      ]
        .map(
          ([key, nhan]) =>
            `<tr><td>${nhan} (mm)</td><td>${number(value(danhSachPhepDo[0], key))}</td><td>${number(value(danhSachPhepDo[1], key))}</td><td>${delta(key)}</td></tr>`,
        )
        .join(
          "",
        )}</tbody></table><p class="muted small">Số đo lấy từ bản rà soát đã lưu có hiệu chuẩn. Chồng ảnh để đối chiếu trực quan. Chênh lệch còn phụ thuộc mặt phẳng khám.</p></div></div>`;
      $("#visitOpacity", root).oninput = (e) =>
        ($("#compareOverlay", root).style.opacity =
          Number(e.target.value) / 100);
    } catch (e) {
      if (root.isConnected && version === generation) {
        target.innerHTML = errorBox(e.message);
        $("[data-action=retry]", target).onclick = draw;
      }
    }
  };
  for (const id of ["visitA", "visitB", "compareSide"])
    $("#" + id, root).onchange = draw;
  void draw();
  return () => {
    generation++;
    urls.forEach(URL.revokeObjectURL);
  };
}
