"""Fit the Unicode counterparts of Code's ASCII operators into one cell."""

from math import hypot, sqrt

from fontTools.misc.roundTools import otRound
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import OVERLAP_COMPOUND

from code_enclosure_ligatures import rectangle
from code_math import reflect, translated
from code_outlines import equal_bars, polygon
from code_syntax_build import syntax_names
from font_feature_tools import append_glyph
from italic_returns import raw_outline
from kern_clearance import ink_extents
from sans_baseline_trial import build_variations
from system_italic import designspace


SYMBOLS = {char: f"uni{ord(char):04X}" for char in "↠↞≡≢≔∷⊢⊨◇□"}
ARROW_SHAFT = "operator.twoHeadShaft"
ASSIGNMENT_BARS = "operator.unicodeAssignmentBars"


def two_headed_arrow(glyphs, cell, axis, rule):
    head = "operator.arrowHead.short"
    outline = raw_outline(glyphs, head)
    rows = ink_extents(outline, step=1)
    pitch = max(right - left for left, right in rows.values()) + .06 * cell
    left, tip = .085 * cell, .915 * cell
    inner_tip = tip - pitch
    low, high = rule
    join = max(x for row, (x, _) in rows.items() if low <= row + axis < high)
    shaft = rectangle(left, low, inner_tip + join + 2, high)
    parts = (translated(ARROW_SHAFT), translated(head, inner_tip, axis), translated(head, tip, axis))
    return shaft, parts


def turnstile(stem, bands, cell):
    stem_left, bottom, stem_right, top = stem
    left, right = .10 * cell, .90 * cell
    inside = left + stem_right - stem_left
    points = [(left, bottom), (left, top), (inside, top)]
    for low, high in sorted(bands, reverse=True):
        points.extend(((inside, high), (right, high), (right, low), (inside, low)))
    points.append((inside, bottom))
    return polygon(points)


def enclosures(glyphs, cell, axis):
    radius = .37 * cell
    middle = cell / 2

    def inner(name):
        return min(raw_outline(glyphs, name).contours, key=lambda path: path.area).bounds

    logic_box = "bracketleft_bracketright.liga"
    left, bottom, _, _ = raw_outline(glyphs, logic_box).bounds
    inner_left, inner_bottom, _, _ = inner(logic_box)
    stem, rule = inner_left - left, inner_bottom - bottom
    square = rectangle(middle - radius, axis - radius, middle + radius, axis + radius)
    inset = rectangle(middle - radius + stem, axis - radius + rule,
                      middle + radius - stem, axis + radius - rule)
    square.addPath(inset.transform(1, 0, 0, -1, 0, 2 * axis))

    logic_diamond = "less_greater.liga"
    left, bottom, right, top = raw_outline(glyphs, logic_diamond).bounds
    _, _, inside, _ = inner(logic_diamond)
    diagonal_inset = (right - inside) / hypot(1, (right - left) / (top - bottom))
    inner_radius = radius - diagonal_inset * sqrt(2)

    def diamond(reach):
        return [(middle - reach, axis), (middle, axis + reach),
                (middle + reach, axis), (middle, axis - reach)]

    outline = polygon(diamond(radius))
    outline.addPath(polygon(diamond(inner_radius)[::-1]))
    return outline, square


def operator_master(glyphs, syntax):
    cell = glyphs["space"].width
    _, bottom, _, top = raw_outline(glyphs, "bar").bounds
    axis = (bottom + top) / 2
    _, rule_bottom, _, rule_top = raw_outline(glyphs, "minus").bounds
    shaft, arrow = two_headed_arrow(glyphs, cell, axis, (rule_bottom, rule_top))

    strict, shift = glyphs["exclam_equal_equal.liga"]._getGlyphAndOffset()
    *three_rules, slash = strict.components
    equal_bar = "operator.equalBar"
    bar_left, _, bar_right, _ = raw_outline(glyphs, equal_bar).bounds
    bar_shift = (cell - bar_left - bar_right) / 2
    equality = tuple(translated(equal_bar, bar_shift, part.y) for part in three_rules)
    slash_name, (*affine, x, y) = slash.getComponentInfo()
    removed_advance = glyphs["exclam_equal_equal.liga"].width - cell
    strike = (slash_name, (*affine, otRound(shift + x - removed_advance / 2), y))

    bands = [box[1::2] for box in equal_bars(raw_outline(glyphs, "equal"))]
    dot_left, dot_bottom, dot_right, dot_top = raw_outline(glyphs, "period").bounds
    dot_center = (dot_bottom + dot_top) / 2
    left, right = .08 * cell, .92 * cell
    equals_left = left + dot_right - dot_left + .08 * cell
    assignment = rectangle(equals_left, bands[0][0], right, bands[0][1])
    assignment.addPath(rectangle(equals_left, bands[1][0], right, bands[1][1]))
    dots = tuple(translated("period", left - dot_left, (low + high) / 2 - dot_center) for low, high in bands)
    colon_pitch = dot_right - dot_left + .15 * cell

    tack, offset = glyphs[syntax["|-"]]._getGlyphAndOffset()
    stem_name, transform = tack.components[0].getComponentInfo()
    stem = raw_outline(glyphs, stem_name).transform(*transform).transform(translateX=offset).bounds
    diamond, square = enclosures(glyphs, cell, axis)
    return (
        {
            ARROW_SHAFT: shaft, ASSIGNMENT_BARS: assignment,
            SYMBOLS["⊢"]: turnstile(stem, [(rule_bottom, rule_top)], cell),
            SYMBOLS["⊨"]: turnstile(stem, bands, cell),
            SYMBOLS["◇"]: diamond, SYMBOLS["□"]: square,
        },
        {
            SYMBOLS["↠"]: arrow,
            SYMBOLS["↞"]: ((SYMBOLS["↠"], reflect(otRound(cell))),),
            SYMBOLS["≡"]: equality,
            SYMBOLS["≢"]: (*equality, strike),
            SYMBOLS["≔"]: (*dots, translated(ASSIGNMENT_BARS)),
            SYMBOLS["∷"]: (translated("colon", -colon_pitch / 2), translated("colon", colon_pitch / 2)),
        },
    )


def install_operator_masters(font, masters, model, default, *, overlaps=(), metrics=None):
    outlines, compounds = zip(*masters, strict=True)
    advance = font["hmtx"]["space"][0]
    for name, path in outlines[default].items():
        masters = []
        for source in outlines:
            pen = TTGlyphPen(None)
            source[name].draw(pen)
            masters.append(pen.glyph())
        variations = build_variations(model, [glyph.coordinates for glyph in masters], metrics)
        append_glyph(font, name, masters[default], variations, advance, metric_source="space")
    for name, parts in compounds[default].items():
        pen = TTGlyphPen(font.getGlyphSet())
        for donor, transform in parts:
            pen.addComponent(donor, transform)
        glyph = pen.glyph()
        if name in overlaps:
            glyph.components[0].flags |= OVERLAP_COMPOUND
        positions = [[matrix[4:] for _, matrix in source[name]] for source in compounds]
        append_glyph(font, name, glyph, build_variations(model, positions, metrics), advance, metric_source="space")


def encode_operators(font, symbols):
    for table in font["cmap"].tables:
        if table.isUnicode() and table.format in (4, 12):
            table.cmap.update({ord(char): name for char, name in symbols.items()})
    font["OS/2"].recalcUnicodeRanges(font)


def build_unicode_operators(font):
    locations, model, default = designspace(font)
    syntax = syntax_names(font)
    masters = [operator_master(font.getGlyphSet(location=location), syntax) for location in locations]
    install_operator_masters(font, masters, model, default, overlaps=(SYMBOLS["↠"], SYMBOLS["≢"]))
    encode_operators(font, SYMBOLS)
