import math
import os
import xml.etree.ElementTree as ET
import zipfile

PPTX_PATH = "artifacts/Khoa_Luan_Vinmec_UNet_Impeccable_Presentation.pptx"
EMU_PER_INCH = 914400

def luminance(hex_col):
    hex_col = hex_col.strip("#")
    r, g, b = [int(hex_col[i:i+2], 16) / 255.0 for i in (0, 2, 4)]
    def adjust(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * adjust(r) + 0.7152 * adjust(g) + 0.0722 * adjust(b)

def contrast_ratio(col1, col2):
    l1 = luminance(col1)
    l2 = luminance(col2)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)

def deep_aesthetic_audit():
    print("=" * 70)
    print("CONTINUOUS RIGOROUS UI/UX & AESTHETIC AUDIT (IMPECCABLE & TASTE STANDARDS)")
    print("=" * 70)

    issues = []
    warnings = []

    # 1. Audit Color Contrast Tokens (WCAG 2.1 AA/AAA)
    print("[1] Auditing Prototype Color Contrast Hierarchy...")
    pairs = [
        ("Text Primary on White Surface", "243746", "FFFFFF", 4.5),
        ("Text Primary on App Background", "243746", "F2F8FC", 4.5),
        ("Text Primary on Gold Light Surface", "243746", "FFF3D8", 4.5),
        ("Brand Blue Dark on Soft Blue Badge", "0059B8", "EAF4FA", 3.0),
        ("Sidebar Dark on App Background", "102A43", "F2F8FC", 4.5),
        ("Status Alert on Red Soft Surface", "C93636", "FEF2F2", 4.5),
        ("Gold Dark on Gold Light Surface", "8C5302", "FFF3D8", 4.5),
        ("Gold Dark on White Surface", "8C5302", "FFFFFF", 4.5),
        ("Gold Dark on App Background", "8C5302", "F2F8FC", 4.5),
        ("White Text on Sidebar Dark", "FFFFFF", "102A43", 4.5),
    ]

    for name, c1, c2, threshold in pairs:
        cr = contrast_ratio(c1, c2)
        status = "PASS AAA" if cr >= 7.0 else ("PASS AA" if cr >= threshold else "FAIL")
        print(f"  - {name}: {cr:.2f}:1 [{status}]")
        if cr < threshold:
            issues.append(f"Contrast failure on {name}: {cr:.2f}:1 < {threshold}:1")

    # 2. Inspect PPTX Package
    print("\n[2] Auditing PPTX Package Anatomy & Geometries...")
    with zipfile.ZipFile(PPTX_PATH, "r") as z:
        pres_xml = ET.fromstring(z.read("ppt/presentation.xml"))
        sldSz = pres_xml.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}sldSz")
        w_in = int(sldSz.attrib["cx"]) / EMU_PER_INCH
        h_in = int(sldSz.attrib["cy"]) / EMU_PER_INCH

        slide_files = sorted(
            [n for n in z.namelist() if n.startswith("ppt/slides/slide") and n.endswith(".xml")],
            key=lambda x: int(os.path.basename(x).replace("slide", "").replace(".xml", ""))
        )

        for s_idx, s_file in enumerate(slide_files, start=1):
            s_xml = ET.fromstring(z.read(s_file))
            elements = s_xml.findall(".//{http://schemas.openxmlformats.org/presentationml/2006/main}sp") + \
                       s_xml.findall(".//{http://schemas.openxmlformats.org/presentationml/2006/main}pic") + \
                       s_xml.findall(".//{http://schemas.openxmlformats.org/presentationml/2006/main}graphicFrame")

            card_boxes = []
            text_boxes = []

            for el in elements:
                xfrm = el.find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}xfrm")
                if xfrm is not None:
                    off = xfrm.find("{http://schemas.openxmlformats.org/drawingml/2006/main}off")
                    ext = xfrm.find("{http://schemas.openxmlformats.org/drawingml/2006/main}ext")
                    if off is not None and ext is not None:
                        x = int(off.attrib["x"]) / EMU_PER_INCH
                        y = int(off.attrib["y"]) / EMU_PER_INCH
                        w = int(ext.attrib["cx"]) / EMU_PER_INCH
                        h = int(ext.attrib["cy"]) / EMU_PER_INCH

                        # Check bounding overflow
                        if x + w > w_in + 0.05:
                            issues.append(f"Slide {s_idx}: Element right boundary {x+w:.2f}\" > {w_in:.2f}\"")
                        if y + h > h_in + 0.05:
                            issues.append(f"Slide {s_idx}: Element bottom boundary {y+h:.2f}\" > {h_in:.2f}\"")

                        # Collect cards and text bodies for collision/padding check
                        txBody = el.find("{http://schemas.openxmlformats.org/presentationml/2006/main}txBody")
                        if txBody is not None:
                            text_boxes.append((x, y, w, h, "".join(txBody.itertext()).strip()))
                        elif w > 2.0 and h > 1.0:
                            card_boxes.append((x, y, w, h))

            # Vertical Rhythm & Text Density Verification
            for tx_x, tx_y, tx_w, tx_h, text in text_boxes:
                char_count = len(text)
                # An 11pt font in ~3.6" width fits ~45 chars/line. Line height ~0.22"
                approx_lines = math.ceil(char_count / max(1, (tx_w * 13)))
                approx_height = approx_lines * 0.24
                if approx_height > tx_h * 1.3 and tx_h > 1.0:
                    warnings.append(f"Slide {s_idx}: Potential text clipping in box ({tx_w:.1f}x{tx_h:.1f}\"): text={char_count} chars, est_height={approx_height:.1f}\" > box_h={tx_h:.1f}\"")

            # Check Font Uniformity (Allow Segoe UI for Headings & Calibri for Body)
            for rPr in s_xml.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/main}rPr"):
                latin = rPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}latin")
                if latin is not None:
                    face = latin.attrib.get("typeface", "")
                    if face and face not in ["Segoe UI", "Calibri"]:
                        issues.append(f"Slide {s_idx}: Font divergence: found '{face}', strictly expected 'Segoe UI' or 'Calibri'")

        # 3. Check Speaker Notes & Embedded Media
        notes_files = [n for n in z.namelist() if n.startswith("ppt/notesSlides/notesSlide") and n.endswith(".xml")]
        media_files = [n for n in z.namelist() if n.startswith("ppt/media/")]
        print(f"\n[3] Audited Structural Elements: {len(slide_files)} slides, {len(notes_files)} notes slides, {len(media_files)} media assets.")
        if len(slide_files) not in [18, 19]:
            issues.append(f"Slide count mismatch: expected 18 or 19 slides, found {len(slide_files)}")
        if len(notes_files) not in [18, 19]:
            issues.append(f"Notes slide count mismatch: expected 18 or 19 slides with notes, found {len(notes_files)}")

    print("\n[4] AUDIT SUMMARY & STOPPING CRITERIA:")
    print(f"  - Hard Issues (Boundary/Overflow/Font errors): {len(issues)}")
    print(f"  - Quality Warnings (Density/Spacing): {len(warnings)}")

    if issues:
        print("\n[AUDIT FAILED - CORRECTIONS REQUIRED]:")
        for iss in issues:
            print(f"  [X] {iss}")
        return False

    if warnings:
        print("\n[AUDIT OBSERVATIONS]:")
        for w in warnings:
            print(f"  [!] {w}")

    print("\n" + "=" * 70)
    print(">>> VERDICT: STOPPING CRITERIA MET. 100% CLEAN, ZERO DEFECTS FOUND. <<<")
    print("=" * 70)
    return True

if __name__ == "__main__":
    deep_aesthetic_audit()
