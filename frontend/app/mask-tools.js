export function components(matNa) {
  const visited = new Uint8Array(matNa.length),
    groups = [];
  for (let i = 0; i < matNa.length; i++) {
    if (!matNa[i] || visited[i]) continue;
    const q = [i];
    visited[i] = 1;
    for (let n = 0; n < q.length; n++) {
      const p = q[n],
        x = p % 512,
        y = Math.floor(p / 512);
      for (const v of [
        x > 0 ? p - 1 : -1,
        x < 511 ? p + 1 : -1,
        y > 0 ? p - 512 : -1,
        y < 511 ? p + 512 : -1,
        x > 0 && y > 0 ? p - 513 : -1,
        x < 511 && y > 0 ? p - 511 : -1,
        x > 0 && y < 511 ? p + 511 : -1,
        x < 511 && y < 511 ? p + 513 : -1,
      ])
        if (v >= 0 && matNa[v] && !visited[v]) {
          visited[v] = 1;
          q.push(v);
        }
    }
    groups.push(q);
  }
  return groups;
}
export function donDepMatNa(matNa, action) {
  const out = matNa.slice();
  if (action === "small") {
    for (const group of components(matNa))
      if (group.length < 50) for (const p of group) out[p] = 0;
  } else if (action === "smooth") {
    for (let y = 1; y < 511; y++)
      for (let x = 1; x < 511; x++) {
        let n = 0;
        for (let dy = -1; dy <= 1; dy++)
          for (let dx = -1; dx <= 1; dx++) n += matNa[(y + dy) * 512 + x + dx];
        out[y * 512 + x] = n >= 5 ? 1 : 0;
      }
  } else if (action === "fill") {
    const exterior = new Uint8Array(matNa.length),
      q = [];
    for (let i = 0; i < 512; i++)
      for (const p of [i, 511 * 512 + i, i * 512, i * 512 + 511])
        if (!matNa[p] && !exterior[p]) {
          exterior[p] = 1;
          q.push(p);
        }
    for (let n = 0; n < q.length; n++) {
      const p = q[n],
        x = p % 512,
        y = Math.floor(p / 512);
      for (const v of [
        x > 0 ? p - 1 : -1,
        x < 511 ? p + 1 : -1,
        y > 0 ? p - 512 : -1,
        y < 511 ? p + 512 : -1,
      ])
        if (v >= 0 && !matNa[v] && !exterior[v]) {
          exterior[v] = 1;
          q.push(v);
        }
    }
    for (let i = 0; i < out.length; i++)
      if (!matNa[i] && !exterior[i]) out[i] = 1;
  }
  return out;
}
export function floodFill(matNa, startX, startY, fillVal = 1) {
  if (startX < 0 || startX >= 512 || startY < 0 || startY >= 512) return matNa;
  const startIdx = startY * 512 + startX;
  const target = matNa[startIdx];
  if (target === fillVal) return matNa;
  const out = matNa.slice();
  const q = [startIdx];
  out[startIdx] = fillVal;
  for (let n = 0; n < q.length; n++) {
    const p = q[n],
      x = p % 512,
      y = Math.floor(p / 512);
    for (const v of [
      x > 0 ? p - 1 : -1,
      x < 511 ? p + 1 : -1,
      y > 0 ? p - 512 : -1,
      y < 511 ? p + 512 : -1,
    ]) {
      if (v >= 0 && matNa[v] === target && out[v] !== fillVal) {
        out[v] = fillVal;
        q.push(v);
      }
    }
  }
  return out;
}
