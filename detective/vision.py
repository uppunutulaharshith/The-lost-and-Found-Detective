"""OpenCV + Pillow Computer Vision Forensics & Visual Matching Engine."""

import math
import os
import cv2
import numpy as np

COLOR_PALETTE_REF = [
    ("Black", (24, 24, 28)),
    ("Charcoal", (60, 64, 72)),
    ("Silver Gray", (168, 174, 184)),
    ("White", (240, 242, 246)),
    ("Navy Blue", (26, 48, 96)),
    ("Royal Blue", (42, 104, 210)),
    ("Sky Cyan", (56, 189, 248)),
    ("Crimson Red", (196, 44, 54)),
    ("Coral Orange", (236, 112, 48)),
    ("Amber Yellow", (242, 184, 42)),
    ("Emerald Green", (34, 148, 96)),
    ("Olive Green", (96, 118, 62)),
    ("Leather Brown", (128, 76, 42)),
    ("Tan Beige", (204, 174, 134)),
    ("Purple", (124, 68, 188)),
    ("Rose Pink", (220, 96, 144)),
]


def _closest_color_name(rgb: tuple[int, int, int]) -> str:
    best_name = "Neutral"
    best_dist = float("inf")
    for name, ref in COLOR_PALETTE_REF:
        d = (rgb[0] - ref[0]) ** 2 + (rgb[1] - ref[1]) ** 2 + (rgb[2] - ref[2]) ** 2
        if d < best_dist:
            best_dist = d
            best_name = name
    return best_name


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def _compute_dhash(gray: np.ndarray) -> str:
    resized = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    bits = "".join("1" if b else "0" for b in diff.flatten())
    return bits


def _dhash_similarity(h1: str, h2: str) -> float:
    if not h1 or not h2 or len(h1) != len(h2):
        return 0.0
    dist = sum(c1 != c2 for c1, c2 in zip(h1, h2))
    return max(0.0, 1.0 - dist / len(h1))


def _extract_dominant_colors(bgr_center: np.ndarray, k: int = 3) -> list[dict]:
    rgb = cv2.cvtColor(bgr_center, cv2.COLOR_BGR2RGB)
    pixels = rgb.reshape(-1, 3).astype(np.float32)
    if len(pixels) > 4000:
        step = len(pixels) // 4000
        pixels = pixels[::step]

    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 12, 1.0)
    _, labels, centers = cv2.kmeans(pixels, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.flatten(), minlength=k)
    order = np.argsort(-counts)
    total = float(counts.sum()) or 1.0

    colors = []
    for idx in order:
        c = tuple(int(v) for v in centers[idx])
        colors.append(
            {
                "hex": _rgb_to_hex(c),
                "rgb": list(c),
                "name": _closest_color_name(c),
                "ratio": round(float(counts[idx]) / total, 3),
            }
        )
    return colors


def extract_visual_features(image_path: str | None) -> dict:
    """Extract CV features (dHash, HSV histogram, dominant colors, edge density)."""
    if not image_path or not os.path.exists(image_path):
        return {"has_image": False}

    img = cv2.imread(image_path)
    if img is None:
        return {"has_image": False}

    h, w = img.shape[:2]
    aspect_ratio = round(w / max(h, 1), 3)
    work = cv2.resize(img, (256, 256), interpolation=cv2.INTER_AREA)

    # Center crop (65%) focuses on subject rather than desk/floor margins
    m = 44
    center = work[m : 256 - m, m : 256 - m]

    gray = cv2.cvtColor(work, cv2.COLOR_BGR2GRAY)
    dhash = _compute_dhash(gray)

    hsv = cv2.cvtColor(center, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1, 2], None, [8, 8, 4], [0, 180, 0, 256, 0, 256])
    cv2.normalize(hist, hist, alpha=0, beta=1, norm_type=cv2.NORM_MINMAX)
    hist_list = [round(float(x), 5) for x in hist.flatten()]

    edges = cv2.Canny(gray, 80, 180)
    edge_density = round(float(np.count_nonzero(edges)) / float(edges.size), 4)

    dominant_colors = _extract_dominant_colors(center, k=3)

    return {
        "has_image": True,
        "width": int(w),
        "height": int(h),
        "aspect_ratio": aspect_ratio,
        "dhash": dhash,
        "hsv_hist": hist_list,
        "edge_density": edge_density,
        "dominant_colors": dominant_colors,
    }


def _palette_similarity(colors_a: list[dict], colors_b: list[dict]) -> float:
    if not colors_a or not colors_b:
        return 0.0
    max_dist = math.sqrt(3 * (255 ** 2))
    sims = []
    for ca in colors_a[:2]:
        ra = ca["rgb"]
        best = 0.0
        for cb in colors_b[:2]:
            rb = cb["rgb"]
            dist = math.sqrt((ra[0] - rb[0]) ** 2 + (ra[1] - rb[1]) ** 2 + (ra[2] - rb[2]) ** 2)
            best = max(best, 1.0 - dist / max_dist)
        sims.append(best)
    return sum(sims) / len(sims)


def _orb_similarity(img_path_a: str, img_path_b: str) -> tuple[float, int]:
    if not img_path_a or not img_path_b:
        return 0.0, 0
    if not (os.path.exists(img_path_a) and os.path.exists(img_path_b)):
        return 0.0, 0

    img1 = cv2.imread(img_path_a, cv2.IMREAD_GRAYSCALE)
    img2 = cv2.imread(img_path_b, cv2.IMREAD_GRAYSCALE)
    if img1 is None or img2 is None:
        return 0.0, 0

    img1 = cv2.resize(img1, (320, 320))
    img2 = cv2.resize(img2, (320, 320))

    orb = cv2.ORB_create(nfeatures=400)
    kp1, des1 = orb.detectAndCompute(img1, None)
    kp2, des2 = orb.detectAndCompute(img2, None)
    if des1 is None or des2 is None or len(kp1) < 4 or len(kp2) < 4:
        return 0.0, 0

    bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    matches = bf.match(des1, des2)
    matches = sorted(matches, key=lambda x: x.distance)
    good = [m for m in matches if m.distance <= 52]
    denom = max(min(len(kp1), len(kp2)), 1)
    ratio = min(1.0, (len(good) / denom) * 2.2)
    return round(ratio, 4), len(good)


def compare_images(
    img_path_a: str | None,
    feat_a: dict | None,
    img_path_b: str | None,
    feat_b: dict | None,
) -> dict:
    """Compare two item images using HSV histogram, ORB keypoints, dHash & color palette."""
    has_a = bool(feat_a and feat_a.get("has_image"))
    has_b = bool(feat_b and feat_b.get("has_image"))

    if not has_a or not has_b:
        return {
            "score": 0.42 if (has_a or has_b) else 0.30,
            "hsv_similarity": 0.0,
            "dhash_similarity": 0.0,
            "palette_similarity": 0.0,
            "orb_similarity": 0.0,
            "good_keypoints": 0,
            "note": "One or both items lack photo evidence; partial visual fallback applied.",
        }

    h_a = np.array(feat_a["hsv_hist"], dtype=np.float32)
    h_b = np.array(feat_b["hsv_hist"], dtype=np.float32)
    correl = float(cv2.compareHist(h_a, h_b, cv2.HISTCMP_CORREL))
    hsv_sim = max(0.0, min(1.0, (correl + 1.0) / 2.0))

    dhash_sim = _dhash_similarity(feat_a.get("dhash", ""), feat_b.get("dhash", ""))
    palette_sim = _palette_similarity(
        feat_a.get("dominant_colors", []), feat_b.get("dominant_colors", [])
    )
    orb_sim, good_kps = _orb_similarity(img_path_a or "", img_path_b or "")

    # Edge density closeness
    ed_a = float(feat_a.get("edge_density", 0.1))
    ed_b = float(feat_b.get("edge_density", 0.1))
    edge_sim = max(0.0, 1.0 - abs(ed_a - ed_b) * 4.0)

    combined = (
        0.34 * hsv_sim
        + 0.28 * orb_sim
        + 0.22 * palette_sim
        + 0.10 * dhash_sim
        + 0.06 * edge_sim
    )
    combined = max(0.0, min(1.0, combined))

    return {
        "score": round(combined, 4),
        "hsv_similarity": round(hsv_sim, 4),
        "dhash_similarity": round(dhash_sim, 4),
        "palette_similarity": round(palette_sim, 4),
        "orb_similarity": round(orb_sim, 4),
        "good_keypoints": int(good_kps),
        "note": (
            f"HSV color match {round(hsv_sim*100)}%, "
            f"ORB structural keypoints matched: {good_kps}, "
            f"Dominant palette alignment {round(palette_sim*100)}%."
        ),
    }


def generate_match_proof_image(
    img_path_a: str | None,
    img_path_b: str | None,
    out_path: str,
    visual_score_pct: float,
) -> str:
    """Create a side-by-side OpenCV forensic visual proof image with matched keypoints."""
    if not img_path_a or not img_path_b:
        return ""
    if not (os.path.exists(img_path_a) and os.path.exists(img_path_b)):
        return ""

    im1 = cv2.imread(img_path_a)
    im2 = cv2.imread(img_path_b)
    if im1 is None or im2 is None:
        return ""

    size = (320, 260)
    im1_r = cv2.resize(im1, size)
    im2_r = cv2.resize(im2, size)
    g1 = cv2.cvtColor(im1_r, cv2.COLOR_BGR2GRAY)
    g2 = cv2.cvtColor(im2_r, cv2.COLOR_BGR2GRAY)

    orb = cv2.ORB_create(nfeatures=250)
    kp1, des1 = orb.detectAndCompute(g1, None)
    kp2, des2 = orb.detectAndCompute(g2, None)

    good_matches = []
    if des1 is not None and des2 is not None and len(kp1) >= 2 and len(kp2) >= 2:
        bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        matches = sorted(bf.match(des1, des2), key=lambda m: m.distance)
        good_matches = [m for m in matches if m.distance <= 55][:24]

    if good_matches:
        canvas = cv2.drawMatches(
            im1_r,
            kp1,
            im2_r,
            kp2,
            good_matches,
            None,
            matchColor=(248, 189, 56),  # Cyan/Sky in BGR
            singlePointColor=(120, 130, 145),
            flags=cv2.DrawMatchesFlags_NOT_DRAW_SINGLE_POINTS,
        )
    else:
        canvas = np.hstack([im1_r, im2_r])

    # Add sleek forensic header & footer bar
    h, w = canvas.shape[:2]
    header = np.full((34, w, 3), (27, 16, 11), dtype=np.uint8)
    footer = np.full((32, w, 3), (27, 16, 11), dtype=np.uint8)

    cv2.putText(header, "LOST EVIDENCE", (14, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (148, 163, 255), 1, cv2.LINE_AA)
    cv2.putText(header, "FOUND EVIDENCE", (w // 2 + 14, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (248, 189, 56), 1, cv2.LINE_AA)

    label = f"CV FORENSIC PROOF  |  ORB Keypoints: {len(good_matches)}  |  Visual Match: {visual_score_pct:.0f}%"
    cv2.putText(footer, label, (14, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (180, 240, 200), 1, cv2.LINE_AA)

    final_img = np.vstack([header, canvas, footer])
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    cv2.imwrite(out_path, final_img)
    return out_path
