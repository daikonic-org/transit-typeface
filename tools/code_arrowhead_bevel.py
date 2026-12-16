"""Extend the inner edges of shared Code arrowheads to a flat bevel."""

from copy import deepcopy
from math import ceil, floor

import pathops
from fontTools.misc.bezierTools import splitQuadraticAtT
from fontTools.misc.roundTools import otRound
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

from code_outlines import refresh_bounds
from font_feature_tools import append_glyph, expanded_variations
from kern_clearance import ink_extents
from sans_baseline_trial import build_variations, clear_hints, install


HEAD = "operator.arrowHead"
SHORT_HEAD = HEAD + ".short"
PAIRED_INSET = 24


def horizontal_terminals(points):
    if len(points) != 34:
        raise ValueError("The Code arrowhead topology changed. Check the terminal points.")
    updated = GlyphCoordinates(points)
    # Rotated width-axis components have their shaft on the Y axis.
    cross = int(abs(points[17][0]) > abs(points[17][1]))
    for outer, end, handle, next_point in ((8, 9, 10, 11), (26, 25, 24, 23)):
        terminal = points[outer][cross]
        curve = tuple(points[i] for i in (end, handle, next_point))
        direction = 1 if terminal >= curve[0][cross] else -1
        lower, upper = -1.0, 0.0
        for _ in range(32):
            middle = (lower + upper) / 2
            _, remaining = splitQuadraticAtT(*curve, middle)
            if direction * (remaining[0][cross] - terminal) > 0:
                lower = middle
            else:
                upper = middle
        _, remaining = splitQuadraticAtT(*curve, (lower + upper) / 2)
        tip = list(remaining[0])
        tip[cross] = terminal
        updated[end] = tuple(map(otRound, tip))
        updated[handle] = tuple(map(otRound, remaining[1]))
    return updated


def rotate_short_head(short, upright, rotated):
    # The width pass scales rotated donors in the font's coordinates.
    # Use the original rotated donor's proportions at this same location.
    x_scale = -rotated[8][0] / upright[8][1]
    y_scale = rotated[8][1] / upright[8][0]
    return GlyphCoordinates((otRound(-y * x_scale), otRound(x * y_scale)) for x, y in short)


def vertical_head_rows(head, part, shaft_part):
    path = pathops.Path()
    # Swap x and y to measure along the vertical shaft, in shaft coordinates.
    tx = part.x - shaft_part.x
    ty = part.y - shaft_part.y
    head.draw(TransformPen(path.getPen(), (0, 1, 1, 0, ty, tx)), None)
    return ink_extents(path, step=1)


def fit_vertical_shaft(shaft, upper_rows, lower_rows):
    points = GlyphCoordinates(shaft.coordinates)
    start = 0
    for end in shaft.endPtsOfContours:
        columns = range(start, end + 1)
        left, right = (fn(points[i][0] for i in columns) for fn in (min, max))
        bottom = min(points[i][1] for i in columns)
        band = range(ceil(left), ceil(right))
        upper = ceil(max(upper_rows[x][0] for x in band)) + 2
        lower = floor(min(lower_rows[x][1] for x in band)) - 2
        for i in columns:
            x, y = points[i]
            points[i] = x, lower if y == bottom else upper
        start = end + 1
    return points


def inset_paired_heads(glyf, name):
    shaft_part, right_head, left_head = glyf[name].components
    assert right_head.glyphName == left_head.glyphName == HEAD
    assert left_head.x < right_head.x
    left_head.x += PAIRED_INSET
    right_head.x -= PAIRED_INSET

    # Clip the rectangular shaft at both ends by the same amount, retaining
    # its original overlap into the shared head and its variation deltas.
    shaft = glyf[shaft_part.glyphName]
    start = 0
    for end in shaft.endPtsOfContours:
        columns = sorted({x for x, _ in shaft.coordinates[start:end + 1]})
        left, right = columns
        assert right - left > 2 * PAIRED_INSET
        for i in range(start, end + 1):
            x, y = shaft.coordinates[i]
            dx = PAIRED_INSET if x == left else -PAIRED_INSET
            shaft.coordinates[i] = x + dx, y
        start = end + 1
    return shaft_part.glyphName


def bevel_arrows(font, masters, model, default):
    from code_math import BIDIRECTIONAL_ARROWS

    names = [name for name in font.getGlyphOrder() if name == HEAD or name.startswith(HEAD + ".")]
    old = {name: [master[name]._getGlyphAndOffset()[0] for master in masters] for name in names}
    updated = {name: [horizontal_terminals(glyph.coordinates) for glyph in glyphs]
               for name, glyphs in old.items()}
    changed = set(names)
    cmap = font.getBestCmap()
    glyf = font["glyf"]

    # In the paired vertical arrows, the short heads leave the shaft room
    # to meet both edges cleanly at heavy weights.
    short_rotations = {}
    for char in "↕⇕":
        name = cmap[ord(char)]
        forms = [master[name]._getGlyphAndOffset()[0] for master in masters]
        shaft_part, *head_parts = glyf[name].components
        shaft_name = shaft_part.glyphName
        shafts = [master[shaft_name]._getGlyphAndOffset()[0] for master in masters]
        rotated_parts = []
        for index, part in enumerate(head_parts):
            donor = part.glyphName
            if donor not in short_rotations:
                alias = SHORT_HEAD + (".up" if index == 0 else ".down")
                rotated = [rotate_short_head(short, normal.coordinates, vertical.coordinates)
                           for short, normal, vertical in zip(updated[SHORT_HEAD], old[HEAD], old[donor], strict=True)]
                glyph = deepcopy(old[donor][default])
                glyph.coordinates = rotated[default]
                clear_hints(glyph)
                append_glyph(font, alias, glyph, build_variations(model, rotated), 0, metric_source=donor)
                short_rotations[donor] = alias, rotated
            alias, rotated = short_rotations[donor]
            rotated_parts.append((alias, rotated))
        points = []
        for i, (shaft, form) in enumerate(zip(shafts, forms, strict=True)):
            stem_part, upper, lower = form.components
            rows = []
            for part, (alias, rotated) in zip((upper, lower), rotated_parts, strict=True):
                head = deepcopy(glyf[alias])
                head.coordinates = rotated[i]
                rows.append(vertical_head_rows(head, part, stem_part))
            points.append(fit_vertical_shaft(shaft, *rows))
        shaft = deepcopy(shafts[default])
        shaft.coordinates = points[default]
        clear_hints(shaft)
        install(font, shaft_name, shaft, build_variations(model, points, expanded_variations(font, shaft_name)))
        for part, (alias, _) in zip(head_parts, rotated_parts, strict=True):
            part.glyphName = alias
        changed.update((name, shaft_name))

    for name in names:
        glyph = deepcopy(old[name][default])
        points = updated[name]
        glyph.coordinates = points[default]
        clear_hints(glyph)
        install(font, name, glyph, build_variations(model, points, expanded_variations(font, name)))
    for name in BIDIRECTIONAL_ARROWS.values():
        shaft_name = inset_paired_heads(glyf, name)
        refresh_bounds(font, shaft_name)
        changed.add(shaft_name)
    return changed
