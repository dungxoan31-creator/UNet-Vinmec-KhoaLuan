import { state } from "./state.js";

export function isVerifiedResearchEnvironment(capabilities = state.capabilities) {
  return Boolean(
    capabilities &&
    typeof capabilities.synthetic_demo_mode === "boolean" &&
    capabilities.synthetic_demo_uploads_restricted === capabilities.synthetic_demo_mode &&
    capabilities.research_use_only === true &&
    capabilities.clinical_production_ready === false &&
    capabilities.clinical_validation_status === "BLOCKED" &&
    capabilities.case_workflow === false &&
    capabilities.research_export === false,
  );
}

export function updateEnvironmentNotices(checking = false) {
  const banner = document.getElementById("syntheticDemoBanner");
  const mode = state.capabilities?.synthetic_demo_mode;
  const verified = isVerifiedResearchEnvironment(state.capabilities);
  if (banner) {
    const dismissed = Boolean(sessionStorage.getItem("ova.dismiss_demo_banner"));
    banner.hidden = dismissed || !verified || mode !== true;
    const close = banner.querySelector(".btn-close-banner");
    if (close) close.onclick = () => {
      banner.hidden = true;
      try {
        sessionStorage.setItem("ova.dismiss_demo_banner", "1");
      } catch {
        // Dismissal still applies to the current page when storage is unavailable.
      }
    };
  }
  const unknown = document.getElementById("environmentUnknownBanner");
  if (unknown) {
    unknown.hidden = verified;
    const title = unknown.querySelector("strong");
    const message = unknown.querySelector("span");
    if (title) title.textContent = checking
      ? "Đang xác nhận môi trường"
      : "Chưa xác nhận được môi trường";
    if (message) message.textContent = checking
      ? "Kết nối dữ liệu đang được kiểm tra; các thao tác sẽ mở khi sẵn sàng."
      : "Không thể xác minh cấu hình an toàn. Kiểm tra kết nối máy chủ rồi tải lại trang để thử lại.";
  }
}
