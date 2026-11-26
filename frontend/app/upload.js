import { state, setBusy } from "./state.js";
import { request } from "./api.js";
import { decode } from "./coordinates.js";
import { $, errorBox, button, toast, modal } from "./ui.js";
import { tracker } from "./hitl-tracker.js";
import { acquireLease } from "./leases.js";
let pending = null;
export const MAX_INTAKE_IMAGE_BYTES = 24 * 1024 * 1024;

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
    throw new Error("Máy chủ không trả revision mới sau khi lưu thay đổi.");
  target.review_revision = result.review_revision;
}

export async function batDauHaiBen(danhSachTep, metadata) {
  if (state.busy) return;
  // Keep the legacy single-File contract while allowing ordered image lists per side.
  const imageEntries = Object.fromEntries(["L", "R"].map(side => [
    side,
    (Array.isArray(danhSachTep?.[side]) ? danhSachTep[side] : danhSachTep?.[side] ? [danhSachTep[side]] : []).map((item, index) => ({
      file: item && typeof item === "object" && "file" in item ? item.file : item,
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
  if (imageCount > 2)
    return toast("Mỗi ca khám chỉ được tải tối đa 2 ảnh.", true);
  if (imageEntries.L.concat(imageEntries.R).some(entry => !entry.file || entry.file.size > 20 * 1024 * 1024))
    return toast("Mỗi ảnh phải có dữ liệu và không vượt quá 20 MiB.", true);
  if (imageEntries.L.concat(imageEntries.R).reduce((total, entry) => total + entry.file.size, 0) > MAX_INTAKE_IMAGE_BYTES)
    return toast("Tổng dung lượng ảnh của một lượt tiếp nhận không được vượt quá 24 MiB.", true);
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
  function open() {
    check();
    state.case = {
      ...pending,
      images: pending.images,
      report_status: pending.images.some(i => i.prediction) ? "ANALYZED" : "PENDING",
    };
    delete state.case.files;
    pending.lease?.handoff?.();
    pending = null;
    setBusy(false);
    const targetHash = "#viewer/" + encodeURIComponent(state.case.study_id);
    if (location.hash === targetHash) {
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    } else {
      location.hash = targetHash;
    }
  }
  try {
    const targetPid = (metadata.pid || "").trim();
    const targetDirectoryId = (metadata.patient_directory_id || "").trim();
    const targetPatientRef = targetDirectoryId ? `directory:${targetDirectoryId}` : targetPid ? `source:${targetPid}` : "";
    if (
      !pending ||
      pending.owner !== identity ||
      (metadata.study_id && pending.study_id !== metadata.study_id) ||
      pending.files.L !== danhSachTep.L ||
      pending.files.R !== danhSachTep.R ||
      pending.active_ovary_side !== activeOvarySide ||
      pending.contralateral_status !== contralateralStatus ||
      (pending.requested_patient_ref !== undefined && pending.requested_patient_ref !== targetPatientRef)
    ) {
      pending = null;
      const entries = uploadSides.flatMap(side => imageEntries[side].map(entry => ({ ...entry, side })));
      const body = new FormData();
      if (metadata.start_exam) body.append("start_exam", "true");
      if (metadata.study_id) {
        body.append("study_id", metadata.study_id);
        body.append("expected_revision", String(metadata.expected_revision));
      }
      body.append("case", JSON.stringify({
        patient_id: targetPid && targetPid.trim() ? targetPid.trim() : null,
        patient_directory_id: targetDirectoryId || null,
        patient_age: state.capabilities?.synthetic_demo_mode === true ? null : (metadata.patient_age == null ? null : String(metadata.patient_age)),
        active_ovary_side: activeOvarySide,
        contralateral_status: contralateralStatus || "UNKNOWN",
        menopausal_status: metadata.menopausal_status || null,
        clinical_notes: state.capabilities?.synthetic_demo_mode === true ? null : (metadata.reason || null),
        study_date: metadata.study_date,
      }));
      for (const entry of entries) {
        body.append("files", entry.file);
        body.append("lateralities", entry.side);
      }
      for (const side of uploadSides) stage(side, `Đang kiểm tra và tải ${imageEntries[side].length} ảnh…`);
      let result;
      try {
        metadata.idempotency_key ??= crypto.randomUUID();
        result = await request("/api/intake/cases", {
          method: "POST",
          body,
          headers: { "Idempotency-Key": metadata.idempotency_key },
          signal,
          timeoutMs: 30 * 60 * 1000,
        });
      } catch (error) {
        if (!error.status || error.status === 408 || error.status >= 500) {
          metadata.onCommitUncertain?.();
          error.intakeCommitUncertain = true;
        } else if ([400, 413, 422].includes(error.status)) {
          metadata.onIntakeRejected?.();
          if (error.status === 413 && error.message === "Yêu cầu thất bại (413).")
            error.message = "Yêu cầu tiếp nhận vượt quá 25 MiB. Giảm dung lượng bộ ảnh rồi thử lại.";
        }
        throw error;
      }
      check();
      if (!Array.isArray(result.images) || result.images.length !== entries.length ||
          result.images.some((image, index) => image.laterality !== entries[index].side || !image.image_id)) {
        metadata.onCommitUncertain?.();
        throw new Error("Phản hồi lưu ca chưa đủ ảnh. Thử lại để đối soát kết quả.");
      }
      pending = {
        ...result,
        owner: identity,
        files: { ...danhSachTep },
        images: result.images.map((image, index) => ({
          ...image,
          intakeIndex: entries[index].index,
          viewLabel: `Ảnh ${entries[index].index + 1}/${imageEntries[image.laterality].length}`,
          history: [],
          redo: [],
          seen: false,
          notes: "",
          morphology: "",
        })),
        requested_patient_ref: targetPatientRef,
        active_ovary_side: activeOvarySide,
        contralateral_status: contralateralStatus,
      };
      document.querySelectorAll(".intake-images .dropzone").forEach(zone => { zone.dataset.uploadLocked = "true"; });
      metadata.onCaseReady?.(result.visit_no);
      await ensureCaseLease();
      try {
        await tracker.startSession(pending.study_id, {
          participant_code: metadata.participant_code,
          participant_role: metadata.participant_role,
          data_origin: metadata.data_origin || "live",
          local_owner_id: identity,
        }, leaseHeaders());
        state.hitl_session = tracker.getSessionId();
        for (const image of pending.images) tracker.startTask(image.image_id, null);
      } catch (e) {
        console.warn("HITL session init notice:", e);
      }
    }
    await ensureCaseLease();
    const setStep = (stepNum) => {
      const spans = document.querySelectorAll(".stepper span");
      spans.forEach((s, idx) => {
        s.classList.toggle("current", idx === stepNum - 1);
        s.classList.toggle("done", idx < stepNum - 1);
      });
    };
    let completedImages = 0;
    // A quality problem on one image must not block AI for the other: hold it back, analyse
    // the rest, then raise the first problem (same message and override flow as before).
    let qualityError = null;
    const heldBack = new Set();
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
      if (!quality.is_acceptable || quality.warning_override_required) {
        const iqaPct = quality.iqa_score != null ? Math.round(quality.iqa_score * 100) : 0;
        const warning = quality.details?.find((item) => item.status === "WARN")?.desc;
        heldBack.add(anh);
        stage(side, `Ảnh ${anh.intakeIndex + 1}/${imageEntries[side].length} cần xem lại chất lượng`);
        qualityError ??= Object.assign(
          Error(
            `Ảnh buồng trứng ${side === "L" ? "trái" : "phải"} có vấn đề chất lượng (IQA: ${iqaPct}%): ${warning || quality.message || "Kiểm tra lại ảnh nguồn."}`,
          ),
          { qualityImage: quality.warning_override_required ? anh : null },
        );
      }
    }
    for (const side of uploadSides) for (const anh of pending.images.filter(item => item.laterality === side)) {
      check();
      if (anh.prediction || heldBack.has(anh)) continue;
      setStep(3);
      stage(side, `AI đang phân đoạn ảnh ${anh.intakeIndex + 1}/${imageEntries[side].length}…`);
      tracker.track(anh.image_id, "INFERENCE_START");
      let duDoan;
      try {
        duDoan = await request(
          "/api/predict/" + encodeURIComponent(anh.image_id),
          {
            method: "POST",
            signal,
            timeoutMs: 120_000,
            headers: {
              ...themHeadersBanSuaDoiTaiLen(leaseHeaders(), pending.lease, {}),
              "Idempotency-Key": anh.image_id,
            },
          },
        );
        check();
        acknowledgeUploadRevision(duDoan, pending.lease, pending);
        tracker.track(anh.image_id, "INFERENCE_END");
      } catch (err) {
        tracker.track(anh.image_id, "INFERENCE_FAILED", {
          error_type: err.name,
          http_status: err.status,
        });
        if (metadata.openManualWhenUnavailable && err.status === 503 &&
            ["CHECKPOINT_UNAVAILABLE", "CANDIDATE_ONLY", "VALIDATION_EVIDENCE_REQUIRED"].includes(err.modelUnavailabilityReason)) {
          open();
          toast("AI chưa sẵn sàng. Ảnh đã được lưu để bác sĩ tiếp tục rà soát thủ công.", true);
          return;
        }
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
    if (qualityError) throw qualityError;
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
      const userMessage = error.intakeCommitUncertain
        ? "Chưa xác nhận được kết quả lưu ca và ảnh. Thử lại với cùng bộ ảnh để đối soát."
        : thongBaoThatBaiSuyLuan(error);
      const validationBlocked = ["CANDIDATE_ONLY", "VALIDATION_EVIDENCE_REQUIRED"].includes(error.modelUnavailabilityReason);
      const title = validationBlocked ? "AI đang chờ kiểm định" : "Không thể phân tích AI";
      target.innerHTML =
        errorBox(userMessage, null, title) +
        `<div class="actions" style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap">${pending?.images.length >= 1 ? button("Tiếp tục bằng vẽ tay", "manual-fallback", "primary") : ""}${!validationBlocked ? button("Thử lại phân tích AI", "retry-upload-error", "quiet") : ""}${error.qualityImage && state.capabilities.iqa_override ? button("Bỏ qua cảnh báo & tiếp tục", "iqa-override", "quiet") : ""}</div>`;
      const intakeHint = $("#intakeHint");
      if (intakeHint) intakeHint.textContent = validationBlocked ? "AI đang chờ kiểm định. Có thể tiếp tục khám bằng vẽ tay." : "Không thể chạy phân tích AI. Bạn có thể tiếp tục bằng vẽ tay hoặc thử lại.";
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
            state.case = { ...current };
            delete state.case.files;
            current.lease?.handoff?.();
            pending = null;
            setBusy(false);
            const targetHash = "#viewer/" + state.case.study_id;
            if (location.hash === targetHash) {
              window.dispatchEvent(new HashChangeEvent("hashchange"));
            } else {
              location.hash = targetHash;
            }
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
          '<p>Máy chủ ghi nhận lý do xác nhận trước khi tiếp tục.</p><label class="field"><span>Lý do <span class="required-mark" aria-hidden="true">*</span></span><textarea name="reason" required minlength="5" maxlength="240"></textarea></label><button class="btn primary" type="submit">Ghi nhận và tiếp tục</button>',
          async (e, d) => {
            const reason = new FormData(e.target).get("reason").trim();
            const target = pending;
            if (reason.length < 5 || state.busy || target?.owner !== identity ||
                !target.images.includes(error.qualityImage)) return;
            setBusy(true);
            let succeeded = false;
            try {
              await ensureCaseLease();
              if (pending !== target || state.user?.id !== identity || metadata.isCurrent?.() === false) return;
              const result = await request(
                "/api/images/" +
                  encodeURIComponent(error.qualityImage.image_id) +
                  "/iqa-override",
                {
                  method: "POST",
                  body: { reason },
                  headers: themHeadersBanSuaDoiTaiLen(leaseHeaders(), target.lease, {}),
                },
              );
              if (pending !== target || state.user?.id !== identity) return;
              acknowledgeUploadRevision(result, target.lease, target);
              d.close();
              succeeded = true;
            } catch (err) {
              toast(err.message, true);
            } finally {
              setBusy(false);
            }
            if (succeeded) {
              if (metadata.onRetry) metadata.onRetry();
              else batDauHaiBen(danhSachTep, metadata);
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
