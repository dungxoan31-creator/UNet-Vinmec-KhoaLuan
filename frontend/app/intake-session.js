// A request belongs to one account, intake instance, side and exact file selection.
export function taoPhienTiepNhan(currentIdentity) {
  const identity = currentIdentity();
  const slots = new Map();
  let disposed = false;
  const active = () => !disposed && currentIdentity() === identity;
  return {
    active,
    select(side, tep) {
      slots.get(side)?.controller.abort();
      const selection = { file: tep, controller: new AbortController() };
      slots.set(side, selection);
      return {
        signal: selection.controller.signal,
        current: () => active() && slots.get(side) === selection && !selection.controller.signal.aborted,
      };
    },
    remove(side) {
      slots.get(side)?.controller.abort();
      slots.delete(side);
    },
    dispose() {
      disposed = true;
      for (const selection of slots.values()) selection.controller.abort();
      slots.clear();
    },
  };
}

export const createIntakeSession = taoPhienTiepNhan;

export function keHoachThaHaiBen(danhSachTep, suggest) {
  const hints = danhSachTep.map(tep => suggest(tep.name));
  const distinct = hints.length === 2 && hints.includes("L") && hints.includes("R");
  return danhSachTep.map((tep, index) => ({
    file: tep,
    side: distinct ? hints[index] : index === 0 ? "L" : "R",
    needsConfirmation: !distinct,
  }));
}

export const planBilateralDrop = keHoachThaHaiBen;

export function cacBenTiepNhanSanSang(danhSachTep, confirmed, unavailableStatus) {
  const sides = ["L", "R"];
  const imageSides = sides.filter((side) => Boolean(danhSachTep?.[side]));
  if (imageSides.length === 0) return false;
  return sides.every((side) => {
    if (danhSachTep?.[side]) return Boolean(confirmed?.[side]) && !unavailableStatus?.[side];
    return ["SURGICALLY_ABSENT", "NOT_VISUALIZED"].includes(unavailableStatus?.[side]);
  });
}

export const intakeSidesReady = cacBenTiepNhanSanSang;
