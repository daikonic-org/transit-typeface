"""Build isolated component trials from a complete Transit source review."""

from argparse import ArgumentParser
from itertools import pairwise, product
from pathlib import Path

from audit import shape_from_glyphs
from code_outlines import refresh_bounds
from code_weight_width_trial import name_trial
from font_feature_tools import append_glyph, expanded_variations
from fontTools.misc.roundTools import otRound
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import OVERLAP_COMPOUND
from sans_baseline_trial import build_variations, components, install
from scaled_junctions import preserve_order
from system_italic import designspace
from transit_hinting import clear_hinting

LETTERS = "QØø#XxKkÆ"
BOWLS = {"Q": "O", "Oslash": "O", "oslash": "o"}
# Each row lists the two terminal cuts of an uninterrupted stroke in contour order.
STROKES = {
    "Q": ((28, 29, 19, 20),),
    "Oslash": ((1, 13, 14, 0),),
    "oslash": ((0, 11, 12, 23),),
    "numbersign": ((25, 6, 7, 24), (21, 10, 11, 20), (3, 4, 13, 14), (27, 0, 17, 18)),
    "X": ((0, 5, 6, 11), (2, 3, 8, 9)),
}
STROKES["x"] = STROKES["X"]


def at_height(a, b, y):
    return a + (b - a) * ((y - a.imag) / (b.imag - a.imag))


def parts(name, gs, enlarge):
    glyph = gs[name]._getGlyphAndOffset()[0]
    p = [complex(*xy) for xy in glyph.coordinates]
    if name in STROKES:
        if name == "oslash" and enlarge:
            # The original System slash was drawn for the smaller Sans bowl.
            # Preserve the overshoot and both terminal widths on the new bowl.
            o = [complex(*xy) for xy in gs["o"]._getGlyphAndOffset()[0].coordinates]
            for a, b, pole, y in (
                (0, 23, 20, min(v.imag for v in o)),
                (11, 12, 8, max(v.imag for v in o)),
            ):
                dy = y - p[pole].imag
                dx = (gs["o"].width - gs[name].width) / 2
                shift = complex(dx, dy)
                p[a] += shift
                p[b] += shift
        return [[p[i] for i in stroke] for stroke in STROKES[name]]
    if name in ("K", "k"):
        # Both arms meet the same stem edge, including its italic slope.
        p[3], p[9] = (at_height(p[2], p[10], p[i].imag) for i in (3, 9))
        preserve_order(p, [(2, 3, 9, 10)])
        upper, lower = p[3], p[9]
        # Bury the attachment inside the stem so integer rounding of
        # slanted edges cannot split the joint between masters.
        joint = (upper + lower) / 2 - 3
        return [
            [p[0], p[1], p[2], p[10]],
            [upper, p[4], p[5], p[6], joint],
            [joint, p[6], p[7], p[8], lower],
        ]
    if name == "AE":
        # Continue the inside of the leg to the underside of the top bar.
        # The right edge of the common stem establishes its shear.
        def stem(y):
            return p[12] + at_height(p[4], p[9], y) - at_height(p[4], p[9], p[12].imag)

        def leg(y):
            return at_height(p[0], p[1], y)

        return [
            [p[0], p[1], p[19], p[15]],
            [
                stem(p[3].imag + 3),
                at_height(p[4], p[9], p[3].imag + 3),
                at_height(p[4], p[9], p[9].imag - 3),
                stem(p[9].imag - 3),
            ],
            [leg(p[3].imag), p[1], p[2], p[3]],
            [stem(p[7].imag) + 3, stem(p[6].imag) + 3, p[6], p[7]],
            [p[12], stem(p[9].imag), p[10], p[11]],
            [
                leg(p[13].imag) + 3,
                leg(p[17].imag) + 3,
                stem(p[17].imag) + 3,
                stem(p[13].imag) + 3,
            ],
        ]
    raise KeyError(name)


def assemble(font, family):
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=l) for l in locations]
    cmap = font.getBestCmap()
    for char in LETTERS:
        name = cmap[ord(char)]
        enlarge = name == "oslash" and family == "System"
        source = "o" if enlarge else name
        metrics = expanded_variations(font, source)
        drawings = [parts(name, gs, enlarge) for gs in masters]
        children = [BOWLS[name]] if name in BOWLS else []
        for index, stroke in enumerate(zip(*drawings, strict=True)):
            child = f"{name}.stroke{index}"
            rows = [
                [(otRound(v.real), otRound(v.imag)) for v in poly] for poly in stroke
            ]
            pen = TTGlyphPen(None)
            pen.moveTo(rows[default][0])
            for pt in rows[default][1:]:
                pen.lineTo(pt)
            pen.closePath()
            shape = pen.glyph()
            assert len(shape.coordinates) == len(rows[default]), child
            append_glyph(font, child, shape, build_variations(model, rows), 0)
            children.append(child)
        placements = [(n, (0, 0)) for n in children]
        glyph = components(placements)
        glyph.components[0].flags |= OVERLAP_COMPOUND
        if enlarge:
            font["hmtx"][name] = font["hmtx"][source]
            table = font["HVAR"].table
            for mapping in (table.AdvWidthMap, table.LsbMap, table.RsbMap):
                if mapping:
                    mapping.mapping[name] = mapping.mapping[source]
        positions = [[xy for n, xy in placements] for _ in locations]
        install(font, name, glyph, build_variations(model, positions, metrics))
    for n in font.getGlyphOrder():
        if font["glyf"][n].isComposite():
            refresh_bounds(font, n)


def review_locations(font):
    locations = designspace(font)[0]
    for axis in font["fvar"].axes:
        tag = axis.axisTag
        values = sorted({l[tag] for l in locations})
        locations.extend(
            [
                l | {tag: (a + b) / 2}
                for a, b in pairwise(values)
                for l in locations
                if l[tag] == a
            ]
        )
    return locations


def verify(path, original, family, *, compare_letters=""):
    with TTFont(path) as font, TTFont(original) as old:
        locations = review_locations(font)
        cmap = font.getBestCmap()
        changes = {}
        for l in locations:
            gs, ref = (f.getGlyphSet(location=l) for f in (font, old))
            for char in compare_letters:
                n = cmap[ord(char)]
                assert gs[n].width == ref[n].width, (path, n, l)
                before, after = [
                    sorted(c.area for c in shape_from_glyphs(s, n).contours)
                    for s in (ref, gs)
                ]
                delta = len(after) - len(before)
                if delta:
                    extra = (after if delta > 0 else before)[: abs(delta)]
                    key = (n, "added" if delta > 0 else "removed")
                    count, largest = changes.get(key, (0, 0))
                    changes[key] = (count + 1, max(largest, max(extra)))
            for char in LETTERS:
                n = cmap[ord(char)]
                donor = "o" if family == "System" and n == "oslash" else n
                assert gs[n].width == ref[donor].width, (path, n, l)
                count = len(list(shape_from_glyphs(gs, n).contours))
                expected = {
                    "Q": 2,
                    "Oslash": 3,
                    "oslash": 3,
                    "AE": 2,
                    "numbersign": 2,
                }.get(n, 1)
                assert count == expected, (path.name, n, l, count, expected)
        print(path, len(locations), flush=True)
        for (name, action), (count, area) in sorted(changes.items()):
            print(
                name,
                action,
                count,
                "locations, largest unmatched contour area",
                round(area, 3),
                flush=True,
            )


def build(root, output):
    if root.resolve() == output.resolve():
        raise ValueError("Keep trial output separate from the source review.")
    for family, style in product(("Sans", "System", "Code"), ("", "-Italic")):
        file = Path(family.lower()) / f"DaikonicTransit{family}{style}-VF.ttf"
        target = output / file
        target.parent.mkdir(exist_ok=True, parents=True)
        with TTFont(root / file) as font:
            clear_hinting(font)
            assemble(font, family)
            name_trial(font, f"Transit {family} Components", variable=True)
            font.save(target)
        verify(target, root / file, family)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    build(**vars(parser.parse_args()))
