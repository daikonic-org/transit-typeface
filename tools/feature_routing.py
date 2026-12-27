"""Route approved glyphs and positioning through the Transit feature controls."""

from collections import defaultdict
from copy import deepcopy
from itertools import groupby

from fontTools.misc.roundTools import otRound
from fontTools.otlLib.builder import buildLookup, buildSinglePos, buildSingleSubstSubtable
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables._g_l_y_f import Glyph

from code_binary_ligatures import build_binary_ligatures
from code_compact_build import LOOSE_NAMES, SCOPE
from code_gpos_lateral import (
    add_positioning_alias, redirect_ligature_inputs, retire_lateral_drawings, split_advance,
)
from code_math import ARROWS, BIDIRECTIONAL_ARROWS, COMPARISONS
from code_outlines import refresh_bounds
from code_syntax_build import SPREAD_SUFFIX, syntax_names
from font_feature_tools import (
    TEMP_GLYPH_PREFIX, add_features, append_glyph, label_stylistic_set, layout_lookup_records, master_locations,
    sync_variable_advances, variation_value,
)
from italic_returns import raw_outline
from release_code import share_feature


COMPACTION = "ss09"
COMPACT_SUFFIX = ".compact"
LOGIC = "cv02"
LOOSE_EQUALITY = "cv03"
RELAXED_OPERATORS = ("?.", "!.", "//", "||")
POSITIONED_SYNTAX = ("..=", "..", ".=", "${", "$[")
SYNTAX_PARTS = {"period": "period.range", "dollar": "dollar.interpolation"}
SPACED_ASSIGNMENTS = (".=", ":=", "|=")
SPACED_BINARY_OPERATORS = (
    "??", "??=", "?=", "&&", "<<", ">>", "**", "++", "--", "%%", "+=", "-=", "*=", "/=", "%=", "&=", "^=",
    "~=", "=~", "!~", "<>", "<|", "|>", "::",
)
SPACED_SUFFIX = ".spaced."
RANGES = ("..", "..=")
DOT_EQUAL_INSET = 90
COLON_EQUAL_INSET = 48
LANGUAGES = "languagesystem DFLT dflt; languagesystem latn dflt;"


def features(font, tag):
    table = font[tag].table
    return {record.FeatureTag: record.Feature for record in table.FeatureList.FeatureRecord}


def set_lookups(feature, indices):
    feature.LookupListIndex = sorted(set(indices))
    feature.LookupCount = len(feature.LookupListIndex)


def route_sans(font):
    gsub = font["GSUB"].table
    face = features(font, "GSUB")
    upright = not bool(font["OS/2"].fsSelection & 1)
    outputs = {"a_i", "l_i"}
    hooks, rules = set(), []
    for index in face["liga"].LookupListIndex:
        lookups = gsub.LookupList.Lookup[index].SubTable
        ligatures = [
            (start, *ligature.Component, ligature.LigGlyph)
            for sub in lookups for start, group in getattr(sub, "ligatures", {}).items()
            for ligature in group
        ]
        if ligatures and all(row[-1] in outputs for row in ligatures):
            hooks.add(index)
            rules.extend(f"sub {' '.join(sequence)} by {output};" for *sequence, output in ligatures)
    if not rules:
        raise ValueError("Sans is missing its hooked ligatures")

    share_feature(font, "GSUB", "dlig", "swsh")
    set_lookups(face["liga"], set(face["liga"].LookupListIndex) - hooks)
    set_lookups(face["dlig"], ())
    stylistic = gsub.LookupList.Lookup[face["ss01"].LookupListIndex[0]].SubTable[0].mapping
    letters = ("G", "H", "K", "W", "X", "g", "q")
    alternates = [f"sub {name} by {stylistic[name]};" for name in letters]
    # Allocate the single-storey lookup before the hooked ai lookup.
    if upright:
        add_features(font, f"{LANGUAGES} feature cv01 {{ sub a by {stylistic['a']}; }} cv01;")
    add_features(font, f"{LANGUAGES} feature salt {{ {' '.join(alternates)} }} salt;")
    add_features(font, f"{LANGUAGES} feature dlig {{ {' '.join(rules)} }} dlig;")


def subtables(lookup):
    return [getattr(sub, "ExtSubTable", sub) for sub in lookup.SubTable]


def first_glyphs(lookup):
    names = set()
    for sub in subtables(lookup):
        if hasattr(sub, "mapping"):
            names.update(sub.mapping)
        elif hasattr(sub, "ligatures"):
            names.update(sub.ligatures)
        else:
            coverage = getattr(sub, "InputCoverage", getattr(sub, "Coverage", None))
            if isinstance(coverage, list):
                coverage = coverage[0]
            if coverage is None or not hasattr(coverage, "glyphs"):
                raise ValueError(f"Unsupported layout input {type(sub).__name__}")
            names.update(coverage.glyphs)
    return names


def substitution_outputs(lookups, index):
    for sub in subtables(lookups[index]):
        yield from getattr(sub, "mapping", {}).values()
        for group in getattr(sub, "ligatures", {}).values():
            yield from (form.LigGlyph for form in group)
        for record in layout_lookup_records(sub):
            yield from substitution_outputs(lookups, record.LookupListIndex)


def operator_lookups(font, lookups, face):
    outputs = set((ARROWS | COMPARISONS | BIDIRECTIONAL_ARROWS | syntax_names(font)).values())
    outputs.update(SYNTAX_PARTS.values())
    # Componentized access, comment and Boolean operators have retained outlines.
    donors = {"exclam", "period", "question", "bar", "slash"}
    indices = set(face["ss08"].LookupListIndex)
    for index in set(face["calt"].LookupListIndex) | set(face["liga"].LookupListIndex):
        names = set(substitution_outputs(lookups, index))
        if names & outputs or (names and all(name.partition(".positioned")[0] in donors
                                             and ".positioned" in name for name in names)):
            indices.add(index)
    if len(indices) < 5:
        raise ValueError("Code is missing its operator lookup groups")
    return indices


def is_positioned_closer(name):
    return name.startswith(("greater.generic.positioned", "greater.generic.hairline.positioned"))


def remove_positioning_aliases(font):
    # Rename these unencoded glyph indices before layout and outline tables
    # decode their names. The same glyph IDs still carry the angle-pair state.
    order = [
        f"{TEMP_GLYPH_PREFIX}anglePair.{name.removeprefix('anglePair')}"
        if name.startswith("anglePair") else name
        for name in font.getGlyphOrder()
    ]
    font.setGlyphOrder(order)
    names = {name for name in order if is_positioned_closer(name) or name.startswith("colon.positioned")}
    if SCOPE in order:
        names.add(SCOPE)
    # Drop the substitutions and their positioning targets together.
    if names:
        retire_lateral_drawings(font, names, layout_closure=False)


def relaxed_operator_parts(font):
    """Read the two positioned glyphs from the existing syntax substitutions."""
    cmap = font.getBestCmap()
    wanted = {tuple(cmap[ord(char)] for char in token): token for token in RELAXED_OPERATORS}
    lookups = font["GSUB"].table.LookupList.Lookup
    pairs = {}
    for lookup in lookups:
        for sub in subtables(lookup):
            if not isinstance(sub, otTables.ContextSubst) or sub.Format != 3 or sub.GlyphCount != 2:
                continue
            glyphs = tuple(coverage.glyphs[0] for coverage in sub.Coverage)
            if glyphs not in wanted or any(len(coverage.glyphs) != 1 for coverage in sub.Coverage):
                continue
            pairs[glyphs] = tuple(
                subtables(lookups[record.LookupListIndex])[0].mapping[glyphs[record.SequenceIndex]]
                for record in sorted(sub.SubstLookupRecord, key=lambda record: record.SequenceIndex)
            )
    if pairs.keys() != wanted.keys() or any(len(parts) != 2 for parts in pairs.values()):
        raise ValueError("Missing positioned parts for the two-cell operators")
    return {wanted[inputs]: parts for inputs, parts in pairs.items()}


def position_value(locations, offsets):
    xs, ys, advances = zip(*offsets, strict=True)
    values = (variation_value(locations, axis) for axis in (xs, ys, advances))
    return "<" + " ".join(values) + " 0>"


def range_positions(glyphs, parts, positions, *, compact=False):
    """Center the ink with equal gaps and retain an advance for each input."""
    cell = glyphs["space"].width
    width = cell * (2 if compact else len(parts))
    gap = cell * (.15 if compact else .39)
    bounds = [raw_outline(glyphs, part).bounds[::2] for part in parts]
    ink_width = sum(right - left for left, right in bounds) + gap * (len(parts) - 1)
    edge = (width - ink_width) / 2
    cursor = 0
    offsets = []
    for (left, right), (_, y, _), part, advance in zip(
        bounds, positions, parts, split_advance(otRound(width), len(parts)), strict=True
    ):
        offsets.append((edge - left - cursor, y, advance - glyphs[part].width))
        cursor += advance
        edge += right - left + gap
    return offsets


def position_run(locations, parts, offsets):
    return "pos " + " ".join(
        f"{part}' {position_value(locations, offset)}"
        for part, offset in zip(parts, zip(*offsets, strict=True), strict=True)
    ) + ";"


def position_syntax_parts(font, locations):
    for donor, alias in SYNTAX_PARTS.items():
        add_positioning_alias(font, alias, donor)
    for donor in (SYNTAX_PARTS["period"], "equal"):
        add_positioning_alias(font, donor + COMPACT_SUFFIX, donor)
    masters = [font.getGlyphSet(location=location) for location in locations]
    names = syntax_names(font)
    replacements, rules = {}, {}

    for token in POSITIONED_SYNTAX:
        for name in (names[token], names[token] + ".hairline"):
            if name not in font["glyf"]:
                continue
            components = font["glyf"][name].components
            parts = tuple(SYNTAX_PARTS.get(part.glyphName, part.glyphName) for part in components)
            offsets, compact_offsets = [], []
            for glyphs in masters:
                compound, origin = glyphs[name]._getGlyphAndOffset()
                cursor = 0
                positions = []
                for part, target in zip(compound.components, parts, strict=True):
                    _, target_origin = glyphs[target]._getGlyphAndOffset()
                    positions.append((origin + part.x - cursor - target_origin, part.y, 0))
                    cursor += glyphs[target].width
                if cursor != glyphs[name].width:
                    raise ValueError(f"{name} does not use one cell per input")
                if token == ".=":
                    (dot_x, dot_y, _), (equal_x, equal_y, _) = positions
                    positions = [(dot_x + DOT_EQUAL_INSET, dot_y, 0), (equal_x - DOT_EQUAL_INSET, equal_y, 0)]
                if token == "..=":
                    compact_offsets.append(range_positions(glyphs, parts, positions, compact=True))
                if token in RANGES:
                    positions = range_positions(glyphs, parts, positions)
                offsets.append(positions)
            rules[parts] = offsets
            if compact_offsets:
                rules[tuple(part + COMPACT_SUFFIX for part in parts)] = compact_offsets
            replacements[name] = parts

    redirect_ligature_inputs(font, replacements)
    retire_lateral_drawings(font, replacements, layout_closure=False)
    return rules


def add_operator_alias(font, alias, donor):
    add_positioning_alias(font, alias, donor)
    gdef = font["GDEF"].table
    classes = gdef.GlyphClassDef.classDefs
    if donor in classes:
        classes[alias] = classes[donor]
    carets = gdef.LigCaretList
    if donor in carets.Coverage.glyphs:
        index = carets.Coverage.glyphs.index(donor)
        carets.Coverage.glyphs.append(alias)
        carets.LigGlyph.append(deepcopy(carets.LigGlyph[index]))
        carets.LigGlyphCount = len(carets.LigGlyph)


def contextual_compaction(font, pairs, locations, binary, *, full_width_only=(), any_spacing=()):
    """Mark operators for the existing compaction toggle."""
    dot = SYNTAX_PARTS["period"]
    names = syntax_names(font)
    cmap = font.getBestCmap()
    spaced = [
        (dot, "equal"),
        *((names[token],) for token in SPACED_ASSIGNMENTS if token != ".="),
        *(parts for token, parts in pairs.items() if token not in binary),
        *((name,) for name in binary.values()),
        *(tuple(cmap[ord(char)] for char in token) for token in SPACED_BINARY_OPERATORS
          if token not in binary and token not in full_width_only),
    ]
    variants = {}
    positions = []
    marks = ["lookup CompactRangeDot {",
             f"sub {dot} by {dot + COMPACT_SUFFIX};", "} CompactRangeDot;",
             f"lookup CompactRangeEqual {{ sub equal by equal{COMPACT_SUFFIX}; }} CompactRangeEqual;"]
    selectors = {}
    cells = [font.getGlyphSet(location=location)["space"].width for location in locations]
    for parts in spaced:
        placed = []
        count = len(parts)
        for i, part in enumerate(parts):
            alias = f"{part}{SPACED_SUFFIX}{count}.{i}"
            placed.append(alias)
            if alias in selectors:
                continue
            selector = f"MarkSpacedOperator{len(selectors)}"
            selectors[alias] = selector
            add_operator_alias(font, alias, part)
            marks.append(f"lookup {selector} {{ sub {part} by {alias}; }} {selector};")
            values = []
            for cell in cells:
                advance = split_advance(otRound(cell), count)
                values.append((-cell / 2 + sum(advance[:i]), 0, -advance[i]))
            positions.append(f"pos {alias} {position_value(locations, values)};")
        variants[parts] = tuple(placed)

    endings = " ".join(sorted({placed[-1] for parts, placed in variants.items() if parts not in any_spacing}))
    marks.extend((f"@CompactedOperatorEnds = [{endings}];", f"feature {COMPACTION} {{"))
    # A run of spaces may be aligning source columns. Only borrow single flanks.
    range_token = f"{dot}' {dot}' equal'"
    marks.extend((
        f"ignore sub space space {range_token} space, space {range_token} space space;",
        f"sub space {dot}' lookup CompactRangeDot {dot}' lookup CompactRangeDot "
        "equal' lookup CompactRangeEqual space;",
    ))
    for parts, placed in variants.items():
        token = " ".join(part + "'" for part in parts)
        selected = " ".join(f"{part}' lookup {selectors[alias]}"
                            for part, alias in zip(parts, placed, strict=True))
        if parts in any_spacing:
            marks.append(f"sub {selected};")
            continue
        # The previous operator already used the shared space.
        marks.extend((
            f"ignore sub space space {token} space, space {token} space space, "
            f"@CompactedOperatorEnds space {token} space;",
            f"sub space {selected} space;",
        ))
    marks.append(f"}} {COMPACTION};")
    return variants, "\n".join(marks), "\n".join(positions)


def tighten_colon_equal(font):
    name = syntax_names(font)[":="]
    lower_dot, upper_dot, equal = font["glyf"][name].components
    lower_dot.x += COLON_EQUAL_INSET
    upper_dot.x += COLON_EQUAL_INSET
    equal.x -= COLON_EQUAL_INSET
    refresh_bounds(font, name)


def relax_operator_spacing(font, intrinsic, pairs, variants):
    remaining = [parts for parts in pairs.values() if parts in variants]
    left, right = zip(*pairs.values(), strict=True)
    shifted_left, shifted_right = zip(*(variants[pair] for pair in remaining), strict=True)
    scope_left, scope_right = variants[("colon", "colon")]
    relaxed = {part for pair in pairs.values() for part in pair}
    lookups = font["GPOS"].table.LookupList.Lookup
    for index in intrinsic:
        lookup = lookups[index]
        if lookup.LookupType != 1 or not (first_glyphs(lookup) & relaxed):
            continue
        retained = {}
        for sub in lookup.SubTable:
            glyphs = sub.Coverage.glyphs
            values = [sub.Value] * len(glyphs) if sub.Format == 1 else sub.Value
            retained.update((n, value) for n, value in zip(glyphs, values, strict=True) if n not in relaxed)
        lookup.SubTable = buildSinglePos(retained, font.getReverseGlyphMap())
        lookup.SubTableCount = len(lookup.SubTable)
        if not lookup.SubTable:
            raise ValueError("Expected positioned ellipsis in the retained operator lookup")

    _, locations = master_locations(font)

    def placement(amounts):
        return position_value(locations, ((amount, 0, 0) for amount in amounts))

    shifts = [44 * location["wdth"] / 100 for location in locations]
    inward, outward = placement(shifts), placement(-shift for shift in shifts)
    glyph_sets = [font.getGlyphSet(location=location) for location in locations]
    colon_edges = [raw_outline(glyphs, "colon").bounds[0] for glyphs in glyph_sets]
    turbofish = []
    for name in ("less.generic", "less.generic.hairline"):
        if name in font["glyf"]:
            # Balance the two ink gaps even when the tall angle adds a rail.
            middle = placement((raw_outline(glyphs, name).bounds[0] - edge) / 2
                               for glyphs, edge in zip(glyph_sets, colon_edges, strict=True))
            turbofish.append(f"pos colon' {inward} colon' {middle} {name}' {outward};")
    add_features(font, f"""
        {LANGUAGES}
        feature kern {{
            pos [{' '.join(left + shifted_left)}] {inward};
            pos [{' '.join(right + shifted_right)}] {outward};
            lookup FitScope {{
                ignore pos colon colon' colon', colon' colon' colon;
                {' '.join(turbofish)}
                pos colon' {inward} colon' {outward};
                pos {scope_left}' {inward} {scope_right}' {outward};
            }} FitScope;
        }} kern;
    """, variable=True)


def glyph_state(font, table, gates):
    """Flip a lookup block relative to calt, optionally requiring another feature."""
    original = table.LookupList.Lookup
    owners = defaultdict(set)
    for record in table.FeatureList.FeatureRecord:
        for index in record.Feature.LookupListIndex:
            owners[index].add(record.FeatureTag)
    ordered = []
    replacements = defaultdict(list)
    aliases = {}
    roots = sorted(owners.keys() | gates.keys())

    def emit(lookup, tags=()):
        index = len(ordered)
        ordered.append(lookup)
        for tag in tags:
            replacements[tag].append(index)
        return index

    def substitute(mapping, tags):
        emit(buildLookup([buildSingleSubstSubtable(mapping)]), tags)

    remap = {}
    for gate, block in groupby(roots, key=gates.get):
        indices = list(block)
        if gate is None:
            for index in indices:
                remap[index] = emit(original[index], owners[index])
            continue

        flip, enabled, *required = gate
        names = sorted(set.union(*(first_glyphs(original[index]) for index in indices)))
        for name in names:
            if name not in aliases:
                aliases[name] = tuple(f"{TEMP_GLYPH_PREFIX}route.{name}.{state}" for state in ("pending", "blocked"))
                for alias in aliases[name]:
                    append_glyph(font, alias, Glyph(), [], 0)
        # A blocked glyph cannot match a lookup in this block. Restore the
        # source glyph before any unrelated substitution or positioning runs.
        to_pending = {name: aliases[name][0] for name in names}
        from_pending = {aliases[name][0]: name for name in names}
        substitute(to_pending, ("calt",))
        substitute({aliases[name][0]: aliases[name][1] for name in names}, (flip,))
        substitute(from_pending, enabled)
        if required:
            substitute(to_pending, enabled)
            substitute(from_pending, required)
        for index in indices:
            remap[index] = emit(original[index], enabled)
        substitute({alias: name for name in names for alias in aliases[name]}, enabled)

    for index, lookup in enumerate(original):
        if index not in remap:
            remap[index] = emit(lookup)
    for lookup in original:
        for record in layout_lookup_records(lookup.SubTable):
            record.LookupListIndex = remap[record.LookupListIndex]
    for record in table.FeatureList.FeatureRecord:
        set_lookups(record.Feature, replacements[record.FeatureTag])
    table.LookupList.Lookup = ordered
    table.LookupList.LookupCount = len(ordered)


def operator_advances(font):
    """Reuse the outlines, metrics and carets of the compact forms."""
    _, locations = master_locations(font)
    masters = [font.getGlyphSet(location=location) for location in locations]
    full_width, substitutions = [], []
    for token, name in (*ARROWS.items(), *BIDIRECTIONAL_ARROWS.items(), *COMPARISONS.items(), *LOOSE_NAMES.items()):
        extra = [len(token) * glyphs["space"].width - glyphs[name].width for glyphs in masters]
        if not any(extra):
            continue
        compact = name + COMPACT_SUFFIX
        add_operator_alias(font, compact, name)
        substitutions.append(f"sub {name} by {compact};")
        full = position_value(locations, ((otRound(width / 2), 0, width) for width in extra))
        full_width.append(f"pos {name} {full};")
    return "\n".join(full_width), "\n".join(substitutions)


def label_variant(font, tag, label, characters):
    params = otTables.FeatureParamsCharacterVariants()
    params.Format = 0
    params.FeatUILabelNameID = font["name"].addName(label)
    params.FeatUITooltipTextNameID = params.SampleTextNameID = params.FirstParamUILabelNameID = 0
    params.NumNamedParameters = 0
    params.Character = sorted(map(ord, characters))
    params.CharCount = len(params.Character)
    features(font, "GSUB")[tag].FeatureParams = params


def route_code_variants(font):
    variants = (
        ("ss02", LOGIC, "Logic", "!<>[]"),
        ("ss06", LOOSE_EQUALITY, "Loose Equality", "=!"),
    )
    for source, tag, label, characters in variants:
        share_feature(font, "GSUB", source, tag)
        label_variant(font, tag, label, characters)
        positions = features(font, "GPOS").get(source)
        if positions and positions.LookupListIndex:
            share_feature(font, "GPOS", source, tag)


def route_code(font, *, extended_operators=False):
    remove_positioning_aliases(font)
    original_glyphs = set(font.getGlyphOrder())
    _, locations = master_locations(font)
    syntax_positions = position_syntax_parts(font, locations)
    tighten_colon_equal(font)
    table = font["GSUB"].table
    face = features(font, "GSUB")
    spread_inputs = set(face["ss08"].LookupListIndex)
    share_feature(font, "GSUB", "ss08", COMPACTION)
    gates = {}
    for flip, opt_in in (("ss04", "ss03"), ("ss07", "ss05")):
        if flip in face:
            set_lookups(face[flip], ())
            gates.update(dict.fromkeys(face[opt_in].LookupListIndex, (flip, ("calt", flip))))
    operators = operator_lookups(font, table.LookupList.Lookup, face) - gates.keys()
    set_lookups(face["liga"], set(face["liga"].LookupListIndex) | (operators - spread_inputs))
    set_lookups(face["calt"], set(face["calt"].LookupListIndex) - operators)
    set_lookups(face["ss08"], ())
    pairs = relaxed_operator_parts(font)
    full_width, compact_substitutions = operator_advances(font)
    binary = build_binary_ligatures(font, pairs["||"])
    full_width_only = set()
    any_spacing = set()
    if extended_operators:
        from code_extended_operators import SINGLE_PIPES, build_extended_operators

        lookups = table.LookupList.Lookup
        comparison, = [i for i in operators if "greater_equal.liga" in substitution_outputs(lookups, i)]
        finish, = [i for i in face["calt"].LookupListIndex
                   if {"less.generic", "greater.generic", "less", "greater"}
                   <= set(substitution_outputs(lookups, i))]
        extended, compactable, remap = build_extended_operators(font, comparison, finish)
        gates = {remap[index]: gate for index, gate in gates.items()}
        binary.update(compactable)
        full_width_only = extended.keys() - compactable.keys()
        any_spacing = {(compactable[token],) for token in SINGLE_PIPES}
    variants, compaction_rules, spaced_positions = contextual_compaction(
        font, pairs, locations, binary, full_width_only=full_width_only, any_spacing=any_spacing,
    )
    add_features(font, f"""
        {LANGUAGES}
        feature {COMPACTION} {{ {compact_substitutions} }} {COMPACTION};
        {compaction_rules}
    """)
    gates.update(dict.fromkeys(features(font, "GSUB")[COMPACTION].LookupListIndex,
                               (COMPACTION, ("calt", COMPACTION), "liga")))

    pos = features(font, "GPOS")
    intrinsic = set(pos["ss08"].LookupListIndex)
    # The spread lookups are the only advance reductions in this group.
    position_lookups = font["GPOS"].table.LookupList.Lookup
    spread = {index for index in intrinsic
              if any(name.startswith("period" + SPREAD_SUFFIX) for name in first_glyphs(position_lookups[index]))}
    share_feature(font, "GPOS", "ss08", "liga")
    set_lookups(features(font, "GPOS")["liga"], intrinsic - spread)
    share_feature(font, "GPOS", "ss08", COMPACTION)
    set_lookups(features(font, "GPOS")[COMPACTION], spread)
    # These positions are part of the lifetime drawing. Optical fitting
    # belongs to kern.
    keep_contextual = {index for index in pos["calt"].LookupListIndex
                       if first_glyphs(font["GPOS"].table.LookupList.Lookup[index]) & {
                           "quotesingle.lifetime", "ampersand",
                       }}
    optical = (set(pos["kern"].LookupListIndex) | set(pos["calt"].LookupListIndex)) - intrinsic - keep_contextual
    if "ss03" in pos:
        optical.update(pos["ss03"].LookupListIndex)
    if "ss05" in pos:
        share_feature(font, "GPOS", "ss05", "ss07")
        keep_contextual.update(pos["ss05"].LookupListIndex)
    set_lookups(pos["calt"], keep_contextual | spread)
    set_lookups(pos["kern"], optical)
    # Logic uses the same optional delimiter fitting as the rest of Code.
    if "ss02" in pos:
        set_lookups(pos["ss02"], set(pos["ss02"].LookupListIndex) - optical)
    relax_operator_spacing(font, intrinsic, pairs, variants)
    syntax_positions.update({placed: syntax_positions[parts] for parts, placed in variants.items()
                             if parts in syntax_positions})
    syntax_rules = "\n".join(position_run(locations, parts, offsets)
                             for parts, offsets in syntax_positions.items())
    add_features(font, f"""
        {LANGUAGES}
        feature liga {{
            {syntax_rules}
            {full_width}
            {spaced_positions}
        }} liga;
    """, variable=True)
    if extended_operators:
        from code_fractions import build_code_fractions
        from code_unicode_operators import build_unicode_operators

        build_unicode_operators(font)
        mixed_fractions = build_code_fractions(font)
        gates.update(dict.fromkeys(mixed_fractions, (COMPACTION, ("calt", COMPACTION))))
    glyph_state(font, table, gates)
    for tag, label in (("ss04", "Flip texture healing"), ("ss07", "Flip hairlining"),
                       (COMPACTION, "Self-aligning ligatures")):
        if tag in features(font, "GSUB"):
            label_stylistic_set(font, tag, label)
    route_code_variants(font)
    obsolete = {"ss02", "ss03", "ss05", "ss06", "ss08"}
    for tag in ("GSUB", "GPOS"):
        font[tag].subset_feature_tags(features(font, tag).keys() - obsolete)
        font[tag].prune_lookups()
    if extended_operators:
        sync_variable_advances(font, set(font.getGlyphOrder()) - original_glyphs)


def route_features(font, family, *, extended_operators=False):
    if family == "code":
        route_code(font, extended_operators=extended_operators)
    elif family == "sans":
        route_sans(font)
