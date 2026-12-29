"""Check direct Unicode coverage and shaped runs in all six review faces."""

from argparse import ArgumentParser
from pathlib import Path
from unicodedata import normalize

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from proportional_fractions import positioned
from stage_typography import UNICODE_ALIASES


def check(path):
    engine = hb.Font(hb.Face(path.read_bytes()))
    with TTFont(path) as font:
        for table in font["cmap"].tables:
            if table.isUnicode() and table.format in (4, 12):
                for alias, source in UNICODE_ALIASES.items():
                    assert table.cmap[alias] == table.cmap[source] != ".notdef", (path, alias)
        for instance in font["fvar"].instances:
            engine.set_variations(instance.coordinates)
            for alias, source in UNICODE_ALIASES.items():
                form = "NFKC" if alias == 0x00B5 else "NFC"
                assert normalize(form, chr(alias)) == chr(source)
                sample = "10 µs" if alias == 0x00B5 else "a" + chr(alias)
                expected = sample.replace(chr(alias), chr(source))
                run = positioned(engine, sample, {})
                assert run == positioned(engine, expected, {}), (path, sample, instance.coordinates)
                assert all(row[0] != ".notdef" for row in run), (path, sample)
        print(path.name, len(UNICODE_ALIASES), "aliases,", len(font["fvar"].instances), "instances")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    root = parser.parse_args().build
    for family in ("Sans", "System", "Code"):
        for style in ("", "-Italic"):
            check(root / family.lower() / f"DaikonicTransit{family}{style}-VF.ttf")
