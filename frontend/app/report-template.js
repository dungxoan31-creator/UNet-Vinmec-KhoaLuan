import { buildVinmecReportData, renderVinmecReportMarkup } from "./report-preview.js";

const report = buildVinmecReportData({
  facility_name: "Bệnh viện Đa khoa Quốc tế Vinmec Times City",
  facility_address: "Số 458 Minh Khai, phường Vĩnh Tuy, Hà Nội",
});
document.getElementById("report").innerHTML = renderVinmecReportMarkup(report);
