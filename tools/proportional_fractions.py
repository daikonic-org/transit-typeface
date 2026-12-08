"""Matched proportional fractions for Sans and System."""

from collections import defaultdict
from itertools import product

from fontTools.ttLib import TTFont
import uharfbuzz as hb

from check_code_rebuild import shape
from code_weight_width_trial import sanitize
from font_feature_tools import add_features
from syntax_numeral_study import VULGAR_FRACTIONS, numerals


def glyph_class(names, suffix):
    return "[" + " ".join(n + suffix for n in names) + "]"


def add_proportional_fractions(font, family):
    numerals(font, family, include_oldstyle=False)
    add_common_fractions(font)


def add_common_fractions(font):
    cmap = font.getBestCmap()
    digits = {char: cmap[ord(char)] for char in '0123456789'}
    numerators = glyph_class(digits.values(), ".numr")
    denominators = glyph_class(digits.values(), ".dnom")
    assemblies = defaultdict(list)
    carets = []
    for codepoint, (n, d) in VULGAR_FRACTIONS.items():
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


def verify_proportional_fractions(source, path, family):
    """Check source behavior and exact parity in the generated proof faces."""
    sanitize(path)
    baseline, candidate = (hb.Font(hb.Face(f.read_bytes())) for f in (source, path))
    with TTFont(source) as original, TTFont(path) as font:
        assert font.getGlyphOrder()[:len(original.getGlyphOrder())] == original.getGlyphOrder()
        assert font.getBestCmap().items() >= original.getBestCmap().items()
        assert {"frac", "numr", "dnom"} <= {
            record.FeatureTag for record in font["GSUB"].table.FeatureList.FeatureRecord
        }

    axes = {"wght": (250, 325, 350, 475, 600)}
    if family == "system":
        axes.update({"wdth": (94, 97.5, 100, 108), "opsz": (10.91, 15.27, 26.5, 39.27)})

    def positioned(text, flags):
        return [row[:1] + row[2:] for row in shape(candidate, text, flags)]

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
                        assert positioned(direct, plain) == positioned(composed, enabled), (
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
