"""Join a donor's return to an existing stem without overlapping contours."""

from typing import NamedTuple

import pathops
from fontTools.misc.bezierTools import splitQuadraticAtT
from fontTools.pens.basePen import decomposeQuadraticSegment
from fontTools.pens.cu2quPen import Cu2QuMultiPen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import dropImpliedOnCurvePoints

from audit import spans


class Segment(NamedTuple):
    start: tuple[float, float]
    operation: str
    controls: tuple[tuple[float, float], ...]
    end: tuple[float, float]


def draw_segments(pen, edges, *, reverse=False):
    for edge in reversed(edges) if reverse else edges:
        points = (*reversed(edge.controls), edge.start) if reverse else (*edge.controls, edge.end)
        getattr(pen, edge.operation)(*points)


def reverse_segments(edges):
    return [Segment(edge.end, edge.operation, edge.controls[::-1], edge.start)
            for edge in reversed(edges)]


def move_return(edges, move):
    return [edge._replace(start=move(edge.start), end=move(edge.end), controls=tuple(map(move, edge.controls)))
            for edge in edges]


def subdivide_return(edges, length, *, at_end):
    """Match the number of points without refitting the retained curves."""
    missing = length - len(edges)
    if not missing:
        return edges
    edge = edges[-1 if at_end else 0]
    parameters = [i / (missing + 1) for i in range(1, missing + 1)]
    if edge.controls:
        parts = splitQuadraticAtT(edge.start, *edge.controls, edge.end, *parameters)
    else:
        dx = edge.end[0] - edge.start[0]
        dy = edge.end[1] - edge.start[1]
        points = [edge.start, *((edge.start[0] + t * dx, edge.start[1] + t * dy) for t in parameters),
                  edge.end]
        parts = zip(points, points[1:])
    pieces = [Segment(first, edge.operation, tuple(middle), last) for first, *middle, last in parts]
    return edges[:-1] + pieces if at_end else pieces + edges[1:]


def segments(contour):
    recorder = RecordingPen()
    contour.draw(recorder)
    first = current = recorder.value[0][1][0]
    result = []
    for operation, points in recorder.value[1:-1]:
        if operation == "qCurveTo":
            for control, end in decomposeQuadraticSegment(points):
                result.append(Segment(current, operation, (control,), end))
                current = end
        else:
            result.append(Segment(current, operation, points[:-1], points[-1]))
            current = points[-1]
    if first != current:
        result.append(Segment(current, "lineTo", (), first))
    return result


def native_segment_master_drawings(masters, name, *, retain_implied=False):
    """Keep donor lines and quadratics, converting any new cubic joins together."""
    pens = [TTGlyphPen(None) for _ in masters]
    multi = Cu2QuMultiPen(pens, max_err=.15)
    for contours in zip(*masters, strict=True):
        multi.moveTo([(edges[0].start,) for edges in contours])
        for group in zip(*contours, strict=True):
            operation = group[0].operation
            if any(edge.operation != operation for edge in group):
                raise ValueError(f"{name} changed segment types between masters")
            getattr(multi, operation)([(*edge.controls, edge.end) for edge in group])
        multi.closePath()
    if retain_implied:
        drawings = [pen.glyph(round=float) for pen in pens]
        dropImpliedOnCurvePoints(*drawings)
        for glyph in drawings:
            glyph.coordinates.toInt()
    else:
        drawings = [pen.glyph() for pen in pens]
    reference = drawings[0]
    if any(glyph.flags != reference.flags or glyph.endPtsOfContours != reference.endPtsOfContours
           for glyph in drawings[1:]):
        raise ValueError(f"{name} changed contour structure between masters")
    return drawings


def native_master_drawings(paths, name):
    return native_segment_master_drawings([[segments(contour) for contour in p.contours] for p in paths], name)


def stem_ends(edges, cut, sides):
    cuts = {}
    for index, segment in enumerate(edges):
        start, end = segment.start, segment.end
        if not min(start[1], end[1]) < cut < max(start[1], end[1]):
            continue
        if segment.operation != "lineTo" and (
            start[0] != end[0] or any(x != start[0] or not min(start[1], end[1]) <= y <= max(start[1], end[1])
                                      for x, y in segment.controls)
        ):
            continue
        x = start[0] + (end[0] - start[0]) * (cut - start[1]) / (end[1] - start[1])
        if any(abs(x - side) < 0.1 for side in sides):
            cuts[end[1] > cut] = index, (x, cut)
    return cuts if len(cuts) == 2 else None


def arc(edges, start, end):
    """Take a section of a contour between two intersections on straight edges."""
    first, entry = start
    last, exit_point = end
    result = [Segment(entry, "lineTo", (), edges[first].end)]
    index = (first + 1) % len(edges)
    while index != last:
        result.append(edges[index])
        index = (index + 1) % len(edges)
    result.append(Segment(edges[last].start, "lineTo", (), exit_point))
    return result


def raw_outline(glyphs, name):
    path = pathops.Path()
    glyphs[name].draw(path.getPen(glyphs))
    return path


def lower_arc(source, cut):
    sides, = spans(source, cut, 1)
    contour, = source.contours
    edges = segments(contour)
    ends = stem_ends(edges, cut, sides)
    if ends is None:
        raise ValueError("Donor return must meet two straight stem edges")
    return arc(edges, ends[False], ends[True]), sides


def transformed_return(donor, donor_floor, target_sides, cut, floor, reach, *, reflect, reach_factor):
    loan, (left, right) = donor
    if reflect:
        loan = reverse_segments(loan)
        left, right = -right, -left
    else:
        loan = list(loan)
    donor_cut = loan[0].start[1]
    target_left, target_right = target_sides
    stem_scale = (target_right - target_left) / (right - left)
    reach_scale = stem_scale * reach_factor
    if reach is not None:
        tip = min((-edge.start[0] if reflect else edge.start[0]) for edge in loan)
        reach_scale = (reach - (target_right - target_left)) / (left - tip)
    vertical_scale = (cut - floor) / (donor_cut - donor_floor)

    def move(point):
        x, y = point
        x = -x if reflect else x
        scale = reach_scale if x < left else stem_scale
        return target_left + (x - left) * scale, floor + (y - donor_floor) * vertical_scale

    return [Segment(move(p.start), p.operation, tuple(map(move, p.controls)), move(p.end)) for p in loan]


def return_terminal(loan):
    def upright_rising(edge):
        return (edge.end[1] > edge.start[1]
                and all(x == edge.start[0] for x, _ in (*edge.controls, edge.end)))

    start = min((i for i, edge in enumerate(loan) if upright_rising(edge)),
                key=lambda i: loan[i].start[0])
    stop = start
    while stop < len(loan) and upright_rising(loan[stop]):
        stop += 1
    return start, stop


def reduce_return_ink(loan, floor, target):
    """Thin the inner curve toward the floor, keeping the outer return and join."""
    _, stop = return_terminal(loan)
    inner = loan[stop:]
    lowest = min(y for edge in inner for _, y in (edge.start, *edge.controls, edge.end))
    join_y = inner[-1].start[1]
    reduction = max(0, lowest - floor - target)

    def move(point):
        x, y = point
        amount = max(0, (join_y - y) / (join_y - lowest))
        return x, y - reduction * amount

    terminal = loan[stop - 1]
    return [*loan[:stop - 1], terminal._replace(end=move(terminal.end)), *move_return(inner, move)]


def extend_return_tip(loan, distance):
    """Continue the upward turn and carry its existing terminal along with it."""
    start, stop = return_terminal(loan)
    outer, cap, inner = loan[:start], loan[start:stop], loan[stop:]
    end_x, end_y = outer[-1].end
    control_x, control_y = outer[-1].controls[-1]
    tangent = (end_y - control_y) / (control_x - end_x)
    near_x, near_y = outer[-2].start
    run = near_x - end_x
    secant = (end_y - near_y) / run
    rise = distance * (tangent + (tangent - secant) * distance / run)

    def move(point):
        return point[0] - distance, point[1] + rise

    extended_cap = [
        Segment(move(edge.start), edge.operation, tuple(map(move, edge.controls)), move(edge.end))
        for edge in cap
    ]
    out_control = (end_x - distance / 2, end_y + tangent * distance / 2)
    lead = Segment(outer[-1].end, "qCurveTo", (out_control,), extended_cap[0].start)

    # Start the inner continuation from its first curve with an established
    # tangent, beyond the tiny corner segment at the donor's terminal.
    inner_x, inner_y = inner[0].end
    control_x, control_y = inner[0].controls[-1]
    inner_tangent = (control_y - inner_y) / (inner_x - control_x)
    inner_run = inner_x - extended_cap[-1].end[0]
    in_control = (inner_x - inner_run / 2, inner_y + inner_tangent * inner_run / 2)
    trail = Segment(extended_cap[-1].end, "qCurveTo", (in_control,), inner[0].end)
    return outer + [lead] + extended_cap + [trail] + inner[1:]


def join_straight_edges(first, second):
    left, right = first[-1], second[0]
    if left.operation == right.operation == "lineTo" and abs(left.start[0] - right.end[0]) < 0.02:
        first[-1] = left._replace(end=right.end)
        return first + second[1:]
    return first + second


def splice_return(
    source, donor, *, cut, donor_cut, floor, reach=None, reflect=False, reach_factor=1, extension=0,
    preserve_join_points=False, return_ratio=None,
):
    """Keep the original upper contour and replace only its stem's lower arc."""
    sides = spans(source, cut, 1)[0 if reflect else -1]
    loan = transformed_return(
        lower_arc(donor, donor_cut), donor.bounds[1], sides, cut, floor, reach,
        reflect=reflect, reach_factor=reach_factor,
    )
    if extension:
        loan = extend_return_tip(loan, extension)
    if return_ratio is not None:
        loan = reduce_return_ink(loan, floor, (sides[1] - sides[0]) * return_ratio)
    output = pathops.Path()
    joined = False
    for contour in source.contours:
        edges = segments(contour)
        # Reflected components also reflect their winding. Work with the
        # standard stem direction and restore winding when writing the arc.
        reverse = not contour.clockwise
        if reverse:
            edges = reverse_segments(edges)
        ends = stem_ends(edges, cut, sides)
        if ends is None:
            output.addPath(contour)
            continue
        if joined:
            raise ValueError("Return must replace exactly one stem")
        upper = arc(edges, ends[True], ends[False])
        if any(abs(a - b) > 0.02 for p, q in ((upper[-1].end, loan[0].start),
                                               (loan[-1].end, upper[0].start))
               for a, b in zip(p, q)):
            raise ValueError("Donor and host stem endpoints did not meet")
        if preserve_join_points:
            # A collinear joint in one master can lean slightly in another.
            # Keep both joints so the point order stays fixed across masters.
            flattened = upper + loan
        else:
            flattened = join_straight_edges(upper, loan)
            if (flattened[-1].operation == flattened[0].operation == "lineTo"
                    and abs(flattened[-1].start[0] - flattened[0].end[0]) < 0.02):
                flattened[-1] = flattened[-1]._replace(end=flattened[0].end)
                flattened = flattened[1:]
        pen = output.getPen()
        pen.moveTo(flattened[-1].end if reverse else flattened[0].start)
        draw_segments(pen, flattened, reverse=reverse)
        pen.closePath()
        joined = True
    if not joined:
        raise ValueError("No straight host stem for the donor return")
    return output
