"""Check Code texture substitutions, exposed edges and the fixed grid."""

from argparse import ArgumentParser
from itertools import product
from pathlib import Path

import uharfbuzz as hb
from check_code_rebuild import shape
from code_texture_fit import CLEARANCE, RECEIVERS, STEMS
from code_trim_spacing import gap_function
from fontTools.ttLib import TTFont
from system_italic import designspace


def check(path):
    font = TTFont(path)
    engine = hb.Font(hb.Face(path.read_bytes()))
    locations = designspace(font)[0]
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
                    expected = c + ".texture.wide" if calt != flip else c
                    assert rows[i][0] == expected, (text, rows, calt, flip)
    assert shape(engine, "W", {"ss10": True})[0][0] == "W.original"
    assert shape(engine, "slim_", {})[3][0] == "m"
    assert shape(engine, "slima", {})[3][0] == "m.texture.middle"
    assert (
        shape(engine, "WIDTH", {})[1][4] > shape(engine, "WIDTH", {"kern": False})[1][4]
    )
    worst = (float("inf"),)
    for location in locations:
        engine.set_variations(location)
        glyphs = font.getGlyphSet(location=location)
        clearance = gap_function(glyphs)
        for text in sorted(cases):
            base = shape(engine, text, {"ss04": True})
            for kern in (True, False):
                rows = shape(engine, text, {"kern": kern})
                assert [row[2] for row in rows] == [row[2] for row in base], (
                    text,
                    location,
                )
                for a, b in zip(rows, rows[1:]):
                    if not (a[0].endswith(".trim") or b[0].endswith(".trim")):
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
