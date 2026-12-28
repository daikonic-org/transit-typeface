"""Separate italic compensation from curve interpolation at the same x-height."""

import json
from argparse import ArgumentParser
from copy import deepcopy
from itertools import product
from math import atan2, degrees
from pathlib import Path
from string import ascii_lowercase

from fontTools.misc.roundTools import otRound
from fontTools.pens.ttGlyphPen import TTGlyphPen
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
    Comparison,
    Pen,
    drawing,
    inspect,
    ring,
    run,
    text,
)
from terminal_preservation import cuts, inward, repair

BLUE = "#3459a1"


def curves(glyph):
    """Exclude straight segments and their endpoints, including component joins."""
    start = 0
    for end in glyph.endPtsOfContours:
        for i in range(start, end + 1):
            if not glyph.flags[i] & 1 or not (
                glyph.flags[i - 1 if i > start else end] & 1
                or glyph.flags[i + 1 if i < end else start] & 1
            ):
                yield i
        start = end + 1


def bar_groups(g, height):
    """Opposing near-horizontal edges with overlapping runs inside the body."""
    edges = []
    start = 0
    for end in g.endPtsOfContours:
        for i in range(start, end + 1):
            j = start if i == end else i + 1
            if not g.flags[i] & g.flags[j] & 1:
                continue
            x, y = g.coordinates[i]
            u, v = g.coordinates[j]
            if (
                100 < min(y, v)
                and max(y, v) < height - 100
                and abs(u - x) > height / 4
                and abs(v - y) < abs(u - x) / 8
            ):
                edges.append((i, j, min(x, u), max(x, u), u - x, (y + v) / 2))
        start = end + 1
    for k, (i, j, l, r, d, h) in enumerate(edges):
        for a, b, left, right, direction, mid in edges[k + 1 :]:
            if (
                direction * d < 0
                and abs(mid - h) < height / 4
                and min(right, r) - max(left, l) > min(abs(direction), abs(d)) / 2
            ):
                yield i, j, a, b


def split_bar(glyph, contour=0):
    """Find the two arms by their shared horizontal edges on one contour."""
    points = glyph.coordinates
    start = glyph.endPtsOfContours[contour - 1] + 1 if contour else 0
    end = glyph.endPtsOfContours[contour]
    edges = {}
    for i in range(start, end + 1):
        y = points[i][1]
        j = i + 1 if i < end else start
        if glyph.flags[i] & glyph.flags[j] & 1 and points[j][1] == y:
            edges.setdefault(y, []).extend((i, j))
    bottom, top = sorted(y for y, ids in edges.items() if len(ids) == 4)
    bar = set(edges[top] + edges[bottom])
    hook = {i for i, (_, y) in enumerate(points) if y > top}
    joins = {
        j
        for i in edges[top]
        for j in (i - 1 if i > start else end, i + 1 if i < end else start)
        if j in hook
    }
    assert len(joins) == 2
    return bar, top, bottom, min(points[i][1] for i in joins) - top


BAR_FORMS = {"f", "fi", "fl"}
PAIRS = {"f_f": "f", "t_t": "t"}


def doubled(name, cell):
    pen = TTGlyphPen({name: None})
    for x in (0, cell):
        pen.addComponent(name, (1, 0, 0, 1, x, 0))
    return pen.glyph()


def move_bars(native, name, target, slant):
    result = deepcopy(native)
    indices, top, bottom, room = split_bar(native)
    dy = target - top
    assert dy < room, (name, room, dy)
    for i in indices:
        x, y = native.coordinates[i]
        result.coordinates[i] = otRound(x + slant * dy), y + dy
    assert split_bar(result)[1:3] == (target, bottom + dy)
    if name == "fi":
        # Keep the dotless i attached to the bar in the decomposed ligature.
        start = native.endPtsOfContours[0] + 1
        high = max(y for _, y in native.coordinates[start:])
        for i in range(start, len(native.coordinates)):
            x, y = native.coordinates[i]
            if y == high:
                result.coordinates[i] = otRound(x + slant * (target - y)), target
    return result


class Hybrid(Comparison):
    def uses_trial(self, name):
        return (
            self.code and (name in BAR_FORMS or name in PAIRS)
        ) or super().uses_trial(name)

    def transform(self, name):
        if self.code and name in PAIRS:
            letter = PAIRS[name]
            current = drawing(self.shipped, name)
            pair = doubled(letter, otRound(self.shipped[letter].width))
            return drawing(self.native, name), current, current, pair
        if self.code and name in BAR_FORMS:
            base = drawing(self.native, name)
            current = drawing(self.shipped, name)
            return (
                base,
                current,
                current,
                move_bars(base, name, self.target, self.slant),
            )
        base, current, rmx = super().transform(name)
        lean = deepcopy(current)
        for i, ((x, y), (_, v)) in enumerate(
            zip(base.coordinates, current.coordinates, strict=True)
        ):
            lean.coordinates[i] = otRound(x + self.slant * (v - y)), v
        candidate = deepcopy(lean)
        # The same 100-unit zones as height_factor. Fade RMX in and out
        # smoothly with zero derivative at both protected bands.
        for i in curves(base):
            x, y = base.coordinates[i]
            t = (y - 100) / (self.base - 200)
            if 0 < t < 1:
                fraction = (4 * t * (1 - t)) ** 2
                v = lean.coordinates[i][1]
                target = otRound(v + fraction * (rmx.coordinates[i][1] - v))
                candidate.coordinates[i] = (
                    otRound(x + self.slant * (target - y)),
                    target,
                )
        for group in bar_groups(base, self.base):
            dy = otRound(
                sum(lean.coordinates[i][1] - base.coordinates[i][1] for i in group)
                / len(group)
            )
            for i in group:
                x, y = base.coordinates[i]
                candidate.coordinates[i] = otRound(x + self.slant * dy), y + dy
        for sides in cuts(base):
            sign = inward(base.coordinates, sides) or inward(current.coordinates, sides)
            if sign:
                repair(candidate.coordinates, sides, sign, margin=1)
        if inspect(candidate) != inspect(base):
            for fallback in (lean, current):
                if inspect(fallback) == inspect(base):
                    self.repairs.append(name + ".fallback")
                    candidate = fallback
                    break
        return base, current, lean, candidate


def slope(g):
    (x, y), (u, v) = g.coordinates[:2]
    assert v > y
    return round(degrees(atan2(u - x, v - y)), 3)


def measure(case, location):
    counts = [0, 0]
    worst = [0, 0]
    changes = []
    for n in ascii_lowercase:
        forms = case.forms(n)
        expected = inspect(forms[0])
        for version, g in enumerate(forms[1:], 1):
            if inspect(g) != expected:
                changes.append((n, version, inspect(g)))
        for i in (0, 1):
            left, right = forms[i + 1 : i + 3]
            d = max(
                max(abs(x - u), abs(y - v))
                for (x, y), (u, v) in zip(
                    left.coordinates, right.coordinates, strict=True
                )
            )
            worst[i] = max(worst[i], d)
            counts[i] += int(d > 0)
    return {
        "location": location,
        "contours": changes,
        "changed": counts,
        "maximum": worst,
        "n_degrees": [slope(g) for g in case.forms("n")],
        "o_stroke": [round(ring(g), 3) for g in case.forms("o")],
        "donor_repairs": case.repairs,
    }


def page(pdf, family, cases, w, width):
    pdf.setFillColor(HexColor("#fbfaf5"))
    pdf.rect(0, 0, 1450, 1120, stroke=0, fill=1)
    text(
        pdf,
        48,
        1060,
        "TRANSIT   /   " + family.upper() + "    +    X-HEIGHT",
        17,
        GREEN,
    )
    text(pdf, 48, 1005, f"{cases[0].base} to {cases[0].target} units", 36)
    text(pdf, 885, 1012, f"Weight {w}      Width {width}%      Same target height", 19)
    for j, case in enumerate(cases):
        top = 942 - j * 448
        text(pdf, 48, top, ("ITALIC" if j else "UPRIGHT"), 16)
        labels = ["Code 1.6.0" if case.code else "Zone model", "Lean only", "Hybrid"]
        for i, (label, col) in enumerate(zip(labels, (RED, BLUE, GREEN)), 1):
            y = top - 68 - (i - 1) * 78
            text(pdf, 48, y + 8, label, 18, col)
            run(pdf, case, ascii_lowercase, 193, y, 64, i, INK, 620)
        for i, (label, col) in enumerate(zip(labels, (RED, BLUE, GREEN)), 1):
            x = 48 + (i - 1) * 458
            text(pdf, x, top - 278, label, 16, col)
            for line, y, size in [
                ("night shift", top - 346, 54),
                (
                    "const height = n" if case.code else "going to the city",
                    top - 397,
                    31,
                ),
            ]:
                run(pdf, case, line, x, y, size, i, INK)
    text(
        pdf,
        48,
        32,
        "The proportional baseline models Code’s zone rule. Lean only changes italic placement. Hybrid also adjusts interior curves and preserves paired crossbar edges.",
        15,
    )
    pdf.showPage()


def overlay(pdf, family, cases):
    pdf.setFillColor(HexColor("#fbfaf5"))
    pdf.rect(0, 0, 1450, 1120, stroke=0, fill=1)
    text(
        pdf,
        45,
        1060,
        "TRANSIT   /   "
        + family.upper()
        + "     REGULAR   100%    /    "
        + str(cases[0].target)
        + " UNITS",
        18,
    )
    for j, (case, letters, indices, cols) in enumerate(
        (
            (cases[1], "njto", (1, 2), (RED, BLUE)),
            (cases[0], "esgm", (2, 3), (BLUE, GREEN)),
        )
    ):
        top = 995 - 490 * j
        text(pdf, 45, top, ["Italic lean", "Curves and crossbars"][j], 28)
        for k, col in enumerate(cols):
            text(
                pdf,
                45 + 230 * k,
                top - 40,
                (
                    [("Code 1.6.0" if case.code else "Zone model"), "Lean only"]
                    if j == 0
                    else ["Code 1.6.0" if case.code else "Zone model", "Hybrid"]
                )[k],
                19,
                col,
            )
        for col, n in enumerate(letters):
            x = 52 + 345 * col
            y = top - 337
            scale = min(0.35, 320 / case.shipped[n].width)
            for h in (0, case.target):
                pdf.setStrokeColor(HexColor("#d3d5cd"))
                pdf.setLineWidth(0.65)
                pdf.line(x, y + scale * h, x + 320, y + scale * h)
            for k, (idx, color) in enumerate(zip(indices, cols)):
                pdf.saveState()
                pdf.translate(x + 160 - case.shipped[n].width * scale / 2, y)
                pdf.scale(scale, scale)
                path = pdf.beginPath()
                case.forms(n)[idx].draw(Pen(path), None)
                pdf.setStrokeColor(HexColor(color))
                pdf.setLineWidth(6 - k * 3)
                pdf.drawPath(path, stroke=1, fill=0)
                pdf.restoreState()
    pdf.showPage()


def build(output):
    output.mkdir(exist_ok=True, parents=True)
    digest = Canvas(str(output / "Hybrid-Overview.pdf"), pagesize=(1450, 1120))
    stats = []
    for family in ("Sans", "System", "Code"):
        paths = sorted(
            (ROOT / family.lower() / "VF").glob("*.ttf"),
            key=lambda p: "Italic" in p.name,
        )
        pdf = Canvas(str(output / (family + "-Hybrid.pdf")), pagesize=(1450, 1120))
        for width in WIDTHS:
            cases = [Hybrid(p, width) for p in paths]
            for w, h in product(SIZES, HEIGHTS):
                if w > max(cases[0].weights):
                    continue
                for j, case in enumerate(cases):
                    case.select(w, h)
                    stats.append(measure(case, [family, j, width, w, case.target]))
                page(pdf, family, cases, w, width)
                if width == 100 and w == 400 and h == 570:
                    page(digest, family, cases, w, width)
                    overlay(digest, family, cases)
        pdf.save()
        print(family, len(stats), flush=True)
    digest.save()
    (output / "audit.json").write_text(json.dumps(stats, indent=2))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
