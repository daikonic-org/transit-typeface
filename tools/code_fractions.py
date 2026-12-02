"""Build Code fractions and permille from its miniature digits and percent."""

from math import hypot
from unicodedata import normalize

from fontTools.misc.roundTools import otRound

from code_math import fit_box, translated
from code_outlines import polygon
from code_unicode_operators import encode_operators, install_operator_masters
from font_feature_tools import add_features
from italic_returns import raw_outline
from system_italic import designspace


DIGITS = "0123456789"
SUPERSCRIPT = "⁰¹²³⁴⁵⁶⁷⁸⁹"
SUBSCRIPT = "₀₁₂₃₄₅₆₇₈₉"
FRACTION_SLASH = "⁄"
VULGAR = {char: normalize("NFKD", char).split(FRACTION_SLASH) for char in "¼½¾⅐⅑⅒⅓⅔⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞↉"}
ENCODED = {FRACTION_SLASH: "fraction", "‰": "perthousand", **{char: f"uni{ord(char):04X}" for char in VULGAR}}
PERMILLE_RING = "perthousand.ring"
NUMERAL_ADVANCE = .66
SLASH_ADVANCE = .40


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
    outer, counter = sorted(raw_outline(glyphs, "percent.ring").contours, key=lambda path: -path.area)
    lo, bottom, hi, top = outer.bounds
    inner_lo, inner_bottom, inner_hi, inner_top = counter.bounds
    width = .275 * cell
    height = width * (top - bottom) / (hi - lo)
    ring = fit_box(outer, width, height, 0, 0)
    counter_width = max(width * .36, width - ((hi - lo) - (inner_hi - inner_lo)))
    counter_height = max(height * .36, height - ((top - bottom) - (inner_top - inner_bottom)))
    ring.addPath(fit_box(counter, counter_width, counter_height, 0, 0))
    percent, origin = glyphs["percent"]._getGlyphAndOffset()
    upper, lower, slash = percent.components
    parts = (
        translated(PERMILLE_RING, .21 * cell, upper.y), translated(PERMILLE_RING, .49 * cell, lower.y),
        translated(PERMILLE_RING, .81 * cell, lower.y), translated(slash.glyphName, origin + slash.x, slash.y),
    )
    return ring, parts


def fraction_master(glyphs, cmap, height):
    cell = glyphs["space"].width
    upper = {digit: cmap[ord(char)] for digit, char in zip(DIGITS, SUPERSCRIPT, strict=True)}
    lower = {digit: cmap[ord(char)] for digit, char in zip(DIGITS, SUBSCRIPT, strict=True)}
    slash = fraction_slash(glyphs, cell, height, upper["0"])
    ring, permille_parts = permille(glyphs, cell)
    outlines = {ENCODED[FRACTION_SLASH]: slash, PERMILLE_RING: ring}
    components = {ENCODED["‰"]: permille_parts}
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


def build_code_fractions(font):
    from feature_routing import position_value

    locations, model, default = designspace(font)
    cmap = font.getBestCmap()
    height = font["OS/2"].sCapHeight
    masters = [font.getGlyphSet(location=location) for location in locations]
    install_operator_masters(font, [fraction_master(glyphs, cmap, height) for glyphs in masters], model, default)
    encode_operators(font, ENCODED)

    ordinary = " ".join(cmap[ord(char)] for char in DIGITS)
    numerator = " ".join(name + ".numr" for name in ordinary.split())
    denominator = " ".join(name + ".dnom" for name in ordinary.split())
    slash = ENCODED[FRACTION_SLASH]

    def compact(ratio):
        advances = [(ratio - 1) * glyphs["space"].width for glyphs in masters]
        return position_value(locations, ((advance / 2, 0, advance) for advance in advances))

    add_features(font, f"""
        languagesystem DFLT dflt;
        languagesystem latn dflt;
        @FractionDigits = [{ordinary}];
        @Numerators = [{numerator}];
        @Denominators = [{denominator}];
        feature frac {{
            sub @FractionDigits slash' @FractionDigits by {slash};
            rsub @FractionDigits' [{slash} @Numerators] by @Numerators;
            sub [{slash} @Denominators] @FractionDigits' by @Denominators;
            pos [@Numerators @Denominators] {compact(NUMERAL_ADVANCE)};
            pos @Numerators {slash}' {compact(SLASH_ADVANCE)} @Denominators;
        }} frac;
        feature numr {{ sub @FractionDigits by @Numerators; }} numr;
        feature dnom {{ sub @FractionDigits by @Denominators; }} dnom;
    """, variable=True)
