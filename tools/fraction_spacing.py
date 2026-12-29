"""Measure fraction fit along the slash normal, independently on each side."""

from math import hypot
from statistics import median

from fontTools.misc.roundTools import otRound

from code_fractions import FITTED_SLASH, VULGAR
from font_feature_tools import add_features
from italic_returns import raw_outline
from system_italic import designspace


def slash_projection(path):
    _, low, right, high = path.bounds
    slope = (right - max(x for x, y in path.points if y == low)) / (high - low)

    def project(outline):
        return outline.transform(1, 0, -slope, 1, 0, 0).bounds[::2]

    return project, hypot(1, slope)


def fit_compact(gs, path, fractions):
    """Move each one-cell row as a unit, preserving the gap within ⅒."""
    project, scale = slash_projection(path)
    left, right = project(path)
    goal = gs["space"].width * .05 * scale
    for name, parts in fractions.items():
        adjusted = []
        index = next(i for i, (part, _) in enumerate(parts) if part == "fraction.compact")
        for row, sign in ((parts[:index], 1), (parts[index + 1:], -1)):
            edges = [project(raw_outline(gs, n).transform(*matrix)) for n, matrix in row]
            gap = left - max(b for a, b in edges) if sign > 0 else min(a for a, b in edges) - right
            shift = sign * max(0, otRound(gap - goal))
            for n, (*basis, x, y) in row:
                adjusted.append((n, (*basis, x + shift, y)))
            if sign > 0:
                adjusted.append(parts[index])
        fractions[name] = tuple(adjusted)


def clearance(gs, slash, rows, code):
    path = raw_outline(gs, slash)
    project, scale = slash_projection(path)
    # In projected coordinates the slash is vertical. Keep one miniature
    # sidebearing of air, including at the tightest master.
    left, right = project(path)
    bearing = (gs["zero.numr"].width - (raw_outline(gs, "zero.numr").bounds[2]
                                       - raw_outline(gs, "zero.numr").bounds[0])) / 2
    if code:
        bearing *= .35
    goal = bearing * scale
    cuts = {}
    for side, row in enumerate(rows):
        for name in row:
            start, end = project(raw_outline(gs, name))
            if code:
                # frac centers the slash between digits trimmed by half its advance.
                distance = gs["space"].width / 2 + gs[FITTED_SLASH].width / 4
            else:
                distance = gs[slash if side else name].width
            gap = distance + (start - right if side else left - end)
            cuts[name] = gap - goal
    return cuts


def proportional(font, rows, cuts):
    # Pair adjustments apply to arbitrary digit sequences. Common fractions
    # are already substituted by GSUB, so carry the same cuts into their parts.
    rules = [f"pos {n} fraction {-cuts[n]};" for n in rows[0]]
    rules += [f"pos fraction {d} {-cuts[d]};" for d in rows[1]]
    carets = font["GDEF"].table.LigCaretList
    stops = dict(zip(carets.Coverage.glyphs, carets.LigGlyph, strict=True))
    cmap = font.getBestCmap()
    for char, (num, _) in VULGAR.items():
        name = cmap[ord(char)]
        glyph = font["glyf"][name]
        parts = glyph.components
        index = len(num)
        first = cuts[parts[index - 1].glyphName]
        total = first + cuts[parts[index + 1].glyphName]
        for i, part in enumerate(parts[index:], index):
            shift = first if i == index else total
            part.x -= shift
            stops[name].CaretValue[i - 1].Coordinate -= shift
        glyph.recalcBounds(font["glyf"])
        font["hmtx"][name] = font["hmtx"][name][0] - total, glyph.xMin
    return rules


def fixed_cell(rows, cuts):
    # Keep the cell count and move the rest of each row along with its edge.
    rules = []
    for row, sign in zip(rows, (1, -1), strict=True):
        group = "[" + " ".join(row) + "]"
        for name in row:
            target = f"{name}' <{sign * cuts[name]} 0 0 0>"
            context = f"{target} {FITTED_SLASH}" if sign > 0 else f"{FITTED_SLASH} {target}"
            rules.append(f"pos {context};")
        offset = otRound(median(cuts[n] for n in row))
        target = f"{group}' <{sign * offset} 0 0 0>"
        context = f"{target} {group}" if sign > 0 else f"{group} {target}"
        rules.append(f"pos {context};")
    return rules


def fit_fractions(font, family):
    cmap = font.getBestCmap()
    rows = [[cmap[ord(c)] + suffix for c in "0123456789"] for suffix in (".numr", ".dnom")]
    code = family == "Code"
    measures = [clearance(font.getGlyphSet(location=loc), "fraction", rows, code)
                for loc in designspace(font)[0]]
    cuts = {n: otRound(min(m[n] for m in measures)) for n in measures[0]}
    rules = fixed_cell(rows, cuts) if code else proportional(font, rows, cuts)
    add_features(font, "\n".join(["languagesystem DFLT dflt;", "languagesystem latn dflt;",
                                  "feature frac {", *rules, "} frac;"]))
