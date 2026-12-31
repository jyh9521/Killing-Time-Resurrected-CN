import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools'))
import build  # noqa: E402


class Wrap(unittest.TestCase):
    def wrap(self, text, limit):
        return build.wrap(text, len, limit).split('\n')

    def test_punctuation_stays_with_text(self):
        self.assertEqual(self.wrap('一二三四，五六', 4), ['一二三', '四，五六'])
        self.assertEqual(self.wrap('一二三《四五', 4), ['一二三', '《四五'])

    def test_words_and_breaks(self):
        self.assertEqual(self.wrap('一二 Logic 三', 6), ['一二', 'Logic', '三'])
        self.assertEqual(self.wrap('一\n\n二', 6), ['一', '', '二'])


class Documents(unittest.TestCase):
    def test_lines_fit_and_keep_their_markup(self):
        size, text = 120, '甲乙丙丁，<b>戊己庚辛</b>。壬癸子丑'
        for before, first in (('<p>', 5), ('', 9), ('        ', 1)):
            out = build.wrap_document(before, text, len, size).split('\r\n')
            self.assertEqual(''.join(out), text)
            bare = [build.C.INLINE.sub('', line) for line in out]
            self.assertLessEqual(len(bare[0]), first)
            self.assertLessEqual(max(map(len, bare)), 9)
            self.assertFalse(any(line[0] in '，。' for line in bare))


class Subtitles(unittest.TestCase):
    def test_subtitle_font_is_extended(self):
        self.assertIn('fonts/RobotoMono-Bold.ttf', build.fonts.FONTS)


if __name__ == '__main__':
    unittest.main()
