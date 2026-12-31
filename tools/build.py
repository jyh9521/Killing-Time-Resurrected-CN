"""Build dist/patch from the user's own copy of the game. Reads the game, never writes to it."""
import argparse
import io
import json
import math
import re
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image

import archives as A
import bc3
import catalog as C
import fonts
import images
import repair

ROOT = Path(__file__).resolve().parent.parent
LOCALE = ROOT / 'locales' / 'zh-CN'
INPUTS = ROOT / 'docs' / 'inputs.json'
COMMON, BASE = 'Common.kpf', 'KillingTime.kpf'
TC, ENH = 'modbase/ktr_3dotc/mod.kpf', 'modbase/ktr_3doenh/mod.kpf'
LOC = 'localization/loc_english.txt'
MARQUEE = fonts.FONTS['fonts/Limelight-1XzM.ttf'][3]
MENU_FONT, DOCUMENT_FONT = 'fonts/GranaPadano-W0XA.ttf', 'fonts/OpenSans.ttf'
VAULT_WIDTH = 1150 / 48          # usable width of the vault text column, in em
# texts wider than the dialog box; `word-break` must stay unused, see docs/TECHNICAL.md
DIALOGS = {'m_loadconfirm', 'm_newconfirm', 'm_reconnect_controller'}


class Game:
    """Read-only view of the installed game (original files, before the patch)."""

    def __init__(self, folder):
        self.folder, self.cache = Path(folder), {}

    def directory(self, pack):
        if pack not in self.cache:
            f = open(self.folder / pack, 'rb')
            entries, _ = A.read_directory(f)
            self.cache[pack] = f, dict(entries)
        return self.cache[pack]

    def member(self, pack, name):
        f, entries = self.directory(pack)
        return A.read_member(f, entries[name])

    def text(self, pack, name):
        return C.decode(self.member(pack, name))

    def file(self, name):
        return (self.folder / name).read_bytes()


class Patch:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.manifest = {'inputs': {}, 'kpf': {}, 'tarc': {}, 'files': []}

    def write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def member(self, pack, name, data):
        self.write(self.folder / 'kpf' / pack / name, data)
        self.manifest['kpf'].setdefault(pack, []).append(name)

    def texture(self, archive, name, data):
        self.write(self.folder / 'tarc' / archive / (name + '.bin'), data)
        self.manifest['tarc'].setdefault(archive, []).append(name)

    def file(self, name, data):
        self.write(self.folder / 'files' / name, data)
        self.manifest['files'].append(name)


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'expected exactly one {old!r}, found {text.count(old)}')
    return text.replace(old, new)


# usable width of a vault document in dp, small enough for a 16:10 screen
DOCUMENT_WIDTH = 1080
DOCUMENTS = {'AtticDesign': 'other', 'KTGhostScript': 'dialogue'}
NO_START = set('，。、：；！？）》”’…·]')
NO_END = set('（《“‘[')


def wrap(text, width, limit):
    """Break Chinese text into lines, keeping punctuation and Latin words together."""
    out = []
    for line in text.split('\n'):
        units = re.findall(r'[A-Za-z0-9.\-/&\']+| |.', line)
        cur = []
        for u in units:
            if cur and width(''.join(cur) + u) > limit:
                if u == ' ':
                    out.append(''.join(cur))
                    cur = []
                    continue
                carry = [u]
                while cur and (carry[0] in NO_START or cur[-1] in NO_END):
                    carry.insert(0, cur.pop())
                out.append(''.join(cur).rstrip())
                cur = carry
            elif not (u == ' ' and not cur and out):
                cur.append(u)
        out.append(''.join(cur))
    return '\n'.join(out)


def wrap_document(before, text, width, size):
    """Break one line of a vault document; `size` is the font size of the page there."""
    limit = DOCUMENT_WIDTH / size
    indent = 4 if '<p>' in before else math.ceil(width(re.sub('<[^>]*>', '', before)))
    if 'class="block"' in before:
        limit = (DOCUMENT_WIDTH - 64) / 30

    def measure(line):          # the indent is written as one em wide blanks
        return width(line.replace('\u3000', '')) + line.count('\u3000')
    # inline tags take no room and stay with the character next to them
    units = re.findall(r'(?:<\w+>)*(?:[A-Za-z0-9.\-/]+|.)(?:</\w+>)*', text)
    plain = [C.INLINE.sub('', u) for u in units]
    marked = {i: u for i, u in enumerate(units)}
    for shorter in range(4):
        lines = wrap('\u3000' * indent + ''.join(plain), measure, limit - shorter).split('\n')
        if len(lines) == 1 or len(lines[-1]) > 3:
            break
    out, i = [], 0
    for line in lines:
        line, row = line.strip('\u3000'), ''
        while plain[i] == ' ' and not line.startswith(' '):
            i += 1
        while line:
            row, line, i = row + marked[i], line[len(plain[i]):], i + 1
        out.append(row)
    return '\r\n'.join(out)


def clause_break(text):
    """Put a space after the first clause, the only place the menu engine may break a line."""
    return re.sub('([，？！])(?=.)', r'\1 ', text, count=1)


def targets(name):
    return {r['id']: r['target'] for r in C.load(LOCALE / name)}


def literals(group):
    return {r['source']: r['target'] for r in C.load(LOCALE / 'literals.tsv') if r['group'] == group}


TABLES = ('strings.tsv', 'strings-3dotc.tsv', 'subtitles.tsv', 'literals.tsv')


def all_characters(names=TABLES):
    chars = set()
    for name in names:
        for row in C.load(LOCALE / name):
            chars |= set(row['target'])
    return chars


def build_text(game, patch, body_font):
    base, tc = game.text(BASE, LOC), game.text(TC, LOC)
    source, tc_source = C.parse_loc(base), C.parse_loc(tc)
    own = {k: v for k, v in tc_source.items() if source.get(k) != v}
    bad = C.check_strings(source, C.load(LOCALE / 'strings.tsv'))
    bad += C.check_strings(own, C.load(LOCALE / 'strings-3dotc.tsv'))
    if bad:
        sys.exit('\n'.join(bad))
    width = fonts.advance(body_font)
    strings = targets('strings.tsv')
    for key, value in strings.items():
        if 'vault' in key and len(value) > 20:
            strings[key] = wrap(value.replace('\\n', '\n'), width, VAULT_WIDTH)
        elif key.split(' ')[0] in DIALOGS:
            strings[key] = clause_break(value)
    patch.member(BASE, LOC, C.translate_loc(base, strings).encode('utf-8'))
    strings.update(targets('strings-3dotc.tsv'))
    patch.member(TC, LOC, C.translate_loc(tc, strings).encode('utf-8'))

    vault = C.translate_vault(game.text(BASE, 'vault/defs.json'), literals('vault'))
    json.loads(vault)
    patch.member(BASE, 'vault/defs.json', vault.encode('utf-8'))
    menu, credit = literals('menu'), literals('credits')
    for name in ('menu/vault/vault_folder.rml', 'menu/vault/vault_item.rml'):
        text = replace_once(game.text(BASE, name), '<div>Vault</div>', f'<div>{menu["Vault"]}</div>')
        patch.member(BASE, name, text.encode('utf-8'))
    name = 'menu/options/enhancements.rml'
    text = replace_once(game.text(TC, name), '>HUD Style<', f'>{menu["HUD Style"]}<')
    patch.member(TC, name, text.encode('utf-8'))
    for pack in (BASE, TC):
        text = C.translate_credits(game.text(pack, 'menu/credits.rml'), credit)
        text = replace_once(text, 'font-family: Limelight;', f'font-family: {MARQUEE};')
        patch.member(pack, 'menu/credits.rml', text.encode('utf-8'))
    text = replace_once(game.text(BASE, 'menu/loading.rml'), 'font-family: Limelight;',
                        f'font-family: {MARQUEE};')
    patch.member(BASE, 'menu/loading.rml', text.encode('utf-8'))


def build_documents(game, patch, font):
    """The two long texts of the vault, translated line by line."""
    rows, table, width = C.load(LOCALE / 'documents.tsv'), literals('document'), fonts.advance(font)
    for name, role in DOCUMENTS.items():
        member = f'vault/{name}.doc.html'
        source = C.document_lines(game.member(BASE, member))
        own = [r for r in rows if r['file'] == name]
        bad = C.check_document(name, source, own, table, role)
        if bad:
            sys.exit('\n'.join(bad))
        target, out = {int(r['line']): r['target'] for r in own}, []
        size = 28
        for n, (before, text, after) in source.items():
            size = 40 if 'font-size: 40dp' in before else size
            if n in target:
                text = wrap_document(before, target[n], width, size)
            elif text.strip('_'):
                text = C.document_heading(text, table)
            out.append(before + text + after)
            if before.count('<div') < after.count('</div'):
                size = 28
        patch.member(BASE, member, '\r\n'.join(out).encode('utf-8'))


def build_subtitles(game, patch):
    """English looks for NAME_en.srt before NAME.srt, so the originals can stay."""
    rows, bad = {}, []
    for row in C.load(LOCALE / 'subtitles.tsv'):
        rows.setdefault(row['file'], []).append(row)
    found = {}
    for path in game.folder.glob('**/movies/*.srt'):
        if not re.search(r'_(en|fr|de|es|it)$', path.stem):
            found[path.stem] = path
    if found.keys() != rows.keys():
        sys.exit(f'subtitle files differ: {sorted(found.keys() ^ rows.keys())}')
    for name, path in sorted(found.items()):
        source = C.parse_srt(C.decode(path.read_bytes()))
        bad += C.check_srt(name, source, rows[name])
        target = path.relative_to(game.folder).with_name(name + '_en.srt').as_posix()
        patch.file(target, C.translate_srt(source, rows[name]).encode('utf-8'))
    if bad:
        sys.exit('\n'.join(bad))


def build_mod_names(game, patch):
    names = literals('mods')
    for mod in ('ktr_3doenh', 'ktr_3dotc', 'ogpcmaps'):
        name = f'modbase/{mod}/mod.json'
        text = game.file(name).decode('utf-8')
        old = json.loads(text)['name-en']
        text = replace_once(text, f'"{old}"', f'"{names[old]}"')
        json.loads(text)
        patch.file(name, text.encode('utf-8'))
        patch.manifest['inputs'][name] = A.sha256_file(game.folder / name)


def build_fonts(game, patch, folder):
    """Return the finished fonts, whose widths are needed to wrap long texts."""
    chars, done = all_characters(), {}
    document = all_characters(['documents.tsv', 'literals.tsv'])
    for name, (donor, weight, size, family) in fonts.FONTS.items():
        pack = next(p for p in (BASE, TC, COMMON) if name in game.directory(p)[1])
        data = fonts.merge(game.member(pack, name), (folder / donor).read_bytes(),
                           document if name == DOCUMENT_FONT else chars, weight, size, family)
        patch.member(pack, name, data)
        done[name] = data
    return done


TARC = {BASE: 'graphics.tarc', TC: 'modbase/ktr_3dotc/graphics.tarc'}


def build_images(game, patch, folder, model, cache):
    """Write each picture to its pack and, where the game has a compressed copy
    in a texture archive, to that copy as well."""
    def loader(pack):
        def load(name):
            home = pack if name in game.directory(pack)[1] else BASE
            data = io.BytesIO(game.member(home, name))
            return np.asarray(Image.open(data).convert('RGBA')).astype(np.float64)
        return load
    mender = repair.Repair(model, cache)
    work = [(BASE, images.base_jobs(images.Pictures(loader(BASE), mender, folder))),
            (TC, images.stone_jobs(images.Pictures(loader(TC), mender, folder), range(1290, 1294)))]
    for pack, jobs in work:
        archive = TARC[pack]
        with open(game.folder / archive, 'rb') as f:
            entries, base = A.read_tarc(f)
            for _, job in jobs:
                for name, (before, after) in job().items():
                    patch.member(pack, name, images.png(game.member(pack, name), before, after))
                    if name.lower() not in entries:
                        continue
                    rec = entries[name.lower()][1]
                    if rec[8] != 16:
                        raise ValueError(f'{name}: texture format {rec[8]}')
                    f.seek(base + rec[1])
                    patch.texture(archive, name, bc3.patch(f.read(rec[2]), rec[5], rec[6], rec[7], before, after))


def check_inputs(game, folder, model):
    expected = json.loads(INPUTS.read_text('utf-8'))
    bad = [n for n, h in expected['game'].items() if A.sha256_file(game.folder / n) != h]
    bad += [n for n, h in expected['fonts'].items() if A.sha256_file(folder / n) != h]
    bad += [n for n, h in expected['model'].items() if A.sha256_file(model) != h]
    if bad:
        sys.exit('文件与支持的版本不同：' + '、'.join(bad))
    return expected['game']


def main():
    ap = argparse.ArgumentParser(description='生成《杀戮时刻：重生》简体中文补丁')
    ap.add_argument('--game', required=True, type=Path)
    ap.add_argument('--fonts', required=True, type=Path)
    ap.add_argument('--model', required=True, type=Path, help='lama_fp32.onnx')
    ap.add_argument('--cache', type=Path, default=ROOT / 'build' / 'repair')
    ap.add_argument('--out', type=Path, default=ROOT / 'dist' / 'patch')
    args = ap.parse_args()
    if (args.game / 'KillingTimeCN.json').exists():
        sys.exit('游戏里装着补丁，请先还原再构建')
    game, patch = Game(args.game), Patch(args.out)
    known = check_inputs(game, args.fonts, args.model)
    if args.out.exists():
        shutil.rmtree(args.out)
    made = build_fonts(game, patch, args.fonts)
    build_text(game, patch, made[MENU_FONT])
    build_documents(game, patch, made[DOCUMENT_FONT])
    build_subtitles(game, patch)
    build_mod_names(game, patch)
    build_images(game, patch, args.fonts, args.model, args.cache)
    for name in [*patch.manifest['kpf'], *patch.manifest['tarc']]:
        patch.manifest['inputs'][name] = known[name]
    text = json.dumps(patch.manifest, ensure_ascii=False, indent=1, sort_keys=True)
    patch.write(args.out / 'manifest.json', text.encode('utf-8'))
    print(f'完成：{args.out}')


if __name__ == '__main__':
    main()
