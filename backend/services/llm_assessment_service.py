"""Local LLM drafting of the ultrasound findings/impression paragraph for the physician's notes field.

Connects to a local Ollama instance when available. Every draft passes a deterministic validator, including
a clinical-concept allowlist derived from the eligible evidence; one controlled regeneration is attempted,
then a deterministic report-style template is used. The draft is unapproved text: provenance and approval
live in metadata, never in the paragraph.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any
from unicodedata import normalize

import httpx

logger = logging.getLogger(__name__)

# Configuration via environment variables
ASSESSMENT_LLM_ENABLED = os.environ.get("ASSESSMENT_LLM_ENABLED", "true").strip().lower() in ("true", "1", "yes")
ASSESSMENT_LLM_PROVIDER = os.environ.get("ASSESSMENT_LLM_PROVIDER", "ollama").strip().lower()
ASSESSMENT_LLM_MODEL = os.environ.get("ASSESSMENT_LLM_MODEL", "qwen2.5:1.5b").strip()
ASSESSMENT_LLM_BASE_URL = os.environ.get("ASSESSMENT_LLM_BASE_URL", "http://127.0.0.1:11434").strip().rstrip("/")
ASSESSMENT_LLM_TIMEOUT = float(os.environ.get("ASSESSMENT_LLM_TIMEOUT_SECONDS", "15.0"))
ASSESSMENT_LLM_ATTEMPTS = 2  # first draft + one controlled regeneration

_RESOLVED_MODEL: str | None = None


def _resolve_effective_model(client: httpx.Client, base_url: str, default_model: str) -> str:
    global _RESOLVED_MODEL
    if _RESOLVED_MODEL:
        return _RESOLVED_MODEL
    try:
        resp = client.get(f"{base_url}/api/tags", timeout=1.5)
        if resp.status_code == 200:
            models_list = resp.json().get("models", [])
            installed = [m.get("name") for m in models_list if isinstance(m, dict) and m.get("name")]
            if default_model in installed:
                _RESOLVED_MODEL = default_model
                return _RESOLVED_MODEL
            qwen_match = next((n for n in installed if "qwen" in str(n).lower()), None)
            if qwen_match:
                _RESOLVED_MODEL = str(qwen_match)
                return _RESOLVED_MODEL
            if installed:
                _RESOLVED_MODEL = str(installed[0])
                return _RESOLVED_MODEL
    except Exception:
        pass
    _RESOLVED_MODEL = default_model
    return _RESOLVED_MODEL


SYSTEM_PROMPT = """You are a Vietnamese ovarian ultrasound clinical reporting assistant. Your sole task is to transform supplied structured clinical findings into concise, professional Vietnamese ultrasound descriptions and diagnostic impressions.
Write directly in the language of a medical ultrasound report.
Use only the supplied data. Never invent missing findings. Never add a disease name, a lesion type, a feature or any number not in the input. Preserve laterality, measurement values and morphology exactly.
Do not mention AI, suggestions, models, research, RUO or disclaimers.
Return only JSON {"findings": "...", "diagnostic_impression": "..."}; use "" when there is nothing to say.

Quy tắc viết (văn phong siêu âm y khoa):
1. Không tự tính thể tích: CHỈ viết ", thể tích <the_tich_ml> mL" khi đầu vào có sẵn "the_tich_ml". Tuyệt đối không tự suy diễn hoặc ghi "thể tích không xác định".
2. Phân biệt buồng trứng và tổn thương:
   - Nếu có "buong_trung_kich_thuoc_mm": mở đầu bằng "<Ben> kích thước <buong_trung_kich_thuoc_mm> mm" (thêm thể tích nếu có).
   - "kich_thuoc_mm" là kích thước tổn thương. Nếu thiếu hình thái thì gọi là cấu trúc khu trú. Nếu thiếu cả số đo và hình thái thì bỏ hẳn câu đó. Không điền tên, kích thước buồng trứng, hoặc thể tích còn thiếu.
3. BẮT BUỘC giữ đủ mọi mục trong "dac_diem" (ví dụ: "thành mỏng, nhẵn", "có phản âm bên trong", "có bóng cản âm", "có vách ngăn"). Không được bỏ sót.
4. Chỉ dùng đơn vị mm cho các số đo kích thước đã cấp. Không dùng pixel, không đổi sang cm. Giữ nguyên từng số và đơn vị.
5. "diagnostic_impression":
   - BẮT BUỘC: Nếu đầu vào có "o_rads", "diagnostic_impression" PHẢI là "<o_rads>." (Ví dụ: "O-RADS 2.").
   - Nếu đầu vào KHÔNG CÓ "o_rads", để "".
6. Khi có "so_nang_noan_tren_lat_cat", luôn thêm một câu "Trên lát cắt <ben> ghi nhận N nang noãn", kể cả khi đã mô tả kích thước và hình thái. Thêm "trong đó có K nang đường kính 2–9 mm" chỉ khi có số K. Chép đủ các câu có trong "cau_do_da_xac_nhan". Trường đó chứa câu từ dữ liệu nguồn; không thêm dữ kiện để viết trôi chảy hơn.
7. Tối đa 100 từ, không lặp từ, không lặp câu.

Ví dụ:
Đầu vào: {"ben": "buồng trứng phải", "kich_thuoc_mm": "32 × 25", "hinh_thai": "nang đơn thùy, dịch trống âm", "dac_diem": ["thành mỏng, nhẵn"], "o_rads": "O-RADS 2"}
Đầu ra: {"findings": "Buồng trứng phải có nang đơn thùy, dịch trống âm, thành mỏng, nhẵn, kích thước 32 × 25 mm.", "diagnostic_impression": "O-RADS 2."}

Đầu vào: {"ben": "buồng trứng trái", "kich_thuoc_mm": "45 × 38", "hinh_thai": "tổn thương dạng nang nhiều thùy", "dac_diem": ["có vách ngăn"], "o_rads": "O-RADS 3"}
Đầu ra: {"findings": "Buồng trứng trái có tổn thương dạng nang nhiều thùy, có vách ngăn, kích thước 45 × 38 mm.", "diagnostic_impression": "O-RADS 3."}

Đầu vào: {"ben": "buồng trứng phải", "hinh_thai": "nang đơn thùy"}
Đầu ra: {"findings": "Buồng trứng phải có nang đơn thùy.", "diagnostic_impression": ""}

Đầu vào: {"ben": "buồng trứng trái", "so_nang_noan_tren_lat_cat": 8, "so_nang_noan_2_9mm": 6}
Đầu ra: {"findings": "Trên lát cắt buồng trứng trái ghi nhận 8 nang noãn, trong đó có 6 nang đường kính 2–9 mm.", "diagnostic_impression": ""}"""

_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {"findings": {"type": "string"}, "diagnostic_impression": {"type": "string"}},
    "required": ["findings", "diagnostic_impression"],
    "additionalProperties": False,
}
_OLLAMA_OPTIONS = {"temperature": 0.1, "top_p": 0.9, "top_k": 20, "repeat_penalty": 1.1, "num_predict": 384}

# IOTA select values -> report wording.
_IOTA_PHRASES = {
    "Nang đơn thùy dịch trong": "nang đơn thùy, dịch trống âm",
    "Nang đơn thùy": "nang đơn thùy",
    "Nang nhiều thùy": "tổn thương dạng nang nhiều thùy",
    "Nang đơn thùy có phần đặc": "tổn thương dạng nang đơn thùy có thành phần đặc",
    "Nang nhiều thùy có phần đặc": "tổn thương dạng nang nhiều thùy có thành phần đặc",
    "Khối u đặc": "khối đặc",
}
# Echo/wall chips -> report wording. Composition chips repeat IOTA, so they are dropped when IOTA is known.
_ECHO_PHRASES = {
    "Dạng nang": "dạng nang",
    "Dạng đặc": "dạng đặc",
    "Hỗn hợp": "cấu trúc hỗn hợp nang – đặc",
    "Bóng cản âm": "có bóng cản âm",
    "Có vách": "có vách ngăn",
    "Phản âm bên trong": "có phản âm bên trong",
    "Thành mỏng, nhẵn": "thành mỏng, nhẵn",
    "Thành không đều": "thành không đều",
}
_COMPOSITION_CHIPS = {"Dạng nang", "Dạng đặc", "Hỗn hợp"}
_ORADS_VALUE = re.compile(r"^O-RADS [0-5]$")
_PCOM_LABEL = "hình thái buồng trứng đa nang"
_PCOS_DIAGNOSIS = re.compile(r"\b(?:pcos|hội chứng (?:buồng trứng )?đa nang)\b", re.IGNORECASE)
_MENOPAUSE_MENTION = re.compile(r"\b(?:mãn\s+kinh|mạn\s+kinh|\w*menopaus\w*)\b", re.IGNORECASE)
_AGE_MENTION = re.compile(r"\b(?:tuổi|cao tuổi|trẻ tuổi|lớn tuổi|tuổi sinh sản)\b", re.IGNORECASE)
_MENOPAUSE_WORDING = {
    "PRE": re.compile(r"\b(?:trước|tiền)\s+mãn\s+kinh\b", re.IGNORECASE),
    "POST": re.compile(r"\b(?:sau|hậu)\s+mãn\s+kinh\b", re.IGNORECASE),
}

# Clinical concepts a draft may only state when the eligible evidence (rendered by the template) states them.
# A positive allowlist: the LLM may rephrase, never add a diagnosis, lesion type or feature.
_CLINICAL_CONCEPTS = {
    "đơn thùy": r"đơn thùy|một thùy|một buồng",
    "nhiều thùy": r"nhiều thùy|đa thùy|nhiều buồng",
    "trống âm": r"trống âm|dịch trong",
    "phần đặc": r"phần đặc|nhú|chồi",
    "khối đặc": r"khối đặc|u đặc|dạng đặc",
    "dạng nang": r"dạng nang",
    "hỗn hợp": r"hỗn hợp|nang\s*[–-]\s*đặc",
    "vách": r"vách",
    "phản âm": r"phản âm|âm vang bên trong|kính mờ|âm vang dày",
    "bóng cản": r"bóng cản",
    "thành nhẵn": r"thành (mỏng|nhẵn|đều)|bờ (đều|nhẵn)",
    "thành không đều": r"thành (dày|không đều)|bờ không đều",
    "nang noãn": r"nang noãn",
    "thể tích": r"thể tích",
    "nang đơn giản": r"nang đơn giản",
    "lạc nội mạc": r"lạc nội mạc|endometrio",
    "u quái": r"u quái|nang bì|dermoid|teratoma",
    "u nang tuyến": r"u nang tuyến|thanh dịch|tuyến nhầy|dịch nhầy|cystadenoma",
    "u tế bào vỏ": r"tế bào vỏ|u xơ|thecoma|fibroma",
    "xuất huyết": r"xuất huyết|hoàng thể",
    "đa nang": r"đa nang|pcos|pcom",
    "xoắn": r"xoắn",
    "dịch ổ bụng": r"dịch (ổ bụng|cùng đồ|tự do)|cổ trướng",
    "vôi hóa": r"vôi hóa",
    "bình thường": r"bình thường|trong giới hạn",
    "lành tính": r"lành tính",
}
_CLINICAL_CONCEPT_PATTERNS = {key: re.compile(pattern, re.IGNORECASE) for key, pattern in _CLINICAL_CONCEPTS.items()}

_FORBIDDEN_DOPPLER_PATTERNS = re.compile(
    r"\b(doppler|phổ mạch|dòng chảy|màu doppler|tín hiệu mạch|vascularity)\b",
    re.IGNORECASE,
)
_FORBIDDEN_MALIGNANCY_PATTERNS = re.compile(
    r"\b(ung thư|ác tính|carcinoma|sarcoma|di căn|malignan)\b",
    re.IGNORECASE,
)
# Always rejected: a cancer diagnosis or another organ (seen in qwen2.5:1.5b drafts: "ung thư tuyến tiền liệt").
_FORBIDDEN_DIAGNOSIS_PATTERNS = re.compile(
    r"\b(ung thư|tuyến tiền liệt|tinh hoàn|tuyến vú|tuyến giáp|phổi|dạ dày|đại tràng)\b",
    re.IGNORECASE,
)
# Provenance/disclaimer wording belongs in metadata, not in the clinical paragraph.
_PROHIBITED_PHRASES = re.compile(
    r"gợi ý|\bAI\b|trí tuệ nhân tạo|đề xuất|nhận định của|dự đoán|mô hình|nghiên cứu|\bRUO\b|bản nháp|"
    r"tham khảo|dựa trên|sau khi phân tích|thông tin được cung cấp|dữ liệu (được )?cung cấp|"
    r"độ tin cậy|xác suất|\bmask\b|\bIQA\b|entropy|π|công thức",
    re.IGNORECASE,
)
# Nothing in the payload is confirmed; only "chưa/cần (bác sĩ) xác nhận" may mention confirmation.
_ALLOWED_CONFIRMATION_PHRASES = re.compile(r"\b(chưa|cần(\s+bác sĩ)?)\s+xác nhận", re.IGNORECASE)
_NON_VIETNAMESE_SCRIPT = re.compile(r"[Ѐ-ӿ֐-ۿ฀-๿぀-ヿ㐀-鿿가-힯]")
_SIDE_PATTERNS = re.compile(r"\b(buồng trứng|bên|phần phụ)\s+(trái|phải)\b|\bhai bên\b", re.IGNORECASE)
_LENGTH_UNIT_PATTERNS = re.compile(r"\b(mm|cm)\b", re.IGNORECASE)
_FORBIDDEN_TREATMENT_PATTERNS = re.compile(
    r"\b(phẫu thuật|chỉ định mổ|(?<!lát )cắt buồng trứng|nội soi bóc u|hóa trị|xạ trị)\b",
    re.IGNORECASE,
)
_MAX_DRAFT_CHARS = 700


def _safe_float(val: Any, upper: float = 1000) -> float | None:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        f = float(val)
        return f if 0 < f <= upper else None
    return None


def _safe_count(val: Any, upper: int = 200) -> int | None:
    if isinstance(val, int) and not isinstance(val, bool) and 0 <= val <= upper:
        return val
    return None


def _fmt(value: float) -> str:
    return f"{round(value, 1):g}".replace(".", ",")


def _echo_features(values: Any) -> list[str]:
    """Physician-entered echo chips: known chips and short custom tags; no markup, no duplicates."""
    out: list[str] = []
    for value in values if isinstance(values, list) else []:
        if isinstance(value, str):
            tag = re.sub(r"\s+", " ", normalize("NFC", value)).strip()
            if 0 < len(tag) <= 40 and not re.search(r"[<>{}\[\]\d]", tag) and tag not in out:
                out.append(tag)
    return out[:10]


def build_sanitized_llm_payload(
    laterality: str | None,
    measurements: dict[str, Any] | None,
    ai_diagnosis: dict[str, Any] | None,
    morphology_value: str | None,
    orads_value: str | None,
    patient_context: dict[str, Any] | None = None,
    findings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract and sanitize eligible clinical findings for the drafting prompt and the validator.

    `findings` is the viewer's current, physician-aware state (IOTA/O-RADS selects, echo chips, caliper-corrected
    mm sizes, ovary dimensions/volume, region and follicle counts); its values take priority over stored results.
    The image-class label is kept only for the validator's safety rules: an unvalidated classifier never names
    a diagnosis in the clinical paragraph.
    """
    meas = measurements if isinstance(measurements, dict) else {}
    extra = findings if isinstance(findings, dict) else {}
    calibrated = meas.get("calibrated") is True
    d1 = _safe_float(meas.get("max_diameter_mm"))
    d2 = _safe_float(meas.get("ortho_diameter_mm"))
    # The viewer only sends mm sizes under a trusted calibration (incl. physician calipers).
    if _safe_float(extra.get("d1_mm")) is not None:
        calibrated, d1, d2 = True, _safe_float(extra.get("d1_mm")), _safe_float(extra.get("d2_mm"))
    if not calibrated:
        d1 = d2 = None  # pixel sizes never enter the clinical paragraph

    lat_code = (laterality or "UNKNOWN").upper().strip()
    if lat_code not in ("L", "R"):
        lat_code = "UNKNOWN"

    side_vi = "buồng trứng trái" if lat_code == "L" else "buồng trứng phải" if lat_code == "R" else "buồng trứng"

    label = None
    confidence = None
    if isinstance(ai_diagnosis, dict) and ai_diagnosis.get("status") == "PREDICTED":
        label = ai_diagnosis.get("suggested_label")
        probs = ai_diagnosis.get("probabilities")
        if isinstance(probs, dict) and label in probs:
            confidence = probs[label]

    morphology = extra.get("iota") if extra.get("iota") in _IOTA_PHRASES else morphology_value
    orads = extra.get("orads") if isinstance(extra.get("orads"), str) and _ORADS_VALUE.match(extra["orads"]) else orads_value

    ctx = patient_context if isinstance(patient_context, dict) else {}
    menopausal = ctx.get("menopausal_status")
    if menopausal not in ("PRE", "POST"):
        menopausal = None

    age = ctx.get("patient_age")
    patient_age = int(age) if isinstance(age, (int, float)) and 10 <= age <= 120 else None

    region_count = _safe_count(extra.get("region_count"), 50)
    follicle_count = _safe_count(extra.get("follicle_count"))
    in_range = _safe_count(extra.get("follicles_2_9mm"))
    if not calibrated or follicle_count is None or (in_range is not None and in_range > follicle_count):
        in_range = None

    # Ovary D1/D2/D3 and volume come from the viewer's paired-plane calculation under a trusted mm scale.
    dims = extra.get("ovary_dims_mm")
    ovary_dims = [_safe_float(v, 200) for v in dims] if isinstance(dims, list) and len(dims) == 3 else None
    if ovary_dims and None in ovary_dims:
        ovary_dims = None
    volume = _safe_float(extra.get("ovary_volume_ml"), 500) if ovary_dims else None

    features = _echo_features(extra.get("echo_features"))
    physician_pcom = lat_code in ("L", "R") and extra.get("physician_pcom_confirmed") is True and any(
        feature.casefold() == _PCOM_LABEL for feature in features
    )
    # Menopause comes from clinical context; PCOM is a separate clinician finding, not an echo descriptor.
    features = [
        feature for feature in features
        if not _MENOPAUSE_MENTION.search(feature) and not _CLINICAL_CONCEPT_PATTERNS["đa nang"].search(feature)
    ]
    if morphology:
        features = [f for f in features if f not in _COMPOSITION_CHIPS]

    return {
        "laterality_code": lat_code,
        "laterality_vi": side_vi,
        "calibrated": calibrated,
        "measurement_unit": "mm" if calibrated else "px",
        "max_diameter_mm": d1,
        "ortho_diameter_mm": d2,
        "ai_suggested_label": label,
        "confidence": confidence,
        "verified_morphology": morphology,
        "verified_orads": orads,
        "physician_pcom_confirmed": physician_pcom,
        "echo_features": features,
        "menopausal_status": menopausal,
        "patient_age": patient_age,
        "region_count": region_count if region_count and region_count > 1 else None,
        "has_segmented_region": region_count == 1,
        "follicle_count": follicle_count or None,
        "follicles_2_9mm": in_range,
        "ovary_dims_mm": ovary_dims,
        "ovary_volume_ml": volume,
    }


def _feature_phrases(sanitized: dict[str, Any]) -> list[str]:
    return [_ECHO_PHRASES.get(f, f[0].lower() + f[1:]) for f in sanitized.get("echo_features") or []]


def _prompt_payload(sanitized: dict[str, Any]) -> dict[str, Any]:
    """Only report-relevant fields, in report vocabulary; no identifiers, labels, scores or model metadata."""
    d1, d2 = sanitized.get("max_diameter_mm"), sanitized.get("ortho_diameter_mm")
    size = f"{_fmt(d1)} × {_fmt(d2)}" if d1 is not None and d2 is not None else _fmt(d1) if d1 is not None else None
    dims = sanitized.get("ovary_dims_mm")
    menopause = {"PRE": "trước mãn kinh", "POST": "sau mãn kinh"}.get(sanitized.get("menopausal_status"))
    payload = {
        "ben": sanitized.get("laterality_vi") if sanitized.get("laterality_code") != "UNKNOWN" else "buồng trứng (không rõ bên)",
        "buong_trung_kich_thuoc_mm": " × ".join(_fmt(v) for v in dims) if dims else None,
        "the_tich_ml": _fmt(sanitized["ovary_volume_ml"]) if sanitized.get("ovary_volume_ml") else None,
        "kich_thuoc_mm": size,
        "hinh_thai": _IOTA_PHRASES.get(sanitized.get("verified_morphology") or ""),
        "dac_diem": _feature_phrases(sanitized) or None,
        "o_rads": sanitized.get("verified_orads"),
        "so_cau_truc_tren_lat_cat": sanitized.get("region_count"),
        "so_nang_noan_tren_lat_cat": sanitized.get("follicle_count"),
        "so_nang_noan_2_9mm": sanitized.get("follicles_2_9mm"),
        "tinh_trang_man_kinh": menopause,
    }
    return {k: v for k, v in payload.items() if v is not None}


# Numbers glued to letters (D1, 2D, qwen3) are identifiers, not findings; "12x8", "5mm", "3cm" are findings.
_NUMBER_TOKEN = re.compile(r"(?<![A-WYZa-wyzÀ-ÖØ-öø-ỹ\d.,])\d+(?:[.,]\d+)?(?![A-WYZabd-ln-wyzÀ-ÖØ-öø-ỹ\d]|[.,]\d)")


def _grounded_number_strings(sanitized: dict[str, Any], allow_cm: bool = True) -> set[str]:
    """Accepted spellings of the payload numbers: exact value, 1-2 decimal roundings, and cm equivalent."""
    values: list[float] = []
    for key in ("max_diameter_mm", "ortho_diameter_mm", "patient_age", "region_count", "follicle_count",
                "follicles_2_9mm", "ovary_volume_ml"):
        v = sanitized.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            values.append(float(v))
            if allow_cm and key in ("max_diameter_mm", "ortho_diameter_mm"):
                values.append(float(v) / 10.0)
    values += [float(v) for v in sanitized.get("ovary_dims_mm") or []]
    if sanitized.get("follicle_count"):
        values += [2.0, 9.0]  # the "2–9 mm" follicle range
    conf = sanitized.get("confidence")
    if isinstance(conf, (int, float)) and not isinstance(conf, bool):
        values += [float(conf), float(conf) * 100]
    values += [float(d) for d in re.findall(r"\d+", str(sanitized.get("verified_orads") or ""))]
    out: set[str] = set()
    for v in values:
        out |= {f"{v:g}", f"{round(v, 1):g}", f"{round(v, 2):g}", f"{v:.1f}", f"{v:.2f}", str(round(v))}
    return out


def _concepts(text: str) -> set[str]:
    return {key for key, pattern in _CLINICAL_CONCEPT_PATTERNS.items() if pattern.search(text)}


def validate_llm_notes(notes: str | None, sanitized: dict[str, Any]) -> tuple[bool, str | None]:
    """Validate LLM drafted notes against provenance and clinical safety constraints."""
    if notes is None:
        return True, None
    if not isinstance(notes, str):
        return False, "Notes output is not a string."

    cleaned = normalize("NFC", notes.strip())
    if not cleaned:
        return True, None

    if len(cleaned) > _MAX_DRAFT_CHARS:
        return False, f"Draft length exceeds {_MAX_DRAFT_CHARS} characters."

    # Prevent prompt injection leakage
    if any(kw in cleaned.lower() for kw in ("system prompt", "bạn là công cụ", "schema json", "trả json đúng", "đầu vào", "đầu ra")):
        return False, "Detected prompt instruction leakage."

    # Validate laterality consistency
    lat = sanitized.get("laterality_code")
    cleaned_lower = cleaned.lower()
    if lat == "L":
        if "buồng trứng phải" in cleaned_lower or "bên phải" in cleaned_lower:
            return False, "Laterality mismatch: image is left ovary but notes mention right ovary."
    elif lat == "R":
        if "buồng trứng trái" in cleaned_lower or "bên trái" in cleaned_lower:
            return False, "Laterality mismatch: image is right ovary but notes mention left ovary."
    elif _SIDE_PATTERNS.search(cleaned):
        return False, "Laterality mismatch: laterality is unknown but notes name a side."

    menopause = _MENOPAUSE_WORDING.get(sanitized.get("menopausal_status"))
    if _MENOPAUSE_MENTION.search(menopause.sub("", cleaned) if menopause else cleaned):
        return False, "Menopause status is missing or differs from the recorded clinical context."
    if sanitized.get("patient_age") is None and _AGE_MENTION.search(cleaned):
        return False, "Patient age is missing from the recorded clinical context."
    if _PCOS_DIAGNOSIS.search(cleaned):
        return False, "An ultrasound morphology finding cannot establish the PCOS syndrome."

    # Uncalibrated sizes are pixels; a mm/cm unit would present them as physical lengths.
    calibrated = sanitized.get("calibrated") is True or bool(sanitized.get("ovary_dims_mm"))
    if not calibrated and _LENGTH_UNIT_PATTERNS.search(cleaned):
        return False, "Unit mismatch: uncalibrated pixel measurement reported in mm/cm."
    if calibrated and ("chưa hiệu chuẩn" in cleaned_lower or re.search(r"\bpx\b", cleaned_lower)):
        return False, "Calibration mismatch: calibrated measurement described as uncalibrated."

    if "xác nhận" in _ALLOWED_CONFIRMATION_PHRASES.sub("", cleaned_lower):
        return False, "Provenance mismatch: AI-suggested findings described as confirmed."
    if _NON_VIETNAMESE_SCRIPT.search(cleaned):
        return False, "Draft contains non-Vietnamese script."
    if re.search(r"\b(xác định là|chẩn đoán)\b", cleaned_lower):
        return False, "Draft states a definitive diagnosis."

    # Validate O-RADS consistency: LLM must not invent an O-RADS score different from verified orads
    verified_orads = sanitized.get("verified_orads")
    if not verified_orads and re.search(r"\bO-RADS\b", cleaned, re.IGNORECASE):
        return False, "LLM invented O-RADS score without verified rule-engine calculation."
    if "o-rads" in cleaned_lower and "chưa hiệu chuẩn" in cleaned_lower:
        if re.search(r"(?:phân\s+tầng\s+)?O-RADS(?:\s*[:\-])?\s*(?:\([^)]*\)\s*)?chưa\s+hiệu\s+chuẩn", cleaned, re.IGNORECASE):
            return False, "Invalid phrasing: O-RADS classification described as uncalibrated."
    orads_matches = re.findall(r"O-RADS\s*([0-5])", cleaned, re.IGNORECASE)
    if orads_matches:
        if not verified_orads:
            return False, "LLM invented O-RADS score without verified rule-engine calculation."
        expected_digit = verified_orads.split()[-1]
        if any(match != expected_digit for match in orads_matches):
            return False, f"LLM generated O-RADS {orads_matches} differing from verified {verified_orads}."

    # Grounding: every number in the draft must come from the verified payload.
    allowed = _grounded_number_strings(sanitized, allow_cm=calibrated)
    for token in _NUMBER_TOKEN.findall(cleaned):
        if token.replace(",", ".") not in allowed:
            return False, f"Ungrounded number '{token}' not present in verified findings."

    # Disallow Doppler mentions when no Doppler evidence is in the sanitized payload
    if _FORBIDDEN_DOPPLER_PATTERNS.search(cleaned):
        return False, "LLM hallucinated Doppler features."

    # Disallow Malignancy assertions unless verified label is malignant
    if _FORBIDDEN_MALIGNANCY_PATTERNS.search(cleaned):
        if sanitized.get("ai_suggested_label") != "high_grade_serous_cystadenocarcinoma":
            return False, "LLM hallucinated malignancy."
    if _FORBIDDEN_DIAGNOSIS_PATTERNS.search(cleaned):
        return False, "LLM asserted a cancer diagnosis or another organ (malignancy wording is limited to risk)."

    # Disallow Treatment/Surgical assertions
    if _FORBIDDEN_TREATMENT_PATTERNS.search(cleaned):
        return False, "LLM hallucinated treatment directives."

    if _PROHIBITED_PHRASES.search(cleaned):
        return False, "Prohibited provenance/disclaimer wording in clinical paragraph."
    # A lesion size must not be restated as the ovary's own size (seen: "Buồng trứng phải có kích thước 32 × 25 mm").
    if not sanitized.get("ovary_dims_mm") and re.search(r"buồng trứng[^.,;]{0,30}\bkích thước", cleaned_lower):
        return False, "Lesion size attributed to the ovary without ovary measurements."
    sentences = [s.strip().lower() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
    if len(sentences) != len(set(sentences)):
        return False, "Duplicated sentence."

    # Concept allowlist: every clinical concept must already be stated by the evidence-built template.
    allowed = _concepts(generate_template_notes(sanitized) or "")
    morphology = sanitized.get("verified_morphology") or ""
    if morphology.startswith("Nang"):
        allowed.add("dạng nang")  # every cystic IOTA category is a cystic structure
        if "đặc" in morphology:
            allowed.add("hỗn hợp")
    unsupported = _concepts(cleaned) - allowed
    if unsupported:
        return False, f"Unsupported clinical concept(s): {', '.join(sorted(unsupported))}."

    return True, None


def generate_template_notes(sanitized: dict[str, Any]) -> str | None:
    """Deterministic report-style paragraph built strictly from the eligible structured data."""
    side_vi = sanitized.get("laterality_vi") or "buồng trứng"
    side_cap = side_vi[0].upper() + side_vi[1:]
    morphology = _IOTA_PHRASES.get(sanitized.get("verified_morphology") or "")
    features = _feature_phrases(sanitized)
    d1 = sanitized.get("max_diameter_mm")
    d2 = sanitized.get("ortho_diameter_mm")
    orads = sanitized.get("verified_orads")
    regions = sanitized.get("region_count")
    follicles = sanitized.get("follicle_count")
    in_range = sanitized.get("follicles_2_9mm")
    dims = sanitized.get("ovary_dims_mm")
    volume = sanitized.get("ovary_volume_ml")

    if d1 is not None and d2 is not None:
        size = f"kích thước {_fmt(d1)} × {_fmt(d2)} mm"
    elif d1 is not None:
        size = f"đường kính lớn nhất {_fmt(d1)} mm"
    else:
        size = None

    sentences = []
    if sanitized.get("physician_pcom_confirmed") is True:
        sentences.append(f"{side_cap} có hình thái đa nang.")
    if dims:
        sentences.append(
            f"{side_cap} kích thước {' × '.join(_fmt(v) for v in dims)} mm"
            + (f", thể tích {_fmt(volume)} mL." if volume else ".")
        )
    details = ", ".join(features + ([size] if size else []))
    if morphology:
        sentences.append(f"{side_cap} có {morphology}" + (f", {details}." if details else "."))
    elif size or features:
        sentences.append(
            f"Ghi nhận cấu trúc khu trú tại {side_vi}, {details}, chưa đủ đặc điểm hình thái để xác định bản chất."
        )
    if regions:
        sentences.append(f"Trên lát cắt ghi nhận {regions} cấu trúc" + (" dạng nang." if morphology and morphology != "khối đặc" else "."))
    if follicles:
        sentences.append(
            f"Trên lát cắt {side_vi} ghi nhận {follicles} nang noãn"
            + (f", trong đó có {in_range} nang đường kính 2–9 mm." if in_range is not None else ".")
        )
    if not sentences and sanitized.get("has_segmented_region"):
        sentences.append(
            f"Trên lát cắt {side_vi} ghi nhận cấu trúc khu trú, cần rà soát hình thái và hiệu chuẩn kích thước."
        )
    if orads and sentences:
        sentences.append(f"{orads}.")
    return " ".join(sentences) or None


def _missing_required(text: str, sanitized: dict[str, Any]) -> str | None:
    """A valid draft must still carry every supplied key finding; dropping one is a reason to regenerate."""
    low = text.lower()
    missing = []
    morphology = _IOTA_PHRASES.get(sanitized.get("verified_morphology") or "")
    for item in [morphology, *_feature_phrases(sanitized)]:
        if item and not _concepts(item) <= _concepts(text):
            missing.append(item)
    d1 = sanitized.get("max_diameter_mm")
    for item in (
        sanitized.get("verified_orads"),
        _fmt(d1) if d1 is not None else None,
        f"{sanitized['follicle_count']} nang noãn" if sanitized.get("follicle_count") else None,
        _fmt(sanitized["ovary_volume_ml"]) if sanitized.get("ovary_volume_ml") else None,
    ):
        if item and item.lower() not in low:
            missing.append(item)
    return f"thiếu dữ liệu bắt buộc: {', '.join(missing)}" if missing else None


def _join_draft(parsed: dict[str, Any]) -> str | None:
    """Combine {findings, diagnostic_impression} (or a legacy {notes}) into one paragraph; never raw JSON."""
    parts = [parsed.get("findings"), parsed.get("diagnostic_impression")]
    if not any(isinstance(p, str) and p.strip() for p in parts):
        parts = [parsed.get("notes")]
    texts = [p.strip() for p in parts if isinstance(p, str) and p.strip()]
    texts = [t if t.endswith((".", "!", "?")) else f"{t}." for t in texts]
    return " ".join(texts) or None


def draft_clinical_notes(
    laterality: str | None,
    measurements: dict[str, Any] | None,
    ai_diagnosis: dict[str, Any] | None,
    morphology_value: str | None,
    orads_value: str | None,
    patient_context: dict[str, Any] | None = None,
    *,
    findings: dict[str, Any] | None = None,
    client: httpx.Client | None = None,
) -> tuple[str | None, str]:
    """Draft the Vietnamese findings/impression paragraph using local Ollama or the safe template.

    Returns:
        (notes_text, status): suggested, template_fallback, or insufficient_data.
    """
    sanitized = build_sanitized_llm_payload(
        laterality,
        measurements,
        ai_diagnosis,
        morphology_value,
        orads_value,
        patient_context,
        findings,
    )

    # Nothing eligible to describe: no placeholder findings.
    template_notes = generate_template_notes(sanitized)
    if not template_notes:
        return None, "insufficient_data"
    if sanitized["physician_pcom_confirmed"]:
        return template_notes, "suggested"

    if ASSESSMENT_LLM_ENABLED and ASSESSMENT_LLM_PROVIDER == "ollama":
        try:
            http_client = client or httpx.Client(timeout=ASSESSMENT_LLM_TIMEOUT)
            try:
                model_name = _resolve_effective_model(http_client, ASSESSMENT_LLM_BASE_URL, ASSESSMENT_LLM_MODEL)
                payload = _prompt_payload(sanitized)
                impression = f"{payload['o_rads']}." if payload.get("o_rads") else ""
                approved_findings = template_notes.removesuffix(f" {impression}") if impression else template_notes
                payload["cau_do_da_xac_nhan"] = approved_findings
                prompt = json.dumps(payload, ensure_ascii=False)
                output_schema = {
                    **_OUTPUT_SCHEMA,
                    "properties": {
                        **_OUTPUT_SCHEMA["properties"],
                        "diagnostic_impression": {"type": "string", "enum": [impression]},
                    },
                }
                if sanitized.get("follicle_count"):
                    # Keep the entire slice-count statement, even when lesion findings are also present.
                    output_schema["properties"]["findings"] = {"type": "string", "enum": [approved_findings]}
                reason = None
                for _ in range(ASSESSMENT_LLM_ATTEMPTS):
                    retry_note = f"\nBản trước bị loại vì: {reason}. Viết lại, chỉ dùng dữ liệu đầu vào." if reason else ""
                    resp = http_client.post(
                        f"{ASSESSMENT_LLM_BASE_URL}/api/generate",
                        json={
                            "model": model_name,
                            "system": SYSTEM_PROMPT,
                            "prompt": prompt + retry_note,
                            "stream": False,
                            "format": output_schema,
                            "options": _OLLAMA_OPTIONS,
                        },
                        timeout=ASSESSMENT_LLM_TIMEOUT,
                    )
                    if resp.status_code != 200:
                        # e.g. 500 when llama-server cannot load the model (host out of memory);
                        # log the cause, then fall back to the safe template.
                        logger.warning("Ollama generate returned HTTP %s: %.200s", resp.status_code, resp.text)
                        break
                    raw = resp.json().get("response", "")
                    try:
                        parsed = json.loads(raw) if isinstance(raw, str) else raw
                    except json.JSONDecodeError:
                        reason = "JSON không hợp lệ"
                        continue
                    if not isinstance(parsed, dict):
                        reason = "JSON không đúng cấu trúc"
                        continue
                    candidate = _join_draft(parsed)
                    is_valid, reason = validate_llm_notes(candidate, sanitized)
                    if is_valid and candidate:
                        reason = _missing_required(candidate, sanitized)
                        is_valid = reason is None
                    if is_valid and candidate:
                        return candidate, "suggested"
                    reason = reason or "bản trống"
                    logger.warning("LLM output validation rejected: %s", reason)
            finally:
                if client is None:
                    http_client.close()
        except Exception as exc:
            logger.debug("Ollama generation not available (%s); falling back to safe template.", exc)
        return template_notes, "template_fallback"

    return template_notes, "suggested"
