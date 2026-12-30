"""Add files to the game's archives by appending, so that undoing is a truncation.

.kpf  - stored zip. New members and a new central directory go after the old end
        of file; the old directory stays in the file as unused bytes.
.tarc - texture archive: 'TARC', version, count, u64 offset of the data, then one
        96-byte entry per texture. New pixels go to the end of the file and the
        entry is pointed at them.
"""
import binascii
import hashlib
import os
import struct

EOCD = struct.Struct('<4sHHHHIIH')
CENTRAL = struct.Struct('<4sHHHHHHIIIHHHHHII')
LOCAL = struct.Struct('<4sHHHHHIIIHH')
TARC_HEAD = struct.Struct('<4sIIQ')
TARC_ENTRY = struct.Struct('<64sQI10H')
DOS_DATE = (1 << 5) | 1 | (45 << 9)          # fixed date, keeps the output reproducible


def read_directory(f):
    """Return (list of (name, raw central record), directory offset) of a .kpf."""
    f.seek(0, os.SEEK_END)
    size = f.tell()
    f.seek(size - EOCD.size)
    sig, _, _, _, count, length, offset, comment = EOCD.unpack(f.read(EOCD.size))
    if sig != b'PK\5\6' or comment or offset + length + EOCD.size != size:
        raise ValueError('not a plain .kpf archive')
    f.seek(offset)
    raw, pos, out = f.read(length), 0, []
    for _ in range(count):
        rec = CENTRAL.unpack_from(raw, pos)
        end = pos + CENTRAL.size + rec[10] + rec[11] + rec[12]
        name = raw[pos + CENTRAL.size:pos + CENTRAL.size + rec[10]].decode('utf-8')
        out.append((name, raw[pos:end]))
        pos = end
    return out, offset


def read_member(f, record):
    rec = CENTRAL.unpack_from(record)
    if rec[4]:
        raise ValueError('compressed member')
    f.seek(rec[16])
    local = LOCAL.unpack(f.read(LOCAL.size))
    f.seek(local[9] + local[10], os.SEEK_CUR)
    return f.read(rec[8])


def kpf_tail(entries, start, files):
    """Bytes to append at offset `start`. `files` is {name: data}."""
    lookup = {name.lower(): i for i, (name, _) in enumerate(entries)}
    entries, out, pos = list(entries), [], start
    for name in sorted(files):
        data = files[name]
        index = lookup.get(name.lower())
        stored = entries[index][0] if index is not None else name
        raw = stored.encode('utf-8')
        crc = binascii.crc32(data)
        local = LOCAL.pack(b'PK\3\4', 20, 0, 0, 0, DOS_DATE, crc, len(data), len(data), len(raw), 0)
        central = CENTRAL.pack(b'PK\1\2', 20, 20, 0, 0, 0, DOS_DATE, crc, len(data), len(data),
                               len(raw), 0, 0, 0, 0, 0x20, pos) + raw
        out += [local, raw, data]
        pos += len(local) + len(raw) + len(data)
        if index is None:
            entries.append((stored, central))
        else:
            entries[index] = (stored, central)
    directory = b''.join(record for _, record in entries)
    if pos + len(directory) >= 1 << 31 or len(entries) > 0x7fff:
        raise ValueError('archive would exceed what the game can read')
    out += [directory, EOCD.pack(b'PK\5\6', 0, 0, len(entries), len(entries), len(directory), pos, 0)]
    return b''.join(out)


def read_tarc(f):
    """Return ({name: (entry offset, fields)}, data offset)."""
    f.seek(0)
    magic, version, count, base = TARC_HEAD.unpack(f.read(TARC_HEAD.size))
    if magic != b'TARC' or version != 2:
        raise ValueError('unknown texture archive')
    raw, out = f.read(count * TARC_ENTRY.size), {}
    for i in range(count):
        rec = TARC_ENTRY.unpack_from(raw, i * TARC_ENTRY.size)
        name = rec[0].split(b'\0')[0].decode('ascii').replace('\\', '/')
        out[name.lower()] = (TARC_HEAD.size + i * TARC_ENTRY.size, rec)
    return out, base


def tarc_patch(entries, base, size, textures):
    """Return (tail bytes, {entry offset: (old entry, new entry)}).

    `textures` is {name: pixel data}; size and format must match the original.
    """
    tail, edits, pos = [], {}, size
    pad = -pos % 16
    tail.append(bytes(pad))
    pos += pad
    for name in sorted(textures):
        where, rec = entries[name.lower()]
        data = textures[name]
        if len(data) != rec[2]:
            raise ValueError(f'{name}: {len(data)} bytes, expected {rec[2]}')
        new = (rec[0], pos - base) + rec[2:]
        edits[where] = (TARC_ENTRY.pack(*rec), TARC_ENTRY.pack(*new))
        tail.append(data)
        pos += len(data)
        pad = -pos % 16
        tail.append(bytes(pad))
        pos += pad
    return b''.join(tail), edits


def sha256_file(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()
