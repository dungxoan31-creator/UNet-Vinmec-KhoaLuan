// A4 portrait minus the 12 mm @page margins in report-preview.css.
const PRINTABLE_WIDTH_MM = 186;
const PRINTABLE_HEIGHT_MM = 273;
// Below this the text becomes too small to read; such content is left to overflow instead.
const MIN_SCALE = 0.7;

/** Shrink the print root uniformly so the form fits one A4 page; returns the scale applied. */
export function fitPrintRootToOnePage(root) {
  const previousStyle = root.getAttribute("style");
  const wasHidden = root.hidden;
  root.hidden = false;
  root.style.cssText = `position:absolute;left:-10000px;top:0;width:${PRINTABLE_WIDTH_MM}mm;visibility:hidden`;
  const pxPerMm = root.getBoundingClientRect().width / PRINTABLE_WIDTH_MM;
  const available = PRINTABLE_HEIGHT_MM * pxPerMm - 2; // 2 px guard against sub-pixel rounding
  const height = root.scrollHeight;
  root.hidden = wasHidden;
  if (previousStyle === null) root.removeAttribute("style");
  else root.setAttribute("style", previousStyle);
  const scale = height > available ? Math.max(MIN_SCALE, available / height) : 1;
  if (scale < 1) root.style.zoom = String(scale);
  return scale;
}
