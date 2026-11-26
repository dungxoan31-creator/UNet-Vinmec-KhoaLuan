"""
Unicode-safe OpenCV image utility functions and encoders.
"""

import os

import cv2
import numpy as np

BYTE_TAI_LEN_TOI_DA = 20 * 1024 * 1024
MAX_DECODED_IMAGE_PIXELS = 25_000_000


def is_within_decoded_image_limit(width, height) -> bool:
    try:
        width, height = int(width), int(height)
    except (TypeError, ValueError, OverflowError):
        return False
    return width > 0 and height > 0 and width * height <= MAX_DECODED_IMAGE_PIXELS


def cv2_imread_unicode(file_path: str, flags: int = cv2.IMREAD_COLOR) -> np.ndarray:
    """
    Unicode-safe image reader for Windows paths with Vietnamese characters.
    """
    with open(file_path, "rb") as f:
        bytes_data = f.read()
    arr = np.frombuffer(bytes_data, dtype=np.uint8)
    return cv2.imdecode(arr, flags)


def cv2_imwrite_unicode(file_path: str, img_np: np.ndarray) -> bool:
    """
    Unicode-safe image writer for Windows paths with Vietnamese characters.
    """
    ext = os.path.splitext(file_path)[1]
    ret, buf = cv2.imencode(ext, img_np)
    if ret:
        with open(file_path, "wb") as f:
            f.write(buf)
        return True
    return False


def feret_calipers(contour: np.ndarray) -> tuple[float, float, list[list[float]], list[list[float]]]:
    """D1 = maximum Feret diameter (farthest convex-hull vertices); D2 = longest chord inside the
    contour perpendicular to D1.  Returns (d1, d2, d1_points, d2_points) in contour pixel units.
    Endpoints lie on the contour, unlike minAreaRect box midpoints which can fall outside concave lesions."""
    pts = contour.reshape(-1, 2).astype(np.float64)
    hull = cv2.convexHull(contour).reshape(-1, 2).astype(np.float64)
    if len(hull) < 2:
        p = pts[0].tolist()
        return 0.0, 0.0, [p, p], [p, p]
    d = np.linalg.norm(hull[:, None] - hull[None], axis=-1)
    i, j = np.unravel_index(int(np.argmax(d)), d.shape)
    a, b = hull[i], hull[j]
    d1 = float(d[i, j])
    if d1 <= 0.0:
        p = hull[i].tolist()
        return 0.0, 0.0, [p, p], [p, p]
    u = (b - a) / d1
    n = np.array([-u[1], u[0]])
    edges0, edges1 = pts, np.roll(pts, -1, axis=0)
    s0, s1 = (edges0 - a) @ u, (edges1 - a) @ u
    best, d2_pts = 0.0, [a.tolist(), a.tolist()]
    step = min(0.5, max(0.05, d1 / 128.0))
    for t in np.arange(step, d1, step):
        cross = (s0 - t) * (s1 - t) < 0
        if not cross.any():
            continue
        r = (t - s0[cross]) / (s1[cross] - s0[cross])
        hits = edges0[cross] + r[:, None] * (edges1[cross] - edges0[cross])
        v = np.sort((hits - a) @ n)
        # even-odd pairing gives the inside segments of the line through the polygon
        for k in range(0, len(v) - 1, 2):
            if v[k + 1] - v[k] > best:
                best = float(v[k + 1] - v[k])
                base = a + t * u
                d2_pts = [(base + v[k] * n).tolist(), (base + v[k + 1] * n).tolist()]
    return d1, best, [a.tolist(), b.tolist()], d2_pts


def principal_axis_calipers(
    contour: np.ndarray,
) -> tuple[float, float, list[list[float]], list[list[float]]]:
    """Calculate calipers aligned with the lesion's principal anatomical axes (via PCA/moments).

    D1_axis is the maximal span along the primary longitudinal axis (eigenvector 1);
    D2_axis is the maximal span along the orthogonal transverse axis (eigenvector 2).
    Returns (d1_axis, d2_axis, d1_points, d2_points) with points on the contour boundary.
    Complements the maximal Feret diameter for elongated/rectangular anatomical structures.
    """
    pts = contour.reshape(-1, 2).astype(np.float64)
    if len(pts) < 2:
        p = pts[0].tolist() if len(pts) == 1 else [0.0, 0.0]
        return 0.0, 0.0, [p, p], [p, p]

    center = np.mean(pts, axis=0)
    cov = np.cov(pts - center, rowvar=False)
    if cov.shape != (2, 2) or not np.all(np.isfinite(cov)):
        # Fallback to Feret if degenerate covariance
        return feret_calipers(contour)

    _evals, evecs = np.linalg.eigh(cov)
    u = evecs[:, 1]
    norm_u = float(np.linalg.norm(u))
    if norm_u > 0:
        u = u / norm_u
    else:
        u = np.array([1.0, 0.0])
    n = np.array([-u[1], u[0]])

    proj_u = (pts - center) @ u
    proj_n = (pts - center) @ n

    min_u_idx, max_u_idx = int(np.argmin(proj_u)), int(np.argmax(proj_u))
    d1_axis = float(proj_u[max_u_idx] - proj_u[min_u_idx])
    d1_pts = [pts[min_u_idx].tolist(), pts[max_u_idx].tolist()]

    min_n_idx, max_n_idx = int(np.argmin(proj_n)), int(np.argmax(proj_n))
    d2_axis = float(proj_n[max_n_idx] - proj_n[min_n_idx])
    d2_pts = [pts[min_n_idx].tolist(), pts[max_n_idx].tolist()]

    return d1_axis, d2_axis, d1_pts, d2_pts

