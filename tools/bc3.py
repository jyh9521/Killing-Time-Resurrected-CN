"""BC3 (DXT5) blocks and mip chains, as stored in the texture archive.

Only blocks that really change are encoded again; every other block keeps the
bytes shipped with the game, so untouched parts stay bit-exact in all mips.
"""
import numpy as np


def _expand565(c):
    c = c.astype(np.int32)
    r, g, b = c >> 11 & 31, c >> 5 & 63, c & 31
    return np.stack([r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2], -1)


def _pack565(c):
    c = np.clip(c, 0, 255)
    r, g, b = (np.rint(c[..., i] * m / 255).astype(np.int32) for i, m in enumerate((31, 63, 31)))
    return (r << 11 | g << 5 | b).astype(np.uint16)


def _palette(c0, c1):
    a, b = _expand565(c0), _expand565(c1)
    return np.stack([a, b, (2 * a + b) // 3, (a + 2 * b) // 3], 1)


def _alphas(a0, a1):
    a0, a1 = a0.astype(np.int32)[:, None], a1.astype(np.int32)[:, None]
    k = np.arange(1, 7)
    eight = ((7 - k) * a0 + k * a1) // 7
    k = np.arange(1, 5)
    six = np.concatenate([((5 - k) * a0 + k * a1) // 5, a0 * 0, a0 * 0 + 255], 1)
    return np.concatenate([a0, a1, np.where(a0 > a1, eight, six)], 1)


def decode(data, w, h):
    """RGBA array covering whole blocks (width and height rounded up to 4)."""
    bw, bh = (w + 3) // 4, (h + 3) // 4
    raw = np.frombuffer(data, np.uint8).reshape(bw * bh, 16)
    alpha = _alphas(raw[:, 0], raw[:, 1])
    bits = sum(raw[:, 2 + i].astype(np.uint64) << np.uint64(8 * i) for i in range(6))
    order = np.stack([(bits >> np.uint64(3 * i)) & np.uint64(7) for i in range(16)], 1).astype(np.int64)
    c = raw[:, 8:12].copy().view('<u2')
    pal = _palette(c[:, 0], c[:, 1])
    ci = np.stack([raw[:, 12 + i // 4] >> (2 * (i % 4)) & 3 for i in range(16)], 1).astype(np.int64)
    out = np.zeros((bw * bh, 16, 4), np.uint8)
    out[..., :3] = np.take_along_axis(pal, ci[..., None], 1)
    out[..., 3] = np.take_along_axis(alpha, order, 1)
    return out.reshape(bh, bw, 4, 4, 4).swapaxes(1, 2).reshape(bh * 4, bw * 4, 4)


def _blocks(image):
    h, w = image.shape[:2]
    return image.reshape(h // 4, 4, w // 4, 4, 4).swapaxes(1, 2).reshape(-1, 16, 4)


def encode_blocks(blocks):
    """Encode (n, 16, 4) RGBA pixels to (n, 16) bytes."""
    n = len(blocks)
    rgb, alpha = blocks[..., :3].astype(np.float64), blocks[..., 3].astype(np.int32)
    weight = np.where(alpha > 0, 1.0, 1e-4)[..., None]
    mean = (rgb * weight).sum(1, keepdims=True) / weight.sum(1, keepdims=True)
    d = (rgb - mean) * weight
    _, vec = np.linalg.eigh(np.einsum('nij,nik->njk', d, d))
    axis = vec[:, :, -1]
    t = np.einsum('nij,nj->ni', rgb - mean, axis)
    seen = np.where(weight[..., 0] == 1, t, np.nan)
    seen = np.where(np.isnan(seen).all(1, keepdims=True), 0, seen)
    lo, hi = np.nanmin(seen, 1), np.nanmax(seen, 1)
    best, best_err = np.zeros((n, 8), np.uint8), np.full(n, np.inf)
    e0, e1 = mean[:, 0] + axis * hi[:, None], mean[:, 0] + axis * lo[:, None]
    for step in range(6):
        c0, c1 = _pack565(e0), _pack565(e1)
        c0, c1 = np.maximum(c0, c1), np.minimum(c0, c1)
        pal = _palette(c0, c1)
        dist = ((rgb[:, :, None] - pal[:, None]) ** 2).sum(-1)
        dist[c0 == c1, :, 1:] = np.inf              # equal ends: index 0 only
        idx = dist.argmin(-1)
        err = (np.take_along_axis(dist, idx[..., None], -1)[..., 0] * weight[..., 0]).sum(1)
        new = np.zeros((n, 8), np.uint8)
        new[:, :4] = np.stack([c0, c1], 1).astype('<u2').view(np.uint8).reshape(n, 4)
        for i in range(16):
            new[:, 4 + i // 4] |= (idx[:, i] << (2 * (i % 4))).astype(np.uint8)
        better = err < best_err
        best[better], best_err[better] = new[better], err[better]
        # least squares ends for the chosen indices
        u = np.array([1, 0, 2 / 3, 1 / 3])[idx]
        w = weight[..., 0]
        aa, bb, ab = (w * u * u).sum(1), (w * (1 - u) ** 2).sum(1), (w * u * (1 - u)).sum(1)
        det = aa * bb - ab * ab
        ok = det > 1e-6
        det = np.where(ok, det, 1)[:, None]
        x = (rgb * (w * u)[..., None]).sum(1)
        y = (rgb * (w * (1 - u))[..., None]).sum(1)
        ends = _expand565(c0), _expand565(c1)
        e0 = np.where(ok[:, None], (x * bb[:, None] - y * ab[:, None]) / det, ends[0])
        e1 = np.where(ok[:, None], (y * aa[:, None] - x * ab[:, None]) / det, ends[1])

    out = np.zeros((n, 16), np.uint8)
    out[:, 8:] = best
    chosen, chosen_err = np.zeros((n, 8), np.uint8), np.full(n, np.inf)
    inner = np.where((alpha > 0) & (alpha < 255), alpha, -1)
    mid_hi = inner.max(1)
    mid_lo = np.where(inner < 0, 999, inner).min(1)
    empty = mid_hi < 0
    six = np.where(empty, 0, mid_lo), np.where(empty, 255, mid_hi)
    for a0, a1 in ((alpha.max(1), alpha.min(1)), six):
        pal = _alphas(a0, a1)
        dist = (alpha[:, :, None] - pal[:, None]) ** 2
        idx = dist.argmin(-1)
        err = np.take_along_axis(dist, idx[..., None], -1)[..., 0].sum(1)
        bits = np.zeros(n, np.uint64)
        for i in range(16):
            bits |= idx[:, i].astype(np.uint64) << np.uint64(3 * i)
        new = np.zeros((n, 8), np.uint8)
        new[:, 0], new[:, 1] = a0, a1
        for i in range(6):
            new[:, 2 + i] = (bits >> np.uint64(8 * i) & np.uint64(255)).astype(np.uint8)
        better = err < chosen_err
        chosen[better], chosen_err[better] = new[better], err[better]
    out[:, :8] = chosen
    return out


def mip_sizes(w, h, count):
    return [(max(1, w >> i), max(1, h >> i)) for i in range(count)]


def _half(a):
    """Box filter to the next mip."""
    h, w = a.shape[:2]
    if w > 1:
        a = (a[:, 0:w // 2 * 2:2] + a[:, 1:w // 2 * 2:2]) / 2
    if h > 1:
        a = (a[0:h // 2 * 2:2] + a[1:h // 2 * 2:2]) / 2
    return a


def patch(data, w, h, mips, before, after):
    """Return `data` with the difference between two RGBA images applied."""
    old, new = before.astype(np.float64), after.astype(np.float64)
    out, pos = bytearray(data), 0
    for mw, mh in mip_sizes(w, h, mips):
        size = (mw + 3) // 4 * ((mh + 3) // 4) * 16
        chunk = bytes(out[pos:pos + size])
        delta = np.abs(new - old).max(-1) >= 0.5
        if delta.any():
            current = decode(chunk, mw, mh)
            full = current.copy()
            shape = (min(mh, new.shape[0]), min(mw, new.shape[1]))
            area = delta[:shape[0], :shape[1]]
            full[:shape[0], :shape[1]][area] = np.clip(np.rint(new[:shape[0], :shape[1]][area]), 0, 255)
            changed = (full != current).any(-1)
            bh, bw = changed.shape[0] // 4, changed.shape[1] // 4
            where = np.flatnonzero(changed.reshape(bh, 4, bw, 4).any((1, 3)).ravel())
            raw = np.frombuffer(chunk, np.uint8).reshape(-1, 16).copy()
            raw[where] = encode_blocks(_blocks(full)[where])
            out[pos:pos + size] = raw.tobytes()
        pos += size
        old, new = _half(old), _half(new)
    if pos != len(data):
        raise ValueError(f'mip chain is {pos} bytes, archive has {len(data)}')
    return bytes(out)
