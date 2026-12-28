"""Compare Code's double-storey g, a Boolean union, and a counter-height trial."""

from argparse import ArgumentParser
from pathlib import Path

from audit import pathops, shape_from_glyphs, spans
from rmx_height_trial import (
    INK,
    Canvas,
    HexColor,
    Pen,
    TTFont,
    TTGlyphPen,
    drawing,
    product,
)


def outline(gs, name, glyph=None):
    path = pathops.Path()
    if glyph is None:
        gs[name].draw(path.getPen(gs))
    else:
        glyph.draw(path.getPen(gs), gs.font["glyf"])
    return path


def trial(native, gs):
    # Keep the current exterior and restore the original stroke depths at
    # the two extrema of the counter. Interpolate the controls with the curve.
    src, dst = (drawing(s, "g.upper") for s in (native, gs))

    def limits(g):
        ys = [y for _, y in g.coordinates]
        return min(ys), max(ys)

    low, high = limits(src)
    bottom, top = limits(dst)
    inner = range(src.endPtsOfContours[0] + 1, len(src.coordinates))
    a, b = (
        min(src.coordinates[i][1] for i in inner),
        max(src.coordinates[i][1] for i in inner),
    )
    for i in inner:
        x, y = src.coordinates[i]
        dst.coordinates[i] = (
            x,
            round(
                y + bottom - low + (y - a) / (b - a) * ((top - high) - (bottom - low))
            ),
        )
    return outline(gs, "g.upper", dst)


def show(pdf, path, x, y, scale, color=INK):
    pdf.saveState()
    pdf.translate(x, y)
    pdf.scale(scale, scale)
    pdf.setFillColor(HexColor(color))
    p = pdf.beginPath()
    path.draw(Pen(p))
    pdf.drawPath(p, stroke=0, fill=1, fillMode=1)
    pdf.restoreState()


def review(font, target):
    pdf = Canvas(str(target), pagesize=(830, 960))
    pdf.setTitle("Transit Code / Double-storey g")

    def label(x, y, s, size=12):
        pdf.setFillColor(HexColor(INK))
        pdf.setFont("Helvetica", size)
        pdf.drawString(x, y, s)

    for width, height in product((100, 94, 108), (570, 506, 540, 480)):
        label(28, 918, "Transit Code   /   Double-storey g", 24)
        label(
            28,
            892,
            f"Width {width}%    /    X-height {height}    /    Upper bowl measurements in design units",
        )
        for i, title in enumerate(("Current", "PathOps union", "Counter trial")):
            label(115 + 155 * i, 850, title, 15)
        label(582, 850, "Trial in context", 15)
        for row, w in enumerate((250, 300, 350, 400, 500)):
            loc = {"wght": w, "wdth": width}
            native = font.getGlyphSet(location=loc)
            gs = font.getGlyphSet(location=dict(**loc, XHGT=height))
            upper, lower = (outline(gs, "g." + n) for n in ("upper", "lower"))
            union = pathops.op(upper, lower, pathops.PathOp.UNION, clockwise=True)
            current = shape_from_glyphs(gs, "g")
            assert abs(current.area - union.area) < 1
            pen = TTGlyphPen(None)
            union.draw(pen)
            alt = trial(native, gs)
            candidate = pathops.op(alt, lower, pathops.PathOp.UNION, clockwise=True)
            assert len(list(candidate.contours)) == 3
            y = 740 - row * 151
            label(28, y, str(w), 16)
            pdf.setStrokeColor(HexColor("#d4dedd"))
            pdf.line(28, y + 94, 800, y + 94)
            for i, path in enumerate((outline(gs, "g"), union, candidate)):
                x = 115 + 155 * i
                show(pdf, path, x, y, 0.145)
                bars = spans(alt if i == 2 else upper, gs["g"].width / 2, 0)
                label(
                    x,
                    y - 50,
                    "   /   ".join(str(round(b - a)) for a, b in reversed(bars)),
                    11,
                )
            label(337, y - 50, f"{len(pen.glyph().coordinates)} points", 10)
            for j, n in enumerate("gauge"):
                show(
                    pdf,
                    candidate if n == "g" else outline(gs, n),
                    582 + j * gs["g"].width * 0.064,
                    y,
                    0.064,
                )
        label(
            28,
            38,
            "Below each g     Top / bottom stroke of the upper bowl at cell center.    Point counts include both counters.",
            11,
        )
        pdf.showPage()
    pdf.save()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    parser.add_argument("pdf", type=Path)
    args = parser.parse_args()
    with TTFont(args.font) as font:
        review(font, args.pdf)
