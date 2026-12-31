"""Translation tables: read the game's text formats and write them back in Chinese."""
import csv
import hashlib
import re

ENTRY = re.compile(r'^(?P<head>[ \t]*(?P<name>\w+)(?P<plat>[ \t]*<[^>]*>)?[ \t]*=[ \t]*")'
                   r'(?P<text>(?:[^"\\]|\\.)*)(?P<tail>")', re.M)
PLACEHOLDER = re.compile(r'@\w+@|\$\w+\$|%[ds]|\{\w*\}')
VAULT_TITLE = re.compile(r'("title"\s*:\s*")([^"$][^"]*)(")')
CREDIT = re.compile(r'(<(?:div|span) class="(?:ct|ch|cr|cn)">)([^<]+)(</)')


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def decode(data):
    return data.decode('utf-8-sig').replace('\r\n', '\n')


def load(path):
    with open(path, encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE))


def save(path, fields, rows):
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fields, delimiter='\t', quoting=csv.QUOTE_NONE,
                           quotechar=None, lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


# --- localization/loc_*.txt: values may contain real line breaks -------------

def entry_id(m):
    return m['name'] + (' ' + m['plat'].strip() if m['plat'] else '')


def parse_loc(text):
    out = {}
    for m in ENTRY.finditer(text):
        key = entry_id(m)
        if key in out:
            raise ValueError(f'duplicate id {key}')
        out[key] = m['text']
    return out


def translate_loc(text, target):
    """target: {id: text}; every entry of the file must be present."""
    def sub(m):
        return m['head'] + target[entry_id(m)].replace('\\n', '\n') + m['tail']
    return ENTRY.sub(sub, text)


def sentence_problems(text):
    """Interface text: a sentence without a comma does not end in a full stop."""
    parts = re.findall(r'[^。！？]*[。！？]|[^。！？]+$', text)
    return [p for p in parts if p.endswith('。') and not re.search('[，、,]', p)]


def text_problems(key, src, dst, role):
    bad = []
    if not dst.strip():
        bad.append(f'{key}: empty translation')
    if sorted(PLACEHOLDER.findall(src)) != sorted(PLACEHOLDER.findall(dst)):
        bad.append(f'{key}: placeholders differ')
    if '"' in dst or re.search(r'\\(?!n)', dst):
        bad.append(f'{key}: straight quote or unknown escape')
    if '—' in dst:
        bad.append(f'{key}: dash is not allowed')
    if role == 'other':
        bad += [f'{key}: full stop without a comma: {p}' for p in sentence_problems(dst)]
    return bad


def check_strings(source, rows):
    table = {r['id']: r for r in rows}
    bad = [f'{r}: duplicate row' for r in table if sum(x['id'] == r for x in rows) > 1]
    bad += [f'{k}: missing translation' for k in source.keys() - table.keys()]
    bad += [f'{k}: not in the game file' for k in table.keys() - source.keys()]
    for k in source.keys() & table.keys():
        r = table[k]
        if r['source_sha256'] != sha(source[k]):
            bad.append(f'{k}: source text changed, review the translation')
        bad += text_problems(k, source[k], r['target'], r['role'])
    return sorted(bad)


# --- subtitles ---------------------------------------------------------------

def parse_srt(text):
    """Return [(number, start, end, text)]."""
    out = []
    for block in re.split(r'\n\s*\n', text.strip()):
        lines = block.split('\n')
        start, end = lines[1].split(' --> ')
        out.append((int(lines[0]), start.strip(), end.strip(), '\n'.join(lines[2:])))
    return out


def cue_range(cues):
    first, _, last = cues.partition('-')
    return int(first), int(last or first)


def seconds(stamp):
    h, m, s = stamp.replace(',', '.').split(':')
    return int(h) * 3600 + int(m) * 60 + float(s)


def group_sha(source, first, last):
    return sha('\n'.join(t for n, _, _, t in source if first <= n <= last))


def check_srt(name, source, rows):
    bad, covered = [], []
    by = {c[0]: c for c in source}
    for r in rows:
        first, last = cue_range(r['cues'])
        covered += range(first, last + 1)
        if not {first, last} <= by.keys():
            bad.append(f'{name} {r["cues"]}: no such cue')
            continue
        if r['source_sha256'] != group_sha(source, first, last):
            bad.append(f'{name} {r["cues"]}: source text changed, review the translation')
        bad += text_problems(f'{name} {r["cues"]}', '', r['target'], 'dialogue')
        if max(map(len, r['target'].split('\\n'))) > 28:
            bad.append(f'{name} {r["cues"]}: line longer than 28 characters')
    if covered != [c[0] for c in source]:
        bad.append(f'{name}: cues are missing, repeated or out of order')
    return bad


def translate_srt(source, rows):
    by = {c[0]: c for c in source}
    out = []
    for i, r in enumerate(rows, 1):
        first, last = cue_range(r['cues'])
        body = r['target'].replace('\\n', '\n')
        out.append(f'{i}\n{by[first][1]} --> {by[last][2]}\n{body}\n')
    return '\n'.join(out)


# --- literals inside menu files and vault/defs.json --------------------------

def vault_title(title, table):
    """'120 : Tess, Duncan & Hargrove' and 'Attic (1) *' are built from parts."""
    m = re.fullmatch(r'(\d[\w.]*) : (.+?)( \*)?', title)
    if m:
        names = [table[n] for n in re.split(r', | & ', m[2])]
        head = '、'.join(names[:-1])
        return f'{m[1]}：' + (head + '与' if head else '') + names[-1] + (m[3] or '')
    if title in table:
        return table[title]
    m = re.fullmatch(r'(.+?)( \(\d+\))?( \*)?', title)
    return table[m[1]] + (m[2] or '').replace(' (', '（').replace(')', '）') + (m[3] or '')


def translate_vault(text, table):
    return VAULT_TITLE.sub(lambda m: m[1] + vault_title(m[2], table) + m[3], text)


def translate_credits(text, table):
    """Names stay as they are; everything listed in the table is replaced."""
    return CREDIT.sub(lambda m: m[1] + table.get(m[2].strip(), m[2]) + m[3], text)


def untranslated_headings(text, table):
    return sorted({m[2].strip() for m in CREDIT.finditer(text)
                   if 'class="cn"' not in m[1] and m[2].strip() not in table})


# --- vault documents: one table row per line of text ---------------------------

LINE = re.compile(r'^((?:\s|<(?:div|p)\b[^>]*>)*)(.*?)((?:\s|</(?:div|p)>)*)$')
SCENE = re.compile(r'(?:\d+\.(?:A?\d+\.)?)?[^A-Za-z]*')
INLINE = re.compile(r'</?(?:b|u)>')


def document_lines(data):
    """Return {line number: (markup before, text, markup after)}."""
    lines = data.decode('utf-8').replace('\r\n', '\n').split('\n')
    return {i: LINE.match(line).groups() for i, line in enumerate(lines, 1)}


def document_heading(text, table):
    """'132.  INT. RANDOM - TESS &amp; BYRON' is built from parts; None for other text."""
    plain = INLINE.sub('', text)
    for part in sorted(table, key=len, reverse=True):
        plain = plain.replace(part, '')
    if not SCENE.fullmatch(plain.replace('&amp;', '')):
        return None
    for part in sorted(table, key=len, reverse=True):
        text = text.replace(part, table[part])
    return re.sub(', (?=\\D)', '、', text.replace(' &amp; ', '与'))


def document_rows(source, table):
    """Line numbers that need a translation."""
    return [n for n, (_, text, _) in source.items()
            if text.strip('_') and document_heading(text, table) is None]


def check_document(name, source, rows, table, role):
    bad = []
    if [int(r['line']) for r in rows] != document_rows(source, table):
        want = set(document_rows(source, table)) ^ {int(r['line']) for r in rows}
        bad.append(f'{name}: lines are missing, repeated or out of order: {sorted(want)}')
    for r in rows:
        text, dst, key = source[int(r['line'])][1], r['target'], f'{name} {r["line"]}'
        if r['source_sha256'] != sha(text):
            bad.append(f'{key}: source text changed, review the translation')
        if sorted(INLINE.findall(text)) != sorted(INLINE.findall(dst)):
            bad.append(f'{key}: markup differs')
        dst = INLINE.sub('', dst)
        if re.search('[<>&]', dst):
            bad.append(f'{key}: unexpected markup')
        bad += text_problems(key, '', dst, role)
    return bad
