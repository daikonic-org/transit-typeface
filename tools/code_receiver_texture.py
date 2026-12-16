"""Build the three-width texture feature for the rebuilt Code upright."""

from collections import defaultdict
from copy import deepcopy
import unicodedata

from fontTools.misc.roundTools import otRound
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from fontTools.ttLib.tables import otTables

from code_boundary_spacing import identifier_glyphs
from code_receiver_shapes import remap
from font_feature_tools import (
    add_features, append_glyph, expanded_variations, inherit_pair_positioning, label_stylistic_set,
)
from sans_baseline_trial import build_variations, clear_hints
from system_accents import install_masters
from system_italic import designspace


FEATURE = "ss03"
OFF_FEATURE = "ss04"
DONORS = "aijl"
RECEIVERS = "mw"
PUNCTUATION = '.,:;!?"‘’“”'
HALF_WIDTH = 18
LANGUAGES = ["languagesystem DFLT dflt;", "languagesystem latn dflt;"]


def inherited_positions(font, aliases):
    inherit_pair_positioning(font, aliases)

    def replacements(coverage):
        return {alias: source for source in coverage.glyphs for alias in aliases.get(source, ())}

    for lookup in font["GPOS"].table.LookupList.Lookup:
        for wrapped in lookup.SubTable:
            table = getattr(wrapped, "ExtSubTable", wrapped)
            if isinstance(table, otTables.SinglePos):
                coverage = table.Coverage
                added = replacements(coverage)
                if added:
                    names = sorted(set(coverage.glyphs) | added.keys(), key=font.getGlyphID)
                    if table.Format == 2:
                        values = dict(zip(coverage.glyphs, table.Value, strict=True))
                        table.Value = [values[added.get(name, name)] for name in names]
                        table.ValueCount = len(names)
                    coverage.glyphs = names
            for field in ("BacktrackCoverage", "InputCoverage", "LookAheadCoverage"):
                for coverage in getattr(table, field, ()):
                    coverage.glyphs = sorted(
                        set(coverage.glyphs) | replacements(coverage).keys(),
                        key=font.getGlyphID,
                    )


def widen_m(points, half):
    floor = min(y for _, y in points)
    edges = sorted({x for x, y in points if y == floor})
    assert len(edges) == 6, "Expected three stems at the foot of Code m"
    widened = [x + dx for x, dx in zip(edges, (-half, -half, 0, 0, half, half), strict=True)]
    return ((remap(x, edges, widened), y) for x, y in points)


def widen_w(points, half):
    left, bottom, right, top = points.calcBounds()
    center_x = (left + right) / 2
    center_y = (top + bottom) / 2
    # Move both sides of each terminal together. The middle peak stays fixed.
    for x, y in points:
        shift = half if y == top else half / 2 if y <= center_y else 0
        yield x + (shift if x > center_x else -shift), y


def rebuild_receiver_drawings(font, *, existing_only=True):
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=loc) for loc in locations]
    aliases = defaultdict(list)
    for receiver, widen in (("m", widen_m), ("w", widen_w)):
        originals = [master[receiver]._getGlyphAndOffset() for master in masters]
        for form, half in (("middle", HALF_WIDTH / 2), ("wide", HALF_WIDTH)):
            name = f"{receiver}.texture.{form}"
            present = name in font["glyf"]
            if existing_only and not present:
                continue
            points = [
                GlyphCoordinates((otRound(x + offset), otRound(y))
                                 for x, y in widen(glyph.coordinates, half))
                for glyph, offset in originals
            ]
            glyph = deepcopy(font["glyf"][receiver])
            if present:
                install_masters(font, font, name, glyph, points, model, default)
            else:
                glyph.coordinates = points[default]
                clear_hints(glyph)
                variations = build_variations(model, points, expanded_variations(font, receiver))
                append_glyph(font, name, glyph, variations, font["hmtx"][receiver][0], metric_source=receiver)
            aliases[receiver].append(name)
    return aliases


def receiver_drawings(font):
    aliases = rebuild_receiver_drawings(font, existing_only=False)
    inherited_positions(font, aliases)


def common_classes(font):
    glyph_classes = font["GDEF"].table.GlyphClassDef.classDefs
    cmap = font.getBestCmap()
    marks = {g for g, kind in glyph_classes.items() if kind == 3}
    marks.update(g for cp, g in cmap.items() if unicodedata.category(chr(cp)).startswith("M"))
    groups = {
        "Receiver": list(RECEIVERS),
        "Donor": list(DONORS),
        "TextureMark": sorted(marks),
        "SingleQuote": [name for name in font.getGlyphOrder() if name.partition(".")[0] == "quotesingle"],
    }
    groups["Available"] = list(DONORS) + [cmap[ord(c)] for c in PUNCTUATION]
    groups["Run"] = sorted(identifier_glyphs(font))
    for form in ("middle", "wide"):
        groups[f"Receiver{form.title()}"] = [f"{letter}.texture.{form}" for letter in RECEIVERS]
    return [f"@{name} = [{' '.join(glyphs)}];" for name, glyphs in groups.items()]


def add_texture(font, *, shift_intermediate=False):
    receiver_drawings(font)
    quote_guard = ("ignore sub @SingleQuote @Receiver', @Receiver' @SingleQuote, "
                   "@SingleQuote @Donor @Receiver', @Receiver' @Donor @SingleQuote;")
    rules = [
        "lookup IsolatedPairs {",
        "ignore sub @Receiver' @TextureMark;",
        quote_guard,
        "ignore sub @Run i @Receiver', i @Receiver' @Run, "
        "@Run @Receiver' i, @Receiver' i @Run;",
        "sub i @Receiver' by @ReceiverWide;",
        "sub @Receiver' i by @ReceiverWide;",
        "} IsolatedPairs;",
        "lookup ReceiverWidths {",
        "ignore sub @Receiver' @TextureMark;",
        quote_guard,
        "sub @Available @Receiver' @Available by @ReceiverWide;",
        "sub @Available @Receiver' by @ReceiverMiddle;",
        "sub @Receiver' @Available by @ReceiverMiddle;",
        "} ReceiverWidths;",
    ]
    calls = "lookup IsolatedPairs; lookup ReceiverWidths;"
    if shift_intermediate:
        rules.extend([
            "lookup PlaceIntermediate {",
            "ignore pos @Available @ReceiverMiddle' @Available;",
            f"pos @Available @ReceiverMiddle' <-{HALF_WIDTH // 2} 0 0 0>;",
            f"pos @ReceiverMiddle' <{HALF_WIDTH // 2} 0 0 0> @Available;",
            "} PlaceIntermediate;",
        ])
        calls += " lookup PlaceIntermediate;"
    restore = " ".join(f"sub [{letter}.texture.middle {letter}.texture.wide] by {letter};"
                       for letter in RECEIVERS)
    add_features(font, "\n".join([
        *LANGUAGES, *common_classes(font), *rules,
        f"feature calt {{ {calls} }} calt;",
        f"feature {FEATURE} {{ {calls} }} {FEATURE};",
        f"feature {OFF_FEATURE} {{ {restore} }} {OFF_FEATURE};",
    ]))
    label_stylistic_set(font, FEATURE, "Texture healing")
    label_stylistic_set(font, OFF_FEATURE, "Disable texture healing")
