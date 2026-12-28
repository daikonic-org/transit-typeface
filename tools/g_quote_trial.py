"""Isolate single-storey g spacing and apostrophe-s kerning in the review fonts."""

from argparse import ArgumentParser
from itertools import product
from pathlib import Path

import uharfbuzz as hb
from check_code_rebuild import shape
from font_feature_tools import add_features
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from render_svg import render_pdf
from rmx_width_trial import name_trial
from system_italic import fit_cursive_g


def adjust_spacing(font, family, italic):
    if family == "Sans" and italic:
        fit_cursive_g(font)
    base = "g" if italic else "g.singleStorey"
    glyf = font["glyf"]
    group = [base] + [
        n
        for n in font.getGlyphOrder()
        if glyf[n].isComposite()
        and any(p.glyphName == base for p in glyf[n].components)
    ]
    pad = 7 if family == "System" else 0 if italic else 5
    reductions = (48, 36, 28) if family == "Sans" else (36, 28, 20)
    pairs = [
        f"pos {n} s -{amount};"
        for n, amount in zip(
            ("quoteright", "quoteleft", "quotesingle"), reductions, strict=True
        )
    ]
    if pad:
        pairs.append(f"pos [{' '.join(group)}] <{pad} 0 {2 * pad} 0>;")
    add_features(
        font,
        "languagesystem DFLT dflt; languagesystem latn dflt; feature kern { "
        + " ".join(pairs)
        + " } kern;",
    )


def adjust(font, family, italic):
    adjust_spacing(font, family, italic)
    name_trial(font, f"Transit {family} Spacing Trial", variable=True)


def page(family, faces, weight, width, output):
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1540" height="988"><rect width="1540" height="988" fill="#f8faf7"/>'
    ]

    def label(x, y, text, size=21):
        svg.append(
            f'<text x="{x}" y="{y}" font-family="Helvetica" font-size="{size}" fill="#16535a">{text}</text>'
        )

    label(40, 59, f"Transit {family}    /    Single-storey g and apostrophes", 34)
    label(1140, 57, f"Weight {weight}     Width {width}%")
    for (italic, after), (font, engine) in faces.items():
        loc = {"wght": weight, "wdth": width}
        engine.set_variations(loc)
        gs = font.getGlyphSet(location=loc)
        top = 98 + 435 * italic
        if not after:
            label(40, top + 27, "Italic" if italic else "Upright   /   cv01", 24)
            svg.append(f'<path d="M39 {top + 46}h1460" stroke="#b4ccca"/>')
        y = top + 148 + 181 * after
        label(40, y - 16, "Trial" if after else "Before")
        for x, base, size, line in [
            (173, y, 70, "King’s Cross   g’s   ‘s   's   ogo   gg"),
            (173, y + 72, 40, "Along the river. Maggie’s bringing George’s luggage."),
        ]:
            for n, _, advance, _, dx, dy in shape(
                engine, line, {} if italic else {"cv01": True}
            ):
                pen = SVGPathPen(gs)
                gs[n].draw(pen)
                scale = size / font["head"].unitsPerEm
                svg.append(
                    f'<path d="{pen.getCommands()}" transform="translate({x + dx * scale} {base - dy * scale}) scale({scale} {-scale})" fill="#102d34"/>'
                )
                x += advance * scale
            assert x < 1525, (family, x)
    path = output / f"{family}-{weight}-{width}.svg"
    path.write_text("".join(svg) + "</svg>")
    return path


def build(sans, system, output):
    output.mkdir(parents=True, exist_ok=True)
    pages = []
    for family, root in [("Sans", sans), ("System", system)]:
        faces = {}
        for it in (False, True):
            name = f"DaikonicTransit{family}{'-Italic' if it else ''}-VF.ttf"
            source = root / family.lower() / name
            target = output / name
            with TTFont(source) as font:
                adjust(font, family, it)
                font.save(target)
            for after, file in enumerate((source, target)):
                faces[it, after] = TTFont(file), hb.Font(hb.Face(file.read_bytes()))
        for width, weight in product((100, 94, 108), (400, 250, 300, 350, 500, 600)):
            pages.append(page(family, faces, weight, width, output))
    render_pdf([pages[0], pages[len(pages) // 2]], output / "Spacing overview.pdf")
    render_pdf(pages, output / "Spacing review.pdf")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for k in ("sans", "system", "output"):
        parser.add_argument(k, type=Path)
    build(**vars(parser.parse_args()))
