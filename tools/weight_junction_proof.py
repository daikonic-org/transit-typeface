"""Compare matching weight instances from two stage_typography review outputs."""

from argparse import ArgumentParser
from functools import lru_cache
from html import escape
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

from render_svg import render, render_pdf


@lru_cache(None)
def face(root, family, italic):
    suffix = "-Italic" if italic else ""
    return TTFont(root / family.lower() / f"DaikonicTransit{family}{suffix}-VF.ttf")


def drawing(font, name, weight, width, axes):
    gs = font.getGlyphSet(location={"wght": weight, "wdth": width, **axes})
    if name == "comma":
        name = font.getBestCmap()[ord(",")]
    g, dx = gs[name]._getGlyphAndOffset()
    pen = SVGPathPen(gs)
    gs[name].draw(pen)
    return pen.getCommands(), [complex(x + dx, y) for x, y in g.coordinates]


def page(roots, rows, title, subtitle, target, axes):
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="1050">',
           '<rect width="1200" height="1050" fill="#f7f9f6"/>']

    def label(x, y, text, size=16, color="#124d51"):
        out.append(f'<text x="{x}" y="{y}" font-family="Helvetica" font-size="{size}" '
                   f'fill="{color}">{escape(text)}</text>')

    def path(d, center, x, y, scale):
        out.append(f'<path d="{d}" transform="translate({x-scale*center.real} '
                   f'{y+scale*center.imag}) scale({scale} {-scale})" fill="#112e34"/>')

    label(24, 42, title, 27)
    label(24, 72, subtitle, 16)
    for x, text in zip((196, 430, 664, 935), ("Before", "After", "Before  /  detail", "After  /  detail")):
        label(x, 110, text, 17)
    for row, (family, italic, name, weight, width, index) in enumerate(rows):
        y = 240 + row * 228
        out.append(f'<path d="M24 {y-112}H1176" stroke="#cadad6"/>')
        pair = [drawing(face(root, family, italic), name, weight, width, axes) for root in roots]
        p, q = [item[1] for item in pair]
        assert len(p) == len(q)
        if index is None:
            index = max(range(len(p)), key=lambda i: abs(p[i] - q[i]))
        focus = (p[index] + q[index]) / 2
        label(24, y-44, family, 19)
        label(24, y-14, name, 12 if len(name) > 12 else 18)
        if name == "a_i":
            label(24, y+71, "Unused outline", 14, "#a04824")
        label(24, y+17, str(weight) + (" Italic" if italic else " Upright"), 15)
        if family != "Sans":
            label(24, y+44, f"Width {width}%", 15)
        limits = [(min(axis), max(axis)) for axis in ([z.real for z in p+q], [z.imag for z in p+q])]
        (left, right), (bottom, top) = limits
        center = complex((left+right)/2, (bottom+top)/2)
        scale = min(206/(right-left), 191/(top-bottom))
        for col, (d, _) in enumerate(pair):
            path(d, center, 271+232*col, y, scale)
            x = 772 + 270*col
            clip = f"{target.stem}-{row}-{col}"
            out.append(f'<clipPath id="{clip}"><rect x="{x-125}" y="{y-97}" width="250" height="194"/>'
                       f'</clipPath><g clip-path="url(#{clip})"><rect width="1200" height="1050" fill="#e4eeeb"/>')
            path(d, focus, x, y, 2.1)
            out.append('</g>')
    target.write_text("".join(out) + "</svg>")
    return target


def proof(before, after, output):
    output.mkdir(parents=True, exist_ok=True)
    pages = []

    def add(rows, title, note, **axes):
        target = output / f"weight-{len(pages)+1:02}.svg"
        pages.append(page((before, after), rows, title, note, target, axes))

    add([("Sans", False, "AE", 600, 100, 18), ("System", False, "g", 600, 108, 4),
         ("Code", False, "K", 250, 108, 9), ("Code", False, "k", 250, 100, 9)],
        "Transit   /   Weight and junctions", "Matching axes in each pair. The details share the same crop and magnification.")
    # Matched locations from the original scaling audit. Preserve the width
    # and x-height cases as controls for the weight-only correction.
    for family, topic, cases in (
        ("System", "Width", (("ampersand", 600, 108, 26), ("A", 500, 108, 10),
                             ("X", 500, 108, 10), ("numbersign", 600, 108, 29))),
        ("System", "Weight", (("g", 600, 108, 4), ("comma", 250, 108, 1),
                              ("AE", 600, 108, 18), ("two", 250, 108, 1))),
        ("Code", "x-height", (("oslash", 500, 94, 10), ("x", 250, 100, 10),
                              ("y", 350, 108, 10), ("g.singleStorey", 500, 108, 24))),
        ("Code", "Weight", (("K", 250, 108, 9), ("k", 250, 108, 9),
                            ("a_i", 250, 108, 52), ("y", 250, 108, 9))),
    ):
        axis = "opsz" if family == "System" else "XHGT"
        maximum = next(a.maxValue for a in face(before, family, False)["fvar"].axes if a.axisTag == axis)
        add([(family, False, *case) for case in cases], f"Scaling review   /   {family}   /   {topic}",
            f"Original sample locations with {axis} at {maximum:g}. Only the weight correction differs.",
            **{axis: maximum})
    for family, glyphs in (("Sans", ["AE", "A", "W.ss01", "Q"]),
                           ("System", ["AE", "g", "ampersand", "Q"]),
                           ("Code", ["K", "k", "x", "Q"])):
        for italic in (False, True):
            font = face(after, family, italic)
            weights = sorted({int(i.coordinates["wght"]) for i in font["fvar"].instances}
                             | {250, 300, 350, 400, 500})
            for width in ([100] if family == "Sans" else [100, 94, 108]):
                for weight in weights:
                    rows = []
                    for n in glyphs:
                        index = {"AE": 18, "K": 9, "k": 9, "Q": 27, "ampersand": 26}.get(n)
                        if family == "System" and not italic and n == "g":
                            index = 4
                        rows.append((family, italic, n, weight, width, index))
                    add(rows, f"Transit {family}   /   {weight}" + (" Italic" if italic else " Upright"),
                        "Regular is the reference for this weight series. Optical size and x-height stay at their defaults.")
    render_pdf(pages, output / "Weight junctions.pdf")
    render(pages[0], scale=1, pdf=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for arg in ("before", "after", "output"):
        parser.add_argument(arg, type=Path)
    proof(**vars(parser.parse_args()))
