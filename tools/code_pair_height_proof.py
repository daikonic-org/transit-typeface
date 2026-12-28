"""Proof Code crossbar placement and preview optional continuous bars."""

from argparse import ArgumentParser
from copy import deepcopy
from itertools import product
from pathlib import Path

from hybrid_height_trial import BAR_FORMS, PAIRS, Hybrid, split_bar
from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas
from rmx_height_trial import (
    GREEN,
    HEIGHTS,
    INK,
    RED,
    ROOT,
    SIZES,
    WIDTHS,
    Pen,
    inspect,
    run,
    shape,
    text,
)


def expand(case, name, pair):
    # Only the comparison drawing needs a flattened copy.
    letter = PAIRS[name]
    source = case.forms(letter)[3]
    g = deepcopy(source)
    g.coordinates, g.endPtsOfContours, g.flags = pair.getCoordinates({letter: source})
    g.numberOfContours = len(g.endPtsOfContours)
    return g


def connect(g):
    joined = deepcopy(g)
    left, right = (split_bar(g, i) for i in range(2))
    for y in left[1:3]:

        def edge(bar, choose, y=y):
            return choose(
                (g.coordinates[i][0], i) for i in bar[0] if g.coordinates[i][1] == y
            )

        x, a = edge(left, max)
        u, b = edge(right, min)
        assert x < u
        joined.coordinates[a] = joined.coordinates[b] = ((x + u) // 2, y)
    return joined


class Preview(Hybrid):
    def transform(self, name):
        forms = super().transform(name)
        new = forms[-1]
        return *forms, connect(expand(self, name, new)) if name in PAIRS else new


def verify(c):
    assert [r[0] for r in shape(c.engine, "fi fl ff tt", {}) if r[0] != "space"] == [
        "f",
        "i",
        "f",
        "l",
        "f_f",
        "t_t",
    ]
    for n in sorted(BAR_FORMS | PAIRS.keys()):
        original, _, _, g, joined = c.forms(n)
        count = 1
        if n in PAIRS:
            count = 2
            letter = PAIRS[n]
            cell = c.shipped[letter].width
            assert c.shipped[n].width == 2 * cell
            assert [part.getComponentInfo() for part in g.components] == [
                (letter, (1, 0, 0, 1, x, 0)) for x in (0, round(cell))
            ]
            g = expand(c, n, g)
        assert inspect(g) == inspect(original), (n, c.loc, c.target)
        for i in range(count):
            _, top, bottom, _ = split_bar(g, i)
            _, a, b, _ = split_bar(original, i)
            assert top == c.target and top - bottom == a - b
        if count == 2:
            assert inspect(joined) == (1, 0), (n, inspect(joined))
        if n == "fi":
            assert (
                max(y for x, y in g.coordinates[g.endPtsOfContours[0] + 1 :])
                == c.target
            )


def page(pdf, cases, w, width):
    pdf.setFillColor(HexColor("#fbfaf5"))
    pdf.rect(0, 0, 1280, 930, stroke=0, fill=1)
    text(pdf, 45, 875, "Transit Code    /    Crossbars", 30)
    text(
        pdf,
        784,
        877,
        f"Weight {w}      Width {width}%      X-height {cases[0].target}",
        18,
    )
    for j, c in enumerate(cases):
        x = 45 + j * 615
        text(pdf, x, 825, "Italic" if j else "Upright", 19)
        for index, label, y, col in [
            (1, "Released", 685, RED),
            (3, "Hybrid   /   Base components", 475, GREEN),
            (4, "Preview only   /   Connected", 265, GREEN),
        ]:
            text(pdf, x, y + 95, label, 15, col)
            for h in (0, c.target):
                pdf.setStrokeColor(HexColor("#dddcd4"))
                pdf.line(x, y + h * 0.078, x + 565, y + h * 0.078)
            run(pdf, c, "fi fl ff tt", x, y, 78, index, INK)
            run(pdf, c, "offset  buffer  letter  setting", x, y - 42, 28, index, INK)
            run(
                pdf,
                c,
                "const diff = filter(flatten(buffer))",
                x,
                y - 71,
                19,
                index,
                INK,
            )
        text(
            pdf, x, 139, "Direct glyphs     fi    fl     /     Released and hybrid", 15
        )
        for i, index in enumerate((1, 3)):
            for k, n in enumerate(("fi", "fl")):
                pdf.saveState()
                pdf.translate(x + 275 * i + 115 * k, 43)
                pdf.scale(0.096, 0.096)
                path = pdf.beginPath()
                c.forms(n)[index].draw(Pen(path), None)
                pdf.setFillColor(HexColor(RED if i == 0 else GREEN))
                pdf.drawPath(path, stroke=0, fill=1, fillMode=1)
                pdf.restoreState()
    pdf.showPage()


def build(out):
    out.mkdir(exist_ok=True, parents=True)
    full, short = (
        Canvas(str(out / f"{name}.pdf"), pagesize=(1280, 930))
        for name in ("Pairs", "Overview")
    )
    paths = sorted((ROOT / "code/VF").glob("*.ttf"), key=lambda p: "Italic" in p.name)
    for width in WIDTHS:
        cases = [Preview(p, width) for p in paths]
        for w, h in product(SIZES, (*HEIGHTS, 506)):
            if w > max(cases[0].weights):
                continue
            for c in cases:
                c.select(w, h)
                verify(c)
            page(full, cases, w, width)
            if width == 100 and w == 400:
                page(short, cases, w, width)
    full.save()
    short.save()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
