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


class Subtitles(unittest.TestCase):
    def test_subtitle_font_is_extended(self):
        self.assertIn('fonts/RobotoMono-Bold.ttf', build.fonts.FONTS)


if __name__ == '__main__':
    unittest.main()
