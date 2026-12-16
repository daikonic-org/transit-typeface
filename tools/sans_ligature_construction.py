"""Construct upright Sans ligatures from the current letter outlines."""

from copy import deepcopy
from math import radians, tan

from fontTools.misc.bezierTools import splitQuadratic
from fontTools.misc.roundTools import otRound
from fontTools.misc.transform import Transform
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates, OVERLAP_COMPOUND
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.varLib.models import VariationModel, normalizeLocation

from audit import shape_from_glyphs, spans
from derive_weights import topology
from font_feature_tools import expanded_variations, master_locations
from hook_ligature_study import run
from italic_returns import (
    Segment, move_return, native_segment_master_drawings, raw_outline, reverse_segments, segments, subdivide_return,
)
from repeated_stems import pair_positions
from sans_baseline_trial import build_variations, components, install

HOOKS = ("a_i", "l_i")
JOINED = {"fi": ("f", "dotlessi"), "fl": ("f", "l")}
REPEATED = {"f_f": "f", "t_t": "t"}
LIGATURES = (*HOOKS, *JOINED, *REPEATED, "Q_U")


def span_width(span):
    return span[1] - span[0]


def line(start, end):
    return Segment(start, "lineTo", (), end)


def cut_quadratic(edge, x):
    pieces = splitQuadratic(edge.start, *edge.controls, edge.end, x, False)
    return [Segment(start, "qCurveTo", (control,), end) for start, control, end in pieces]


def hook_parts(outline, i_right):
    contour, = outline.contours
    edges = segments(contour)
    right = outline.bounds[2]
    cap = next(i for i, edge in enumerate(edges) if edge.start[0] == edge.end[0] == right)
    cut = sum(spans(outline, outline.bounds[1] + 1, 1)[0]) / 2
    left, right_half = cut_quadratic(edges[cap - 2], cut)
    length = max(0, i_right + 2 - right)
    tip = move_return([right_half, edges[cap - 1], *edges[cap + 1:]], lambda p: (p[0] + length, p[1]))
    approach, upper, lower, *bottom = tip
    top, _ = cut_quadratic(upper, i_right)
    _, floor_start = cut_quadratic(lower, i_right)
    lip = [line(left.end, approach.start), approach, top, line(top.end, floor_start.start),
           floor_start, *bottom, line(tip[-1].end, edges[0].start)]
    left_stem = next(i for i, edge in enumerate(edges)
                     if edge.operation == "lineTo" and edge.start[1] < edge.end[1])
    return edges[:cap - 2] + [left], lip, edges[:left_stem]


def trimmed_i(i_contours, origin, left, right, lip, clearance):
    # The stem cuts through the hook's flat extension or its inner quadratic.
    _, approach, tip, *_ = lip
    if left > approach.start[0]:
        _, approach = cut_quadratic(approach, left)
    shelf = line((left, approach.start[1]), approach.start)
    cut = move_return([shelf, approach, tip], lambda p: (p[0], p[1] + clearance))
    stem, dot = i_contours
    top_y = max(edge.start[1] for edge in stem)
    outer = [line(cut[0].start, (left, top_y)), line((left, top_y), (right, top_y)),
             line((right, top_y), cut[-1].end), *reverse_segments(cut)]
    return [outer, move_return(dot, lambda p: (p[0] + origin, p[1]))]


def joined_a(a_contours, before, lip, lower, shift, right):
    bowl, counter = a_contours
    stem = next(i for i, edge in enumerate(bowl)
                if edge.start[0] == edge.end[0] == right and edge.start[1] > edge.end[1])
    inner = next(i for i, edge in enumerate(before)
                 if edge.operation == "lineTo" and edge.start[1] > edge.end[1])
    bowl_return = next(i for i in range(stem + 1, len(bowl)) if bowl[i].controls)
    donor_stem = right - shift
    pieces = []
    for edge in lower:
        if edge.end[0] <= donor_stem:
            pieces.append(cut_quadratic(edge, donor_stem)[0])
            break
        pieces.append(edge)
    landing = subdivide_return(pieces, 2, at_end=True)
    attached = move_return([*before[inner + 1:], *lip, *landing], lambda p: (p[0] + shift, p[1]))
    start, end = attached[-1].end, bowl[bowl_return].start
    reach = (start[0] - end[0]) * .2
    cx, cy = attached[-1].controls[-1]
    slope = (start[1] - cy) / (start[0] - cx)
    bridge = Segment(start, "curveTo",
                     ((start[0] - reach, start[1] - reach * slope), (end[0] + reach, end[1] + reach * .7)), end)
    return [[*bowl[:stem], line(bowl[stem].start, attached[0].start), *attached, bridge,
             *bowl[bowl_return:]], counter]


def hooked_paths(instance, regular_stem):
    gs = instance.getGlyphSet()
    a, l, i = (raw_outline(gs, name) for name in ("a", "l", "i"))
    xheight = instance["OS/2"].sxHeight
    stem_probe = xheight * 0.58
    i_stem = spans(i, stem_probe, 1)[0]
    l_right = spans(l, stem_probe, 1)[0][1]
    ai_origin = run(instance, "ai", False)[0][1]
    li_origin = ai_origin + l_right - a.bounds[2]
    stem = span_width(i_stem)
    clearance = max(stem / 4, regular_stem * 0.625 - (stem - regular_stem) * 0.9)
    i_contours = [segments(c) for c in i.contours]
    a_contours = [segments(c) for c in a.contours]
    forms = []
    for pair, origin in (("ai", ai_origin), ("li", li_origin)):
        origin = otRound(origin)
        left, right = (origin + x for x in i_stem)
        shift = a.bounds[2] - l_right if pair == "ai" else 0
        before, lip, lower = hook_parts(l, right - shift)
        body = joined_a(a_contours, before, lip, lower, shift, a.bounds[2]) if pair == "ai" else [before + lip]
        shifted_lip = move_return(lip, lambda p: (p[0] + shift, p[1]))
        forms.append(body + trimmed_i(i_contours, origin, left, right, shifted_lip, clearance))
    return forms


def hook_master_drawings(font, locations, *, slant=None):
    default = font.getGlyphSet()
    xheight = font["OS/2"].sxHeight
    regular_stem = span_width(spans(raw_outline(default, "i"), xheight * .58, 1)[0])
    masters = [hooked_paths(instantiateVariableFont(font, loc), regular_stem) for loc in locations]
    drawings = {}
    for name, forms in zip(HOOKS, zip(*masters, strict=True), strict=True):
        if slant is not None:
            forms = [[move_return(contour, slant.transformPoint) for contour in master] for master in forms]
        drawings[name] = native_segment_master_drawings(forms, name)
    return drawings


def rebuild_hook_ligatures(font, upright):
    axes, locations = master_locations(font)
    normalized = [normalizeLocation(location, axes) for location in locations]
    model = VariationModel(normalized, axisOrder=list(axes))
    default = next(i for i, location in enumerate(normalized) if not any(location.values()))
    angle = font["post"].italicAngle
    shear = tan(radians(-angle))
    pivot = upright["OS/2"].sxHeight / 2
    slant = Transform(1, 0, shear, 1, -shear * pivot, 0) if angle else None
    for name, glyphs in hook_master_drawings(upright, locations, slant=slant).items():
        metrics = expanded_variations(font, name)
        install(font, name, glyphs[default],
                build_variations(model, [glyph.coordinates for glyph in glyphs], metrics))


def placements(outlines, name, width, xheight):
    if name in JOINED:
        first, second = JOINED[name]
        y = xheight * 0.9
        bar_end = spans(shape_from_glyphs(outlines, first), y, 1)[-1][1]
        second_stem = spans(shape_from_glyphs(outlines, second), y, 1)[0]
        overlap = max(3, span_width(second_stem) / 20)
        return GlyphCoordinates([(0, 0), (otRound(bar_end - second_stem[0] - overlap), 0)])
    part = REPEATED[name]
    return GlyphCoordinates((otRound(x), 0) for x in
                            pair_positions(shape_from_glyphs(outlines, part), width / 2))


def qu_master(glyphs):
    """Extend the current Q's tail to its bowl floor and place the current U."""
    q, q_offset = glyphs["Q"]._getGlyphAndOffset()
    u, u_offset = glyphs["U"]._getGlyphAndOffset()
    glyph = deepcopy(q)
    points = glyph.coordinates
    tail = [
        index for index in range(glyph.endPtsOfContours[0] - 2)
        if all(flag & 1 for flag in glyph.flags[index:index + 4])
        and points[index][1] > points[index + 1][1] > points[index + 2][1]
        and points[index + 3][1] > points[index + 2][1]
    ]
    if len(tail) != 1:
        raise ValueError(f"Expected one Q tail, found {len(tail)}")
    start = tail[0]
    (ax, ay), (bx, by), (cx, cy), (dx, dy) = points[start:start + 4]
    floor = points[0][1]
    points[start + 1] = (ax + (floor - ay) * (bx - ax) / (by - ay), floor)
    points[start + 2] = (dx + (floor - dy) * (cx - dx) / (cy - dy), floor)
    count = len(points)
    advance = glyphs["Q"].width
    glyph.coordinates = GlyphCoordinates([
        *((otRound(x + q_offset), otRound(y)) for x, y in points),
        *((otRound(x + advance + u_offset), otRound(y)) for x, y in u.coordinates),
    ])
    glyph.endPtsOfContours = [*glyph.endPtsOfContours, *(i + count for i in u.endPtsOfContours)]
    glyph.flags = bytearray([*glyph.flags, *u.flags])
    glyph.numberOfContours = len(glyph.endPtsOfContours)
    return glyph


def rebuild_ligatures(font, *, proof_only=False):
    axes = {a.axisTag: (a.minValue, a.defaultValue, a.maxValue) for a in font["fvar"].axes}
    default_weight = axes["wght"][1]
    weights = [default_weight, *(i.coordinates["wght"] for i in font["fvar"].instances
                                 if i.coordinates["wght"] != default_weight)]
    locations = [{"wght": weight} for weight in weights]
    model = VariationModel([normalizeLocation(location, axes) for location in locations])
    # Work on a frozen view of the new letters and the existing layout metrics.
    snapshot = deepcopy(font)
    xheight = font["OS/2"].sxHeight
    report = {}
    for name, glyphs in hook_master_drawings(snapshot, locations).items():
        metrics = expanded_variations(font, name)
        install(font, name, glyphs[0],
                build_variations(model, [glyph.coordinates for glyph in glyphs], metrics))
        report[name] = {"source_letters": ["a", "l", "i"] if name == "a_i" else ["l", "i"],
                        "points": len(glyphs[0].coordinates),
                        "master_topology_changes": [], "missing_master_contours": 0}

    for name in (*JOINED, *REPEATED):
        parts = JOINED[name] if name in JOINED else (REPEATED[name],) * 2
        positions = []
        for loc in locations:
            glyphs = snapshot.getGlyphSet(location=loc)
            positions.append(placements(glyphs, name, glyphs[name].width, xheight))
        glyph = components(list(zip(parts, positions[0])))
        glyph.components[0].flags |= OVERLAP_COMPOUND
        install(font, name, glyph, build_variations(model, positions, expanded_variations(font, name)))
        report[name] = {"live_components": list(parts)}

    qu = [qu_master(snapshot.getGlyphSet(location=location)) for location in locations]
    install(font, "Q_U", qu[0], build_variations(
        model, [glyph.coordinates for glyph in qu], expanded_variations(font, "Q_U")
    ))
    report["Q_U"] = {"source_letters": ["Q", "U"], "points": len(qu[0].coordinates)}

    default_topologies = {name: topology(shape_from_glyphs(font.getGlyphSet(), name)) for name in LIGATURES}
    for weight in range(300, 601, 25):
        before = snapshot.getGlyphSet(location={"wght": weight})
        after = font.getGlyphSet(location={"wght": weight})
        for name in LIGATURES:
            if before[name].width != after[name].width:
                raise ValueError(f"Ligature width changed at {weight}: {name}")
            if topology(shape_from_glyphs(after, name)) != default_topologies[name]:
                if not proof_only:
                    raise ValueError(f"Rebuilt ligature changes its contour structure at {weight}: {name}")
                report[name].setdefault("topology_changes", []).append(weight)
    return report
