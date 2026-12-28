"""Check Code texture substitutions, exposed edges and the fixed grid."""

from argparse import ArgumentParser
from itertools import product
from math import radians, tan
from pathlib import Path

import uharfbuzz as hb
from check_code_rebuild import shape
from code_texture_fit import CLEARANCE, RECEIVERS, STEMS
from code_trim_spacing import gap_function
from fontTools.ttLib import TTFont
from system_italic import designspace


def check_terminals(glyphs, slope):
    def xs(name):
        return [x - slope * y for x, y in glyphs[name]._getGlyphAndOffset()[0].coordinates]

    for suffix in ("", ".trim", ".trim.light"):
        if suffix == ".trim.light" and "i.trim.light" not in glyphs:
            continue
        i = xs("dotlessi" + suffix)
        j = xs("uni0237" + suffix)
        # In italic, compare the opposing terminal projections from the stem.
        error = (i[35] - i[9]) - (i[38] - i[44]) if slope else i[10] - i[0]
        assert abs(error) <= 2 and abs(j[8] - j[32]) <= 2, (suffix, error, j[8] - j[32])


def check(path):
    font = TTFont(path)
    engine = hb.Font(hb.Face(path.read_bytes()))
    locations = designspace(font)[0]
    trial = "i.trim.light" in font["glyf"]
    cases = set()
    for receiver, stem in product(RECEIVERS, STEMS):
        for edge in ("", " ", "."):
            cases.update((stem + receiver + edge, edge + receiver + stem))
        for other in RECEIVERS:
            cases.add(receiver + stem + other)
    cases.update(("slim", "MAX_WIDTH", "WIDTH", "IWI", "slim ", "slim."))
    for text in sorted(cases):
        for calt, flip in product((False, True), repeat=2):
            rows = shape(engine, text, {"calt": calt, "ss04": flip})
            assert len(rows) == len(text), (text, rows)
            for i, c in enumerate(text):
                if c in RECEIVERS and any(
                    text[j] in STEMS for j in (i - 1, i + 1) if 0 <= j < len(text)
                ):
                    form = "middle" if trial and c == "m" else "wide"
                    expected = c + ".texture." + form if calt != flip else c
                    assert rows[i][0] == expected, (text, rows, calt, flip)
    tags = {entry.FeatureTag for entry in font["GSUB"].table.FeatureList.FeatureRecord}
    assert "ss03" in tags and "ss10" not in tags
    for text in ("W", "Ŵ", "IWI", "iWi", "jW", "Wi", "iWa"):
        for flip in (False, True):
            base = shape(engine, text, {"ss04": flip})
            alt = shape(engine, text, {"ss04": flip, "ss03": True})
            for a, b in zip(base, alt, strict=True):
                assert b[0] == a[0] + (".original" if a[0].startswith("W") else ""), (text, a, b)
                assert b[1:4] == a[1:4], (text, a, b)
    assert shape(engine, "slim_", {})[3][0] == "m"
    assert shape(engine, "slima", {})[3][0] == "m.texture.middle"
    assert (
        shape(engine, "WIDTH", {})[1][4] > shape(engine, "WIDTH", {"kern": False})[1][4]
    )
    for word in ("msg", "(msg)", "msg_", "msg,"):
        for flags in ({}, {"ss04": True}):
            run = shape(engine, word, flags)
            assert run[word.index("g")][4] == 0, (word, flags, run)

    regular = gap_function(font.getGlyphSet(location={"wght": 400}))
    engine.set_variations({"wght": 400})
    for text in ("emit", "time", "omit", "emir"):
        rows = shape(engine, text, {})
        i = text.index("m")
        left, middle, right = rows[i-1:i+2]
        assert middle[0] == "m.texture.middle", rows
        before = regular(left[0], middle[0]) + middle[4] - left[4]
        after = regular(middle[0], right[0]) + right[4] - middle[4]
        assert abs(before - after) <= 1, (text, before, after)
        assert all(r[2] == 600 for r in rows)
        assert shape(engine, text, {"ss04": True})[i][0] == "m"
    if trial:
        cases.update(("master", "step", "string", "const", "text", "snake_case", "minimum", "maximum"))
        # The same trio occurs at the edge and inside a word.
        assert shape(engine, "master", {})[3][4] < 0
        assert shape(engine, "step", {})[1][4] == 0
        assert shape(engine, "master", {"kern": False})[3][4] == 0
        assert shape(engine, "const", {})[2][4] > 0
        for c in STEMS:
            assert shape(engine, "m" + c, {})[1][0] == c + ".trim.light"
            assert shape(engine, c + "m", {})[0][0] == c + ".trim.light"
            assert shape(engine, "m" + c + "w", {})[1][0] == c + ".trim"
    cases.update(("window.", "window,", "window.innerWidth", "emit", "time", "omit", "emir", "emil", "remit", "maximum,", "maximum."))
    worst = (float("inf"),)
    for location in locations:
        engine.set_variations(location)
        glyphs = font.getGlyphSet(location=location)
        window = shape(engine, "window", {})
        assert window[0][4] < 0 and window[-1][0] == "w.texture.wide", window
        for suffix in (".", ",", ".innerWidth"):
            run = shape(engine, "window" + suffix, {})
            assert run[:6] == window, (location, suffix, run)
            assert shape(engine, "maximum" + suffix, {})[6][0] == "m.texture.middle"
            assert shape(engine, "window" + suffix, {"ss04": True})[5][0] == "w"
        check_terminals(glyphs, tan(radians(-font["post"].italicAngle)) * location["wdth"] / 100)
        clearance = gap_function(glyphs)
        for text in sorted(cases):
            base = shape(engine, text, {"ss04": True})
            for kern, original in product((True, False), (False, True) if "W" in text else (False,)):
                rows = shape(engine, text, {"kern": kern, "ss03": original})
                assert [row[2] for row in rows] == [row[2] for row in base], (
                    text,
                    location,
                )
                for a, b in zip(rows, rows[1:]):
                    if not (".trim" in a[0] or ".trim" in b[0]):
                        continue
                    gap = clearance(a[0], b[0]) + b[4] - a[4]
                    if gap < worst[0]:
                        worst = (gap, text, location, kern)
    print(path, len(locations), "masters, smallest stem gap", worst, flush=True)
    assert worst[0] >= CLEARANCE - 0.5, worst


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("fonts", nargs="+", type=Path)
    for path in parser.parse_args().fonts:
        check(path)
