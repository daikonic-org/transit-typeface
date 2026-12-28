"""Restore Sans stroke relationships after the last weight-dependent edits."""

from collections import defaultdict
from copy import copy

import pathops
from fontTools.misc.roundTools import otRound
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from fontTools.ttLib.tables.TupleVariation import TupleVariation

from font_feature_tools import expanded_variations
from sans_baseline_trial import build_variations
from sans_direct_weight import keep_junctions, weight_constraints
from system_italic import designspace


def contour_count(glyph, coordinates):
    drawing = copy(glyph)
    drawing.coordinates = coordinates
    path = pathops.Path()
    drawing.draw(path.getPen(), None)
    return len(list(pathops.simplify(path).contours))


def restore_crossings(points, runs):
    """A knot on two interrupted diagonals must satisfy both lines at once."""
    spans = defaultdict(list)
    for run in runs:
        start, end = points[run[0]], points[run[-1]]
        for i in run[1:-1]:
            spans[i].append((start, end - start))
    for i, lines in spans.items():
        if len(lines) != 2:
            continue
        (a, u), (b, v) = lines
        det = (u.conjugate() * v).imag
        if not det or not u.imag or not v.imag:
            continue
        t = ((b - a).conjugate() * v).imag / det
        s = ((b - a).conjugate() * u).imag / det
        if 0 < t < 1 and 0 < s < 1:
            points[i] = a + t * u


def preserve_order(points, runs):
    """Prevent neighboring branches from crossing as a stroke thins."""
    for run in runs:
        span = points[run[-1]] - points[run[0]]
        if not span:
            continue
        # Keep a grid step on each side of the midpoint after rounding.
        direction = span / max(abs(span.real), abs(span.imag))
        for b, c in zip(run[1:-1:2], run[2::2]):
            if ((points[c] - points[b]) / direction).real < 2:
                midpoint = (points[b] + points[c]) / 2
                points[b], points[c] = midpoint - direction, midpoint + direction


def preserve_scaled_junctions(font):
    """Use the matching Regular at each width, optical size and x-height."""
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=loc) for loc in locations]
    refs = [locations.index(loc | {"wght": 400}) for loc in locations]
    glyf = font["glyf"]
    changed = set()
    for name in font.getGlyphOrder():
        glyph = glyf[name]
        if glyph.numberOfContours <= 0:
            continue
        anchors = {i: masters[i][name]._getGlyphAndOffset()[0] for i in set(refs)}
        plans = {i: weight_constraints(anchor) for i, anchor in anchors.items()}
        if not any(plans.values()):
            continue
        corrections = []
        for j, ref in enumerate(refs):
            if j == ref or not plans[ref]:
                corrections.append(GlyphCoordinates.zeros(len(glyph.coordinates)))
                continue
            coords = masters[j][name]._getGlyphAndOffset()[0].coordinates
            points = [complex(*p) for p in coords]
            keep_junctions(anchors[ref], points, 0, weighted=plans[ref])
            runs = plans[ref][1]
            restore_crossings(points, runs)
            preserve_order(points, runs)
            delta = GlyphCoordinates(
                (otRound(z.real - x), otRound(z.imag - y))
                for z, (x, y) in zip(points, coords, strict=True))
            if any(x or y for x, y in delta):
                # A crossing can split one contour into several. Allow
                # restoring the source count, never a new split or lost counter.
                before = contour_count(glyph, coords)
                after = contour_count(glyph, coords + delta)
                if after != before and not (before > after == glyph.numberOfContours):
                    break
            corrections.append(delta)
        if len(corrections) != len(masters):
            continue
        if not any(any(x or y for x, y in row) for row in corrections):
            continue
        changed.add(name)
        # Expand IUP before moving default points. Keep all original supports
        # and advances, adding only the relative weight correction.
        values = expanded_variations(font, name)
        for delta in build_variations(model, corrections):
            key = tuple(sorted(delta.axes.items()))
            if key in values:
                delta.coordinates = [(x + dx, y + dy) for (x, y), (dx, dy)
                                     in zip(values[key], delta.coordinates, strict=True)]
            values[key] = delta.coordinates
        font["gvar"].variations[name] = [TupleVariation(dict(key), row) for key, row in values.items()]
        glyph.coordinates += corrections[default]
    for name in font.getGlyphOrder():
        glyph = glyf[name]
        if name in changed or glyph.isComposite():
            glyph.recalcBounds(glyf)
            font["hmtx"][name] = font["hmtx"][name][0], glyph.xMin
    return changed
