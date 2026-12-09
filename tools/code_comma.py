"""Apply the approved Code comma outline to the variable punctuation."""

from fontTools.misc.bezierTools import splitCubicAtT
from fontTools.misc.roundTools import otRound
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.reverseContourPen import ReverseContourPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates, flagOnCurve

from code_outlines import component_users, refresh_bounds
from code_punctuation import CROWN
from font_feature_tools import expanded_variations


TAIL = "comma.tail"
RADIUS = 96
DEPTH = 224
CUTBACK = 8


def approved_comma():
    """Draw Component 85 in cusp-relative coordinates, rounding its right corner."""
    shoulder = (RADIUS - CUTBACK, CUTBACK)
    first_control = (131.47349135 - CUTBACK, -109.19317531 + CUTBACK)
    # Keep 85's original outer curve and toe below the rounded shoulder.
    _, (start, control_1, control_2, toe) = splitCubicAtT(
        shoulder, first_control, (17.22790016, -204.36223076), (-81, -DEPTH), .025
    )
    pen = TTGlyphPen(None)
    outline = Cu2QuPen(ReverseContourPen(pen), max_err=.15)
    outline.moveTo((0, RADIUS))
    outline.lineTo((shoulder[0] - 6, shoulder[1] + 6))
    outline.qCurveTo(shoulder, start)
    outline.curveTo(control_1, control_2, toe)
    outline.lineTo((-81, -213))
    outline.curveTo((59.35649547, -121.07452165), (-45.33333333, -22.66666667), (-RADIUS, 0))
    outline.closePath()
    return pen.glyph()


def place_points(points, crown, toe):
    """Keep the old center, crown, and vertical reach at each variation support."""
    left, apex, right = sorted(crown)
    mid = (left[1] + right[1]) / 2
    return [
        (apex[0] + x * ((apex[0] - left[0]) if x < 0 else (right[0] - apex[0])) / RADIUS,
         mid + y * ((mid - toe) / DEPTH if y < 0 else (apex[1] - mid) / RADIUS))
        for x, y in points
    ]


def adopt_comma(font):
    """Replace the seam between crown and curl with the approved continuous form."""
    glyf = font["glyf"]
    current = glyf["comma"]
    if not current.isComposite():
        raise ValueError("Expected the two-component Code comma as source")
    components = {part.glyphName: (i, part) for i, part in enumerate(current.components)}
    if set(components) != {TAIL, CROWN}:
        raise ValueError("Expected the Code comma crown and tail components")
    crown = glyf[CROWN].coordinates
    tail = glyf[TAIL]
    toe = min((i for i, flag in enumerate(tail.flags) if flag & flagOnCurve),
              key=lambda i: tail.coordinates[i][1])
    sources = {name: expanded_variations(font, name) for name in ("comma", CROWN, TAIL)}

    def position(name, point, support):
        i, component = components[name]
        translation = sources["comma"].get(support)
        moves = sources[name].get(support)
        px, py = translation[i] if translation else (0, 0)
        dx, dy = moves[point] if moves else (0, 0)
        x, y = glyf[name].coordinates[point]
        return x + component.x + px + dx, y + component.y + py + dy

    glyph = approved_comma()
    shape = list(glyph.coordinates)

    def project(support):
        frame = [position(CROWN, i, support) for i in range(len(crown))]
        return place_points(shape, frame, position(TAIL, toe, support)[1])

    base = project(())
    glyph.coordinates = GlyphCoordinates((otRound(x), otRound(y)) for x, y in base)
    rows = []
    for support in sorted(set().union(*(source.keys() for source in sources.values()))):
        points = [(otRound(x - bx), otRound(y - by))
                  for (x, y), (bx, by) in zip(project(support), base, strict=True)]
        metrics = sources["comma"].get(support)
        points.extend(metrics[-4:] if metrics else [(0, 0)] * 4)
        if any(dx or dy for dx, dy in points):
            rows.append(TupleVariation(dict(support), points))
    glyf["comma"] = glyph
    font["gvar"].variations["comma"] = rows

    pending = {"comma"}
    updated = set()
    while pending:
        for name in pending:
            refresh_bounds(font, name)
        updated.update(pending)
        pending = set(component_users(font, pending)) - updated
    return updated
