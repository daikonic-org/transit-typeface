"""Opt-in Rust lifetime accents for the Code review."""

from collections import defaultdict
from copy import copy
from itertools import product
from math import ceil

from fontTools.misc.roundTools import otRound
from fontTools.otlLib.builder import buildCoverage, buildLookup, buildSinglePos
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables.otBase import ValueRecord
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont
import uharfbuzz as hb

from audit import shape_from_glyphs
from check_code_rebuild import shape
from code_gpos_lateral import add_positioning_alias
from feature_routing import (
    LANGUAGES, features, position_value, set_lookups, substitution_outputs, subtables,
)
from font_feature_tools import add_features, master_locations
from syntax_numeral_study import rust_lifetime_rules


FEATURE = "cv04"
APOSTROPHE = "quotesingle"
MACRON = "macron"
ACCENT = "quotesingle.lifetime.accent"
CLEARANCE = 72


def bounds(glyphs, name):
    pen = BoundsPen(glyphs)
    glyphs[name].draw(pen)
    return pen.bounds


def tittle_center(glyphs, name):
    top = max(shape_from_glyphs(glyphs, name).contours, key=lambda contour: contour.bounds[3])
    left, _, right, _ = top.bounds
    return (left + right) / 2


def dotless_initials(font):
    cmap = font.getBestCmap()
    return {"i": cmap[0x0131], "j": cmap[0x0237]}


def kern_first_values(lookup, first, following):
    """Read the movement of the first glyph from a contextual positioning action."""
    seen = set()
    for table in subtables(lookup):
        if isinstance(table, otTables.SinglePos):
            for i, glyph in enumerate(table.Coverage.glyphs):
                if glyph in first and glyph not in seen:
                    seen.add(glyph)
                    yield glyph, None, table.Value if table.Format == 1 else table.Value[i]
        elif isinstance(table, otTables.PairPos) and table.Format == 1:
            for glyph, pairs in zip(table.Coverage.glyphs, table.PairSet, strict=True):
                if glyph not in first:
                    continue
                for pair in pairs.PairValueRecord:
                    second = pair.SecondGlyph
                    if second in following and (glyph, second) not in seen:
                        seen.add((glyph, second))
                        yield glyph, second, pair.Value1
        else:
            raise ValueError(f"Unexpected lifetime kerning action: {type(table).__name__}")


def follow_initial_kerning(font, initials, *, first_lookup=0):
    """Give the macron the same horizontal movement as its following initial."""
    listing = font["GPOS"].table.LookupList
    lookups = listing.Lookup
    glyph_map = font.getReverseGlyphMap()
    accent = buildCoverage([ACCENT], glyph_map)
    selectors = {}

    def selector(value):
        offset = getattr(value, "XPlacement", 0)
        device = getattr(value, "XPlaDevice", None)
        if not (offset or device):
            return None
        key = (offset, device and (device.StartSize, device.EndSize, device.DeltaFormat,
                                   tuple(getattr(device, "DeltaValue", ()))))
        if key not in selectors:
            selectors[key] = len(lookups)
            placement = ValueRecord(0x0011 if device else 0x0001, src=value)
            lookups.append(buildLookup(buildSinglePos({ACCENT: placement}, glyph_map)))
        return selectors[key]

    # Mirror each rule on the preceding accent in the same lookup, so the
    # adjustment follows the original kerning toggle and precedence.
    for index in features(font, "GPOS")["kern"].LookupListIndex:
        if index < first_lookup:
            continue
        lookup = lookups[index]
        copied = []
        for source in subtables(lookup):
            if not isinstance(source, otTables.ChainContextPos) or source.Format != 3:
                continue
            before = source.BacktrackCoverage
            if before and ACCENT not in before[0].glyphs:
                continue
            first = initials.intersection(source.InputCoverage[0].glyphs)
            if not first:
                continue
            assert len(source.InputCoverage) == 1
            following = source.LookAheadCoverage
            actions = [record for record in source.PosLookupRecord if record.SequenceIndex == 0]
            assert len(actions) <= 1

            def mirror(glyphs, seconds, action):
                rule = copy(source)
                rule.BacktrackCoverage = before[1:]
                rule.BacktrackGlyphCount = len(rule.BacktrackCoverage)
                rule.InputCoverage = [accent]
                tail = [buildCoverage(seconds, glyph_map), *following[1:]] if seconds else following
                rule.LookAheadCoverage = [buildCoverage(glyphs, glyph_map), *tail]
                rule.LookAheadGlyphCount = len(rule.LookAheadCoverage)
                rule.PosLookupRecord = []
                if action is not None:
                    record = otTables.PosLookupRecord()
                    record.SequenceIndex = 0
                    record.LookupListIndex = action
                    rule.PosLookupRecord.append(record)
                rule.PosCount = len(rule.PosLookupRecord)
                copied.append(rule)

            if actions:
                by_initial = defaultdict(set)
                for glyph, second, value in kern_first_values(
                    lookups[actions[0].LookupListIndex], first, following[0].glyphs if following else (),
                ):
                    action = selector(value)
                    if action is not None:
                        by_initial[action, glyph].add(second)
                groups = defaultdict(list)
                for (action, glyph), seconds in by_initial.items():
                    groups[action, frozenset(seconds - {None})].append(glyph)
                for (action, seconds), glyphs in groups.items():
                    mirror(glyphs, seconds, action)
            # Retain first-match behavior for ignore rules and unused nested values.
            mirror(first, (), None)
        if copied:
            extension = lookup.LookupType == 9
            lookup.SubTable.extend(buildLookup(copied, table="GPOS", extension=extension).SubTable)
            lookup.SubTableCount = len(lookup.SubTable)
    listing.LookupCount = len(lookups)


def apply_lifetime_accent(font):
    lookups = font["GSUB"].table.LookupList.Lookup
    contextual = features(font, "GSUB")["calt"]
    lifetime = {i for i in contextual.LookupListIndex
                if "quotesingle.lifetime" in substitution_outputs(lookups, i)}
    if len(lifetime) != 1:
        raise ValueError("Expected one contextual lifetime substitution")
    set_lookups(contextual, set(contextual.LookupListIndex) - lifetime)

    cmap = font.getBestCmap()
    rules, starts = rust_lifetime_rules(
        cmap, 32, feature=FEATURE, marker=ACCENT,
        quoted_infixes=[cmap[ord(char)] for char in ":./-@%="],
    )
    # Give the apostrophe a distinct caret while keeping the combined
    # advance exact at every width. The initial gives back this fixed amount.
    caret = font["hmtx"][APOSTROPHE][0] // 2
    add_positioning_alias(font, ACCENT, MACRON, advance=caret)
    dotless = dotless_initials(font)
    for original, initial in dotless.items():
        rules.append(f"feature {FEATURE} {{ sub {ACCENT} {original}' by {initial}; }} {FEATURE};")
    add_features(font, "\n".join(rules))

    feature = features(font, "GSUB")[FEATURE]
    parameters = otTables.FeatureParamsCharacterVariants()
    parameters.Format = 0
    parameters.FeatUILabelNameID = font["name"].addName("Rust lifetime accents")
    parameters.FeatUITooltipTextNameID = 0
    parameters.SampleTextNameID = 0
    parameters.NumNamedParameters = 0
    parameters.FirstParamUILabelNameID = 0
    parameters.Character = [ord("'")]
    feature.FeatureParams = parameters

    initials = position_lifetime_accent(font, starts, dotless, caret)
    follow_initial_kerning(font, initials)


def rebuild_lifetime_positioning(font):
    """Recompute mark placement after changes to the target outlines."""
    _, starts = rust_lifetime_rules(font.getBestCmap(), 32)
    feature = features(font, "GPOS")[FEATURE]
    if len(feature.LookupListIndex) != 1:
        raise ValueError("Expected one lifetime positioning lookup")
    set_lookups(feature, ())
    position_lifetime_accent(font, starts, dotless_initials(font), font["hmtx"][ACCENT][0])


def position_lifetime_accent(font, starts, dotless, caret):
    _, locations = master_locations(font)
    profiles = defaultdict(list)
    high = font["OS/2"].usWinAscent
    masters = [font.getGlyphSet(location=location) for location in locations]
    quotes = [bounds(gs, ACCENT) for gs in masters]
    start_set = set(starts)
    targets = sorted(name for name in font.getGlyphOrder()
                     if name.partition(".")[0] in start_set)
    dotted = {initial: original for original, initial in dotless.items()}
    for name in targets:
        positions = []
        for glyphs, (ql, qb, qr, qt) in zip(masters, quotes, strict=True):
            ink = bounds(glyphs, name)
            if ink is None:
                break
            left, _, right, top = ink
            center = tittle_center(glyphs, dotted[name]) if name in dotted else (left + right) / 2
            dx = center - (ql + qr) / 2
            dy = top + CLEARANCE - qb
            positions.append((otRound(dx), otRound(dy), 0))
            high = max(high, ceil(qt + dy))
        else:
            profiles[tuple(positions)].append(name)
    initial = f"<{-caret} 0 {-caret} 0>"
    rules = [f"pos {ACCENT}' {position_value(locations, offsets)} [{' '.join(names)}]' {initial};"
             for offsets, names in profiles.items()]
    add_features(font, f"{LANGUAGES} feature {FEATURE} {{ lookup PlaceLifetimeAccent useExtension {{ "
                 f"{' '.join(rules)} }} PlaceLifetimeAccent; }} {FEATURE};", variable=True)
    font["OS/2"].usWinAscent = high
    return set(targets)


def verify_lifetime_accent(path):
    engine = hb.Font(hb.Face(path.read_bytes()))
    positives = {
        "'a": 1, "&'a": 1, "Vec<'a>": 1, "<'a, 'b>": 2, "&'_": 1, "'static": 1,
        "'outer: loop { break 'outer; }": 2, "&'i": 1, "&'j": 1, "Vec<'T>": 1, "&'á": 1,
        "fn read<'a>(x: &'a T) -> &'a T { x }": 3,
        "&'font": 1, "&'filler": 1, "&'origin": 1, "Vec<'TC>": 1,
    }
    negatives = ("'node:child_process';", "'node-child_process';", "'node/path';",
                 "'a'", "'_'", "'á'", "'i' 'j'", "i j", "don't", "'word'", "Vec<'a'>", "&'a'", "'\\n'")
    with TTFont(path) as font:
        assert font.getBestCmap()[ord("'")] == APOSTROPHE
        component, = font["glyf"][ACCENT].components
        assert component.getComponentInfo() == (MACRON, (1, 0, 0, 1, 0, 0))
        caret = font["hmtx"][ACCENT][0]
        dotless = dotless_initials(font)
        for weight, width, height in product((250, 350, 385, 500), (94, 96.5, 100, 103.5, 108), (480, 506, 535, 570)):
            location = {"wght": weight, "wdth": width, "XHGT": height}
            engine.set_variations(location)
            glyphs = font.getGlyphSet(location=location)
            for calt, kern in product((False, True), repeat=2):
                plain = {"calt": calt, "kern": kern}
                accent = {**plain, FEATURE: True}
                for sample in negatives:
                    off, on = shape(engine, sample, plain), shape(engine, sample, accent)
                    assert off == on and not any("lifetime" in row[0] for row in off), (sample, on)
                for sample, count in positives.items():
                    off, on = shape(engine, sample, plain), shape(engine, sample, accent)
                    assert not any("lifetime" in row[0] for row in off), (sample, off)
                    assert [row[1] for row in off] == [row[1] for row in on], (sample, on)
                    marks = [i for i, row in enumerate(on) if row[0] == ACCENT]
                    assert len(marks) == count, (sample, on)
                    adjusted = {offset for i in marks for offset in (i, i + 1)}
                    assert all(old[2] == new[2] for j, (old, new) in enumerate(zip(off, on, strict=True))
                               if j not in adjusted), (location, sample, off, on)
                    for i in marks:
                        mark, target = on[i:i + 2]
                        assert mark[2] == caret and target[2] == off[i + 1][2] - caret > 0, (
                            location, sample, mark, target,
                        )
                        assert mark[2] + target[2] == off[i + 1][2], (location, sample, mark, target)
                        original = off[i + 1][0]
                        assert target[0] == dotless.get(original, original), (location, sample, target)
                        assert target[4] == off[i + 1][4] - caret, (location, sample, target)
                        left, _, right, _ = bounds(glyphs, ACCENT)
                        center = ((left + right) / 2) + mark[4]
                        initial_left, _, initial_right, _ = bounds(glyphs, target[0])
                        anchor = (initial_left + initial_right) / 2
                        if original in dotless:
                            anchor = tittle_center(glyphs, original)
                        shift = center - (mark[2] + target[4] + anchor)
                        assert abs(shift) <= 3, (location, sample, plain, shift)
                        gap = bounds(glyphs, ACCENT)[1] + mark[5] - bounds(glyphs, target[0])[3] - target[5]
                        assert abs(gap - CLEARANCE) <= 4, (location, sample, gap)
                if calt:
                    for flags in (plain, accent):
                        names = [row[0] for row in shape(engine, "Vec<'a>", flags)]
                        assert "less.generic" in names and "greater.generic" in names, names
