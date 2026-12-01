"""Check released shaping against the feature review faces across both axes."""

from argparse import ArgumentParser
from itertools import product
import json
from pathlib import Path

from fontTools.ttLib import TTFont
import uharfbuzz as hb

from bundle_release import ROOT, release_families, sanitize
from check_code_rebuild import RECIPE_PATH, fixtures, shape
from feature_routing import OPERATORS, RELAXED_OPERATORS, features, is_positioned_closer
from font_feature_tools import TEMP_GLYPH_PREFIX
from glyph_proof import inventory
from italic_returns import raw_outline


def normalize_closers(rows, *, plain=False):
    normalized = []
    for name, *data in rows:
        if is_positioned_closer(name):
            name = name.split(".positioned")[0]
            # The released opt-out missed the positioned hairline aliases.
            if plain:
                name = name.removesuffix(".hairline")
        normalized.append([name, *data])
    return normalized


def check_nested_closers(baseline, engine, cell, flags, location):
    for depth in range(2, 17):
        text = "A<" * depth + "T" + ">" * depth
        rows = shape(engine, text, flags)
        expected = normalize_closers(shape(baseline, text, flags), plain=flags.get("ss07"))
        assert rows == expected, (location, flags, text, rows, expected)

    for text in ("Vec<Vec<[T]>>", "[Vec<Vec<T>>]"):
        spaced = shape(engine, text, flags)
        neutral = shape(engine, text, flags | {"kern": False})
        assert [row[:4] for row in spaced] == [row[:4] for row in neutral], (location, flags, text)
        assert [row[2] for row in spaced[-3:]] == [cell] * 3, (location, flags, text)
        left, middle, right = [row[4] for row in spaced[-3:]]
        assert left > 0 and middle == 0 and right == -left, (location, flags, text, spaced[-3:])
        assert not any(row[4] for row in neutral[-3:]), (location, flags, text, neutral[-3:])


def check_two_cell_operators(engine, cell, glyphs, location):
    for calt, flip, kern in product((False, True), repeat=3):
        flags = {"calt": calt, OPERATORS: flip, "kern": kern}
        spaced = shape(engine, "::", flags)
        assert [(row[0], row[1], row[2]) for row in spaced] == [("colon", 0, cell), ("colon", 1, cell)]
        assert (spaced[0][4] > 0) == kern and spaced[1][4] == -spaced[0][4], (location, flags, spaced)
        for text, start in (("?.", 0), ("!.", 0), ("// comment", 0), ("a || b", 2)):
            pair = shape(engine, text, flags)[start:start + 2]
            assert [row[1] for row in pair] == list(range(start, start + 2)), (location, flags, text, pair)
            assert [row[2] for row in pair] == [cell, cell], (location, flags, text, pair)
            assert (pair[0][4] > 0) == (kern and calt != flip), (location, flags, text, pair)
            assert pair[1][4] == -pair[0][4], (location, flags, text, pair)

    for text in (":::", "::::<T>", "https://example", "map(||x)"):
        rows = shape(engine, text, {})
        assert not any(".positioned" in row[0] for row in rows), (location, text, rows)
        assert not any(row[4] for row in rows if row[0] == "colon"), (location, text, rows)

    for flags in ({}, {"ss07": True}, {OPERATORS: True}):
        rows = shape(engine, "Vec::<T>", flags)[3:6]
        assert [row[0].removesuffix(".hairline") for row in rows] == ["colon", "colon", "less.generic"]
        assert [row[2] for row in rows] == [cell] * 3, (location, flags, rows)
        assert rows[0][4] > 0 and rows[2][4] == -rows[0][4], (location, flags, rows)
        bounds = [raw_outline(glyphs, row[0]).bounds for row in rows]
        gaps = [cell + second[0] + right[4] - first[2] - left[4]
                for first, second, left, right in zip(bounds[:-1], bounds[1:], rows[:-1], rows[1:], strict=True)]
        assert min(gaps) > 0 and abs(gaps[0] - gaps[1]) <= 2, (location, flags, gaps)
    assert not any(row[4] for row in shape(engine, "Vec::<T>", {"kern": False})[3:6])


def check_code(source, candidate):
    baseline = hb.Font(hb.Face(source.read_bytes()))
    engine = hb.Font(hb.Face(candidate.read_bytes()))
    with TTFont(candidate) as font:
        sanitize(font)
        tags = set(features(font, "GSUB")) | set(features(font, "GPOS"))
        names = font.getGlyphOrder()
        assert "colon_colon.liga" not in names
        assert not any(is_positioned_closer(name) or name.startswith(("anglePair", "colon.positioned"))
                       for name in names)
        assert {"temp.anglePair.0.tallRight", "temp.route.greater.pending"} <= set(names)
        assert not any(name.startswith(TEMP_GLYPH_PREFIX) for _, rows in inventory(font) for name, _ in rows)
    recipe = json.loads(RECIPE_PATH.read_text())
    default_samples = {case["text"] for case in fixtures(tags, recipe)}
    default_samples.update(("namespace window", "HTTPServer ParseResponse", "f(a,...rest)", "Vec<T>::new()"))
    advances = {"=>": 2, "->>": 2, "<<-": 2, "<->": 2, "<=>": 2, "===": 2, "!==": 2,
                "<=": 1, ">=": 1, "...rest": 6}
    toggles = [
        ("ss04", "IOI", lambda name: ".texture." in name),
        (OPERATORS, "a=>b::obj?.field", lambda name: name == "equal_greater.liga"),
    ]
    if "ss07" in tags:
        toggles.append(("ss07", "([x])", lambda name: name.endswith(".hairline")))

    review = TTFont(candidate)
    for weight, width in product((350, 400, 500), (94, 100, 108)):
        location = {"wght": weight, "wdth": width}
        baseline.set_variations(location)
        engine.set_variations(location)
        cell = shape(engine, " ", {})[0][2]
        check_two_cell_operators(engine, cell, review.getGlyphSet(location=location), location)
        check_nested_closers(baseline, engine, cell, {}, location)
        if "ss07" in tags:
            check_nested_closers(baseline, engine, cell, {"ss07": True}, location)
        for text in sorted(default_samples):
            if not any(token in text for token in ("::", *RELAXED_OPERATORS)):
                assert shape(engine, text, {}) == normalize_closers(shape(baseline, text, {})), (location, text)
        for tag, sample, has_style in toggles:
            for calt, flip, kern in product((False, True), repeat=3):
                settings = {"calt": calt, tag: flip, "kern": kern}
                rows = shape(engine, sample, settings)
                assert any(has_style(row[0]) for row in rows) == (calt != flip), (location, settings, rows)
                assert all(not row[0].startswith(TEMP_GLYPH_PREFIX) for row in rows), (location, settings, rows)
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
