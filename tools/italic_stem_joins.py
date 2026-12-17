"""Sweep obtuse italic curve-to-stem joins that open under the slant."""

from copy import deepcopy
from functools import lru_cache
from math import acos, degrees
import unicodedata

from fontTools.misc.bezierTools import splitQuadraticAtT

from code_outlines import component_users, refresh_bounds
from font_feature_tools import append_glyph, expanded_variations
from italic_companions import SHEAR
from italic_returns import Segment, native_segment_master_drawings, raw_outline, segments
from italic_variations import variation_grid
from sans_baseline_trial import build_variations, install


def point(z):
    return z.real, z.imag


def angle(u, v):
    cosine = (u.conjugate() * v).real / (abs(u) * abs(v))
    return degrees(acos(max(-1, min(1, cosine))))


def tangent(edge, *, at_end):
    if at_end:
        return complex(*edge.end) - complex(*(edge.controls[-1] if edge.controls else edge.start))
    return complex(*(edge.controls[0] if edge.controls else edge.end)) - complex(*edge.start)


def opening_joins(edges, xheight):
    """Identify sharp, obtuse transitions to a stem in the reference italic."""
    selected = set()
    for i, outgoing in enumerate(edges):
        incoming = edges[i - 1]
        if {incoming.operation, outgoing.operation} != {"lineTo", "qCurveTo"}:
            continue
        u = -tangent(incoming, at_end=True)
        v = tangent(outgoing, at_end=False)
        stem = v if incoming.controls else u
        # Short edges are terminals or crossbars rather than the stem of a branch.
        if abs(stem.imag) < xheight * .30 or abs(stem.real / stem.imag - SHEAR) > .065:
            continue
        if min(abs(u), abs(v)) < 1:
            continue
        slanted = angle(u, v)
        upright = angle(u - SHEAR*u.imag, v - SHEAR*v.imag)
        # Ignore rounding noise in already-tangent or effectively unchanged joins.
        if 90 < slanted < 179 and slanted - upright > 1:
            selected.add(i)
    return selected


def trimmed(edge, start, end):
    if edge.controls:
        cuts = [t for t in (start, end) if 0 < t < 1]
        if not cuts:
            return edge
        parts = splitQuadraticAtT(edge.start, *edge.controls, edge.end, *cuts)
        lo, control, hi = parts[int(start > 0)]
        return Segment(lo, "qCurveTo", (control,), hi)
    a, b = complex(*edge.start), complex(*edge.end)
    return edge._replace(start=point(a + start*(b-a)), end=point(a + end*(b-a)))


def sweep_joins(edges, sites, xheight):
    def trim_at(edge, at_end):
        speed = abs(tangent(edge, at_end=at_end))
        return min(.22, xheight*.085 / max(1, speed))

    parts = [
        trimmed(
            edge, trim_at(edge, False) if i in sites else 0,
            1 - trim_at(edge, True) if (i + 1) % len(edges) in sites else 1,
        )
        for i, edge in enumerate(edges)
    ]
    stitched = []
    for i, a in enumerate(parts):
        b = parts[(i+1) % len(parts)]
        stitched.append(a)
        if (i+1) % len(parts) not in sites:
            continue
        start, end = complex(*a.end), complex(*b.start)
        u, v = tangent(a, at_end=True), tangent(b, at_end=False)
        run = abs(end-start)*.46
        stitched.append(Segment(a.end, "curveTo", (
            point(start + run*u/abs(u)),
            point(end - run*v/abs(v)),
        ), b.start))
    return stitched


def translated(part):
    return part.getComponentInfo()[1][:4] == (1, 0, 0, 1)


def letter_drawings(font):
    """Resolve translated aliases to their native drawing; keep reflected forms distinct."""
    glyf = font["glyf"]
    cmap = font.getBestCmap()
    names = {name for cp, name in cmap.items() if chr(cp).isalpha()}
    classes = font["GDEF"].table.GlyphClassDef.classDefs
    for name in font.getGlyphOrder():
        stem, dot, suffix = name.partition(".")
        if dot and stem in names and not suffix.startswith(("axisTransform", "plainSlant")):
            names.add(name)

    inherited = set()
    for cp, name in cmap.items():
        nfd = unicodedata.normalize("NFD", chr(cp))
        if len(nfd) > 1 and ord(nfd[0]) in cmap and glyf[name].isComposite():
            if all(translated(part) for part in glyf[name].components):
                inherited.add(name)

    roots = set()
    for name in names - inherited:
        glyph = glyf[name]
        if glyph.isComposite() and all(translated(part) for part in glyph.components):
            if any(classes.get(part.glyphName) == 3 for part in glyph.components):
                continue
        while glyf[name].isComposite() and len(glyf[name].components) == 1:
            part, = glyf[name].components
            if not translated(part):
                break
            name = part.glyphName
        roots.add(name)
    return sorted(roots, key=font.getGlyphID)


def draw_masters(font, name, reference, sites, xheight, expanded):
    locations, model = variation_grid(font, name, expanded)
    expected = [[edge.operation for edge in edges] for edges in reference]
    masters = []
    for loc in locations:
        outline = raw_outline(font.getGlyphSet(location=loc, normalized=True), name)
        contours = [segments(contour) for contour in outline.contours]
        if [[edge.operation for edge in edges] for edges in contours] != expected:
            raise ValueError(f"{name}: incompatible stem-join contour at {loc}")
        masters.append([
            sweep_joins(edges, joins, xheight) if joins else edges
            for edges, joins in zip(contours, sites, strict=True)
        ])
    drawings = native_segment_master_drawings(masters, name, retain_implied=True)
    return drawings[locations.index({})], build_variations(
        model, [glyph.coordinates for glyph in drawings], expanded(name),
    )


def protect_transformed_components(font, edited):
    """Keep other uses of an outline when they turn or reflect its joins."""
    glyf = font["glyf"]
    protected = {}
    affected = set(edited)
    pending = set(edited)
    while pending:
        next_pending = set()
        for name in component_users(font, pending):
            if name in edited:
                continue
            for part in glyf[name].components:
                donor = part.glyphName
                if donor in pending and not translated(part):
                    protected.setdefault(donor, []).append(part)
                elif donor in pending and name not in affected:
                    next_pending.add(name)
        affected.update(next_pending)
        pending = next_pending
    @lru_cache(None)
    def keep_sharp(donor):
        glyph = deepcopy(glyf[donor])
        deltas = deepcopy(font["gvar"].variations[donor])
        if glyph.isComposite():
            for part in glyph.components:
                if part.glyphName in affected:
                    part.glyphName = keep_sharp(part.glyphName)
        alias = f"{donor}.sharpJoin"
        append_glyph(font, alias, glyph, deltas, font["hmtx"][donor][0], metric_source=donor)
        return alias

    # Snapshot every donor before changing any component references.
    aliases = {donor: keep_sharp(donor) for donor in protected}
    for donor, parts in protected.items():
        for part in parts:
            part.glyphName = aliases[donor]
    return affected - edited


def apply_stem_joins(font):
    """Select at Regular once and retain each sweep throughout the designspace."""
    glyphs = font.getGlyphSet(location={"wght": 400})
    xheight = font["OS/2"].sxHeight
    expanded = lru_cache(None)(lambda name: expanded_variations(font, name))
    edits = {}
    for name in letter_drawings(font):
        contours = [segments(contour) for contour in raw_outline(glyphs, name).contours]
        sites = [opening_joins(edges, xheight) for edges in contours]
        if any(sites):
            edits[name] = draw_masters(font, name, contours, sites, xheight, expanded)

    dependents = protect_transformed_components(font, set(edits))
    for name, (glyph, deltas) in edits.items():
        install(font, name, glyph, deltas)
    for name in sorted(dependents, key=lambda n: font["glyf"][n].getCompositeMaxpValues(
            font["glyf"]).maxComponentDepth):
        refresh_bounds(font, name)
    return tuple(edits)
