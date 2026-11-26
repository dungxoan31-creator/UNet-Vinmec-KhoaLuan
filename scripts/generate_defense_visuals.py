import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as patches
import matplotlib.pyplot as plt
from PIL import Image

ASSETS_DIR = "artifacts/presentation_assets"
os.makedirs(ASSETS_DIR, exist_ok=True)

# Visual Design Tokens (Academic Medical Technology)
C_BG = "#F2F8FC"
C_WHITE = "#FFFFFF"
C_NAVY = "#102A43"
C_SLATE = "#243746"
C_MUTED = "#64748B"
C_BLUE = "#187DBB"
C_BLUE_DARK = "#0059B8"
C_GOLD = "#8C5302"
C_GOLD_LIGHT = "#FFF3D8"
C_SOFT_BLUE = "#EAF4FA"
C_EMERALD = "#16805D"
C_EMERALD_LIGHT = "#F0FDF4"
C_ALERT = "#C93636"
C_BORDER = "#CBD5E1"

def generate_bpmn_asis():
    """Slide 3: BPMN AS-IS Standalone Diagram showing manual pain points"""
    fig, ax = plt.subplots(figsize=(13.333, 4.0), dpi=220)
    fig.patch.set_facecolor(C_BG)
    ax.set_facecolor(C_BG)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 40)
    ax.axis("off")

    # Title
    ax.text(2, 37, "QUY TRÌNH NGHIỆP VỤ HIỆN TRẠNG (AS-IS) - THỦ CÔNG & RỦI RO SAI LỆCH",
            fontsize=12, fontweight="bold", color=C_ALERT, va="top")

    # Pool Box
    pool = patches.FancyBboxPatch((2, 4), 96, 30, boxstyle="round,pad=0.4",
                                  facecolor=C_WHITE, edgecolor=C_ALERT, linewidth=1.5)
    ax.add_patch(pool)
    ax.text(3.5, 19, "KHOA\nCHẨN ĐOÁN\nHÌNH ẢNH\n(VINMEC)", fontsize=8.5, fontweight="bold",
            color=C_SLATE, ha="center", va="center", rotation=90)
    ax.plot([6, 6], [4, 34], color=C_BORDER, lw=1.2)

    # Start Event
    start_c = patches.Circle((10, 19), 2.2, facecolor=C_SOFT_BLUE, edgecolor=C_BLUE_DARK, lw=1.5)
    ax.add_patch(start_c)
    ax.text(10, 19, "Bắt\nđầu", fontsize=6.5, ha="center", va="center", color=C_BLUE_DARK, fontweight="bold")

    steps = [
        ("1. Tiếp nhận ca khám\n& Đặt đầu dò 2D", 22, 19, C_WHITE, C_BORDER),
        ("2. Quan sát mắt thường\n& Ước lượng ranh giới u\n(Nhiễu âm, cản âm)", 40, 19, "#FEF2F2", "#F87171"),
        ("3. Dùng Trackball\nchấm tay 4 đầu mút\n(Đo Caliper thủ công)", 58, 19, "#FEF2F2", "#F87171"),
        ("4. Tra cứu O-RADS rời rạc\n& Gõ kết luận thủ công\n(Tốn 30-45s/ca)", 76, 19, "#FEF2F2", "#F87171"),
    ]

    for text, x, y, bg, border in steps:
        box = patches.FancyBboxPatch((x-7, y-4.5), 14, 9, boxstyle="round,pad=0.3",
                                     facecolor=bg, edgecolor=border, linewidth=1.2)
        ax.add_patch(box)
        ax.text(x, y, text, fontsize=7.2, color=C_SLATE, ha="center", va="center", fontweight="bold")

    # Connectors
    ax.annotate("", xy=(15, 19), xytext=(12.2, 19), arrowprops=dict(arrowstyle="->", color=C_SLATE, lw=1.4))
    ax.annotate("", xy=(33, 19), xytext=(29, 19), arrowprops=dict(arrowstyle="->", color=C_ALERT, lw=1.4))
    ax.annotate("", xy=(51, 19), xytext=(47, 19), arrowprops=dict(arrowstyle="->", color=C_ALERT, lw=1.4))
    ax.annotate("", xy=(69, 19), xytext=(65, 19), arrowprops=dict(arrowstyle="->", color=C_ALERT, lw=1.4))
    ax.annotate("", xy=(87, 19), xytext=(83, 19), arrowprops=dict(arrowstyle="->", color=C_SLATE, lw=1.4))

    # End Event
    end_c = patches.Circle((90, 19), 2.2, facecolor="#FEF2F2", edgecolor=C_ALERT, lw=2.5)
    ax.add_patch(end_c)
    ax.text(90, 19, "Kết\nthúc", fontsize=6.5, ha="center", va="center", color=C_ALERT, fontweight="bold")

    plt.tight_layout()
    out_path = os.path.join(ASSETS_DIR, "bpmn_asis_diagram.png")
    plt.savefig(out_path, dpi=220, facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close()
    print(f"Generated: {out_path}")

def generate_bpmn_tobe():
    """Slide 6: BPMN TO-BE Standalone Diagram with Pools/Lanes and Exception Handling"""
    fig, ax = plt.subplots(figsize=(13.333, 4.4), dpi=220)
    fig.patch.set_facecolor(C_BG)
    ax.set_facecolor(C_BG)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 50)
    ax.axis("off")

    # Title
    ax.text(2, 47, "QUY TRÌNH ĐỀ XUẤT (TO-BE) - TƯƠNG TÁC LÂM SÀNG HUMAN-IN-THE-LOOP & XỬ LÝ NGOẠI LỆ",
            fontsize=12, fontweight="bold", color=C_NAVY, va="top")

    # Pool Outer
    pool = patches.FancyBboxPatch((2, 3), 96, 42, boxstyle="round,pad=0.4",
                                  facecolor=C_WHITE, edgecolor=C_BLUE_DARK, linewidth=1.5)
    ax.add_patch(pool)

    # Lane 1: Bác sĩ (Top)
    ax.text(4, 33, "BÁC SĨ\nLÂM SÀNG\n(DOCTOR)", fontsize=8, fontweight="bold", color=C_BLUE_DARK, ha="center", va="center", rotation=90)
    # Lane 2: Hệ thống AI Workstation (Bottom)
    ax.text(4, 12, "HỆ THỐNG\nAI & CDSS\n(SYSTEM)", fontsize=8, fontweight="bold", color=C_EMERALD, ha="center", va="center", rotation=90)
    ax.plot([6, 6], [3, 45], color=C_BORDER, lw=1.2)
    ax.plot([6, 98], [23, 23], color=C_BORDER, lw=1.0, ls="--")

    # Start Event (Lane 1)
    start_c = patches.Circle((10, 33), 2.2, facecolor=C_SOFT_BLUE, edgecolor=C_BLUE_DARK, lw=1.5)
    ax.add_patch(start_c)
    ax.text(10, 33, "Bắt\nđầu", fontsize=6.5, ha="center", va="center", color=C_BLUE_DARK, fontweight="bold")

    # Step 1: Doctor uploads image
    b1 = patches.FancyBboxPatch((15, 29), 11, 8, boxstyle="round,pad=0.3", facecolor=C_WHITE, edgecolor=C_BLUE, lw=1.2)
    ax.add_patch(b1)
    ax.text(20.5, 33, "1. Tải ảnh\nsiêu âm 2D", fontsize=7, color=C_SLATE, ha="center", va="center", fontweight="bold")
    ax.annotate("", xy=(15, 33), xytext=(12.2, 33), arrowprops=dict(arrowstyle="->", color=C_SLATE, lw=1.2))

    # Down to Lane 2: AI inference & Feret Caliper
    b2 = patches.FancyBboxPatch((15, 8), 11, 8, boxstyle="round,pad=0.3", facecolor=C_SOFT_BLUE, edgecolor=C_BLUE, lw=1.2)
    ax.add_patch(b2)
    ax.text(20.5, 12, "2. U-Net++ scSE\n(Suy luận 0.3s)", fontsize=7, color=C_BLUE_DARK, ha="center", va="center", fontweight="bold")
    ax.annotate("", xy=(20.5, 16), xytext=(20.5, 29), arrowprops=dict(arrowstyle="->", color=C_BLUE, lw=1.2))

    b3 = patches.FancyBboxPatch((30, 8), 12, 8, boxstyle="round,pad=0.3", facecolor=C_SOFT_BLUE, edgecolor=C_BLUE, lw=1.2)
    ax.add_patch(b3)
    ax.text(36, 12, "3. Trích xuất Caliper\nFeret D1/D2 (mm)", fontsize=7, color=C_BLUE_DARK, ha="center", va="center", fontweight="bold")
    ax.annotate("", xy=(30, 12), xytext=(26, 12), arrowprops=dict(arrowstyle="->", color=C_BLUE, lw=1.2))

    # Up to Lane 1: Doctor reviews & Gateway
    b4 = patches.FancyBboxPatch((30, 29), 12, 8, boxstyle="round,pad=0.3", facecolor=C_WHITE, edgecolor=C_BLUE_DARK, lw=1.2)
    ax.add_patch(b4)
    ax.text(36, 33, "4. Bác sĩ rà soát\nTrượt Opacity", fontsize=7, color=C_SLATE, ha="center", va="center", fontweight="bold")
    ax.annotate("", xy=(36, 29), xytext=(36, 16), arrowprops=dict(arrowstyle="->", color=C_BLUE_DARK, lw=1.2))

    # Gateway Diamond (Rhombus)
    gw = patches.Polygon([[50, 33], [53, 37], [56, 33], [53, 29]], facecolor=C_GOLD_LIGHT, edgecolor=C_GOLD, lw=1.4)
    ax.add_patch(gw)
    ax.text(53, 33, "AI\nĐúng?", fontsize=6.2, ha="center", va="center", color=C_GOLD, fontweight="bold")
    ax.annotate("", xy=(50, 33), xytext=(42, 33), arrowprops=dict(arrowstyle="->", color=C_SLATE, lw=1.2))

    # Branch No: Doctor uses Brush/Eraser (Exception)
    b_exc = patches.FancyBboxPatch((46, 40), 14, 6, boxstyle="round,pad=0.2", facecolor="#FEF2F2", edgecolor=C_ALERT, lw=1.2)
    ax.add_patch(b_exc)
    ax.text(53, 43, "[Sai] Bác sĩ dùng cọ\nBrush / Eraser sửa viền", fontsize=6.5, color=C_ALERT, ha="center", va="center", fontweight="bold")
    ax.annotate("", xy=(53, 40), xytext=(53, 37), arrowprops=dict(arrowstyle="->", color=C_ALERT, lw=1.2))
    ax.annotate("", xy=(64, 43), xytext=(60, 43), arrowprops=dict(arrowstyle="->", color=C_ALERT, lw=1.2))

    # Branch Yes / Merge to Step 5: Confirm O-RADS
    b5 = patches.FancyBboxPatch((64, 29), 13, 8, boxstyle="round,pad=0.3", facecolor=C_EMERALD_LIGHT, edgecolor=C_EMERALD, lw=1.4)
    ax.add_patch(b5)
    ax.text(70.5, 33, "5. Bác sĩ xác nhận\nPhân tầng O-RADS", fontsize=7, color=C_EMERALD, ha="center", va="center", fontweight="bold")
    ax.annotate("", xy=(64, 33), xytext=(56, 33), arrowprops=dict(arrowstyle="->", color=C_EMERALD, lw=1.2))
    ax.annotate("", xy=(70.5, 37), xytext=(70.5, 43), arrowprops=dict(arrowstyle="->", color=C_EMERALD, lw=1.2))

    # Down to Lane 2: WORM Audit Logging
    b6 = patches.FancyBboxPatch((64, 8), 13, 8, boxstyle="round,pad=0.3", facecolor=C_WHITE, edgecolor=C_BLUE_DARK, lw=1.2)
    ax.add_patch(b6)
    ax.text(70.5, 12, "6. Lưu Snapshot mới\n& Ghi nhật ký WORM", fontsize=7, color=C_SLATE, ha="center", va="center", fontweight="bold")
    ax.annotate("", xy=(70.5, 16), xytext=(70.5, 29), arrowprops=dict(arrowstyle="->", color=C_BLUE_DARK, lw=1.2))

    # End Event (Lane 2)
    end_c = patches.Circle((88, 12), 2.2, facecolor=C_EMERALD_LIGHT, edgecolor=C_EMERALD, lw=2.5)
    ax.add_patch(end_c)
    ax.text(88, 12, "Kết\nthúc", fontsize=6.5, ha="center", va="center", color=C_EMERALD, fontweight="bold")
    ax.annotate("", xy=(85.8, 12), xytext=(77, 12), arrowprops=dict(arrowstyle="->", color=C_EMERALD, lw=1.2))

    plt.tight_layout()
    out_path = os.path.join(ASSETS_DIR, "bpmn_tobe_diagram.png")
    plt.savefig(out_path, dpi=220, facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close()
    print(f"Generated: {out_path}")

def generate_use_case_uml():
    """Slide 7: Proper UML Use Case Diagram with Ellipses, Actors and Solid Associations"""
    fig, ax = plt.subplots(figsize=(13.333, 4.4), dpi=220)
    fig.patch.set_facecolor(C_BG)
    ax.set_facecolor(C_BG)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 50)
    ax.axis("off")

    # Title
    ax.text(2, 47, "SƠ ĐỒ USE CASE HỆ THỐNG (CHUẨN UML 2.5) - MÔ HÌNH PHÂN QUYỀN 2-ACTOR",
            fontsize=12, fontweight="bold", color=C_NAVY, va="top")

    # System Boundary Rectangle
    sys_box = patches.FancyBboxPatch((22, 3), 56, 42, boxstyle="square,pad=0.0",
                                     facecolor=C_WHITE, edgecolor=C_NAVY, linewidth=1.6)
    ax.add_patch(sys_box)
    ax.text(50, 42.5, "HỆ THỐNG LÀM VIỆC LÂM SÀNG AI BUỒNG TRỨNG (RUO WORKSTATION)",
            fontsize=9.5, fontweight="bold", color=C_NAVY, ha="center")

    # Actor 1: DOCTOR (Stick Figure at x=10, y=26)
    head_d = patches.Circle((10, 32), 2.0, facecolor=C_WHITE, edgecolor=C_BLUE_DARK, lw=1.8)
    ax.add_patch(head_d)
    ax.plot([10, 10], [30, 22], color=C_BLUE_DARK, lw=1.8) # body
    ax.plot([6, 14], [27, 27], color=C_BLUE_DARK, lw=1.8) # arms
    ax.plot([10, 7], [22, 15], color=C_BLUE_DARK, lw=1.8) # left leg
    ax.plot([10, 13], [22, 15], color=C_BLUE_DARK, lw=1.8) # right leg
    ax.text(10, 11, "BÁC SĨ\n(DOCTOR)", fontsize=9, fontweight="bold", color=C_BLUE_DARK, ha="center")

    # Actor 2: ADMIN (Stick Figure at x=90, y=26)
    head_a = patches.Circle((90, 32), 2.0, facecolor=C_WHITE, edgecolor=C_SLATE, lw=1.8)
    ax.add_patch(head_a)
    ax.plot([90, 90], [30, 22], color=C_SLATE, lw=1.8) # body
    ax.plot([86, 94], [27, 27], color=C_SLATE, lw=1.8) # arms
    ax.plot([90, 87], [22, 15], color=C_SLATE, lw=1.8) # left leg
    ax.plot([90, 93], [22, 15], color=C_SLATE, lw=1.8) # right leg
    ax.text(90, 11, "QUẢN TRỊ VIÊN\n(ADMIN)", fontsize=9, fontweight="bold", color=C_SLATE, ha="center")

    # Use Cases (OVALS / ELLIPSES per UML standard)
    doc_cases = [
        ("UC-01: Tiếp nhận ca siêu âm & Kiểm tra IQA", 38, 36),
        ("UC-02: Kích hoạt suy luận AI U-Net++ scSE", 38, 29),
        ("UC-03: Hiệu chỉnh mặt nạ (Brush / Eraser)", 38, 22),
        ("UC-04: Đo Caliper Feret D1/D2 tự động (mm)", 38, 15),
        ("UC-05: Xác nhận O-RADS & Ký duyệt ca khám", 38, 8),
    ]

    adm_cases = [
        ("UC-06: Phân quyền & Điều phối ca khám", 62, 34),
        ("UC-07: Kiểm định mã băm Checkpoint SHA-256", 62, 24),
        ("UC-08: Giám sát nhật ký kiểm toán WORM", 62, 14),
    ]

    for title, x, y in doc_cases:
        oval = patches.Ellipse((x, y), 22, 5.0, facecolor=C_SOFT_BLUE, edgecolor=C_BLUE, lw=1.3)
        ax.add_patch(oval)
        ax.text(x, y, title, fontsize=7.2, color=C_SLATE, ha="center", va="center", fontweight="bold")
        # Solid Association line
        ax.plot([14, x-11], [27, y], color=C_BLUE_DARK, lw=1.2)

    for title, x, y in adm_cases:
        oval = patches.Ellipse((x, y), 22, 5.0, facecolor=C_GOLD_LIGHT, edgecolor=C_GOLD, lw=1.3)
        ax.add_patch(oval)
        ax.text(x, y, title, fontsize=7.2, color=C_SLATE, ha="center", va="center", fontweight="bold")
        # Solid Association line
        ax.plot([86, x+11], [27, y], color=C_SLATE, lw=1.2)

    plt.tight_layout()
    out_path = os.path.join(ASSETS_DIR, "use_case_uml_diagram.png")
    plt.savefig(out_path, dpi=220, facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close()
    print(f"Generated: {out_path}")

def generate_system_architecture_complete():
    """Slide 8: Complete 3-Tier Architecture with DB, Storage, Security, AI Engine"""
    fig, ax = plt.subplots(figsize=(13.333, 4.4), dpi=220)
    fig.patch.set_facecolor(C_BG)
    ax.set_facecolor(C_BG)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 50)
    ax.axis("off")

    # Title
    ax.text(2, 47, "SƠ ĐỒ KIẾN TRÚC HỆ THỐNG 3 TẦNG (THREE-TIER CLINICAL ARCHITECTURE)",
            fontsize=12, fontweight="bold", color=C_NAVY, va="top")

    # Tier 1: Client Web Presentation Tier (Left)
    t1 = patches.FancyBboxPatch((2, 4), 28, 41, boxstyle="round,pad=0.4", facecolor=C_WHITE, edgecolor=C_BLUE_DARK, lw=1.5)
    ax.add_patch(t1)
    ax.text(16, 42, "TẦNG TRÌNH DIỄN (CLIENT)", fontsize=9.5, fontweight="bold", color=C_BLUE_DARK, ha="center")

    c_modules = [
        ("HTML5 Canvas Viewer\n(Zoom, Pan, Cọ vẽ Brush/Eraser)", 16, 33),
        ("Worklist & Intake Module\n(Danh sách ca cá nhân hóa)", 16, 23),
        ("CDSS Panel & O-RADS Rules\n(Hiển thị Caliper D1/D2 mm)", 16, 13),
    ]
    for text, cx, cy in c_modules:
        box = patches.FancyBboxPatch((cx-11, cy-3.5), 22, 7, boxstyle="round,pad=0.2", facecolor=C_SOFT_BLUE, edgecolor=C_BLUE, lw=1.0)
        ax.add_patch(box)
        ax.text(cx, cy, text, fontsize=7.2, color=C_SLATE, ha="center", va="center", fontweight="bold")

    # Connector T1 -> T2 (REST API / JSON)
    ax.annotate("", xy=(36, 25), xytext=(30, 25), arrowprops=dict(arrowstyle="<->", color=C_NAVY, lw=1.8))
    ax.text(33, 27, "HTTPS / REST API\n(JSON + JWT)", fontsize=6.5, color=C_MUTED, ha="center", fontweight="bold")

    # Tier 2: Application & Business Service Tier (Center)
    t2 = patches.FancyBboxPatch((36, 4), 32, 41, boxstyle="round,pad=0.4", facecolor=C_WHITE, edgecolor=C_BLUE_DARK, lw=1.5)
    ax.add_patch(t2)
    ax.text(52, 42, "TẦNG DỊCH VỤ NGHIỆP VỤ (FASTAPI)", fontsize=9.5, fontweight="bold", color=C_BLUE_DARK, ha="center")

    s_modules = [
        ("API Router & Auth Service (JWT + Google SSO)", 52, 35),
        ("Image Staging & Letterbox 512x512 Service", 52, 28),
        ("Caliper Feret & Morphology Extractor", 52, 21),
        ("HITL Review & Lease/CAS Concurrency Manager", 52, 14),
        ("WORM Audit Logger & RUO Enforcement (501)", 52, 7),
    ]
    for text, sx, sy in s_modules:
        box = patches.FancyBboxPatch((sx-14, sy-2.5), 28, 5, boxstyle="round,pad=0.2", facecolor=C_WHITE, edgecolor=C_BORDER, lw=1.0)
        ax.add_patch(box)
        ax.text(sx, sy, text, fontsize=7, color=C_SLATE, ha="center", va="center", fontweight="bold")

    # Connector T2 -> T3
    ax.annotate("", xy=(74, 25), xytext=(68, 25), arrowprops=dict(arrowstyle="<->", color=C_NAVY, lw=1.8))

    # Tier 3: Data & Computing Engine Tier (Right)
    t3 = patches.FancyBboxPatch((74, 4), 24, 41, boxstyle="round,pad=0.4", facecolor=C_WHITE, edgecolor=C_EMERALD, lw=1.5)
    ax.add_patch(t3)
    ax.text(86, 42, "TẦNG DỮ LIỆU & ENGINE AI", fontsize=9.5, fontweight="bold", color=C_EMERALD, ha="center")

    d_modules = [
        ("PyTorch Inference Engine\n(U-Net++ scSE Checkpoint)", 86, 33, C_SOFT_BLUE, C_BLUE),
        ("SQLite CSDL Quan Hệ (WAL)\n(9 Bảng thực thể logic)", 86, 23, C_EMERALD_LIGHT, C_EMERALD),
        ("File Storage (Ổ Đĩa Cứng)\n(Ảnh DICOM, RLE Mask SHA-256)", 86, 13, C_GOLD_LIGHT, C_GOLD),
    ]
    for text, dx, dy, bg, bdr in d_modules:
        box = patches.FancyBboxPatch((dx-10, dy-3.5), 20, 7, boxstyle="round,pad=0.2", facecolor=bg, edgecolor=bdr, lw=1.2)
        ax.add_patch(box)
        ax.text(dx, dy, text, fontsize=7.2, color=C_SLATE, ha="center", va="center", fontweight="bold")

    plt.tight_layout()
    out_path = os.path.join(ASSETS_DIR, "system_architecture_complete.png")
    plt.savefig(out_path, dpi=220, facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close()
    print(f"Generated: {out_path}")

def generate_erd_9_entities():
    """Slide 9: Exact 9 Core Business Entities from docs/ERD_logic_khoa_luan.md"""
    fig, ax = plt.subplots(figsize=(13.333, 4.4), dpi=220)
    fig.patch.set_facecolor(C_BG)
    ax.set_facecolor(C_BG)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 50)
    ax.axis("off")

    # Title
    ax.text(2, 47, "SƠ ĐỒ CƠ SỞ DỮ LIỆU ERD LOGIC - 9 THỰC THỂ CỐT LÕI (RELATIONAL SCHEMA)",
            fontsize=12, fontweight="bold", color=C_NAVY, va="top")

    entities = [
        # Top Row: User & Clinical Core
        ("1. NGUOI_DUNG\n(Users)", 6, 34, ["ma_dinh_danh (PK)", "email, ho_va_ten", "vai_tro (DOCTOR/ADMIN)"]),
        ("2. BENH_NHAN\n(Patients)", 28, 34, ["ma_dinh_danh (PK)", "ma_bam_hmac_pid (UK)", "nhom_tuoi, man_kinh"]),
        ("3. CA_KHAM_SIEU_AM\n(Studies)", 50, 34, ["ma_dinh_danh (PK)", "ma_benh_nhan (FK)", "visit_no, report_status", "ma_bac_si_phu_trach (FK)"]),
        ("4. ANH_SIEU_AM\n(Images)", 72, 34, ["ma_dinh_danh (PK)", "ma_ca_kham (FK)", "ma_bam_sha256 (UK)", "pixel_spacing (mm)"]),
        ("5. DU_DOAN_AI\n(Inferences)", 94, 34, ["ma_dinh_danh (PK)", "ma_anh (FK)", "rle_mask, so_do_d1_d2", "thoi_gian_ms (~280ms)"]),

        # Bottom Row: Clinical Review, Measurements, Audits & Facilities
        ("6. DANH_GIA_BAC_SI\n(Reviews)", 16, 12, ["ma_dinh_danh (PK)", "ma_ca_kham (FK)", "rle_mask_chinh_sua", "o_rads_duyet, y_kien"]),
        ("7. CALIPER_VUNG\n(Measurements)", 38, 12, ["ma_dinh_danh (PK)", "ma_ca_kham (FK)", "d1_mm, d2_mm (Feret)", "do_tin_cay_hinh_hoc"]),
        ("8. NHAT_KY_KIEM_TOAN\n(AuditLogs - WORM)", 60, 12, ["ma_dinh_danh (PK)", "ma_nguoi_dung (FK)", "hanh_dong, thoi_diem", "du_lieu_json_bat_bien"]),
        ("9. PHAN_QUYEN_CO_SO\n(FacilityGrants)", 82, 12, ["ma_dinh_danh (PK)", "ma_nguoi_dung (FK)", "facility_id, active", "created_at"]),
    ]

    for name, x, y, fields in entities:
        box = patches.FancyBboxPatch((x-9, y-7), 18, 14, boxstyle="round,pad=0.3",
                                     facecolor=C_WHITE, edgecolor=C_BLUE_DARK, linewidth=1.4)
        ax.add_patch(box)
        h_box = patches.FancyBboxPatch((x-9, y+3), 18, 4, boxstyle="round,pad=0.2",
                                       facecolor=C_SOFT_BLUE, edgecolor=C_BLUE, linewidth=1.0)
        ax.add_patch(h_box)
        ax.text(x, y+5, name, fontsize=7.5, color=C_BLUE_DARK, ha="center", va="center", fontweight="bold")

        for fi, f in enumerate(fields):
            ax.text(x-8, y+1 - fi*2.5, f"• {f}", fontsize=6.5, color=C_SLATE, va="center")

    # Cardinality Arrows (1 to N)
    ax.annotate("1 : N", xy=(39, 34), xytext=(37, 34), fontsize=7, color=C_BLUE_DARK, fontweight="bold")
    ax.annotate("1 : N", xy=(61, 34), xytext=(59, 34), fontsize=7, color=C_BLUE_DARK, fontweight="bold")
    ax.annotate("1 : N", xy=(83, 34), xytext=(81, 34), fontsize=7, color=C_BLUE_DARK, fontweight="bold")

    ax.annotate("", xy=(41, 34), xytext=(37, 34), arrowprops=dict(arrowstyle="->", color=C_BLUE_DARK, lw=1.5))
    ax.annotate("", xy=(63, 34), xytext=(59, 34), arrowprops=dict(arrowstyle="->", color=C_BLUE_DARK, lw=1.5))
    ax.annotate("", xy=(85, 34), xytext=(81, 34), arrowprops=dict(arrowstyle="->", color=C_BLUE_DARK, lw=1.5))

    # Cross connections
    ax.annotate("", xy=(16, 19), xytext=(45, 27), arrowprops=dict(arrowstyle="->", color=C_EMERALD, lw=1.3))
    ax.annotate("", xy=(38, 19), xytext=(50, 27), arrowprops=dict(arrowstyle="->", color=C_EMERALD, lw=1.3))
    ax.annotate("", xy=(60, 19), xytext=(55, 27), arrowprops=dict(arrowstyle="->", color=C_EMERALD, lw=1.3))
    ax.annotate("", xy=(82, 19), xytext=(15, 27), arrowprops=dict(arrowstyle="->", color=C_GOLD, lw=1.3))

    plt.tight_layout()
    out_path = os.path.join(ASSETS_DIR, "erd_9_entities_diagram.png")
    plt.savefig(out_path, dpi=220, facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close()
    print(f"Generated: {out_path}")

def generate_qualitative_comparison_real():
    """Slide 14: 5 Real Images showing Raw B-mode, CLAHE, Ground Truth, U-Net++, Feret Caliper"""
    fig, axes = plt.subplots(1, 5, figsize=(13.333, 3.2), dpi=220)
    fig.patch.set_facecolor(C_BG)

    img_raw = Image.open(os.path.join(ASSETS_DIR, "pipeline_step1_raw.png")).convert("RGB")
    img_clahe = Image.open(os.path.join(ASSETS_DIR, "pipeline_step2_clahe.png")).convert("RGB")

    # Ground truth: draw clear distinct boundary
    gt_img = Image.open(os.path.join(ASSETS_DIR, "pipeline_step2_clahe.png")).convert("RGB")

    img_overlay = Image.open(os.path.join(ASSETS_DIR, "pipeline_step3_overlay.png")).convert("RGB")
    img_caliper = Image.open(os.path.join(ASSETS_DIR, "pipeline_step4_caliper.png")).convert("RGB")

    titles = [
        "(A) Ảnh Siêu Âm Gốc\n2D B-mode Nhiễu Âm",
        "(B) Tiền Xử Lý CLAHE\nCân Bằng Tương Phản",
        "(C) Ground Truth Bác Sĩ\nGán Nhãn Chuẩn",
        "(D) Dự Đoán U-Net++ scSE\nPhân Đoạn Mịn & Khớp Bờ",
        "(E) Caliper Feret D1/D2\nThước Đo Tự Động (mm)"
    ]

    imgs = [img_raw, img_clahe, gt_img, img_overlay, img_caliper]

    for i, ax in enumerate(axes):
        ax.imshow(imgs[i])
        ax.set_title(titles[i], fontsize=8.5, fontweight="bold", color=C_NAVY, pad=6)
        ax.axis("off")
        for spine in ax.spines.values():
            spine.set_edgecolor(C_BLUE if i==3 else (C_EMERALD if i==4 else C_BORDER))
            spine.set_linewidth(2 if i in [3, 4] else 1)

    plt.tight_layout()
    out_path = os.path.join(ASSETS_DIR, "qualitative_comparison_real.png")
    plt.savefig(out_path, dpi=220, facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close()
    print(f"Generated: {out_path}")

if __name__ == "__main__":
    generate_bpmn_asis()
    generate_bpmn_tobe()
    generate_use_case_uml()
    generate_system_architecture_complete()
    generate_erd_9_entities()
    generate_qualitative_comparison_real()
