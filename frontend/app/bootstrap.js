// Keep startup error handling independent of the application module graph.
(() => {
  function showStartupFailure() {
    const banner = document.getElementById("environmentUnknownBanner");
    if (!banner) return;
    banner.hidden = false;
    banner.querySelector("strong").textContent = "Không thể khởi động giao diện";
    banner.querySelector("span").textContent =
      "Mã giao diện chưa tải hoặc khởi động được. Kiểm tra kết nối máy chủ rồi tải lại trang. Các thao tác vẫn bị khóa.";
  }
  const timer = setTimeout(showStartupFailure, 15000);
  import("./main.js?v=20261113-environment-check-v2")
    .catch((error) => {
      console.error("Workstation startup failed:", error);
      showStartupFailure();
    })
    .finally(() => clearTimeout(timer));
})();
