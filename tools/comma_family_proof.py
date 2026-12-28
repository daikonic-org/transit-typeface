"""Proof the encoded comma, semicolon and curved quotes in all review faces."""

from argparse import ArgumentParser
from pathlib import Path

import uharfbuzz as hb
from check_code_rebuild import shape
from code_comma import approved_comma
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from render_svg import render, render_pdf
from system_italic import designspace
from weight_junction_proof import face


def proof(root, dest):
    dest.mkdir(parents=True, exist_ok=True)
    pages = []
    for family in ("Sans", "System", "Code"):
        for italic in (False, True):
            font = face(root, family, italic)
            engine = hb.Font(hb.Face(Path(font.reader.file.name).read_bytes()))
            for loc in designspace(font)[0]:
                engine.set_variations(loc)
                assert [i[0] for i in shape(engine, ",;", {})] == ["comma", "semicolon"]
                gs = font.getGlyphSet(location=loc)
                assert list(gs["comma"]._getGlyphAndOffset()[0].flags) == list(
                    approved_comma().flags
                )
                assert (
                    gs["semicolon"]._getGlyphAndOffset()[0].components[0].glyphName
                    == "comma"
                )
    for width in (100, 94, 108):
        for weight in (400, 250, 300, 350, 500, 600):
            out = [
                '<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="740"><rect width="1120" height="740" fill="#f8f9f6"/>'
            ]

            def text(x, y, s, size=17):
                out.append(
                    f'<text x="{x}" y="{y}" fill="#18545a" font-size="{size}" font-family="Helvetica">{s}</text>'
                )

            text(28, 48, "Transit   /   Commas and quotes", 27)
            text(760, 47, f"Weight {weight}   ·   System and Code {width}%")
            for row, family in enumerate(("Sans", "System", "Code")):
                y = 223 + row * 208
                text(26, y - 45, family, 22)
                if weight == 600 and family == "Code":
                    text(164, y - 45, "Code ends at 500")
                    continue
                for col, italic in enumerate((False, True)):
                    x = 168 + 475 * col
                    if not row:
                        text(x, 92, "Italic" if italic else "Upright")
                    font = face(root, family, italic)
                    gs = font.getGlyphSet(location={"wght": weight, "wdth": width})
                    out.append(f'<path d="M{x - 12} {y}h440" stroke="#becfc9"/>')
                    for char, offset in zip(",;‘’“”", [12, 78, 139, 202, 284, 383]):
                        name = font.getBestCmap()[ord(char)]
                        p = SVGPathPen(gs)
                        gs[name].draw(p)
                        b = BoundsPen(gs)
                        gs[name].draw(b)
                        s = 164 / font["head"].unitsPerEm
                        out.append(
                            f'<path d="{p.getCommands()}" fill="#112e34" transform="translate({x + offset - s * (b.bounds[0] + b.bounds[2]) / 2} {y}) scale({s} {-s})"/>'
                        )
            file = dest / f"commas-{width}-{weight}.svg"
            file.write_text("".join(out) + "</svg>")
            pages.append(file)
    render_pdf(pages, dest / "Commas and quotes.pdf")
    render(pages[0], scale=1, pdf=False)
    (dest / "Commas and quotes.png").write_bytes(
        pages[0].with_suffix(".png").read_bytes()
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    proof(args.root, args.output)
