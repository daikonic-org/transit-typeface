"""Add shift assignments, functional operators and pipes to the Code proof."""

from code_binary_ligatures import GAP_RATIOS, install_binary_drawings
from code_boundary_spacing import identifier_glyphs
from font_feature_tools import add_features, compose, layout_lookup_records, master_locations
from italic_returns import raw_outline


LEFT_SHIFT_GAP, = GAP_RATIOS["<<"]
RIGHT_SHIFT_GAP, = GAP_RATIOS[">>"]
SHIFT_EQUAL_GAP = .19
EQUAL_GAP = .15
PIPE_GAP = .20
CHEVRON_PIPE_GAP = .075
PIPE_BAR = "bar.pipe"
WRAPPED = ("<$>", "<*>", "<|>", "<&>")
PIPES = ("<|||", "|||>", "<||", "||>", "<|", "|>")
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
    **{token: tuple(CHEVRON_PIPE_GAP if "<" in pair or ">" in pair else PIPE_GAP
                    for pair in zip(token, token[1:])) for token in PIPES},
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


def build_extended_operators(font, comparison, finish):
    names = extended_names(font)
    cmap = font.getBestCmap()
    bar = cmap[ord("|")]
    # A short, full-weight bar fits into the mouth of the existing chevron.
    _, bottom, _, top = raw_outline(font.getGlyphSet(), bar).bounds
    bar_scale = .20
    compose(font, PIPE_BAR, [(bar, 1, bar_scale, 0, (1 - bar_scale) * (bottom + top) / 2)],
            font["hmtx"][bar][0], metric_source=bar)
    pipe_parts = {token: tuple(PIPE_BAR if char == "|" else cmap[ord(char)] for char in token)
                  for token in PIPES}
    install_binary_drawings(font, names, GAPS, components_by_token=pipe_parts)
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
