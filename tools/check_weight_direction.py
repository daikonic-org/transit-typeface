"""Check each derived letter and digit outline as weight changes at fixed axes."""

from argparse import ArgumentParser
from collections import defaultdict
from pathlib import Path

from fontTools.pens.areaPen import AreaPen
from fontTools.ttLib import TTFont

from regular_weights import drawing_names
from system_italic import designspace


def reversals(font):
    # Measure each simple part once. Signed areas of components with
    # different winding (e.g. a reflected stem and a dot) can cancel.
    names = drawing_names(font)
    ramps = defaultdict(dict)
    for location in designspace(font)[0]:
        fixed = tuple(sorted((k, v) for k, v in location.items() if k != "wght"))
        ramps[fixed][location["wght"]] = font.getGlyphSet(location=location)
    for fixed, ramp in ramps.items():
        # Include interpolated weights such as Code 300, which has no master.
        for weight in range(int(min(ramp)), int(max(ramp)), 50):
            if weight not in ramp:
                ramp[weight] = font.getGlyphSet(location=dict(fixed, wght=weight))
        for name in names:
            previous = None
            for weight, glyphs in sorted(ramp.items()):
                pen = AreaPen(glyphs)
                glyphs[name].draw(pen)
                area = abs(pen.value)
                if previous and area < previous[1]:
                    yield name, dict(fixed), previous, (weight, area)
                previous = weight, area


def check(path):
    with TTFont(path) as font:
        errors = list(reversals(font))
        if errors:
            raise ValueError(f"{path}: {len(errors)} weight reversals in "
                             f"{sorted({r[0] for r in errors})}, first {errors[0]}")
        print(path.name, len(drawing_names(font)), "outline parts checked for weight reversals")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("fonts", type=Path, nargs="+")
    for path in parser.parse_args().fonts:
        check(path)
