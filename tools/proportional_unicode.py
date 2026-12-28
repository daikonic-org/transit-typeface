"""Build Code's additional Unicode symbols from proportional family parts."""

from math import radians, sqrt, tan

from code_fractions import VULGAR
from code_math import arrow_shaft, translated
from code_outlines import equal_bars, logical_not, polygon
from code_unicode_operators import (
    SYMBOLS,
    encode_operators,
    install_operator_masters,
    turnstile,
)
from fontTools.misc.roundTools import otRound
from fontTools.misc.transform import Transform
from italic_returns import raw_outline
from kern_clearance import ink_extents
from proportional_fractions import add_common_fractions, assemble_fractions
from system_italic import designspace
from system_metrics import set_advances

NAMES = SYMBOLS | {"¬": "logicalnot", "∀": "universal", "∃": "existential", "≠": "notequal"}


def drawings(gs, slant):
    def upright(name):
        return raw_outline(gs, name).transform(*slant.inverse())

    def part(name, dx=0, dy=0):
        return translated(name, dx + slant.xy * dy, dy)

    def transform(name, matrix):
        return name, slant.transform(matrix).transform(slant.inverse())

    equal = upright("equal")
    lower, upper = equal_bars(equal)
    left, low, right, high = upright("minus").bounds
    axis = (low + high) / 2
    thickness = high - low
    pitch = upper[1] - lower[1]
    center = (left + right) / 2
    half = (right - left) / 2
    widths = {name: gs["equal"].width for name in NAMES.values()}
    paths = {"logicalnot": logical_not(equal)}
    parts = {}
    for name, donor, flip in (("universal", "A", -1), ("existential", "E", 1)):
        x0, y0, x1, y1 = upright(donor).bounds
        widths[name] = gs[donor].width
        parts[name] = (transform(donor, (-1, 0, 0, flip, x0 + x1, y0 + y1 if flip < 0 else 0)),)

    triple = tuple(part("minus", 0, dy) for dy in (-pitch, 0, pitch))
    # Carry the slash beyond the outer bars at a common angle.
    parts[SYMBOLS["≡"]] = triple
    for name, bars, offset in (("notequal", (part("equal"),), pitch / 2), (SYMBOLS["≢"], triple, pitch)):
        reach = offset + thickness
        run = reach / 2
        stroke = thickness / 2
        strike = name + ".strike"
        paths[strike] = polygon(
            [
                (center + x, axis + y)
                for x, y in (
                    (-run - stroke, -reach),
                    (run - stroke, reach),
                    (run + stroke, reach),
                    (-run + stroke, -reach),
                )
            ]
        )
        parts[name] = (*bars, part(strike))
    dot = "diamond.dot"
    x0, y0, x1, y1 = upright(dot).bounds
    column = max(gs["colon"].width, x1 - x0 + left)
    widths[SYMBOLS["∷"]] = 2 * column
    parts[SYMBOLS["∷"]] = tuple(part("colon", dx) for dx in (0, column))
    widths[SYMBOLS["≔"]] += column
    parts[SYMBOLS["≔"]] = (
        *[part(dot, left - x0, (a + b - y0 - y1) / 2) for _, a, _, b in (lower, upper)],
        part("equal", column),
    )

    stem = (left, axis - half, left + thickness, axis + half)
    for char, bands in (("⊢", [(low, high)]), ("⊨", [lower[1::2], upper[1::2]])):
        paths[SYMBOLS[char]] = turnstile(stem, bands, gs["equal"].width)

    for char, corners, inset in (
        ("□", ((-1, -1), (-1, 1), (1, 1), (1, -1)), thickness),
        ("◇", ((-1, 0), (0, 1), (1, 0), (0, -1)), thickness * sqrt(2)),
    ):

        def ring(radius, corners=corners):
            return [(center + x * radius, axis + y * radius) for x, y in corners]

        path = polygon(ring(half))
        path.addPath(polygon(ring(half - inset)[::-1]))
        paths[SYMBOLS[char]] = path

    # Use the normal right arrow's span, shortening only the shaft.
    head = "operator.arrowHead"
    rows = ink_extents(raw_outline(gs, head), step=1)
    start, bottom, tip, top = upright("arrowright").bounds
    mid = (bottom + top) / 2
    _, bottom, _, top = upright("arrowright.shaft").bounds
    step = max(b - a for a, b in rows.values()) + thickness / 2
    shaft = "operator.twoHeadShaft"
    paths[shaft] = arrow_shaft(rows, [(bottom - mid, top - mid)], start, tip - step, paired=False)
    parts[SYMBOLS["↠"]] = (
        part(shaft, 0, mid),
        (head, slant.translate(tip - step, mid)),
        (head, slant.translate(tip, mid)),
    )
    parts[SYMBOLS["↞"]] = (transform(SYMBOLS["↠"], (-1, 0, 0, -1, start + tip, 2 * mid)),)
    widths[SYMBOLS["↠"]] = widths[SYMBOLS["↞"]] = gs["arrowright"].width
    return {n: p.transform(*slant) for n, p in paths.items()}, parts, widths


def extend_coverage(font):
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=loc) for loc in locations]
    slant = Transform(1, 0, tan(radians(-font["post"].italicAngle)), 1, 0, 0)
    data = [drawings(gs, slant) for gs in masters]
    install_operator_masters(
        font,
        [(p, c) for p, c, _ in data],
        model,
        default,
        overlaps=("notequal", SYMBOLS["≢"], SYMBOLS["↠"]),
    )
    set_advances(font, {n: [otRound(w[n]) for _, _, w in data] for n in data[default][2]}, model)
    encode_operators(font, NAMES)
    missing = {ord(c): pair for c, pair in VULGAR.items() if ord(c) not in font.getBestCmap()}
    if missing:
        assemble_fractions(font, masters, model, default, missing)
        add_common_fractions(font, missing)
