"""Compare zone-based and weight-compensated x-height changes on released outlines."""

import json
from argparse import ArgumentParser
from collections import Counter
from copy import deepcopy
from itertools import product
from math import radians, tan
from pathlib import Path
from string import ascii_lowercase

import uharfbuzz as hb
from audit import shape_from_glyphs, spans
from check_code_rebuild import shape
from code_x_height_trial import STATIC_LETTERS, height_factor
from component_trial import review_locations
from fontTools.misc.roundTools import otRound
from fontTools.pens.basePen import BasePen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas
from rmx_width_trial import bracket
from system_italic import designspace
from terminal_preservation import cuts, inward, repair

ROOT = Path(__file__).resolve().parents[1] / "releases/1.6.0"
HEIGHTS = (570, 480, 540)
SIZES = (400, 250, 300, 350, 500, 600)
WIDTHS = (100, 94, 108)
INK = "#142e34"
GREEN = "#00756b"
RED = "#bd482d"


def drawing(gs, name):
    if not gs.font["glyf"][name].isComposite():
        glyph = deepcopy(gs[name]._getGlyphAndOffset()[0])
        glyph.coordinates.toInt()
        return glyph
    recording = DecomposingRecordingPen(gs)
    gs[name].draw(recording)
    pen = TTGlyphPen(None)
    recording.replay(pen)
    return pen.glyph()


def ring(glyph):
    path = shape_from_glyphs({"o": Outline(glyph)}, "o")
    l, _, r, _ = path.bounds
    runs = spans(path, (l + r) / 2, 0)
    assert len(runs) == 2
    return sum(b - a for a, b in runs) / 2


class Outline:
    def __init__(self, glyph):
        self.glyph = glyph

    def draw(self, pen):
        self.glyph.draw(pen, None)


class Comparison:
    def __init__(self, path, width, opsz=None):
        supplied = isinstance(path, TTFont)
        self.font = path if supplied else TTFont(path)
        self.code = any(axis.axisTag == "XHGT" for axis in self.font["fvar"].axes)
        self.base = self.font["OS/2"].sxHeight
        self.engine = None if supplied else hb.Font(hb.Face(path.read_bytes()))
        self.loc = {"wdth": width}
        if opsz is not None:
            self.loc["opsz"] = opsz
        self.weights = sorted({l["wght"] for l in designspace(self.font)[0]})
        self.donors = [
            self.font.getGlyphSet(location=self.loc | {"wght": w}) for w in self.weights
        ]
        self.strokes = [ring(drawing(g, "o")) for g in self.donors]
        self.slant = tan(radians(-self.font["post"].italicAngle)) * width / 100

    def select(self, weight, reference):
        self.target = otRound(self.base * reference / 506)
        self.delta = self.target - self.base
        self.scale = self.target / self.base
        loc = self.loc | {"wght": weight}
        self.native = self.font.getGlyphSet(location=loc)
        if self.code:
            loc["XHGT"] = self.target
        self.shipped = self.font.getGlyphSet(location=loc)
        if self.engine is not None:
            self.engine.set_variations(loc)
        self.lo, self.hi, self.mix = bracket(
            self.strokes, ring(drawing(self.native, "o")) / self.scale
        )
        self.mix = max(0, min(1, self.mix))
        # The weight interval bounds how much height change the master
        # interpolation can compensate. Absorb the rest between stroke zones.
        thickness = self.strokes[self.lo] + self.mix * (
            self.strokes[self.hi] - self.strokes[self.lo]
        )
        self.compensated = ring(drawing(self.native, "o")) / thickness
        self.cache = {}
        self.repairs = []

    def uses_trial(self, name):
        return name.partition(".")[0] in ascii_lowercase

    def forms(self, name):
        if name not in self.cache:
            self.cache[name] = self.transform(name)
        return self.cache[name]

    def transform(self, name):
        original = drawing(self.native, name)
        root = name.partition(".")[0]
        if not original.numberOfContours or root in STATIC_LETTERS or not self.delta:
            return original, original, original
        a, b = [drawing(self.donors[i], name) for i in (self.lo, self.hi)]
        assert a.endPtsOfContours == original.endPtsOfContours == b.endPtsOfContours, (
            name
        )
        old = drawing(self.shipped, name) if self.code else deepcopy(original)
        new = deepcopy(original)
        start = 0
        for end in original.endPtsOfContours:
            ys = [y for x, y in original.coordinates[start : end + 1]]
            mark = min(ys) > self.base
            top = max(ys) if root != "t" and not mark else 0
            for i in range(start, end + 1):
                x, y = original.coordinates[i]
                if not self.code:
                    shift = otRound(self.delta * height_factor(y, self.base, top))
                    old.coordinates[i] = x, y + shift
                # Leave descenders and the ascender end intact. Translate the
                # t extension, tops of round strokes and free marks together.
                if y <= 0:
                    continue
                if mark or y >= self.base:
                    shift = (
                        self.delta
                        if y <= self.base + 25 or top < self.base + 90
                        else self.delta * max(0, (top - y) / (top - self.base))
                    )
                else:
                    low = a.coordinates[i][1]
                    high = b.coordinates[i][1]
                    zone = height_factor(y, self.base, top)
                    shift = (
                        (low + self.mix * (high - low)) * self.compensated
                        - y
                        + self.base * (self.scale - self.compensated) * zone
                    )
                new.coordinates[i] = otRound(x + self.slant * shift), otRound(y + shift)
            start = end + 1
        for sides in cuts(original):
            sign = inward(original.coordinates, sides)
            if sign:
                repair(new.coordinates, sides, sign)
        # Protect topology at off-grid positions. If a control crosses the
        # terminal, reduce interpolation toward the rigid stroke zones.
        if inspect(new) != inspect(original):
            self.repairs.append(name)
            trial = new.coordinates.copy()
            for amount in (0.5, 0.25, 0):
                for i, (x, y) in enumerate(original.coordinates):
                    zone = old.coordinates[i][1]
                    target = otRound(zone + amount * (trial[i][1] - zone))
                    new.coordinates[i] = otRound(x + self.slant * (target - y)), target
                if inspect(new) == inspect(original):
                    break
        return original, old, new


def inspect(glyph):
    p = shape_from_glyphs({"glyph": Outline(glyph)}, "glyph")
    contours = list(p.contours)
    return (len(contours), sum(c.area < 100 for c in contours))


class Pen(BasePen):
    def __init__(self, path, glyphs=None):
        super().__init__(glyphs)
        self.path = path

    def _moveTo(self, p):
        self.path.moveTo(*p)

    def _lineTo(self, p):
        self.path.lineTo(*p)

    def _curveToOne(self, a, b, c):
        self.path.curveTo(*a, *b, *c)

    def _closePath(self):
        self.path.close()


def text(c, x, y, label, size=13, color=INK):
    c.setFont("Helvetica", size)
    c.setFillColor(HexColor(color))
    c.drawString(x, y, label)


def run(c, case, line, x, y, size, index, color, grid=0):
    c.saveState()
    c.translate(x, y)
    c.setFillColor(HexColor(color))
    rows = (
        shape(case.engine, line, {"liga": False, "calt": False, "kern": False})
        if grid
        else shape(case.engine, line, {})
    )
    cells = [max(grid, advance) if grid else advance for _, _, advance, *_ in rows]
    size = min(size, (1200000 if grid else 640000) / sum(cells))
    c.scale(size / 1000, size / 1000)
    for (name, _, advance, _, dx, dy), cell in zip(rows, cells, strict=True):
        if name != "space":
            glyph = (
                case.forms(name)[index]
                if case.uses_trial(name)
                else drawing(case.shipped, name)
            )
            path = c.beginPath()
            components = (
                {
                    part.glyphName: Outline(case.forms(part.glyphName)[index])
                    for part in glyph.components
                }
                if glyph.isComposite()
                else None
            )
            glyph.draw(Pen(path, components), None)
            c.saveState()
            c.translate(dx + (cell - advance) / 2, dy)
            c.drawPath(path, stroke=0, fill=1, fillMode=1)
            c.restoreState()
        c.translate(cell, 0)
    c.restoreState()


def page(c, family, cases, w, width, reference):
    c.setFillColor(HexColor("#f9f8f2"))
    c.rect(0, 0, 1450, 1120, stroke=0, fill=1)
    case = cases[0]
    text(
        c,
        44,
        1074,
        "DAIKONIC TRANSIT    /    " + family.upper() + "     +     X-HEIGHT",
        16,
        GREEN,
    )
    text(c, 44, 1022, f"{case.base} to {case.target} units", 36)
    text(
        c,
        880,
        1028,
        f"Weight {w}     /     Width {width}%     /     {100 * (case.scale - 1):+.1f}% height",
        19,
    )
    for j, case in enumerate(cases):
        y = 964 - j * 473
        text(c, 44, y, "ITALIC" if j else "UPRIGHT", 14)
        for i, (label, col) in enumerate(
            (
                ("Shipped", INK),
                ("Code 1.6.0" if case.code else "Zone model", RED),
                ("RMX", GREEN),
            )
        ):
            baseline = y - 72 - i * 85
            text(c, 44, baseline + 10, label, 18, col)
            text(
                c,
                44,
                baseline - 10,
                str(case.base if not i else case.target) + " units",
                13,
            )
            for line in (0, case.base if not i else case.target):
                c.setStrokeColor(HexColor("#cbd5ce"))
                c.setLineWidth(0.5)
                c.line(190, baseline + 0.066 * line, 1405, baseline + 0.066 * line)
            run(c, case, ascii_lowercase, 190, baseline, 66, i, col, 550)
        for i, (x, col, label) in enumerate(
            (
                (45, RED, "Code 1.6.0" if case.code else "Zone model"),
                (735, GREEN, "RMX"),
            ),
            1,
        ):
            text(c, x, y - 296, label + "   /   same target height", 14, col)
            run(
                c,
                case,
                "high jump   open type",
                x,
                y - 376,
                46 if case.code else 52,
                i,
                INK,
            )
            run(
                c,
                case,
                "const height = width + offset"
                if case.code
                else "Finding the right fit for the city.",
                x,
                y - 438,
                32,
                i,
                INK,
            )
    text(
        c,
        44,
        20,
        "First row uses the native height. The zone model applies Code’s existing rule to proportional letters. Samples use the release’s spacing.",
        14,
    )
    c.showPage()


def detail(c, family, cases):
    c.setFillColor(HexColor("#f9f8f2"))
    c.rect(0, 0, 1450, 1120, stroke=0, fill=1)
    text(
        c,
        50,
        1060,
        "DAIKONIC TRANSIT    /    " + family.upper() + "     +     REGULAR   100%",
        16,
        GREEN,
    )
    text(c, 50, 997, f"Same height   /   {cases[0].target} units", 38)
    text(
        c,
        50,
        948,
        ("Released Code" if cases[0].code else "Zone model") + " outline",
        20,
        RED,
    )
    text(c, 265, 948, "RMX outline", 20, GREEN)
    for i, case in enumerate(cases):
        y = 632 - i * 433
        text(c, 50, y + 258, ("ITALIC" if i else "UPRIGHT"), 16)
        for x in [58, 328, 598, 868, 1138]:
            c.setStrokeColor(HexColor("#cad4d1"))
            for level in (0, case.target):
                c.line(x, y + level * 0.346, x + 252, y + level * 0.346)
        for index, color in ((1, RED), (2, GREEN)):
            c.setStrokeColor(HexColor(color))
            c.setStrokeAlpha(0.82)
            c.setLineWidth(1.65 if index == 1 else 1.15)
            for col, n in enumerate("nektg" if not i else "niojp"):
                glyph = case.forms(n)[index]
                c.saveState()
                c.translate(58 + 270 * col + (735 - case.shipped[n].width) * 0.173, y)
                c.scale(0.346, 0.346)
                c.setLineWidth(5 if index == 1 else 3.25)
                path = c.beginPath()
                glyph.draw(Pen(path), None)
                c.drawPath(path, stroke=1, fill=0)
                c.restoreState()
        c.setStrokeAlpha(1)
    text(
        c,
        50,
        48,
        "Both outlines share a baseline and origin. The italic trial moves the outline horizontally as it rises to preserve its lean.",
        17,
    )
    c.showPage()


def audit_release(path):
    font = TTFont(path)
    names = list(ascii_lowercase) + [
        n
        for n in font.getGlyphOrder()
        if n in ("g.singleStorey", "a.ss01") or ".texture." in n
    ]

    def counts(gs, n):
        paths = list(shape_from_glyphs(gs, n).contours)
        return len(paths), min(c.area for c in paths)

    ref = font.getGlyphSet()
    normal = {n: counts(ref, n)[0] for n in names}
    locs = review_locations(font)
    flags = []
    for loc in locs:
        gs = font.getGlyphSet(location=loc)
        for n in names:
            count, minimum = counts(gs, n)
            if count != normal[n] or minimum < 100:
                flags.append([n, loc, count, minimum])
    return {
        "font": path.name,
        "locations": len(locs),
        "glyphs": len(names),
        "flags": flags,
    }


def build(output):
    output.mkdir(parents=True, exist_ok=True)
    issues = []
    repairs = []
    shipped = []
    stats = []
    digest = Canvas(str(output / "Height-Overview.pdf"), pagesize=(1450, 1120))
    for family in ("Sans", "System", "Code"):
        pdf = Canvas(str(output / (family + "-Height.pdf")), pagesize=(1450, 1120))
        pdf.setTitle("Transit " + family + " / X-height")
        paths = sorted(
            (ROOT / family.lower() / "VF").glob("*.ttf"),
            key=lambda p: "Italic" in p.name,
        )
        for p in paths:
            shipped.append(audit_release(p))
        for width in WIDTHS:
            cases = [Comparison(p, width) for p in paths]
            for weight, ref in product(SIZES, HEIGHTS):
                if weight > max(cases[0].weights):
                    continue
                for j, case in enumerate(cases):
                    case.select(weight, ref)
                    loc = [family, j, width, weight, case.target]
                    for name in ascii_lowercase:
                        forms = case.forms(name)
                        counts = [inspect(g) for g in forms]
                        if len(set(counts)) > 1 or any(s for _, s in counts):
                            issues.append([*loc, name, counts])
                    repairs.extend([*loc, n] for n in case.repairs)
                    stats.append([*loc, *[round(ring(g), 2) for g in case.forms("o")]])
                page(pdf, family, cases, weight, width, ref)
                if weight == 400 and width == 100 and ref == 570:
                    page(digest, family, cases, weight, width, ref)
                    detail(digest, family, cases)
        pdf.save()
        print(family, len(stats), Counter((r[0], r[5]) for r in issues), flush=True)
    digest.save()
    (output / "measurements.json").write_text(
        json.dumps(
            {"contours": issues, "ring": stats, "repairs": repairs, "shipped": shipped}
        )
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
