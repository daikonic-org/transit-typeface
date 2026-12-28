"""Compare detached contour fragments before and after width compensation."""

import json
from argparse import ArgumentParser
from collections import defaultdict
from itertools import product
from math import dist
from pathlib import Path
from string import ascii_letters

from audit import shape_from_glyphs
from component_trial import review_locations
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from render_svg import render, render_pdf
from weight_junction_proof import face

MAX_AREA = 100


def fragments(gs, n):
    return sorted(
        [
            (c.area, *c.bounds)
            for c in shape_from_glyphs(gs, n).contours
            if c.area < MAX_AREA
        ],
        reverse=True,
    )


def scan(roots, sans=False):
    families = ("Sans",) if sans else ("System", "Code")
    for family, italic in product(families, (False, True)):
        fonts = [face(root, family, italic) for root in roots]
        locations = review_locations(fonts[0])
        if sans:
            weights = [loc["wght"] for loc in locations]
            locations = (
                {"wght": w} for w in range(int(min(weights)), int(max(weights)) + 1)
            )
        for loc in locations:
            sets = [f.getGlyphSet(location=loc) for f in fonts]
            for n in ascii_letters:
                pair = [fragments(gs, n) for gs in sets]
                if any(pair):
                    yield family, italic, n, loc, *pair


def category(row):
    return "Both" if row[-1] and row[-2] else "RMX only" if row[-1] else "Before only"


def examples(rows):
    groups = defaultdict(list)
    for row in rows:
        family, it, n = row[:3]
        groups[family, it, n, category(row)].append(row)
    for width in (94, 100, 108) if any(r[0] == "System" for r in rows) else ():
        yield next(
            r
            for r in rows
            if tuple(r[:3]) == ("System", False, "j")
            and r[3]["wght"] == 350
            and r[3]["wdth"] == width
            and 15 < r[3]["opsz"] < 16
        )
    for key in sorted(groups, key=lambda k: (k[0] == "Code", k[2], k[1], k[3])):
        yield max(groups[key], key=lambda r: max(r[-1] + r[-2])[0])


def page(roots, row, index, out, terminals=False):
    family, it, n, loc, b, a = row
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="825"><rect width="1280" height="825" fill="#f7f8f5"/>'
    ]

    def label(x, y, t, size=20, color="#163640"):
        svg.append(
            f'<text x="{x}" y="{y}" font-family="Helvetica" font-size="{size}" fill="{color}">{t}</text>'
        )

    label(
        36, 51, f"Transit {family}   /   {'Italic' if it else 'Upright'}   /   {n}", 32
    )
    label(
        752,
        49,
        f"Weight {loc['wght']:g}"
        if family == "Sans"
        else f"Weight {loc['wght']:g}     Width {loc['wdth']:g}%     "
        + (
            f"Optical size {loc['opsz']:.2f}"
            if family == "System"
            else f"X-height {loc['XHGT']:g}"
        ),
    )
    label(
        36,
        94,
        (
            category(row).replace("RMX only", "After only")
            if terminals
            else category(row)
        )
        + "    /    Small contours at this setting",
        20,
        "#9c4120",
    )
    sets = [face(root, family, it).getGlyphSet(location=loc) for root in roots]
    _, x, y, u, v = max(b + a)
    focus = ((x + u) / 2, (y + v) / 2)
    records = []
    for gs in sets:
        rec = DecomposingRecordingPen(gs)
        gs[n].draw(rec)
        records.append(rec)

    def points(rec):
        return [args[-1] for op, args in rec.value if args and args[-1] is not None]

    ref = int(max(b + a) in a)
    anchors = points(records[ref])
    knot = min(range(len(anchors)), key=lambda i: dist(anchors[i], focus))
    centers = [
        tuple(t + f - z for t, f, z in zip(points(rec)[knot], focus, anchors[knot]))
        for rec in records
    ]
    span = max(1.5, max(u - x, v - y) * 4)
    scale = 398 / span
    for i, (gs, rec, small, (cx, cy)) in enumerate(zip(sets, records, (b, a), centers)):
        left = 36 + i * 620
        label(
            left,
            150,
            (
                [
                    "Before   /   Sans" if family == "Sans" else "Before   /   RMX",
                    "After   /   Preserved",
                ]
                if terminals
                else ["Before   /   Components", "After   /   RMX"]
            )[i],
            26,
        )
        label(
            left,
            186,
            (
                "Largest area  " + f"{small[0][0]:.5g} square units"
                if small
                else "No small contour"
            ),
            18,
        )
        pen = SVGPathPen(None)
        rec.replay(pen)
        path = pen.getCommands()
        bounds = BoundsPen(None)
        rec.replay(bounds)
        x0, y0, x1, y1 = bounds.bounds
        sc = min(148 / (x1 - x0), 370 / (y1 - y0))
        ox = left + 79 - sc * (x0 + x1) / 2
        oy = 416 + sc * (y0 + y1) / 2
        zx = left + 380
        zy = 419
        clip = f"crop{index}-{i}"
        svg.append(
            f'<path transform="translate({ox} {oy}) scale({sc} {-sc})" d="{path}" fill="#163640"/><circle cx="{ox + cx * sc}" cy="{oy - cy * sc}" r="13" fill="none" stroke="#df5524" stroke-width="3"/><clipPath id="{clip}"><rect x="{zx - 199}" y="220" width="398" height="398"/></clipPath><g clip-path="url(#{clip})"><rect x="{zx - 199}" y="220" width="398" height="398" fill="white"/><g transform="translate({zx} {zy}) scale({scale} {-scale}) translate({-cx} {-cy})"><path d="{path}" fill="#c8dfdb" stroke="#12373f" stroke-width="{1.6 / scale}"/>'
        )
        for contour in shape_from_glyphs(gs, n).contours:
            if contour.area < MAX_AREA:
                p = SVGPathPen(None)
                contour.draw(p)
                svg.append(
                    f'<path d="{p.getCommands()}" fill="#f26b35" fill-opacity=".88"/>'
                )
        svg.append("</g></g>")
        label(left + 181, 653, f"Field width   {span:.3g} design units", 17)
    label(
        36,
        715,
        "The dark line follows the stored outline. Orange marks small contours after resolving overlaps.",
        20,
    )
    label(
        36,
        754,
        "Both close-ups use the same scale and follow the corresponding point. The circles locate the detail.",
        18,
    )
    label(
        36,
        792,
        "Very small regions can be sensitive to rounding. Each label describes the whole glyph at this setting.",
        16,
    )
    label(1180, 792, f"{index:02d}", 17)
    path = out / f"detail-{index:02d}.svg"
    path.write_text("".join(svg) + "</svg>")
    return path


def details(roots, output, terminals=False, sans=False):
    output.mkdir(exist_ok=True, parents=True)
    rows = list(scan(roots, sans))
    (output / "audit.json").write_text(json.dumps(rows))
    pages = [
        page(roots, r, i, output, terminals) for i, r in enumerate(examples(rows), 1)
    ]
    render_pdf(
        pages,
        output
        / (
            "Sans terminal details.pdf"
            if sans
            else "RMX terminal details.pdf"
            if terminals
            else "RMX contour details.pdf"
        ),
    )
    for path in pages[:3] if not sans else ():
        render(path, scale=1, pdf=False)
    return rows


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for name in ("baseline", "trial", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    details((args.baseline, args.trial), args.output)
