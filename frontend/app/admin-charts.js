// Inline-SVG/HTML charts for the admin Reports page. Colors are CSS tokens (--chart-*) themed in
// workstation-premium.css; palettes were checked with the dataviz validator for light and dark.
import { esc } from "./ui.js";

const share = (count, total) => (total > 0 ? Math.round((count / total) * 100) : null);
const pct = (count, total) => (share(count, total) === null ? "—" : `${share(count, total)}%`);
const EMPTY = '<div class="admin-chart__empty muted">Chưa có dữ liệu</div>';

// Rounded data-end, square at the baseline.
function columnPath(x, y, w, h, r = 4) {
  if (h <= 0) return "";
  const rr = Math.min(r, h, w / 2);
  return `M${x},${y + h}V${y + rr}Q${x},${y} ${x + rr},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h}Z`;
}

function niceMax(value) {
  if (value <= 5) return 5;
  const step = 10 ** Math.floor(Math.log10(value));
  return Math.ceil(value / step) * step;
}

// Every chart keeps a table twin so no value depends on color or hover.
export function renderTableView(headers, rows) {
  if (!rows.length) return "";
  return `
    <details class="admin-chart__table">
      <summary>Xem bảng số liệu</summary>
      <table>
        <thead><tr>${headers.map(h => `<th>${esc(h)}</th>`).join("")}</tr></thead>
        <tbody>${rows.map(r => `<tr>${r.map(c => `<td>${esc(String(c))}</td>`).join("")}</tr>`).join("")}</tbody>
      </table>
    </details>`;
}

/** Vertical columns for an ordered scale. items: [{ key, tick, label, count, tone }] */
export function renderColumnChart(items, unit, axisTitle) {
  const total = items.reduce((s, i) => s + i.count, 0);
  if (!total) return EMPTY;
  const W = 360, H = 190, top = 18, bottom = 34, left = 8, right = 8;
  const plotH = H - top - bottom, slot = (W - left - right) / items.length, bw = Math.min(30, slot - 8);
  const max = Math.max(...items.map(i => i.count));
  const cols = items.map((item, idx) => {
    const h = Math.round((item.count / max) * plotH);
    const x = left + idx * slot + (slot - bw) / 2;
    const y = top + plotH - h;
    return `
      <g class="admin-chart__hit">
        <title>${esc(item.key)}${item.label ? ` – ${esc(item.label)}` : ""}: ${item.count} ${unit} (${pct(item.count, total)})</title>
        <rect x="${left + idx * slot}" y="${top}" width="${slot}" height="${plotH}" class="admin-chart__hover"></rect>
        <path d="${columnPath(x, y, bw, h)}" class="admin-chart__fill--${item.tone}"></path>
        <text x="${x + bw / 2}" y="${y - 5}" text-anchor="middle" class="admin-chart__value">${item.count}</text>
        <text x="${x + bw / 2}" y="${top + plotH + 16}" text-anchor="middle" class="admin-chart__tick">${esc(item.tick)}</text>
      </g>`;
  }).join("");
  return `
    <svg viewBox="0 0 ${W} ${H}" class="admin-chart__svg" role="img" aria-label="${esc(axisTitle)}: biểu đồ cột, ${total} ${unit}">
      <line x1="${left}" x2="${W - right}" y1="${top + plotH}" y2="${top + plotH}" class="admin-chart__axis"></line>
      ${cols}
      <text x="${W / 2}" y="${H - 2}" text-anchor="middle" class="admin-chart__tick">${esc(axisTitle)}</text>
    </svg>`;
}

/** Ranked horizontal bars, one hue. total may include cases left out of the bars (shown as a note). */
export function renderBarList(items, unit, total = items.reduce((s, i) => s + i.count, 0)) {
  if (!items.some(i => i.count)) return EMPTY;
  const max = Math.max(...items.map(i => i.count));
  return `<div class="admin-chart__bars">${items.map(item => `
    <div class="admin-chart__bar-row" title="${esc(item.key)}: ${item.count} ${unit} (${pct(item.count, total)})">
      <span class="admin-chart__bar-label">${esc(item.key)}</span>
      <span class="admin-chart__bar-track" aria-hidden="true">
        <span class="admin-chart__bar admin-chart__bg--${item.tone}" style="width:${(item.count / max) * 100}%"></span>
      </span>
      <span class="admin-chart__bar-value">${item.count} <small class="muted">${pct(item.count, total)}</small></span>
    </div>`).join("")}</div>`;
}

/** Two-series daily line chart with a per-day hover column. trend: [{ date, total, completed }] */
export function renderTrendChart(trend) {
  if (!trend.length || !trend.some(t => t.total)) return EMPTY;
  const W = 360, H = 200, top = 14, bottom = 26, left = 26, right = 12;
  const plotW = W - left - right, plotH = H - top - bottom;
  const max = niceMax(Math.max(...trend.map(t => t.total)));
  const step = trend.length > 1 ? plotW / (trend.length - 1) : 0;
  const x = i => left + (trend.length > 1 ? i * step : plotW / 2);
  const y = v => top + plotH - (v / max) * plotH;
  const line = key => trend.map((t, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(t[key]).toFixed(1)}`).join("");
  const grid = [0, max / 2, max].map(v => `
    <line x1="${left}" x2="${W - right}" y1="${y(v)}" y2="${y(v)}" class="admin-chart__${v ? "grid" : "axis"}"></line>
    <text x="${left - 6}" y="${y(v) + 4}" text-anchor="end" class="admin-chart__tick">${Math.round(v)}</text>`).join("");
  const every = Math.ceil(trend.length / 7);
  const last = trend.length - 1;
  // The last date is always labelled, so drop a regular tick that would collide with it.
  const ticks = trend.map((t, i) => ((i % every === 0 && last - i >= every) || i === last)
    ? `<text x="${x(i)}" y="${H - 6}" text-anchor="middle" class="admin-chart__tick">${esc(t.date)}</text>` : "").join("");
  const hits = trend.map((t, i) => `
    <g class="admin-chart__hit">
      <title>Ngày ${esc(t.date)}: ${t.total} tiếp nhận, ${t.completed} hoàn tất</title>
      <rect x="${x(i) - Math.max(step, 24) / 2}" y="${top}" width="${Math.max(step, 24)}" height="${plotH}" class="admin-chart__hover"></rect>
      <line x1="${x(i)}" x2="${x(i)}" y1="${top}" y2="${top + plotH}" class="admin-chart__crosshair"></line>
    </g>`).join("");
  const dots = key => trend.map((t, i) => `<circle cx="${x(i)}" cy="${y(t[key])}" r="3.5" class="admin-chart__dot admin-chart__stroke--${key}"></circle>`).join("");
  return `
    <div class="admin-chart__legend">
      <span><i class="admin-chart__bg--total"></i>Tiếp nhận</span>
      <span><i class="admin-chart__bg--completed"></i>Hoàn tất</span>
    </div>
    <svg viewBox="0 0 ${W} ${H}" class="admin-chart__svg" role="img" aria-label="Xu hướng tiếp nhận và hoàn tất theo ngày">
      ${grid}${ticks}${hits}
      <path d="${line("total")}" class="admin-chart__line admin-chart__stroke--total"></path>
      <path d="${line("completed")}" class="admin-chart__line admin-chart__stroke--completed"></path>
      ${dots("total")}${dots("completed")}
    </svg>`;
}

/** Part-to-whole donut (<= 4 parts) with the headline share in the middle. parts: [{ key, count, tone }] */
export function renderDonutChart(parts, total, centerLabel, unit) {
  if (!total) return EMPTY;
  const r = 52, c = 2 * Math.PI * r, gap = parts.filter(p => p.count).length > 1 ? 2 : 0;
  let offset = 0;
  const arcs = parts.map(p => {
    const len = (p.count / total) * c;
    const arc = p.count ? `<circle r="${r}" cx="70" cy="70" class="admin-chart__arc admin-chart__stroke--${p.tone}"
      stroke-dasharray="${Math.max(len - gap, 0.01)} ${c}" stroke-dashoffset="${-offset}"><title>${esc(p.key)}: ${p.count} ${unit} (${pct(p.count, total)})</title></circle>` : "";
    offset += len;
    return arc;
  }).join("");
  return `
    <div class="admin-chart__donut">
      <svg viewBox="0 0 140 140" role="img" aria-label="${esc(centerLabel)}: ${pct(parts[0].count, total)}">
        <g transform="rotate(-90 70 70)">
          <circle r="${r}" cx="70" cy="70" class="admin-chart__arc admin-chart__track"></circle>${arcs}
        </g>
        <text x="70" y="70" text-anchor="middle" class="admin-chart__hero">${pct(parts[0].count, total)}</text>
        <text x="70" y="90" text-anchor="middle" class="admin-chart__tick">${esc(centerLabel)}</text>
      </svg>
      <ul class="admin-chart__key">${parts.map(p => `
        <li><i class="admin-chart__bg--${p.tone}"></i><span>${esc(p.key)}</span><strong>${p.count}</strong><small class="muted">${pct(p.count, total)}</small></li>`).join("")}
      </ul>
    </div>`;
}

/** One 100% stacked bar for ordered bins, labelled inside only when the segment fits. */
export function renderStackedBar(parts, unit) {
  const total = parts.reduce((s, p) => s + p.count, 0);
  if (!total) return EMPTY;
  return `
    <div class="admin-chart__stack" role="img" aria-label="${parts.map(p => `${p.key}: ${p.count} ${unit}`).join("; ")}">
      ${parts.filter(p => p.count).map(p => `
        <span class="admin-chart__bg--${p.tone}" style="flex:${p.count}" title="${esc(p.key)}: ${p.count} ${unit} (${pct(p.count, total)})">${share(p.count, total) >= 12 ? pct(p.count, total) : ""}</span>`).join("")}
    </div>
    <ul class="admin-chart__key admin-chart__key--row">${parts.map(p => `
      <li><i class="admin-chart__bg--${p.tone}"></i><span>${esc(p.key)}</span><strong>${p.count}</strong><small class="muted">${unit}</small></li>`).join("")}
    </ul>`;
}

/** Lollipop ranking. items: [{ key, count }] sorted desc. */
export function renderLollipop(items, total, unit) {
  if (!items.length) return EMPTY;
  const max = items[0].count;
  return `<ol class="admin-chart__lollipop">${items.map((item, i) => `
    <li title="${esc(item.key)}: ${item.count} ${unit} (${pct(item.count, total)})">
      <span class="admin-chart__rank">${i + 1}</span>
      <span class="admin-chart__bar-label">${esc(item.key)}</span>
      <span class="admin-chart__stem" aria-hidden="true"><span style="width:${(item.count / max) * 100}%"></span></span>
      <span class="admin-chart__bar-value">${item.count} <small class="muted">${pct(item.count, total)}</small></span>
    </li>`).join("")}</ol>`;
}

// The "not recorded" bucket would dwarf every bar, so it is stated as text instead (the table keeps it).
export function renderUnrecordedNote(count, total, unit, what) {
  return count ? `<p class="admin-chart__note muted">${count}/${total} ${unit} ${esc(what)}.</p>` : "";
}
