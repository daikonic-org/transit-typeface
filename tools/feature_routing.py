"""Route approved glyphs and positioning through the Transit feature controls."""

from collections import defaultdict
from itertools import groupby

from fontTools.otlLib.builder import buildLookup, buildSingleSubstSubtable
from fontTools.ttLib.tables._g_l_y_f import Glyph

from code_gpos_lateral import retire_lateral_drawings
from code_math import ARROWS, BIDIRECTIONAL_ARROWS, COMPARISONS
from code_syntax_build import syntax_names
from font_feature_tools import TEMP_GLYPH_PREFIX, add_features, append_glyph, label_stylistic_set, layout_lookup_records
from release_code import share_feature


OPERATORS = "ss09"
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
    outputs.add("colon_colon.liga")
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


def clean_nested_delimiters(font):
    # Rename these unencoded glyph indices before layout and outline tables
    # decode their names. The same glyph IDs still carry the angle-pair state.
    order = [
        f"{TEMP_GLYPH_PREFIX}anglePair.{name.removeprefix('anglePair')}"
        if name.startswith("anglePair") else name
        for name in font.getGlyphOrder()
    ]
    font.setGlyphOrder(order)
    closers = [name for name in order if is_positioned_closer(name)]
    if closers:
        # Drop the old substitution and its positioning targets together.
        # FitNestedClose already positions the ordinary tall angle in kern.
        retire_lateral_drawings(font, closers, layout_closure=False)


def glyph_state(font, table, gates):
    """Flip a lookup block relative to calt, with explicit opt-ins for older configs."""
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

        flip, enabled = gate
        names = sorted(set.union(*(first_glyphs(original[index]) for index in indices)))
        for name in names:
            if name not in aliases:
                aliases[name] = tuple(f"{TEMP_GLYPH_PREFIX}route.{name}.{state}" for state in ("pending", "blocked"))
                for alias in aliases[name]:
                    append_glyph(font, alias, Glyph(), [], 0)
        # A blocked glyph cannot match a lookup in this block. Restore the
        # source glyph before any unrelated substitution or positioning runs.
        substitute({name: aliases[name][0] for name in names}, ("calt",))
        substitute({aliases[name][0]: aliases[name][1] for name in names}, (flip,))
        substitute({aliases[name][0]: name for name in names}, enabled)
        for index in indices:
            remap[index] = emit(original[index], enabled)
        substitute({aliases[name][1]: name for name in names}, enabled)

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


def route_code(font):
    clean_nested_delimiters(font)
    table = font["GSUB"].table
    face = features(font, "GSUB")
    share_feature(font, "GSUB", "calt", OPERATORS)
    set_lookups(features(font, "GSUB")[OPERATORS], ())
    gates = {}
    for flip, opt_in in (("ss04", "ss03"), ("ss07", "ss05")):
        if flip in face:
            set_lookups(face[flip], ())
            gates.update(dict.fromkeys(face[opt_in].LookupListIndex, (flip, ("calt", flip, opt_in))))
    operator_indices = operator_lookups(font, table.LookupList.Lookup, face)
    gates.update(dict.fromkeys(operator_indices, (OPERATORS, ("calt", OPERATORS))))
    glyph_state(font, table, gates)
    for tag, label in (("ss04", "Flip texture healing"), ("ss07", "Flip hairlining"),
                       (OPERATORS, "Flip operator shaping")):
        if tag in features(font, "GSUB"):
            label_stylistic_set(font, tag, label)

    pos = features(font, "GPOS")
    intrinsic = set(pos["ss08"].LookupListIndex)
    share_feature(font, "GPOS", "ss08", OPERATORS)
    # These positions are part of the lifetime drawing or the compact scope
    # operator. Optical fitting belongs to kern.
    keep_contextual = {index for index in pos["calt"].LookupListIndex
                       if first_glyphs(font["GPOS"].table.LookupList.Lookup[index]) & {
                           "quotesingle.lifetime", "ampersand", "colon_colon.liga",
                       }}
    optical = (set(pos["kern"].LookupListIndex) | set(pos["calt"].LookupListIndex)) - intrinsic - keep_contextual
    if "ss03" in pos:
        optical.update(pos["ss03"].LookupListIndex)
        set_lookups(pos["ss03"], ())
    if "ss05" in pos:
        share_feature(font, "GPOS", "ss05", "ss07")
        keep_contextual.update(pos["ss05"].LookupListIndex)
    set_lookups(pos["calt"], keep_contextual | intrinsic)
    set_lookups(pos["kern"], optical)
    # Logic uses the same optional delimiter fitting as the rest of Code.
    if "ss02" in pos:
        set_lookups(pos["ss02"], set(pos["ss02"].LookupListIndex) - optical)


def route_features(font, family):
    if family == "code":
        route_code(font)
    elif family == "sans":
        route_sans(font)
