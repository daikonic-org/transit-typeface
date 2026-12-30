"""Measure fraction fit along the slash normal, independently on each side."""

from math import hypot
from collections import defaultdict

from fontTools.misc.roundTools import otRound

from code_fractions import FITTED_SLASH, MAX_OPTICAL_ROW_DIGITS, VULGAR
from font_feature_tools import add_features, variation_value
from fraction_geometry import TYPED_SCALE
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


def clearance(gs, slash, rows):
    path = raw_outline(gs, slash)
    project, scale = slash_projection(path)
    # In projected coordinates the slash is vertical. Keep one miniature
    # sidebearing of air, including at the tightest master.
    left, right = project(path)
    bearing = (gs["zero.numr"].width - (raw_outline(gs, "zero.numr").bounds[2]
                                       - raw_outline(gs, "zero.numr").bounds[0])) / 2
    # Keep enough room for the full range of lighter masters. The
    # proportional pair cuts are shared by all axis locations.
    goal = bearing * scale
    cuts = {}
    for side, row in enumerate(rows):
        for name in row:
            start, end = project(raw_outline(gs, name))
            distance = gs[slash if side else name].width
            gap = distance + (start - right if side else left - end)
            cuts[name] = gap - goal, gap - (gs["space"].width / 2 - 2) * scale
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



def code_gap(gs):
    # Treatment D uses the pitch of two enlarged zeros as its reference.
    left, _, right, _ = raw_outline(gs, "zero.numr.compact").bounds
    return .8 * gs["space"].width - 65 - TYPED_SCALE * (right - left)


def code_positions(gs, rows):
    """Split a row into local contributions, walking out from the slash."""
    path = raw_outline(gs, "fraction")
    project, normal = slash_projection(path)
    gap = code_gap(gs)
    cell = gs["space"].width
    for row, sign in zip(rows, (1, -1), strict=True):
        inner = int(sign > 0)
        slash_edge = project(path)[1 - inner]
        for n in row:
            digit = raw_outline(gs, n)
            lo, hi = digit.bounds[::2]
            near = slash_edge - project(digit)[inner] + sign * (cell / 2 - gap * normal)
            yield ("near", n), near + sign * gs[FITTED_SLASH].width / 4
            yield ("self", n), sign * cell - (lo, hi)[inner]
            yield ("edge", n), near + (lo, hi)[1 - inner] - sign * gap
            yield ("inside", n), sign * (cell - gap - (hi - lo))


def fixed_cell(font, rows):
    # Retain both shoulder cuts and the slash centering. Replace only the
    # two equal-pitch lookups, which treated narrow digits as full-width.
    from feature_routing import features
    frac = features(font, "GPOS")["frac"]
    indices = frac.LookupListIndex
    lookups = font["GPOS"].table.LookupList.Lookup
    assert len(indices) == 5
    for index, row in zip(indices[3:], rows, strict=True):
        sub = lookups[index].SubTable[0]
        table = getattr(sub, "ExtSubTable", sub)
        coverage = table.InputCoverage[0] if table.Format == 3 else table.Coverage
        assert set(coverage.glyphs) == set(row)
    del indices[3:]
    frac.LookupCount = len(indices)
    import fontTools.subset  # Register pruning of unreachable positioning lookups.
    font["GPOS"].prune_lookups()
    locations = designspace(font)[0]
    values = defaultdict(list)
    for loc in locations:
        for key, value in code_positions(font.getGlyphSet(location=loc), rows):
            values[key].append(value)
    rules = []
    targets = " ".join(rows[0] + rows[1])
    for (kind, name), xs in values.items():
        label = kind + name.replace(".", "")
        rules.append(f"lookup {label} {{ pos [{targets}] "
                     f"<{variation_value(locations, xs)} 0 0 0>; }} {label};")

    rules.append("feature frac {")
    # Each earlier digit contributes its width exactly once. Only placements
    # change, so the existing advance and caret for each digit survive.
    for side, row in enumerate(rows):
        group = f"@Digits{side}"
        rules.append(f"{group} = [{' '.join(row)}];")
        for depth in range(MAX_OPTICAL_ROW_DIGITS):
            label = f"FitRow{side}At{depth}"
            rules.append(f"lookup {label} {{")
            for n in row:
                for kind, end in (("edge", FITTED_SLASH), ("inside", group)):
                    lookup = (kind if depth else ("near" if kind == "edge" else "self"))
                    target = (group if depth else n) + "' lookup " + lookup + n.replace(".", "")
                    parts = [target] + ([group] * (depth - 1) + [n] if depth else []) + [end]
                    rules.append("pos " + " ".join(parts[::-1] if side else parts) + ";")
            rules.append(f"}} {label};")
    rules.append("} frac;")
    return rules


def fit_fractions(font, family):
    cmap = font.getBestCmap()
    rows = [[cmap[ord(c)] + suffix for c in "0123456789"] for suffix in (".numr", ".dnom")]
    code = family == "Code"
    if code:
        rules = fixed_cell(font, rows)
    else:
        measures = [clearance(font.getGlyphSet(location=loc), "fraction", rows)
                    for loc in designspace(font)[0]]
        cuts = {n: otRound(max(min(m[n][0] for m in measures), max(m[n][1] for m in measures)))
                for n in measures[0]}
        rules = ["feature frac {", *proportional(font, rows, cuts), "} frac;"]
    add_features(font, "\n".join(["languagesystem DFLT dflt;", "languagesystem latn dflt;",
                                  *rules]), variable=code)
