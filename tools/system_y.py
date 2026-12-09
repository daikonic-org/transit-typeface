"""Construct System's low-fork y from the resized Sans outline."""

from math import hypot

import pathops
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

from audit import spans
from compatibility import CubicCollector
from hook_ligature_study import op, rect


def lower_fork(outline):
    left, _, right, top = outline.bounds
    join = max(range(round(top / 4)), key=lambda y: spans(outline, y, 1)[0][0])
    left_foot, right_foot = spans(outline, join, 1)[0]
    arms = []
    for side, tip, foot, inward in ((0, left, left_foot, 1), (-1, right, right_foot, -1)):
        a, b = top * .60, top - 2
        middle, upper = spans(outline, a, 1)[side], spans(outline, b, 1)[side]
        stem_slope = (upper[0] - middle[0]) / (b - a)
        norm = hypot(1, stem_slope)
        high = (upper[1] - upper[0]) / norm
        mid = (middle[1] - middle[0]) / norm
        low = mid - a * (high - mid) / (top - a)
        scale = hypot(1, (tip - foot) / top)
        arm = pathops.Path()
        arm.moveTo(tip, top)
        arm.lineTo(foot, 0)
        arm.lineTo(foot + inward * low * scale, 0)
        arm.lineTo(tip + inward * high * scale, top)
        arm.close()
        arms.append(arm)
    return op(*arms)


def tail_edges(tail, cut):
    pen = CubicCollector()
    tail.draw(pen)
    endpoints = []
    for curve in pen.curves:
        for index, neighbors in ((0, curve[1:]), (-1, reversed(curve[:-1]))):
            point = curve[index]
            if abs(point.imag - cut) > 1e-4:
                continue
            tangent = next((q - point for q in neighbors if abs((q - point).imag) > 1e-6), None)
            if tangent is not None:
                endpoints.append((point.real, tangent.real / tangent.imag))
    if len(endpoints) != 2:
        raise ValueError("Expected two meeting edges on the System y tail")
    return sorted(endpoints)


def build_y(outline):
    body = lower_fork(outline)
    foot = spans(body, 0, 1)[0]
    source_foot = spans(outline, 0, 1)[0]
    shift = (sum(foot) - sum(source_foot)) / 2
    cut = -80
    tail = outline.transform(translateX=shift)
    left, bottom, right, _ = tail.bounds
    tail = op(tail, rect(left - 1, bottom - 1, right + 1, cut), pathops.PathOp.INTERSECTION)
    # Keep System's return a little closer under the fork than Sans's.
    return_shear = .10
    tail = tail.transform(1, 0, -return_shear, 1, return_shear * cut, 0)
    (end_left, left_slope), (end_right, right_slope) = tail_edges(tail, cut)
    lower, upper = (spans(body, height, 1)[-1] for height in (200, 300))
    start_slope = [(hi - lo) / 100 for lo, hi in zip(lower, upper, strict=True)]

    bridge = pathops.Path()
    bridge.moveTo(foot[0], 0)
    bridge.cubicTo(foot[0] + start_slope[0] * cut / 3, cut / 3,
                   end_left - left_slope * cut / 3, 2 * cut / 3, end_left, cut)
    bridge.lineTo(end_right, cut)
    bridge.cubicTo(end_right - right_slope * cut / 3, 2 * cut / 3,
                   foot[1] + start_slope[1] * cut / 3, cut / 3, foot[1], 0)
    bridge.close()
    shape = op(op(body, bridge), tail)
    if len(list(shape.contours)) != 1:
        raise ValueError("The System y fork and tail did not form a single outline")
    pen = TTGlyphPen(None)
    shape = shape.transform(translateX=17 - shape.bounds[0])
    shape.draw(Cu2QuPen(pen, max_err=.15))
    return pen.glyph()
