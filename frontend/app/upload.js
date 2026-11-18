import { state, setBusy } from "./state.js";
import { request, taiLenTep } from "./api.js";
import { decode } from "./coordinates.js";
import { $, errorBox, button, toast, modal } from "./ui.js";
import { tracker } from "./hitl-tracker.js";
import { acquireLease } from "./leases.js";
let pending = null;

export function thongBaoThatBaiSuyLuan(error) {
  if (["CANDIDATE_ONLY", "VALIDATION_EVIDENCE_REQUIRED"].includes(error.modelUnavailabilityReason))
    return "AI chưa được phép phân tích vì mô hình chưa hoàn tất kiểm định. Ảnh đã tải được giữ lại; có thể tiếp tục bằng vẽ tay. Quản trị viên cần hoàn tất bằng chứng kiểm định trước khi bật AI.";
  if (error.modelUnavailabilityReason === "INVALID_MODEL_OUTPUT")
    return "Kết quả AI cho ảnh này không hợp lệ và đã bị loại bỏ. Ảnh đã tải được giữ lại; hãy tiếp tục bằng vẽ tay.";
  if (error.name === "AbortError")
    return "Đã dừng chờ phản hồi. Ảnh đã tải được giữ để thử lại. Tác vụ trên máy chủ có thể vẫn đang chạy.";
  return Number(error.status) >= 500
    ? "Phân tích AI tạm thời không khả dụng. Ảnh đã tải được giữ lại. Hãy thử lại sau hoặc tiếp tục bằng vẽ tay."
    : error.message;
}

export function resolveStudyPatientId(targetPid) {
  return targetPid && targetPid.trim() ? targetPid.trim() : null;
}

export function themHeadersBanSuaDoiTaiLen(headers, lease, entry) {
  if (entry.replacesImageId) {
    headers["X-Replaces-Image-Id"] = entry.replacesImageId;
    if (Number.isInteger(entry.expectedRevision))
      headers["X-Case-Expected-Revision"] = String(entry.expectedRevision);
    return headers;
  }
  const expectedRevision = lease?.expectedRevision?.();
  if (!Number.isInteger(expectedRevision))
    throw new Error("Máy chủ chưa xác nhận revision hiện tại của ca.");
  headers["X-Case-Expected-Revision"] = String(expectedRevision);
  return headers;
}

export function acknowledgeUploadRevision(result, lease, target) {
  if (!lease?.acknowledgeRevision?.(result?.review_revision))
    throw new Error("Máy chủ không trả revision mới sau khi tải ảnh.");
  target.review_revision = result.review_revision;
}

export async function batDauHaiBen(danhSachTep, metadata) {
  if (state.busy) return;
  // Keep the legacy single-File contract while allowing ordered image lists per side.
  const imageEntries = Object.fromEntries(["L", "R"].map(side => [
    side,
    (Array.isArray(danhSachTep?.[side]) ? danhSachTep[side] : danhSachTep?.[side] ? [danhSachTep[side]] : []).map((item, index) => ({
      file: item && typeof item === "object" && "file" in item ? item.file : item,
      dicom: item && typeof item === "object" && "file" in item ? item.dicom : metadata.dicom?.[side],
      intakeKey: item && typeof item === "object" && typeof item.id === "string"
        ? item.id
        : `${item?.name || item?.file?.name || "image"}:${item?.size || item?.file?.size || 0}:${item?.lastModified || item?.file?.lastModified || 0}:${index}`,
      replacesImageId: item?.replaces_image_id ?? item?.replacesImageId ?? null,
      expectedRevision: item?.expected_revision ?? item?.expectedRevision ?? null,
      index,
    })),
  ]));
  const uploadSides = ["L", "R"].filter(side => imageEntries[side].length > 0);
  const imageCount = uploadSides.reduce((total, side) => total + imageEntries[side].length, 0);
  const activeOvarySide = metadata.active_ovary_side || (imageEntries.L.length && imageEntries.R.length ? "BOTH" : imageEntries.L.length ? "LEFT" : "RIGHT");
  const contralateralStatus = metadata.contralateral_status ?? (imageEntries.L.length && imageEntries.R.length ? "UNKNOWN" : null);
  if (!uploadSides.length)
    return toast("Cần ít nhất một ảnh buồng trứng trước khi chạy.", true);
  if (uploadSides.length === 1 && !["SURGICALLY_ABSENT", "NOT_VISUALIZED"].includes(contralateralStatus))
    return toast("Cần ghi nhận đúng tình trạng bên không có ảnh trước khi chạy.", true);
  if (imageCount > 40 || ["L", "R"].some(side => imageEntries[side].length > 20))
    return toast("Mỗi bên chỉ được tải tối đa 20 ảnh.", true);
  if (imageEntries.L.concat(imageEntries.R).some(entry => !entry.file || entry.file.size > 20 * 1024 * 1024))
    return toast("Mỗi ảnh phải có dữ liệu và không vượt quá 20 MB.", true);
  if (!metadata.study_date)
    return toast("Chọn ngày khám trước khi chạy.", true);

  const identity = state.user?.id,
    operation = Symbol();
  setBusy(true);
  state.operation = operation;
  state.controller = new AbortController();
  const signal = state.controller.signal,
    active = () => state.user?.id === identity && !signal.aborted && (metadata.isCurrent?.() ?? true);
  const cancel = $("[data-action=cancel-upload]");
  if (cancel) cancel.disabled = true;
  const indicator = setTimeout(() => {
    if (cancel) cancel.disabled = false;
  }, 1000);
  const timeout = setTimeout(() => state.controller?.abort("timeout"), 30 * 60 * 1000);
  const stage = (s, text) => {
    const el = $("#stage-" + s);
    if (el) el.textContent = text;
  };
  const check = () => {
    if (!active())
      throw new DOMException("Đã đổi phiên hoặc dừng chờ", "AbortError");
    if (pending?.lease && !pending.lease.editable)
      throw new DOMException("Quyền chỉnh sửa ca đã hết hạn", "AbortError");
  };
  const leaseHeaders = () => {
    const leaseToken = pending?.lease?.leaseToken?.();
    const pageInstanceId = pending?.lease?.pageInstanceId;
    if (!pending?.lease?.editable || !leaseToken || !pageInstanceId)
      throw new Error("Máy chủ chưa xác nhận quyền chỉnh sửa ca.");
    return {
      "X-Case-Lease-Token": leaseToken,
      "X-Case-Page-Instance-Id": pageInstanceId,
    };
  };
  const uploadIdempotencyKey = (side, entry) => {
    if (/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(entry.intakeKey))
      return entry.intakeKey;
    pending.uploadIdempotencyKeys ??= new Map();
    const entryKey = `${side}\0${entry.intakeKey}`;
    if (!pending.uploadIdempotencyKeys.has(entryKey))
      pending.uploadIdempotencyKeys.set(entryKey, crypto.randomUUID());
    return pending.uploadIdempotencyKeys.get(entryKey);
  };
  const ensureCaseLease = async () => {
    if (pending.lease?.editable && pending.lease.leaseToken?.()) return;
    pending.lease?.release();
    pending.lease = null;
    const target = pending;
    const lease = await acquireLease(target.study_id, (message) => {
      target.leaseLost = true;
      if (target === pending && state.user?.id === identity) {
        if (state.operation) state.controller?.abort("lease-lost");
        toast(message, true);
      }
    });
    if (!lease.editable || !lease.leaseToken()) {
      lease.release();
      throw new Error(lease.label || "Máy chủ chưa cấp quyền chỉnh sửa ca.");
    }
    target.lease = lease;
    target.leaseLost = false;
  };
  async function upload(side, entry) {
    check();
    let anh = pending.images.find((i) => i.laterality === side && i.intakeKey === entry.intakeKey);
    if (!anh) {
      stage(side, `Đang tải ảnh ${entry.index + 1}/${imageEntries[side].length}…`);
      const uploadKey = uploadIdempotencyKey(side, entry);
      const requestHeaders = themHeadersBanSuaDoiTaiLen(leaseHeaders(), pending.lease, entry);
      const result = await taiLenTep(
        entry.file,
        pending.study_id,
        side,
        (p) => {
          const el = $("#progress-" + side);
          if (el) el.value = p;
        },
        signal,
        entry.dicom,
        requestHeaders,
        uploadKey,
      );
      check();
      acknowledgeUploadRevision(result, pending.lease, pending);
      anh = {
        ...result,
        laterality: side,
        intakeKey: entry.intakeKey,
        inferenceIdempotencyKey: uploadKey,
        intakeIndex: entry.index,
        viewLabel: `Ảnh ${entry.index + 1}/${imageEntries[side].length}`,
        history: [],
        redo: [],
        seen: false,
        notes: "",
        morphology: "",
      };
      pending.images.push(anh);
      tracker.startTask(anh.image_id, null);
    }
    return anh;
  }
  function open() {
    check();
    state.case = {
      ...pending,
      images: pending.images,
      status: pending.images.every((i) => i.prediction)
        ? "AI_DONE"
        : "IN_REVIEW",
    };
    delete state.case.files;
    pending.lease?.handoff?.();
    pending = null;
    location.hash = "#viewer/" + state.case.study_id;
  }
  try {
    const targetPid = (metadata.pid || "").trim();
    const targetDirectoryId = (metadata.patient_directory_id || "").trim();
    const targetPatientRef = targetDirectoryId ? `directory:${targetDirectoryId}` : targetPid ? `source:${targetPid}` : "";
    if (
      !pending ||
      pending.owner !== identity ||
      pending.files.L !== danhSachTep.L ||
      pending.files.R !== danhSachTep.R ||
      pending.active_ovary_side !== activeOvarySide ||
      pending.contralateral_status !== contralateralStatus ||
      (pending.requested_patient_ref !== undefined && pending.requested_patient_ref !== targetPatientRef)
    ) {
      pending = null;
      // Validate the entire selection before creating any persistent case.
      for (const side of uploadSides) {
        for (const entry of imageEntries[side]) {
          check();
          const body = new FormData();
          body.append("file", entry.file);
          stage(side, `Kiểm tra ảnh ${entry.index + 1}/${imageEntries[side].length} trước khi tạo ca…`);
          await request("/api/intake/extract-metadata?validate_quality=true", {
            method: "POST", body, signal,
          });
          check();
        }
      }
      const result = metadata.prepared_case || await request("/api/cases", {
        method: "POST",
        body: {
          patient_id: targetPid && targetPid.trim() ? targetPid.trim() : null,
          patient_directory_id: targetDirectoryId || null,
          patient_age: state.capabilities?.synthetic_demo_mode === true ? null : (metadata.patient_age == null ? null : String(metadata.patient_age)),
          active_ovary_side: activeOvarySide,
          contralateral_status: contralateralStatus || "UNKNOWN",
          menopausal_status: metadata.menopausal_status || null,
          clinical_notes: state.capabilities?.synthetic_demo_mode === true ? null : (metadata.reason || null),
          study_date: metadata.study_date,
        },
        headers: metadata.idempotency_key
          ? { "Idempotency-Key": metadata.idempotency_key }
          : {},
        signal,
      });
      check();
      pending = {
        ...result,
        owner: identity,
        files: { ...danhSachTep },
        images: [],
        requested_patient_ref: targetPatientRef,
        active_ovary_side: activeOvarySide,
        contralateral_status: contralateralStatus || "UNKNOWN",
        intakeSidesReady: !metadata.prepared_case,
      };
      document.querySelectorAll(".intake-images .dropzone").forEach(zone => { zone.dataset.uploadLocked = "true"; });
      const visitNumber = document.querySelector("[data-visit-no]");
      if (visitNumber) visitNumber.textContent = /^\d{6}$/.test(result.visit_no || "") ? result.visit_no : "Chưa cấp";
      await ensureCaseLease();
      try {
        await tracker.startSession(pending.study_id, {
          participant_code: metadata.participant_code,
          participant_role: metadata.participant_role,
          data_origin: metadata.data_origin || "live",
          local_owner_id: identity,
        }, leaseHeaders());
        state.hitl_session = tracker.getSessionId();
      } catch (e) {
        console.warn("HITL session init notice:", e);
      }
    }
    await ensureCaseLease();
    if (!pending.intakeSidesReady) {
      const expectedRevision = pending.lease.expectedRevision?.();
      if (!Number.isInteger(expectedRevision))
        throw new Error("Máy chủ chưa xác nhận revision hiện tại của ca.");
      const intakeSides = await request(`/api/cases/${pending.study_id}/intake-sides`, {
        method: "PUT", headers: leaseHeaders(), signal,
        body: {
          active_ovary_side: activeOvarySide,
          contralateral_status: contralateralStatus || "UNKNOWN",
          menopausal_status: metadata.menopausal_status || null,
          expected_revision: expectedRevision,
        },
      });
      check();
      if (!pending.lease.acknowledgeRevision?.(intakeSides.review_revision))
        throw new Error("Máy chủ không trả revision mới sau khi cập nhật bên khám.");
      pending.review_revision = intakeSides.review_revision;
      pending.intakeSidesReady = true;
    }
    const setStep = (stepNum) => {
      const spans = document.querySelectorAll(".stepper span");
      spans.forEach((s, idx) => {
        s.classList.toggle("current", idx === stepNum - 1);
        s.classList.toggle("done", idx < stepNum - 1);
      });
    };
    setStep(1);
    // Upload each selected still frame before inference so failures preserve the full study.
    for (const side of uploadSides) {
      for (const entry of imageEntries[side]) await upload(side, entry);
    }
    let completedImages = 0;
    for (const side of uploadSides) for (const anh of pending.images.filter(item => item.laterality === side)) {
      check();
      if (anh.prediction) { completedImages++; continue; }
      setStep(2);
      stage(side, `Kiểm tra chất lượng ảnh ${anh.intakeIndex + 1}/${imageEntries[side].length}…`);
      const quality = await request(
        "/api/validate-image?image_id=" + encodeURIComponent(anh.image_id),
        { method: "POST", signal, headers: leaseHeaders() },
      );
      anh.iqa = quality;
      if (!quality.is_acceptable && !anh.iqaOverride) {
        const iqaPct = quality.iqa_score != null ? Math.round(quality.iqa_score * 100) : 0;
        throw Object.assign(
          Error(
            `Ảnh buồng trứng ${side === "L" ? "trái" : "phải"} chưa đạt kiểm chuẩn chất lượng (IQA: ${iqaPct}%): ${quality.message || "Ảnh bị mờ, thiếu tương phản hoặc có bóng cản lớn. Khuyến nghị chỉnh máy siêu âm và chụp lại."}`,
          ),
          { qualityImage: anh, qualityReport: quality },
        );
      }
      setStep(3);
      stage(side, `AI đang phân đoạn ảnh ${anh.intakeIndex + 1}/${imageEntries[side].length}…`);
      tracker.track(anh.image_id, "INFERENCE_START");
      let duDoan;
      anh.inferenceIdempotencyKey ??= uploadIdempotencyKey(side, imageEntries[side].find(entry => entry.intakeKey === anh.intakeKey));
      try {
        const expectedRevision = pending.lease.expectedRevision?.();
        if (!Number.isInteger(expectedRevision))
          throw new Error("Máy chủ chưa xác nhận revision hiện tại của ca.");
        duDoan = await request(
          "/api/predict/" + encodeURIComponent(anh.image_id),
          {
            method: "POST",
            signal,
            timeoutMs: 120_000,
            headers: {
              ...leaseHeaders(),
              "Idempotency-Key": anh.inferenceIdempotencyKey,
              "X-Case-Expected-Revision": String(expectedRevision),
            },
          },
        );
        check();
        if (!pending.lease.acknowledgeRevision?.(duDoan.review_revision))
          throw new Error("Máy chủ không trả revision mới sau khi lưu dự đoán.");
        pending.review_revision = duDoan.review_revision;
        tracker.track(anh.image_id, "INFERENCE_END");
      } catch (err) {
        tracker.track(anh.image_id, "INFERENCE_FAILED", {
          error_type: err.name,
          http_status: err.status,
        });
        throw err;
      }
      check();
      setStep(4);
      anh.prediction = duDoan;
      anh.mask = decode(duDoan.rle_mask);
      anh.aiMask = anh.mask.slice();
      anh.source = duDoan.original_image_base64;
      anh.sourceIsModel = true;
      anh.measurements = duDoan.measurements;
      anh.anonymization = { status: "UNVERIFIED" };
      completedImages++;
      stage(side, `Đã phân đoạn ${completedImages}/${imageCount} ảnh · số đo sẽ cập nhật trong workstation`);
    }
    open();
  } catch (error) {
    const target = $("#intakeError");
    if (target && state.user?.id === identity) {
      for (const side of ["L", "R"]) {
        const sideEntries = imageEntries[side];
        const sideImages = pending?.images.filter((anh) => anh.laterality === side) ?? [];
        const completed = sideImages.filter((anh) => anh.prediction).length;
        if (!sideEntries.length) {
          stage(side, "Không có ảnh ở bên này");
        } else if (completed === sideEntries.length) {
          stage(side, `Đã phân đoạn ${completed}/${sideEntries.length} ảnh`);
        } else if (sideImages.length) {
          stage(side, `Đã tải ${sideImages.length}/${sideEntries.length} ảnh · chưa hoàn tất`);
        } else {
          stage(side, "Chưa tải ảnh · chưa hoàn tất");
        }
      }
      const userMessage = thongBaoThatBaiSuyLuan(error);
      const validationBlocked = ["CANDIDATE_ONLY", "VALIDATION_EVIDENCE_REQUIRED"].includes(error.modelUnavailabilityReason);
      target.innerHTML =
        errorBox(userMessage, validationBlocked ? null : "retry-upload-error", validationBlocked ? "AI đang chờ kiểm định" : "Chưa hoàn tất khám") +
        `<div class="actions" style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap">${pending?.images.length >= 1 ? button("Chuyển sang chế độ vẽ tay", "manual-fallback", "quiet") : ""}${error.qualityImage && state.capabilities.iqa_override ? button("Bỏ qua cảnh báo & tiếp tục", "iqa-override", "quiet") : ""}</div>`;
      const intakeHint = $("#intakeHint");
      if (intakeHint) intakeHint.textContent = validationBlocked ? "AI đang chờ kiểm định. Có thể tiếp tục khám bằng vẽ tay." : "Chưa hoàn tất khám. Xem thông báo bên dưới để thử lại hoặc tiếp tục bằng vẽ tay.";
      if (target.isConnected) target.scrollIntoView({ block: "center", behavior: "auto" });
      $("[data-action=retry-upload-error]")?.addEventListener("click", () => {
        if (metadata.onRetry) { metadata.onRetry(); return; }
        batDauHaiBen(danhSachTep, metadata);
      });
      $("[data-action=manual-fallback]")?.addEventListener(
        "click",
        async () => {
          if (state.busy) return;
          setBusy(true);
          const current = pending;
          try {
            for (const anh of current.images) {
              if (!anh.source) {
                const nguon = await request(
                  "/api/images/" +
                    encodeURIComponent(anh.image_id) +
                    "/viewer-source",
                );
                anh.source = nguon.original_image_base64;
                anh.sourceIsModel = true;
              }
              anh.mask ??= new Uint8Array(262144);
              anh.aiMask ??= anh.mask.slice();
            }
            if (state.user?.id !== identity) return;
            state.case = { ...current, status: "IN_REVIEW" };
            delete state.case.files;
            current.lease?.handoff?.();
            pending = null;
            location.hash = "#viewer/" + state.case.study_id;
          } catch (e) {
            toast(e.message, true);
          } finally {
            setBusy(false);
          }
        },
      );
      $("[data-action=iqa-override]")?.addEventListener("click", () =>
        modal(
          "Tiếp tục dù IQA cảnh báo",
          '<p>Thông tin chất lượng ảnh được giữ trong workstation. Máy chủ ghi nhận lý do xác nhận trước khi tiếp tục.</p><label class="field">Lý do<textarea name="reason" required minlength="5"></textarea></label><button class="btn primary" type="submit">Ghi nhận và tiếp tục</button>',
          async (e, d) => {
            const reason = new FormData(e.target).get("reason").trim();
            if (reason.length < 5) return;
            try {
              await request(
                "/api/images/" +
                  encodeURIComponent(error.qualityImage.image_id) +
                  "/iqa-override",
                { method: "POST", body: { reason } },
              );
              error.qualityImage.iqaOverride = true;
              d.close();
              batDauHaiBen(danhSachTep, metadata);
            } catch (err) {
              toast(err.message, true);
            }
          },
        ),
      );
    }
  } finally {
    clearTimeout(indicator);
    clearTimeout(timeout);
    if (cancel) cancel.disabled = false;
    if (state.operation === operation) {
      setBusy(false);
      state.operation = null;
    }
  }
}
