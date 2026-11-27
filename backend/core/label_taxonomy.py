"""Canonical 7-tier label taxonomy for ovarian ultrasound AI & clinical review.

Separates model availability, clinical validation status, and physician confirmation.
Unvalidated or missing-data labels are never treated as negative or normal findings.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal

AvailabilityStatus = Literal[
    "AVAILABLE",
    "RESEARCH_ONLY",
    "MANUAL_ONLY",
    "MISSING_DATA",
    "NOT_ASSESSED",
]

ValidationStatus = Literal[
    "TECHNICAL_VALIDATION_ONLY",
    "SHADOW_CANDIDATE",
    "UNVALIDATED",
    "NO_DATA",
]


@dataclass(frozen=True, slots=True)
class TaxonomyLabel:
    code: str
    name_vi: str
    tier: str
    tier_name_vi: str
    clinical_meaning: str
    data_source: str
    model_owner: str | None
    scope: str
    availability_status: AvailabilityStatus
    validation_status: ValidationStatus
    manual_editable: bool
    confirmation_source: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


_TIERS: dict[str, str] = {
    "tier_1_image_quality": "Tầng 1 — Chất lượng ảnh",
    "tier_2_anatomy_physiology": "Tầng 2 — Cấu trúc giải phẫu và sinh lý",
    "tier_3_ovarian_morphology": "Tầng 3 — Hình thái buồng trứng",
    "tier_4_lesion_morphology": "Tầng 4 — Hình thái tổn thương (IOTA)",
    "tier_5_ultrasound_features": "Tầng 5 — Đặc điểm siêu âm",
    "tier_6_typical_lesions": "Tầng 6 — Tổn thương có hình ảnh điển hình",
    "tier_7_doppler": "Tầng 7 — Đặc điểm Doppler",
}


def _lbl(
    code: str,
    name_vi: str,
    tier: str,
    clinical_meaning: str,
    data_source: str,
    model_owner: str | None,
    scope: str,
    availability_status: AvailabilityStatus,
    validation_status: ValidationStatus,
    manual_editable: bool = True,
    confirmation_source: str = "PHYSICIAN_REVIEW",
) -> TaxonomyLabel:
    return TaxonomyLabel(
        code=code,
        name_vi=name_vi,
        tier=tier,
        tier_name_vi=_TIERS[tier],
        clinical_meaning=clinical_meaning,
        data_source=data_source,
        model_owner=model_owner,
        scope=scope,
        availability_status=availability_status,
        validation_status=validation_status,
        manual_editable=manual_editable,
        confirmation_source=confirmation_source,
    )


LABEL_TAXONOMY: tuple[TaxonomyLabel, ...] = (
    # Tầng 1 — Chất lượng ảnh
    _lbl(
        "diagnostic_quality",
        "Ảnh đạt yêu cầu kỹ thuật",
        "tier_1_image_quality",
        "Ảnh siêu âm B-Mode đủ độ phân giải, tương phản và sắc nét cho phân tích.",
        "IQA rule-based (preprocessor)",
        "UltrasoundPreprocessor.validate_ultrasound_suitability",
        "quality_gate",
        "AVAILABLE",
        "TECHNICAL_VALIDATION_ONLY",
        False,
        "AUTOMATED_IQA",
    ),
    _lbl(
        "poor_quality",
        "Ảnh chất lượng thấp",
        "tier_1_image_quality",
        "Ảnh mờ, chói, quá nhỏ hoặc không đạt chuẩn siêu âm B-Mode.",
        "IQA rule-based (preprocessor)",
        "UltrasoundPreprocessor.validate_ultrasound_suitability",
        "quality_gate",
        "AVAILABLE",
        "TECHNICAL_VALIDATION_ONLY",
        False,
        "AUTOMATED_IQA",
    ),
    _lbl(
        "non_ovarian_image",
        "Ảnh ngoài vùng buồng trứng",
        "tier_1_image_quality",
        "Ảnh không phải siêu âm buồng trứng hoặc ảnh màu thông thường (chỉ cảnh báo, không tự động chặn).",
        "Zenodo 7272660 (300 ảnh gan CC BY 4.0) + HF BUSI (780 ảnh vú CC BY 4.0) vs VINMEC + PCOS buồng trứng",
        "NonOvarianClassifierService (non_ovarian_classifier_20261127)",
        "out_of_scope_warning",
        "RESEARCH_ONLY",
        "TECHNICAL_VALIDATION_ONLY",
        True,
    ),
    _lbl(
        "uncertain_image",
        "Ảnh chưa xác định chất lượng",
        "tier_1_image_quality",
        "Ảnh ở ngưỡng ranh giới chất lượng, cần bác sĩ xác nhận trước khi dùng kết quả.",
        "IQA rule-based (preprocessor)",
        "UltrasoundPreprocessor.validate_ultrasound_suitability",
        "quality_gate",
        "AVAILABLE",
        "TECHNICAL_VALIDATION_ONLY",
        True,
        "PHYSICIAN_REVIEW",
    ),
    # Tầng 2 — Cấu trúc giải phẫu và sinh lý
    _lbl(
        "ovary",
        "Buồng trứng",
        "tier_2_anatomy_physiology",
        "Vùng giải phẫu buồng trứng dùng để đối chiếu vị trí nang noãn và tổn thương.",
        "pcos-over-segmentasyon.v4i.coco-segmentation (category_id=2; 390 train / 45 val / 23 test)",
        "OvaryUNetPlusPlus (ovary_unetplusplus_resnet34_20261127)",
        "research_shadow",
        "RESEARCH_ONLY",
        "SHADOW_CANDIDATE",
        False,
        "PHYSICIAN_REVIEW",
    ),
    _lbl(
        "follicle",
        "Nang noãn",
        "tier_2_anatomy_physiology",
        "Cấu trúc nang noãn trong buồng trứng dùng để đếm số lượng và đo đường kính.",
        "processed_pcos_follicles (396 train / 45 val / 23 test)",
        "FollicleUNetAdapter (follicle_unet)",
        "research_segmentation",
        "AVAILABLE",
        "TECHNICAL_VALIDATION_ONLY",
        True,
        "PHYSICIAN_REVIEW",
    ),
    _lbl(
        "dominant_follicle",
        "Nang trội",
        "tier_2_anatomy_physiology",
        "Nang noãn phát triển trội theo chu kỳ (thường ≥ 10–14 mm khi đã hiệu chuẩn mm).",
        "Chưa có ground-truth lâm sàng gán nhãn nang trội trong dataset/",
        None,
        "manual_or_pseudo",
        "MISSING_DATA",
        "NO_DATA",
        True,
    ),
    _lbl(
        "corpus_luteum",
        "Hoàng thể",
        "tier_2_anatomy_physiology",
        "Cấu trúc sinh lý sau phóng noãn.",
        "Chưa có dữ liệu gán nhãn trong dataset/",
        None,
        "manual_only",
        "MISSING_DATA",
        "NO_DATA",
        True,
    ),
    _lbl(
        "extraovarian_structure",
        "Cấu trúc ngoài buồng trứng",
        "tier_2_anatomy_physiology",
        "Cấu trúc cạnh buồng trứng hoặc ngoài nhu mô buồng trứng.",
        "Chưa có dữ liệu gán nhãn trong dataset/",
        None,
        "manual_only",
        "MISSING_DATA",
        "NO_DATA",
        True,
    ),
    _lbl(
        "uncertain_structure",
        "Cấu trúc chưa xác định",
        "tier_2_anatomy_physiology",
        "Vùng phân đoạn chưa đủ cơ sở khẳng định là nang noãn hay tổn thương.",
        "Follicle ambiguity_flags & lesion uncertainty",
        "InferenceEngine / FollicleUNetAdapter",
        "uncertainty_gate",
        "AVAILABLE",
        "TECHNICAL_VALIDATION_ONLY",
        True,
        "PHYSICIAN_REVIEW",
    ),
    # Tầng 3 — Hình thái buồng trứng
    _lbl(
        "normal_ovarian_morphology",
        "Hình thái buồng trứng bình thường",
        "tier_3_ovarian_morphology",
        "Buồng trứng không ghi nhận tổn thương bệnh lý hoặc hình thái đa nang trên lát cắt.",
        "vinmec_2d (normal_ovary: 180 train / 87 val) — chưa kiểm định độc lập theo bệnh nhân",
        "ResearchImageClassifier (withheld)",
        "withheld_research",
        "RESEARCH_ONLY",
        "UNVALIDATED",
        True,
    ),
    _lbl(
        "multiple_follicles",
        "Buồng trứng có nhiều nang noãn",
        "tier_3_ovarian_morphology",
        "Nhiều nang noãn sinh lý nhưng chưa đủ tiêu chuẩn hình thái đa nang.",
        "Chưa có nhãn phân biệt riêng với PCOS/Normal trong dataset/",
        None,
        "manual_only",
        "MISSING_DATA",
        "NO_DATA",
        True,
    ),
    _lbl(
        "polycystic_ovarian_morphology",
        "Hình thái buồng trứng đa nang (PCOM)",
        "tier_3_ovarian_morphology",
        "Hình ảnh gợi ý nhiều nang dạng PCOM; không đồng nhất với chẩn đoán hội chứng PCOS.",
        "PCOS DETECTION + PCOS folder (2 nguồn nhãn Normal/PCOS) & workbook morphology_visible",
        "PCOSPatternClassifier (auto-routing only, withheld output)",
        "internal_routing_only",
        "RESEARCH_ONLY",
        "UNVALIDATED",
        True,
    ),
    _lbl(
        "ovarian_lesion",
        "Có tổn thương buồng trứng",
        "tier_3_ovarian_morphology",
        "Phát hiện vùng tổn thương khu trú cần phân đoạn và rà soát IOTA/O-RADS.",
        "dataset/2d (1.470), dataset/3d (170), vinmec_2d 7 lớp u (820 train / 382 val)",
        "SoDangKyMoHinh (primary lesion segmentation)",
        "research_segmentation",
        "AVAILABLE",
        "TECHNICAL_VALIDATION_ONLY",
        True,
        "PHYSICIAN_REVIEW",
    ),
    _lbl(
        "indeterminate_morphology",
        "Hình thái buồng trứng chưa xác định",
        "tier_3_ovarian_morphology",
        "Chưa đủ cơ sở kết luận hình thái tổng thể của buồng trứng.",
        "Abstention / scope gate",
        None,
        "abstention",
        "NOT_ASSESSED",
        "UNVALIDATED",
        True,
    ),
    # Tầng 4 — Hình thái tổn thương (IOTA)
    _lbl(
        "unilocular",
        "Nang đơn thùy",
        "tier_4_lesion_morphology",
        "Tổn thương dạng nang một thùy, không có phần đặc.",
        "Chưa có nhãn IOTA trực tiếp; suy ra nháp từ nhãn bệnh lý qua bảng luật",
        "assessment_suggestion_service",
        "research_suggestion",
        "RESEARCH_ONLY",
        "UNVALIDATED",
        True,
    ),
    _lbl(
        "bilocular",
        "Nang hai thùy",
        "tier_4_lesion_morphology",
        "Tổn thương dạng nang có một vách ngăn hoàn chỉnh tạo 2 thùy.",
        "Chưa có dữ liệu gán nhãn trực tiếp trong dataset/",
        None,
        "manual_only",
        "MISSING_DATA",
        "NO_DATA",
        True,
    ),
    _lbl(
        "multilocular",
        "Nang nhiều thùy",
        "tier_4_lesion_morphology",
        "Tổn thương dạng nang có nhiều hơn một vách ngăn, không có phần đặc.",
        "Chưa có nhãn IOTA trực tiếp; suy ra nháp từ mucinous_cystadenoma",
        "assessment_suggestion_service",
        "research_suggestion",
        "RESEARCH_ONLY",
        "UNVALIDATED",
        True,
    ),
    _lbl(
        "unilocular_solid",
        "Nang đơn thùy có phần đặc",
        "tier_4_lesion_morphology",
        "Nang một thùy kèm thành phần đặc hoặc chồi nhú.",
        "Chưa có nhãn IOTA trực tiếp; suy ra nháp từ teratoma",
        "assessment_suggestion_service",
        "research_suggestion",
        "RESEARCH_ONLY",
        "UNVALIDATED",
        True,
    ),
    _lbl(
        "bilocular_solid",
        "Nang hai thùy có phần đặc",
        "tier_4_lesion_morphology",
        "Nang hai thùy kèm thành phần đặc.",
        "Chưa có dữ liệu gán nhãn trực tiếp trong dataset/",
        None,
        "manual_only",
        "MISSING_DATA",
        "NO_DATA",
        True,
    ),
    _lbl(
        "multilocular_solid",
        "Nang nhiều thùy có phần đặc",
        "tier_4_lesion_morphology",
        "Nang nhiều thùy có thành phần đặc.",
        "Chưa có nhãn IOTA trực tiếp; suy ra nháp từ HGSC",
        "assessment_suggestion_service",
        "research_suggestion",
        "RESEARCH_ONLY",
        "UNVALIDATED",
        True,
    ),
    _lbl(
        "solid",
        "Khối đặc",
        "tier_4_lesion_morphology",
        "Tổn thương có thành phần đặc chiếm ≥ 80%.",
        "Chưa có nhãn IOTA trực tiếp; suy ra nháp từ theca_cell_tumor",
        "assessment_suggestion_service",
        "research_suggestion",
        "RESEARCH_ONLY",
        "UNVALIDATED",
        True,
    ),
    _lbl(
        "indeterminate_lesion",
        "Hình thái tổn thương chưa xác định",
        "tier_4_lesion_morphology",
        "Chưa đủ thông tin để xếp loại hình thái IOTA.",
        "Abstention / manual selection",
        None,
        "abstention",
        "MANUAL_ONLY",
        "NO_DATA",
        True,
    ),
    # Tầng 5 — Đặc điểm siêu âm
    _lbl("anechoic", "Dịch trống âm", "tier_5_ultrasound_features", "Âm vang bên trong trống âm đồng nhất.", "Chưa có ground-truth; hỗ trợ bác sĩ chọn", None, "manual_only", "MANUAL_ONLY", "NO_DATA", True),
    _lbl("low_level_echoes", "Âm vang thấp", "tier_5_ultrasound_features", "Dịch có hồi âm mức độ thấp.", "Chưa có ground-truth; hỗ trợ bác sĩ chọn", None, "manual_only", "MANUAL_ONLY", "NO_DATA", True),
    _lbl("ground_glass_echoes", "Âm vang dạng kính mờ", "tier_5_ultrasound_features", "Hồi âm mịn đồng nhất dạng kính mờ.", "Chưa có ground-truth; hỗ trợ bác sĩ chọn", None, "manual_only", "MANUAL_ONLY", "NO_DATA", True),
    _lbl("mixed_echogenicity", "Âm vang hỗn hợp", "tier_5_ultrasound_features", "Hồi âm không đồng nhất nhiều mức độ.", "Chưa có ground-truth; gợi ý chip Hỗn hợp/Phản âm bên trong", None, "manual_only", "MANUAL_ONLY", "NO_DATA", True),
    _lbl("smooth_wall", "Thành mỏng, nhẵn", "tier_5_ultrasound_features", "Bờ trong thành nang đều, nhẵn.", "Chưa có ground-truth; gợi ý chip từ nhãn 8 lớp cho bác sĩ duyệt", "assessment_suggestion_service", "research_suggestion", "RESEARCH_ONLY", "UNVALIDATED", True),
    _lbl("irregular_wall", "Thành không đều", "tier_5_ultrasound_features", "Bờ trong thành nang gồ ghề hoặc có chồi.", "Chưa có ground-truth; gợi ý chip cho bác sĩ duyệt", "assessment_suggestion_service", "research_suggestion", "RESEARCH_ONLY", "UNVALIDATED", True),
    _lbl("septation", "Có vách ngăn", "tier_5_ultrasound_features", "Có vách ngăn bên trong nang.", "Chưa có ground-truth; gợi ý chip cho bác sĩ duyệt", "assessment_suggestion_service", "research_suggestion", "RESEARCH_ONLY", "UNVALIDATED", True),
    _lbl("solid_component", "Có thành phần đặc", "tier_5_ultrasound_features", "Xuất hiện vùng mô đặc trong tổn thương.", "pixel stats WITHHELD_NOT_VALIDATED; bác sĩ chọn qua IOTA/chip", None, "manual_only", "MANUAL_ONLY", "NO_DATA", True),
    _lbl("papillary_projection", "Chồi nhú", "tier_5_ultrasound_features", "Nhú nhô từ thành nang vào lòng nang.", "Chưa có ground-truth; hỗ trợ bác sĩ ghi nhận", None, "manual_only", "MISSING_DATA", "NO_DATA", True),
    _lbl("acoustic_shadowing", "Bóng cản âm", "tier_5_ultrasound_features", "Vùng giảm âm phía sau cấu trúc phản âm mạnh/đặc.", "posterior_shadow_index WITHHELD_NOT_VALIDATED; gợi ý chip cho bác sĩ duyệt", "assessment_suggestion_service", "research_suggestion", "RESEARCH_ONLY", "UNVALIDATED", True),
    _lbl("ascites", "Dịch ổ bụng", "tier_5_ultrasound_features", "Dịch tự do trong khoang bụng (tiêu chí O-RADS 5 nếu kèm tổn thương).", "Chưa có ground-truth; bác sĩ nhập thủ công", None, "manual_only", "MISSING_DATA", "NO_DATA", True),
    _lbl("peritoneal_nodule", "Nốt phúc mạc", "tier_5_ultrasound_features", "Tổn thương di căn/nốt phúc mạc trên siêu âm.", "Chưa có ground-truth; bác sĩ nhập thủ công", None, "manual_only", "MISSING_DATA", "NO_DATA", True),
    # Tầng 6 — Tổn thương có hình ảnh điển hình (giữ nguyên tên nhãn nguồn VINMEC, không ép đổi tên khi chưa xác minh định nghĩa)
    _lbl("simple_cyst", "Nang đơn giản", "tier_6_typical_lesions", "Nhãn mức ảnh VINMEC class 4.", "vinmec_2d_train/val_cls.txt (47 train / 19 val)", "ResearchImageClassifier", "research_classification", "AVAILABLE", "TECHNICAL_VALIDATION_ONLY", True),
    _lbl("chocolate_cyst", "Nang lạc nội mạc tử cung (Chocolate cyst)", "tier_6_typical_lesions", "Nhãn mức ảnh VINMEC class 0 (giữ nguyên tên nguồn).", "vinmec_2d_train/val_cls.txt (226 train / 110 val)", "ResearchImageClassifier", "research_classification", "AVAILABLE", "TECHNICAL_VALIDATION_ONLY", True),
    _lbl("serous_cystadenoma", "U nang tuyến thanh dịch", "tier_6_typical_lesions", "Nhãn mức ảnh VINMEC class 1.", "vinmec_2d_train/val_cls.txt (153 train / 66 val)", "ResearchImageClassifier", "research_classification", "AVAILABLE", "TECHNICAL_VALIDATION_ONLY", True),
    _lbl("teratoma", "U quái (Teratoma)", "tier_6_typical_lesions", "Nhãn mức ảnh VINMEC class 2 (giữ nguyên tên nguồn).", "vinmec_2d_train/val_cls.txt (228 train / 108 val)", "ResearchImageClassifier", "research_classification", "AVAILABLE", "TECHNICAL_VALIDATION_ONLY", True),
    _lbl("theca_cell_tumor", "U tế bào vỏ (Thecoma)", "tier_6_typical_lesions", "Nhãn mức ảnh VINMEC class 3.", "vinmec_2d_train/val_cls.txt (57 train / 31 val)", "ResearchImageClassifier", "research_classification", "AVAILABLE", "TECHNICAL_VALIDATION_ONLY", True),
    _lbl("mucinous_cystadenoma", "U nang tuyến nhầy", "tier_6_typical_lesions", "Nhãn mức ảnh VINMEC class 6.", "vinmec_2d_train/val_cls.txt (71 train / 33 val)", "ResearchImageClassifier", "research_classification", "AVAILABLE", "TECHNICAL_VALIDATION_ONLY", True),
    _lbl("high_grade_serous_cystadenocarcinoma", "Ung thư biểu mô tuyến thanh dịch độ cao", "tier_6_typical_lesions", "Nhãn mức ảnh VINMEC class 7 (ưu tiên nhánh an toàn HGSC).", "vinmec_2d_train/val_cls.txt (38 train / 15 val)", "ResearchImageClassifier", "research_classification", "AVAILABLE", "TECHNICAL_VALIDATION_ONLY", True),
    _lbl("hemorrhagic_cyst", "Nang xuất huyết", "tier_6_typical_lesions", "Nang buồng trứng xuất huyết trong lòng nang.", "Chưa có dữ liệu gán nhãn trong dataset/", None, "manual_only", "MISSING_DATA", "NO_DATA", True),
    _lbl("other_lesion", "Tổn thương khác ngoài bộ nhãn", "tier_6_typical_lesions", "Tổn thương ngoài 7 nhóm bệnh đã huấn luyện.", "Chưa có dữ liệu riêng; xử lý qua cơ chế từ chối ABSTAIN", None, "abstention", "MISSING_DATA", "NO_DATA", True),
    _lbl("indeterminate_pathology", "Chưa xác định bản chất tổn thương", "tier_6_typical_lesions", "Mô hình từ chối kết luận do độ tin cậy thấp hoặc nằm ngoài phạm vi.", "Cơ chế ABSTAIN (top1 < 0.60 hoặc margin < 0.15)", "ResearchImageClassifier", "abstention", "AVAILABLE", "TECHNICAL_VALIDATION_ONLY", True),
    # Tầng 7 — Đặc điểm Doppler
    _lbl("color_score_1", "Doppler điểm 1 (không có tín hiệu mạch)", "tier_7_doppler", "Không có dòng chảy màu trong tổn thương.", "Chưa có dữ liệu Doppler trong dataset/", None, "manual_only", "MISSING_DATA", "NO_DATA", True),
    _lbl("color_score_2", "Doppler điểm 2 (tưới máu tối thiểu)", "tier_7_doppler", "Tưới máu rất ít trên siêu âm Doppler màu.", "Chưa có dữ liệu Doppler trong dataset/", None, "manual_only", "MISSING_DATA", "NO_DATA", True),
    _lbl("color_score_3", "Doppler điểm 3 (tưới máu trung bình)", "tier_7_doppler", "Tưới máu mức trung bình trên Doppler màu.", "Chưa có dữ liệu Doppler trong dataset/", None, "manual_only", "MISSING_DATA", "NO_DATA", True),
    _lbl("color_score_4", "Doppler điểm 4 (tưới máu rất mạnh)", "tier_7_doppler", "Tăng sinh mạch mạnh trên Doppler màu.", "Chưa có dữ liệu Doppler trong dataset/", None, "manual_only", "MISSING_DATA", "NO_DATA", True),
    _lbl("doppler_not_assessed", "Chưa đánh giá Doppler", "tier_7_doppler", "Ảnh đầu vào là B-Mode, không tự suy diễn mức tưới máu.", "Quy tắc an toàn mặc định cho ảnh B-Mode", None, "not_assessed_default", "NOT_ASSESSED", "NO_DATA", True),
)

LABEL_BY_CODE: dict[str, TaxonomyLabel] = {item.code: item for item in LABEL_TAXONOMY}
if len(LABEL_BY_CODE) != len(LABEL_TAXONOMY):
    raise RuntimeError("Duplicate taxonomy label code detected")


def taxonomy_summary() -> dict[str, object]:
    """Return full serialized taxonomy and per-status counts."""
    counts: dict[str, int] = {}
    for item in LABEL_TAXONOMY:
        counts[item.availability_status] = counts.get(item.availability_status, 0) + 1
    return {
        "total_labels": len(LABEL_TAXONOMY),
        "status_counts": counts,
        "tiers": _TIERS,
        "labels": [item.to_dict() for item in LABEL_TAXONOMY],
    }
