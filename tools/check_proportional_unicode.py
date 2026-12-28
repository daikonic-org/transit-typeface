"""Check current Code coverage and proportional operators at every master."""

import itertools
from argparse import ArgumentParser
from pathlib import Path

import uharfbuzz as hb
from code_fractions import VULGAR
from code_weight_width_trial import sanitize
from fontTools.ttLib import TTFont
from italic_returns import raw_outline
from proportional_fractions import positioned
from proportional_unicode import NAMES
from system_italic import designspace


def check(path, code):
    sanitize(path)
    engine = hb.Font(hb.Face(path.read_bytes()))
    with TTFont(code) as reference, TTFont(path) as font:
        cmap = font.getBestCmap()
        missing = reference.getBestCmap().keys() - cmap.keys()
        assert not missing, (path, sorted(missing))
        locations, _, _ = designspace(font)
        for location in locations:
            engine.set_variations(location)
            glyphs = font.getGlyphSet(location=location)
            for char, name in NAMES.items():
                assert cmap[ord(char)] == name
                assert glyphs[name].width > 0 and raw_outline(glyphs, name).bounds[2] > 0, (location, name)
            bars = sorted(p.bounds[1::2] for p in raw_outline(glyphs, NAMES["≡"]).contours)
            assert len(bars) == 3 and all(b < c for (_, b), (c, _) in itertools.pairwise(bars)), (
                location,
                bars,
            )
            for tabular in (False, True) if "System" in path.name else (False,):
                flags = {"tnum": tabular, "frac": False}
                for char, (n, d) in VULGAR.items():
                    direct = positioned(engine, char, flags)
                    for slash in ("/", "⁄"):
                        typed = positioned(engine, n + slash + d, flags | {"frac": True})
                        assert direct == typed, (path, location, flags, char, direct, typed)
                for text in ("10/3", "0/30", "123/345"):
                    run = positioned(engine, text, flags | {"frac": True})
                    assert len(run) == len(text), (path, location, text, run)
        print(path.name, len(cmap), "mappings,", len(locations), "masters")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    root = parser.parse_args().build
    for style in ("", "-Italic"):
        for family in ("Sans", "System"):
            check(
                root / family.lower() / f"DaikonicTransit{family}{style}-VF.ttf",
                root / "code" / f"DaikonicTransitCode{style}-VF.ttf",
            )
