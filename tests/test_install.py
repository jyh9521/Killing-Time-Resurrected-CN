import io
import json
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import archives as A  # noqa: E402
import install  # noqa: E402


def small_kpf():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('a/One.txt', b'one')
        z.writestr('b.txt', b'two')
    return buf.getvalue()


def small_tarc():
    names, data = [b'textures\\1.png', b'textures\\2.png'], [b'A' * 16, b'B' * 16]
    base = A.TARC_HEAD.size + 2 * A.TARC_ENTRY.size
    head = A.TARC_HEAD.pack(b'TARC', 2, 2, base)
    rows = [A.TARC_ENTRY.pack(n, i * 16, 16, 0, 0, 4, 4, 1, 16, 4, 4, 0, 0) for i, n in enumerate(names)]
    return head + b''.join(rows) + b''.join(data)


class Archives(unittest.TestCase):
    def test_append_replaces_and_adds(self):
        raw = small_kpf()
        entries, _ = A.read_directory(io.BytesIO(raw))
        out = raw + A.kpf_tail(entries, len(raw), {'a/one.txt': b'ONE!', 'new.txt': b'n'})
        self.assertTrue(out.startswith(raw))
        with zipfile.ZipFile(io.BytesIO(out)) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(z.namelist(), ['a/One.txt', 'b.txt', 'new.txt'])
            self.assertEqual([z.read(n) for n in z.namelist()], [b'ONE!', b'two', b'n'])
        entries, _ = A.read_directory(io.BytesIO(out))
        self.assertEqual(A.read_member(io.BytesIO(out), dict(entries)['a/One.txt']), b'ONE!')

    def test_texture_size_is_checked(self):
        entries, base = A.read_tarc(io.BytesIO(small_tarc()))
        with self.assertRaises(ValueError):
            A.tarc_patch(entries, base, 1000, {'textures/1.png': b'x'})


class Install(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.game = Path(self.tmp.name) / 'game'
        self.patch = Path(self.tmp.name) / 'patch'
        self.original = {'x.kpf': small_kpf(), 'x.tarc': small_tarc(), 'mod.json': b'{}'}
        for name, data in self.original.items():
            self.put(self.game / name, data)
        self.put(self.patch / 'kpf/x.kpf/b.txt', b'TWO')
        self.put(self.patch / 'tarc/x.tarc/textures/2.png.bin', b'Z' * 16)
        self.put(self.patch / 'files/mod.json', b'{"a":1}')
        self.put(self.patch / 'files/movies/n_en.srt', b's')
        manifest = {'inputs': {n: A.hashlib.sha256(d).hexdigest() for n, d in self.original.items()},
                    'kpf': {'x.kpf': ['b.txt']}, 'tarc': {'x.tarc': ['textures/2.png']},
                    'files': ['mod.json', 'movies/n_en.srt']}
        self.put(self.patch / 'manifest.json', json.dumps(manifest).encode())

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def assert_original(self):
        now = {p.relative_to(self.game).as_posix(): p.read_bytes()
               for p in self.game.rglob('*') if p.is_file()}
        self.assertEqual(now, self.original)

    def test_install_and_restore(self):
        for _ in range(2):                       # the second run replaces the first
            install.install(self.game, self.patch)
        with open(self.game / 'x.tarc', 'rb') as f:
            entries, base = A.read_tarc(f)
            f.seek(base + entries['textures/2.png'][1][1])
            self.assertEqual(f.read(16), b'Z' * 16)
        with zipfile.ZipFile(self.game / 'x.kpf') as z:
            self.assertEqual(z.read('b.txt'), b'TWO')
        self.assertEqual((self.game / 'mod.json').read_bytes(), b'{"a":1}')
        self.assertTrue(install.restore(self.game))
        self.assert_original()
        self.assertFalse(install.restore(self.game))

    def test_wrong_version_is_refused(self):
        self.original['x.kpf'] += b'!'
        self.put(self.game / 'x.kpf', self.original['x.kpf'])
        with self.assertRaises(SystemExit):
            install.install(self.game, self.patch)
        self.assert_original()

    def test_interrupted_install_can_be_undone(self):
        install.install(self.game, self.patch)
        path = self.game / 'x.kpf'
        path.write_bytes(path.read_bytes()[:-30])
        install.restore(self.game)
        self.assert_original()

    def test_updated_file_is_left_alone(self):
        install.install(self.game, self.patch)
        self.put(self.game / 'x.kpf', b'new version' * 100)
        self.original['x.kpf'] = b'new version' * 100
        install.restore(self.game)
        self.assert_original()


if __name__ == '__main__':
    unittest.main()
