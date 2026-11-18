export const dictionaries = {
  vi: {
    brand: "Siêu âm ·",
    dashboard: "Tổng quan",
    cases: "Danh sách ca",
    intake: "Tải ảnh mới",
    approval: "Hàng chờ rà soát",
    patients: "Bệnh nhân",
    evaluation: "Đánh giá mô hình",
    admin: "Quản trị",
    notifications: "Thông báo",
    profile: "Hồ sơ cá nhân",
    preferences: "Tùy chọn",
    help: "Trợ giúp",
    research: "Hỗ trợ phân đoạn siêu âm · Bác sĩ xác nhận kết quả",
    loading: "Đang tải dữ liệu…",
    retry: "Thử lại",
    empty: "Chưa có dữ liệu",
    save: "Lưu thay đổi",
    cancel: "Hủy",
    left: "Trái",
    right: "Phải",
  },
  en: {
    brand: "Ultrasound ·",
    dashboard: "Overview",
    cases: "Cases",
    intake: "New study",
    approval: "Review queue",
    patients: "Patients",
    evaluation: "Evaluation",
    admin: "Administration",
    notifications: "Notifications",
    profile: "Profile",
    preferences: "Preferences",
    help: "Help",
    research: "Ultrasound segmentation · Results reviewed by a physician",
    loading: "Loading…",
    retry: "Retry",
    empty: "No data",
    save: "Save changes",
    cancel: "Cancel",
    left: "Left",
    right: "Right",
  },
};
export function dichNgonNgu(key, language = "vi") {
  return dictionaries[language]?.[key] ?? dictionaries.vi[key] ?? key;
}

export const t = dichNgonNgu;
export const tuDienNgonNgu = dictionaries;
export const danhSachNhanTrangThai = {
  UPLOADED: "Đã tải lên",
  PENDING: "Chờ phân đoạn",
  AI_DONE: "AI xong",
  ANALYZED: "AI xong",
  IN_REVIEW: "Đang rà soát",
  PARTIALLY_REVIEWED: "Rà soát một bên",
  REVIEWED: "Đã lưu rà soát",
  SIGNED_PRELIM: "Chờ đối chiếu",
  APPROVED: "Đã duyệt",
  PENDING_RECONFIRMATION: "Cần xác nhận lại",
  REJECTED: "Cần xem lại",
  LOCKED: "Đã khóa nội bộ",
};

// Older cached UI modules still import this public name.
export const statusLabels = danhSachNhanTrangThai;
