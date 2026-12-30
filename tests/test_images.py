"""Checks for the texture codec and the drawn lettering. No game files needed."""
import io
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools'))
import bc3
import images
import lettering
import repair


def picture(h=32, w=48):
    y, x = np.mgrid[:h, :w]
    a = np.stack([x * 5, y * 7, (x + y) * 3, np.full_like(x, 255)], -1)
    a[:, :6, 3] = np.arange(6) * 50
    return a.astype(np.uint8)


def chain(image, mips):
    out, level = b'', image.astype(float)
    for _ in range(mips):
        h, w = level.shape[:2]
        pad = np.pad(level, ((0, -h % 4), (0, -w % 4), (0, 0)), 'edge')
        out += bc3.encode_blocks(bc3._blocks(np.rint(pad))).tobytes()
        level = bc3._half(level)
    return out


class Codec(unittest.TestCase):
    def test_round_trip_is_close(self):
        a = picture()
        back = bc3.decode(chain(a, 1), 48, 32).astype(int)
        self.assertLess(np.abs(back - a).max(), 24)

    def test_single_colour_block(self):
        a = np.full((4, 4, 4), 255, np.uint8)
        a[..., :3] = 128
        back = bc3.decode(bc3.encode_blocks(bc3._blocks(a)).tobytes(), 4, 4).astype(int)
        self.assertLessEqual(np.abs(back - a).max(), 5)

    def test_only_changed_blocks_are_written(self):
        a = picture()
        data, b = chain(a, 5), a.copy()
        b[8:12, 16:20, :3] = 0
        new = bc3.patch(data, 48, 32, 5, a, b)
        self.assertEqual(len(new), len(data))
        diff = (np.frombuffer(new, np.uint8).reshape(-1, 16) != np.frombuffer(data, np.uint8).reshape(-1, 16)).any(1)
        self.assertEqual(np.flatnonzero(diff[:96]).tolist(), [2 * 12 + 4])
        self.assertEqual(bc3.patch(data, 48, 32, 5, a, a), data)

    def test_wrong_chain_length_is_refused(self):
        a = picture()
        with self.assertRaises(ValueError):
            bc3.patch(chain(a, 5) + bytes(16), 48, 32, 5, a, a)


class Pictures(unittest.TestCase):
    def test_palette_picture_keeps_palette_and_transparency(self):
        im = Image.new('P', (4, 4), 1)
        im.putpalette([0, 0, 0, 250, 0, 0, 0, 0, 250])
        im.putpixel((3, 3), 2)
        buf = io.BytesIO()
        im.save(buf, 'PNG', transparency=0)
        before = np.asarray(Image.open(buf).convert('RGBA')).astype(float)
        after = before.copy()
        after[0, 0, :3] = (10, 10, 230)
        out = Image.open(io.BytesIO(images.png(buf.getvalue(), before, after)))
        self.assertEqual((out.mode, out.info['transparency']), ('P', 0))
        self.assertEqual((out.getpixel((0, 0)), out.getpixel((1, 1))), (2, 1))

    def test_title_characters_fill_their_square(self):
        for ch in lettering.TITLE:
            m = lettering.drawn((140, 140), [(ch, 20, 20, 100, 100)])
            y, x = np.nonzero(m > .5)
            self.assertGreater(np.ptp(x), 80, ch)
            self.assertGreater(np.ptp(y), 80, ch)
            self.assertFalse((m[:8] > 0).any() or (m[:, :8] > 0).any()
                             or (m[-8:] > 0).any() or (m[:, -8:] > 0).any(), ch)

    def test_smooth_restores_a_gradient(self):
        y, x = np.mgrid[:80, :80].astype(float)
        a = np.stack([x + 60, y + 60, x + y], -1)
        hole = np.zeros((80, 80), bool)
        hole[30:50, 30:50] = True
        marked = a.copy()
        marked[hole] = 0
        self.assertLess(np.abs(repair.smooth(marked, hole, (0, 0, 80, 80), 1) - a).max(), 3)


if __name__ == '__main__':
    unittest.main()
