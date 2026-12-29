"""Verify fraction weight, alignment and shared parts at every family master."""

from argparse import ArgumentParser
from itertools import combinations
from math import hypot
from pathlib import Path

from fontTools.ttLib import TTFont
import uharfbuzz as hb

from check_code_rebuild import shape
from code_fractions import FITTED_SLASH, SINGLE_SCALE, VULGAR
from code_weight_width_trial import sanitize
from fraction_balance import STEM_RATIO
from fraction_geometry import stem
from fraction_spacing import code_gap, slash_projection
from italic_returns import raw_outline
from kern_clearance import overlaps
from system_italic import designspace


def check_spacing(engine, gs, location):
    """Force component shaping even when an equivalent Unicode glyph exists."""
    project, scale = slash_projection(raw_outline(gs, "fraction"))
    texts = [f"1{d}/{d}1" for d in "0123456789"]
    texts += ["123/345", "0123456789/9876543210", "11/17"]
    for text in texts:
        run = shape(engine, text, {"frac": True})
        assert len(run) == len(text), (location, text, run)
        edges, bounds = [], []
        cursor = 0
        for name, _, advance, _, offset, y in run:
            path = raw_outline(gs, name).transform(1, 0, 0, 1, cursor + offset, y)
            edges.append(project(path))
            bounds.append(path.bounds[::2])
            cursor += advance
        slash = text.index("/")
        code = run[slash][0] == FITTED_SLASH
        for i in range(len(run) - 1):
            if i in (slash - 1, slash):
                gap = (edges[i + 1][0] - edges[i][1]) / scale
            elif code:
                gap = bounds[i + 1][0] - bounds[i][1]
            else:
                continue
            if code:
                assert abs(gap - code_gap(gs)) <= 4, (location, text, gap, code_gap(gs))
            assert 0 < gap < gs["space"].width / 2, (location, text, gap)


def check(path, code):
    sanitize(path)
    engine = hb.Font(hb.Face(path.read_bytes()))
    with TTFont(path) as font:
        cmap = font.getBestCmap()
        locations, _, _ = designspace(font)
        for location in locations:
            engine.set_variations(location)
            gs = font.getGlyphSet(location=location)
            check_spacing(engine, gs, location)
            target = STEM_RATIO * stem(gs, cmap[ord("0")])
            for suffix in (".numr", ".dnom"):
                assert abs(stem(gs, cmap[ord("0")] + suffix) - target) <= 3, (path, location, suffix)
            slashes = {"fraction": 1}
            if code:
                slashes["fraction.compact"] = SINGLE_SCALE
            for name, scale in slashes.items():
                outline = raw_outline(gs, name)
                left, low, right, high = outline.bounds
                span = max(x for x, y in outline.points if y == low) - left
                height = high - low
                stroke = span * height / hypot(height, right - left - span)
                assert abs(stroke - scale * target) <= 3, (path, location, name, stroke, target)
                assert abs(left + right - gs[name].width) <= 2, (path, location, name)
            digits = "0123456789"
            for separator in ("/", "⁄"):
                run = shape(engine, digits + separator + digits, {"frac": True})
                assert [r[0] for r in run] == (
                    [cmap[ord(i)] + ".numr" for i in digits]
                    + [FITTED_SLASH if code else "fraction"]
                    + [cmap[ord(i)] + ".dnom" for i in digits]
                ), (path, location, run)
            for char, (num, den) in VULGAR.items():
                name = cmap[ord(char)]
                glyph, _ = gs[name]._getGlyphAndOffset()
                donors = [c.glyphName for c in glyph.components]
                expected = ([cmap[ord(i)] + ".numr" for i in num]
                            + ["fraction.compact" if code else "fraction"]
                            + [cmap[ord(i)] + ".dnom" for i in den])
                compact = [n if n == "fraction.compact" else n + ".compact" for n in expected]
                assert donors == (compact if code else expected), (path, char, donors)
                parts = [raw_outline(gs, n).transform(*matrix)
                         for n, matrix in (c.getComponentInfo() for c in glyph.components)]
                assert not any(overlaps(a, b) for a, b in combinations(parts, 2)), (path, location, char)
                for separator in ("/", "⁄"):
                    run = shape(engine, num + separator + den, {"frac": True})
                    if code:
                        expected[len(num)] = FITTED_SLASH
                        assert [r[0] for r in run] == expected, (path, location, char, run)
                    else:
                        assert run == shape(engine, char, {}), (path, location, char, run)
        print(path.name, len(locations), "masters,", len(VULGAR), "fractions")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    root = parser.parse_args().build
    for family in ("Sans", "System", "Code"):
        for style in ("", "-Italic"):
            check(root / family.lower() / f"DaikonicTransit{family}{style}-VF.ttf", family == "Code")
