"""Rebuild the picture behind removed lettering with the LaMa inpainting network."""
import hashlib
from pathlib import Path

import cv2
import numpy as np

SIZE = 512


class Repair:
    def __init__(self, model, cache):
        self.model, self.net, self.cache = Path(model), None, Path(cache)

    def run(self, rgb, mask):
        """rgb (512, 512, 3) 0..255, mask (512, 512) bool."""
        key = hashlib.sha256(rgb.astype('<f4').tobytes() + mask.tobytes()).hexdigest()[:24]
        path = self.cache / (key + '.npy')
        if path.exists():
            return np.load(path).astype(np.float64)
        if self.net is None:
            self.net = cv2.dnn.readNetFromONNX(str(self.model))
        self.net.setInput(cv2.dnn.blobFromImage(rgb.astype(np.float32), 1 / 255), 'image')
        self.net.setInput(mask.astype(np.float32)[None, None], 'mask')
        out = np.clip(self.net.forward()[0].transpose(1, 2, 0), 0, 255).astype(np.float32)
        self.cache.mkdir(parents=True, exist_ok=True)
        np.save(path, out)
        return out.astype(np.float64)

    def fill(self, rgb, mask, box, feather=1.2, grain=True):
        """Return a copy of `rgb` whose masked pixels inside `box` are rebuilt.

        The box is resampled to the network's size, so give it an area of
        surrounding texture. Fine grain lost in resampling is put back.
        """
        x0, y0, x1, y1 = box
        crop, hole = rgb[y0:y1, x0:x1].astype(np.float32), mask[y0:y1, x0:x1]
        h, w = hole.shape
        s = SIZE / max(h, w)
        nw, nh = min(SIZE, round(w * s)), min(SIZE, round(h * s))
        how = cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC
        small = cv2.resize(crop, (nw, nh), interpolation=how)
        small_hole = cv2.resize(hole.astype(np.float32), (nw, nh), interpolation=cv2.INTER_LINEAR) > .02
        pad = (0, SIZE - nh, 0, SIZE - nw)
        small = cv2.copyMakeBorder(small, *pad, cv2.BORDER_REFLECT_101)
        small_hole = cv2.copyMakeBorder(small_hole.astype(np.uint8), *pad, cv2.BORDER_REFLECT_101) > 0
        made = self.run(np.clip(small, 0, 255), small_hole)[:nh, :nw].astype(np.float32)
        made = cv2.resize(made, (w, h), interpolation=cv2.INTER_CUBIC if s < 1 else cv2.INTER_AREA)
        if grain and s < 1:
            soft = cv2.resize(cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA), (w, h),
                              interpolation=cv2.INTER_CUBIC)
            near = cv2.dilate(hole.astype(np.uint8), np.ones((31, 31))) - cv2.dilate(
                hole.astype(np.uint8), np.ones((5, 5)))
            sigma = (crop - soft)[near > 0].std(0) if near.any() else 0
            made = made + np.random.default_rng(7).normal(0, 1, (h, w, 1)) * sigma
        blend = np.maximum(hole.astype(np.float32),
                           cv2.GaussianBlur(hole.astype(np.float32), (0, 0), feather) if feather else 0)
        out = rgb.astype(np.float64).copy()
        out[y0:y1, x0:x1] += (made - crop) * blend[..., None]
        return np.clip(out, 0, 255)


def grow(mask, radius):
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1,) * 2)
    return cv2.dilate(mask.astype(np.uint8), k) > 0


def smooth(rgb, mask, box, step=4, seed=7, tension=.05):
    """Rebuild a softly shaded surface: a stretched plate through the pixels around
    the hole, plus the surface's own fine grain."""
    from scipy.sparse import coo_matrix, diags
    from scipy.sparse.linalg import splu
    x0, y0, x1, y1 = box
    crop, hole = rgb[y0:y1, x0:x1].astype(np.float64), mask[y0:y1, x0:x1]
    h, w = hole.shape
    nh, nw = h // step, w // step
    known = (~hole).astype(np.float32)
    weight = cv2.resize(known, (nw, nh), interpolation=cv2.INTER_AREA)
    small = cv2.resize((crop * known[..., None]).astype(np.float32), (nw, nh), interpolation=cv2.INTER_AREA)
    free = weight < .999
    small = small / np.maximum(weight, 1e-6)[..., None]
    n, ids = nh * nw, np.arange(nh * nw).reshape(nh, nw)
    pairs = [(ids[:, 1:], ids[:, :-1]), (ids[1:], ids[:-1])]
    i = np.concatenate([np.r_[a.ravel(), b.ravel()] for a, b in pairs])
    j = np.concatenate([np.r_[b.ravel(), a.ravel()] for a, b in pairs])
    adj = coo_matrix((np.ones(len(i)), (i, j)), (n, n)).tocsr()
    lap = diags(np.asarray(adj.sum(1)).ravel()) - adj
    system, f = (lap @ lap + tension * lap).tocsr(), free.ravel()
    values = small.reshape(n, 3).astype(np.float64)
    solved = splu(system[f][:, f].tocsc()).solve(-(system[f][:, ~f] @ values[~f]))
    values[f] = np.clip(solved, 0, 255)
    made = cv2.resize(values.reshape(nh, nw, 3), (w, h), interpolation=cv2.INTER_CUBIC)
    rest = crop - cv2.GaussianBlur(crop, (0, 0), 1.5)
    near = grow(hole, 12) & ~grow(hole, 4)
    sigma = np.median(np.abs(rest[near]), 0) * 1.48
    made += np.random.default_rng(seed).normal(0, 1, (h, w, 1)) * sigma
    blend = np.maximum(hole, cv2.GaussianBlur(hole.astype(np.float64), (0, 0), 2))[..., None]
    out = rgb.astype(np.float64).copy()
    out[y0:y1, x0:x1] += (made - crop) * blend
    return np.clip(out, 0, 255)
