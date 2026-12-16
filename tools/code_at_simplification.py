"""Carry the approved at-sign curves through the existing Code masters."""

import json
from pathlib import Path

from fontTools.cu2qu.cu2qu import curves_to_quadratic
from fontTools.misc.roundTools import otRound
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates, flagOnCurve


EDIT = Path(__file__).resolve().parents[1] / "sources/code/fontra-review/at.simple.json"


def simplify_at_masters(glyphs, default):
    # Keep the original outer wrap and stem. Replace the inside shoulder,
    # outer bowl and counter with their corresponding authored cubics.
    template = glyphs[default]
    if template.endPtsOfContours != [67, 78]:
        raise ValueError("The Code at-sign contours changed. Check the edited curve joins.")
    coordinates = [glyph.coordinates for glyph in glyphs]
    regular = coordinates[default]
    outer, counter = (contour["points"] for contour in json.loads(EDIT.read_text())["path"]["contours"])

    def curve(start, end, handles, x_frame):
        x0, x1 = x_frame
        x_origin, y_origin = regular[x0][0], regular[start][1]
        x_span = regular[x1][0] - x_origin
        y_span = regular[end][1] - y_origin
        controls = [((point["x"] - x_origin) / x_span, (point["y"] - y_origin) / y_span)
                    for point in handles]
        curves = []
        for points in coordinates:
            width = points[x1][0] - points[x0][0]
            rise = points[end][1] - points[start][1]
            control_points = [
                (points[x0][0] + x * width, points[start][1] + y * rise)
                for x, y in controls
            ]
            curves.append([points[start], *control_points, points[end]])
        return curves_to_quadratic(curves, [.2] * len(curves), all_quadratic=True)

    shoulder = curve(16, 24, outer[7:9], (16, 24))
    bowl = curve(64, 12, outer[-2:], (4, 12))
    hole = curve(72, 71, counter[1:3], (76, 72))
    flags = template.flags
    outer_flags = [*flags[12:17], *([0] * (len(shoulder[0]) - 2)),
                   *flags[24:65], *([0] * (len(bowl[0]) - 2))]
    template.flags = bytearray([*outer_flags, flagOnCurve, *([0] * (len(hole[0]) - 2)), flagOnCurve])
    template.endPtsOfContours = [len(outer_flags) - 1, len(template.flags) - 1]
    positions = []
    for points, join, lower, inner in zip(coordinates, shoulder, bowl, hole, strict=True):
        outline = [*points[12:17], *join[1:-1], *points[24:65], *lower[1:-1], *inner]
        positions.append(GlyphCoordinates((otRound(x), otRound(y)) for x, y in outline))
    template.coordinates = positions[default]
    return template, positions
