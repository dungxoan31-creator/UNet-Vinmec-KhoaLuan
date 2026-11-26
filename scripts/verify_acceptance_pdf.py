"""Verify both synthetic Playwright PDFs with an independent reader."""

from hashlib import sha256
from sys import argv
from pathlib import Path
import json
import re
import unicodedata
try:
    from pypdf import PdfReader
except ImportError:
    print("BLOCKED: independent PDF verification requires pypdf")
    raise SystemExit(2)

root = Path(argv[1])
common = ("Nguyễn Thị Quy Trình", "Mã ca khám", "PID-", "Ngày siêu âm", "Ngày sinh",
  "Buồng trứng trái", "Buồng trứng phải", "O-RADS 2", "Nang đơn thùy, thành mỏng, dịch trong.",
  "BÁC SĨ PHỤ TRÁCH", "Ký, ghi rõ họ tên", "Synthetic Test Doctor",
  "CHỈ DÙNG CHO NGHIÊN CỨU", "KHÔNG PHÁT HÀNH LÂM SÀNG")
documents = {
    "research-report.pdf": common + ("Đường viền phân đoạn đã xác nhận", "CHƯA DUYỆT CHUYÊN MÔN"),
    "server-research-report.pdf": common + ("Bác sĩ ký", "Kết luận rà soát tổng hợp."),
}
for name, fields in documents.items():
    path = root / name
    reader = PdfReader(path, strict=True)
    assert len(reader.pages) == 1
    page = reader.pages[0]
    text = unicodedata.normalize("NFC", page.extract_text())
    found = sum(field.casefold() in text.casefold() for field in fields)
    code = re.search(r"(?i)Mã ca khám\s*:?\s*0\s*0\s*0\s*0\s*0\s*1\b", text)
    found += int(bool(code))
    size = [float(page.mediabox.width),float(page.mediabox.height)]
    assert abs(size[0] - 595.28) < 1 and abs(size[1] - 841.89) < 1
    assert len(page.images) >= 2
    print(json.dumps({"name":name,"pages":1,"pt":size,"bytes":path.stat().st_size,"images":len(page.images),
        "sha256":sha256(path.read_bytes()).hexdigest(),"checked":len(fields)+1,"matched":found}))
    assert found == len(fields)+1, [f for f in fields if f.casefold() not in text.casefold()]

