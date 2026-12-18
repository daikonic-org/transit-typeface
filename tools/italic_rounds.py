"""Apply the matched-slant transform to selected round italic letters."""

from copy import deepcopy
from math import radians, tan
import unicodedata

from fontTools.misc.bezierTools import splitQuadraticAtT
from fontTools.misc.roundTools import otRound
from fontTools.misc.transform import Transform

from code_outlines import component_users, refresh_bounds
from font_feature_tools import append_glyph, expanded_variations
from italic_companions import SHEAR, apply_shape, italicize_anchors, shaped_copy
from italic_returns import (
    Segment, move_return, native_segment_master_drawings, raw_outline, reverse_segments, segments,
)
from italic_variations import variation_grid
from sans_baseline_trial import build_variations, install

ROUND_LETTERS = "eo"
COUNTER_ROTATION = radians(3.6)
# Trim distance on the bowl, then along the crossbar, at Regular.
E_SWEEP_TRIMS = ((145, 117), (68, 52))
E_OPTICAL_SHIFT = 8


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


def point(value):
    return value.real, value.imag


def cut_parameter(edge, distance):
    """Find the proof's trim point on the segment adjoining the corner."""
    start, end = complex(*edge.start), complex(*edge.end)
    if not edge.controls:
        return min(.45, distance / abs(end - start))
    control = complex(*edge.controls[0])
    low, high = 0, .45
    for _ in range(18):
        t = (low + high) / 2
        cut = (1-t)**2 * start + 2*t*(1-t)*control + t*t*end
        if abs(cut - start) < distance:
            low = t
        else:
            high = t
    return (low + high) / 2


def sweep_site(edges, distances):
    bar = max(
        (i for i, edge in enumerate(edges)
         if edge.operation == "lineTo" and edge.start[1] == edge.end[1] and edge.start[0] > edge.end[0]),
        key=lambda i: edges[i].start[0] - edges[i].end[0],
    )
    bowl_distance, bar_distance = distances
    for before in range(bar - 1, -1, -1):
        arc, = reverse_segments([edges[before]])
        if arc.operation != "qCurveTo":
            break
        chord = abs(complex(*arc.end) - complex(*arc.start))
        if bowl_distance <= .85 * chord:
            bowl_cut = cut_parameter(arc, bowl_distance)
            bar_cut = cut_parameter(edges[bar], bar_distance)
            return before, bar, bowl_cut, bar_cut
        bowl_distance -= .85 * chord
    raise ValueError("Italic e sweep reaches beyond its source bowl")


def swept_edges(edges, site):
    bowl_index, bar_index, bowl_cut, bar_cut = site
    arc, rail = edges[bowl_index], edges[bar_index]
    left, _ = splitQuadraticAtT(arc.start, *arc.controls, arc.end, 1 - bowl_cut)
    bowl = Segment(left[0], arc.operation, (left[1],), left[2])
    start, rail_start, rail_end = (complex(*xy) for xy in (bowl.end, rail.start, rail.end))
    outgoing = rail_end - rail_start
    end = rail_start + outgoing * bar_cut
    incoming = start - complex(*bowl.controls[0])
    length = abs(end - start)
    join = Segment(bowl.end, "curveTo", (
        point(start + incoming / abs(incoming) * length * .50),
        point(end - outgoing / abs(outgoing) * length * .43),
    ), point(end))
    return [*edges[:bowl_index], bowl, join, rail._replace(start=join.end), *edges[bar_index + 1:]]


def e_contours(outline):
    outside, eye = map(segments, outline.contours)
    # Both contours can use the same bowl-to-crossbar construction.
    return outside, reverse_segments(eye)


def swept_e(outline, sites):
    outside, eye = (swept_edges(edges, site) for edges, site in zip(e_contours(outline), sites, strict=True))
    return outside, reverse_segments(eye)


def install_swept_e(font, upright, matrix):
    regular = raw_outline(upright.getGlyphSet(location={"wght": 400}), "e")
    sites = [sweep_site(edges, trims) for edges, trims in zip(e_contours(regular), E_SWEEP_TRIMS, strict=True)]

    locations, model = variation_grid(upright, "e", lambda name: expanded_variations(upright, name))
    masters = [
        [move_return(edges, matrix.transformPoint) for edges in swept_e(
            raw_outline(upright.getGlyphSet(location=location, normalized=True), "e"), sites
        )]
        for location in locations
    ]
    drawings = native_segment_master_drawings(masters, "swept italic e", retain_implied=True)
    deltas = build_variations(model, [glyph.coordinates for glyph in drawings],
                              expanded_variations(font, "e"))
    install(font, "e", drawings[locations.index({})], deltas)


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
        if name == "e":
            matrix = Transform(dx=E_OPTICAL_SHIFT).transform(matrix)
        changes[name] = matrix.transform(old_slant.inverse())
        if name == "e":
            install_swept_e(font, upright, matrix)
            continue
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
