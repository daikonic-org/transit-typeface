"""Verify compiled height and ligature geometry, then compare actual shaped runs."""

from argparse import ArgumentParser
from itertools import pairwise, product
from pathlib import Path

import uharfbuzz as hb
from audit import shape_from_glyphs, spans
from fontTools.ttLib import TTFont
from hybrid_height_trial import PAIRS, slope, split_bar
from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas
from rmx_height_trial import GREEN, INK, RED, ROOT, Pen, drawing, inspect, shape, text
from system_italic import designspace
from transit_hinting import glyph_programs


def grid(font):
    locations = designspace(font)[0]
    axes = {}
    for tag in locations[0]:
        stops = sorted({l[tag] for l in locations})
        values = set(stops) | {(a + b) / 2 for a, b in pairwise(stops)}
        if tag == "wght" and "XHGT" in locations[0]:
            values.update((275, 325))
        axes[tag] = sorted(values)
    for values in product(*axes.values()):
        yield dict(zip(axes, values))


def thickness(g):
    _, top, bottom, _ = split_bar(g)
    return top - bottom


def middle_bar(gs):
    _, (lower, upper), _ = spans(shape_from_glyphs(gs, "e"), gs["e"].width / 2, 0)
    return upper - lower


def verify(font, path):
    code = "Code" in path.name
    assert font["cvar"].variations and "H" in glyph_programs(font)
    engine = hb.Font(hb.Face(path.read_bytes()))
    if code:
        assert {"fi", "fl", "f.joined"}.isdisjoint(font.getGlyphOrder())
        for pair, letter in PAIRS.items():
            assert font["glyf"][pair].getComponentNames(font["glyf"]) == [
                letter,
                letter,
            ]
    for count, loc in enumerate(grid(font), 1):
        gs = font.getGlyphSet(location=loc)
        engine.set_variations(loc)
        run = [r for r in shape(engine, "fi fl ff tt", {}) if r[0] != "space"]
        assert [r[0] for r in run[: 4 if code else 2]] == (
            list("fifl") if code else ["fi", "fl"]
        ), (path, loc, run)
        if not code:
            for n, expected in (("fi", 1), ("fl", 2)):
                g = drawing(gs, n)
                assert inspect(g) == (expected, 0), (path, n, loc, inspect(g))
                if n == "fi":
                    assert split_bar(g)[1] == max(
                        y for _, y in g.coordinates[g.endPtsOfContours[0] + 1 :]
                    ), (path, loc)
            continue
        for typed, pasted in (("fi", "ﬁ"), ("fl", "ﬂ")):
            for flags in ({}, {"liga": False}, {"kern": False}):
                letters = shape(engine, typed, flags)
                assert [r[0] for r in letters] == list(typed)
                assert [(r[0], *r[2:]) for r in letters] == [
                    (r[0], *r[2:]) for r in shape(engine, pasted, flags)
                ]
            fallback = font.getBestCmap()[ord(pasted)]
            assert font["glyf"][fallback].getComponentNames(font["glyf"]) == list(typed)
            assert abs(gs[fallback].width - 2 * gs["f"].width) < 0.01
            assert (
                abs(
                    gs[fallback]._getGlyphAndOffset()[0].components[1].x - gs["f"].width
                )
                < 1
            )
            assert shape(engine, pasted, {"ccmp": False})[0][0] == fallback
        assert [r[0] for r in run[-2:]] == list(PAIRS)
        for pair, letter in PAIRS.items():
            assert abs(gs[pair].width - 2 * gs[letter].width) < 0.01
            parts = gs[pair]._getGlyphAndOffset()[0].components
            assert abs(parts[1].x - gs[letter].width) < 1
            assert inspect(drawing(gs, pair)) == (2, 0), (pair, loc)
        for n in ("f", "t"):
            assert abs(split_bar(drawing(gs, n))[1] - loc["XHGT"]) <= 1
        assert inspect(drawing(gs, "c")) == (1, 0), (path, loc)
        # Match the crossbar to the design at the same width and weight.
        neutral = font.getGlyphSet(location=loc | {"XHGT": font["OS/2"].sxHeight})
        for n in ("f", "t"):
            assert abs(thickness(drawing(gs, n)) - thickness(drawing(neutral, n))) <= 1
        assert abs(slope(drawing(gs, "n")) - slope(drawing(neutral, "n"))) < 0.25
        assert abs(middle_bar(gs) - middle_bar(neutral)) < 1.5

    print(path.name, count, "settings verified", flush=True)


def print_run(pdf, gs, engine, line, x, y, size, color):
    pdf.saveState()
    pdf.translate(x, y)
    pdf.scale(size / 1000, size / 1000)
    pdf.setFillColor(HexColor(color))
    rows = shape(engine, line, {})
    for name, _, advance, _, dx, dy in rows:
        pdf.saveState()
        pdf.translate(dx, dy)
        if name != "space":
            path = pdf.beginPath()
            gs[name].draw(Pen(path, gs))
            pdf.drawPath(path, stroke=0, fill=1, fillMode=1)
        pdf.restoreState()
        pdf.translate(advance, 0)
    pdf.restoreState()


def page(pdf, family, faces, location):
    pdf.setFillColor(HexColor("#faf9f4"))
    pdf.rect(0, 0, 1240, 850, fill=1, stroke=0)
    text(pdf, 45, 790, "Transit " + family, 32)
    text(
        pdf, 525, 795, "    /    ".join(f"{k}  {v:g}" for k, v in location.items()), 17
    )
    code = family == "Code"
    for col, (label, color) in enumerate(
        (("Released 1.6.0", RED), ("Source build", GREEN))
    ):
        x = 44 + col * 600
        text(pdf, x, 740, label, 20, color)
        for j, (font, hbfont) in enumerate(faces[col]):
            y = 580 - j * 330
            gs = font.getGlyphSet(location=location)
            hbfont.set_variations(location)
            text(pdf, x, y + 100, "Italic" if j else "Upright", 15)
            print_run(pdf, gs, hbfont, "fi fl ff tt", x, y, 75, INK)
            print_run(
                pdf, gs, hbfont, "filter  flatten  offset  letter", x, y - 55, 26, INK
            )
            if code:
                print_run(pdf, gs, hbfont, "cafe  effect", x, y - 133, 58, INK)
                print_run(pdf, gs, hbfont, "ﬁ ﬂ", x + 400, y - 133, 43, color)
            else:
                print_run(pdf, gs, hbfont, "office flight", x, y - 148, 74, INK)
    text(
        pdf,
        45,
        28,
        "Code uses positioned letters for fi and fl. The colored samples use pasted Unicode characters."
        if code
        else "Default shaping with standard ligatures enabled.",
        14,
    )
    pdf.showPage()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    overview, full = [
        Canvas(str(args.output / f"{n}.pdf"), pagesize=(1240, 850))
        for n in ("Overview", "All-Masters")
    ]
    for family in ("Code", "Sans", "System"):
        paths = sorted(
            (args.build / family.lower()).glob("*-VF.ttf"),
            key=lambda p: "Italic" in p.name,
        )
        assert len(paths) == 2
        faces = [
            [(TTFont(p), hb.Font(hb.Face(p.read_bytes()))) for p in files]
            for files in ([ROOT / family.lower() / "VF" / p.name for p in paths], paths)
        ]
        font = faces[1][0][0]
        default = {axis.axisTag: axis.defaultValue for axis in font["fvar"].axes}
        for loc in designspace(font)[0]:
            page(full, family, faces, loc)
        for loc in (
            default | {"wght": 400, "wdth": 100},
            default | {"wght": 400, "wdth": 108},
        ):
            if family == "Code":
                loc["XHGT"] = 570
            page(overview, family, faces, loc)
        for path, (font, _) in zip(paths, faces[1]):
            verify(font, path)
    overview.save()
    full.save()


if __name__ == "__main__":
    main()
