"""Build width-axis review fonts from the selected release without staging it."""

from argparse import ArgumentParser
from itertools import product
import json
from math import ceil
from pathlib import Path
from statistics import median
from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from fontTools.varLib.models import VariationModel
from audit import Samples, shape_from_glyphs, spans
from scaling_study import vertical_stem
from specimens import ROOT, specimen_families
from system_width import stem_compensation
from transit_width_trial import WIDTHS, width_ratio


def axis_positions(font, tag):
    axis = next(axis for axis in font["fvar"].axes if axis.axisTag == tag)
    return sorted({axis.minValue, axis.defaultValue, axis.maxValue,
                   *(item.coordinates[tag] for item in font["fvar"].instances)})


def joined_overlap(font, location):
    glyphs = font.getGlyphSet(location=location)
    glyph, _ = glyphs["fi"]._getGlyphAndOffset()
    pieces = [
        shape_from_glyphs(glyphs, name).transform(*matrix)
        for name, matrix in (part.getComponentInfo() for part in glyph.components)
    ]
    lower = ceil(max(piece.bounds[1] for piece in pieces))
    upper = ceil(min(piece.bounds[3] for piece in pieces))
    left, right = (Samples(tolerance=0.25) for _ in pieces)
    for piece, pen in zip(pieces, (left, right)):
        piece.draw(pen)
    return max(min(b, d) - max(a, c) for y in range(lower, upper, 2)
               for a, b in left.spans(y, 1) for c, d in right.spans(y, 1))


def join_fi(font):
    """Keep overlap at the wide stop by fitting the second existing component."""
    width, region = WIDTHS[-1]
    samples = [{"wght": w, "opsz": o, "wdth": width}
               for w, o in product(axis_positions(font, "wght"), axis_positions(font, "opsz"))]
    smallest = min(joined_overlap(font, location) for location in samples)
    shift = max(0, ceil(6 - smallest))
    if shift:
        font["gvar"].variations["fi"].append(
            TupleVariation({"wdth": region}, [(0, 0), (-shift, 0)] + [(0, 0)] * 4)
        )
    return {"wide_shift": -shift, "released_minimum_overlap": smallest,
            "corrected_minimum_overlap": min(joined_overlap(font, location) for location in samples)}


def outline_leaves(font, name):
    glyph = font["glyf"][name]
    if not glyph.isComposite():
        return {name}
    return set().union(*(outline_leaves(font, part.glyphName) for part in glyph.components))


def keep_proportions(reference, resized):
    original = [x for x, _ in reference.coordinates]
    current = [x for x, _ in resized.coordinates]
    center_shift = ((min(current) + max(current)) - (min(original) + max(original))) / 2
    return GlyphCoordinates((x + center_shift - changed, 0) for x, changed in zip(original, current))


def compensate_code(font):
    """Counter the width scaling of the i and g strokes and the shared i tittle."""
    tittle = outline_leaves(font, font["glyf"]["i"].components[-1].glyphName)
    stem_parts = outline_leaves(font, "i") - tittle
    outlines = stem_parts | tittle | outline_leaves(font, "g")
    axes = ("wght", "XHGT")
    locations = [dict(zip(axes, pair)) for pair in product(*(axis_positions(font, tag) for tag in axes))]
    samples = [font.getGlyphSet(location=loc | {"wdth": 100}) for loc in locations]
    model = VariationModel([{t: v for t, v in font.normalizeLocation(loc).items() if v} for loc in locations],
                           axisOrder=list(axes))
    stems = [median(vertical_stem(shape_from_glyphs(glyphs, "n"), level)
                    for level in (0.27, 0.35, 0.43)) for glyphs in samples]
    for width, support in WIDTHS:
        endpoints = [font.getGlyphSet(location=loc | {"wdth": width}) for loc in locations]
        for name in sorted(outlines):
            masters = []
            for glyphs, resized, stem in zip(samples, endpoints, stems):
                glyph, _ = glyphs[name]._getGlyphAndOffset()
                if name in tittle:
                    current, _ = resized[name]._getGlyphAndOffset()
                    correction = keep_proportions(glyph, current)
                elif name in stem_parts:
                    middle = (glyph.yMin + glyph.yMax) * 0.5
                    a, b = spans(shape_from_glyphs(glyphs, name), middle, 1)[0]
                    center = (a + b) / 2
                    # Use a monotone horizontal fit, with unit scale through the stem.
                    correction = GlyphCoordinates(
                        ((center - min(b, max(a, x))) * width_ratio(width), 0)
                        for x, _ in glyph.coordinates
                    )
                else:
                    correction = stem_compensation(glyph, stem) * width_ratio(width)
                masters.append(correction)
            for points, region in zip(model.getDeltas(masters), model.supports):
                correction = [(otRound(x), 0) for x, _ in points]
                if any(x for x, _ in correction):
                    font["gvar"].variations[name].append(
                        TupleVariation(dict(region) | {"wdth": support}, correction + [(0, 0)] * 4)
                    )
    return {"outlines": sorted(outlines), "tittle": sorted(tittle)}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output
    output.mkdir(exist_ok=True, parents=True)
    families = specimen_families()
    report = {}
    for family, change in (("system", join_fi), ("code", compensate_code)):
        upright = ROOT / families[family]["font"]
        sources = [upright]
        if family == "system":
            sources.append(upright.with_name(upright.name.replace("-VF", "-Italic-VF")))
        for src in sources:
            name = src.name
            with TTFont(src, recalcTimestamp=False) as font:
                report[name] = change(font)
                font.save(output / name)
    (output / "width-review.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
