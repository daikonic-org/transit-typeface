"""Balance fraction components at each master, leaving standalone scripts intact."""

import json
from copy import deepcopy

from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from font_feature_tools import append_glyph, expanded_variations

from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.recordingPen import DecomposingRecordingPen

from code_fractions import SINGLE_SCALE, VULGAR, vulgar_parts
from code_math import translated
from code_unicode_operators import install_operator_masters
from fraction_spacing import fit_compact
from fraction_geometry import TYPED_SCALE, centered_slash, stem
from italic_returns import raw_outline
from proportional_fractions import assemble_fractions
from sans_direct_weight import direct_points
from specimens import ROOT
from system_accents import install_masters
from system_italic import designspace

STEM_RATIO = .75


def digit(gs, name, change, settings, *, precision=1):
    pen = TTGlyphPen(None)
    recording = DecomposingRecordingPen(gs)
    gs[name].draw(recording)
    recording.replay(pen)
    glyph = pen.glyph()
    glyph.coordinates *= precision
    glyph.coordinates = direct_points(glyph, change * precision, settings["horizontal_growth_ratio"],
                                      settings["miter_limit"], 0)
    glyph.coordinates *= 1 / precision
    return glyph


def slash(gs, thickness):
    # Preserve the existing rise and run across widths and italic styles.
    path = raw_outline(gs, "fraction")
    _, low, _, high = path.bounds
    assert low == 0
    run = path.bounds[2] - max(x for x, y in path.points if y == low)
    return centered_slash(gs["fraction"].width, high, run, thickness)


def balance(font, family):
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=loc) for loc in locations]
    settings = json.loads((ROOT / "recipes/weights.json").read_text())["defaults"]
    cmap = font.getBestCmap()
    digits = {str(i): cmap[ord(str(i))] for i in range(10)}
    target = [STEM_RATIO * stem(gs, digits["0"]) for gs in masters]

    def replace(name, drawings):
        points = [g.coordinates for g in drawings]
        install_masters(font, font, name, drawings[default], points, model, default)

    rows = []
    for suffix in (".numr", ".dnom"):
        row = {d: name + suffix for d, name in digits.items()}
        rows.append(row)
        # One delta per row keeps the inherited differences between digits.
        changes = [t - stem(gs, row["0"]) for gs, t in zip(masters, target, strict=True)]
        for name in row.values():
            replace(name, [digit(gs, name, delta, settings)
                           for gs, delta in zip(masters, changes, strict=True)])
    slashes = []
    for gs, thickness in zip(masters, target, strict=True):
        pen = TTGlyphPen(None)
        slash(gs, thickness).draw(pen)
        slashes.append(pen.glyph())
    replace("fraction", slashes)
    if family != "Code":
        assemble_fractions(font, masters, model, default, {ord(c): v for c, v in VULGAR.items()})
        return

    # Code's single-cell fractions scale the same parts used by the typed run.
    # Scale the slash thickness with the digits while preserving its height.
    def compact(gs, thickness):
        outlines = {"fraction.compact": slash(gs, thickness * SINGLE_SCALE)}
        parts = vulgar_parts(gs, *rows, font["OS/2"].sCapHeight, translated("fraction.compact"))
        fit_compact(gs, outlines["fraction.compact"], parts)
        return outlines, parts

    install_operator_masters(font, [compact(gs, t) for gs, t in zip(masters, target, strict=True)],
                             model, default, metrics=expanded_variations(font, "space"))

    # Freeze only the small components actually used in one-cell fractions.
    # The regular numr/dnom glyphs have more room in a typed fraction.
    for char in VULGAR:
        for part in font["glyf"][cmap[ord(char)]].components:
            base = part.glyphName
            if base == "fraction.compact":
                continue
            name = base + ".compact"
            if name not in font["glyf"]:
                append_glyph(font, name, deepcopy(font["glyf"][base]),
                             deepcopy(font["gvar"].variations[base]), font["hmtx"][base][0], base)
            part.glyphName = name

    def enlarge(gs, name, anchor, thickness):
        # Offset before scaling to cancel growth in the stroke, keeping height
        # anchored at the baseline or cap line.
        ratio = TYPED_SCALE
        reference = "zero" + name[name.index("."):]
        change = thickness / ratio - stem(gs, reference + ".compact")
        g = digit(gs, name, change, settings | {"horizontal_growth_ratio": 1}, precision=1024)
        center = gs[name].width / 2
        g.coordinates = GlyphCoordinates(
            (center + ratio * (x - center), anchor + ratio * (y - anchor))
            for x, y in g.coordinates)
        g.coordinates.toInt()
        return g

    for row, anchor in zip(rows, (font["OS/2"].sCapHeight, 0), strict=True):
        for name in row.values():
            replace(name, [enlarge(gs, name, anchor, t)
                           for gs, t in zip(masters, target, strict=True)])
