"""Build the Code review's binary ligatures from its existing operator outlines."""

from copy import deepcopy

from fontTools.misc.roundTools import otRound
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from fontTools.ttLib.tables.TupleVariation import TupleVariation

from code_boundary_spacing import identifier_glyphs
from code_outlines import equal_bars
from code_syntax_build import syntax_names
from font_feature_tools import add_features, append_glyph, expanded_variations, variation_value
from italic_returns import raw_outline
from kern_clearance import ink_extents
from sans_baseline_trial import build_variations, clear_hints, components, install
from system_italic import designspace


GAP_RATIOS = {"??": (.23,), "??=": (.23, .18), "?=": (.18,), "<<": (.09,), ">>": (.09,), "||": (.43,)}
LEADING_AMPERSAND = "ampersand.andLead"


def shorten_ampersand_exit(font, locations, model, default):
    """Shorten the diagonal exit along its sides and keep the bevel level."""
    donor = "ampersand"
    glyph = deepcopy(font["glyf"][donor])
    end = glyph.endPtsOfContours[0]
    center = (glyph.xMin + glyph.xMax) / 2
    bevel, = [
        i for i, (x, y) in enumerate(glyph.coordinates[:end + 1])
        if x > center and glyph.coordinates[(i + 1) % (end + 1)][0] > center
        and abs(y) < 20 and y == glyph.coordinates[(i + 1) % (end + 1)][1]
        and glyph.flags[i] & glyph.flags[(i + 1) % (end + 1)] & 1
    ]
    edges = ((bevel, (bevel - 1) % (end + 1)), ((bevel + 1) % (end + 1), (bevel + 2) % (end + 1)))
    outlines = []
    for location in locations:
        glyphs = font.getGlyphSet(location=location)
        master, origin = glyphs[donor]._getGlyphAndOffset()
        coords = GlyphCoordinates(master.coordinates)
        coords.translate((origin, 0))
        rise = .06 * glyphs["space"].width
        for tip, shoulder in edges:
            x, y = coords[tip]
            inside_x, inside_y = coords[shoulder]
            coords[tip] = otRound(x + (inside_x - x) * rise / (inside_y - y)), otRound(y + rise)
        outlines.append(coords)
    glyph.coordinates = outlines[default]
    append_glyph(font, LEADING_AMPERSAND, glyph, build_variations(model, outlines),
                 font["hmtx"][donor][0], metric_source=donor)


def trim_leading_ampersand(font):
    """Continue the lower diagonal through the fork in the first ampersand."""
    if LEADING_AMPERSAND not in font["glyf"]:
        return False

    donor = font["glyf"]["ampersand"]
    outer_end = donor.endPtsOfContours[0]
    center = (donor.xMin + donor.xMax) / 2
    cap, = [
        i for i in range(2, outer_end - 2)
        if all(flag & 1 for flag in donor.flags[i - 2:i + 4])
        and donor.coordinates[i][0] > center
        and donor.coordinates[i + 1][0] > donor.coordinates[i][0]
        and donor.coordinates[i - 1][1] < donor.coordinates[i][1]
        == donor.coordinates[i + 1][1] > donor.coordinates[i + 2][1]
    ]
    start, stop = cap - 1, cap + 3
    removed = stop - start
    trimmed_ends = [end - removed for end in donor.endPtsOfContours]

    glyph = deepcopy(font["glyf"][LEADING_AMPERSAND])
    if glyph.endPtsOfContours == trimmed_ends:
        return False
    if glyph.endPtsOfContours != donor.endPtsOfContours:
        raise ValueError("The leading ampersand must use the donor's contour structure.")

    # Expand interpolated deltas before reindexing, and keep the metric points.
    variations = [
        TupleVariation(dict(support), values[:start] + values[stop:])
        for support, values in expanded_variations(font, LEADING_AMPERSAND).items()
    ]
    glyph.coordinates = GlyphCoordinates(glyph.coordinates[:start] + glyph.coordinates[stop:])
    del glyph.flags[start:stop]
    glyph.endPtsOfContours = trimmed_ends
    clear_hints(glyph)
    install(font, LEADING_AMPERSAND, glyph, variations)
    return True


def fit_question_assignment(font, locations, model, default):
    """Cut both equals bars into the open side of the preceding question mark."""
    names = binary_ligature_names(font)
    targets = [names[token] for token in ("?=", "??=") if names[token] in font["glyf"]]
    if not targets:
        return set()

    component = "operator.questionEqual"
    outlines = []
    for location in locations:
        glyphs = font.getGlyphSet(location=location)
        pair, _ = glyphs[names["?="]]._getGlyphAndOffset()
        question, equal = pair.components[-2:]
        origin = equal.x - question.x
        clearance = glyphs["space"].width * .065
        question_edges = ink_extents(raw_outline(glyphs, "question"))
        pen = TTGlyphPen(None)
        for left, bottom, right, top in equal_bars(raw_outline(glyphs, "equal")):
            # Fit a straight bevel to the facing outline, then offset the entire
            # bevel to clear every slice of the question inside this bar.
            edges = [(2 * row + .5, edge - origin) for row, (_, edge) in sorted(question_edges.items())
                     if bottom <= 2 * row + .5 <= top]
            if len(edges) < 2:
                raise ValueError("Missing facing contour for question assignment.")
            low, high = edges[0], edges[-1]
            slope = (high[1] - low[1]) / (high[0] - low[0])
            intercept = max(edge - (y - bottom) * slope for y, edge in edges) + clearance
            lower = min(left, intercept)
            upper = min(left, intercept + (top - bottom) * slope)
            pen.moveTo((otRound(lower), otRound(bottom)))
            pen.lineTo((otRound(upper), otRound(top)))
            pen.lineTo((otRound(right), otRound(top)))
            pen.lineTo((otRound(right), otRound(bottom)))
            pen.closePath()
        outlines.append(pen.glyph())

    append_glyph(font, component, outlines[default],
                 build_variations(model, [glyph.coordinates for glyph in outlines]),
                 font["hmtx"]["equal"][0], metric_source="equal")
    for name in targets:
        font["glyf"][name].components[-1].glyphName = component
    return set(targets)


def placements(glyphs, token, parts, gaps=None):
    cell = glyphs["space"].width
    paths = [raw_outline(glyphs, part) for part in parts]
    bounds = [path.bounds for path in paths]
    if gaps is not None:
        origins = [0]
        for left_name, right_name, left, right, gap in zip(parts[:-1], parts[1:], paths[:-1], paths[1:],
                                                          gaps, strict=True):
            pitch = left.bounds[2] - right.bounds[0]
            # Repeated chevrons use the same box-to-box fit as the double shift.
            if left_name != right_name or left_name not in {"less", "greater"}:
                first, second = map(ink_extents, (left, right))
                pitch = max((first[row][1] - second[row][0] for row in first.keys() & second.keys()),
                            default=pitch)
            origins.append(origins[-1] + pitch + gap * cell)
    elif token == "&&":
        first, second = map(ink_extents, paths)
        pitch = max(first[row][1] - second[row][0] for row in first.keys() & second.keys())
        origins = [0, pitch + .13 * cell]
    else:
        origins = [0]
        for left, right, gap in zip(bounds[:-1], bounds[1:], GAP_RATIOS[token], strict=True):
            origins.append(origins[-1] + left[2] - right[0] + gap * cell)
    left = min(origin + box[0] for origin, box in zip(origins, bounds, strict=True))
    right = max(origin + box[2] for origin, box in zip(origins, bounds, strict=True))
    center = (len(token) * cell - left - right) / 2
    return [(otRound(origin + center), 0) for origin in origins]


def substitution_rules(font, names, logical_or):
    operands = " ".join(sorted(identifier_glyphs(font, contextual=True)))
    cmap = font.getBestCmap()
    inputs = {token: tuple(cmap[ord(char)] for char in token) for token in names}
    bar = cmap[ord("|")]
    inputs["||"] = tuple(f"[{bar} {positioned}]" for positioned in logical_or)
    names_by_token = {token: f"BinaryOperator{i}" for i, token in enumerate(names)}
    lookups = [f"lookup {names_by_token[token]} {{ sub {' '.join(inputs[token])} by {name}; }} {names_by_token[token]};"
               for token, name in names.items()]

    def context(token):
        first, *rest = inputs[token]
        return f"{first}' lookup {names_by_token[token]} {' '.join(rest)}"

    shifts = []
    for token in ("<<", ">>"):
        char = inputs[token][0]
        shifts.extend((
            f"ignore sub {char} {char}' {char}, {char}' {char} {char};",
            f"sub {context(token)} @BinaryOperand;",
            # End-of-type closers stay literal even with contextual features disabled.
            f"ignore sub @BinaryOperand {char}' {char};",
            f"sub {context(token)};",
        ))
    return "\n".join((
        f"@BinaryOperand = [{operands}];",
        *lookups,
        "feature liga {",
        "ignore sub question question' question, question' question question, question question' equal;",
        *(f"sub {context(token)};" for token in ("??=", "??", "?=")),
        "ignore sub ampersand ampersand' ampersand, ampersand' ampersand ampersand;",
        f"sub {context('&&')};",
        f"sub space {context('||')} space;",
        *shifts,
        "} liga;",
    ))


def binary_ligature_names(font):
    cmap = font.getBestCmap()
    return {token: "_".join(cmap[ord(char)] for char in token) + ".liga" for token in (*GAP_RATIOS, "&&")}


def install_binary_drawings(font, names, gaps=None, *, components_by_token=None):
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=location) for location in locations]
    cells = [glyphs["space"].width for glyphs in masters]
    cmap = font.getBestCmap()
    metrics = syntax_names(font)
    carets = []
    for token, name in names.items():
        parts = (components_by_token or {}).get(token)
        if parts is None:
            parts = tuple(cmap[ord(char)] for char in token)
        if token.startswith("&&"):
            parts = (LEADING_AMPERSAND, *parts[1:])
        points = [placements(master, token, parts, gaps[token] if gaps else None) for master in masters]
        glyph = components(zip(parts, points[default], strict=True))
        append_glyph(font, name, glyph, build_variations(model, points),
                     len(token) * cells[default], metric_source=metrics["#" * len(token)])
        font["GDEF"].table.GlyphClassDef.classDefs[name] = 2
        stops = " ".join(variation_value(locations, (i * cell for cell in cells))
                         for i in range(1, len(token)))
        carets.append(f"LigatureCaretByPos {name} {stops};")

    add_features(font, f"""
        languagesystem DFLT dflt; languagesystem latn dflt;
        table GDEF {{ {' '.join(carets)} }} GDEF;
    """, variable=True)


def build_binary_ligatures(font, logical_or):
    locations, model, default = designspace(font)
    shorten_ampersand_exit(font, locations, model, default)
    names = binary_ligature_names(font)
    install_binary_drawings(font, names)
    add_features(font, "languagesystem DFLT dflt; languagesystem latn dflt;\n"
                 + substitution_rules(font, names, logical_or))
    return names
