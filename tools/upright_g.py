"""Expose the donor-built cursive g as an upright alternate."""

from fontTools import subset  # Registers OpenType feature filtering.
from fontTools.misc.roundTools import otRound
from fontTools.pens.ttGlyphPen import TTGlyphPen

from code_outlines import component_users, refresh_bounds
from font_feature_tools import (add_features, append_glyph, feature_subtables,
                                inherit_pair_positioning, label_stylistic_set,
                                sync_variable_advances)
from italic_letterforms import donor_g
from italic_returns import draw_segments, segments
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
    drawings = []
    reach, extension = (.84, 0) if family == "system" else (.69, .18)
    for glyphs in masters:
        path = donor_g(glyphs, reach=reach, extension=extension, preserve_join_points=True)
        center = box_center(bounds(glyphs, align_to), 0)
        path = path.transform(translateX=center - box_center(path.bounds, 0))
        pen = TTGlyphPen(None)
        for contour in path.contours:
            edges = segments(contour)
            pen.moveTo(edges[0].start)
            draw_segments(pen, edges)
            pen.closePath()
        drawings.append(pen.glyph())
    reference = drawings[0]
    if any(glyph.flags != reference.flags or glyph.endPtsOfContours != reference.endPtsOfContours
           for glyph in drawings[1:]):
        raise ValueError("Single-storey g changed contour structure between masters")
    return drawings


def rebuild_upright_g(font, family, masters, model, default):
    if ALTERNATE not in font["glyf"]:
        return
    drawings = upright_g_drawings(masters, family, align_to=ALTERNATE)
    install_masters(font, font, ALTERNATE, drawings[default],
                    [drawing.coordinates for drawing in drawings], model, default)
    for name in component_users(font, {ALTERNATE}):
        refresh_bounds(font, name)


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
