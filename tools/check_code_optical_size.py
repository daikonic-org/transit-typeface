"""Compare the optical trial with the same Code build without optical sizing."""

from argparse import ArgumentParser
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from check_code_rebuild import shape
from font_feature_tools import master_locations


def check(source, trial):
    before, after = [hb.Font(hb.Face(p.read_bytes())) for p in (source, trial)]
    with TTFont(source) as old, TTFont(trial) as new:
        _, locations = master_locations(old)
        axes = {a.axisTag: a for a in new["fvar"].axes}
        assert axes["WSPC"].flags & 1 and not axes["opsz"].flags & 1
        assert new["avar"].majorVersion == 2
        assert old.getGlyphOrder() == new.getGlyphOrder()
        assert old["hmtx"].metrics == new["hmtx"].metrics
        assert old.getTableData("glyf") == new.getTableData("glyf")
    cases = ("window", "window window", "window.innerWidth", "window,", "width",
             "would", "master", "maximum,", "emit", "(window)", "iwi", "string", "text", "a->b")
    sizes = {10: 20, 14: 20, 16: 16, 18: 12, 20: 8, 24: 0, 36: 0}
    for loc in locations:
        before.set_variations(loc)
        for size, shift in sizes.items():
            after.set_variations(dict(loc, opsz=size))
            for text in cases:
                expected = shape(before, text, {})
                if text == "window":
                    assert expected[0][0] == expected[-1][0] == "w.texture.wide"
                for row in expected:
                    name, i = row[:2]
                    if name == "w.texture.wide":
                        if not i or text[i-1] == " ":
                            row[4] -= shift
                        if i+1 == len(text) or text[i+1] in " .,":
                            row[4] += shift
                actual = shape(after, text, {})
                assert actual == expected, (loc, size, text, actual, expected)
            flags = {"kern": False}
            assert shape(before, "window", flags) == shape(after, "window", flags)
    print(trial, len(locations) * len(sizes), "locations verified")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("trial", type=Path)
    args = parser.parse_args()
    for suffix in ("", "-Italic"):
        filename = f"DaikonicTransitCode{suffix}-VF.ttf"
        check(args.source / filename, args.trial / filename)
