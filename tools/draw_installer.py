"""Draw the window of the installer: moving rings, a clock that runs wild, two vessels and a panel of old gold.

Everything here is drawn from scratch; no picture of the game is used. The places
of the controls come from src/installer/resource.h. Pictures are twice the size of
the window at 96 dpi and the installer brings them to the size it needs.
"""
import math
import re
import sys
from pathlib import Path

import cv2
import numpy as np
from fontTools import subset
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

import images
import lettering as L
from images import blur, over

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / 'src' / 'installer'
K = 2                                   # size of the pictures against the window
FACE = 'LXGWMarkerGothic-Regular.ttf'   # the same letters as in the menus of the game
INK = (14, 9, 20)


def places():
    text = (SOURCE / 'resource.h').read_text('utf-8')
    found = {m[1]: [int(v) * K for v in m[2].split(',')] for m in re.finditer(r'#define R_(\w+) ([\d, ]+)', text)}
    return found, *(int(re.search(rf'#define {n} (\d+)', text)[1]) for n in ('FRAMES', 'IDR_FRAME'))


def grid(w, h):
    return np.meshgrid(np.arange(w, dtype=np.float64) + .5, np.arange(h, dtype=np.float64) + .5)


def cloud(w, h, seed, scale):
    """Soft noise from 0 to 1 with details of several sizes."""
    rng, total = np.random.default_rng(seed), np.zeros((h, w))
    for octave in range(4):
        step = scale / 2 ** octave
        small = rng.random((max(2, int(h / step) + 2), max(2, int(w / step) + 2)))
        total += cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC) / 2 ** octave
    total -= total.min()
    return total / total.max()


def ramp(t, stops):
    """Colours along t; stops are (place, colour)."""
    at = [s[0] for s in stops]
    return np.stack([np.interp(t, at, [s[1][c] for s in stops]) for c in range(3)], -1)


def shape(w, h, points, up=4):
    im = Image.new('L', (w * up, h * up))
    ImageDraw.Draw(im).polygon([(x * up, y * up) for x, y in points], fill=255)
    return np.asarray(im.resize((w, h), Image.BOX), float) / 255


def smooth(points, steps=12):
    """A closed curve through the points."""
    p, out = np.array(points, float), []
    for i in range(len(p)):
        a, b, c, d = p[i - 1], p[i], p[(i + 1) % len(p)], p[(i + 2) % len(p)]
        for t in np.arange(steps) / steps:
            out.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
    return [tuple(v) for v in out]


def relief(mask, depth, light=(-.55, -.7)):
    """Light and shadow of a rounded body with this outline, about -1 to 1."""
    high = np.sqrt(np.clip(cv2.distanceTransform((mask > .5).astype(np.uint8), cv2.DIST_L2, 5) / depth, 0, 1))
    high = blur(high, depth / 5)
    gy, gx = np.gradient(high)
    return np.clip((gx * light[0] + gy * light[1]) * -depth * .9, -1, 1) * -1


def gold(mask, depth, tint=(226, 160, 44)):
    s = relief(mask, depth)
    base = np.array(tint, float)
    return np.clip(base * (.62 + .5 * s)[..., None] + np.clip(s - .45, 0, 1)[..., None] * (190, 170, 90), 0, 255)


# ---- the scene

def rings(w, h, cx, cy, phase):
    """Bands that run outwards; a whole step of the phase looks like none."""
    x, y = grid(w, h)
    dx, dy = x - cx, (y - cy) * 1.04
    r, a = np.hypot(dx, dy), np.arctan2(dy, dx)
    wave = r + 7 * np.sin(a * 5 + .6) + 5 * np.sin(a * 9 - 1)
    band = (wave / 118 - phase) % 1
    edge = np.clip(np.minimum(band, np.abs(band - .5)) * 118 / 2.2, 0, 1)
    edge = np.minimum(edge, np.clip((1 - band) * 118 / 2.2, 0, 1))
    warm = ramp(np.clip(r / 900, 0, 1), [(0, (255, 176, 40)), (.35, (242, 112, 22)), (.7, (196, 44, 20)), (1, (110, 16, 30))])
    cold = ramp(np.clip(r / 900, 0, 1), [(0, (40, 24, 30)), (.4, (16, 28, 34)), (1, (8, 34, 40))])
    lit = .86 + .14 * np.cos((band * 2 % 1 - .5) * 2)
    out = np.where((band < .5)[..., None], warm * lit[..., None], cold)
    return out * (.55 + .45 * edge)[..., None]


def dial(w, h, cx, cy, radius):
    """The face of the clock with its rim and numerals: colour and cover."""
    x, y = grid(w, h)
    r = np.hypot(x - cx, y - cy)
    cover = np.clip(radius - r + .5, 0, 1)
    old = cloud(w, h, 5, 90)
    face = ramp(np.clip(r / radius, 0, 1), [(0, (222, 206, 142)), (.6, (176, 158, 84)), (.86, (116, 100, 40)), (1, (70, 58, 22))])
    face *= (.74 + .36 * old)[..., None]
    for inner, outer in ((.985, .865), (.60, .585)):
        band = np.clip(np.minimum(radius * inner - r, r - radius * outer) + .5, 0, 1)
        t = (r / radius - outer) / (inner - outer)
        metal = ramp(np.clip(t, 0, 1), [(0, (96, 62, 12)), (.25, (250, 214, 110)), (.5, (200, 138, 36)), (.8, (112, 70, 14)), (1, (50, 28, 8))])
        face = over(face, band, metal)
    im = Image.new('L', (w, h))
    d = ImageDraw.Draw(im)
    for i in range(60):
        a = i * math.tau / 60
        a0, a1 = radius * (.80 if i % 5 else .77), radius * .85
        d.line([cx + math.sin(a) * a0, cy - math.cos(a) * a0, cx + math.sin(a) * a1, cy - math.cos(a) * a1], fill=255, width=3 if i % 5 else 8)
    for i, text in enumerate(('XII', 'I', 'II', 'III', 'IIII', 'V', 'VI', 'VII', 'VIII', 'IX', 'X', 'XI')):
        cell = Image.new('L', (160, 120))
        c = ImageDraw.Draw(cell)
        wide = {'I': 15, 'V': 34, 'X': 34}
        at = 80 - sum(wide[t] for t in text) / 2
        for t in text:                              # numerals of straight strokes
            x0, x1 = at + 3, at + wide[t] - 3
            if t == 'I':
                c.line([(at + 7.5, 32), (at + 7.5, 88)], fill=255, width=8)
            elif t == 'V':
                c.line([(x0, 32), (at + 17, 88)], fill=255, width=9)
                c.line([(x1, 32), (at + 17, 88)], fill=255, width=4)
            else:
                c.line([(x0, 32), (x1, 88)], fill=255, width=9)
                c.line([(x1, 32), (x0, 88)], fill=255, width=4)
            c.line([(x0 - 2, 32), (x1 + 2, 32)], fill=255, width=4)
            if t != 'V':
                c.line([(x0 - 2, 88), (x1 + 2, 88)], fill=255, width=4)
            at += wide[t]
        a = i * 30
        cell = cell.rotate(-a, Image.BICUBIC, expand=True)
        q = math.radians(a)
        px, py = cx + math.sin(q) * radius * .69, cy - math.cos(q) * radius * .69
        im.paste(255, (round(px - cell.width / 2), round(py - cell.height / 2)), cell)
    return over(face, np.asarray(im, float) / 255 * .9, (34, 20, 14)), cover


def hand(w, h, cx, cy, turn, length, wide):
    """One hand of the clock, a blade with a bulge."""
    a = turn * math.tau
    along, side = np.array([math.sin(a), -math.cos(a)]), np.array([math.cos(a), math.sin(a)])
    outline = [(-.2, .5), (-.24, 0), (-.2, -.5), (0, -.6), (.5, -.5), (.62, -1.5), (.74, -.6), (1, 0), (.74, .6), (.62, 1.5), (.5, .5), (0, .6)]
    return shape(w, h, [tuple(np.array([cx, cy]) + along * u * length + side * v * wide) for u, v in outline], 2)


def vessel(hue, seed):
    """A glowing jar between two wings of gold. Returns colour and cover, 420 x 560."""
    w, h = 420, 560
    x, y = grid(w, h)
    colour, cover = np.zeros((h, w, 3)), np.zeros((h, w))

    def lay(mask, paint):
        nonlocal colour, cover
        rim = np.clip(blur(images.grow(mask > .5, 4).astype(float), 1), 0, 1)
        colour = over(over(colour, rim, INK), mask, paint)
        cover = np.maximum(cover, rim)

    left = smooth([(150, 236), (112, 210), (78, 140), (34, 44), (30, 120), (8, 190), (34, 222), (18, 290), (50, 306), (46, 366),
                   (84, 362), (96, 412), (128, 380), (150, 330)], 10)
    for flip in (False, True):
        wing = shape(w, h, [(w - px, py) if flip else (px, py) for px, py in left], 3)
        paint = gold(wing, 26, (214, 140, 34))
        ribs = np.zeros((h, w))
        for ex, ey in ((34, 60), (14, 190), (24, 288), (52, 362), (96, 406)):
            im = Image.new('L', (w, h))
            line = [(150 + (ex - 150) * t, 262 + (ey - 262) * t - 34 * math.sin(t * math.pi)) for t in np.linspace(0, 1, 24)]
            ImageDraw.Draw(im).line([(w - a, b) if flip else (a, b) for a, b in line], fill=255, width=5, joint='curve')
            ribs = np.maximum(ribs, np.asarray(im, float) / 255)
        ribs = blur(ribs, .8)
        paint = over(paint, np.roll(ribs, 4, 0) * .6, (70, 30, 6))
        lay(wing, over(paint, ribs * .85, (255, 222, 120)))

    half = np.interp(y, [70, 100, 150, 220, 300, 380, 450, 510, 540], [0, 78, 96, 104, 100, 86, 62, 30, 0])
    body = np.clip(half - np.abs(x - 210), 0, 1)
    u = np.clip((x - 210) / np.maximum(half, 1), -1, 1)
    plasma = np.abs(cloud(w, h, seed, 110) - .5) * 2
    veins = np.clip(1 - plasma * 5, 0, 1)
    deep, main, bright = (np.array(c, float) for c in hue)
    jar = deep * (1 - .5 * u ** 2)[..., None] + (main - deep) * (np.clip(1.15 - np.abs(u), 0, 1) * (.55 + .6 * cloud(w, h, seed + 1, 70)))[..., None]
    jar = over(np.clip(jar, 0, 255), blur(veins, 2.5) * .8, bright)
    jar = over(jar, veins ** 2 * .9, (255, 255, 245))
    shine = np.exp(-((u + .55) / .13) ** 2) * np.clip((y - 110) / 60, 0, 1) * np.clip((420 - y) / 160, 0, 1)
    lay(body, over(jar, shine * .75, (255, 255, 255)))

    lid = shape(w, h, smooth([(128, 104), (140, 58), (176, 66), (196, 26), (210, 12), (224, 26), (244, 66), (280, 58), (292, 104), (210, 122)], 8), 3)
    lay(lid, gold(lid, 20))
    bend = 16 * np.sqrt(np.clip(1 - ((x - 210) / 112) ** 2, 0, 1))
    band = np.clip(np.minimum(y - 196 - bend, 268 + bend - y), 0, 1) * np.clip(112 - np.abs(x - 210), 0, 1)
    metal = gold(band, 22) * (1.1 - .55 * ((x - 210) / 112) ** 2)[..., None]
    lay(band, np.clip(metal, 0, 255))
    return colour, cover


def place(scene, colour, cover, x, y, width, turn=0.0, flip=False, glow=None):
    """Put a drawn thing into the scene, its middle at x, y."""
    h, w = cover.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), turn, width / w)
    if flip:
        m = m @ np.array([[-1, 0, w], [0, 1, 0], [0, 0, 1.]])
    m[:, 2] += x - w / 2, y - h / 2
    size = scene.shape[1], scene.shape[0]
    a = cv2.warpAffine(cover, m, size, flags=cv2.INTER_AREA)
    c = cv2.warpAffine(colour * cover[..., None], m, size, flags=cv2.INTER_AREA) / np.maximum(a, 1e-3)[..., None]
    if glow is not None:
        halo = np.clip(blur(a, 46) * 1.25, 0, 1)
        scene = scene + (255 - scene) * (halo[..., None] * np.array(glow) / 255) * .8
    return over(scene, np.clip(a, 0, 1), np.clip(c, 0, 255))


def smoke(w, h):
    """Green mist over the lower edge: colour and cover."""
    x, y = grid(w, h)
    n, fine = cloud(w, h, 21, 330), cloud(w, h, 22, 120)
    top = h - 128 - 110 * n - 90 * (np.abs(x - w / 2) / (w / 2)) ** 2
    cover = np.clip((y - top) / 110, 0, 1) ** 1.3 * (.62 + .38 * fine)
    colour = ramp(np.clip(fine * .9 + .25 * (h - y) / h, 0, 1), [(0, (10, 40, 44)), (.45, (26, 104, 92)), (.8, (104, 170, 132)), (1, (196, 168, 168))])
    return colour, cover


def type_mask(w, h, text, face, size, cx, cy, spread=0):
    im = Image.new('L', (w, h))
    d, font = ImageDraw.Draw(im), ImageFont.truetype(str(face), size)
    wide = [d.textlength(c, font) + spread for c in text]
    x = cx - (sum(wide) - spread) / 2
    for c, step in zip(text, wide):
        d.text((x, cy), c, font=font, fill=255, anchor='lm')
        x += step
    return np.asarray(im, float) / 255


def scene(w, h, face, count):
    """All frames of the upper part."""
    cx, cy, radius = w / 2, 330, 352
    clock, clock_cover = dial(w, h, cx, cy, radius)
    mist, mist_cover = smoke(w, h)
    amber = vessel(((120, 30, 4), (255, 120, 16), (255, 226, 110)), 31)
    violet = vessel(((46, 8, 110), (168, 52, 255), (240, 190, 255)), 37)
    size, low = 272, 96
    marks = L.drawn((w, h), [(c, cx - 2 * size + i * size + 4, low, size - 14, 318) for i, c in enumerate('杀戮时刻')], 1.0)
    small = L.drawn((w, h), [('重', cx - 176, 424, 160, 132), ('生', cx + 20, 424, 160, 132)], 1.25)
    label = type_mask(w, h, '简体中文汉化补丁', face, 52, cx, 614, 10)
    x, y = grid(w, h)
    dim = np.clip(1.12 - .62 * (np.hypot((x - cx) / (w / 2), (y - cy) / h) ** 2), .3, 1)[..., None]
    depth = cv2.distanceTransform((small > .5).astype(np.uint8), cv2.DIST_L2, 5)
    paint = np.array([222, 224, 104]) * (.68 + .32 * np.clip(depth / 5, 0, 1))[..., None]
    for i in range(count):
        t = i / count
        out = rings(w, h, cx, cy, t)
        out = over(out, blur(clock_cover, 22) * .7, INK)
        out = over(out, clock_cover, clock)
        for turn, length, wide in ((-t + .18, 196, 17), (t + .03, 276, 13)):
            blade = hand(w, h, cx, cy, turn, length, wide)
            out = over(out, np.roll(blur(blade, 5), (9, 7), (0, 1)) * .55, INK)
            out = over(out, images.grow(blade > .5, 3).astype(float), INK)
            out = over(out, blade, (150, 24, 20))
        out *= dim
        sway = math.sin(t * math.tau)
        for (colour, cover), side, glow in ((amber, -1, (255, 130, 20)), (violet, 1, (170, 60, 255))):
            out = place(out, colour, cover, cx + side * 664, 322 + 7 * sway * side, 342, side * -7, side > 0, glow)
        out = over(out, mist_cover * .92, mist)
        out = over(out, blur(images.grow(marks > .5, 30), 20) * .66, INK)
        out = images.Pictures.neon(None, out, marks, 1.0)
        ring = images.grow(small > .5, 5).astype(float)
        out = over(out, blur(images.grow(small > .5, 12), 7) * .85, (6, 20, 18))
        out = over(out, blur(ring, .8), (22, 38, 14))
        out = over(out, small, paint)
        out = over(out, blur(images.grow(label > .5, 9), 6) * .8, INK)
        out = over(out, blur(images.grow(label > .5, 3), .8), INK)
        out = over(out, label, ramp(np.clip((y - 588) / 52, 0, 1), [(0, (255, 232, 130)), (1, (255, 150, 40))]))
        yield Image.fromarray(np.rint(np.clip(out, 0, 255)).astype(np.uint8))


# ---- the panel

def stripes(w, h, seed=3):
    """Violet and black, torn like the fur of a tiger."""
    x, y = grid(w, h)
    bend = cloud(w, h, seed, 150) * 120 + cloud(w, h, seed + 1, 50) * 30
    wave = np.sin((x * .85 + y * .5 + bend) / 9.5) + .55 * (cloud(w, h, seed + 2, 60) - .5)
    t = np.clip(wave * 2.4 + .5, 0, 1)
    violet = ramp(np.clip(y / h, 0, 1), [(0, (146, 50, 240)), (1, (84, 18, 170))])
    return over(np.full((h, w, 3), (16., 6., 30.)), t, violet)


def metal(w, h, seed=11):
    """Old gold with a green tinge."""
    old, grain = cloud(w, h, seed, 260), np.random.default_rng(seed).normal(0, 1, (h, w))
    out = ramp(old, [(0, (62, 54, 16)), (.5, (104, 92, 30)), (1, (146, 130, 52))])
    return np.clip(out + blur(grain, .8)[..., None] * 7, 0, 255)


def box(w, h, rect, corner):
    im = Image.new('L', (w, h))
    x0, y0, x1, y1 = rect
    ImageDraw.Draw(im).rounded_rectangle([x0, y0, x1 - 1, y1 - 1], corner, fill=255)
    return np.asarray(im, float) / 255


def raised(out, mask, size, strength=1.0):
    """Light on the upper and left edge of the mask, shadow on the others."""
    s = blur(mask, size)
    gy, gx = np.gradient(s)
    light = (gx * .6 + gy * .8) * size * 2.4 * strength
    out = over(out, np.clip(light, 0, 1) * .85, (255, 236, 150))
    return over(out, np.clip(-light, 0, 1) * .9, (22, 14, 4))


def panel(at, face, version):
    """The whole window; its upper part is hidden behind the scene."""
    w, h = at['WINDOW'][2:]
    top = at['SCENE'][3]
    out = metal(w, h)
    cloth = stripes(w, h)
    inner = box(w, h, (22, top + 24, w - 22, h - 22), 46)
    out = raised(out, box(w, h, (0, top - 60, w, h + 60), 0), 5)
    out = raised(out, inner, 5, -1)
    # two inlays of striped cloth, like those beside the face in the menu
    for side in (-1, 1):
        mid = w / 2 + side * (w / 2 - 30)
        drop = shape(w, h, smooth([(mid, top + 42), (mid - side * 22, top + 110), (mid - side * 10, top + 240), (mid, top + 400), (mid + side * 4, top + 200)], 10), 2)
        out = over(out, drop, cloth)
    edge = np.zeros((h, w))                     # the seam below the scene
    edge[top:top + 6] = 1
    out = over(out, edge, INK)

    x0, y0, fw, fh = at['FOLDER']               # the box around the path
    field = box(w, h, (x0 - 18, y0 - 15, x0 + fw + 18, y0 + fh + 15), 12)
    out = over(out, field, (26, 12, 40))
    out = raised(out, field, 4, -1)
    x0, y0, fw, fh = at['STATUS']               # a darker place for messages
    field = box(w, h, (x0 - 22, y0 - 10, x0 + fw + 22, y0 + fh + 10), 26)
    out = over(out, field * .62, (28, 18, 10))
    out = raised(out, field, 4, -.8)

    def words(text, size, x, y, colour):
        nonlocal out
        im = Image.new('L', (w, h))
        ImageDraw.Draw(im).text((x, y), text, font=ImageFont.truetype(str(face), size), fill=255, anchor='lm')
        m = np.asarray(im, float) / 255
        out = over(out, blur(images.grow(m > .4, 3), .8), INK)
        out = over(out, m, colour)
    words('游戏目录', 38, 76, at['FOLDER'][1] + at['FOLDER'][3] / 2, (255, 178, 70))
    words('v' + version, 30, at['BILIBILI'][0] + at['BILIBILI'][2] + 14, at['BILIBILI'][1] + at['BILIBILI'][3] / 2, (222, 200, 130))
    return Image.fromarray(np.rint(np.clip(out, 0, 255)).astype(np.uint8))


def icon(target):
    """A clock face with two red hands on striped cloth."""
    s = 512
    x, y = grid(s, s)
    out, cover = over(np.full((s, s, 3), INK, float), box(s, s, (16, 16, s - 16, s - 16), 92), stripes(s, s)), box(s, s, (4, 4, s - 4, s - 4), 104)
    r = np.hypot(x - 256, y - 256)
    out = over(out, np.clip(212 - r, 0, 1), INK)
    out = over(out, np.clip(200 - r, 0, 1), ramp(np.clip(r / 200, 0, 1), [(0, (255, 236, 160)), (.78, (226, 172, 60)), (.8, (120, 74, 14)), (.88, (255, 220, 120)), (1, (120, 70, 14))]))
    for i in range(12):
        a = i * math.tau / 12
        px, py = 256 + math.sin(a) * 128, 256 - math.cos(a) * 128
        out = over(out, np.clip((15 if i % 3 == 0 else 9) - np.hypot(x - px, y - py), 0, 1), INK)
    for turn, length, wide in ((.86, 92, 20), (.07, 140, 17)):
        blade = hand(s, s, 256, 256, turn, length, wide)
        out = over(out, images.grow(blade > .5, 6).astype(float), INK)
        out = over(out, blade, (226, 28, 20))
    out = over(out, np.clip(20 - r, 0, 1), (255, 226, 130))
    rgba = np.dstack([out, cover * 255])
    Image.fromarray(np.rint(np.clip(rgba, 0, 255)).astype(np.uint8), 'RGBA').resize((256, 256), Image.LANCZOS).save(
        target, sizes=[(n, n) for n in (16, 20, 24, 32, 48, 64, 128, 256)])


def window_font(face, target):
    """The characters of the window, under a name of its own."""
    text = ''.join((SOURCE / f).read_text('utf-8') for f in ('main.cpp', 'core.cpp', 'installer.rc')) + ''.join(map(chr, range(32, 127)))
    font = TTFont(face)
    missing = sorted({c for c in text if ord(c) > 127 and ord(c) not in font.getBestCmap()})
    if missing:
        raise SystemExit('字体缺字：' + ''.join(missing))
    cut = subset.Subsetter(subset.Options(layout_features=[], name_IDs=[], hinting=False, notdef_outline=True))
    cut.populate(text=text)
    cut.subset(font)
    for number, name in ((1, 'KTInstaller'), (2, 'Regular'), (4, 'KTInstaller'), (6, 'KTInstaller')):
        font['name'].setName(name, number, 3, 1, 0x409)
    font['OS/2'].usWeightClass, font['OS/2'].fsSelection, font['head'].macStyle = 400, 0x40, 0
    font.save(target)


def draw_all(folder, fonts, version):
    at, count, first = places()
    face = fonts / FACE
    for i, frame in enumerate(scene(*at['SCENE'][2:], face, count)):
        frame.save(folder / f'frame{i}.jpg', quality=86, subsampling=0)
    (folder / 'frames.rc').write_text(''.join(f'{first + i} RCDATA "frame{i}.jpg"\n' for i in range(count)))
    panel(at, face, version).save(folder / 'panel.jpg', quality=93, subsampling=0)
    Image.fromarray(stripes(640, 200, 8).astype(np.uint8)).save(folder / 'cloth.jpg', quality=92, subsampling=0)
    Image.fromarray(metal(640, 200, 14).astype(np.uint8)).save(folder / 'metal.jpg', quality=92, subsampling=0)
    icon(folder / 'app.ico')
    window_font(face, folder / 'ui.ttf')


if __name__ == '__main__':
    draw_all(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
