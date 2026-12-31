"""Add the Chinese glyphs the translation needs to copies of the game's own fonts."""
import io

from fontTools import subset
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib import instancer

# game font: (donor file, weight for variable donors, size in em, new family name)
# Limelight is a reserved font name, so the merged copy gets its own name and the
# two pages that ask for it are changed to match (see build.py).
FONTS = {
    'fonts/GranaPadano-W0XA.ttf': ('LXGWMarkerGothic-Regular.ttf', None, 1.0, None),
    'fonts/Ovo-Regular.ttf': ('NotoSerifSC-VF.ttf', 600, 0.98, None),
    'fonts/Limelight-1XzM.ttf': ('NotoSerifSC-VF.ttf', 900, 0.96, 'KT Marquee CN'),
    'fonts/GraceRefreshed.ttf': ('LXGWMarkerGothic-Regular.ttf', None, 0.92, None),
    # the program draws every movie subtitle with this one
    'fonts/RobotoMono-Bold.ttf': ('NotoSansSC-VF.ttf', 700, 1.0, None),
    # the vault documents; this font is variable, see WEIGHTS
    'fonts/OpenSans.ttf': ('NotoSansSC-VF.ttf', 400, 1.0, None),
}
# weights of the Chinese glyphs in a variable game font, and the positions on its
# normalised weight axis where they apply (SemiBold and ExtraBold)
WEIGHTS = {600: (0.0, 0.3177490234375, 1.0), 800: (0.3177490234375, 1.0, 1.0)}


def donor(data, chars, weight):
    font = TTFont(io.BytesIO(data))
    opts = subset.Options(layout_features=[], hinting=False, notdef_outline=True)
    sub = subset.Subsetter(opts)
    sub.populate(unicodes=map(ord, chars))
    sub.subset(font)
    if weight is not None:
        font = instancer.instantiateVariableFont(font, {'wght': weight})
    return font


def bounds(font, char):
    glyphs = font.getGlyphSet()
    pen = BoundsPen(glyphs)
    glyphs[font.getBestCmap()[ord(char)]].draw(pen)
    return pen.bounds


def outline(font, char, scale, dy):
    glyphs, pen = font.getGlyphSet(), TTGlyphPen(None)
    recording = DecomposingRecordingPen(glyphs)
    glyphs[font.getBestCmap()[ord(char)]].draw(recording)
    recording.replay(TransformPen(pen, (scale, 0, 0, scale, 0, dy)))
    return pen.glyph()


def variations(base, heavier):
    """Point movements that turn the outline `base` into each heavier one."""
    out = []
    for weight, glyph in heavier.items():
        if glyph.endPtsOfContours != base.endPtsOfContours:
            raise ValueError('outlines of the donor weights do not match')
        moves = [(x - a, y - b) for (a, b), (x, y) in zip(base.coordinates, glyph.coordinates)]
        out.append(TupleVariation({'wght': WEIGHTS[weight]}, moves + [(0, 0)] * 4))
    return out


def merge(game, donor_data, chars, weight, size, family=None):
    """Return font bytes: `game` with every missing character of `chars` added.

    Existing glyphs, metrics and line height stay as they are, so the other
    languages look the same as before.
    """
    font = TTFont(io.BytesIO(game))
    have = font.getBestCmap()
    chars = sorted(c for c in set(chars) if ord(c) not in have and ord(c) > 0x20)
    src = donor(donor_data, chars + ['国'], weight)
    cmap = src.getBestCmap()
    lost = [c for c in chars if ord(c) not in cmap]
    if lost:
        raise ValueError('donor font lacks ' + ''.join(lost))

    upm = font['head'].unitsPerEm
    scale = size * upm / src['head'].unitsPerEm
    # centre the ideographs on the capital letters
    cap = bounds(font, 'H')
    box = bounds(src, '国')
    dy = round((cap[1] + cap[3]) / 2 - scale * (box[1] + box[3]) / 2)

    glyphs, order = src.getGlyphSet(), font.getGlyphOrder()
    heavy = {w: donor(donor_data, chars, w) for w in WEIGHTS} if 'gvar' in font else {}
    glyf, hmtx = font['glyf'], font['hmtx']
    for name in ('hdmx', 'VDMX', 'LTSH', 'DSIG', 'FFTM'):
        if name in font:
            del font[name]
    added = {}
    for c in chars:
        name = f'uni{ord(c):04X}'
        if name in glyf.glyphs:
            name += '.cn'
        glyph = outline(src, c, scale, dy)
        if heavy:
            font['gvar'].variations[name] = variations(
                glyph, {w: outline(f, c, scale, dy) for w, f in heavy.items()})
            font['HVAR'].table.AdvWidthMap.mapping[name] = 0xFFFFFFFF   # width never varies
        glyph.recalcBounds(glyf)
        order.append(name)
        glyf.glyphs[name] = glyph
        hmtx.metrics[name] = (round(glyphs[cmap[ord(c)]].width * scale), getattr(glyph, 'xMin', 0))
        added[ord(c)] = name
    font.setGlyphOrder(order)
    glyf.glyphOrder = order
    for table in font['cmap'].tables:
        if table.isUnicode() and table.format in (4, 12):
            table.cmap.update(added)
    font['post'].formatType = 3.0
    if family:
        for rec in list(font['name'].names):
            if rec.nameID in (1, 3, 4, 6, 16):
                font['name'].setName(family.replace(' ', '') if rec.nameID == 6 else family,
                                     rec.nameID, rec.platformID, rec.platEncID, rec.langID)
    out = io.BytesIO()
    font['head'].modified = font['head'].created
    font.recalcTimestamp = False
    font.save(out)
    return out.getvalue()


def advance(data):
    """Return a function giving the width of a string in em."""
    font = TTFont(io.BytesIO(data))
    cmap, hmtx, upm = font.getBestCmap(), font['hmtx'], font['head'].unitsPerEm

    def width(text):
        return sum(hmtx[cmap.get(ord(c), '.notdef')][0] for c in text) / upm
    return width
