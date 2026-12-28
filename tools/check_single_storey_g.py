"""Verify the shared upright cut, inherited lean and single-storey substitutions."""

from argparse import ArgumentParser
from math import atan2, degrees, radians, tan
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from check_code_rebuild import shape
from system_italic import designspace
from upright_g import ACCENTS, ALTERNATE, FEATURE as OLD_G, SINGLE_STOREY, TERMINAL, return_exit


A_SAMPLE = "aáăâäàāąåã"


def reach(glyph, slope=0):
    xs = [x - slope * y for x, y in glyph.coordinates]
    left = min(xs[return_exit(glyph):glyph.endPtsOfContours[0] + 1])
    return (xs[0] - xs[TERMINAL[0]]) / (xs[0] - left)


def check_sweep(glyph):
    """The cut has parallel shoulders and both joins at the floor are horizontal."""
    top, bottom = TERMINAL
    pts = glyph.coordinates
    assert [flag & 1 for flag in glyph.flags[bottom:bottom + 7]] == [1, 0, 1, 0, 0, 0, 1]
    floor = [y for _, y in pts[bottom + 1:bottom + 4]]
    assert max(floor) - min(floor) < .001

    def tangent(endpoint, control):
        x, y = pts[endpoint]
        u, v = pts[control]
        return degrees(atan2(v - y, u - x))

    return abs(tangent(top, top - 1) - tangent(bottom, bottom + 1))


def check(path, sans=None):
    engine = hb.Font(hb.Face(path.read_bytes()))
    with TTFont(path) as font:
        italic = bool(font["post"].italicAngle)
        code = "TransitCode" in path.name
        tags = {entry.FeatureTag for entry in font["GSUB"].table.FeatureList.FeatureRecord}
        assert OLD_G not in tags and (SINGLE_STOREY in tags) == (not italic)
        names = [font.getBestCmap()[ord(c)] for c in A_SAMPLE]
        name = "g" if italic else ALTERNATE
        expected = [name, *(c if italic else c + ".singleStorey" for c in ACCENTS)]
        for accent in expected[1:]:
            assert font["glyf"][accent].components[0].glyphName == name, accent
        assert "cvar" in font
        locations = designspace(font)[0]
        worst = worst_angle = 0
        for loc in locations:
            engine.set_variations(loc)
            base = shape(engine, "gğĝġģ", {})
            alt = shape(engine, "gğĝġģ", {SINGLE_STOREY: True})
            assert [r[0] for r in base] == ["g", *ACCENTS], (path, loc, base)
            assert [r[0] for r in alt] == expected, (path, loc, alt)
            a_base = shape(engine, A_SAMPLE, {})
            a_alt = shape(engine, A_SAMPLE, {SINGLE_STOREY: True})
            assert [r[0] for r in a_base] == names, (path, loc, a_base)
            assert [r[0] for r in a_alt] == [n if italic else n + ".ss01" for n in names], (path, loc, a_alt)
            if code:
                assert [r[2] for r in a_base] == [r[2] for r in a_alt], loc
                assert [r[2] for r in base] == [r[2] for r in alt], loc
                for text in ("gig", "string", "gim", "img", "gWi", "gauge", "jagged", "snake", "aWi"):
                    normal = shape(engine, text, {})
                    selected = shape(engine, text, {SINGLE_STOREY: True})
                    assert [r[1:] for r in normal] == [r[1:] for r in selected], (loc, text)
            glyph = font.getGlyphSet(location=loc)[name]._getGlyphAndOffset()[0]
            angle = check_sweep(glyph)
            assert angle < 1, (path, loc, angle)
            worst_angle = max(worst_angle, angle)
            (x, y), (u, v) = (glyph.coordinates[i] for i in TERMINAL)
            assert y > v and all(glyph.flags[i] & 1 for i in TERMINAL)
            slope = tan(radians(-font["post"].italicAngle))
            if "wdth" in loc:
                slope *= loc["wdth"] / 100
            if sans is not None:
                donor = sans.getGlyphSet(location={"wght": loc["wght"]})[ALTERNATE]._getGlyphAndOffset()[0]
                assert abs(reach(glyph, slope) - reach(donor)) < .005, (path, loc, reach(glyph, slope), reach(donor))
            error = abs(x - u - slope * (y - v))
            assert error <= (1.2 if italic else .001), (path, loc, error)
            worst = max(error, worst)
        print(path.name, len(locations), "masters, maximum cut error", round(worst, 3),
              "maximum tangent difference in degrees", round(worst_angle, 3))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("fonts", nargs="+", type=Path)
    for path in parser.parse_args().fonts:
        check(path)
