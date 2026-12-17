"""Compose the remaining fixed-advance Code syntax ligatures."""

from collections import defaultdict
from math import isclose

from fontTools.misc.roundTools import otRound
from fontTools.ttLib.tables.TupleVariation import TupleVariation
import pathops
import uharfbuzz as hb

from audit import shape_from_glyphs, spans
from check_code_rebuild import shape
from code_glyph_names import sequence_name
from code_math import fit_box, translated
from code_outlines import component_users, equal_bars, install_components, install_outline, polygon, refresh_bounds
from code_structural_fit import interpolation_parts
from font_feature_tools import add_features, expanded_variations
from italic_returns import raw_outline
from syntax_numeral_study import TOKENS, register_syntax_tokens


REBUILT_TOKENS = {token: f"code.syntax{index:02d}" for index, token in enumerate(TOKENS)
                  if token not in ("?.", "!.", "<'", "&'")}
SPREAD_SUFFIX = ".spread"
BRACKET_SPREAD_SUFFIX = SPREAD_SUFFIX + ".bracket"
HASH_BRIDGE = "operator.hashBridge"


def syntax_names(font):
    cmap = font.getBestCmap()
    return {token: sequence_name(cmap, original) for token, original in REBUILT_TOKENS.items()}


def hash_rails(outline, cell):
    """Find the two horizontal bars where the donor meets a bridge on either side."""
    left = spans(outline, cell / 6, 0)
    right = spans(outline, 5 * cell / 6, 0)
    bands = [(max(lo, bottom), min(hi, top))
             for lo, hi in left for bottom, top in right if max(lo, bottom) < min(hi, top)]
    assert len(bands) == 2, bands
    return bands


def straighten_hash_stems(font):
    """Carry each diagonal edge between its existing tips through the two rails."""
    name = "numbersign"
    points = font["glyf"][name].coordinates
    rows = defaultdict(list)
    for index, (_, y) in enumerate(points):
        rows[y].append(index)
    rows = [sorted(row, key=lambda index: points[index][0]) for _, row in sorted(rows.items())]
    if [len(row) for row in rows] != [4, 6, 6, 6, 6, 4]:
        raise ValueError("Expected four hash stem edges and two rails")

    # Only the four points inside each rail edge are stem intersections.
    bottom, *rails, top = rows
    projections = []
    for low, *middle, high in zip(bottom, *(row[1:-1] for row in rails), top, strict=True):
        x0, y0 = points[low]
        x1, y1 = points[high]
        slope = (x1 - x0) / (y1 - y0)
        for index in middle:
            fraction = (points[index][1] - y0) / (y1 - y0)
            projections.append((index, low, high, fraction, slope))

    def project(coordinates):
        coordinates = list(coordinates)
        # Apply the same linear map to the default points and to every delta.
        # The y term keeps each point on its rail as rail heights vary.
        for index, low, high, fraction, slope in projections:
            x0, y0 = coordinates[low]
            x1, y1 = coordinates[high]
            _, y = coordinates[index]
            x = x0 + fraction * (x1 - x0) + slope * (y - y0 - fraction * (y1 - y0))
            coordinates[index] = (otRound(x), y)
        return coordinates

    variations = expanded_variations(font, name)
    points[:] = project(points)
    font["gvar"].variations[name] = [
        TupleVariation(dict(support), project(deltas))
        for support, deltas in variations.items()
    ]
    refresh_bounds(font, name)


def align_hash_bridge(font):
    """Use the finished hash's rail edges at every variation support."""
    glyf = font["glyf"]
    donor = glyf["numbersign"].coordinates
    bridge = glyf[HASH_BRIDGE].coordinates
    donor_bands = hash_rails(raw_outline(font.getGlyphSet(), "numbersign"), font["hmtx"]["numbersign"][0])
    donor_edges = [y for band in donor_bands for y in band]
    bridge_edges = sorted({y for _, y in bridge})
    edge_map = dict(zip(bridge_edges, donor_edges, strict=True))
    points = [next(i for i, (_, y) in enumerate(donor) if y == edge_map[edge]) for _, edge in bridge]

    hash_deltas = expanded_variations(font, "numbersign")
    bridge_deltas = expanded_variations(font, HASH_BRIDGE)
    zero_donor = [(0, 0)] * (len(donor) + 4)
    zero_bridge = [(0, 0)] * (len(bridge) + 4)
    for position, ((x, _), point) in enumerate(zip(bridge, points, strict=True)):
        bridge[position] = (x, donor[point][1])
    variations = []
    for support in sorted(hash_deltas.keys() | bridge_deltas.keys()):
        previous = bridge_deltas.get(support, zero_bridge)
        source = hash_deltas.get(support, zero_donor)
        deltas = [(previous[i][0], source[point][1]) for i, point in enumerate(points)]
        deltas += previous[len(bridge):]
        if any(x or y for x, y in deltas):
            variations.append(TupleVariation(dict(support), deltas))
    font["gvar"].variations[HASH_BRIDGE] = variations
    refresh_bounds(font, HASH_BRIDGE)
    for name in component_users(font, {HASH_BRIDGE}):
        refresh_bounds(font, name)


def uses_bracket_spread(settings):
    """Keep the published 1.1.3 bracket layout reproducible."""
    return settings.get("delimiter_revision") and not settings.get("even_spread")


def spread_offsets(glyphs, cell, settings, *, bracket=False):
    left, _, right, _ = raw_outline(glyphs, "period").bounds
    if settings.get("even_spread"):
        center = (left + right) / 2
        return [otRound(cell * factor - center) for factor in (1 / 3, 1, 5 / 3)]
    pitch = right - left + settings["bracket_spread_dot_gap" if bracket else "spread_dot_gap"]
    end = (cell if bracket else 2 * cell) - settings["spread_sidebearing"] - right
    return [otRound(end - i * pitch) for i in (2, 1, 0)]


def build_syntax_glyphs(font, recipe, *, spread_glyph=True):
    cell = recipe["alphabet_review"]["cell"]
    axis = recipe["horizontal_punctuation_review"]["minus_center"]
    cmap = font.getBestCmap()
    glyphs = font.getGlyphSet()
    names = syntax_names(font)

    def outline(name):
        return raw_outline(glyphs, name)

    def center(name):
        left, bottom, right, top = outline(name).bounds
        return (left + right) / 2, (bottom + top) / 2

    period_x, period_y = center("period")

    def place_period(x, y):
        return translated("period", x - period_x, y - period_y)

    for token in ("..", ".=", "..="):
        parts = [place_period(cell / 2 + i * cell, axis) if char == "."
                 else translated("equal", i * cell) for i, char in enumerate(token)]
        install_components(font, names[token], parts, len(token) * cell)

    install_components(font, names["..."], [place_period(cell * factor, period_y)
                                             for factor in (.7, 1.5, 2.3)], 3 * cell)
    if spread_glyph:
        layout = recipe["layout_review"]
        offsets = spread_offsets(glyphs, cell, layout)
        install_components(font, names["..."] + SPREAD_SUFFIX,
                           [translated("period", x) for x in offsets], 2 * cell)
        if uses_bracket_spread(layout):
            offsets = spread_offsets(glyphs, cell, layout, bracket=True)
            install_components(font, names["..."] + BRACKET_SPREAD_SUFFIX,
                               [translated("period", x) for x in offsets], cell)
    for token in ("${", "$[", "$("):
        if token == "$(" and recipe["layout_review"].get("delimiter_revision"):
            continue
        delimiter = cmap[ord(token[1])]
        dy = otRound(center(delimiter)[1] - center("dollar")[1])
        parts = interpolation_parts(delimiter, cell, dy)
        install_components(font, names[token], [translated(name, x, y) for name, _, _, x, y in parts], 2 * cell)

    equal = outline("equal")
    dots = [place_period(cell * 7 / 12, (bottom + top) / 2)
            for _, bottom, _, top in equal_bars(equal)]
    install_components(font, names[":="], [*dots, translated("equal", cell * 11 / 12)], 2 * cell)

    bar_left, bar_bottom, bar_right, bar_top = outline("bar").bounds
    pivot = cell * 3 / 4
    height = 500
    sy = height / (bar_top - bar_bottom)
    stem = ("bar", (1, 0, 0, sy, otRound(pivot - (bar_left + bar_right) / 2),
                    otRound(axis - sy * (bar_bottom + bar_top) / 2)))
    install_components(font, names["|="], [stem, translated("equal", pivot - equal.bounds[0])], 2 * cell)

    rule = "operator.turnstileRule"
    minus = outline("minus")
    rule_width = 550
    install_outline(font, rule, fit_box(minus, rule_width, minus.bounds[3] - minus.bounds[1],
                                        pivot + rule_width / 2, axis), 0)
    install_components(font, names["|-"], [stem, translated(rule)], 2 * cell)

    half_width = cell / 6
    rails = pathops.Path()
    for bottom, top in hash_rails(outline("numbersign"), cell):
        rails.addPath(polygon(((-half_width, bottom), (-half_width, top),
                               (half_width, top), (half_width, bottom))))
    install_outline(font, HASH_BRIDGE, rails, 0)
    for token, name in names.items():
        if token.startswith("#"):
            count = len(token)
            hashes = [translated("numbersign", i * cell) for i in range(count)]
            bridges = [translated(HASH_BRIDGE, i * cell) for i in range(1, count)]
            install_components(font, name, hashes + bridges, count * cell)


def build_syntax_context(font, cell, *, plain_parentheses=False):
    names = syntax_names(font)
    if plain_parentheses:
        del names["$("]
    classes = font["GDEF"].table.GlyphClassDef.classDefs
    for name in names.values():
        classes[name] = 2
    register_syntax_tokens(font, names, cell)


def position_dollar_parenthesis(font, cell):
    glyphs = font.getGlyphSet()
    _, bottom, _, top = raw_outline(glyphs, "parenleft").bounds
    _, dollar_bottom, _, dollar_top = raw_outline(glyphs, "dollar").bounds
    dy = otRound((bottom + top - dollar_bottom - dollar_top) / 2)
    _, _, _, inset, _ = interpolation_parts("parenleft", cell, dy)[0]
    parens = " ".join(name for name in ("parenleft", "parenleft.hairline") if name in glyphs)
    add_features(font, f"""
        languagesystem DFLT dflt;
        languagesystem latn dflt;
        feature calt {{
            pos dollar' <{inset} {dy} 0 0> [{parens}]' <-{inset} 0 0 0>;
        }} calt;
    """)


def verify_syntax(font, path, recipe, weights):
    cell = recipe["alphabet_review"]["cell"]
    axis = recipe["horizontal_punctuation_review"]["minus_center"]
    names = syntax_names(font)
    cmap = font.getBestCmap()
    engine = hb.Font(hb.Face(path.read_bytes()))
    for weight in weights:
        engine.set_variations({"wght": weight})
        glyphs = font.getGlyphSet(location={"wght": weight})
        for token, name in names.items():
            rows = shape(engine, token, {})
            literal = shape(engine, token, {"calt": False})
            assert len(rows) == 1 and rows[0][0].removesuffix(".hairline") == name, (weight, token, rows)
            assert rows[0][1:3] == [0, len(token) * cell], (weight, token, rows)
            assert [row[0] for row in literal] == [cmap[ord(ch)] for ch in token]
            following = shape(engine, token + "x", {})
            assert following[1][:3] == ["x", len(token), cell]
            outline = raw_outline(glyphs, name)
            if token.startswith("#"):
                base = hash_rails(raw_outline(glyphs, "numbersign"), cell)
                for index in range(1, len(token)):
                    rail = spans(shape_from_glyphs(glyphs, name), index * cell, 0)
                    assert rail == base, (weight, token, index, rail)
            elif token.startswith("$"):
                dollar, *enclosure = outline.contours
                dollar_center = (dollar.bounds[1] + dollar.bounds[3]) / 2
                assert isclose(dollar_center, axis, abs_tol=.5), (weight, token, dollar_center)
                assert isclose((min(p.bounds[1] for p in enclosure) + max(p.bounds[3] for p in enclosure)) / 2,
                               axis, abs_tol=.5)

        for text, expected in (("...=", [names["..."], "equal"]),
                               ("..=", [names["..="]]), ("....", [names["..."], "period"]),
                               ("x?...y", ["x", "question_period.liga", names[".."], "y"])):
            assert [row[0] for row in shape(engine, text, {})] == expected, (weight, text)

    table = font["GDEF"].table.LigCaretList
    values = {name: [point.Coordinate for point in record.CaretValue]
              for name, record in zip(table.Coverage.glyphs, table.LigGlyph, strict=True)}
    for token, name in names.items():
        assert values[name] == list(range(cell, len(token) * cell, cell)), token
    return {"tokens": list(names), "weights": weights, "advance": "one cell per input character"}
