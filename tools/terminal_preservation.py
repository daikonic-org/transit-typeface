"""Keep the curve controls of a cut terminal on the ink side of its edge."""

from argparse import ArgumentParser
from itertools import product
from math import copysign
from pathlib import Path
from string import ascii_letters

from code_outlines import component_users, refresh_bounds
from component_trial_proof import proof
from font_feature_tools import expanded_variations
from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from rmx_contour_proof import details
from rmx_width_trial import donors, name_trial
from sans_baseline_trial import build_variations
from system_italic import designspace


def cuts(glyph):
    start = 0
    for end in glyph.endPtsOfContours:
        size = end - start + 1

        def ix(i, start=start, size=size):
            return start + (i - start) % size

        for a in range(start, end + 1):
            b = ix(a + 1)
            if not (glyph.flags[a] & glyph.flags[b] & 1):
                continue
            sides = []
            for tip, step in ((a, -1), (b, 1)):
                i = ix(tip + step)
                handles = []
                while not glyph.flags[i] & 1:
                    handles.append(i)
                    i = ix(i + step)
                sides.append((tip, handles, i))
            if all(handles for _, handles, _ in sides):
                yield sides
        start = end + 1


def inward(points, sides):
    """A cut reverses the contour. Both curves leave it in the same direction."""
    (a, h, _), (b, k, _) = sides

    def vec(i, j):
        return complex(*points[j]) - complex(*points[i])

    u, v = vec(a, h[0]), vec(b, k[0])
    edge = vec(a, b)
    if (u * v.conjugate()).real <= 0 or not edge:
        return 0
    x, y = [(edge.conjugate() * w).imag for w in (u, v)]
    if x * y <= 0 or any(
        x * (edge.conjugate() * vec(t, n)).imag <= 0 for t, _, n in sides
    ):
        return 0
    return copysign(1, x)


def repair(points, sides, sign, *, margin=0):
    (a, _, _), (b, _, _) = sides
    edge = complex(*points[b]) - complex(*points[a])
    if not edge:
        return
    normal = sign * edge * 1j / abs(edge)
    for tip, handles, anchor in sides:
        start = complex(*points[tip])
        run = handles + [anchor]

        # Reserve a grid step for each point. If the whole return has
        # inverted, carry its first knot inward with its controls.
        def depth(i, start=start):
            return ((complex(*points[i]) - start) * normal.conjugate()).real

        if min(map(depth, run)) > margin:
            continue
        for pos, i in enumerate(run, 1 + margin):
            d = depth(i)
            if d >= pos:
                continue
            z = complex(*points[i]) + (pos - d) * normal
            points[i] = (otRound(z.real), otRound(z.imag))


def preserve(font, names, *, margin=0):
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=loc) for loc in locations]
    changed = set()
    for name in names:
        glyph = font["glyf"][name]
        edges = list(cuts(glyph))
        if not edges:
            continue
        rows = [gs[name]._getGlyphAndOffset()[0].coordinates.copy() for gs in masters]
        originals = [row.copy() for row in rows]
        for sides in edges:
            signs = {inward(row, sides) for row in originals} - {0}
            if len(signs) != 1:
                continue
            for row in rows:
                repair(row, sides, next(iter(signs)), margin=margin)
        offsets = [row - base for row, base in zip(rows, originals)]
        if not any(any(x or y for x, y in off) for off in offsets):
            continue
        changed.add(name)
        old = expanded_variations(font, name)
        for delta in build_variations(model, offsets):
            key = tuple(sorted(delta.axes.items()))
            values = old.setdefault(key, [(0, 0)] * len(delta.coordinates))
            old[key] = [
                (x + dx, y + dy)
                for (x, y), (dx, dy) in zip(values, delta.coordinates, strict=True)
            ]
        glyph.coordinates += offsets[default]
        font["gvar"].variations[name] = [
            TupleVariation(dict(key), row) for key, row in old.items()
        ]
        refresh_bounds(font, name)
    for n in component_users(font, changed):
        refresh_bounds(font, n)
    return sorted(changed)


def build(source, output, sans=False):
    if source.resolve() == output.resolve():
        raise ValueError("Use a separate trial directory")
    families = ("Sans",) if sans else ("System", "Code")
    for family, style in product(families, ("", "-Italic")):
        file = Path(family.lower()) / f"DaikonicTransit{family}{style}-VF.ttf"
        target = output / file
        target.parent.mkdir(parents=True, exist_ok=True)
        with TTFont(source / file) as font:
            names = donors(font, ascii_letters)
            print(file, preserve(font, names), flush=True)
            name_trial(
                font,
                "Transit Sans Terminals" if sans else f"Transit {family} RMX Terminals",
                variable=True,
            )
            font.save(target)
        with TTFont(source / file) as old, TTFont(target) as new:
            for tag in ("GSUB", "GPOS", "HVAR", "fvar"):
                assert old.getTableData(tag) == new.getTableData(tag)
            assert old.getGlyphOrder() == new.getGlyphOrder()
            assert not preserve(new, names), (
                "A second pass should leave every terminal unchanged"
            )
            assert all(
                old["hmtx"][n][0] == new["hmtx"][n][0] for n in old.getGlyphOrder()
            )
    rows = details((source, output), output / "proof", terminals=True, sans=sans)
    print(
        "Small contours, before/after",
        *[sum(bool(row[i]) for row in rows) for i in (-2, -1)],
        flush=True,
    )
    proof(
        source,
        output,
        output / "proof",
        rmx=not sans,
        alphabet=True,
        terminals=True,
        sans=sans,
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for name in ("source", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument(
        "--sans", action="store_true", help="Run on the Sans weight axis alone"
    )
    build(**vars(parser.parse_args()))
