"""Expose the donor-built cursive g as an upright alternate."""

from copy import deepcopy
import json
from math import radians, tan
from pathlib import Path

from fontTools import subset  # Registers OpenType feature filtering.
from fontTools.cu2qu.cu2qu import curves_to_quadratic
from fontTools.misc.roundTools import otRound
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

from code_outlines import component_users, refresh_bounds
from font_feature_tools import (add_features, append_glyph, feature_subtables,
                                inherit_pair_positioning, label_stylistic_set,
                                sync_variable_advances)
from italic_letterforms import donor_g
from italic_returns import native_master_drawings
from sans_baseline_trial import build_variations
from sans_complete_rebuild import box_center
from system_accents import bounds, install_masters
from system_italic import designspace


FEATURE = "ss11"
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


def apply_sans_fontra_return(font):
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
        tails.append(tail)

    cubic_start = next(i for i, (_, _, kind) in enumerate(outline) if kind == "cubic")
    cubic_end = next(i for i in range(cubic_start, len(outline)) if outline[i][2] != "cubic")
    quadratics = curves_to_quadratic(
        [tail[cubic_start - 1:cubic_end + 1] for tail in tails], [.15] * len(tails),
    )
    old_glyph = font["glyf"][ALTERNATE]
    donor_tail_count = anchors[-1][0] + 1
    points = [
        GlyphCoordinates([
            *(tuple(map(otRound, point)) for point in
              (tail[:cubic_start] + quad[1:-1] + tail[cubic_end:])),
            *master[donor_tail_count:],
        ])
        for tail, quad, master in zip(tails, quadratics, masters, strict=True)
    ]
    glyph = deepcopy(old_glyph)
    controls = len(quadratics[default]) - 2
    flags = [int(kind == "on") for _, _, kind in outline]
    glyph.flags = bytearray(
        flags[:cubic_start] + [0] * controls + flags[cubic_end:] + list(old_glyph.flags[donor_tail_count:]),
    )
    delta = len(points[default]) - len(old_glyph.coordinates)
    glyph.endPtsOfContours = [end + delta for end in glyph.endPtsOfContours]
    install_masters(font, font, ALTERNATE, glyph, points, model, default)
    for name in component_users(font, {ALTERNATE}):
        refresh_bounds(font, name)

def apply_sans_italic_fontra_return(font, upright):
    """Attach the approved upright return to the Sans italic bowl."""
    name = "g"
    locations, model, default = designspace(font)
    shear = tan(radians(-font["post"].italicAngle))
    forms = []
    for location in locations:
        source = upright.getGlyphSet(location=location)[ALTERNATE]._getGlyphAndOffset()[0]
        existing = font.getGlyphSet(location=location)[name]._getGlyphAndOffset()[0]
        # Both source contours carry on-curve points where the vertical stem
        # meets the return. Use the second point at this height as its exit.
        join_y = existing.coordinates[0][1]
        source_exit = max(i for i in range(source.endPtsOfContours[0] + 1) if source.coordinates[i][1] == join_y)
        target_exit = max(i for i in range(existing.endPtsOfContours[0] + 1) if existing.coordinates[i][1] == join_y)
        inner = source.coordinates[0][0]
        outer = source.coordinates[source_exit][0]
        left = existing.coordinates[0][0]
        right = existing.coordinates[target_exit][0]
        ratio = (right - left) / (outer - inner)
        tail = [(otRound(left + (x - inner) * ratio + shear * (y - join_y)), otRound(y))
                for x, y in source.coordinates[:source_exit + 1]]
        assert tail[0] == tuple(map(otRound, existing.coordinates[0]))
        assert tail[-1] == tuple(map(otRound, existing.coordinates[target_exit]))
        glyph = deepcopy(existing)
        glyph.coordinates = GlyphCoordinates([*tail, *existing.coordinates[target_exit + 1:]])
        glyph.flags = bytearray([*source.flags[:source_exit + 1], *existing.flags[target_exit + 1:]])
        glyph.endPtsOfContours = [end + source_exit - target_exit for end in existing.endPtsOfContours]
        forms.append(glyph)
    assert all(glyph.flags == forms[default].flags and glyph.endPtsOfContours == forms[default].endPtsOfContours
               for glyph in forms)
    install_masters(font, font, name, forms[default], [glyph.coordinates for glyph in forms], model, default)
    for dependent in component_users(font, {name}):
        refresh_bounds(font, dependent)


def add_upright_g(font, family):
    from metropolitan_line_update import add_alternates, inherit_mark_anchors

    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=location) for location in locations]
    drawings = upright_g_drawings(masters, family)
    variations = build_variations(model, [drawing.coordinates for drawing in drawings])
    append_glyph(font, ALTERNATE, drawings[default], variations, font["hmtx"]["q"][0], "q")
    sync_variable_advances(font, [ALTERNATE])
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
