"""Install the built patch into the game folder, or undo it.

Only resource files are touched. A journal (KillingTimeCN.json) is written before
the first change; it holds everything needed to return to the original bytes.
"""
import argparse
import base64
import json
import os
import sys
from pathlib import Path

import archives as A

ROOT = Path(__file__).resolve().parent.parent
JOURNAL = 'KillingTimeCN.json'
PROGRAM = 'KillingTimeResurrected.exe'


def b64(data):
    return base64.b64encode(data).decode('ascii')


def write_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_bytes(data)
    os.replace(temp, path)


def writable(game, names):
    """Fail before the first change if the game still has a file open."""
    for name in names:
        with open(game / name, 'r+b'):
            pass


def original_digest(f, info):
    """Hash of the file as it would be after undoing the patch."""
    old = sorted((where, base64.b64decode(data)) for where, data, _ in info['entries'])
    digest, pos = A.hashlib.sha256(), 0
    f.seek(0)
    for where, data in old + [(info['size'], b'')]:
        while pos < where:
            chunk = f.read(min(1 << 22, where - pos))
            if not chunk:
                return None
            digest.update(chunk)
            pos += len(chunk)
        digest.update(data)
        pos += len(data)
        f.seek(pos)
    return digest.hexdigest()


def restore(game):
    path = game / JOURNAL
    if not path.exists():
        return False
    journal = json.loads(path.read_text('utf-8'))
    archives = journal['archives']
    present = [n for n in archives if (game / n).exists()]
    writable(game, present)
    for name in present:
        info = archives[name]
        with open(game / name, 'r+b') as f:
            if original_digest(f, info) != info['sha256']:
                # replaced by an update since the patch was installed
                print(f'{name} 已被更新替换，保持不动')
                continue
            for where, old, _ in info['entries']:
                f.seek(where)
                f.write(base64.b64decode(old))
            f.truncate(info['size'])
    for name, info in journal['files'].items():
        target = game / name
        if not target.exists() or A.sha256_file(target) != info['new']:
            continue
        if info['old'] is None:
            target.unlink()
        else:
            write_file(target, base64.b64decode(info['old']))
    path.unlink()
    return True


def install(game, patch):
    manifest = json.loads((patch / 'manifest.json').read_text('utf-8'))
    if restore(game):
        print('已先还原旧版补丁')
    for name, digest in manifest['inputs'].items():
        if not (game / name).exists() or A.sha256_file(game / name) != digest:
            raise SystemExit(f'{name} 与支持的版本不同，没有做任何改动')

    journal, jobs = {'archives': {}, 'files': {}}, []
    for name, members in manifest['kpf'].items():
        files = {m: (patch / 'kpf' / name / m).read_bytes() for m in members}
        with open(game / name, 'rb') as f:
            entries, _ = A.read_directory(f)
            size = f.seek(0, os.SEEK_END)
        jobs.append((name, A.kpf_tail(entries, size, files), {}))
        journal['archives'][name] = {'size': size, 'sha256': manifest['inputs'][name], 'entries': []}
    for name, members in manifest['tarc'].items():
        files = {m: (patch / 'tarc' / name / (m + '.bin')).read_bytes() for m in members}
        with open(game / name, 'rb') as f:
            entries, base = A.read_tarc(f)
            size = f.seek(0, os.SEEK_END)
        tail, edits = A.tarc_patch(entries, base, size, files)
        jobs.append((name, tail, edits))
        journal['archives'][name] = {
            'size': size, 'sha256': manifest['inputs'][name],
            'entries': [[w, b64(old), b64(new)] for w, (old, new) in edits.items()]}
    loose = {}
    for name in manifest['files']:
        data, target = (patch / 'files' / name).read_bytes(), game / name
        if target.exists() and name not in manifest['inputs']:
            raise SystemExit(f'{name} 已经存在，没有做任何改动')
        loose[name] = data
        journal['files'][name] = {'old': b64(target.read_bytes()) if target.exists() else None,
                                  'new': A.hashlib.sha256(data).hexdigest()}

    writable(game, [name for name, _, _ in jobs])
    write_file(game / JOURNAL, json.dumps(journal, indent=1).encode('utf-8'))
    try:
        for name, tail, edits in jobs:
            with open(game / name, 'r+b') as f:
                f.seek(0, os.SEEK_END)
                f.write(tail)
                f.flush()
                for where, (_, new) in edits.items():
                    f.seek(where)
                    f.write(new)
        for name, data in loose.items():
            write_file(game / name, data)
    except BaseException:
        restore(game)
        raise


def main():
    ap = argparse.ArgumentParser(description='安装或还原《杀戮时刻：重生》简体中文补丁')
    ap.add_argument('--game', required=True, type=Path)
    ap.add_argument('--patch', type=Path, default=ROOT / 'dist' / 'patch')
    ap.add_argument('--restore', action='store_true')
    args = ap.parse_args()
    if not (args.game / PROGRAM).exists():
        sys.exit(f'{args.game} 里没有 {PROGRAM}')
    if args.restore:
        print('已还原' if restore(args.game) else '没有安装补丁')
    else:
        install(args.game, args.patch)
        print('安装完成，在游戏的语言菜单里选 English 即可显示中文')


if __name__ == '__main__':
    main()
