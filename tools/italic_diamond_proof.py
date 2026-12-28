"""Compare centered tittle and punctuation transforms in the italic review fonts."""

from argparse import ArgumentParser
from functools import lru_cache
from math import cos, radians, sin, tan
from pathlib import Path

import uharfbuzz as hb
from audit import shape_from_glyphs
from check_code_rebuild import shape
from fontTools.pens.svgPathPen import SVGPathPen
from render_svg import render_pdf
from weight_junction_proof import face


def diamond(points, angle, mode):
    # Recover the unsheared diamond from its two diagonals. The side
    # vertices stay level in both the upright and sheared sources.
    top = max(points, key=lambda p: p[1])
    bottom = min(points, key=lambda p: p[1])
    left = min(points)
    right = max(points)
    if len({top, bottom, left, right}) != 4 or left[1] != right[1]:
        return None
    cx = sum(x for x, y in points) / 4
    cy = sum(y for x, y in points) / 4
    slope = (top[0] - bottom[0]) / (top[1] - bottom[1])

    def transform(x, y):
        y -= cy
        x = x - cx - slope * y
        if mode == "Slanted":
            x += tan(angle) * y
        if mode == "Rotated":
            x, y = cos(angle) * x + sin(angle) * y, cos(angle) * y - sin(angle) * x
        return cx + x, cy + y

    return [transform(*pt) for pt in points]


def page(root, family, weight, out):
    font = face(root, family, True)
    location = {"wght": weight}
    angle = radians(-font["post"].italicAngle)
    gs = font.getGlyphSet(location=location)
    engine = hb.Font(hb.Face(Path(font.reader.file.name).read_bytes()))
    engine.set_variations(location)
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1460" height="1120"><rect width="1460" height="1120" fill="#f8faf7"/>'
    ]

    def label(x, y, t, size=20, ink="#164b50"):
        svg.append(
            f'<text x="{x}" y="{y}" font-family="Helvetica" font-size="{size}" fill="{ink}">{t}</text>'
        )

    @lru_cache(None)
    def drawing(n, mode):
        pen = SVGPathPen(None)
        for c in shape_from_glyphs(gs, n).contours:
            pts = list(c.points)
            alt = (
                diamond(pts, angle, mode)
                if mode != "Current" and len(pts) == 4
                else None
            )
            if alt:
                pen.moveTo(alt[0])
                for pt in alt[1:]:
                    pen.lineTo(pt)
                pen.closePath()
            else:
                c.draw(pen)
        return pen.getCommands()

    def line(x, y, size, text, mode):
        sc = size / font["head"].unitsPerEm
        for n, _, advance, _, dx, dy in shape(engine, text, {}):
            svg.append(
                f'<path fill="#102d34" transform="translate({x + sc * dx} {y - sc * dy}) scale({sc} {-sc})" d="{drawing(n, mode)}"/>'
            )
            x += advance * sc
        assert x < 1448, (text, x)

    label(40, 58, f"Transit {family}   /   Italic diamonds", 35)
    label(1094, 55, f"Weight {weight}      Width 100%", 23)
    label(
        40,
        99,
        "Matched centers and ink area     /     Rotation tips the top vertex to the right. Slant keeps the side vertices level.",
        20,
    )
    for i, (mode, desc) in enumerate(
        [
            ("Current", "Trial font"),
            ("Upright", "0°"),
            ("Rotated", "9° clockwise"),
            ("Slanted", "9° shear"),
        ]
    ):
        y = 129 + i * 244
        svg.append(f'<path d="M40 {y}H1420" stroke="#c1d5d1"/>')
        label(40, y + 85, mode, 26)
        label(40, y + 120, desc, 19)
        line(247, y + 165, 194, "ij", mode)
        line(552, y + 128, 94, "join.  : ; ! ?", mode)
        text = (
            "if (item.id) join(list);"
            if family == "Code"
            else "A quiet journey. Is it time?"
        )
        line(555, y + 199, 42, text, mode)
    target = out / f"{family}-{weight}.svg"
    target.write_text("".join(svg) + "</svg>")
    return target


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for arg in ("sans", "companions", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    pages = [
        page(args.sans if f == "Sans" else args.companions, f, w, args.output)
        for w in (400, 350, 250, 300, 500, 600)
        for f in ("Sans", "System", "Code")
        if w <= 500 or f != "Code"
    ]
    render_pdf(pages, args.output / "Italic diamonds.pdf")
