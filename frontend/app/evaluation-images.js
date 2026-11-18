// Derive a visualization only when both supplied masks are binary and aligned.
export async function anhXaLoiNhiPhan(groundTruth, duDoan) {
  if (!groundTruth || !duDoan) return null;
  const imageResults = await Promise.allSettled(
    [groundTruth, duDoan].map(async (src) =>
      createImageBitmap(await (await fetch(src)).blob()),
    ),
  );
  const danhSachAnh = imageResults
    .filter((result) => result.status === "fulfilled")
    .map((result) => result.value);
  try {
    const failure = imageResults.find((result) => result.status === "rejected");
    if (failure) throw failure.reason;
    if (
      danhSachAnh[0].width !== danhSachAnh[1].width ||
      danhSachAnh[0].height !== danhSachAnh[1].height
    )
      return null;
    const c = document.createElement("canvas");
    c.width = danhSachAnh[0].width;
    c.height = danhSachAnh[0].height;
    const g = c.getContext("2d");
    const danhSachMatNa = danhSachAnh.map((bitmap) => {
      g.clearRect(0, 0, c.width, c.height);
      g.drawImage(bitmap, 0, 0);
      return g.getImageData(0, 0, c.width, c.height).data;
    });
    const result = g.createImageData(c.width, c.height);
    for (let n = 0; n < result.data.length; n += 4) {
      if (
        danhSachMatNa.some(
          (m) =>
            m[n] !== m[n + 1] ||
            m[n] !== m[n + 2] ||
            ![0, 1, 255].includes(m[n]),
        )
      )
        return null;
      const truth = danhSachMatNa[0][n] > 0,
        pred = danhSachMatNa[1][n] > 0;
      result.data.set(
        truth && pred
          ? [120, 164, 142, 255]
          : truth
            ? [75, 159, 230, 255]
            : pred
              ? [228, 164, 76, 255]
              : [32, 38, 44, 255],
        n,
      );
    }
    g.putImageData(result, 0, 0);
    return c.toDataURL("image/png");
  } finally {
    danhSachAnh.forEach((i) => i.close());
  }
}
