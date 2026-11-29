"""Check released shaping against the feature review faces across both axes."""

from argparse import ArgumentParser
from itertools import product
import json
from pathlib import Path

from fontTools.ttLib import TTFont
import uharfbuzz as hb

from bundle_release import ROOT, release_families, sanitize
from check_code_rebuild import RECIPE_PATH, fixtures, shape
from feature_routing import OPERATORS, features


def check_code(source, candidate):
    baseline = hb.Font(hb.Face(source.read_bytes()))
    engine = hb.Font(hb.Face(candidate.read_bytes()))
    with TTFont(candidate) as font:
        sanitize(font)
        tags = set(features(font, "GSUB")) | set(features(font, "GPOS"))
    recipe = json.loads(RECIPE_PATH.read_text())
    default_samples = {case["text"] for case in fixtures(tags, recipe)}
    default_samples.update(("namespace window", "HTTPServer ParseResponse", "f(a,...rest)", "Vec<T>::new()"))
    advances = {"=>": 2, "->>": 2, "<=>": 2, "===": 2, "!==": 2, "<=": 1,
                "::": 1, "?.": 1, "!.": 1, "//": 1, "...rest": 6}
    toggles = [
        ("ss04", "IOI", lambda name: ".texture." in name),
        (OPERATORS, "a=>b::obj?.field", lambda name: name == "equal_greater.liga"),
    ]
    if "ss07" in tags:
        toggles.append(("ss07", "([x])", lambda name: name.endswith(".hairline")))

    for weight, width in product((350, 400, 500), (94, 100, 108)):
        location = {"wght": weight, "wdth": width}
        baseline.set_variations(location)
        engine.set_variations(location)
        cell = shape(engine, " ", {})[0][2]
        for text in sorted(default_samples):
            assert shape(engine, text, {}) == shape(baseline, text, {}), (location, text)
        for tag, sample, has_style in toggles:
            for calt, flip, kern in product((False, True), repeat=3):
                settings = {"calt": calt, tag: flip, "kern": kern}
                rows = shape(engine, sample, settings)
                assert any(has_style(row[0]) for row in rows) == (calt != flip), (location, settings, rows)
                assert all(".route." not in row[0] for row in rows), (location, settings, rows)
        for calt, kern in product((False, True), repeat=2):
            for text, count in advances.items():
                rows = shape(engine, text, {"calt": calt, OPERATORS: not calt, "kern": kern})
                assert sum(row[2] for row in rows) == count * cell, (location, calt, kern, text, rows)
        for calt in (False, True):
            text = "namespace window"
            spaced = shape(engine, text, {"calt": calt, "kern": True})
            neutral = shape(engine, text, {"calt": calt, "kern": False})
            assert [row[:4] for row in spaced] == [row[:4] for row in neutral], (location, calt)
            assert any(row[4] for row in spaced), (location, calt, spaced)
            assert all(row[4] == 0 for row in neutral), (location, calt, neutral)
        for text, flag, form in (("x === y", "ss06", "equal_equal_equal.liga.loose"),
                                 ("a !p", "ss02", "logicalnot")):
            assert any(row[0] == form for row in shape(engine, text, {flag: True})), (location, text, form)


def check_sans(source, candidate):
    with TTFont(source) as baseline, TTFont(candidate) as font:
        sanitize(font)
        for tag in ("glyf", "gvar", "hmtx", "cmap", "GPOS", "GDEF", "fvar"):
            assert font.getTableData(tag) == baseline.getTableData(tag), (candidate, tag)
        upright = not bool(font["OS/2"].fsSelection & 1)
    engine = hb.Font(hb.Face(candidate.read_bytes()))

    def names(text, flags):
        return [row[0] for row in shape(engine, text, flags)]

    for weight in (300, 400, 600):
        engine.set_variations({"wght": weight})
        assert names("ai li QU", {}) == "a i space l i space Q U".split()
        assert names("fi fl ff tt", {}) == "fi space fl space f_f space t_t".split()
        assert names("ai li QU", {"dlig": True, "liga": False}) == (
            ("a_i" if upright else "a i") + " space l_i space Q U"
        ).split()
        assert names("Q QU Qu", {"swsh": True}) == "Q space Q_U space Q u".split()
        assert names("a G g q", {"salt": True}) == "a space G.ss01 space g.ss01 space q.ss01".split()
        if upright:
            assert names("ai li", {"cv01": True, "dlig": True}) == "a.ss01 i space l_i".split()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("fonts", type=Path, help="review-fonts directory produced by the proof builder")
    args = parser.parse_args()
    families = release_families()
    for family, check in (("code", check_code), ("sans", check_sans)):
        source = ROOT / families[family]["font"]
        for path in (source, source.with_name(families[family]["stem"] + "-Italic-VF.ttf")):
            check(path, args.fonts / path.name)
            print(f"{path.name} feature routing passed", flush=True)


if __name__ == "__main__":
    main()
