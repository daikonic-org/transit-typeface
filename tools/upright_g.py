"""Expose the donor-built cursive g as an upright alternate."""

from copy import deepcopy
import json
from math import radians, tan
from pathlib import Path

from fontTools import subset  # Registers OpenType feature filtering.
from fontTools.cu2qu.cu2qu import curves_to_quadratic
from fontTools.misc.bezierTools import splitQuadraticAtT
from fontTools.misc.roundTools import otRound
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

from code_outlines import component_users, refresh_bounds
from font_feature_tools import (add_features, append_glyph, expanded_variations, feature_subtables,
                                inherit_pair_positioning, label_stylistic_set,
                                sync_variable_advances)
from italic_letterforms import donor_g
from italic_returns import native_master_drawings
from sans_baseline_trial import build_variations, clear_hints, install
from sans_complete_rebuild import box_center
from system_accents import bounds, install_masters
from system_italic import designspace


FEATURE = "ss11"  # Historical donor feature, removed in the paired release.
SINGLE_STOREY = "cv01"
LABEL = "Single-storey g"
ALTERNATE = "g.singleStorey"
ACCENTS = ("gbreve", "gcircumflex", "gdotaccent", "uni0123")


def remove_upright_g(font):
    gsub = font["GSUB"]
    tags = {record.FeatureTag for record in gsub.table.FeatureList.FeatureRecord}
    if FEATURE in tags:
        gsub.subset_feature_tags(tags - {FEATURE})
        gsub.prune_lookups()


def upright_g_drawings(masters, family, *, align_to="q"):
    paths = []
    reach, extension = (.84, 0) if family == "system" else (.69, .18)
    for glyphs in masters:
        path = donor_g(glyphs, reach=reach, extension=extension, preserve_join_points=True,
                       balance_return=family == "system")
        center = box_center(bounds(glyphs, align_to), 0)
        paths.append(path.transform(translateX=center - box_center(path.bounds, 0)))
    return native_master_drawings(paths, ALTERNATE)


def rebuild_upright_g(font, family, masters, model, default):
    if ALTERNATE not in font["glyf"]:
        return
    drawings = upright_g_drawings(masters, family, align_to=ALTERNATE)
    install_masters(font, font, ALTERNATE, drawings[default],
                    [drawing.coordinates for drawing in drawings], model, default)
    for name in component_users(font, {ALTERNATE}):
        refresh_bounds(font, name)


TERMINAL = (7, 8)


def parallel_return(tail):
    """Copy the inside sweep from its minimum to the terminal, in reverse."""
    top, bottom = TERMINAL
    start, handle, tip = tail[top - 2:top + 1]
    t = (start[1] - handle[1]) / (start[1] - 2 * handle[1] + tip[1])
    assert 0 < t < 1
    _, (low, control, _) = splitQuadraticAtT(start, handle, tip, t)
    floor = tail[bottom + 3][1]
    tail[bottom] = tip[0], tip[1] + floor - low[1]
    # Keep the donor controls going back up the stem. TrueType inserts
    # tangential midpoints between consecutive quadratic controls, even
    # when the bowl and stem are subsequently scaled by different amounts.
    tail[bottom + 1:bottom + 9] = [
        (control[0], floor), (low[0], floor), *tail[bottom + 4:bottom + 9:2],
    ]


def apply_sans_fontra_return(font, *, aligned_g=False):
    """Add the authored Regular tail to the donor bowl in every Sans master."""
    source = Path(__file__).resolve().parents[1] / "sources/sans/fontra-review/g.singleStorey-return.json"
    edit = json.loads(source.read_text())
    assert edit["name"] == ALTERNATE
    locations, model, default = designspace(font)
    assert locations[default]["wght"] == edit["weight"]
    glyphs = [font.getGlyphSet(location=location) for location in locations]
    masters = [master[ALTERNATE]._getGlyphAndOffset()[0].coordinates for master in glyphs]
    reference = masters[default]
    outline = edit["return"]
    # Retain the donor's weight variation at corresponding stem, terminal and
    # floor points. The two new cubic controls follow the span they bridge.
    anchors = [(i, i, 0) for i in range(9)] + [(8, 14, .34), (8, 14, .49)]
    anchors += [(i, i, 0) for i in range(14, 22)]
    assert len(outline) == len(anchors)
    tails = []
    for master in masters:
        tail = []
        for (x, y, _), (first, last, fraction) in zip(outline, anchors, strict=True):
            dx1, dy1 = (new - old for old, new in zip(reference[first], master[first]))
            dx2, dy2 = (new - old for old, new in zip(reference[last], master[last]))
            tail.append((x + dx1 + fraction * (dx2 - dx1), y + dy1 + fraction * (dy2 - dy1)))
        # Keep the second cubic handle horizontal at the tail's low point.
        tail[10] = tail[10][0], tail[11][1]
        assert tail[0] == master[0] and tail[-1] == master[21]
        if aligned_g:
            top, bottom = TERMINAL
            cut = otRound((tail[top][0] + tail[bottom][0]) / 2)
            x, y = tail[top]
            cx, cy = tail[top - 1]
            tail[top] = cut, otRound(y + (cy - y) * (cut - x) / (cx - x))
            parallel_return(tail)
        tails.append(tail)

    flags = [int(kind == "on") for _, _, kind in outline]
    if aligned_g:
        flags[bottom + 1:bottom + 9] = [0, 1, 0, 0, 0]
    else:
        # Keep earlier releases reproducible from the authored cubic.
        start = next(i for i, (_, _, kind) in enumerate(outline) if kind == "cubic")
        end = next(i for i in range(start, len(outline)) if outline[i][2] != "cubic")
        quadratics = curves_to_quadratic([tail[start - 1:end + 1] for tail in tails], [.15] * len(tails))
        flags[start:end] = [0] * (len(quadratics[default]) - 2)
        for tail, quad in zip(tails, quadratics, strict=True):
            tail[start:end] = quad[1:-1]
    old_glyph = font["glyf"][ALTERNATE]
    donor_tail_count = anchors[-1][0] + 1
    points = [
        GlyphCoordinates([*(tuple(map(otRound, p)) for p in tail), *master[donor_tail_count:]])
        for tail, master in zip(tails, masters, strict=True)
    ]
    glyph = deepcopy(old_glyph)
    glyph.flags = bytearray(flags + list(old_glyph.flags[donor_tail_count:]))
    delta = len(points[default]) - len(old_glyph.coordinates)
    glyph.endPtsOfContours = [end + delta for end in glyph.endPtsOfContours]
    install_masters(font, font, ALTERNATE, glyph, points, model, default)
    for name in component_users(font, {ALTERNATE}):
        refresh_bounds(font, name)

def apply_italic_fontra_g(font, upright):
    """Shear the complete upright alternate to produce the default italic g."""
    name = "g"
    locations, model, default = designspace(font)
    shear = tan(radians(-font["post"].italicAngle))
    forms = []
    for location in locations:
        source = upright.getGlyphSet(location=location)[ALTERNATE]._getGlyphAndOffset()[0]
        existing = font.getGlyphSet(location=location)[name]._getGlyphAndOffset()[0]
        # The first point of each source is the inner edge of the stem at
        # the return seam. Align it to preserve the italic stem placement.
        source_x, seam_y = source.coordinates[0]
        target_x, target_y = existing.coordinates[0]
        assert seam_y == target_y
        offset = target_x - source_x
        glyph = deepcopy(source)
        glyph.coordinates = GlyphCoordinates([
            (otRound(x + offset + shear * (y - seam_y)), otRound(y))
            for x, y in source.coordinates
        ])
        forms.append(glyph)
    install_masters(font, font, name, forms[default], [glyph.coordinates for glyph in forms], model, default)
    for dependent in component_users(font, {name}):
        refresh_bounds(font, dependent)


def return_exit(glyph):
    seam = glyph.coordinates[0][1]
    return max(i for i in range(glyph.endPtsOfContours[0] + 1)
               if abs(glyph.coordinates[i][1] - seam) < .01)


def carry_fontra_return(font, sans, name, *, follow_bowl=False):
    """Fit the approved Sans return to a recipient's stem and descender."""
    locations, model, default = designspace(font)
    shear = tan(radians(-font["post"].italicAngle))
    old = font["glyf"][name]
    exit_index = return_exit(old)
    donor = sans["glyf"][ALTERNATE]
    donor_exit = return_exit(donor)
    tails = []
    for location in locations:
        target_set = font.getGlyphSet(location=location)
        target = target_set[name]._getGlyphAndOffset()[0]
        source_set = sans.getGlyphSet(location={"wght": location["wght"]})
        source = source_set[ALTERNATE]._getGlyphAndOffset()[0]
        sx, sy = source.coordinates[0]
        tx, ty = target.coordinates[0]
        stem_scale = (target.coordinates[exit_index][0] - tx) / (source.coordinates[donor_exit][0] - sx)
        depth_scale = (ty - bounds(target_set, name)[1]) / (sy - bounds(source_set, ALTERNATE)[1])
        reach_scale = stem_scale
        slope = shear
        if follow_bowl:
            # Map the return to the bowl span on the left of the seam.
            # Keep the stem itself on its original two edges.
            slope *= location["wdth"] / 100
            def span(glyph, end, lean):
                x0, y0 = glyph.coordinates[0]
                return x0 - min(x - lean * (y - y0) for x, y in
                                glyph.coordinates[end + 1:glyph.endPtsOfContours[0] + 1])
            reach_scale = span(target, exit_index, slope) / span(source, donor_exit, 0)
        tail = []
        for x, y in source.coordinates[1:donor_exit]:
            height = (y - sy) * depth_scale
            scale = reach_scale if x < sx else stem_scale
            tail.append((otRound(tx + (x - sx) * scale + slope * height), otRound(ty + height)))
        tails.append(tail)

    # Retain the original variation tuples for the bowl, joins and bearings.
    # Only the inserted interior points of the return get newly fitted deltas.
    tail_variations = {
        tuple(sorted(item.axes.items())): item.coordinates[:-4]
        for item in build_variations(model, tails)
    }
    original = expanded_variations(font, name)
    zeros = [(0, 0)] * (len(old.coordinates) + 4)
    tail_zeros = [(0, 0)] * len(tails[default])
    variations = []
    for support in sorted(original.keys() | tail_variations.keys()):
        points = original.get(support, zeros)
        deltas = [points[0], *tail_variations.get(support, tail_zeros), *points[exit_index:]]
        variations.append(TupleVariation(dict(support), deltas))

    glyph = deepcopy(old)
    glyph.coordinates = GlyphCoordinates([old.coordinates[0], *tails[default], *old.coordinates[exit_index:]])
    glyph.flags = bytearray([old.flags[0], *donor.flags[1:donor_exit], *old.flags[exit_index:]])
    glyph.endPtsOfContours = [end + donor_exit - exit_index for end in old.endPtsOfContours]
    clear_hints(glyph)
    install(font, name, glyph, variations)
    for dependent in component_users(font, {name}):
        refresh_bounds(font, dependent)


def code_upright_drawings(italic, locations, masters):
    """Recover the upright Code drawing from the fitted italic bowl and return."""
    shear = tan(radians(-italic["post"].italicAngle))
    drawings = []
    for loc, master in zip(locations, masters, strict=True):
        g = deepcopy(italic.getGlyphSet(location=loc)["g"]._getGlyphAndOffset()[0])
        slope = shear * loc["wdth"] / 100
        xs = [x - slope * y for x, y in g.coordinates]
        # Undo rounding of the two sheared copies of the same donor x.
        top, bottom = TERMINAL
        xs[top] = xs[bottom] = (xs[top] + xs[bottom]) / 2
        bowl = xs[return_exit(g):g.endPtsOfContours[0] + 1]
        offset = box_center(bounds(master, "q"), 0) - (min(bowl) + max(bowl)) / 2
        g.coordinates = GlyphCoordinates((otRound(x + offset), otRound(y))
                                         for x, (_, y) in zip(xs, g.coordinates, strict=True))
        clear_hints(g)
        drawings.append(g)
    return drawings


def add_upright_g(font, family, *, italic=None):
    from metropolitan_line_update import add_alternates, inherit_mark_anchors

    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=location) for location in locations]
    drawings = (code_upright_drawings(italic, locations, masters) if family == "code"
                else upright_g_drawings(masters, family))
    variations = build_variations(model, [drawing.coordinates for drawing in drawings])
    append_glyph(font, ALTERNATE, drawings[default], variations, font["hmtx"]["q"][0], "q")
    sync_variable_advances(font, [ALTERNATE])
    if family == "code":
        from code_receiver_texture import inherited_positions
        inherited_positions(font, {"g": [ALTERNATE]})
    else:
        inherit_pair_positioning(font, {"q": [ALTERNATE]}, replace=True)
    anchor_shift = box_center(bounds(masters[default], ALTERNATE), 0) - box_center(bounds(masters[default], "g"), 0)
    inherit_mark_anchors(font, [("g", ALTERNATE, (otRound(anchor_shift), 0))])

    if not any(tag == FEATURE and getattr(table, "mapping", {}).get("g") == ALTERNATE
               for tag, table in feature_subtables(font)):
        add_features(font, f"feature {FEATURE} {{ sub g by {ALTERNATE}; }} {FEATURE};")
    rules = [
        {"feature": FEATURE, "source": name, "target": name + ".singleStorey",
         "body": ALTERNATE, "mark_delta": (0, 0), "donor_width": font["hmtx"]["g"][0],
         "center_on_body": True}
        for name in ACCENTS
    ]
    add_alternates(font, rules, masters, model, default, include_aalt=False)
    label_stylistic_set(font, FEATURE, LABEL)
    return [ALTERNATE, *(rule["target"] for rule in rules)]

def pair_single_storeys(font, family):
    """Expose the two lowercase alternates without activating the full ss01 set."""
    from feature_routing import label_variant
    from metropolitan_line_update import add_alternates

    remove_upright_g(font)
    glyphs = font["glyf"]
    accents = [name for name in font.getGlyphOrder()
               if glyphs[name].isComposite() and len(glyphs[name].components) == 2
               and glyphs[name].components[0].glyphName == "a"]
    if family == "code":
        from code_receiver_texture import inherited_positions

        locations, model, default = designspace(font)
        masters = [font.getGlyphSet(location=loc) for loc in locations]
        # Code's marks are already placed for equal advances. Keep their
        # position relative to the center of the replacement drawing.
        rules = [dict(feature=SINGLE_STOREY, source=n, target=n + ".ss01", body="a.ss01",
                      mark_delta=(0, 0), donor_width=font["hmtx"]["a"][0], center_on_body=True)
                 for n in accents]
        add_alternates(font, rules, masters, model, default, include_aalt=False)
        inherited_positions(font, {"a": ["a.ss01"]})
    # Preserve the original Sans a lookup before the discretionary ai ligature.
    mapping = {n: n + ".singleStorey" for n in ("g", *ACCENTS)}
    if family != "sans":
        mapping["a"] = "a.ss01"
    if family == "system":
        mapping.update({n: n + ".ss01" for n in accents})
    substitutions = " ".join(f"sub {a} by {b};" for a, b in mapping.items())
    add_features(font, f"feature {SINGLE_STOREY} {{ {substitutions} }} {SINGLE_STOREY};")
    label_variant(font, SINGLE_STOREY, "Single-storey a and g", "ag")
