"""Verify the shared upright cut, inherited lean and single-storey substitutions."""

from argparse import ArgumentParser
from math import radians, tan
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from check_code_rebuild import shape
from system_italic import designspace
from upright_g import ACCENTS, ALTERNATE, FEATURE, TERMINAL


def check(path):
    engine = hb.Font(hb.Face(path.read_bytes()))
    with TTFont(path) as font:
        italic = bool(font["post"].italicAngle)
        code = "TransitCode" in path.name
        name = "g" if italic else ALTERNATE
        expected = [name, *(c if italic else c + ".singleStorey" for c in ACCENTS)]
        for accent in expected[1:]:
            assert font["glyf"][accent].components[0].glyphName == name, accent
        assert "cvar" in font
        locations = designspace(font)[0]
        worst = 0
        for loc in locations:
            engine.set_variations(loc)
            base = shape(engine, "gğĝġģ", {})
            alt = shape(engine, "gğĝġģ", {FEATURE: True})
            assert [r[0] for r in base] == ["g", *ACCENTS], (path, loc, base)
            assert [r[0] for r in alt] == expected, (path, loc, alt)
            if code:
                assert [r[2] for r in base] == [r[2] for r in alt], loc
                for text in ("gig", "string", "gim", "img", "gWi"):
                    normal = shape(engine, text, {})
                    selected = shape(engine, text, {FEATURE: True})
                    assert [r[1:] for r in normal] == [r[1:] for r in selected], (loc, text)
            glyph = font.getGlyphSet(location=loc)[name]._getGlyphAndOffset()[0]
            (x, y), (u, v) = (glyph.coordinates[i] for i in TERMINAL)
            assert y > v and all(glyph.flags[i] & 1 for i in TERMINAL)
            slope = tan(radians(-font["post"].italicAngle))
            if code:
                slope *= loc["wdth"] / 100
            error = abs(x - u - slope * (y - v))
            assert error <= (1.2 if italic else .001), (path, loc, error)
            worst = max(error, worst)
        print(path.name, len(locations), "masters, maximum cut error", round(worst, 3))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("fonts", nargs="+", type=Path)
    for path in parser.parse_args().fonts:
        check(path)
