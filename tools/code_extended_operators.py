"""Add shift assignments, functional operators and pipes to the Code proof."""

from fontTools.pens.recordingPen import DecomposingRecordingPen, replayRecording
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

from code_binary_ligatures import GAP_RATIOS, install_binary_drawings
from code_boundary_spacing import identifier_glyphs
from code_outlines import polygon
from font_feature_tools import add_features, append_glyph, layout_lookup_records, master_locations
from italic_returns import raw_outline
from sans_baseline_trial import build_variations
from system_italic import designspace


LEFT_SHIFT_GAP, = GAP_RATIOS["<<"]
RIGHT_SHIFT_GAP, = GAP_RATIOS[">>"]
SHIFT_EQUAL_GAP = .19
EQUAL_GAP = .15
PIPE_GAP = .20
PIPE_BAR = "bar.pipe"
PIPE_RIGHT = "operator.pipeRight"
PIPE_LEFT = "operator.pipeLeft"
WRAPPED = ("<$>", "<*>", "<|>", "<&>")
SINGLE_PIPES = ("<|", "|>")
PIPES = ("<|||", "|||>", "<||", "||>", *SINGLE_PIPES)
RIGHT_SHIFTS = (">>>=", ">>=", ">>>")
BORROW_SHIFT_SPACE = (">>>", ">>>=")
LATE_OPERATORS = (*RIGHT_SHIFTS, ">=>")
GAPS = {
    "<<=": (LEFT_SHIFT_GAP, SHIFT_EQUAL_GAP),
    "&&=": (.13, EQUAL_GAP),
    "||=": (PIPE_GAP, EQUAL_GAP),
    ">>>=": (RIGHT_SHIFT_GAP, RIGHT_SHIFT_GAP, SHIFT_EQUAL_GAP),
    ">>=": (RIGHT_SHIFT_GAP, SHIFT_EQUAL_GAP),
    ">>>": (RIGHT_SHIFT_GAP, RIGHT_SHIFT_GAP),
    **dict.fromkeys(WRAPPED, (.15, .15)),
    "=<<": (SHIFT_EQUAL_GAP, LEFT_SHIFT_GAP),
    ">=>": (EQUAL_GAP, EQUAL_GAP),
    **{token: (PIPE_GAP,) * (len(token) - 2) for token in PIPES},
}


def extended_names(font):
    cmap = font.getBestCmap()
    return {token: "_".join(cmap[ord(char)] for char in token) + ".liga" for token in GAPS}


def reorder_substitutions(table, insertions):
    old = table.LookupList.Lookup
    order = list(range(min(indices[0] for indices in insertions.values())))
    for position, indices in sorted(insertions.items(), reverse=True):
        order[position:position] = indices
    remap = {index: moved for moved, index in enumerate(order)}
    nested = {id(record): record for record in layout_lookup_records(old)}
    for record in nested.values():
        record.LookupListIndex = remap[record.LookupListIndex]
    features = {id(record.Feature): record.Feature for record in table.FeatureList.FeatureRecord}
    for feature in features.values():
        feature.LookupListIndex = sorted(remap[index] for index in feature.LookupListIndex)
    table.LookupList.Lookup = [old[index] for index in order]
    return remap


def compact_ink_limit(glyphs, token):
    cell = glyphs["space"].width
    if token in BORROW_SHIFT_SPACE:
        # The existing double shift already uses part of each required
        # flanking space. Give longer shifts at most that same overhang.
        left, _, right, _ = raw_outline(glyphs, "greater_greater.liga").bounds
        return (len(token) - 2) * cell + right - left
    return (len(token) - 1 - .075) * cell


def compactable_drawings(font, names):
    """Check each compact drawing against the available ink span on every master."""
    _, locations = master_locations(font)
    masters = [font.getGlyphSet(location=location) for location in locations]
    result = {}
    for token, name in names.items():
        for glyphs in masters:
            left, _, right, _ = raw_outline(glyphs, name).bounds
            if right - left > compact_ink_limit(glyphs, token):
                break
        else:
            result[token] = name
    return result


def pipe_master(glyphs):
    """Close the existing concave arrowhead with a bar of the normal stroke weight."""
    arrow = DecomposingRecordingPen(glyphs)
    glyphs["operator.arrowHead"].draw(arrow)
    lower_cut, upper_cut = (index for index, (command, _) in enumerate(arrow.value) if command == "lineTo")
    lower = arrow.value[:lower_cut]
    counter = arrow.value[lower_cut:upper_cut]
    upper = arrow.value[upper_cut + 1:-1]
    inner_bottom, = counter[0][1]
    lower_control, lower_tip = lower[-1][1]
    upper_tip, = arrow.value[upper_cut][1]
    upper_control = upper[0][1][0]
    bar_left, bar_bottom, bar_right, bar_top = raw_outline(glyphs, "bar").bounds
    stroke = bar_right - bar_left
    axis = (bar_bottom + bar_top) / 2
    back = inner_bottom[0] - stroke
    bottom, top = (ordinate * 1.22 for ordinate in (lower_tip[1], upper_tip[1]))

    def tangent(tip, old_control):
        dx = .14 * (back - tip[0])
        return tip[0] + dx, tip[1] + dx * (tip[1] - old_control[1]) / (tip[0] - old_control[0])

    triangle = TTGlyphPen(None)
    pen = TransformPen(triangle, (1, 0, 0, 1, 0, axis))
    replayRecording(lower, pen)
    pen.qCurveTo(tangent(lower_tip, lower_control), (back, bottom))
    pen.lineTo((back, top))
    pen.qCurveTo(tangent(upper_tip, upper_control), upper_tip)
    replayRecording(upper, pen)
    pen.closePath()
    pen.moveTo(inner_bottom)
    replayRecording(counter[1:], pen)
    pen.closePath()

    bar = TTGlyphPen(None)
    polygon(((bar_left, axis + bottom), (bar_left, axis + top),
             (bar_right, axis + top), (bar_right, axis + bottom))).draw(bar)
    return triangle.glyph(), bar.glyph()


def build_pipe_parts(font):
    locations, model, default = designspace(font)
    heads, bars = zip(*(pipe_master(font.getGlyphSet(location=location)) for location in locations), strict=True)
    advance = font["hmtx"]["space"][0]
    for name, masters in ((PIPE_RIGHT, heads), (PIPE_BAR, bars)):
        variations = build_variations(model, [glyph.coordinates for glyph in masters])
        append_glyph(font, name, masters[default], variations, advance, metric_source="space")

    mirror = TTGlyphPen(font.getGlyphSet())
    mirror.addComponent(PIPE_RIGHT, (-1, 0, 0, 1, advance, 0))
    append_glyph(font, PIPE_LEFT, mirror.glyph(), [], advance, metric_source="space")
    parts = {}
    for token in PIPES:
        bars = (PIPE_BAR,) * (len(token) - 2)
        parts[token] = (PIPE_LEFT, *bars) if token[0] == "<" else (*bars, PIPE_RIGHT)
    return parts


def build_extended_operators(font, comparison, finish):
    names = extended_names(font)
    cmap = font.getBestCmap()
    install_binary_drawings(font, names, GAPS, components_by_token=build_pipe_parts(font))
    table = font["GSUB"].table
    comparisons = table.LookupList.Lookup[comparison].SubTable[0].ligatures
    # Delay partial matches that would consume an angle from a longer token.
    outputs = names | {">=": "greater_equal.liga", "=>": "equal_greater.liga"}
    for token in (">=", "=>"):
        first = cmap[ord(token[0])]
        retained = [form for form in comparisons[first] if form.LigGlyph != outputs[token]]
        if retained:
            comparisons[first] = retained
        else:
            del comparisons[first]
    operands = " ".join(sorted(identifier_glyphs(font, contextual=True)))
    angles = " ".join(sorted(n for n in font.getGlyphOrder()
                             if n == "greater" or n.startswith("greater.generic")))
    cmap_inputs = {token: tuple(cmap[ord(c)] for c in token) for token in outputs}
    lookup_names = {token: f"DrawExtendedOperator{i}" for i, token in enumerate(cmap_inputs)}

    def block(tokens):
        return [f"lookup {lookup_names[token]} {{ sub {' '.join(cmap_inputs[token])} by "
                f"{outputs[token]}; }} {lookup_names[token]};" for token in tokens]

    def run(token):
        start, *rest = cmap_inputs[token]
        return f"{start}' lookup {lookup_names[token]} {' '.join(rest)}"

    def add(rules, tokens, label):
        i = len(table.LookupList.Lookup)
        add_features(font, "\n".join((
            "languagesystem DFLT dflt; languagesystem latn dflt;",
            f"@OperatorOperand = [{operands}];",
            f"@OperatorRightAngle = [{angles}];",
            *block(tokens),
            f"feature liga {{ lookup {label} {{",
            *rules,
            f"}} {label}; }} liga;",
        )))
        return list(range(i, len(table.LookupList.Lookup)))

    early_rules = [
        "ignore sub less less' less equal, less' less equal equal;",
        f"sub {run('<<=')};",
        "ignore sub ampersand ampersand' ampersand equal, bar bar' bar equal, "
        "ampersand' ampersand equal equal, bar' bar equal equal;",
        f"sub {run('&&=')};",
        f"sub {run('||=')};",
    ]
    for token in WRAPPED:
        first, inner, last = cmap_inputs[token]
        pattern = f"{first}' {inner} {last}"
        early_rules.extend((
            f"ignore sub less {pattern}, {pattern} greater;",
            f"sub {run(token)} @OperatorOperand;",
            f"ignore sub @OperatorOperand {pattern};",
            f"sub {run(token)};",
        ))
    early_rules.extend((
        "ignore sub equal' less less [less equal], equal equal' less less;",
        f"sub {run('=<<')};",
    ))
    for token in PIPES:
        first, *rest = cmap_inputs[token]
        pattern = " ".join((first + "'", *rest))
        early_rules.extend((
            f"ignore sub [bar less] {pattern}, {pattern} [bar greater];",
            f"sub {run(token)};",
        ))
    early = add(early_rules, tuple(token for token in names if token not in LATE_OPERATORS),
                "FitExtendedOperators")
    common = add((
        "ignore sub greater greater' equal, greater' equal greater;",
        f"sub {run('>=')};",
        "ignore sub greater equal' greater;",
        f"sub {run('=>')};",
    ), (">=", "=>"), "FitUnambiguousComparisons")

    late_rules = []
    for token in RIGHT_SHIFTS:
        first, *rest = cmap_inputs[token]
        pattern = " ".join((first + "'", *rest))
        late_rules.append(f"ignore sub @OperatorRightAngle {pattern}, {pattern} @OperatorRightAngle;")
        if token == ">>>":
            late_rules.extend((f"sub {run(token)} @OperatorOperand;",
                               f"ignore sub @OperatorOperand {pattern};"))
        late_rules.append(f"sub {run(token)};")
    # After generic closers have resolved, the middle equality may belong to
    # Haskell composition or to the fat arrow following a type annotation.
    late_rules.extend((
        "ignore sub @OperatorRightAngle greater' equal greater, greater' equal greater @OperatorRightAngle;",
        f"sub {run('>=>')};", f"sub {run('=>')};",
    ))
    late = add(late_rules, (*LATE_OPERATORS, "=>"), "FitExtendedRightAngles")

    # Early operators can also sit inside the body of a generic enclosure.
    body = {names[token] for token in names if token not in LATE_OPERATORS}
    for lookup in table.LookupList.Lookup[comparison:finish]:
        for wrapped in lookup.SubTable:
            sub = getattr(wrapped, "ExtSubTable", wrapped)
            for coverage in getattr(sub, "InputCoverage", ()):
                if {"a", "b", "space"} <= set(coverage.glyphs):
                    coverage.glyphs = sorted(set(coverage.glyphs) | body, key=font.getGlyphID)
    remap = reorder_substitutions(table, {comparison: early, comparison + 1: common, finish + 1: late})
    return names, compactable_drawings(font, names), remap
