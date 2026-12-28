"""Proof the component trial at matching locations against its source fonts."""

from argparse import ArgumentParser
from itertools import product
from pathlib import Path
from string import ascii_lowercase, ascii_uppercase

from audit import shape_from_glyphs
from component_trial import LETTERS
from fontTools.pens.svgPathPen import SVGPathPen
from render_svg import render, render_pdf
from weight_junction_proof import face


def proof(
    source, trial, output, *, rmx=False, alphabet=False, terminals=False, sans=False
):
    title = "RMX width trial" if rmx else "Component trial"
    output.mkdir(parents=True, exist_ok=True)
    pages = []
    groups = [LETTERS]
    if alphabet:
        title = "RMX terminals" if terminals else "RMX alphabet"
        groups = [
            case[i : i + 13]
            for case in (ascii_uppercase, ascii_lowercase)
            for i in (0, 13)
        ]
    families = ("System", "Code") if alphabet else ("System", "Code", "Sans")
    if sans:
        title = "RMX width" if rmx else "Terminal preservation"
        families = ("Sans",)
    for family in families:
        if alphabet:
            pages = []
        weights = [400, 250, 300, 350, 500]
        if family != "Code":
            weights.append(600)
        widths = [108, 100, 94] if family != "Sans" or (sans and rmx) else [100]
        for width in widths:
            for weight, letters in product(weights, groups):
                page_width = 1600 + 153 * (len(letters) - len(LETTERS))
                out = [
                    f'<svg xmlns="http://www.w3.org/2000/svg" width="{page_width}" height="1170">',
                    f'<rect width="{page_width}" height="1170" fill="#fafbf8"/>',
                ]

                def text(x, y, t, size=19, color="#184b51", out=out):
                    out.append(
                        f'<text x="{x}" y="{y}" font-family="Helvetica" font-size="{size}" fill="{color}">{t}</text>'
                    )

                def draw(p, x, y, scale, color, out=out):
                    pen = SVGPathPen(None)
                    p.draw(pen)
                    out.append(
                        f'<path transform="translate({x} {y}) scale({scale} {-scale})" d="{pen.getCommands()}" fill="{color}"/>'
                    )

                text(36, 54, "Transit " + family + "   /   " + title, 32)
                text(
                    768,
                    52,
                    f"Weight {weight}"
                    + (f"     Width {width}%" if len(widths) > 1 else ""),
                    23,
                )
                text(page_width - 380, 50, "−  Removed", 21, "#bf4615")
                text(page_width - 198, 50, "+  Added", 21, "#007d72")
                if alphabet:
                    text(1250, 52, f"{letters[0]} – {letters[-1]}", 23)
                for index, italic in enumerate((False, True)):
                    top = 92 + index * 510
                    text(34, top + 33, "Italic" if italic else "Upright", 22)
                    for row, label in enumerate(
                        (
                            "Normal 100%"
                            if sans and rmx
                            else "Before"
                            if sans
                            else "RMX"
                            if terminals
                            else "Current"
                            if rmx
                            else "Before",
                            f"RMX {width}%"
                            if sans and rmx
                            else "Repaired"
                            if terminals
                            else "RMX"
                            if rmx
                            else "Components",
                            "Difference",
                        )
                    ):
                        text(34, top + 136 + row * 154, label, 17)
                    a, b = [
                        face(root, family, italic).getGlyphSet(
                            location={"wdth": width, "wght": weight}
                        )
                        for root in (source, trial)
                    ]
                    for col, char in enumerate(letters):
                        name = face(source, family, italic).getBestCmap()[ord(char)]
                        p, q = [shape_from_glyphs(gs, name) for gs in (a, b)]
                        cx = 244 + col * 153
                        text(cx - 8, top + 32, char)
                        out.append(
                            f'<path d="M{cx - 77} {top + 46}v444" stroke="#dde6e3"/>'
                        )
                        left = min(p.bounds[0], q.bounds[0])
                        right = max(p.bounds[2], q.bounds[2])
                        scale = min(0.134 if alphabet else 0.158, 139 / (right - left))
                        x = cx - (left + right) * scale / 2
                        for row, s in enumerate((p, q)):
                            draw(s, x, top + 166 + 154 * row, scale, "#102c33")
                        y = top + 474
                        draw(p, x, y, scale, "#dce5e2")
                        if list(p) == list(q):
                            continue
                        key = f"d{len(pages)}-{index}-{col}"
                        pen = SVGPathPen(None)
                        p.draw(pen)
                        q.draw(pen)
                        out.append(
                            f'<clipPath id="{key}"><path transform="translate({x} {y}) scale({scale} {-scale})" clip-rule="evenodd" d="{pen.getCommands()}"/></clipPath><g clip-path="url(#{key})">'
                        )
                        draw(p, x, y, scale, "#bf4615")
                        draw(q, x, y, scale, "#007d72")
                        out.append("</g>")
                text(
                    35,
                    1143,
                    (
                        "Normal width against RMX   /   Terminal preservation on both"
                        if sans and rmx
                        else "No width axis   /   Unchanged reference"
                        if family == "Sans"
                        else "Same RMX widths and advances   /   Terminal preservation"
                        if terminals
                        else "Same components and advances   /   Width compensation only"
                    )
                    if rmx
                    else "Same advances   /   Terminal preservation"
                    if sans
                    else "System ø takes the bowl and advance of o."
                    if family == "System"
                    else "Original advances retained.",
                    17,
                )
                text(
                    page_width - 568,
                    1143,
                    "Matched origins   /   Weight and width"
                    if sans and rmx
                    else "Matched origins   /   Weight axis"
                    if sans
                    else "Matched origins   /   Default optical size and x-height",
                    17,
                )
                case_name = "lower" if letters.islower() else "upper"
                suffix = f"-{case_name}-{letters[0]}-{letters[-1]}" if alphabet else ""
                page = output / f"{family}-{weight}-{width}{suffix}.svg"
                page.write_text("".join(out) + "</svg>")
                pages.append(page)
                if not sans and width == widths[0] and weight == 400:
                    render(page, scale=1, pdf=False)
        if alphabet:
            render_pdf(pages, output / f"{title} {family}.pdf")
    if not alphabet:
        render_pdf(pages, output / (title + ".pdf"))
    if not rmx and not terminals:
        detail(source, trial, output)


def detail(source, trial, output):
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1170" height="900"><rect width="1170" height="900" fill="#fafbf8"/>'
    ]

    def label(x, y, t, size=18, color="#184b51"):
        out.append(
            f'<text x="{x}" y="{y}" font-family="Helvetica" font-size="{size}" fill="{color}">{t}</text>'
        )

    label(32, 51, "Capital Q    /    Regular", 29)
    label(208, 101, "Before")
    label(480, 101, "O + tail")
    label(707, 101, "Crossing")
    label(846, 101, "Before", 18, "#bf4615")
    label(946, 101, "Components", 18, "#007d72")
    for i, family in enumerate(("Sans", "System", "Code")):
        top = 123 + i * 250
        label(30, top + 88, family, 21)
        label(30, top + 117, "Normal" if i == 0 else "Wide 108%", 16)
        out.append(f'<path d="M28 {top}H1140" stroke="#c8d8d4"/>')
        a, b = [
            face(root, family, False).getGlyphSet(location={"wdth": 108, "wght": 400})
            for root in (source, trial)
        ]
        p, q = [shape_from_glyphs(gs, "Q") for gs in (a, b)]
        x0, _, x1, _ = p.bounds
        cx = (x0 + x1) / 2
        glyph, dx = a["Q"]._getGlyphAndOffset()
        xx, yy = glyph.coordinates[27]
        out.append(
            f'<clipPath id="zoom{i}"><rect x="700" y="{top + 11}" width="437" height="228"/></clipPath>'
        )
        for j, shape in enumerate((p, q)):
            pen = SVGPathPen(None)
            shape.draw(pen)
            path = pen.getCommands()
            color = ["#bf4615", "#007d72"][j]
            out.append(
                f'<path d="{path}" transform="translate({243 + 268 * j - cx * 0.28} {top + 220}) scale(.28 -.28)" fill="#102c33"/>'
            )
            out.append(
                f'<g clip-path="url(#zoom{i})"><path d="{path}" transform="translate({830 - (xx + dx) * 0.91} {top + 73 + yy * 0.91}) scale(0.91 -0.91)" fill="{color}" fill-opacity=".07" stroke="{color}" stroke-width="1.6"/></g>'
            )
    file = output / "Q comparison.svg"
    file.write_text("".join(out) + "</svg>")
    render(file, scale=1)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for key in ("source", "trial", "output"):
        parser.add_argument(key, type=Path)
    proof(**vars(parser.parse_args()))
