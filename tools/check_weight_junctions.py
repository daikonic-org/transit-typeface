"""Check weight joins at masters and intermediate weights against a prior review."""

from argparse import ArgumentParser
from pathlib import Path

from fontTools.ttLib import TTFont

from system_italic import designspace


def check(before, after):
    with TTFont(before) as old, TTFont(after) as new:
        assert old.getGlyphOrder() == new.getGlyphOrder()
        for tag in ("GSUB", "GPOS", "HVAR", "fvar"):
            if tag in old or tag in new:
                assert old.getTableData(tag) == new.getTableData(tag), (after, tag)
        assert all(old["hmtx"][n][0] == new["hmtx"][n][0] for n in old.getGlyphOrder())
        masters = designspace(new)[0]
        weights = sorted({loc["wght"] for loc in masters})
        between = [loc | {"wght": (lo + hi) / 2} for lo, hi in zip(weights, weights[1:])
                   for loc in masters if loc["wght"] == lo]
        changed = []
        for name in old.getGlyphOrder():
            a, b = old["glyf"][name], new["glyf"][name]
            assert a.numberOfContours == b.numberOfContours, name
            if a.isComposite():
                assert a.components == b.components, name
            if a.numberOfContours <= 0:
                continue
            assert a.endPtsOfContours == b.endPtsOfContours, name
            assert [i & 1 for i in a.flags] == [i & 1 for i in b.flags], name
            if (a.coordinates != b.coordinates or
                    old["gvar"].variations.get(name) != new["gvar"].variations.get(name)):
                changed.append(name)
        for loc in masters + between:
            gs = new.getGlyphSet(location=loc)
            if loc["wght"] == 400:
                ref = old.getGlyphSet(location=loc)
                for n in changed:
                    p, q = [s[n]._getGlyphAndOffset()[0].coordinates for s in (ref, gs)]
                    # Normalized axis values are rounded to F2Dot14 in gvar.
                    assert max(abs(x-u) + abs(y-v) for (x, y), (u, v) in zip(p, q, strict=True)) < .01, (n, loc)
            if new["post"].italicAngle:
                continue
            if "Code" in after.name:
                for n in ("K", "k"):
                    p = gs[n]._getGlyphAndOffset()[0].coordinates
                    stem = [p[i][0] for i in (2, 3, 9, 10)]
                    assert max(stem) - min(stem) <= 1.01, (after, n, loc, stem)
                    assert p[3][1] > p[9][1], (after, n, loc)
            else:
                p = gs["AE"]._getGlyphAndOffset()[0].coordinates
                stem = [p[i][0] for i in (12, 13, 17, 18)]
                assert max(stem) - min(stem) <= 1.01, (after, loc, stem)
                if "System" in after.name:
                    p = gs["g"]._getGlyphAndOffset()[0].coordinates
                    assert p[3][1] > p[4][1] > p[5][1], (after, loc, p[3:6])
        print(after.name, len(masters), "masters,", len(between), "intermediate weights,", len(changed), "simple glyphs")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    for family in ("sans", "system", "code"):
        for style in ("", "-Italic"):
            path = Path(family) / f"DaikonicTransit{family.title()}{style}-VF.ttf"
            check(args.before / path, args.after / path)
