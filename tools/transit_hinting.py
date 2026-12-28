"""Generate native TrueType hinting from finished Transit outlines."""

from array import array
from collections import defaultdict

from fontTools.ttLib import newTable
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.ttLib.tables.ttProgram import Program

from font_feature_tools import expanded_variations


MIN_PPEM, MAX_PPEM = 8, 28
STEM_MAX_PPEM = 16
HINT_TABLES = ("cvt ", "cvar")
PROGRAM_TABLES = (*HINT_TABLES, "prep", "fpgm")
STEM_GLYPHS = ("H", "I", "h", "n", "m", "u", "l")
# 0x08 requests half-pixel steps with midpoint rounding and zero phase.
ROUND_HALF_PIXEL = ["PUSHB[ ] 8", "SROUND[ ]"]
SMALL_PPEM = [
    "SVTCA[0]", "MPPEM[ ]", f"PUSHB[ ] {MIN_PPEM}", "GTEQ[ ]",
    "MPPEM[ ]", f"PUSHB[ ] {MAX_PPEM}", "LTEQ[ ]", "AND[ ]", "IF[ ]",
]


def program(instructions):
    result = Program()
    result.fromAssembly(instructions)
    return result


def flat_segments(glyph, axis):
    start = 0
    for end in glyph.endPtsOfContours:
        previous = end
        for current in range(start, end + 1):
            a, b = glyph.coordinates[previous], glyph.coordinates[current]
            if a[axis] == b[axis] and a[1 - axis] != b[1 - axis]:
                if glyph.flags[previous] & glyph.flags[current] & 1:
                    yield a[axis], previous, current
            previous = current
        start = end + 1


def flat_edges(glyph):
    """Group the endpoints of horizontal on-curve segments by height."""
    edges = defaultdict(set)
    for height, start, end in flat_segments(glyph, 1):
        edges[height].update((start, end))
    return {height: sorted(points) for height, points in edges.items()}


def measurement(glyph, variations, point, origin=None, axis=1):
    value = glyph.coordinates[point][axis]
    if origin is not None:
        value -= glyph.coordinates[origin][axis]
    deltas = {}
    for support, values in variations.items():
        delta = values[point][axis]
        if origin is not None:
            delta -= values[origin][axis]
        if delta:
            deltas[support] = delta
    return value, deltas


def stem_pairs(glyph, upm):
    """Find straight opposing edges that overlap vertically through a stem."""
    rises, falls = defaultdict(list), defaultdict(list)
    for x, start, end in flat_segments(glyph, 0):
        a, b = glyph.coordinates[start][1], glyph.coordinates[end][1]
        if abs(a - b) >= upm * .12:
            (rises if a < b else falls)[x].append((min(a, b), max(a, b), start, end))
    xs = sorted(rises.keys() | falls.keys())
    for left, right in zip(xs, xs[1:]):
        if right - left > upm * .18:
            continue
        left_points, right_points = set(), set()
        for bottom, top, a, b in rises.get(left, ()):
            for lower, upper, c, d in falls.get(right, ()):
                if min(top, upper) - max(bottom, lower) >= upm * .12:
                    left_points.update((a, b))
                    right_points.update((c, d))
        if left_points and right_points:
            yield sorted(left_points), sorted(right_points)


def stem_instructions(stems):
    code = ["MPPEM[ ]", f"PUSHB[ ] {STEM_MAX_PPEM}", "LTEQ[ ]", "IF[ ]",
            "SVTCA[1]", *ROUND_HALF_PIXEL]
    for index, left, right in stems:
        # Divide (rounded CVT width - current width) by two. Limit the
        # shift to an eighth of a pixel per edge and leave the center fixed.
        code.extend([
            f"PUSHW[ ] 0 {index}", "RCVT[ ]", "ROUND[00]",
            f"PUSHW[ ] {right[0]}", "GC[0]", f"PUSHW[ ] {left[0]}", "GC[0]",
            "SUB[ ]", "SUB[ ]", "PUSHB[ ] 128", "DIV[ ]",
            "PUSHW[ ] -8", "MAX[ ]", "PUSHB[ ] 8", "MIN[ ]", "WS[ ]",
        ])
        for points, sign in ((left, ["NEG[ ]"]), (right, [])):
            code.extend([
                f"PUSHW[ ] {' '.join(map(str, points))}", f"PUSHB[ ] {len(points)}", "SLOOP[ ]",
                "PUSHB[ ] 0", "RS[ ]", *sign, "SHPIX[ ]",
            ])
    return [*code, "IUP[1]", "EIF[ ]"]


def align_remaining(instructions, points):
    for point in points:
        instructions.extend([f"PUSHW[ ] {point}", "ALIGNRP[ ]"])


def build_cvt(font, measurements):
    cvt = font["cvt "] = newTable("cvt ")
    cvt.values = array("h", (value for value, _ in measurements))
    by_support = defaultdict(lambda: [None] * len(measurements))
    for index, (_, deltas) in enumerate(measurements):
        for support, delta in deltas.items():
            by_support[support][index] = delta
    cvar = font["cvar"] = newTable("cvar")
    cvar.variations = [TupleVariation(dict(support), deltas)
                       for support, deltas in sorted(by_support.items())]


def cross_axis_parts(font, matrix_index):
    """Find reused outlines whose point shifts could affect both axes."""
    glyf = font["glyf"]
    pending = [part for name in font.getGlyphOrder() if glyf[name].isComposite()
               for part, matrix in (c.getComponentInfo() for c in glyf[name].components)
               if matrix[matrix_index]]
    excluded = set()
    while pending:
        name = pending.pop()
        if name in excluded:
            continue
        excluded.add(name)
        if glyf[name].isComposite():
            pending.extend(c.glyphName for c in glyf[name].components)
    return excluded


def clear_hinting(font):
    """Remove point instructions before a drawing review edits outlines."""
    if any(tag in font for tag in PROGRAM_TABLES):
        font["glyf"].removeHinting()
        for tag in PROGRAM_TABLES:
            if tag in font:
                del font[tag]


def add_hinting(font, *, horizontal=False):
    if any(tag in font for tag in PROGRAM_TABLES):
        raise ValueError("Expected unhinted TrueType input")
    glyf = font["glyf"]
    measurements = [(0, {})]
    # Component-built x has the same cap on each diagonal. Its parent
    # contains placements only, so measure the actual stroke.
    x_strokes = [p.glyphName for p in glyf["x"].components] if glyf["x"].isComposite() else ["x"]
    for name in (x_strokes[0], "H"):
        point = flat_edges(glyf[name])[glyf[name].yMax][0]
        measurements.append(measurement(glyf[name], expanded_variations(font, name), point))

    bar_sites = {}
    for name in ("H", "hyphen", "minus", "operator.equalBar"):
        if name not in glyf:
            continue
        glyph = glyf[name]
        edges = flat_edges(glyph)
        if name == "H":
            edges = {y: points for y, points in edges.items() if glyph.yMin < y < glyph.yMax}
        lower, upper = [edges[y] for y in sorted(edges)]
        bar_sites[name] = len(measurements), lower, upper
        measurements.append(measurement(glyph, expanded_variations(font, name),
                                        upper[0], lower[0]))

    stems = defaultdict(list)
    if horizontal:
        upm = font["head"].unitsPerEm
        for name in sorted(set(STEM_GLYPHS) - cross_axis_parts(font, 1)):
            glyph = glyf[name]
            variations = expanded_variations(font, name)
            for left, right in stem_pairs(glyph, upm):
                stems[name].append((len(measurements), left, right))
                measurements.append(measurement(glyph, variations, right[0], left[0], axis=0))

    build_cvt(font, measurements)
    # Only flat outer edges with the same variation as a reference share a
    # zone. Preserve curved overshoots and unrelated crossbars.
    eligible = {name for cp, name in font.getBestCmap().items() if chr(cp).isascii()
                and chr(cp).isalnum()} | bar_sites.keys() | set(x_strokes)
    count = max_program = 0
    for name in sorted((eligible - cross_axis_parts(font, 2)) | stems.keys()):
        glyph = glyf[name]
        if glyph.numberOfContours <= 0:
            continue
        if getattr(glyph, "program", None) and glyph.program.getBytecode():
            raise ValueError(f"Expected unhinted input for {name}")
        edges = flat_edges(glyph)
        variations = expanded_variations(font, name)
        instructions = list(ROUND_HALF_PIXEL)
        for index, (height, _) in enumerate(measurements[:3]):
            if height not in (glyph.yMin, glyph.yMax):
                continue
            points = [p for p in edges.get(height, ())
                      if measurement(glyph, variations, p) == measurements[index]]
            if points:
                instructions.extend([f"PUSHW[ ] {points[0]} {index}", "MIAP[1]"])
                align_remaining(instructions, points[1:])

        if name in bar_sites:
            index, lower, upper = bar_sites[name]
            instructions.extend([f"PUSHW[ ] {lower[0]}", "MDAP[0]"])
            align_remaining(instructions, lower[1:])
            instructions.extend([f"PUSHW[ ] {upper[0]} {index}", "MIRP[10100]"])
            align_remaining(instructions, upper[1:])

        if instructions != ROUND_HALF_PIXEL:
            instructions.append("IUP[0]")
        if name in stems:
            instructions.extend(stem_instructions(stems[name]))
        if instructions != ROUND_HALF_PIXEL:
            glyph.program = program([*SMALL_PPEM, *instructions, "EIF[ ]"])
            max_program = max(max_program, len(glyph.program.getBytecode()))
            count += 1

    maxp = font["maxp"]
    maxp.maxZones = max(1, maxp.maxZones)
    stem_stack = max((max(len(left), len(right)) + 1
                      for sites in stems.values() for _, left, right in sites), default=0)
    maxp.maxStackElements = max(4, stem_stack, maxp.maxStackElements)
    if stems:
        maxp.maxStorage = max(1, maxp.maxStorage)
    maxp.maxSizeOfInstructions = max(max_program, maxp.maxSizeOfInstructions)
    return count


def glyph_programs(font):
    """Collect the instructions per glyph, independently of glyf packaging."""
    programs = {}
    for name in font.getGlyphOrder():
        instructions = getattr(font["glyf"][name], "program", None)
        if instructions and instructions.getBytecode():
            programs[name] = instructions.getBytecode()
    return programs
