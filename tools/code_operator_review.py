"""Review Code's positioned triple shift and assignment alignment."""

from itertools import product

from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import Glyph

import uharfbuzz as hb

from audit import shape_from_glyphs
from code_assignment_alignment import align_assignment, center_y
from code_boundary_spacing import identifier_glyphs
from code_binary_ligatures import placements
from code_extended_operators import GAPS
from code_gpos_lateral import split_advance
from code_syntax_build import syntax_names
from code_weight_width_trial import sanitize
from feature_routing import (
    COMPACTION, LANGUAGES, features, glyph_state, position_value, subtables,
)
from font_feature_tools import (
    add_features, append_glyph, inherit_pair_positioning, master_locations, sync_variable_advances,
)


SHIFT_SPACE = "temp.leftShiftSpace"
COMMENT_SPACE = "temp.commentSpace"
SHIFT_PARTS = ("less",) * 3


def inherit_space(font, alias=SHIFT_SPACE):
    """Keep the marker transparent to existing positioning around whitespace."""
    inherit_pair_positioning(font, {"space": alias})
    for lookup in font["GPOS"].table.LookupList.Lookup:
        for table in subtables(lookup):
            for attribute in ("BacktrackCoverage", "InputCoverage", "LookAheadCoverage"):
                for coverage in getattr(table, attribute, ()):
                    if "space" in coverage.glyphs and alias not in coverage.glyphs:
                        coverage.glyphs.append(alias)


def shift_offsets(glyphs, *, compact):
    cell = otRound(glyphs["space"].width)
    origins = placements(glyphs, "<<<", SHIFT_PARTS, GAPS[">>>"])
    # Match the right shift's fit and put the compact drawing one half-cell left.
    advances = split_advance(cell * (2 if compact else 3), 3)
    cursor = 0
    offsets = []
    for (x, y), advance in zip(origins, advances, strict=True):
        offsets.append((x - cursor - (cell / 2 if compact else 0), y, advance - cell))
        cursor += advance
    return offsets


def position_triple_shift(font):
    append_glyph(font, SHIFT_SPACE, Glyph(), [], font["hmtx"]["space"][0], metric_source="space")
    sync_variable_advances(font, [SHIFT_SPACE])
    inherit_space(font)
    gsub = font["GSUB"].table
    old_count = len(gsub.LookupList.Lookup)
    add_features(font, f"""
        {LANGUAGES}
        feature {COMPACTION} {{
          ignore sub space space less less less space', space less less less space' space;
          sub space less less less space' by {SHIFT_SPACE};
        }} {COMPACTION};
    """)
    gated = {i: (COMPACTION, ("calt", COMPACTION), "liga")
             for i in features(font, "GSUB")[COMPACTION].LookupListIndex if i >= old_count}
    glyph_state(font, gsub, gated)

    _, locations = master_locations(font)
    masters = [font.getGlyphSet(location=location) for location in locations]
    adjacent = [name for name in font.getGlyphOrder()
                if name in ("less", "greater", "equal") or name.startswith("less.generic")]
    operands = sorted(identifier_glyphs(font, contextual=True))

    def positioned(compact):
        offsets = zip(*(shift_offsets(glyphs, compact=compact) for glyphs in masters), strict=True)
        return " ".join(f"less' {position_value(locations, values)}" for values in offsets)

    add_features(font, f"""
        {LANGUAGES}
        @ShiftBoundary = [{' '.join(adjacent)}];
        @ShiftOperand = [{' '.join(operands)}];
        feature liga {{
            lookup FitTripleLeftShift {{
                ignore pos @ShiftBoundary less' less' less', less' less' less' @ShiftBoundary,
                           less' less' less' @ShiftOperand greater;
                pos space {positioned(True)} {SHIFT_SPACE};
                pos {positioned(False)};
            }} FitTripleLeftShift;
        }} liga;
    """, variable=True)


def apply_code_review(font):
    from code_lifetime_accent import apply_lifetime_accent

    apply_operator_review(font)
    apply_lifetime_accent(font)


def apply_operator_review(font):
    align_assignment(font)
    position_triple_shift(font)


def shaped(engine, sample, flags):
    buffer = hb.Buffer()
    buffer.add_str(sample)
    buffer.guess_segment_properties()
    hb.shape(engine, buffer, flags)
    return [(engine.get_glyph_name(info.codepoint), info.cluster, pos.x_advance, pos.x_offset, pos.y_offset)
            for info, pos in zip(buffer.glyph_infos, buffer.glyph_positions, strict=True)]


def verify_operator_review(released, candidate):
    sanitize(candidate)
    plain, review = (hb.Font(hb.Face(path.read_bytes())) for path in (released, candidate))
    with TTFont(released) as source, TTFont(candidate) as font:
        assert font.getBestCmap() == source.getBestCmap()
        assert font.getGlyphOrder()[:len(source.getGlyphOrder())] == source.getGlyphOrder()
        name = syntax_names(font)[":="]
        for weight, width, height in product((250, 350, 400, 500), (94, 100, 108), (480, 506, 570)):
            location = {"wght": weight, "wdth": width, "XHGT": height}
            plain.set_variations(location)
            review.set_variations(location)
            cell = shaped(plain, " ", {})[0][2]
            glyphs = font.getGlyphSet(location=location)
            lower, upper, eq = glyphs[name]._getGlyphAndOffset()[0].components
            bars = sorted(center_y(bar) + eq.y for bar in shape_from_glyphs(glyphs, eq.glyphName).contours)
            center = center_y(shape_from_glyphs(glyphs, lower.glyphName))
            assert all(abs(dot.y + center - bar) <= 1
                       for dot, bar in zip((lower, upper), bars, strict=True)), location
            for liga, calt, flip in product((False, True), repeat=3):
                flags = {"liga": liga, "calt": calt, COMPACTION: flip}
                compact = liga and calt != flip
                for sample in ("n <<< 2", "n<<<2", "n  <<< 2", "n <<<  2", "1 <<< 2"):
                    after = shaped(review, sample, flags)
                    before = shaped(plain, sample, flags)
                    reduction = compact and sample in ("n <<< 2", "1 <<< 2")
                    assert sum(row[2] for row in after) == (len(sample) - reduction) * cell, (location, sample, flags)
                    assert [(n, cluster, y) for n, cluster, _, _, y in before] == [
                        ("space" if n == SHIFT_SPACE else n, cluster, y)
                        for n, cluster, _, _, y in after
                    ], (location, sample, flags)
                    chevrons = [row for row in after if row[0] == "less"]
                    assert len(chevrons) == 3
                    assert any(row[3] for row in chevrons) == liga, (location, sample, flags)
                for sample in ("Vec<Vec<Vec<T>>>", "Fold<<<T>>>", "n <<<< 2", "n <<<= 2",
                               "n >>> 2", "x := y", "x:=y", "A := B"):
                    assert shaped(review, sample, flags) == shaped(plain, sample, flags), (location, sample, flags)
