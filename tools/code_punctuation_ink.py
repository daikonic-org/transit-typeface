"""Move selected Code punctuation toward its Medium drawings."""

from fontTools.misc.roundTools import otRound
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib.models import supportScalar

from code_comparison_alignment import align_comparison_rule
from code_outlines import component_users, refresh_bounds
from font_feature_tools import expanded_variations


PUNCTUATION = ".,:;!?¡¿…‥∷()[]{}|/\\%‰@#^~+÷<>"
MEDIUM_BLEND = .75
STACK_SPREAD = 8
TERMINAL_CLEARANCE = 14
EQUALITY_BARS = {"operator.equalBar", "operator.wideBar"}


def punctuation_parts(font):
    cmap = font.getBestCmap()
    roots = {cmap[ord(char)] for char in PUNCTUATION if ord(char) in cmap}
    glyf = font["glyf"]
    selected = {name for name in glyf.glyphs if name.split(".")[0] in roots
                and not name.endswith(".rail")}
    pending = list(selected)
    while pending:
        glyph = glyf[pending.pop()]
        if glyph.isComposite():
            for part in glyph.components:
                # Division reuses the minus, which already carries enough ink.
                if (part.glyphName not in selected and part.glyphName != "minus"
                        and not part.glyphName.endswith(".rail")):
                    selected.add(part.glyphName)
                    pending.append(part.glyphName)
    return selected


def blend_medium(font, name):
    """Blend each point with that point at Medium and the same width."""
    deltas = expanded_variations(font, name)
    weighted = [(support, points) for support, points in deltas.items() if "wght" in dict(support)]
    if not weighted:
        return False
    glyph = font["glyf"][name]
    count = len(glyph.components if glyph.isComposite() else glyph.coordinates)
    zero = [(0, 0)] * (count + 4)
    remain = 1 - MEDIUM_BLEND
    for support, points in weighted:
        deltas[support] = [(x * remain, y * remain) for x, y in points[:count]] + points[count:]
        axes = dict(support)
        peak = supportScalar({"wght": 1}, {"wght": axes.pop("wght")})
        if not peak:
            continue
        projected = tuple(sorted(axes.items()))
        previous = deltas.get(projected, zero)
        fraction = peak * MEDIUM_BLEND
        deltas[projected] = [
            (a + fraction * x, b + fraction * y)
            for (a, b), (x, y) in zip(previous[:count], points[:count], strict=True)
        ] + previous[count:]

    base = deltas.pop((), zero)
    if glyph.isComposite():
        for part, (dx, dy) in zip(glyph.components, base[:count], strict=True):
            part.x += otRound(dx)
            part.y += otRound(dy)
    else:
        for index, (dx, dy) in enumerate(base[:count]):
            x, y = glyph.coordinates[index]
            glyph.coordinates[index] = (x + otRound(dx), y + otRound(dy))
    font["gvar"].variations[name] = [
        TupleVariation(dict(support), [(otRound(x), otRound(y)) for x, y in points])
        for support, points in deltas.items()
    ]
    return True


def spread_stack(glyph, donors):
    parts = sorted((part for part in glyph.components if part.glyphName in donors),
                   key=lambda part: part.y)
    for i, part in enumerate(parts):
        part.y += (2 * i - len(parts) + 1) * STACK_SPREAD


def open_dot_clearance(glyf):
    drawing_names = ("question", "question.compound", "questiondown", "exclam", "exclamdown")
    changed = set()
    for name in drawing_names:
        components = glyf[name].components
        dot, = (part for part in components if part.glyphName == "diamond.punctuation")
        body, = (part for part in components if part.glyphName != "diamond.punctuation")
        if body.glyphName in changed:
            continue
        points = glyf[body.glyphName].coordinates
        _, bottom, _, top = points.calcBounds()
        midpoint = (bottom + top) / 2
        direction = 1 if dot.y < midpoint + body.y else -1
        for i, (x, y) in enumerate(points):
            factor = min(1, max(0, direction * (midpoint - y) / ((top - bottom) / 2)))
            points[i] = (x, y + direction * otRound(TERMINAL_CLEARANCE * factor))
        changed.add(body.glyphName)
    return changed


def add_punctuation_ink(font):
    glyf = font["glyf"]
    changed = {name for name in sorted(punctuation_parts(font)) if blend_medium(font, name)}
    stacks = {name for name in component_users(font, EQUALITY_BARS)
              if sum(part.glyphName in EQUALITY_BARS for part in glyf[name].components) > 1}
    for name in stacks:
        spread_stack(glyf[name], EQUALITY_BARS)
    spread_stack(glyf["colon"], {"diamond.punctuation"})
    spread_stack(glyf["colon_equal.liga"], {"period"})
    for part in glyf["semicolon"].components:
        if part.glyphName == "diamond.punctuation":
            part.y += STACK_SPREAD
    spread_stack(glyf["lessequal"], {"less", "operator.comparisonRule"})
    changed.update(open_dot_clearance(glyf))
    changed.update(stacks | {"colon", "colon_equal.liga", "semicolon", "lessequal"})
    pending = changed
    while pending:
        for name in sorted(pending):
            refresh_bounds(font, name)
        pending = set(component_users(font, pending)) - changed
        changed.update(pending)
    align_comparison_rule(font)
