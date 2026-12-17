"""Apply the matched-slant transform to the three round italic letters."""

from copy import deepcopy
from math import radians, tan
import unicodedata

from fontTools.misc.roundTools import otRound
from fontTools.misc.transform import Transform

from code_outlines import component_users, refresh_bounds
from font_feature_tools import append_glyph, expanded_variations
from italic_companions import SHEAR, apply_shape, italicize_anchors, shaped_copy
from italic_returns import raw_outline

ROUND_LETTERS = "ceo"
COUNTER_ROTATION = radians(3.6)


def round_transform(upright, italic):
    left, bottom, right, top = upright.bounds
    cx, cy = (left + right) / 2, (bottom + top) / 2
    # Rotation is applied first. Increase the shear so dx/dy is still tan(9°).
    transform = Transform().translate(cx, cy).transform(
        Transform(1, 0, SHEAR + tan(COUNTER_ROTATION), 1, 0, 0)
    ).rotate(COUNTER_ROTATION).translate(-cx, -cy)
    moved = upright.transform(*transform).bounds
    old = italic.bounds
    shift = (old[0] + old[2] - moved[0] - moved[2]) / 2
    return Transform(dx=shift).transform(transform)


def accent_bases(font):
    return {
        name: decomposed[0]
        for codepoint, name in font.getBestCmap().items()
        if len(decomposed := unicodedata.normalize("NFD", chr(codepoint))) > 1
        and decomposed[0] in ROUND_LETTERS
    }


def apply_rounds(font, upright):
    """Use upright points and retain italic advances, layout, and component reuse."""
    old_glyphs, raw_glyphs = font.getGlyphSet(), upright.getGlyphSet()
    glyf = font["glyf"]
    accents = accent_bases(font)
    dependents = component_users(font, ROUND_LETTERS)
    preserved = {
        part.glyphName: f"{part.glyphName}.plainSlant"
        for name in dependents if name not in accents
        for part in glyf[name].components if part.glyphName in ROUND_LETTERS
    }
    for name, alias in preserved.items():
        glyph = deepcopy(glyf[name])
        append_glyph(font, alias, glyph, deepcopy(font["gvar"].variations[name]),
                     font["hmtx"][name][0], metric_source=name)

    old_slant = Transform(1, 0, SHEAR, 1, -SHEAR * upright["OS/2"].sxHeight / 2, 0)
    changes = {}
    for name in ROUND_LETTERS:
        matrix = round_transform(raw_outline(raw_glyphs, name), raw_outline(old_glyphs, name))
        changes[name] = matrix.transform(old_slant.inverse())
        glyph, deltas = shaped_copy(
            font, name, name, range(len(upright["glyf"][name].coordinates)),
            lambda _, x, y: matrix.transformPoint((x, y)), source_font=upright,
        )
        apply_shape(font, name, glyph, deltas)

    for name in dependents:
        glyph = deepcopy(glyf[name])
        variations = expanded_variations(font, name)
        base = accents.get(name)
        for i, part in enumerate(glyph.components):
            part_name = part.glyphName
            if base and part_name != base:
                # Move the accent as a unit with the underlying attachment point.
                correction = changes[base]
                x, y = correction.transformPoint((part.x, part.y))
                for deltas in variations.values():
                    dx, dy = correction.transformVector(deltas[i])
                    deltas[i] = otRound(x + dx) - otRound(x), otRound(y + dy) - otRound(y)
                part.x, part.y = otRound(x), otRound(y)
            elif not base and part_name in preserved:
                # Preserve non-letter uses of an o component, such as oldstyle zero.
                part.glyphName = preserved[part_name]
        apply_shape(font, name, glyph, variations)
        if base:
            changes[name] = changes[base]

    for name in component_users(font, set(dependents)):
        refresh_bounds(font, name)
    italicize_anchors(font, changes, 0, {}, {}, variable=True, transforms=changes)
