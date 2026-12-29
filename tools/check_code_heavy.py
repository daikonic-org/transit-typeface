"""Check Code heavy instances, original masters, shaping and advances."""

from argparse import ArgumentParser
from itertools import product
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from check_code_rebuild import shape
from code_heavy import WEIGHTS
from font_feature_tools import master_locations


def check(source, target):
    old, new = TTFont(source), TTFont(target)
    maximum = next(a.maxValue for a in new["fvar"].axes if a.axisTag == "wght")
    assert maximum in WEIGHTS
    assert old.getGlyphOrder() == new.getGlyphOrder()
    for table in ("glyf", "hmtx", "GSUB", "GPOS", "cmap", "prep", "fpgm"):
        if table in old:
            assert old.getTableData(table) == new.getTableData(table), table
    def named(font):
        return {font["name"].getDebugName(i.subfamilyNameID): i.coordinates
                for i in font["fvar"].instances}
    names = named(new)
    for name, coordinates in named(old).items():
        assert names[name] == coordinates
    for weight, name in WEIGHTS.items():
        label = name + (" Italic" if new["post"].italicAngle else "")
        if weight <= maximum:
            assert names[label]["wght"] == weight
        else:
            assert label not in names

    before, after = [hb.Font(hb.Face(p.read_bytes())) for p in (source, target)]
    samples = ("window.innerWidth maximum, emit (msg)", "string const step text snake_case",
               "a == b != c === d !== e >= f -> g => h", "IWI wjm slim WIDTH iijj")
    locations = master_locations(new)[1]
    for loc in locations:
        before.set_variations(dict(loc, wght=min(500, loc["wght"])))
        after.set_variations(loc)
        for sample in samples:
            a, b = [shape(engine, sample, {}) for engine in (before, after)]
            assert [r[:4] for r in a] == [r[:4] for r in b], (loc, sample)
            assert all(abs(x-y) <= (maximum == 700) for r, s in zip(a, b, strict=True)
                       for x, y in zip(r[4:], s[4:], strict=True)), (loc, sample)
    # Compare rounded outline points throughout the existing design space.
    for weight, width, height in product((400, 500), (94, 100, 108), (480, 506, 540, 570)):
        loc = dict(wght=weight, wdth=width, XHGT=height)
        left, right = [font.getGlyphSet(location=loc) for font in (old, new)]
        for name in old.getGlyphOrder():
            if old["glyf"][name].numberOfContours <= 0:
                continue
            a, b = [gs[name]._getGlyphAndOffset()[0].coordinates for gs in (left, right)]
            a.toInt()
            b.toInt()
            assert a == b, (loc, name)
    print(target, len(locations), "settings verified", flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("trial", type=Path)
    args = parser.parse_args()
    for suffix in ("", "-Italic"):
        name = f"DaikonicTransitCode{suffix}-VF.ttf"
        check(args.source / name, args.trial / name)
