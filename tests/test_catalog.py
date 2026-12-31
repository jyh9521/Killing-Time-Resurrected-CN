import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import catalog as C  # noqa: E402

LOCALE = ROOT / 'locales' / 'zh-CN'


class Formats(unittest.TestCase):
    def test_loc_roundtrip(self):
        src = '// note\na = "One" // c\nb <ps4 ps5> = "Two\nlines"\n'
        parsed = C.parse_loc(src)
        self.assertEqual(parsed, {'a': 'One', 'b <ps4 ps5>': 'Two\nlines'})
        self.assertEqual(C.translate_loc(src, parsed), src)
        self.assertEqual(C.translate_loc(src, {'a': '一', 'b <ps4 ps5>': '二\\n行'}),
                         '// note\na = "一" // c\nb <ps4 ps5> = "二\n行"\n')

    def test_srt_grouping(self):
        src = C.parse_srt('1\n00:00:01,000 --> 00:00:02,000\nA\n\n2\n00:00:02,000 --> 00:00:03,000\nB\n')
        row = {'cues': '1-2', 'source_sha256': C.group_sha(src, 1, 2), 'target': '甲\\n乙'}
        self.assertEqual(C.check_srt('x', src, [row]), [])
        self.assertEqual(C.translate_srt(src, [row]),
                         '1\n00:00:01,000 --> 00:00:03,000\n甲\n乙\n')
        self.assertTrue(C.check_srt('x', src, [dict(row, cues='1')]))

    def test_vault_titles(self):
        t = {'Tess': '苔丝', 'Duncan': '邓肯', 'Hargrove': '哈格罗夫', 'Attic': '阁楼'}
        self.assertEqual(C.vault_title('120 : Tess, Duncan & Hargrove', t), '120：苔丝、邓肯与哈格罗夫')
        self.assertEqual(C.vault_title('104 : Tess *', t), '104：苔丝 *')
        self.assertEqual(C.vault_title('Attic (2) *', t), '阁楼（2） *')

    def test_document(self):
        t = {'TESS': '苔丝', 'BYRON': '拜伦', 'INT. RANDOM': '内景', 'DROPPED': '已删除'}
        head = C.document_heading
        self.assertEqual(head('132.    INT. RANDOM - TESS &amp; BYRON', t), '132.    内景 - 苔丝与拜伦')
        self.assertEqual(head('706.09.  TESS, BYRON - <b>DROPPED</b>', t), '706.09.  苔丝、拜伦 - <b>已删除</b>')
        self.assertIsNone(head('Tess waits.', t))
        src = C.document_lines(b'  <div class="block">Hi, <u>you</u>.</div>\r\n____\r\nTESS')
        self.assertEqual(src[1], ('  <div class="block">', 'Hi, <u>you</u>.', '</div>'))
        row = {'line': '1', 'source_sha256': C.sha(src[1][1]), 'target': '嗨，<u>你</u>。'}
        self.assertEqual(C.check_document('x', src, [row], t, 'dialogue'), [])
        self.assertTrue(C.check_document('x', src, [dict(row, target='嗨，你。')], t, 'dialogue'))
        self.assertTrue(C.check_document('x', src, [], t, 'dialogue'))

    def test_full_stop_rule(self):
        self.assertTrue(C.sentence_problems('保存完成。'))
        self.assertFalse(C.sentence_problems('保存完成，请继续。'))


class Tables(unittest.TestCase):
    def test_rows(self):
        for name in ('strings.tsv', 'strings-3dotc.tsv'):
            rows = C.load(LOCALE / name)
            self.assertEqual(len({r['id'] for r in rows}), len(rows))
            for r in rows:
                self.assertRegex(r['source_sha256'], r'^[0-9a-f]{64}$')
                bad = [b for b in C.text_problems(r['id'], '', r['target'], r['role'])
                       if 'placeholders' not in b]
                self.assertEqual(bad, [])

    def test_subtitle_lines(self):
        for r in C.load(LOCALE / 'subtitles.tsv'):
            lines = r['target'].split('\\n')
            self.assertLessEqual(len(lines), 2, r)
            self.assertLessEqual(max(map(len, lines)), 28, r)


if __name__ == '__main__':
    unittest.main()
