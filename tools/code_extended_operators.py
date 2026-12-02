"""Add shift assignments, functional operators and pipes to the Code proof."""

from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

from code_binary_ligatures import GAP_RATIOS, binary_ligature_names, install_binary_drawings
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
HASKELL_GREATER = "greater.haskell"
SINGLE_PIPES = ("<|", "|>")
PIPES = ("<|||", "|||>", "<||", "||>", *SINGLE_PIPES)
RIGHT_SHIFTS = (">>>=", ">>=", ">>>")
BORROWS_PREFIX_SPACE = ("&&=", "<<=", ">>=", ">>>", ">>>=")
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


def compact_ink_limit(glyphs, token, binary):
    cell = glyphs["space"].width
    if token in BORROWS_PREFIX_SPACE:
        # Keep the established overhang of the two-character operator
        # into each required flank. Each added character gets one cell.
        left, _, right, _ = raw_outline(glyphs, binary[token[:2]]).bounds
        return (len(token) - 2) * cell + right - left
    return (len(token) - 1 - .075) * cell


def compactable_drawings(font, names):
    """Check each compact drawing against the available ink span on every master."""
    _, locations = master_locations(font)
    masters = [font.getGlyphSet(location=location) for location in locations]
    binary = binary_ligature_names(font)
    result = {}
    for token, name in names.items():
        for glyphs in masters:
            left, _, right, _ = raw_outline(glyphs, name).bounds
            if right - left > compact_ink_limit(glyphs, token, binary):
                break
        else:
            result[token] = name
    return result


def pipe_master(glyphs):
    """Close the ordinary less-than sign inside its existing outline bounds."""
    angle = DecomposingRecordingPen(glyphs)
    glyphs["less"].draw(angle)
    bevel_top, outer_top, inner_top, tip, inner_bottom, outer_bottom, bevel_bottom = (
        points[0] for command, points in angle.value if command in {"moveTo", "lineTo"}
    )
    bar_left, _, bar_right, _ = raw_outline(glyphs, "bar").bounds
    inner_back = outer_top[0] - (bar_right - bar_left)

    def clip_inner_arm(end):
        fraction = (inner_back - tip[0]) / (end[0] - tip[0])
        return inner_back, tip[1] + fraction * (end[1] - tip[1])

    outline = polygon((bevel_top, outer_top, outer_bottom, bevel_bottom))
    outline.addPath(polygon((tip, clip_inner_arm(inner_bottom), clip_inner_arm(inner_top))))
    triangle = TTGlyphPen(None)
    outline.draw(triangle)

    bar = TTGlyphPen(None)
    bottom, top = outer_bottom[1], outer_top[1]
    polygon(((bar_left, bottom), (bar_left, top), (bar_right, top), (bar_right, bottom))).draw(bar)
    return triangle.glyph(), bar.glyph()


def build_pipe_parts(font):
    locations, model, default = designspace(font)
    heads, bars = zip(*(pipe_master(font.getGlyphSet(location=location)) for location in locations), strict=True)
    advance = font["hmtx"]["space"][0]
    for name, masters in ((PIPE_LEFT, heads), (PIPE_BAR, bars)):
        variations = build_variations(model, [glyph.coordinates for glyph in masters])
        append_glyph(font, name, masters[default], variations, advance, metric_source="space")

    mirror = TTGlyphPen(font.getGlyphSet())
    mirror.addComponent(PIPE_LEFT, (-1, 0, 0, 1, advance, 0))
    append_glyph(font, PIPE_RIGHT, mirror.glyph(), [], advance, metric_source="space")
    parts = {}
    for token in PIPES:
        bars = (PIPE_BAR,) * (len(token) - 2)
        parts[token] = (PIPE_LEFT, *bars) if token[0] == "<" else (*bars, PIPE_RIGHT)
    return parts


def haskell_parts(font):
    """Match the right chevron's contour direction to the rest of the operator."""
    locations, model, default = designspace(font)
    masters = []
    for location in locations:
        glyphs = font.getGlyphSet(location=location)
        outline = DecomposingRecordingPen(glyphs, reverseFlipped=True)
        glyphs["greater"].draw(outline)
        pen = TTGlyphPen(None)
        outline.replay(pen)
        masters.append(pen.glyph())
    variations = build_variations(model, [glyph.coordinates for glyph in masters])
    append_glyph(font, HASKELL_GREATER, masters[default], variations,
                 font["hmtx"]["greater"][0], metric_source="greater")

    cmap = font.getBestCmap()
    return {token: tuple(HASKELL_GREATER if char == ">" else cmap[ord(char)] for char in token)
            for token in (*WRAPPED, ">=>")}


def build_extended_operators(font, comparison, finish):
    names = extended_names(font)
    cmap = font.getBestCmap()
    parts = build_pipe_parts(font) | haskell_parts(font)
    install_binary_drawings(font, names, GAPS, components_by_token=parts)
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
