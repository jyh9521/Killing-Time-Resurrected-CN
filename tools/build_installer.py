"""Pack dist/patch into one installer for players: dist/《杀戮时刻：重生》简体中文汉化补丁_v<version>.exe

Run build.py first. Needs the Visual Studio build tools, found with vswhere.
The installer holds only what differs from the game's own files. It puts the
translated files together on the player's computer, from the player's own copy.
"""
import argparse
import ctypes
import hashlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

import archives as A

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / 'src' / 'installer'
WORK = ROOT / 'build' / 'installer'
NAME = '《杀戮时刻：重生》简体中文汉化补丁'
VSWHERE = Path(os.environ.get('ProgramFiles(x86)', '')) / 'Microsoft Visual Studio/Installer/vswhere.exe'
ZLIB = ('zlib-1.4', 'https://github.com/madler/zlib/releases/download/v1.4/zlib-1.4.tar.gz',
        '02dd159783677a749c04adbdd02b55b8a2bcc7e054f51b76b549199a916ad584')
ZLIB_FILES = 'adler32 compress crc32 deflate inffast inflate inftrees trees uncompr zutil'.split()
CXX = '/nologo /std:c++17 /utf-8 /O2 /MT /EHsc /W4 /DUNICODE /D_UNICODE /DNOMINMAX /D_WIN32_WINNT=0x0A00 /Izlib-1.4'
SYSTEM = 'user32.lib gdi32.lib gdiplus.lib shell32.lib ole32.lib advapi32.lib bcrypt.lib comctl32.lib cabinet.lib'
LICENSES = 'KillingTimeCN-licenses.txt'
BLOCK = 16
LZMS = 5


def digest(data):
    return hashlib.sha256(data).hexdigest()


def record(source, length, fresh):
    return struct.pack('<III', source, length, len(fresh)) + fresh


def same_places(old, new):
    """Difference of two blocks of pixels with the same layout."""
    a, b = (np.frombuffer(x, np.uint8) for x in (old, new))
    edges = np.flatnonzero(np.diff(np.concatenate(([0], (a == b).view(np.int8), [0]))))
    out, done, source, length = bytearray(), 0, 0, 0
    for start, end in edges.reshape(-1, 2).tolist():
        if end - start < BLOCK:
            continue
        out += record(source, length, new[done:start])
        source, length, done = start, end - start, end
    return bytes(out + record(source, length, new[done:]))


def moved(old, new):
    """Difference of two files in which pieces may have moved."""
    index = {}
    for i in range(0, len(old) - BLOCK + 1):
        index.setdefault(old[i:i + BLOCK], i)
    out, pos, done, source, length = bytearray(), 0, 0, 0, 0
    while pos <= len(new) - BLOCK:
        at = index.get(new[pos:pos + BLOCK])
        if at is None:
            pos += 1
            continue
        n = BLOCK
        while at + n < len(old) and pos + n < len(new) and old[at + n] == new[pos + n]:
            n += 1
        out += record(source, length, new[done:pos])
        source, length, done = at, n, pos + n
        pos = done
    return bytes(out + record(source, length, new[done:]))


def apply_delta(old, delta):
    out, at = bytearray(), 0
    while at < len(delta):
        source, length, fresh = struct.unpack_from('<III', delta, at)
        out += old[source:source + length] + delta[at + 12:at + 12 + fresh]
        at += 12 + fresh
    return bytes(out)


def delta(old, new, still=False):
    out = same_places(old, new) if still else moved(old, new)
    if apply_delta(old, out) != new:
        raise ValueError('difference is wrong')
    return out


def pixels(data):
    im = Image.open(io.BytesIO(data))
    return im.mode, im.size, im.tobytes()


def png_delta(old, new):
    """Everything of the new file but its pixels, then the difference of the pixels."""
    (mode, size, before), (new_mode, new_size, after) = pixels(old), pixels(new)
    if (mode, size) != (new_mode, new_size) or mode not in ('P', 'RGB', 'RGBA'):
        raise ValueError('picture of another kind')
    at, head, tail = 8, new[:8], b''
    while at < len(new):
        whole = new[at:at + 12 + struct.unpack_from('>I', new, at)[0]]
        if whole[4:8] == b'IDAT':
            tail = b'IDAT'
        elif tail:
            tail += whole
        else:
            head += whole
        at += len(whole)
    tail = tail[4:]
    return struct.pack('<II', len(head), len(tail)) + head + tail + delta(before, after, True)


def compress(data):
    """The compression that is part of Windows since version 8."""
    api, handle, size = ctypes.WinDLL('cabinet', use_last_error=True), ctypes.c_void_p(), ctypes.c_size_t()
    api.Compress.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
    api.CloseCompressor.argtypes = [ctypes.c_void_p]
    if not api.CreateCompressor(LZMS, None, ctypes.byref(handle)):
        raise ctypes.WinError(ctypes.get_last_error())
    buffer = ctypes.create_string_buffer(len(data) + (1 << 20))
    if not api.Compress(handle, data, len(data), buffer, len(buffer), ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    api.CloseCompressor(handle)
    return buffer.raw[:size.value]


def licenses(fonts):
    """The licences of the fonts whose characters went into the patch."""
    text = ('《杀戮时刻：重生》简体中文汉化使用的字体和程序库\n\n'
            '工具代码使用 MIT 许可，译文使用 CC BY-SA 4.0，见 https://github.com/jyh9521/Killing-Time-Resurrected-CN\n')
    for title, name in (('霞鹜漫黑 LXGW Marker Gothic', 'OFL.txt'), ('Noto Serif SC', 'NotoSerifSC-license.txt'),
                        ('Noto Sans SC', 'NotoSansSC-license.txt'), ('马善政毛笔楷书', 'MaShanZheng-license.txt'),
                        ('站酷庆科黄油体', 'ZCOOLQingKeHuangYou-license.txt'), ('缝合像素字体', 'FusionPixel-license.txt')):
        text += f'\n\n======== {title} ========\n\n' + (fonts / name).read_text('utf-8').strip() + '\n'
    text += '\n\n======== zlib ========\n\n' + (WORK / 'zlib-1.4' / 'LICENSE').read_text('utf-8').strip() + '\n'
    return b'\xef\xbb\xbf' + text.replace('\r\n', '\n').replace('\n', '\r\n').encode('utf-8')


def collect(game, patch, fonts):
    """Rows of (kind, archive, name, difference, sha256 of the result).

    Kinds: k member of a .kpf, p picture in a .kpf, t texture in a .tarc,
    r file to replace, n new file.
    """
    manifest = json.loads((patch / 'manifest.json').read_text('utf-8'))
    bad = [n for n, h in manifest['inputs'].items() if A.sha256_file(game / n) != h]
    if bad:
        raise SystemExit('不是原版游戏文件：' + '、'.join(bad))
    rows, pictures = [], []
    for pack, names in sorted(manifest['kpf'].items()):
        with open(game / pack, 'rb') as f:
            entries = {n.lower(): r for n, r in A.read_directory(f)[0]}
            for name in sorted(names):
                old, new = A.read_member(f, entries[name.lower()]), (patch / 'kpf' / pack / name).read_bytes()
                if name.endswith('.png'):
                    pictures.append((len(rows), old, new))
                    rows.append(['p', pack, name, png_delta(old, new), None])
                else:
                    rows.append(['k', pack, name, delta(old, new), digest(new)])
    for archive, names in sorted(manifest['tarc'].items()):
        with open(game / archive, 'rb') as f:
            entries, base = A.read_tarc(f)
            for name in sorted(names):
                rec = entries[name.lower()][1]
                f.seek(base + rec[1])
                old, new = f.read(rec[2]), (patch / 'tarc' / archive / (name + '.bin')).read_bytes()
                rows.append(['t', archive, name, delta(old, new, True), digest(new)])
    for name in sorted(manifest['files']):
        new, there = (patch / 'files' / name).read_bytes(), name in manifest['inputs']
        old = (game / name).read_bytes() if there else b''
        rows.append(['r' if there else 'n', '-', name, delta(old, new), digest(new)])
    text = licenses(fonts)
    rows.append(['n', '-', LICENSES, delta(b'', text), digest(text)])

    # the hash of a picture is that of the file the installer itself writes
    folder = WORK / 'pictures'
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    for i, (row, old, _) in enumerate(pictures):
        (folder / f'{i}.old').write_bytes(old)
        (folder / f'{i}.delta').write_bytes(rows[row][3])
    subprocess.run([str(WORK / 'engine.exe'), 'remake', str(folder), str(len(pictures))], check=True)
    for i, (row, _, new) in enumerate(pictures):
        made = (folder / f'{i}.new').read_bytes()
        if pixels(made) != pixels(new) or Image.open(io.BytesIO(made)).convert('RGBA').tobytes() != Image.open(io.BytesIO(new)).convert('RGBA').tobytes():
            raise SystemExit(f'{rows[row][2]}：合成的图片不一致')
        rows[row][4] = digest(made)
    return manifest, rows


def payload(version, inputs, rows):
    text = [f'version\t{version}'] + ['\t'.join(('input', *map(str, i))) for i in inputs]
    text += [f'{k}\t{home}\t{name}\t{len(data)}\t{sha}' for k, home, name, data, sha in rows]
    return compress('\n'.join(text).encode('utf-8') + b'\n\0' + b''.join(r[3] for r in rows))


def zlib_source():
    name, url, sha = ZLIB
    if (WORK / name).exists():
        return
    with urllib.request.urlopen(url) as r:
        data = r.read()
    if digest(data) != sha:
        raise SystemExit(f'{url}: unexpected content')
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        t.extractall(WORK, filter='data')


def compile_with_msvc(commands, name):
    vs = subprocess.run([str(VSWHERE), '-latest', '-products', '*', '-requires', 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64',
                         '-property', 'installationPath'], capture_output=True, text=True, check=True).stdout.strip()
    script = WORK / f'{name}.cmd'
    lines = ['@echo off', f'set "PATH={VSWHERE.parent};%PATH%"',
             f'call "{vs}\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul || exit /b 1'] + [c + ' || exit /b 1' for c in commands]
    script.write_text('\n'.join(lines) + '\n', encoding='mbcs')
    r = subprocess.run(['cmd', '/d', '/c', str(script)], cwd=WORK, capture_output=True, text=True, errors='replace')
    if r.returncode:
        raise SystemExit(r.stdout + r.stderr)
    print('\n'.join(line for line in r.stdout.splitlines() if 'warning' in line), end='')


def engine():
    """The part without a window, as a command line program for this script and the tests."""
    zlib_source()
    (WORK / 'obj').mkdir(exist_ok=True)
    src = os.path.relpath(SOURCE, WORK)
    files = ' '.join(f'zlib-1.4/{f}.c' for f in ZLIB_FILES)
    compile_with_msvc([f'cl /nologo /O2 /MT /w /c /Foobj/ {files}', 'lib /nologo /OUT:zlib.lib obj/*.obj',
                       f'cl {CXX} /c {src}/make.cpp {src}/core.cpp',
                       f'cl {CXX} {os.path.relpath(ROOT / "tests", WORK)}/installer_cli.cpp make.obj core.obj zlib.lib {SYSTEM} /Fe:engine.exe'], 'engine')


def main():
    ap = argparse.ArgumentParser(description='把补丁打包成安装程序')
    ap.add_argument('--version', required=True)
    ap.add_argument('--game', required=True, type=Path, help='没有安装补丁的游戏目录')
    ap.add_argument('--fonts', required=True, type=Path)
    ap.add_argument('--patch', type=Path, default=ROOT / 'dist' / 'patch')
    ap.add_argument('--window', action='store_true', help='只重新生成界面')
    args = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if not args.window:
        engine()
        manifest, rows = collect(args.game, args.patch, args.fonts)
        inputs = [(n, (args.game / n).stat().st_size, h) for n, h in sorted(manifest['inputs'].items())]
        packed = payload(args.version, inputs, rows)
        (WORK / 'payload.bin').write_bytes(packed)
        print(f'{len(rows)} 个文件，{len(packed)} 字节')

    import draw_installer
    draw_installer.draw_all(WORK, args.fonts, args.version)
    numbers = ','.join((args.version.split('.') + ['0'] * 4)[:4])
    (WORK / 'version.h').write_text(f'#define TITLE_TEXT "{NAME}"\n#define VERSION_TEXT "{args.version}"\n'
                                    f'#define VERSION_NUMBERS {numbers}\n', encoding='utf-8')
    src = os.path.relpath(SOURCE, WORK)
    compile_with_msvc([f'rc /nologo /I. /I{src} /fo installer.res {src}/installer.rc',
                       f'cl {CXX} /I. {src}/main.cpp make.obj core.obj installer.res zlib.lib /Fe:installer.exe '
                       f'/link /SUBSYSTEM:WINDOWS /MANIFEST:NO {SYSTEM}'], 'window')
    target = ROOT / 'dist' / f'{NAME}_v{args.version}.exe'
    shutil.copyfile(WORK / 'installer.exe', target)
    print(f'{target}  {target.stat().st_size} 字节  sha256 {digest(target.read_bytes())}')


if __name__ == '__main__':
    sys.exit(main())
