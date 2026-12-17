"""Fit common programming sequences and extend Code's shared arrow drawings."""

from collections import defaultdict
from copy import deepcopy
from itertools import product

from fontTools.misc.roundTools import otRound
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

from code_binary_ligatures import install_binary_drawings
from code_extended_operators import HASKELL_GREATER, reorder_substitutions
from code_math import ARROWS as SHORT_ARROWS, BIDIRECTIONAL_ARROWS
from code_outlines import component_users, polygon, refresh_bounds
from code_receiver_texture import inherited_positions
from code_syntax_build import syntax_names
from feature_routing import COMPACTION, LANGUAGES, glyph_state, position_run, relaxed_operator_parts
from font_feature_tools import add_features, append_glyph, expanded_variations, master_locations, sync_variable_advances, variation_value
from italic_returns import raw_outline
from kern_clearance import ink_extents
from sans_baseline_trial import build_variations, install
from system_italic import designspace


# Full-width sequences. Existing single-token compaction still handles the
# spaced binary operators and the spaces beside comment text.
COMMENT_TOKENS = ("/*", "*/", "/**", "/***", "***/", "/*!", "///", "//!", "(*", "(**", "*)",
                  "://", "<!--", "<#--", "{!--", "{{--", "--}}")
# The parenthesized runs start ahead of the bare star lookup.
STAR_CONTEXTS = ("(***", "***)", "(***)")
STAR_RISE_EM = .15
READER_TOKENS = ("#!", "#(", "#{", "#[", "#:", "#?", "#=", "#_", "#_(")
DELIMITER_TOKENS = ("</", "/>", "</>", "{|", "|}", "[|", "|]", "]#", "}#", "[<", ">]", "{{", "}}")
OPERATOR_TOKENS = (
    "!!", "!!.", "!!}", "{!!", "!:", "?:", ":?", ".?", "???",
    "++", "+++", "--", "---", "**", "***", "&&&", "|||", ";;", ";;;", ":::",
    "%%", "+=", "-=", "*=", "&=", "^=", "~=", "%=", "/=", "/==", "//=", "/\\", "\\/", "\\\\",
    "$>", "*>", "+>", "<$", "<*", "<+", "<:", ":>", ":<", ">:", ":?>", "<:<",
    "~~", "<~", "~>", "<~~", "~~>", "~@", "~-", "-~", "-<", ">-", "-|", "@_",
    "=:", "=:=", "=/=", "=|", "=!",
)
ARROWS = {
    "-->": "hyphen_greater.liga", "<--": "less_hyphen.liga",
    "==>": "equal_greater.liga", "<==": "equal_greater.liga",
    "<-->": "less_hyphen_greater.liga", "<==>": "less_equal_greater.liga",
    "=>>": "equal_greater.liga", "==>>": "equal_greater.liga",
}
REFLECTED = {"<--": "-->", "<==": "==>"}
DOUBLE_HEAD = ("=>>", "==>>")
WRAPPED = ("<+>", "<~>")
LOGIC_BOTTOM = "_|_"
RANGE_EXCLUSIVE = "..<"
# Glyph runs left by the existing short-token formation.
COMPOUND_INPUTS = (
    ("/==", ("slash", "equal_equal.liga")),
    ("=:=", ("equal", "colon_equal.liga")),
    ("::=", ("colon", "colon_equal.liga")),
    ("-<<", ("hyphen", "less_less.liga")),
    ("<-<", ("less_hyphen.liga", "less")),
    ("<-|", ("less_hyphen.liga", "bar")),
    ("<<~", ("less_less.liga", "asciitilde")),
    ("<=<", ("less_equal.liga", "less")),
    ("<=<", ("less_equal.liga.compact", "less")),
    ("<=|", ("less_equal.liga", "bar")),
    ("<=|", ("less_equal.liga.compact", "bar")),
    ("=!=", ("equal", "exclam_equal.liga")),
    (">->", ("greater", "hyphen_greater.liga")),
    (">>-", ("greater_greater.liga", "hyphen")),
    ("|->", ("bar", "hyphen_greater.liga")),
    ("|=>", ("bar", "equal_greater.liga")),
    ("||-", ("bar", "bar_hyphen.liga")),
    (RANGE_EXCLUSIVE, ("period.range", "period.range", "less")),
)


def token_names(font, token):
    cmap = font.getBestCmap()
    return tuple(cmap[ord(char)] for char in token)


def arrow_name(font, token):
    return "_".join(token_names(font, token)) + ".long.liga"


def arrow_cells(token):
    """One head fits after the horizontal run. Any other heads fit inside it."""
    return 1 + token.count("-") + token.count("=")


def extend_shaft(glyph, extra, left_extension=0):
    updated = GlyphCoordinates(glyph.coordinates)
    start = 0
    for end in glyph.endPtsOfContours:
        left = min(x for x, _ in updated[start:end + 1])
        right = max(x for x, _ in updated[start:end + 1])
        for i in range(start, end + 1):
            x, y = updated[i]
            if x == right:
                updated[i] = x + extra, y
            elif x == left:
                updated[i] = x + left_extension, y
        start = end + 1
    return updated


def match_bidirectional_span(font, locations, model, default):
    """Match each two-way arrow's tips to the ends of its one-way counterpart."""
    for token, name in BIDIRECTIONAL_ARROWS.items():
        masters = [font.getGlyphSet(location=location) for location in locations]
        donor = SHORT_ARROWS[token[1:]]
        glyph = deepcopy(font["glyf"][name])
        shaft_name = glyph.components[0].glyphName
        shaft = deepcopy(font["glyf"][shaft_name])
        outlines, offsets = [], []
        for master in masters:
            paired, _ = master[name]._getGlyphAndOffset()
            core, _ = master[shaft_name]._getGlyphAndOffset()
            reference = raw_outline(master, donor).bounds
            right = otRound(reference[2] - paired.components[1].x)
            left = otRound(reference[0] - paired.components[2].x)
            outlines.append(extend_shaft(core, right, left))
            offsets.append(GlyphCoordinates([
                (part.x + shift, part.y) for part, shift in zip(paired.components, (0, right, left), strict=True)
            ]))
        shaft.coordinates = outlines[default]
        install(font, shaft_name, shaft, build_variations(model, outlines, expanded_variations(font, shaft_name)))
        for part, (x, y) in zip(glyph.components, offsets[default], strict=True):
            part.x, part.y = x, y
        install(font, name, glyph, build_variations(model, offsets, expanded_variations(font, name)))
        pending = set(component_users(font, {name}))
        visited = {name}
        while pending:
            for user in pending:
                refresh_bounds(font, user)
            visited.update(pending)
            pending = set(component_users(font, pending)) - visited


def add_drawn_ligatures(font):
    locations, model, default = designspace(font)
    match_bidirectional_span(font, locations, model, default)
    masters = [font.getGlyphSet(location=location) for location in locations]
    cells = [master["space"].width for master in masters]
    metrics = syntax_names(font)
    names = {token: arrow_name(font, token) for token in ARROWS}
    wrapped = {token: "_".join(token_names(font, token)) + ".liga" for token in WRAPPED}
    install_binary_drawings(
        font, wrapped, dict.fromkeys(wrapped, (.15, .15)),
        components_by_token={token: (*token_names(font, token)[:-1], HASKELL_GREATER)
                             for token in wrapped},
    )
    inherited = defaultdict(list, {"less_asterisk_greater.liga": list(wrapped.values())})
    carets, compact_rules, compact_names = [], [], []
    for token, donor in ARROWS.items():
        aligned = arrow_cells(token)
        name = names[token]
        if token in REFLECTED:
            # Use the same shaft and head as the rightward form.
            glyph = TTGlyphPen(font.getGlyphSet())
            glyph.addComponent(names[REFLECTED[token]], (-1, 0, 0, 1, 0, 0))
            result = glyph.glyph()
            points = [GlyphCoordinates([(otRound(len(token) * cell), 0)]) for cell in cells]
        else:
            result = deepcopy(font["glyf"][donor])
            shaft = result.components[0].glyphName
            shaft_name = name + ".shaft"
            if token in DOUBLE_HEAD:
                result.components.append(deepcopy(result.components[1]))
            outlines, points = [], []
            for master, cell in zip(masters, cells, strict=True):
                base, _ = master[donor]._getGlyphAndOffset()
                # One horizontal fits the original two-cell drawing. Extra
                # heads use that ink span even when their input adds a cell.
                extra = otRound((aligned - 2) * cell)
                center = otRound((len(token) * cell - master[donor].width - extra) / 2)
                core, _ = master[shaft]._getGlyphAndOffset()
                shaft_extension = extra
                coordinates = [(part.x + center + (extra if i == 1 else 0), part.y)
                               for i, part in enumerate(base.components)]
                if token in DOUBLE_HEAD:
                    double, _ = master["hyphen_greater_greater.liga"]._getGlyphAndOffset()
                    pitch = double.components[2].x - double.components[1].x
                    x, y = coordinates[1]
                    coordinates.append((x - pitch, y))
                    shaft_extension -= pitch
                outlines.append(extend_shaft(core, shaft_extension))
                points.append(GlyphCoordinates(coordinates))
            core = deepcopy(font["glyf"][shaft])
            core.coordinates = outlines[default]
            append_glyph(font, shaft_name, core, build_variations(model, outlines), 0)
            result.components[0].glyphName = shaft_name
        for part, (x, y) in zip(result.components, points[default], strict=True):
            part.x, part.y = x, y
        append_glyph(font, name, result, build_variations(model, points),
                     otRound(len(token) * cells[default]), metric_source=metrics["#" * len(token)])
        positioning_donor = donor + ".compact"
        if positioning_donor not in font["glyf"]:
            positioning_donor = donor
        inherited[positioning_donor].append(name)
        font["GDEF"].table.GlyphClassDef.classDefs[name] = 2
        stops = " ".join(variation_value(locations, (i * cell for cell in cells))
                         for i in range(1, len(token)))
        carets.append(f"LigatureCaretByPos {name} {stops};")
        if aligned < len(token):
            compact = name + ".compact"
            shifts = [GlyphCoordinates([(otRound((aligned - len(token)) * cell / 2), 0)])
                      for cell in cells]
            pen = TTGlyphPen(font.getGlyphSet())
            pen.addComponent(name, (1, 0, 0, 1, shifts[default][0][0], 0))
            append_glyph(font, compact, pen.glyph(), build_variations(model, shifts),
                         otRound(aligned * cells[default]), metric_source=metrics["#" * aligned])
            font["GDEF"].table.GlyphClassDef.classDefs[compact] = 2
            inherited[positioning_donor].append(compact)
            compact_names.append(compact)
            compact_rules.append(f"sub {name} by {compact};")
            stops = " ".join(variation_value(locations, (otRound(i * aligned * cell / len(token)) for cell in cells))
                             for i in range(1, len(token)))
            carets.append(f"LigatureCaretByPos {compact} {stops};")


    bottom_name = add_bottom(font, masters, model, default, cells, metrics)
    names[LOGIC_BOTTOM] = bottom_name
    inherited["uni22A2"].append(bottom_name)
    stops = " ".join(variation_value(locations, (i * cell for cell in cells)) for i in (1, 2))
    carets.append(f"LigatureCaretByPos {bottom_name} {stops};")
    inherited_positions(font, inherited)
    table = font["GSUB"].table
    start = len(table.LookupList.Lookup)
    # An earlier short arrow or equality may otherwise consume a prefix.
    names.update(wrapped)
    rules = [
        f"sub {' '.join(token_names(font, token))} by {names[token]};"
        for token in sorted(names, key=lambda token: (-len(token), token))
    ]
    add_features(font, f"""
        {LANGUAGES}
        feature liga {{ lookup LongCodeArrows {{ {' '.join(rules)} }} LongCodeArrows; }} liga;
        table GDEF {{ {' '.join(carets)} }} GDEF;
    """, variable=True)
    reorder_substitutions(table, {0: list(range(start, len(table.LookupList.Lookup)))})
    if compact_rules:
        start = len(table.LookupList.Lookup)
        add_features(font, f"{LANGUAGES} feature {COMPACTION} {{ {' '.join(compact_rules)} }} {COMPACTION};")
        gate = (COMPACTION, ("calt", COMPACTION), "liga")
        glyph_state(font, table, dict.fromkeys(range(start, len(table.LookupList.Lookup)), gate))
    sync_variable_advances(font, [*names.values(), *compact_names])


def add_bottom(font, masters, model, default, cells, metrics):
    """Use the plus's crossbar and stem proportions for the logical bottom."""
    glyphs = []
    for master, cell in zip(masters, cells, strict=True):
        left, low, right, high = raw_outline(master, "minus").bounds
        _, plus_low, _, plus_high = raw_outline(master, "plus").bounds
        thickness = high - low
        mid = cell / 2
        a, b = mid - thickness / 2, mid + thickness / 2
        foot = polygon(((left, plus_low), (left, plus_low + thickness),
                        (a, plus_low + thickness), (a, plus_high),
                        (b, plus_high), (b, plus_low + thickness),
                        (right, plus_low + thickness), (right, plus_low)))
        pen = TTGlyphPen(None)
        foot.transform(1, 0, 0, 1, cell, 0).draw(pen)
        glyphs.append(pen.glyph())
    name = "underscore_bar_underscore.liga"
    append_glyph(font, name, glyphs[default], build_variations(model, [g.coordinates for g in glyphs]),
                 otRound(3 * cells[default]), metric_source=metrics["###"])
    font["GDEF"].table.GlyphClassDef.classDefs[name] = 2
    return name


def positioning_inputs(font):
    """Match tall delimiters and prior comment/access substitutions where present."""
    glyphs = set(font.getGlyphOrder())
    for token in (*COMMENT_TOKENS, *STAR_CONTEXTS, *READER_TOKENS, *DELIMITER_TOKENS, *OPERATOR_TOKENS):
        parts = []
        for char, base in zip(token, token_names(font, token), strict=True):
            names = {base}
            if char in "<>":
                names.update(glyphs & {base + ".generic", base + ".generic.hairline"})
            elif char == "|":
                names.update(name for name in glyphs if name.startswith("bar.delimiter"))
            parts.append(tuple(sorted(names)))
        yield token, tuple(parts)

    # Earlier substitutions give // and !. their own positioned pieces.
    relaxed = relaxed_operator_parts(font)
    for token, parts in (
        ("//!", (*relaxed["//"], "exclam")),
        ("//=", (*relaxed["//"], "equal")),
        ("!!.", ("exclam", *relaxed["!."])),
        *COMPOUND_INPUTS,
    ):
        yield token, tuple((name,) for name in parts)


def star_rises(parts, rise):
    """Raise only the middle of a three-asterisk run."""
    return tuple(rise if parts[i - 1:i + 2] == ("asterisk",) * 3 else 0
                 for i in range(len(parts)))


def fit_offsets(glyphs, parts, bounds, spans, token, rises):
    cell = glyphs["space"].width
    if token == "@_":
        # Keep the underscore's continuous baseline and move the at-sign
        # into some of its available right bearing.
        at = parts[0]
        inset = otRound(max(0, (glyphs[at].width - bounds[at][1]) * .45))
        return [(inset, 0, 0), (0, 0, 0)]
    if token == RANGE_EXCLUSIVE:
        # The two periods already have balanced spacing. Move their group.
        inset = otRound(.085 * cell)
        return [(inset, 0, 0), (inset, 0, 0), (-2 * inset, 0, 0)]
    # Keep the assembled token distinguishable from its neighbors. A gap
    # floor prevents heavier or wider masters from tightening into a join.
    close = []
    for i, (left, right) in enumerate(zip(parts, parts[1:])):
        a, b = spans[left, rises[i]], spans[right, rises[i + 1]]
        pitch = max((a[row][1] - b[row][0] for row in a.keys() & b.keys()),
                    default=bounds[left][1] - bounds[right][0])
        clearance = glyphs[left].width - pitch
        if left == right == "asterisk":
            # Heavy stars already nearly fill the cell. Retain a share of
            # the available clearance so they can still group visibly.
            gap = min(.08 * cell, max(.045 * cell, .65 * clearance))
        elif left == right == "percent":
            gap = .08 * cell
        else:
            gap = (.18 if token in COMMENT_TOKENS else .16) * cell
        limit = .10 if rises[i] or rises[i + 1] else .24
        close.append(max(0, min(limit * cell, clearance - gap)))
    for i, y in enumerate(rises):
        if y:
            close[i - 1] = close[i] = min(close[i - 1], close[i])
    shift = sum(close) / 2
    offsets = [(otRound(shift), rises[0], 0)]
    for dx, y in zip(close, rises[1:], strict=True):
        shift -= dx
        offsets.append((otRound(shift), y, 0))
    return offsets


def fit_sequences(font):
    _, locations = master_locations(font)
    masters = [font.getGlyphSet(location=location) for location in locations]
    inputs = sorted(positioning_inputs(font), key=lambda item: (-len(item[0]), item[0], item[1]))
    names = {name for _, parts in inputs for alternatives in parts for name in alternatives}
    measures = []
    rise = otRound(STAR_RISE_EM * font["head"].unitsPerEm)
    for master in masters:
        paths = {name: raw_outline(master, name) for name in names}
        bounds = {name: path.bounds[::2] for name, path in paths.items()}
        spans = {(name, 0): ink_extents(path) for name, path in paths.items()}
        spans["asterisk", rise] = ink_extents(paths["asterisk"].transform(translateY=rise))
        measures.append((bounds, spans))
    rules = []
    for token, alternatives in inputs:
        for parts in product(*alternatives):
            rises = star_rises(parts, rise)
            offsets = [fit_offsets(master, parts, edges, spans, token, rises)
                       for master, (edges, spans) in zip(masters, measures, strict=True)]
            if any(x or y for master in offsets for x, y, _ in master):
                marked = " ".join(f"{part}'" for part in parts)
                if len(set(token)) == 1:
                    edge = parts[0]
                    rules.append(f"ignore pos {edge} {marked}, {marked} {edge};")
                elif token in (*COMMENT_TOKENS, *STAR_CONTEXTS) and token.startswith("*"):
                    rules.append(f"ignore pos asterisk {marked};")
                elif token in (*COMMENT_TOKENS, *STAR_CONTEXTS) and token.endswith("*"):
                    rules.append(f"ignore pos {marked} asterisk;")
                elif token in (":<", ":>", ":?"):
                    rules.append(f"ignore pos colon {marked};")
                elif token == "?:":
                    rules.append(f"ignore pos {marked} colon;")
                elif token == "@_":
                    rules.append(f"ignore pos at {marked};")
                rules.append(position_run(locations, parts, offsets))
    add_features(font, f"""
        {LANGUAGES}
        feature liga {{ lookup FitStandardCodeSequences {{
            {' '.join(rules)}
        }} FitStandardCodeSequences; }} liga;
    """, variable=True)


def add_standard_ligatures(font):
    add_drawn_ligatures(font)
    fit_sequences(font)
