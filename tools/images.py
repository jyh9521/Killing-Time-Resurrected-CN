"""Localised pictures. Everything is computed from the player's own game files:
the lettering is taken off, the surface under it is rebuilt, and Chinese
lettering is drawn in the manner of the original.
"""
import io

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import lettering as L
from repair import grow, smooth

G, LOW = 'graphics/', 'graphics/lowres/'
HAND, BRUSH, DECO = 'LXGWMarkerGothic-Regular.ttf', 'MaShanZheng-Regular.ttf', 'ZCOOLQingKeHuangYou-Regular.ttf'
SERIF, SANS, DOTS = 'NotoSerifSC-VF.ttf', 'NotoSansSC-VF.ttf', 'FusionPixel-12px.woff'
LUMA = np.array([.299, .587, .114])
VESSELS = [(2, 19, '腿'), (3, 20, '胸'), (4, 21, '口'), (5, 22, '臂'), (6, 23, '眼'),
           (7, 24, '手'), (8, 25, '耳'), (10, 27, '背'), (11, 28, '心'), (12, 29, '鼻')]


def shift(a, dx, dy):
    return cv2.warpAffine(a, np.float32([[1, 0, dx], [0, 1, dy]]), a.shape[1::-1])


def blur(a, sigma):
    return cv2.GaussianBlur(a.astype(np.float64), (0, 0), sigma)


def noise(shape, seed, sigma=0.0):
    n = np.random.default_rng(seed).normal(0, 1, shape)
    if sigma:
        n = blur(n, sigma)
        n /= n.std()
    return n


def over(base, mask, colour):
    m = np.clip(mask, 0, 1)[..., None]
    return base * (1 - m) + np.asarray(colour, float) * m


def parts(mask, smallest):
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    return np.isin(lab, [i for i in range(1, n) if stats[i, 4] >= smallest])


def region(shape, box):
    m = np.zeros(shape, bool)
    m[box[1]:box[3], box[0]:box[2]] = True
    return m


def quad(cx, cy, w, h, angle):
    """Corners of a turned rectangle; positive angles rise to the right."""
    a = np.deg2rad(angle)
    u, v = np.array([np.cos(a), -np.sin(a)]) * w / 2, np.array([np.sin(a), np.cos(a)]) * h / 2
    c = np.array([cx, cy])
    return np.array([c - u - v, c + u - v, c + u + v, c - u + v])


class Pictures:
    def __init__(self, load, repair, fonts):
        """`load(name)` returns an RGBA float array of a picture in the base pack."""
        self.load, self.repair, self.fonts = load, repair, fonts
        self.plaque = None

    def text_on(self, shape, corners, text, font, stretch=1.0, spacing=0.0, variation=None):
        """Coverage of `text` filling a four-cornered area."""
        q = np.asarray(corners, float)
        w = (np.hypot(*(q[1] - q[0])) + np.hypot(*(q[2] - q[3]))) / 2
        h = (np.hypot(*(q[3] - q[0])) + np.hypot(*(q[2] - q[1]))) / 2
        k = 8
        flat = L.typeset((round(w * k), round(h * k)), text, self.fonts / font,
                         (0, 0, round(w * k), round(h * k)), spacing, variation=variation, stretch=stretch)
        s = 4
        x0, y0 = np.maximum(np.floor(q.min(0)).astype(int) - 2, 0)
        x1, y1 = np.minimum(np.ceil(q.max(0)).astype(int) + 3, shape[1::-1])
        m = cv2.getPerspectiveTransform(np.float32([[0, 0], [w * k, 0], [w * k, h * k], [0, h * k]]),
                                        np.float32((q - [x0, y0]) * s))
        soft = cv2.GaussianBlur(flat.astype(np.float32), (0, 0), k / s / 2)
        size = int(x1 - x0), int(y1 - y0)
        big = cv2.warpPerspective(soft, m, (size[0] * s, size[1] * s), flags=cv2.INTER_LINEAR)
        out = np.zeros(shape[:2])
        out[y0:y1, x0:x1] = np.clip(cv2.resize(big, size, interpolation=cv2.INTER_AREA), 0, 1)
        return out

    def pixels(self, shape, text, spots):
        """Dot lettering for the small copies; `spots` are top-left corners."""
        im = Image.new('1', shape[1::-1])
        font = ImageFont.truetype(str(self.fonts / DOTS), 12)
        for ch, (x, y) in zip(text, spots):
            box = font.getbbox(ch)
            ImageDraw.Draw(im).text((x - box[0], y - box[1]), ch, 1, font)
        return np.asarray(im, float)

    # ---- title -----------------------------------------------------------

    def title(self, name, sx=1.0, sy=1.0, ox=0.0, oy=0.0):
        """The glittering logo on the brass plaque. The old 4:3 picture is the
        same painting at another scale, given by the last four arguments."""
        src = self.load(name)
        rgb, (h, w) = src[..., :3], src.shape[:2]
        k = (sx + sy) / 2

        def rect(x0, y0, x1, y1):
            return (round(x0 * sx + ox), round(y0 * sy + oy), round(x1 * sx + ox), round(y1 * sy + oy))
        r, g, b = rgb.transpose(2, 0, 1)
        orange = (r - g > 70) & (r - b > 90) & (r > 120) & region((h, w), rect(672, 84, 1236, 500))
        face = grow(parts(grow(orange, 2), 900 * k * k), max(1, round(2 * k)))
        if k < .8:                                  # thin tips fall apart at this size
            face |= grow(orange & grow(face, 14), 2)
        rim = ((b > g * .75) | (rgb.max(-1) < 95)) & ~grow(face, round(7 * k))
        hole = (grow(face, round(17 * k)) & ~grow(rim, round(6 * k))) | grow(face, round(8 * k))
        if k > .8:
            bg = self.plaque = smooth(rgb, hole, rect(680, 60, 1260, 540), 4, tension=.3)
        else:
            bg = self.shrunk_plaque(rgb, hole, rim, (sx, sy, ox, oy))
        glyphs = [('杀', 722, 102, 186, 182), ('戮', 934, 94, 190, 188),
                  ('时', 792, 302, 152, 156), ('刻', 960, 308, 166, 148)]
        mask = L.drawn((w, h), [(c, x * sx + ox, y * sy + oy, a * sx, d * sy) for c, x, y, a, d in glyphs])
        side = cv2.dilate(mask, np.ones((3, 3)))
        for i in range(1, 6):
            side = np.maximum(side, shift(mask, -i * .9 * k, i * .55 * k))
        pool = rgb[orange]
        pool = pool[np.argsort(pool @ LUMA)]
        rank = noise((h, w), 3, .75)[mask > 0].argsort().argsort() / (mask > 0).sum()
        tex = np.zeros((h, w, 3))
        tex[mask > 0] = pool[(rank * (len(pool) - 1)).astype(int)]
        depth = cv2.distanceTransform((mask > .5).astype(np.uint8), cv2.DIST_L2, 5)
        tex *= (.72 + .28 * np.clip(depth / (4 * k), 0, 1))[..., None]
        out = bg * (1 - .3 * blur(side, 7 * k)[..., None])
        out = over(over(out, side, (14, 8, 4)), mask, tex)
        return self.done(name, src, out)

    def shrunk_plaque(self, rgb, hole, rim, place):
        """The dithered copy is too coarse to repair on its own, so its plaque
        comes from the cleaned large painting, tinted to match the pixels around."""
        if self.plaque is None:
            self.title(G + 'TitlePic_0000.png')
        (h, w), (sx, sy, ox, oy) = hole.shape, place
        soft = cv2.GaussianBlur(self.plaque.astype(np.float32), (0, 0), .45 / sx)
        plate = cv2.warpAffine(soft, np.float64([[sx, 0, ox], [0, sy, oy]]), (w, h),
                               flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        known = (~grow(hole, 1) & ~grow(rim, 3)).astype(np.float32)
        near = cv2.GaussianBlur(known, (0, 0), 14)[..., None]
        tint = cv2.GaussianBlur((rgb - plate).astype(np.float32) * known[..., None], (0, 0), 14) / np.maximum(near, 1e-4)
        ring = (known > 0) & grow(hole, 10)
        rest = (rgb - plate - tint)[ring]
        grain = np.median(np.abs(rest - np.median(rest, 0)), 0) * 1.48
        made = plate + tint + np.random.default_rng(7).normal(0, .6, (h, w, 1)) * grain
        blend = np.maximum(hole, blur(hole, 1.5))[..., None]
        return np.clip(rgb + (made - rgb) * blend, 0, 255)

    def key_art(self):
        """Red dripping logo with the green scrawl below, on the poster."""
        name = G + 'key_art.png'
        full = self.load(name)
        window = np.s_[1000:1960, 1000:2760]
        src = full[window]
        rgb, (h, w) = src[..., :3], src.shape[:2]
        r, g, b = rgb.transpose(2, 0, 1)
        red = (r > 120) & (r - g > 70) & (r - b > 50) & region((h, w), (210, 125, 1640, 590))
        red = parts(grow(red, 3), 2500)
        scrawl = (g > 110) & (g - b > 45) & region((h, w), (440, 515, 1380, 715))
        scrawl = parts(grow(scrawl, 3), 700)
        # dark drips and the green spikes belong to the lettering too
        drip = (r > 58) & (r - g > 34) & (r - b > 26) & grow(red, 46)
        drip &= region((h, w), (180, 250, 1660, 720))
        spike = (g - r > 42) & (g > 78) & grow(red, 75) & region((h, w), (180, 60, 1690, 420))
        hole = grow(red, 26) | grow(scrawl, 20) | grow(parts(drip, 12), 9) | grow(parts(spike, 20), 8)
        total, share = np.zeros_like(rgb), np.zeros((h, w, 1))
        ramp_y, ramp_x = np.arange(h), np.arange(w)
        for box, weight in (((130, 0, 1730, 960), .03), ((130, 60, 730, 660), 1), ((610, 60, 1210, 660), 1),
                            ((1090, 60, 1690, 660), 1), ((400, 400, 912, 912), 1), ((880, 400, 1392, 912), 1)):
            x0, y0, x1, y1 = box                    # overlapping passes fade into each other
            fade = np.clip(np.minimum(ramp_x - x0, x1 - ramp_x) / 100, 0, 1)[None] * np.clip(
                np.minimum(ramp_y - y0, y1 - ramp_y) / 100, 0, 1)[:, None]
            fade = (fade * weight)[..., None]
            total += self.repair.fill(rgb, hole & region((h, w), box), box) * fade
            share += fade
        bg = np.where(share > 0, total / np.maximum(share, 1e-9), rgb)
        bg = np.where(blur(hole, 2)[..., None] > .004, bg, rgb)
        x = [262, 610, 958, 1290]
        mask = L.drawn((w, h), [(c, x[i], 140, 310, 360) for i, c in enumerate('杀戮时刻')], 1.0)
        out = self.neon(bg, mask, 1.0)
        small = L.drawn((w, h), [('重', 690, 532, 205, 165), ('生', 940, 532, 205, 165)], 1.25)
        ring = grow(small > .5, 5).astype(float)
        out = over(out, blur(grow(small > .5, 9), 5) * .75, (6, 26, 20))
        out = over(out, blur(ring, .8), (24, 40, 14))
        low = np.clip((np.arange(h) - 655) / 40, 0, 1)[:, None, None]
        paint = np.array([205, 205, 95]) * (1 - low) + np.array([200, 60, 20]) * low
        depth = cv2.distanceTransform((small > .5).astype(np.uint8), cv2.DIST_L2, 5)
        paint = paint * (.7 + .3 * np.clip(depth / 5, 0, 1))[..., None]
        out = over(out, small, paint)
        result = full.copy()
        result[window][..., :3] = np.rint(np.clip(out, 0, 255))
        return {name: (full, result)}

    def neon(self, bg, mask, k):
        """Wet red paint: dark edge, bright body, white glints, green halo."""
        h, w = mask.shape
        solid = mask > .5
        depth = cv2.distanceTransform(solid.astype(np.uint8), cv2.DIST_L2, 5) / k
        out = over(bg, np.clip(blur(grow(solid, round(34 * k)), 16 * k), 0, 1) * .55, (8, 40, 38))
        out = over(out, blur(grow(solid, round(13 * k)), 3 * k), (20, 112, 92))
        out = over(out, blur(grow(solid, round(9 * k)), 1.5 * k), (10, 14, 14))
        out = over(out, np.clip(shift(blur(grow(solid, round(4 * k)), 2 * k), 7 * k, 5 * k), 0, 1), (6, 4, 6))
        lit = np.clip(depth / 11, 0, 1)[..., None]
        body = np.array([96, 4, 6]) * (1 - lit) + np.array([246, 24, 18]) * lit
        gy, gx = np.gradient(blur(depth, 2.5 * k))
        glint = np.clip(-(gx * .8 + gy * .35) * 9 - 2.2, 0, 1) * np.clip((depth - 4) / 5, 0, 1)
        broken = np.clip(blur(noise((h // 4, w // 4), 11), 5 * k) * 60 + .25, 0, 1)
        broken = cv2.resize(broken, (w, h), interpolation=cv2.INTER_LINEAR)
        body = over(body, blur(glint * broken, .8 * k), (255, 236, 226))
        return over(out, mask, body)

    def small_logo(self):
        """Folder emblem: letters shown only by their red halo."""
        name = 'vault/logo.png'
        src = self.load(name)
        h, w = src.shape[:2]
        mask = L.drawn((w, h), [('杀', 10, 8, 60, 50), ('戮', 80, 8, 60, 50),
                                ('时', 16, 65, 52, 46), ('刻', 81, 65, 58, 46)])
        solid = src[..., 3] > 200
        colour = np.median(src[solid][:, :3], 0) if solid.any() else np.array([205, 30, 30])
        halo = np.maximum(blur(grow(mask > .5, 1), 1.0), blur(grow(mask > .5, 3), 2.2) * .8)
        out = np.zeros_like(src)
        out[..., :3] = colour
        out[..., 3] = np.clip(halo * (1 - mask), 0, 1) * 255
        return {name: (src, np.rint(out))}

    def warning(self):
        """The English block of the start-up health notice."""
        name = 'gfx/warning.png'
        src = self.load(name)
        out = src.copy()
        yellow = np.array([255, 204, 51.])
        area = src[140:650, 470:1960]
        sat = area[..., 0] - area[..., 2]
        if (sat > 100).any():
            yellow = np.median(area[sat > 100][:, :3], 0)
        out[140:650, 470:1960, :3] = src[20, 20, :3]
        im = Image.new('L', (1490, 510))
        head = Image.new('L', (1490, 510))
        font = ImageFont.truetype(str(self.fonts / SANS), 50)
        font.set_variation_by_axes([400])
        ImageDraw.Draw(head).text((11, 0), '光敏性警告：', 255, font)
        lines = ['极少数人在看到特定的光线、图案或画面时可能会', '引发癫痫，即使没有癫痫或抽搐病史也不例外。', '',
                 '部分玩家在游玩过程中可能会感到眩晕。如果你', '感到头晕或恶心，请停止游戏并稍作休息。']
        for i, line in enumerate(lines):
            ImageDraw.Draw(im).text((11, 68 * (i + 1)), line, 255, font)
        for layer, colour in ((head, yellow), (im, (255, 255, 255))):
            m = np.zeros(src.shape[:2])
            m[140:650, 470:1960] = np.asarray(layer) / 255
            out[..., :3] = over(out[..., :3], m, colour)
        return {name: (src, out)}

    # ---- items -----------------------------------------------------------

    def vessels(self, names, chars, band, tall):
        """Ten vessels share one gold band, so the bare metal is taken, point by
        point, from the vessels that have no letter there or next to it."""
        pics = [self.load(n) for n in names]
        h, w = pics[0].shape[:2]
        x0, y0, x1, y1 = band
        k = tall / 14
        area = region((h, w), (round(x0 - 12 * k), round(y0 - 2 * k), round(x1 + 12 * k), round(y1 + 3 * k)))
        stack = np.stack([p[..., :3] for p in pics])
        lum = stack @ LUMA
        area &= ~grow(stack[..., 2].max(0) > 70, 1)     # leave the coloured glass below the band
        ink = [area & (np.sort(lum, 0)[-3] - v > 7) for v in lum]
        ink = [grow(parts(m, 3), 1) for m in ink]
        free = ~np.stack(ink)[..., None]
        count = free.sum(0)
        clean = np.where(count > 0, (stack * free).sum(0) / np.maximum(count, 1), stack.max(0))
        never = area & (count[..., 0] == 0)
        if never.any():
            clean = cv2.inpaint(np.uint8(np.rint(clean)), never.astype(np.uint8), 2, cv2.INPAINT_TELEA).astype(float)
        result = {}
        for name, src, ch, old in zip(names, pics, chars, ink):
            out = src.copy()
            shape = src.shape[:2]
            rgb = over(src[..., :3], np.maximum(old, blur(old, .6)) * area, clean)
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            wide = tall * (1.12 if ch in '腿胸臂眼背鼻' else 1.0)
            m = self.text_on(shape, quad(cx, cy, wide, tall, 0), ch, HAND)
            m = np.clip(m * 1.25, 0, 1)
            rgb = rgb + (np.clip(shift(m, .8, .9) - m, 0, 1) * 38)[..., None] * [1, .8, .2]
            rgb = over(rgb, m * (.95 if tall > 10 else .8), (62, 24, 6))
            out[..., :3] = np.clip(rgb, 0, 255)
            result[name] = (src, out)
        return result

    def map_headers(self, name, k=1.0):
        """'Vessels' and 'Keys' above the map: flat purple with a dark side."""
        src = self.load(name)
        out, (h, w) = src.copy(), src.shape[:2]
        unit = 4 * k
        for text, box in (('圣器', (215, 100, 545, 205)), ('钥匙', (2070, 100, 2305, 215))):
            x0, y0, x1, y1 = (round(v * k) for v in box)
            old = src[y0:y1, x0:x1, 2] > 40
            out[y0:y1, x0:x1][old, :3] = 0
            size = 88 * k
            m = self.text_on((h, w), quad((x0 + x1) / 2, (y0 + y1) / 2 - 2 * k, size * 2.1, size, 0), text, DECO)
            if k > .5:                              # the original keeps its 4 px dots
                cells = cv2.resize(m, (round(w / unit), round(h / unit)), interpolation=cv2.INTER_AREA)
                m = cv2.resize((cells > .42).astype(float), (w, h), interpolation=cv2.INTER_NEAREST)
            else:
                m = (m > .42).astype(float)
            step = max(1, round(unit))
            side = np.maximum(m, shift(m, step, step))
            side = np.maximum(side, shift(m, step, 2 * step)) if k > .5 else side
            ring = cv2.dilate(side, np.ones((2 * step + 1,) * 2))
            rgb = over(out[..., :3], ring, (38, 25, 82))
            rgb = over(over(rgb, side, (82, 0, 98)), m, (190, 0, 240))
            out[..., :3] = rgb
        return self.done(name, src, out[..., :3])

    def invitation(self, name):
        """'RSVP' in brush script on the open scroll."""
        src = self.load(name)
        h, w = src.shape[:2]
        k = w / 180
        rgb = src[..., :3]
        sheet = np.zeros((h, w), np.uint8)
        area = np.array([(33, 46), (131, 1), (153, 37), (54, 86)]) * k
        cv2.fillConvexPoly(sheet, np.rint(area).astype(np.int32), 1)
        lum = np.uint8(np.where(src[..., 3] > 0, rgb @ LUMA, 0))
        size = 5 if k < .5 else 19
        inner = ~grow(src[..., 3] < 250, 4 if k > .5 else 1)
        ink = (sheet > 0) & inner & (lum < cv2.morphologyEx(lum, cv2.MORPH_CLOSE, np.ones((size, size), np.uint8)) - 22.0)
        hole = grow(ink, 2 if k > .5 else 1) & (sheet > 0)
        if k > .5:
            box = (20, 0, 160, 110)
            bg = smooth(rgb, hole, box, 1, tension=.1)
        else:
            flat = np.uint8(np.clip(rgb, 0, 255))
            bg = cv2.inpaint(flat, hole.astype(np.uint8), 3, cv2.INPAINT_TELEA).astype(float)
        corners = np.array([(44, 42), (129, 6), (143, 41), (58, 76)]) * k
        m = self.text_on((h, w), corners, '请柬', BRUSH, spacing=.04)
        out = over(bg, np.clip(m * 1.15, 0, 1) * .95, (32, 27, 26))
        return self.done(name, src, out)

    def label(self, name, jobs):
        """Printed crate labels: text, ink colour, and the centre, size and angle
        of the old and the new writing."""
        src = self.load(name)
        rgb, (h, w) = src[..., :3].copy(), src.shape[:2]
        for job in jobs:
            old = quad(*job['old'])
            area = np.zeros((h, w), np.uint8)
            cv2.fillConvexPoly(area, np.rint(old * 16).astype(np.int32), 1, shift=4)
            lum = rgb @ LUMA
            inside = lum[area > 0]
            paper = np.percentile(inside, job.get('paper', 80))
            ink = (area > 0) & (lum < paper - job.get('gap', 14))
            hole = grow(ink, job.get('grow', 1)) & (area > 0)
            cx, cy = old.mean(0)
            half = max(32, int(np.ptp(old, 0).max() * .75))
            x0, y0 = max(0, int(cx - half)), max(0, int(cy - half))
            box = (x0, y0, min(w, x0 + 2 * half), min(h, y0 + 2 * half))
            rgb = self.repair.fill(rgb, hole, box, feather=.7, grain=False)
            m = self.text_on((h, w), quad(*job['new']), job['text'], job.get('font', HAND),
                             job.get('stretch', 1.0), job.get('spacing', 0.0))
            wear = np.clip(.86 + .16 * noise((h, w), 5, .8), .45, 1)
            m = np.clip(m * 1.2, 0, 1) * wear * job.get('strength', .92)
            rgb = over(rgb, m, job['ink'])
        return self.done(name, src, rgb)

    def handmade(self, name, job):
        """Labels written by hand. Only the ink itself is taken off, so folds and torn
        edges stay; the new writing is cut off where the paper is torn away."""
        src = self.load(name)
        rgb, (h, w) = src[..., :3], src.shape[:2]

        def shape(points):
            m = np.zeros((h, w), np.uint8)
            cv2.fillPoly(m, [np.rint(np.array(points) * 16).astype(np.int32)], 1, shift=4)
            return m > 0
        area = shape(job['area'])
        tone = rgb[..., 1] - rgb[..., 0] * job.get('red', 0) if 'red' in job else rgb @ LUMA
        around = cv2.morphologyEx(np.float32(tone), cv2.MORPH_CLOSE, np.ones((job.get('reach', 15),) * 2))
        ink = area & (blur(around, 1.5) - tone > job['gap'])
        hole = grow(parts(ink, 4), job.get('grow', 2)) & area
        for extra in job.get('spots', ()):
            hole |= shape(extra)
        ys, xs = np.where(hole)
        half = max(32, int(max(np.ptp(xs), np.ptp(ys)) * .75))
        bx, by = max(0, int(xs.mean()) - half), max(0, int(ys.mean()) - half)
        bg = self.repair.fill(rgb, hole, (bx, by, min(w, bx + 2 * half), min(h, by + 2 * half)), feather=.6, grain=False)
        s, pen = 4, job.get('pen', 'marker')
        big = np.zeros((h * s, w * s), np.float32)
        body = np.zeros_like(big)
        for i, (char, corners) in enumerate(job['write']):
            flat = L.written(char, job.get('weight', 1.0), i, job.get('shake', 1.0))
            n, e = flat.shape[0], .12 / 1.24
            m = cv2.getPerspectiveTransform(np.float32([[e, e], [1 - e, e], [1 - e, 1 - e], [e, 1 - e]]) * n,
                                            np.float32(corners) * s)
            if pen == 'hollow':                     # wet edge, thin colour in the middle
                d = n * .02
                rim = np.clip(flat - shift(flat, d, d), 0, 1) + .7 * np.clip(flat - shift(flat, -d, -d * .6), 0, 1)
                thin = job['middle'] + .22 * noise((n, n), 40 + i, n * .05)
                flat = flat * np.clip(blur(rim, n * .004) + np.clip(thin, .1, .9), 0, 1)
            body = np.maximum(body, cv2.warpPerspective(flat.astype(np.float32), m, (w * s, h * s), flags=cv2.INTER_AREA))
        # dry bristles: streaks along the writing, and a few larger gaps
        turn = np.arctan2(*np.subtract(job['write'][0][1][1], job['write'][0][1][0])[::-1])
        wear = job.get('wear', 0.0)
        if wear:
            streak = noise((h * s * 2, w * s * 2), 21)
            streak = cv2.GaussianBlur(streak, (0, 0), sigmaX=9, sigmaY=1.3)
            rot = cv2.getRotationMatrix2D((w * s, h * s), -np.rad2deg(turn), 1)
            streak = cv2.warpAffine(streak, rot, (w * s * 2, h * s * 2), borderMode=cv2.BORDER_REFLECT)
            streak = streak[h * s // 2:h * s // 2 + h * s, w * s // 2:w * s // 2 + w * s]
            patch = noise((h * s, w * s), job.get('seed', 5), 7)
            rough = streak / streak.std() * .6 + patch
            body = body * np.clip(1.25 - wear * np.clip(rough - .2, 0, None) * 1.3, .1, 1)
        m = cv2.resize(cv2.GaussianBlur(body, (0, 0), s * job.get('soft', .45)), (w, h), interpolation=cv2.INTER_AREA)
        if 'paper' in job:
            keep = shape(job['paper'])
        elif 'red' in job:                          # paper is grey, the crate is green
            keep = parts((rgb[..., 1] - rgb[..., 0] < 1) | hole, 60)
        else:
            keep = np.ones((h, w), bool)
        m = m * np.clip(blur(keep, .5) * 1.4 - .4, 0, 1)
        light = blur(bg @ LUMA, 1.0)
        light = np.clip(light / np.median(light[m > .3]), .45, 1.5)[..., None]
        out = over(bg, np.clip(m, 0, 1) * job.get('strength', .95), np.array(job['ink'], float) * light)
        return self.done(name, src, out)

    def portrait(self, name, text, k=1.0):
        """Gilt letters set into the frame above a portrait."""
        src = self.load(name)
        rgb, (h, w) = src[..., :3], src.shape[:2]
        strip = region((h, w), tuple(round(v * k) for v in (108, 21, 420, 68)))
        r, g, b = rgb.transpose(2, 0, 1)
        local = cv2.medianBlur(np.uint8(rgb @ LUMA), 31 if k == 1 else 9).astype(float)
        gold = strip & (rgb @ LUMA > local + (16 if k == 1 else 14))
        hole = grow(gold, 3 if k == 1 else 1) & strip
        if k == 1:
            bg = self.repair.fill(rgb, hole, (70, 4, 450, 66), grain=True)
        else:
            bg = cv2.inpaint(np.uint8(rgb), hole.astype(np.uint8), 2, cv2.INPAINT_TELEA).astype(float)
        n, size, gap = len(text), 37 * k, (84 if len(text) == 2 else 66) * k
        cx, cy = 262 * k, 44.5 * k
        m = np.zeros((h, w))
        for i, ch in enumerate(text):
            m = np.maximum(m, self.text_on((h, w), quad(cx + (i - (n - 1) / 2) * gap, cy, size * .98, size, 0),
                                           ch, DECO))
        if k == 1:
            out = bg * (1 - .75 * np.clip(shift(blur(m, 1.2), 1.6, 1.8), 0, 1))[..., None]
            tex = np.array([190, 104, 34]) * (1 + .10 * noise((h, w, 1), 9))
            out = over(out, m, tex)
            edge = np.clip(m - shift(m, 1.2, 1.2), 0, 1)
            out = over(out, edge * .85, (226, 172, 62))
        else:
            m = self.pixels((h, w), text, [(cx + (i - (n - 1) / 2) * gap - 5.5, 4) for i in range(n)])
            out = over(bg, m, (184, 122, 48))
        return self.done(name, src, out)

    def gravestone(self, name, blank, k=1.0):
        """'R.I.P.' becomes 安息, cut into the same stone; the blank stone in
        the game supplies the surface."""
        src, stone = self.load(name), self.load(blank)
        rgb, (h, w) = src[..., :3], src.shape[:2]
        stone = stone[..., :3]
        if k == 1:                                  # some stones are the blank moved by one pixel
            gap = np.s_[195:212, 30:160]
            moved = [np.roll(stone, (d, d), (0, 1)) for d in (0, 1)]
            stone = min(moved, key=lambda s: np.median(np.abs(s[gap] - rgb[gap])))
        x0, y0, x1, y1 = (round(v * k) for v in ((17, 88, 179, 130) if k == 1 else (15, 86, 180, 137)))
        area = blur(region((h, w), (x0, y0, x1, y1)), 1.2 * k if k == 1 else .4)
        red = rgb[..., 0] - rgb[..., 1:3].max(-1)
        blood = np.clip(blur(grow(red > 45, 1), .7) * 1.2, 0, 1) if (red > 60).sum() > 40 * k * k else 0
        base = over(rgb, area * (1 - blood), stone)
        m = np.zeros((h, w))
        for ch, cx in (('安', 65), ('息', 131)):
            m = np.maximum(m, self.text_on((h, w), quad(cx * k, 109.5 * k, 39 * k, 38 * k, 0), ch, SERIF, variation=800))
        if k < 1:
            m = self.pixels((h, w), '安息', [(9, 22), (28, 22)])
        m = np.clip(m * 1.15, 0, 1)
        cut = np.clip(m - shift(m, -1.2 * k, -1.2 * k), 0, 1)
        light = np.clip(shift(m, 1.3 * k, 1.3 * k) - m, 0, 1)
        dark = base * (.25 if k == 1 else .12) + np.array([4, 5, 5])
        out = over(base, m * (1 - blood), dark)
        if k == 1:
            out = out * (1 - .35 * cut * (1 - blood))[..., None] + (light * (1 - blood) * 34)[..., None]
        return self.done(name, src, out)

    def ammo(self, name, dy=0, faces=()):
        """Stencilled words on the cartridge boxes. The XX mark stays."""
        src = self.load(name)
        rgb, (h, w) = src[..., :3], src.shape[:2]
        area = np.zeros((h, w), np.uint8)
        for old, _, _ in faces:
            cv2.fillConvexPoly(area, np.rint((np.array(old) + [0, dy]) * 16).astype(np.int32), 1, shift=4)
        white = (area > 0) & (rgb[..., 0] > 62) & (rgb[..., 0] > rgb[..., 1] * .72)
        hole = grow(white, 1) & (area > 0)
        out = cv2.inpaint(np.uint8(rgb), hole.astype(np.uint8), 3, cv2.INPAINT_TELEA).astype(float)
        for _, new, text in faces:
            m = self.text_on((h, w), np.array(new) + [0, dy], text, SANS, variation=700, spacing=.06)
            lit = 1.0 if np.array(new)[:, 0].min() > 70 else .8
            out = over(out, np.clip(m * 1.25, 0, 1), np.array([188, 176, 180]) * lit)
        return self.done(name, src, out)

    def done(self, name, src, rgb):
        out = src.copy()
        out[..., :3] = np.rint(np.clip(rgb, 0, 255))
        return {name: (src, out)}


def png(original, before, after):
    """Encode `after`; a palette picture stays a palette picture."""
    im = Image.open(io.BytesIO(original))
    changed = (np.abs(after - before) >= .5).any(-1)
    buf = io.BytesIO()
    if im.mode == 'P':
        index = np.array(im)
        pal = np.array(im.getpalette('RGB'), float).reshape(-1, 3)
        clear = im.info.get('transparency')
        usable = np.unique(index)
        if isinstance(clear, int):
            usable = usable[usable != clear]
        px = after[changed][:, :3]
        d = ((px[:, None] - pal[usable][None]) ** 2 @ [.9, 1.8, .6])
        index[changed] = usable[d.argmin(1)]
        new = Image.fromarray(index, 'P')
        new.putpalette(im.getpalette('RGB'))
        extra = {'transparency': clear} if clear is not None else {}
        new.save(buf, 'PNG', **extra)
    else:
        new = Image.fromarray(after.astype(np.uint8), 'RGBA')
        (new if im.mode == 'RGBA' else new.convert(im.mode)).save(buf, 'PNG')
    return buf.getvalue()


# old: centre, size and slope of the lettering to take off; new: of the Chinese
LABELS = {
    'hires/497.png': [dict(text='特快专递', old=(72, 92, 64, 14, 76), new=(72, 92, 54, 14, 76),
                           ink=(36, 30, 32), gap=9, strength=1.0)],
}


def row(cx, cy, angle, high, cells, gap):
    """Corners for characters standing side by side: [(char, width), ...]."""
    total = sum(w for _, w in cells) + gap * (len(cells) - 1)
    d = np.array([np.cos(np.deg2rad(angle)), -np.sin(np.deg2rad(angle))])
    x, out = -total / 2, []
    for char, w in cells:
        out.append((char, quad(*(np.array([cx, cy]) + d * (x + w / 2)), w, high, angle)))
        x += w + gap
    return out


HANDMADE = {
    'hires/25.png': dict(
        area=[(56, 122), (72, 110), (96, 91), (112, 83), (138, 76), (158, 75), (158, 82), (138, 95), (124, 105),
              (100, 121), (80, 139), (66, 139)],
        red=1.0, gap=9, reach=21, ink=(66, 29, 24), wear=.3, shake=.6, weight=.95, soft=.35, strength=1,
        write=[('易', quad(81, 119.5, 28, 26, 31)), ('碎', quad(115, 95.5, 31, 30, 30))]),
    'hires/28.png': dict(
        area=[(120, 98), (127, 80), (137, 67), (150, 66), (163, 73), (160, 86), (151, 99), (139, 113), (126, 108)],
        gap=9, reach=19, ink=(15, 14, 7), pen='hollow', middle=.72, wear=.4, shake=.7, weight=.95, soft=.35, strength=1,
        paper=[(144, 50), (170, 63), (174, 71), (166, 88), (153, 112), (138, 112), (120, 115), (100, 119), (124, 78)],
        write=[('玻', quad(134, 100, 26, 26, 57)), ('璃', quad(149.5, 76.5, 26, 26, 57))]),
    'hires/48.png': dict(
        area=[(74, 104), (80, 97), (100, 92), (133, 88), (145, 87), (151, 91), (156, 100), (155, 110), (134, 117),
              (104, 126), (97, 130), (84, 134), (75, 118)],
        gap=8, reach=19, ink=(13, 12, 7), pen='hollow', middle=.62, wear=.55, shake=1.1, weight=1.15, soft=.35, strength=1,
        write=[('已', [(77, 104), (106, 97), (112, 123), (83, 130)]), ('售', [(115, 95), (146, 87), (152, 114), (121, 121)])]),
    'hires/38.png': dict(
        area=[(84, 44), (92, 44), (121, 43), (121, 58), (100, 59), (92, 52), (87, 52)], gap=20, reach=13,
        ink=(22, 20, 16), wear=.45, shake=1.6, weight=1.05, soft=.35, strength=1,
        paper=[(83, 38), (125, 44), (122, 63), (79, 60), (80, 56), (86, 55.5), (92, 51.5), (87, 51.5), (82, 43)],
        write=[('礼', [(86, 42.5), (101, 43.5), (100.5, 58.5), (85.5, 57.5)]),
               ('品', [(104.5, 44.5), (119, 45.5), (118, 59.5), (103.5, 58.5)])]),
    'hires/438.png': dict(
        area=[(58, 93), (66, 93), (96, 96), (97, 107), (84, 108), (62, 106), (63, 102), (60, 101), (57, 96)], gap=16,
        reach=13, ink=(28, 24, 18), wear=.45, shake=1.6, weight=1.05, soft=.35, strength=1, seed=8,
        paper=[(54, 87), (100, 94), (98, 112), (53, 109), (58, 105), (63.5, 102), (60, 100.5), (57, 96), (55, 91)],
        write=[('礼', [(59, 92), (74, 93), (73.5, 108), (58.5, 107)]),
               ('品', [(78, 94), (92.5, 95), (91.5, 109), (77, 108)])]),
    'hires/546.png': dict(
        area=[(380, 66), (402, 53), (413, 46), (423, 47), (425, 55), (412, 65), (407, 73), (398, 75), (393, 70), (386, 74)],
        gap=7, reach=13, ink=(24, 18, 7), wear=.3, shake=1.3, weight=1.1, soft=.35, strength=1,
        spots=[[(399, 66), (408, 60), (412, 64), (407, 72), (400, 74)]],
        write=row(402.5, 60, 27, 11.5, [('1', 4), ('月', 9), ('1', 4), ('2', 7), ('日', 9)], 1.4)),
    'sprites/3DO/Grain1_00_0.png': dict(
        area=[(44, 95), (70, 97), (122, 104), (122, 145), (44, 142)], gap=12, reach=17, ink=(15, 11, 6), wear=.12,
        shake=1.0, weight=1.15,
        write=[('谷', [(48, 101), (80.5, 104.5), (80, 140.5), (47.5, 138)]),
               ('物', [(87, 105.5), (119, 110), (118, 143), (86.5, 141)])]),
    'sprites/3DO/Grain2_00_0.png': dict(
        area=[(60, 112), (80, 102), (98, 94), (130, 90), (140, 130), (122, 138), (100, 138), (64, 142)], gap=9, reach=17,
        ink=(15, 12, 7), wear=.35, shake=1.8, weight=1.1,
        write=[('谷', [(66, 112.5), (94, 102), (98.5, 135), (69, 139)]),
               ('物', [(99.5, 99.5), (127, 92), (135.5, 129), (104.5, 134)])]),
}
# area of the English words, corners of the Chinese, text
SHELLS = [([(88, 26), (123, 18), (123, 30), (88, 38)], [(93, 25.5), (121, 18), (121, 28.5), (93, 36)], '危险'),
          ([(87, 62), (123, 53), (123, 64), (87, 75)], [(92, 64), (121, 55.5), (121, 65), (92, 73.5)], '炸药'),
          ([(37, 18), (53, 21), (53, 32), (37, 29)], [(42, 20), (52, 22), (52, 31.5), (42, 29.5)], '险'),
          ([(37, 55), (53, 58), (53, 68), (37, 65)], [(42, 55.5), (52, 58), (52, 67.5), (42, 65)], '炸')]
BULLETS = [([(46, 19), (66, 21), (66, 32), (46, 30)], [(54, 20), (64, 21), (64, 31), (54, 30)], '险'),
           ([(46, 51), (69, 54), (69, 65), (46, 60)], [(55, 51.5), (65, 53.5), (65, 63), (55, 61)], '药'),
           ([(79, 22), (101.5, 18), (101.5, 30), (79, 33)], [(82, 22), (92, 20.5), (92, 30.5), (82, 32)], '危'),
           ([(78, 54), (101.5, 50), (101.5, 61), (78, 65)], [(81, 54), (91, 52), (91, 61.5), (81, 63.5)], '炸')]
JARS = {'Blue': '腿', 'Green': '胸', 'GreenBlue': '口', 'Orange': '臂', 'Purple': '眼', 'Red': '手',
        'Violet': '耳', 'YellowGreen': '背', 'Yellow': '心', 'YellowRed': '鼻'}
PORTRAITS = {502: '莉迪亚', 505: '邓肯', 507: '拜伦', 509: '罗伯特'}
SMALL_TITLE = (4 / 9, 4 / 9, -320 / 3, 0)        # the large picture cropped to 4:3


def base_jobs(p):
    """Every picture in the base pack, as (name of the job, function)."""
    chars = [c for _, _, c in VESSELS]
    jobs = [('title', lambda: p.title(G + 'TitlePic_0000.png')),
            ('small title', lambda: p.title(LOW + 'TitlePic_0000.png', *SMALL_TITLE)),
            ('poster', p.key_art), ('emblem', p.small_logo), ('notice', p.warning),
            ('map', lambda: p.map_headers(G + 'AutoMapShp_0001.png')),
            ('small map', lambda: p.map_headers(LOW + 'AutoMapShp_0001.png', .25)),
            ('held vessels', lambda: p.vessels([G + f'ToSelect_{a:04d}.png' for a, _, _ in VESSELS],
                                               chars, (70, 82, 118, 97), 14)),
            ('map vessels', lambda: p.vessels([G + f'AutoMapShp_{b:04d}.png' for _, b, _ in VESSELS],
                                              chars, (30, 37, 58, 45), 8)),
            ('world vessels', lambda: p.vessels([f'sprites/3DO/TessObject{n}_00_0.png' for n in JARS],
                                                list(JARS.values()), (84, 95, 132, 111), 14)),
            ('shells 1', lambda: p.ammo('sprites/3DO/ShotGunAmmo1_00_0.png', 40, SHELLS)),
            ('shells 2', lambda: p.ammo('sprites/3DO/ShotGunAmmo2_00_0.png', 0, SHELLS)),
            ('bullets', lambda: p.ammo('sprites/3DO/PistolAmmo2_00_0.png', 0, BULLETS))]
    for name in (G + 'KeyRsvp_00_0.png', 'sprites/3DO/KeyRsvp_00_0.png', LOW + 'KeyRsvp_00_0.png',
                 'sprites/KeyRsvp_00_0.png'):
        jobs.append((name, lambda n=name: p.invitation(n)))
    for name, work in LABELS.items():
        jobs.append((name, lambda n=name, j=work: p.label(n, j)))
    for name, work in HANDMADE.items():
        jobs.append((name, lambda n=name, j=work: p.handmade(n, j)))
    for number, text in PORTRAITS.items():
        jobs.append((f'portrait {number}', lambda n=number, t=text: p.portrait(f'hires/{n}.png', t)))
        jobs.append((f'small portrait {number}', lambda n=number, t=text: p.portrait(f'textures/{n}.png', t, .25)))
    return jobs + stone_jobs(p, [*range(315, 335), 747, 748])


def stone_jobs(p, numbers):
    """Gravestones; the 3DO campaign brings four of its own."""
    jobs = []
    for n in numbers:
        jobs.append((f'stone {n}', lambda n=n: p.gravestone(f'hires/{n}.png', 'hires/314.png')))
        jobs.append((f'small stone {n}', lambda n=n: p.gravestone(f'textures/{n}.png', 'textures/314.png', .25)))
    return jobs
