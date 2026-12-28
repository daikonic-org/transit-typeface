"""Matched proportional fractions and per mille for Sans and System."""

from collections import defaultdict
from itertools import product

from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.TupleVariation import TupleVariation
import uharfbuzz as hb

from check_code_rebuild import shape
from code_unicode_operators import encode_operators
from code_weight_width_trial import sanitize
from font_feature_tools import (add_features, append_glyph, expanded_variations, from_paths,
                                inherit_pair_positioning, sync_variable_advances)
from italic_returns import raw_outline
from sans_baseline_trial import build_variations, components, subset_contours
from syntax_numeral_study import (DIGITS, SUB, SUP, VULGAR_FRACTIONS, numeral_slash,
                                  numerals, register_numeral_features)
from system_italic import designspace
from system_metrics import set_advances


PER_MILLE = "perthousand"
LOWER_RING = "percent.lowerRing"
RING_GAP = 36


def glyph_class(names, suffix):
    return "[" + " ".join(n + suffix for n in names) + "]"


def add_proportional_fractions(font, family, *, live_components=False):
    if live_components:
        rebuild_fraction_drawings(font)
        # Replace the fraction routes inherited from a fully built Sans so
        # System's tabular digits participate in the same fraction rules.
        for record in font["GSUB"].table.FeatureList.FeatureRecord:
            if record.FeatureTag in {"frac", "numr", "dnom"}:
                record.Feature.LookupListIndex = []
                record.Feature.LookupCount = 0
        register_numeral_features(font, family)
    else:
        numerals(font, family, include_oldstyle=False)
    add_common_fractions(font)
    add_per_mille(font)
    return {"fraction", LOWER_RING, PER_MILLE,
            *(digit + suffix for digit in DIGITS for suffix in (".numr", ".dnom")),
            *(f"uni{codepoint:04X}" for codepoint in VULGAR_FRACTIONS)}


def rebuild_fraction_drawings(font):
    """Share miniature digits as live parts, including composite donor figures."""
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=loc) for loc in locations]
    from_paths(font, "fraction", locations, [numeral_slash(master) for master in masters], 180)
    aliases = {}
    for digit, sup, sub in zip(DIGITS, SUP, SUB, strict=True):
        for suffix, base, dy in ((".numr", sup, -80), (".dnom", sub, 100)):
            name = digit + suffix
            append_glyph(font, name, components([(base, (0, dy))]), [], font["hmtx"][base][0], base)
            aliases[name] = base
    sync_variable_advances(font, aliases)
    assemble_fractions(font, masters, model, default, VULGAR_FRACTIONS)


def assemble_fractions(font, masters, model, default, fractions):
    codepoints = {"⁄": "fraction"}
    advances = {}
    for codepoint, (numerator, denominator) in fractions.items():
        parts = [*(DIGITS[int(d)] + ".numr" for d in numerator), "fraction",
                 *(DIGITS[int(d)] + ".dnom" for d in denominator)]
        positions, widths = [], []
        for master in masters:
            x = 0
            offsets = []
            for name in parts:
                offsets.append((x, 0))
                x += otRound(master[name].width)
            positions.append(offsets)
            widths.append(x)
        name = f"uni{codepoint:04X}"
        glyph = components(list(zip(parts, positions[default], strict=True)))
        append_glyph(font, name, glyph, build_variations(model, positions), widths[default])
        codepoints[chr(codepoint)] = name
        advances[name] = widths
    set_advances(font, advances, model)
    encode_operators(font, codepoints)


def percent_lower_ring(percent):
    contours = list(percent.contours)
    counter = min(
        (index for index, part in enumerate(contours) if not part.clockwise),
        key=lambda index: contours[index].bounds[1],
    )
    left, bottom, right, top = contours[counter].bounds
    outer = min(
        (index for index, part in enumerate(contours)
         if part.clockwise and part.bounds[0] < left and part.bounds[1] < bottom
         and part.bounds[2] > right and part.bounds[3] > top),
        key=lambda index: contours[index].bounds[3],
    )
    return outer, counter


def add_per_mille(font):
    # Keep percent intact and extract the additional ring with its original deltas.
    replacing = PER_MILLE in font["glyf"]
    percent = font.getBestCmap()[ord("%")]
    donor = font["glyf"][percent]
    indices = percent_lower_ring(raw_outline(font.getGlyphSet(), percent))
    other_contours = {end for i, end in enumerate(donor.endPtsOfContours) if i not in indices}
    ring, points = subset_contours(donor, other_contours)
    variations = [
        TupleVariation(dict(support), [deltas[i] for i in points] + [(0, 0)] * 4)
        for support, deltas in expanded_variations(font, percent).items()
    ]
    append_glyph(font, LOWER_RING, ring, variations, 0)
    locations, model, default = designspace(font)
    positions, advances = [], []
    for location in locations:
        glyphs = font.getGlyphSet(location=location)
        left, _, right, _ = raw_outline(glyphs, LOWER_RING).bounds
        shift = otRound(right - left + RING_GAP)
        positions.append([(0, 0), (shift, 0)])
        advances.append(otRound(glyphs[percent].width) + shift)
    glyph = components(list(zip((percent, LOWER_RING), positions[default], strict=True)))
    append_glyph(font, PER_MILLE, glyph, build_variations(model, positions), advances[default])
    set_advances(font, {PER_MILLE: advances}, model)
    encode_operators(font, {"‰": PER_MILLE})
    inherit_pair_positioning(font, {percent: PER_MILLE}, replace=replacing)


def add_common_fractions(font, fractions=VULGAR_FRACTIONS):
    cmap = font.getBestCmap()
    digits = {char: cmap[ord(char)] for char in '0123456789'}
    numerators = glyph_class(digits.values(), ".numr")
    denominators = glyph_class(digits.values(), ".dnom")
    assemblies = defaultdict(list)
    carets = []
    for codepoint, (n, d) in fractions.items():
        parts = [*(digits[x] + ".numr" for x in n), "fraction", *(digits[x] + ".dnom" for x in d)]
        fraction = cmap[codepoint]
        assemblies[len(d)].append((parts, fraction))
        advance = 0
        stops = []
        for part in parts[:-1]:
            advance += font['hmtx'][part][0]
            stops.append(str(advance))
        carets.append(f"LigatureCaretByPos {fraction} {' '.join(stops)};")
    rules = ["languagesystem DFLT dflt;", "languagesystem latn dflt;"]
    lookups = []
    # Match only complete fractions after frac has shaped the small digits.
    for length, pairs in sorted(assemblies.items(), reverse=True):
        name = f"CommonFraction{length}"
        rules.append(f"lookup Join{name} {{")
        rules.extend(f"sub {' '.join(parts)} by {full};" for parts, full in pairs)
        rules.append(f"}} Join{name};")
        rules.append(f"lookup {name} {{")
        marked = " ".join([numerators+"'", "fraction'", *([denominators+"'"]*length)])
        rules.extend((f"ignore sub {numerators} {marked};", f"ignore sub {marked} {denominators};"))
        for parts, _ in pairs:
            right = " ".join(part+"'" for part in parts[1:])
            rules.append(f"sub {parts[0]}' lookup Join{name} {right};")
        rules.append(f"}} {name};")
        lookups.append(f"lookup {name};")
    rules.extend(["feature frac {", *lookups, "} frac;", "table GDEF {", *carets, "} GDEF;"])
    add_features(font, "\n".join(rules))


def positioned(engine, text, flags):
    return [row[:1] + row[2:] for row in shape(engine, text, flags)]


def verify_static_fractions(path):
    engine = hb.Font(hb.Face(path.read_bytes()))
    for cp, (numerator, denominator) in VULGAR_FRACTIONS.items():
        encoded = chr(cp)
        typed = f"{numerator}/{denominator}"
        assert positioned(engine, encoded, {"frac": False}) == positioned(engine, typed, {"frac": True}), (
            path, encoded, typed,
        )
    assert shape(engine, "‰", {})[0][0] == PER_MILLE, path


def verify_proportional_fractions(source, path, family):
    """Check source behavior and exact parity in the generated proof faces."""
    sanitize(path)
    baseline, candidate = (hb.Font(hb.Face(f.read_bytes())) for f in (source, path))
    with TTFont(source) as original, TTFont(path) as font:
        assert font.getGlyphOrder()[:len(original.getGlyphOrder())] == original.getGlyphOrder()
        assert font.getBestCmap().items() >= original.getBestCmap().items()
        assert font.getBestCmap()[ord("‰")] == PER_MILLE
        verify_per_mille(font)
        assert {"frac", "numr", "dnom"} <= {
            record.FeatureTag for record in font["GSUB"].table.FeatureList.FeatureRecord
        }

    axes = {"wght": (250, 325, 350, 475, 600)}
    if family == "system":
        axes.update({"wdth": (94, 97.5, 100, 108), "opsz": (10.91, 15.27, 26.5, 39.27)})

    for values in product(*axes.values()):
        location = dict(zip(axes, values, strict=True))
        for engine in (baseline, candidate):
            engine.set_variations(location)
        for tabular in (False, True) if family == "system" else (False,):
            plain = {"tnum": tabular, "frac": False}
            enabled = plain | {"frac": True}
            for cp, (n, d) in VULGAR_FRACTIONS.items():
                for slash in ("/", "⁄"):
                    one, typed = chr(cp), n + slash + d
                    for direct, composed in ((one, typed), (f"2 {one} kg", f"2 {typed} kg")):
                        assert positioned(candidate, direct, plain) == positioned(candidate, composed, enabled), (
                            path, location, tabular, direct, composed,
                        )
            for text in ("123/345", "11/20", "32/12", "31/10", "1/109"):
                rows = shape(candidate, text, enabled)
                assert len(rows) == len(text) and "fraction" in {row[0] for row in rows}, (
                    path, location, tabular, text, rows,
                )
            for text in ("01/12", "1/10", "02:43", "34 kg", "office"):
                assert shape(baseline, text, plain) == shape(candidate, text, plain), (
                    path, location, tabular, text,
                )


def verify_per_mille(font):
    replacing = PER_MILLE in font["glyf"]
    percent = font.getBestCmap()[ord("%")]
    locations, _, _ = designspace(font)
    for location in locations:
        glyphs = font.getGlyphSet(location=location)
        percent_path = raw_outline(glyphs, percent)
        percent_paths = list(percent_path.contours)
        per_mille_paths = list(raw_outline(glyphs, PER_MILLE).contours)
        copied = [percent_paths[i] for i in percent_lower_ring(percent_path)]
        assert per_mille_paths[:-2] == percent_paths, location
        shift = glyphs[PER_MILLE].width - glyphs[percent].width
        actual_shift = per_mille_paths[-2].bounds[0] - copied[0].bounds[0]
        assert abs(shift - actual_shift) < 1.5, location
        for original, extra in zip(copied, per_mille_paths[-2:], strict=True):
            assert original.verbs == extra.verbs, location
            assert all(abs(ex - ox - actual_shift) < .002 and ey == oy
                       for (ox, oy), (ex, ey) in zip(original.points, extra.points, strict=True)), location
        gap = per_mille_paths[-2].bounds[0] - copied[0].bounds[2]
        assert abs(gap - RING_GAP) < 1.5, location
