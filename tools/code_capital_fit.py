"""Apply reviewed capital measurements in the upright coordinate system."""

from copy import deepcopy

from code_foundation import ink_columns
from fontTools.misc.roundTools import otRound
from sans_baseline_trial import build_variations, install
from system_italic import designspace


def coords(gs, n):
    return gs[n]._getGlyphAndOffset()[0].coordinates


def diff(gs, name, scale, reductions):
    """Return x deltas, keeping the stem bands intact through width changes."""
    base = name.split(".")[0]
    g = gs[name if name in gs else base]._getGlyphAndOffset()[0]
    x = [a for a, b in g.coordinates]
    if base in reductions:
        stem = coords(gs, "H")[2][0] - coords(gs, "H")[0][0]
        xs = ink_columns(g, 0.8, 1, stem)

        def span(a):
            return max(a) - min(a)

        factor = scale * reductions[base] / (span(x) - span(xs))
        result = [a + (b - a) * factor for a, b in zip(x, xs)]
        dx = (min(x) + max(x) - min(result) - max(result)) / 2
        return [otRound(b + dx - a) for a, b in zip(x, result)]
    if base in "kK":
        # Align the arm terminal with the leg without moving the joint.
        i = 6 if name == "K.ss01" else 5
        return [
            otRound(x[i + 2] - x[i]) if j in (i - 1, i) else 0 for j in range(len(x))
        ]
    if base == "R":
        # Carry both edges of the bowl out together and ease into the leg.
        shifts = [
            42 if 2 <= i <= 8 or 16 <= i <= 22 else 26 if i in (9, 12) else 0
            for i in range(len(x))
        ]
    elif base == "J":
        shifts = [0] + [-27] * 6 + [0] + [27] * 9
    else:
        shifts = [23 if a > 300 * scale else -23 for a in x]
        if name.startswith("E.axis"):
            shifts = [-a for a in shifts]
    return [otRound(a * scale) for a in shifts]


def fit_capitals(f, upright, reductions):
    locs, model, default = designspace(f)
    sources = [upright.getGlyphSet(location=l) for l in locs]
    edited = set(reductions) | set("REFJkK")
    changed = [n for n in f.getGlyphOrder() if n.partition(".")[0] in edited]
    for n in changed:
        offsets = [
            [(x, 0) for x in diff(gs, n, l["wdth"] / 100, reductions)]
            for gs, l in zip(sources, locs)
        ]
        g = deepcopy(f["glyf"][n])
        for i, (dx, _) in enumerate(offsets[default]):
            x, y = g.coordinates[i]
            g.coordinates[i] = (x + dx, y)
        install(f, n, g, f["gvar"].variations[n] + build_variations(model, offsets))
    for n in f.getGlyphOrder():
        g = f["glyf"][n]
        if g.isComposite():
            g.recalcBounds(f["glyf"])
            if hasattr(g, "xMin"):
                f["hmtx"][n] = f["hmtx"][n][0], g.xMin
