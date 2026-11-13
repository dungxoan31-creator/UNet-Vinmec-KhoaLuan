export async function imageSourceBlob(nguon) {
  if (!nguon.startsWith("data:")) {
    const phanHoi = await fetch(nguon);
    if (!phanHoi.ok) throw new Error("Không tải được ảnh nguồn.");
    return phanHoi.blob();
  }

  const comma = nguon.indexOf(",");
  if (comma < 0) throw new Error("Định dạng ảnh nguồn không hợp lệ.");
  const metadata = nguon.slice(5, comma);
  const payload = nguon.slice(comma + 1);
  const mimeType = metadata.split(";")[0] || "application/octet-stream";
  if (!metadata.split(";").includes("base64"))
    return new Blob([decodeURIComponent(payload)], { type: mimeType });
  const binary = atob(payload);
  const byte = Uint8Array.from(binary, (character) =>
    character.charCodeAt(0),
  );
  return new Blob([byte], { type: mimeType });
}

export async function imageSourceBitmap(nguon) {
  if (nguon.startsWith("blob:")) {
    const anh = new Image();
    anh.decoding = "async";
    anh.src = nguon;
    await anh.decode();
    return createImageBitmap(anh);
  }
  return createImageBitmap(await imageSourceBlob(nguon));
}
