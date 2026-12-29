"""Compare Code terminal weights at the same size and in enlarged detail."""

from argparse import ArgumentParser
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

from check_code_rebuild import shape
from code_heavy import WEIGHTS
from render_svg import render, render_pdf


def canvas():
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="960" height="786">',
           '<rect width="100%" height="100%" fill="#11181c"/>']

    def label(x, y, text, size=14):
        svg.append(f'<text x="{x}" y="{y}" font-family="Arial" font-size="{size}" '
                   f'fill="#91d6c4">{text}</text>')

    return svg, label


def draw(svg, engine, glyphs, text, x, y, scale, held=None):
    for key, cluster, advance, _, dx, dy in shape(engine, text, {}):
        assert key != ".notdef", text
        gs = held if held is not None and text[cluster] in "=<>!&+-|" else glyphs
        pen = SVGPathPen(gs)
        gs[key].draw(pen)
        svg.append(f'<path fill="#f1f4f5" transform="translate({x+dx*scale} '
                   f'{y-dy*scale}) scale({scale} {-scale})" d="{pen.getCommands()}"/>')
        x += advance * scale
    assert x < 953, x


def page(path, output, style, width, height):
    font = TTFont(path)
    engine = hb.Font(hb.Face(path.read_bytes()))
    svg, label = canvas()
    label(28, 37, f"TRANSIT CODE    /    {style.upper()}     ·     Width {width}%     ·     X-height {height}", 17)
    label(722, 37, "16 px + detail     /     opsz 16")
    for row, (weight, name) in enumerate(({400: "Regular", 500: "Medium"} | WEIGHTS).items()):
        loc = dict(wght=weight, wdth=width, XHGT=height, opsz=16)
        engine.set_variations(loc)
        glyphs = font.getGlyphSet(location=loc)
        y = 61 + row * 181
        svg.append(f'<path d="M28 {y}H932" stroke="#344045"/>')
        label(28, y+32, name, 18)
        label(28, y+55, weight)
        for offset, size, sample in [
            (32, 16, 'const message: string = window.innerWidth >= 600 ? "wide" : "narrow";'),
            (56, 16, "fn emit(msg: &str) -> Result<(), Error> { write!(out, \"{msg}\") }"),
            (80, 16, 'main  +  master  ~/src  0O 1Il  8B  && != === =>  [] {} ()  ##  @  %'),
            (147, 49, 'window  maximum  emit  a8g')]:
            draw(svg, engine, glyphs, sample, 153, y+offset, size/font["head"].unitsPerEm)
    dest = output / f"Code-{style}-{width}-{height}.svg"
    dest.write_text("".join(svg) + "</svg>")
    return dest


def operators(path, output, style):
    font = TTFont(path)
    engine = hb.Font(hb.Face(path.read_bytes()))
    svg, label = canvas()
    label(28, 38, f"TRANSIT CODE   /   {style.upper()}    ·    Operator study", 16)
    label(28, 86, "Follow text weight", 22)
    label(494, 86, "Hold operators at Medium 500", 22)
    for j, weight in enumerate([500, 600, 700]):
        y = 115 + 219*j
        loc = dict(wght=weight, wdth=100, XHGT=506, opsz=16)
        engine.set_variations(loc)
        glyphs = font.getGlyphSet(location=loc)
        held = font.getGlyphSet(location=dict(loc, wght=500))
        svg.append(f'<path d="M28 {y}H932" stroke="#344045"/>')
        for start in (28, 494):
            label(start, y+30, str(weight), 16)
            for dy, size, text in [(64, 16, 'const size = width >= 600 && left !== right;'),
                                   (91, 16, 'a + b == c  |  x === y  |  a -> b  |  x != y'),
                                   (147, 34, 'x === y   a !== b'),
                                   (194, 34, 'x + y   a -> b   x = y')]:
                draw(svg, engine, glyphs, text, start, y+dy, size/font["head"].unitsPerEm,
                     held if start == 494 else None)
    dest = output / f"Code-Operators-{style}.svg"
    dest.write_text("".join(svg) + "</svg>")
    return dest


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    pages = [page(args.source / f"DaikonicTransitCode{suffix}-VF.ttf", args.output, style, width, height)
             for width, height in [(100, 506), (94, 506), (108, 506), (100, 540)]
             for suffix, style in [("", "Upright"), ("-Italic", "Italic")]]
    studies = [operators(args.source / f"DaikonicTransitCode{suffix}-VF.ttf", args.output, style)
               for suffix, style in [("", "Upright"), ("-Italic", "Italic")]]
    render_pdf([*pages[:2], *studies, *pages[2:]], args.output / "Code-Weights.pdf")
    for path in [*pages[:2], studies[0]]:
        render(path, scale=1, pdf=False)



if __name__ == "__main__":
    main()
