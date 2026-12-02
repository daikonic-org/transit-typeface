"""Build Code fractions and permille from its miniature digits and percent."""

from math import hypot
from unicodedata import normalize

from fontTools.misc.roundTools import otRound

from code_gpos_lateral import add_positioning_alias
from code_math import translated
from code_outlines import polygon
from code_unicode_operators import encode_operators, install_operator_masters
from font_feature_tools import TEMP_GLYPH_PREFIX, add_features
from italic_returns import raw_outline
from system_italic import designspace


DIGITS = "0123456789"
SUPERSCRIPT = "⁰¹²³⁴⁵⁶⁷⁸⁹"
SUBSCRIPT = "₀₁₂₃₄₅₆₇₈₉"
FRACTION_SLASH = "⁄"
VULGAR = {char: normalize("NFKD", char).split(FRACTION_SLASH) for char in "¼½¾⅐⅑⅒⅓⅔⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞↉"}
ENCODED = {FRACTION_SLASH: "fraction", "‰": "perthousand", **{char: f"uni{ord(char):04X}" for char in VULGAR}}
PERMILLE_RING_SCALE = .57
MIXED_WHOLE_PREFIX = f"{TEMP_GLYPH_PREFIX}mixedFraction."
FITTED_SLASH = f"{TEMP_GLYPH_PREFIX}fraction.fitted"
MAX_OPTICAL_ROW_DIGITS = 10


def fraction_slash(glyphs, cell, height, miniature_zero):
    from audit import spans

    zero = raw_outline(glyphs, miniature_zero)
    _, bottom, _, top = zero.bounds
    start, end = spans(zero, (bottom + top) / 2, 1)[0]
    rise = .28 * cell
    half_stroke = (end - start) * hypot(height, rise) / (2 * height)
    left, right = (cell - rise) / 2, (cell + rise) / 2
    return polygon(((left - half_stroke, 0), (right - half_stroke, height),
                    (right + half_stroke, height), (left + half_stroke, 0)))


def fit_miniatures(glyphs, names, center, cell):
    paths = [raw_outline(glyphs, name) for name in names]
    widths = [path.bounds[2] - path.bounds[0] for path in paths]
    gap = .045 * cell
    scale = .72 if len(paths) == 1 else .54
    cursor = center[0] - (sum(widths) * scale + gap * (len(paths) - 1)) / 2
    fitted = []
    for name, path, width in zip(names, paths, widths, strict=True):
        left, bottom, _, top = path.bounds
        x = otRound(cursor - left * scale)
        y = otRound(center[1] - (top + bottom) * scale / 2)
        fitted.append((name, (scale, 0, 0, scale, x, y)))
        cursor += width * scale + gap
    return fitted


def permille(glyphs, cell):
    percent, origin = glyphs["percent"]._getGlyphAndOffset()
    upper, lower, slash = percent.components
    scale = PERMILLE_RING_SCALE
    return (
        (upper.glyphName, (scale, 0, 0, scale, otRound(.21 * cell), upper.y)),
        (lower.glyphName, (-scale, 0, 0, -scale, otRound(.49 * cell), lower.y)),
        (lower.glyphName, (-scale, 0, 0, -scale, otRound(.81 * cell), lower.y)),
        translated(slash.glyphName, origin + slash.x, slash.y),
    )


def fraction_master(glyphs, cmap, height):
    cell = glyphs["space"].width
    upper = {digit: cmap[ord(char)] for digit, char in zip(DIGITS, SUPERSCRIPT, strict=True)}
    lower = {digit: cmap[ord(char)] for digit, char in zip(DIGITS, SUBSCRIPT, strict=True)}
    slash = fraction_slash(glyphs, cell, height, upper["0"])
    outlines = {ENCODED[FRACTION_SLASH]: slash}
    components = {ENCODED["‰"]: permille(glyphs, cell)}
    rise = height - raw_outline(glyphs, upper["1"]).bounds[3]
    lift = -raw_outline(glyphs, lower["1"]).bounds[1]
    for digit in DIGITS:
        name = cmap[ord(digit)]
        components[name + ".numr"] = (translated(upper[digit], y=rise),)
        components[name + ".dnom"] = (translated(lower[digit], y=lift),)
    for char, (numerator, denominator) in VULGAR.items():
        above = fit_miniatures(glyphs, [upper[digit] for digit in numerator], (.24 * cell, .79 * height), cell)
        below = fit_miniatures(glyphs, [lower[digit] for digit in denominator], (.76 * cell, .21 * height), cell)
        components[ENCODED[char]] = (*above, translated(ENCODED[FRACTION_SLASH]), *below)
    return outlines, components


def optical_row_rules(locations, cells, shoulder, position_value):
    """Even the pitch within each row, anchored on the digit beside the slash."""
    lookups = []
    for row, direction in (("Numerators", 1), ("Denominators", -1)):
        digits = f"@{row}"
        label = "FitFraction" + row
        slash = FITTED_SLASH
        rules = [f"lookup {label} {{"]
        for length in range(MAX_OPTICAL_ROW_DIGITS, 1, -1):
            # The context must cover the whole row. A partial fit would
            # leave an enlarged gap between the fitted and unfitted digits.
            tail = " ".join((digits + "'", *[digits] * (length - 1)))
            extra = f"{digits} {tail} {slash}" if direction > 0 else f"{slash} {tail} {digits}"
            rules.append(f"ignore pos {extra};")
            parts = []
            distances = range(length - 1, -1, -1) if direction > 0 else range(length)
            for distance in distances:
                position = ""
                if distance:
                    # Cap the total inset so long rows don't build up
                    # excessive padding at the outside of the fraction.
                    cuts = (min(.20 * cell, (.42 * cell + shoulder / 2) / (length - 1)) for cell in cells)
                    position = " " + position_value(
                        locations, ((direction * (distance * cut - shoulder / 2), 0, 0) for cut in cuts)
                    )
                parts.append(digits + "'" + position)
            row_text = " ".join(parts)
            context = f"{row_text} {slash}" if direction > 0 else f"{slash} {row_text}"
            rules.append(f"pos {context};")
        rules.append(f"}} {label};")
        lookups.extend(rules)
    return "\n".join(lookups)


def build_code_fractions(font):
    from feature_routing import COMPACTION, features, position_value

    locations, model, default = designspace(font)
    cmap = font.getBestCmap()
    height = font["OS/2"].sCapHeight
    masters = [font.getGlyphSet(location=location) for location in locations]
    install_operator_masters(font, [fraction_master(glyphs, cmap, height) for glyphs in masters], model, default)
    encode_operators(font, ENCODED)

    digits = [cmap[ord(char)] for char in DIGITS]
    ordinary = " ".join(digits)
    numerator = " ".join(name + ".numr" for name in digits)
    denominator = " ".join(name + ".dnom" for name in digits)
    vulgar = " ".join(ENCODED[char] for char in VULGAR)
    slash = ENCODED[FRACTION_SLASH]
    cells = [otRound(glyphs["space"].width) for glyphs in masters]
    shoulder = cells[default] // 4
    # The slash adds back exactly what the two neighboring digits give up.
    # Keeping all three adjustments integral keeps the sum exact as the cell varies.
    fitted_advance = 2 * shoulder
    add_positioning_alias(font, FITTED_SLASH, slash, advance=fitted_advance)
    numeral_fit = f"<{otRound(-shoulder / 2)} 0 {-shoulder} 0>"
    slash_fit = position_value(locations, (((fitted_advance - cell) / 2, 0, 0) for cell in cells))
    optical_rows = optical_row_rules(locations, cells, shoulder, position_value)

    # WebKit may restore a space's nominal width. Borrow the same advance
    # from the preceding digit instead, leaving both outlines in place.
    mixed_whole = [MIXED_WHOLE_PREFIX + name for name in digits]
    for alias, name in zip(mixed_whole, digits, strict=True):
        add_positioning_alias(font, alias, name, advance=0)
    existing = set(features(font, "GSUB")[COMPACTION].LookupListIndex)
    add_features(font, f"""
        languagesystem DFLT dflt;
        languagesystem latn dflt;
        @FractionDigits = [{ordinary}];
        @Numerators = [{numerator}];
        @Denominators = [{denominator}];
        @VulgarFractions = [{vulgar}];
        @MixedWholeDigits = [{' '.join(mixed_whole)}];
        feature frac {{
            sub @FractionDigits [slash {slash}]' @FractionDigits by {FITTED_SLASH};
            rsub @FractionDigits' [{FITTED_SLASH} @Numerators] by @Numerators;
            sub [{FITTED_SLASH} @Denominators] @FractionDigits' by @Denominators;
            pos @Numerators' {numeral_fit} {FITTED_SLASH} @Denominators;
            pos {FITTED_SLASH} {slash_fit};
            pos @Numerators {FITTED_SLASH} @Denominators' {numeral_fit};
            {optical_rows}
        }} frac;
        feature numr {{ sub @FractionDigits by @Numerators; }} numr;
        feature dnom {{ sub @FractionDigits by @Denominators; }} dnom;
        feature {COMPACTION} {{
            lookup MixedFractionSeparator {{
                sub @FractionDigits' space [@VulgarFractions @Numerators] by @MixedWholeDigits;
            }} MixedFractionSeparator;
        }} {COMPACTION};
    """, variable=True)
    return set(features(font, "GSUB")[COMPACTION].LookupListIndex) - existing
