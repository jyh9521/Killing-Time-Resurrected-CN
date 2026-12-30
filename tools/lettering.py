"""Hand-drawn title characters, kept as brush paths, and font lettering.

Each glyph lives on a 100 x 100 square. A stroke is a list of (x, y, width)
points joined by a smooth curve; 'L' strokes keep their corners.
"""
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# wedge heads, long pointed tails: the manner of the game's own title
TITLE = {
    '杀': [
        ('C', (74, 1, 15), (57, 19, 9), (22, 41, 1)),
        ('C', (22, 6, 3), (46, 20, 8), (84, 41, 13)),
        ('C', (5, 53, 14), (50, 51, 9), (99, 44, 1)),
        ('C', (49, 36, 15), (50, 66, 10), (47, 101, 1)),
        ('C', (34, 61, 12), (24, 76, 7), (8, 92, 1)),
        ('C', (62, 60, 5), (74, 74, 9), (91, 87, 13)),
    ],
    '戮': [
        ('L', (2, 8, 9), (24, 6, 8), (23, 36, 7), (15, 33, 1)),
        ('C', (7, 16, 7), (14, 22, 2)),
        ('C', (2, 37, 7), (19, 25, 1)),
        ('L', (31, 7, 9), (55, 4, 8), (53, 36, 7), (44, 32, 1)),
        ('C', (36, 15, 7), (43, 21, 2)),
        ('C', (31, 36, 7), (48, 24, 1)),
        ('C', (32, 38, 9), (21, 52, 6), (0, 64, 1)),
        ('C', (30, 41, 3), (42, 50, 7), (56, 57, 9)),
        ('C', (36, 54, 8), (25, 65, 5), (8, 72, 1)),
        ('C', (43, 63, 8), (28, 78, 5), (5, 87, 1)),
        ('C', (51, 73, 9), (33, 91, 6), (4, 102, 1)),
        ('C', (59, 36, 10), (78, 33, 7), (102, 25, 1)),
        ('C', (69, 0, 13), (71, 32, 10), (78, 68, 9), (93, 97, 9)),
        ('C', (93, 97, 9), (99, 88, 5), (99, 75, 1)),
        ('C', (92, 42, 11), (80, 66, 7), (55, 92, 1)),
        ('C', (80, 4, 4), (89, 11, 9), (95, 18, 10)),
    ],
    '时': [
        ('C', (8, 14, 13), (9, 50, 9), (7, 95, 2)),
        ('L', (8, 17, 10), (39, 14, 10), (37, 86, 8)),
        ('C', (10, 48, 8), (38, 46, 6)),
        ('C', (8, 81, 8), (38, 79, 7)),
        ('C', (45, 36, 13), (72, 33, 9), (102, 26, 1)),
        ('C', (78, 0, 15), (80, 40, 11), (78, 90, 9)),
        ('C', (79, 95, 10), (71, 91, 7), (59, 80, 1)),
        ('C', (50, 48, 4), (57, 58, 9), (62, 70, 11)),
    ],
    '刻': [
        ('C', (24, -3, 4), (31, 3, 9), (37, 11, 11)),
        ('C', (0, 24, 13), (32, 21, 9), (67, 14, 1)),
        ('C', (32, 23, 10), (23, 35, 7), (8, 46, 4)),
        ('C', (7, 46, 8), (24, 45, 6), (43, 39, 7)),
        ('C', (54, 31, 12), (36, 57, 8), (1, 77, 1)),
        ('C', (57, 52, 12), (38, 80, 8), (0, 102, 1)),
        ('C', (36, 73, 4), (49, 82, 9), (61, 94, 12)),
        ('C', (74, 18, 12), (75, 42, 9), (73, 70, 2)),
        ('C', (92, -2, 15), (94, 45, 11), (92, 90, 9)),
        ('C', (93, 96, 10), (85, 92, 7), (71, 81, 1)),
    ],
    '重': [
        ('C', (80, 1, 9), (55, 9, 7), (20, 13, 1)),
        ('C', (3, 27, 9), (50, 25, 6), (99, 20, 1)),
        ('C', (21, 35, 9), (23, 50, 7), (25, 68, 4)),
        ('L', (22, 38, 7), (79, 34, 8), (74, 67, 5)),
        ('C', (25, 52, 6), (74, 49, 5)),
        ('C', (25, 66, 6), (74, 63, 5)),
        ('C', (50, 10, 9), (51, 50, 7), (50, 93, 6)),
        ('C', (14, 80, 8), (50, 78, 6), (89, 74, 1)),
        ('C', (0, 97, 9), (50, 94, 7), (103, 88, 1)),
    ],
    '生': [
        ('C', (29, 4, 10), (21, 25, 7), (2, 46, 1)),
        ('C', (19, 30, 9), (55, 28, 7), (92, 21, 1)),
        ('C', (50, -3, 11), (52, 45, 8), (51, 93, 7)),
        ('C', (18, 61, 9), (55, 59, 7), (89, 53, 1)),
        ('C', (0, 95, 10), (50, 92, 8), (103, 85, 1)),
    ],
}
SCALE = 4                                          # supersampling


def _curve(points):
    p = np.array(points, float)
    p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    t = np.linspace(0, 1, 24, endpoint=False)[:, None]
    out = []
    for a, b, c, d in zip(p, p[1:], p[2:], p[3:]):
        out.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2
                         + (3 * b - a - 3 * c + d) * t ** 3))
    return np.vstack(out + [p[-2:-1]])


def _ribbon(points):
    p = np.array(points, float)
    d = np.gradient(p[:, :2], axis=0)
    d /= np.maximum(np.hypot(*d.T), 1e-6)[:, None]
    normal = np.stack([-d[:, 1], d[:, 0]], 1) * np.maximum(p[:, 2:], .4) / 2
    left, right = p[:, :2] + normal, p[:, :2] - normal
    # cut the head at an angle, as a broad pen does
    left[0] -= d[0] * p[0, 2] * .28
    right[0] += d[0] * p[0, 2] * .12
    return np.vstack([left, right[::-1]])


def drawn(size, placed, weight=1.0):
    """Coverage mask (h, w) in 0..1. `placed` is [(char, x, y, w, h), ...]."""
    w, h = size
    mask = np.zeros((h * SCALE, w * SCALE), np.uint8)
    for char, x, y, gw, gh in placed:
        def put(poly):
            q = (np.array([x, y]) + poly * [gw / 100, gh / 100]) * SCALE
            cv2.fillPoly(mask, [np.rint(q * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)
        for kind, *points in TITLE[char]:
            points = [(a, b, c * (weight if c > 2 else 1)) for a, b, c in points]
            if kind == 'C':
                put(_ribbon(_curve(points)))
                continue
            for a, b in zip(points, points[1:]):
                put(_ribbon(np.linspace(a, b, 12)))
            for a, b, c in points[1:-1]:            # solid corners
                put(np.array([a, b]) + np.array([[-1, -1], [1.15, -1.1], [1, 1], [-1, 1]]) * c / 2)
    return cv2.resize(mask, (w, h), interpolation=cv2.INTER_AREA) / 255.0


def typeset(size, text, font, box, spacing=0.0, vertical=False, variation=None, stretch=1.0):
    """Fit `text` into box (x0, y0, x1, y1) and return its coverage mask."""
    w, h = size
    x0, y0, x1, y1 = (v * SCALE for v in box)
    big = ImageFont.truetype(str(font), 256)
    if variation:
        big.set_variation_by_axes([variation])
    cells = []
    for ch in text:
        l, t, r, b = big.getbbox(ch)
        im = Image.new('L', (r - l + 8, b - t + 8))
        ImageDraw.Draw(im).text((4 - l, 4 - t), ch, 255, big)
        cells.append((im, l, t, big.getlength(ch)))
    gap = 256 * spacing
    if vertical:
        full = Image.new('L', (int(max(c[3] for c in cells)) + 16, int(len(cells) * (256 + gap)) + 64))
        for i, (im, l, t, _) in enumerate(cells):
            full.paste(im, (max(0, l + 4), int(i * (256 + gap)) + max(0, t)), im)
    else:
        full = Image.new('L', (int(sum(c[3] + gap for c in cells)) + 64, 420))
        x = 8
        for im, l, t, adv in cells:
            full.paste(im, (max(0, int(x + l)), max(0, t)), im)
            x += adv + gap
    full = full.crop(full.getbbox())
    fw, fh = full.width * stretch, full.height
    s = min((x1 - x0) / fw, (y1 - y0) / fh)
    tw, th = max(1, round(fw * s)), max(1, round(fh * s))
    out = Image.new('L', (w * SCALE, h * SCALE))
    out.paste(full.resize((tw, th), Image.LANCZOS),
              (round((x0 + x1 - tw) / 2), round((y0 + y1 - th) / 2)))
    return np.asarray(out.resize((w, h), Image.BOX), float) / 255


def warp(mask, source, target):
    """Move a mask by the perspective map that sends 4 source points to 4 targets."""
    m = cv2.getPerspectiveTransform(np.float32(source), np.float32(target))
    return np.clip(cv2.warpPerspective(mask.astype(np.float32), m, mask.shape[::-1],
                                       flags=cv2.INTER_CUBIC), 0, 1)
