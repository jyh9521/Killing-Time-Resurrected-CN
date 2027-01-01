"""Drives the installer without its window. Needs build/installer/engine.exe from tools/build_installer.py."""
import io
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'tests')]
import archives as A  # noqa: E402
import build_installer as B  # noqa: E402
import install  # noqa: E402
from test_install import small_kpf, small_tarc  # noqa: E402

ENGINE = B.WORK / 'engine.exe'
PROGRAM = 'KillingTimeResurrected.exe'
READY, INSTALLED, PARTIAL, OTHER, UNSUPPORTED = range(11, 16)


def picture(value, mode='RGB'):
    a = np.arange(64 * 48 * len(mode), dtype=np.uint8).reshape(48, 64, -1).copy()
    a[10:20, 10:40] = value
    out = io.BytesIO()
    Image.fromarray(a.squeeze(), 'L' if mode == 'P' else mode).save(out, 'PNG')
    return out.getvalue()


@unittest.skipUnless(ENGINE.exists(), 'run tools/build_installer.py first')
class Installer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.game = Path(self.tmp.name) / '游戏 目录'
        self.original = {PROGRAM: b'exe', 'x.kpf': small_kpf(), 'sub/x.tarc': small_tarc(), 'mod.json': b'{"name": "a"}',
                         'movies/n.srt': b'old'}
        self.put(self.original)
        self.old = self.pack('0.9', b'older text')
        self.new = self.pack('1.0', b'two, and more')

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, files):
        for name, data in files.items():
            path = self.game / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def pack(self, version, text):
        rows = [('k', 'x.kpf', 'B.txt', B.delta(b'two', text), B.digest(text)),
                ('t', 'sub/x.tarc', 'textures/2.png', B.delta(b'B' * 16, b'Z' * 16, True), B.digest(b'Z' * 16)),
                ('r', '-', 'mod.json', B.delta(b'{"name": "a"}', b'{"name": "b"}'), B.digest(b'{"name": "b"}')),
                ('n', '-', 'movies/n_en.srt', B.delta(b'', b'new'), B.digest(b'new'))]
        names = (PROGRAM, 'x.kpf', 'sub/x.tarc', 'mod.json')
        path = Path(self.tmp.name) / f'{version}.bin'
        path.write_bytes(B.payload(version, [(n, len(self.original[n]), B.digest(self.original[n])) for n in names], rows))
        return path

    def run_engine(self, action, package=None, stop=0):
        r = subprocess.run([str(ENGINE), action, str(self.game), str(package or self.new), str(stop)], capture_output=True)
        return r.returncode, r.stdout.decode('utf-8')

    def files(self):
        return {p.relative_to(self.game).as_posix(): p.read_bytes() for p in self.game.rglob('*') if p.is_file()}

    def assert_installed(self, text=b'two, and more'):
        with zipfile.ZipFile(self.game / 'x.kpf') as z:
            self.assertIsNone(z.testzip())
            self.assertEqual([z.read(n) for n in ('a/One.txt', 'b.txt')], [b'one', text])
        with open(self.game / 'sub/x.tarc', 'rb') as f:
            entries, base = A.read_tarc(f)
            f.seek(base + entries['textures/2.png'][1][1])
            self.assertEqual(f.read(16), b'Z' * 16)
        self.assertEqual((self.game / 'mod.json').read_bytes(), b'{"name": "b"}')
        self.assertEqual((self.game / 'movies/n_en.srt').read_bytes(), b'new')

    def test_install_repair_and_remove(self):
        self.assertEqual(self.run_engine('inspect')[0], READY)
        for _ in range(2):
            code, text = self.run_engine('install')
            self.assertEqual(code, 0, text)
            self.assert_installed()
            self.assertEqual(self.run_engine('inspect')[0], INSTALLED)
        self.assertEqual(self.run_engine('uninstall')[0], 0)
        self.assertEqual(self.files(), self.original)
        self.assertEqual(self.run_engine('uninstall')[0], 1)

    def test_update(self):
        self.run_engine('install', self.old)
        self.assert_installed(b'older text')
        self.assertEqual(self.run_engine('inspect')[0], OTHER)
        self.assertEqual(self.run_engine('install')[0], 0)
        self.assert_installed()
        self.run_engine('uninstall')
        self.assertEqual(self.files(), self.original)

    def test_interrupted_anywhere(self):
        for first in (None, self.old):
            for stop in range(1, 60):
                self.run_engine('uninstall')
                if first:
                    self.run_engine('install', first)
                code, _ = self.run_engine('install', stop=stop)
                if code == 0:
                    break
                self.assertEqual(code, 99)
                if stop % 2:
                    self.assertEqual(self.run_engine('install')[0], 0)
                    self.assert_installed()
                self.run_engine('uninstall')
                left = {n: d for n, d in self.files().items() if not n.endswith('.zh-tmp')}
                self.assertEqual(left, self.original, f'stopped before change {stop}')
            self.assertGreater(stop, 8)

    def test_interrupted_removal(self):
        for stop in range(1, 60):
            self.assertEqual(self.run_engine('install')[0], 0)
            code, _ = self.run_engine('uninstall', stop=stop)
            if code == 0:
                break
            self.run_engine('uninstall')
            self.assertEqual(self.files(), self.original, f'stopped before change {stop}')
        self.assertGreater(stop, 4)

    def test_the_script_and_the_installer_understand_each_other(self):
        self.run_engine('install')
        self.assertTrue(install.restore(self.game))
        self.assertEqual(self.files(), self.original)

    def test_other_versions_are_refused(self):
        changed = self.original | {'x.kpf': self.original['x.kpf'] + b'!'}
        self.put(changed)
        self.assertEqual(self.run_engine('inspect')[0], UNSUPPORTED)
        self.assertEqual(self.run_engine('install')[0], 1)
        self.assertEqual(self.files(), changed)
        same_size = self.original | {'x.kpf': b'!' + self.original['x.kpf'][1:]}
        self.put(same_size)
        self.assertEqual(self.run_engine('install')[0], 1)
        self.assertEqual(self.files(), same_size)

    def test_game_update_after_installing(self):
        self.run_engine('install')
        self.put({'x.kpf': b'new version' * 100})
        self.assertEqual(self.run_engine('inspect')[0], PARTIAL)
        code, text = self.run_engine('uninstall')
        self.assertEqual(code, 0)
        self.assertIn('x.kpf', text)
        self.assertEqual(self.files(), self.original | {'x.kpf': b'new version' * 100})

    def test_file_check_in_steam_after_installing(self):
        self.run_engine('install')
        self.put({'x.kpf': self.original['x.kpf']})
        self.assertEqual(self.run_engine('inspect')[0], PARTIAL)
        self.assertEqual(self.run_engine('install')[0], 0)
        self.assert_installed()

    def test_journal_cannot_leave_the_folder(self):
        outside = self.game.parent / 'outside.txt'
        outside.write_bytes(b'keep')
        name = '../outside.txt'
        self.put({install.JOURNAL: ('{"archives": {}, "files": {"%s": {"old": null, "new": "%s"}}}' % (name, B.digest(b'keep'))).encode()})
        self.assertEqual(self.run_engine('uninstall')[0], 1)
        self.assertEqual(outside.read_bytes(), b'keep')

    def test_file_in_use(self):
        import msvcrt
        with open(self.game / 'x.kpf', 'r+b') as f:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            self.assertEqual(self.run_engine('install')[0], 1)
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        self.assertEqual(self.files(), self.original)

    def test_pictures(self):
        folder = Path(self.tmp.name) / 'pictures'
        folder.mkdir()
        cases = [(picture(3, m), picture(200, m)) for m in ('RGB', 'RGBA')]
        for i, (old, new) in enumerate(cases):
            (folder / f'{i}.old').write_bytes(old)
            (folder / f'{i}.delta').write_bytes(B.png_delta(old, new))
        subprocess.run([str(ENGINE), 'remake', str(folder), str(len(cases))], check=True)
        for i, (_, new) in enumerate(cases):
            self.assertEqual(B.pixels((folder / f'{i}.new').read_bytes()), B.pixels(new))


if __name__ == '__main__':
    os.chdir(ROOT)
    unittest.main()
