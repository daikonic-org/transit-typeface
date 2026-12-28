"""Compare isolated crossbar motion with hook clearance in the x-height trial."""

import json
from argparse import ArgumentParser
from itertools import product
from pathlib import Path

from hybrid_height_trial import BLUE, Hybrid, split_bar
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
    run,
    text,
)


class Trial(Hybrid):
    def transform(self, name):
        native, old, _, hybrid = super().transform(name)
        if name != "f":
            return native, hybrid, hybrid
        _, top, bottom, room = split_bar(old)
        self.report = {"thickness": top - bottom, "room": room, "shift": self.delta}
        return native, old, hybrid


def page(pdf, family, cases, w, width):
    pdf.setFillColor(HexColor("#fbfaf5"))
    pdf.rect(0, 0, 1200, 870, stroke=0, fill=1)
    text(pdf, 40, 815, f"Transit {family}    /    Crossbar travel", 28)
    text(
        pdf,
        40,
        777,
        f"Weight {w}     Width {width}%     x-height {cases[0].base} to {cases[0].target}     /     "
        + "Code 1.6.0 axis",
        16,
    )
    for j, c in enumerate(cases):
        x = 45 + j * 574
        d = c.report
        text(
            pdf,
            x,
            722,
            ("Italic" if j else "Upright") + f"     /     {d['thickness']} unit bar",
            18,
        )
        for i, (label, color) in enumerate(
            (
                (f"Native   {c.base}", BLUE),
                ("Fixed bar", RED),
                (f"Moving bar   {c.delta:+d}", GREEN),
            )
        ):
            y = 520 - i * 216
            text(pdf, x, y + 162, label, 15, color)
            for guide in (0, c.target if i else c.base):
                pdf.setStrokeColor(HexColor("#c3d6d1"))
                pdf.line(x, y + 0.181 * guide, x + 525, y + 0.181 * guide)
            run(pdf, c, "oft", x, y, 181, i, INK)
            run(pdf, c, "soft left", x + 337, y + 40, 34, i, INK)
    text(
        pdf,
        45,
        20,
        "Guides show baseline and target x-height. Both target rows use identical surrounding letters.",
        13,
    )
    pdf.showPage()


def build(out):
    out.mkdir(exist_ok=True, parents=True)
    pdf = Canvas(str(out / "Crossbar.pdf"), pagesize=(1200, 870))
    quick = Canvas(str(out / "Overview.pdf"), pagesize=(1200, 870))
    data = []
    family = "Code"
    paths = sorted(
        (ROOT / family.lower() / "VF").glob("*.ttf"),
        key=lambda p: "Italic" in p.name,
    )
    for width in WIDTHS:
        cases = [Trial(p, width) for p in paths]
        for w, h in product(SIZES, HEIGHTS):
            if w > max(cases[0].weights):
                continue
            for j, c in enumerate(cases):
                c.select(w, h)
                c.forms("f")
                data.append(
                    dict(
                        family=family,
                        italic=bool(j),
                        weight=w,
                        width=width,
                        height=c.target,
                        **c.report,
                    )
                )
            page(pdf, family, cases, w, width)
            if width == 100 and w == 400:
                page(quick, family, cases, w, width)
    pdf.save()
    quick.save()
    (out / "audit.json").write_text(json.dumps(data, indent=2))
    print(len(data))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
