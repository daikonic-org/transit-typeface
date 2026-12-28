"""Extend the Sans weight review with System's width axis and RMX alphabet."""

import subprocess
from argparse import ArgumentParser
from pathlib import Path
from string import ascii_letters
from tempfile import TemporaryDirectory

import ots
import uharfbuzz as hb
from audit import shape_from_glyphs
from check_code_rebuild import shape
from code_outlines import refresh_bounds
from code_width import normalize_component_matrices
from component_trial import LETTERS, assemble, review_locations
from component_trial_proof import proof
from fontTools.misc.roundTools import otRound
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from render_svg import render_pdf
from rmx_contour_proof import fragments
from rmx_width_trial import donors, name_trial, remix
from system_width import add_proportional_width
from terminal_preservation import preserve
from transit_hinting import clear_hinting
from transit_width_trial import WIDTHS, width_ratio
from weight_junction_proof import face


def width_axis(font):
    # A shear on a zero-advance mark cancels the italic lean. Keep it
    # as a transform rather than baking fractional coordinates into glyf.
    shears = []
    for name in font.getGlyphOrder():
        glyph = font["glyf"][name]
        if not glyph.isComposite():
            continue
        for idx, part in enumerate(glyph.components):
            donor, (xx, xy, yx, yy, _, _) = part.getComponentInfo()
            if yx and (xx, xy, yy) == (1, 0, 1) and font["hmtx"][donor][0] == 0:
                shears.append((name, idx, part.transform, yx))
                del part.transform
    helpers = normalize_component_matrices(font)
    add_proportional_width(font, grids={"f_f": 2, "t_t": 2})
    for name, idx, matrix, yx in shears:
        parts = font["glyf"][name].components
        part = parts[idx]
        mark = font["glyf"][part.glyphName]
        # Width scales the placement, but a constant component shear
        # needs its own share of the mark center's horizontal travel.
        center_y = (mark.yMin + mark.yMax) / 2
        for width, support in WIDTHS:
            delta = [(0, 0)] * (len(parts) + 4)
            delta[idx] = (otRound(width_ratio(width) * yx * center_y), 0)
            font["gvar"].variations[name].append(
                TupleVariation({"wdth": support}, delta)
            )
        part.transform = matrix
        refresh_bounds(font, name)
    return helpers


def samples(output):
    pages = []
    for weight in (400, 250, 300, 350, 500, 600):
        svg = [
            '<svg xmlns="http://www.w3.org/2000/svg" width="1340" height="920"><rect width="1340" height="920" fill="#fafbf8"/>'
        ]

        def label(x, y, text, size=19, svg=svg):
            svg.append(
                f'<text x="{x}" y="{y}" font-family="Helvetica" font-size="{size}" fill="#175358">{text}</text>'
            )

        label(
            42, 58, f"Transit Sans    /    Width axis      ·      Weight {weight}", 31
        )
        for i, (w, title) in enumerate(
            ((94, "Narrow"), (100, "Normal"), (108, "Wide"))
        ):
            top = 98 + 266 * i
            svg.append(f'<path d="M42 {top}H1298" stroke="#c8d7d3"/>')
            label(42, top + 51, title, 23)
            label(42, top + 82, f"{w}%")
            loc = {"wght": weight, "wdth": w}
            for it in (False, True):
                f = face(output, "Sans", it)
                gs = f.getGlyphSet(location=loc)
                engine = hb.Font(hb.Face(Path(f.reader.file.name).read_bytes()))
                engine.set_variations(loc)
                for j, (line, size) in enumerate(
                    (
                        ("Bank to King’s Cross via Oxford Circus", 49),
                        (
                            "Mind the gap. The next train departs at 09:45 from platform 3.",
                            30,
                        ),
                    )
                ):
                    x = 212
                    y = top + 60 + it * 116 + j * 46
                    sc = size / f["head"].unitsPerEm
                    for n, _, adv, _, dx, dy in shape(engine, line, {}):
                        pen = SVGPathPen(gs)
                        gs[n].draw(pen)
                        svg.append(
                            f'<path d="{pen.getCommands()}" fill="#102c33" transform="translate({x + dx * sc} {y - dy * sc}) scale({sc} {-sc})"/>'
                        )
                        x += adv * sc
                    assert x < 1320, (weight, w, it, x)
        page = output / "proof" / f"text-{weight}.svg"
        page.write_text("".join(svg) + "</svg>")
        pages.append(page)
    render_pdf(pages, output / "proof" / "Sans width samples.pdf")


def build(source, baseline, output):
    if output.resolve() in (source.resolve(), baseline.resolve()):
        raise ValueError("Keep trial files separate")
    (output / "sans").mkdir(parents=True, exist_ok=True)
    for style in ("", "-Italic"):
        file = Path("sans") / f"DaikonicTransitSans{style}-VF.ttf"
        with TTFont(source / file) as font:
            clear_hinting(font)
            name_trial(font, "Transit Sans RMX Trial", variable=True)
            helpers = width_axis(font)
            remix(font, LETTERS + ascii_letters)
            assemble(font, "Sans")
            print(file, preserve(font, donors(font, ascii_letters)), flush=True)
            font.save(output / file)
        with TTFont(baseline / file) as old, TTFont(output / file) as new:
            assert set(old.getGlyphOrder()) | set(helpers) == set(new.getGlyphOrder())
            assert old.getTableData("GSUB") == new.getTableData("GSUB")
            assert not preserve(new, donors(new, ascii_letters))
            for loc in review_locations(new):
                gs = new.getGlyphSet(location=loc)
                ref = old.getGlyphSet(location={"wght": loc["wght"]})
                for n in old.getGlyphOrder():
                    err = abs(gs[n].width - ref[n].width * loc["wdth"] / 100)
                    assert err < (1e-6 if loc["wdth"] == 100 else 3), (loc, n, err)
                for n in ascii_letters:
                    assert not fragments(gs, n), (loc, n)
                    if loc["wdth"] == 100:
                        assert list(shape_from_glyphs(gs, n)) == list(
                            shape_from_glyphs(ref, n)
                        ), (loc, n)
        with TemporaryDirectory() as temp:
            subprocess.run(
                [ots.OTS_SANITIZE, str(output / file), str(Path(temp) / "test.ttf")],
                check=True,
            )
    proof(baseline, output, output / "proof", alphabet=True, sans=True, rmx=True)
    samples(output)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for key in ("source", "baseline", "output"):
        parser.add_argument(key, type=Path)
    build(**vars(parser.parse_args()))
