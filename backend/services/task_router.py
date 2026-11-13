"""
Task Router and Extensible Multi-Task Capability Registry:
- Formalizes the extensible modular architecture for ovarian ultrasound AI analysis.
- Categorizes tasks into ACTIVE (production/verified pipeline), RESEARCH (experimental with abstain policy),
  and ROADMAP (future extensions requiring multimodal / clinical validation).
- Preserves Zero-Hallucination and RUO (Research Use Only) clinical boundaries.
- References international medical guidelines (Teede et al. 2023 PCOS, ACR O-RADS v2022, ACOG 2019 Torsion)
  and technical evidence (FastAPI modular routing, pytest).
"""

from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any


class TaskStatus(StrEnum):
    ACTIVE = "ACTIVE"
    RESEARCH = "RESEARCH"
    ROADMAP = "ROADMAP"


class TaskType(StrEnum):
    LESION_SEGMENTATION = "LESION_SEGMENTATION"
    CALIPER_CDSS = "CALIPER_CDSS"
    LESION_MORPHOLOGY_8CLASS = "LESION_MORPHOLOGY_8CLASS"
    PCOS_PCOM_ANALYSIS = "PCOS_PCOM_ANALYSIS"
    FOLLICLE_DETECTION_COUNTING = "FOLLICLE_DETECTION_COUNTING"
    OVARIAN_TORSION_ALERT = "OVARIAN_TORSION_ALERT"


@dataclass(frozen=True)
class TaskCapability:
    task_id: str
    name: str
    name_vi: str
    status: TaskStatus
    description: str
    model_architecture: str | None
    model_checkpoint: str | None
    dataset_reference: str | None
    clinical_evidence: str
    limitations_disclaimer: str
    is_production_ready: bool
    research_use_only: bool
    requires_multimodal_data: bool
    supported_modalities: list[str]


SYSTEM_CAPABILITIES: list[TaskCapability] = [
    TaskCapability(
        task_id=TaskType.LESION_SEGMENTATION.value,
        name="Ovarian Lesion / Cyst / Tumor Segmentation",
        name_vi="Phân đoạn tổn thương U / Nang buồng trứng",
        status=TaskStatus.RESEARCH,
        description=(
            "Tự động phân đoạn ranh giới tổn thương u/nang buồng trứng cấp độ pixel từ ảnh siêu âm "
            "2D B-mode/Color Doppler bằng mô hình U-Net++ kết hợp khối chú ý scSE và Letterbox 512x512."
        ),
        model_architecture="U-Net++ ResNet34 scSE (candidate; blocked from serving)",
        model_checkpoint="checkpoints/unetplusplus_resnet34_scse_overfit/unetplusplus_resnet34_scse_best.pth",
        dataset_reference="MMOTU 2D (1,469 mẫu ảnh có mặt nạ pixel-level chuẩn)",
        clinical_evidence="Zhao et al., 2022/2023 (arXiv:2207.06799); MMOTU official benchmark",
        limitations_disclaimer=(
            "Chỉ số thực nghiệm thẩm định ở mức ảnh: Dice 0.8185, IoU 0.7338, Recall 0.8533. "
            "Tính độc lập theo bệnh nhân chưa được kiểm chứng. Bản mẫu RUO nghiên cứu, không đưa ra "
            "kết luận bệnh học xác định độc lập."
        ),
        is_production_ready=False,
        research_use_only=True,
        requires_multimodal_data=False,
        supported_modalities=["2D Ultrasound B-mode", "Color Doppler", "DICOM 2D (.dcm)"],
    ),
    TaskCapability(
        task_id=TaskType.CALIPER_CDSS.value,
        name="Automated Caliper & Deterministic CDSS (O-RADS / IOTA)",
        name_vi="Đo Caliper tự động & Động cơ CDSS (O-RADS / IOTA)",
        status=TaskStatus.RESEARCH,
        description=(
            "Tự động trích xuất trục đường kính chính d1, trực giao d2, chu vi, diện tích và quy đổi mm "
            "từ trường DICOM PixelSpacing; hỗ trợ đối chiếu phân tầng nguy cơ O-RADS v2022 và IOTA ADNEX / Simple Rules."
        ),
        model_architecture="Deterministic Morphology Caliper Engine + Deterministic Rule Table",
        model_checkpoint=None,
        dataset_reference="ACR O-RADS US v2022 Standard Lexicon & IOTA Consensus",
        clinical_evidence="American College of Radiology (2022); IOTA Group (Timmerman et al., 2016)",
        limitations_disclaimer=(
            "Kích thước từ mặt nạ 2D là số đo proxy trên một bình diện quét, không ngoại suy thể tích 3D toàn khối u. "
            "Động cơ CDSS đối chiếu một tập quy tắc nghiên cứu hỗ trợ bác sĩ rà soát, không thay thế quyết định chuyên môn."
        ),
        is_production_ready=False,
        research_use_only=True,
        requires_multimodal_data=False,
        supported_modalities=["DICOM 2D (.dcm)", "Calibrated 2D Raster (JPG, PNG)"],
    ),
    TaskCapability(
        task_id=TaskType.LESION_MORPHOLOGY_8CLASS.value,
        name="Ovarian Lesion Morphology 8-Class Classifier (Research)",
        name_vi="Phân loại 8 nhóm hình thái tổn thương buồng trứng (Nghiên cứu)",
        status=TaskStatus.RESEARCH,
        description=(
            "Phân loại hình thái tổn thương thành 8 nhóm bệnh lý nghiên cứu trên bộ dữ liệu MMOTU với chính sách "
            "từ chối suy luận (Abstain Policy) khi độ tin cậy thấp (top confidence < 0.60 hoặc khoảng cách top1-top2 < 0.15)."
        ),
        model_architecture="ResNet34 Finetuned (Input 256x256 CLAHE LAB)",
        model_checkpoint="checkpoints/mmotu_8class_accuracy_search_2026-10-27/trial_02_balanced_256_finetune_lr5e5/mmotu_resnet34_8class_best.pth",
        dataset_reference="MMOTU 8-class (chocolate_cyst, serous_cystadenoma, teratoma, normal_ovary, mucinous_cystadenoma, simple_cyst, dysgerminoma, thecoma)",
        clinical_evidence="Zhao et al., 2022/2023 (arXiv:2207.06799)",
        limitations_disclaimer=(
            "Mô hình nghiên cứu học sâu thực nghiệm. Không đồng nhất phân loại hình thái MMOTU với phân tầng nguy cơ "
            "ác tính O-RADS. Không sử dụng làm kết luận giải phẫu bệnh độc lập."
        ),
        is_production_ready=False,
        research_use_only=True,
        requires_multimodal_data=False,
        supported_modalities=["2D Ultrasound B-mode", "Color Doppler"],
    ),
    TaskCapability(
        task_id=TaskType.PCOS_PCOM_ANALYSIS.value,
        name="PCOS / PCOM Multimodal Clinical Analysis",
        name_vi="Phân tích đa phương thức Buồng trứng đa nang (PCOS / PCOM)",
        status=TaskStatus.ROADMAP,
        description=(
            "Quy hoạch mở rộng hỗ trợ nhận diện đặc điểm hình thái buồng trứng đa nang (PCOM) và tích hợp các dữ liệu "
            "lâm sàng/nội tiết phục vụ hỗ trợ đánh giá hội chứng buồng trứng đa nang (PCOS) theo hướng dẫn quốc tế 2023."
        ),
        model_architecture=None,
        model_checkpoint=None,
        dataset_reference="Roadmap Extension (Requires Multimodal Clinical Registry)",
        clinical_evidence=(
            "Teede, H.J. et al. (2023). Recommendations from the 2023 International Evidence-based Guideline "
            "for the Assessment and Management of Polycystic Ovary Syndrome. JCEM, 108(10), pp. 2447-2469."
        ),
        limitations_disclaimer=(
            "PCOS là một hội chứng nội tiết chuyển hóa phức tạp đòi hỏi kết hợp tiêu chuẩn lâm sàng (kinh nguyệt), "
            "sinh hóa (androgen huyết thanh) và siêu âm. Tiêu chuẩn siêu âm PCOM yêu cầu số lượng nang FNPO >= 20 "
            "ở ít nhất một bên buồng trứng hoặc thể tích buồng trứng >= 10 ml. Tuyệt đối không kết luận PCOS chỉ từ ảnh siêu âm."
        ),
        is_production_ready=False,
        research_use_only=True,
        requires_multimodal_data=True,
        supported_modalities=["Transvaginal 2D Ultrasound", "Clinical Lab Values (Serum Androgens, LH/FSH)"],
    ),
    TaskCapability(
        task_id=TaskType.FOLLICLE_DETECTION_COUNTING.value,
        name="Automated Ovarian Follicle Detection & Counting",
        name_vi="Tự động phát hiện và đếm nang noãn buồng trứng",
        status=TaskStatus.ROADMAP,
        description=(
            "Thuật toán phát hiện, phân đoạn và đếm nang noãn tự động trên ảnh siêu âm 2D (FNPS proxy) qua "
            "Watershed Segmentation, trích xuất tâm nang, đường kính mm/px và đếm nang trong dải tiêu chuẩn PCOS 2-9 mm."
        ),
        model_architecture="U-Net++ Lesion Mask + Distance Transform & Watershed 2D Instance Separation",
        model_checkpoint="checkpoints/unetplusplus_resnet34_2026-10-06/unetplusplus_resnet34_best.pth",
        dataset_reference="MMOTU 2D + Morphological Contour Calibration",
        clinical_evidence="2023 International Evidence-based Guideline for PCOS (FNPO/FNPS Criteria); ISUOG Follicle Monitoring Consensus",
        limitations_disclaimer=(
            "Hiện tại số vùng tách từ thuật toán Watershed 2D chỉ là số đo diện tích phẳng trên một lát cắt đơn lẻ (FNPS proxy), "
            "chưa được kiểm chứng tương đương số nang trên toàn bộ thể tích buồng trứng (FNPO). Bác sĩ có thể bật/tắt và xác nhận lại."
        ),
        is_production_ready=False,
        research_use_only=True,
        requires_multimodal_data=False,
        supported_modalities=["High-resolution Transvaginal Ultrasound (2D/3D)", "Cine Loop"],
    ),
    TaskCapability(
        task_id=TaskType.OVARIAN_TORSION_ALERT.value,
        name="Emergency Ovarian / Adnexal Torsion Clinical Decision Support",
        name_vi="Hỗ trợ nhận diện dấu hiệu cấp cứu Xoắn buồng trứng / Phần phụ",
        status=TaskStatus.ROADMAP,
        description=(
            "Quy hoạch nghiên cứu cảnh báo các dấu hiệu hình ảnh nghi ngờ xoắn buồng trứng (phù nề mô đệm, dấu hiệu xoáy nước "
            "Whirlpool sign, suy giảm dòng chảy Doppler) kết hợp triệu chứng đau bụng cấp tính."
        ),
        model_architecture=None,
        model_checkpoint=None,
        dataset_reference="Roadmap Extension (Requires Emergency Multi-Center Surgical Registry)",
        clinical_evidence=(
            "American College of Obstetricians and Gynecologists (2019). Adnexal Torsion in Adolescents. "
            "Committee Opinion No. 783; BMJ (2023). Recognition and Initial Management of Ovarian Torsion. 381:bmj-2022-074514."
        ),
        limitations_disclaimer=(
            "Xoắn phần phụ là ca cấp cứu ngoại khoa phụ khoa. ACOG và BMJ nhấn mạnh: Doppler bình thường không loại trừ được xoắn. "
            "Chẩn đoán quyết định dựa trên triệu chứng lâm sàng và phẫu thuật nội soi thăm dò khẩn cấp. Tuyệt đối không trì hoãn "
            "hoặc loại trừ chẩn đoán chỉ bằng thuật toán AI."
        ),
        is_production_ready=False,
        research_use_only=True,
        requires_multimodal_data=True,
        supported_modalities=["Color / Spectral Doppler Ultrasound", "Emergency Clinical Examination"],
    ),
]


class TaskRouterService:
    """Service providing queryable capabilities and multi-task routing metadata."""

    def __init__(self, capabilities: list[TaskCapability] | None = None) -> None:
        self._capabilities = capabilities or SYSTEM_CAPABILITIES

    def list_capabilities(self) -> list[dict[str, Any]]:
        return [asdict(cap) for cap in self._capabilities]

    def get_capability_by_id(self, task_id: str) -> dict[str, Any] | None:
        for cap in self._capabilities:
            if cap.task_id == task_id:
                return asdict(cap)
        return None

    def get_system_capabilities(self) -> dict[str, Any]:
        capabilities_list = self.list_capabilities()
        summary = {
            "total_tasks": len(capabilities_list),
            "active_tasks": sum(1 for c in capabilities_list if c["status"] == TaskStatus.ACTIVE.value),
            "research_tasks": sum(1 for c in capabilities_list if c["status"] == TaskStatus.RESEARCH.value),
            "roadmap_tasks": sum(1 for c in capabilities_list if c["status"] == TaskStatus.ROADMAP.value),
        }
        return {
            "status": "success",
            "system_name": "Ovarian Ultrasound RUO Research Workstation",
            "architecture_pattern": "Extensible Multi-Task Pipeline with Task Router",
            "research_use_only": True,
            "regulatory_status": "RESEARCH_PROTOTYPE_ONLY",
            "summary": summary,
            "capabilities": capabilities_list,
            "scientific_references": [
                {
                    "title": "Recommendations from the 2023 International Evidence-based Guideline for PCOS",
                    "authors": "Teede, H.J. et al.",
                    "year": 2023,
                    "journal": "The Journal of Clinical Endocrinology & Metabolism",
                    "volume": "108(10)",
                    "pages": "2447-2469",
                    "doi": "10.1210/clinem/dgad463",
                    "applies_to": ["PCOS_PCOM_ANALYSIS", "FOLLICLE_DETECTION_COUNTING"],
                },
                {
                    "title": "MMOTU: A Multi-Modality Ovarian Tumor Ultrasound Image Dataset for Unsupervised Cross-Domain Semantic Segmentation",
                    "authors": "Zhao, Q. et al.",
                    "year": 2023,
                    "source": "arXiv:2207.06799 / Zenodo",
                    "applies_to": ["LESION_SEGMENTATION", "LESION_MORPHOLOGY_8CLASS"],
                },
                {
                    "title": "O-RADS US v2022: Assessment Categories and Clinical Lexicon",
                    "authors": "American College of Radiology (ACR)",
                    "year": 2022,
                    "publisher": "American College of Radiology",
                    "applies_to": ["CALIPER_CDSS"],
                },
                {
                    "title": "Adnexal Torsion in Adolescents",
                    "authors": "American College of Obstetricians and Gynecologists (ACOG)",
                    "year": 2019,
                    "source": "Committee Opinion No. 783",
                    "applies_to": ["OVARIAN_TORSION_ALERT"],
                },
                {
                    "title": "Recognition and Initial Management of Ovarian Torsion",
                    "authors": "BMJ Clinical Review",
                    "year": 2023,
                    "source": "BMJ 2023;381:bmj-2022-074514",
                    "applies_to": ["OVARIAN_TORSION_ALERT"],
                },
            ],
        }


# Singleton instance
task_router_service = TaskRouterService()
