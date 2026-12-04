"""Build Code alignment reviews for mixed case, capitals, and text punctuation."""

from argparse import ArgumentParser
from itertools import product
from pathlib import Path

from fontTools.misc.roundTools import otRound
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont
import uharfbuzz as hb

from check_code_rebuild import shape
from code_binary_ligatures import binary_ligature_names
from code_compact_build import LOOSE_NAMES
from code_extended_operators import extended_names
from code_logic_sequences import SEQUENCES
from code_math import ARROWS, BIDIRECTIONAL_ARROWS, COMPARISONS
from code_outlines import refresh_bounds
from code_syntax_build import syntax_names
from code_weight_width_trial import name_trial
from feature_routing import LANGUAGES, features, set_lookups
from font_feature_tools import add_features
from specimens import ROOT, specimen_families


FAMILY = "Daikonic Transit Code Case Review"
REQUIRED = "CXAX"
PAIRS = (
    ("parenleft", "parenright"),
    ("bracketleft", "bracketright"),
    ("braceleft", "braceright"),
    ("less.generic", "greater.generic"),
    ("bar.delimiterOpen", "bar.delimiterClose"),
)


def ink_bounds(glyphs, name):
    pen = BoundsPen(glyphs)
    glyphs[name].draw(pen)
    return pen.bounds


def midpoint(font, name):
    _, bottom, _, top = ink_bounds(font.getGlyphSet(), name)
    return otRound((bottom + top) / 2)


def variants(glyph_names, bases, *, excluded=()):
    return {
        name for name in glyph_names
        if any(name == base or name.startswith(base + ".") for base in bases)
        and not any(name == base or name.startswith(base + ".") for base in excluded)
    }


def feature_text(font, *, x_height=False, lining_figures=False, height_axis=None):
    glyphs = font.getGlyphOrder()
    cmap = font.getBestCmap()
    pairs = {name for pair in PAIRS for name in pair}
    operator_drawings = (ARROWS, BIDIRECTIONAL_ARROWS, COMPARISONS, LOOSE_NAMES,
                         binary_ligature_names(font), extended_names(font))
    syntax = syntax_names(font)
    operators = {name for drawing in operator_drawings for name in drawing.values()} | {
        syntax[token] for token in (":=", "|=", "|-")
    } | {
        cmap[ord(char)] for char in "+−=<>*×÷≤≥≠~^¬←→↔⇐⇒⇔↞↠≡≢≔∷⊢⊨" if ord(char) in cmap
    } | {"period.range"}

    proportion = cmap.get(ord("∷"))
    if x_height and proportion:
        operators.remove(proportion)
    enclosures = pairs | {"bar"}
    if x_height:
        enclosures.update((
            "less_greater.liga", "bracketleft_bracketright.liga",
            *(name for name, _ in SEQUENCES.values()),
            *(cmap[ord(char)] for char in "◇□" if ord(char) in cmap),
        ))
    else:
        enclosures.add("colon")
    groups = {
        "CodeAxisOps": variants(glyphs, operators, excluded=enclosures if x_height else pairs),
        "CodeAxisHyphen": variants(glyphs, {"hyphen"}),
        "CodeAxisEnclosures": variants(glyphs, enclosures),
    }
    if x_height:
        groups["CodeAxisColon"] = variants(glyphs, {"colon"})
        if proportion:
            groups["CodeAxisColon"].add(proportion)
        groups["CodeAxisMiddleDot"] = {cmap[ord("·")]}
    classes = dict(groups)
    classes["CodeAxisCap"] = variants(glyphs, {
        name for cp, name in cmap.items() if chr(cp).isupper()
    })
    figures = {cmap[ord(c)] for c in "0123456789"}
    if lining_figures:
        classes["CodeAxisCap"].update(figures)
    cap_body = classes["CodeAxisCap"] | figures | {cmap[ord("_")]}
    classes["CodeAxisCapBody"] = cap_body
    continuation = "@CodeAxisCapBody "
    if lining_figures:
        classes["CodeAxisFigureBody"] = cap_body | {cmap[ord(".")]}
        continuation = "@CodeAxisFigureBody "
    classes["CodeAxisLower"] = variants(glyphs, {
        name for cp, name in cmap.items() if chr(cp).islower() or chr(cp).istitle()
    })
    classes["CodeAxisBar"] = variants(glyphs, {"bar"}, excluded=pairs)
    classes["CodeAxisSpace"] = {cmap[ord(c)] for c in " \u00a0" if ord(c) in cmap}
    classes["CodeAxisOperatorSequence"] = (
        groups["CodeAxisOps"] | groups["CodeAxisHyphen"] |
        {cmap[ord(c)] for c in "!?%&/|" if ord(c) in cmap}
    )

    height = font["OS/2"].sxHeight
    cap = otRound(font["OS/2"].sCapHeight / 2)
    source_axis = midpoint(font, "minus")
    # The hyphen has its own text-specific center. Math retains its
    # optical lift while text punctuation and enclosures use the midpoint.
    low_operator = otRound(.53 * height)
    low_delimiter = otRound(height / 2 if x_height else .565 * height)
    hyphen = midpoint(font, "hyphen")
    lowering = {"CodeAxisOps": low_operator - source_axis,
                "CodeAxisEnclosures": low_delimiter - source_axis}
    raising = {"CodeAxisOps": cap - low_operator,
               "CodeAxisHyphen": cap - hyphen,
               "CodeAxisEnclosures": cap - low_delimiter}

    if x_height:
        middle = otRound(height / 2)
        for group, name in (("CodeAxisColon", "colon"), ("CodeAxisMiddleDot", cmap[ord("·")])):
            lowering[group] = middle - midpoint(font, name)
            raising[group] = cap - middle

    contexts = []
    for group in ("CodeAxisOps", "CodeAxisHyphen", "CodeAxisBar"):
        delta = raising["CodeAxisEnclosures"] if group == "CodeAxisBar" else raising[group]
        rules = []
        guards = []
        if group == "CodeAxisBar":
            rules.append(("@CodeAxisCap @CodeAxisSpace ", group,
                          " @CodeAxisSpace @CodeAxisCap", delta))
        else:
            # Match compact and spaced operators, including up to three operator
            # glyphs when a drawing is assembled by positioning or liga is off.
            for left_space, right_space in product(("", "@CodeAxisSpace "), repeat=2):
                for left, right in product(range(3), repeat=2):
                    if left + right <= 2:
                        rules.append((
                            "@CodeAxisCap " + left_space + "@CodeAxisOperatorSequence " * left,
                            group,
                            " " + "@CodeAxisOperatorSequence " * right + right_space + "@CodeAxisCap",
                            delta,
                        ))
        # Reject nearby lowercase ink in either operand, including camelCase
        # next to the operator and short capital suffixes like valueAB.
        left_edges = sorted({left.removeprefix("@CodeAxisCap ") for left, _, _, _ in rules})
        right_edges = sorted({right.removesuffix("@CodeAxisCap") for _, _, right, _ in rules})
        for letters in range(1, 7):
            body = continuation * letters
            guards.extend(("@CodeAxisLower " + body + edge, group, "") for edge in left_edges)
            guards.extend(("", group, edge + body + "@CodeAxisLower") for edge in right_edges)
        contexts.append(("Operator" + group.removeprefix("CodeAxis"), guards, rules))

    for i, (opening, closing) in enumerate(PAIRS):
        start = f"CodeAxisLeft{i}"
        end = f"CodeAxisRight{i}"
        classes[start] = variants(glyphs, {opening})
        classes[end] = variants(glyphs, {closing})
        rules = []
        for letters in range(1, 13):
            body = "@CodeAxisCap " + "@CodeAxisCapBody " * (letters - 1)
            if lining_figures and letters > 2:
                body = "@CodeAxisCap " + continuation * (letters - 2) + "@CodeAxisCapBody "
            rules.extend((
                ("", start, f" {body}@{end}", raising["CodeAxisEnclosures"]),
                (f"@{start} {body}", end, "", raising["CodeAxisEnclosures"]),
            ))
        # Keep the two sides level when adjacent same-kind delimiters nest.
        guards = [
            (prefix + left, group, right + suffix)
            for left, group, right, _ in rules
            for prefix, suffix in (
                (f"@{start} ", ""), ("", f" @{end}"),
                *((("colon colon ", ""),) if opening == "less.generic" else ()),
            )
        ]
        contexts.append((f"Enclosure{i}", guards, rules))

    def adjustment(delta, group, slope):
        value = delta
        if height_axis is not None and group != "CodeAxisHyphen":
            ratio = .53 if group == "CodeAxisOps" else .5
            reference = otRound(ratio * height)
            locations = (height_axis.minValue, height_axis.defaultValue, height_axis.maxValue)
            samples = [
                f"{height_axis.axisTag}={location:g}:"
                f"{delta + slope * (otRound(ratio * location) - reference)}"
                for location in locations
            ]
            value = "(" + " ".join(samples) + ")"
        return f"<0 {value} 0 0>"

    def contexts_for(label, direction):
        result = []
        for name, guards, rules in contexts:
            lookup = f"CodeAxis{label}{name}"
            result.append(f"lookup {lookup} {{")
            result.extend(f"ignore pos {left}@{group}'{right};" for left, group, right in guards)
            result.extend(
                f"pos {left}@{group}' {adjustment(direction * delta, group, -direction)}{right};"
                for left, group, right, delta in rules
            )
            result.append(f"}} {lookup};")
        return result

    return "\n".join([
        LANGUAGES,
        *(f"@{name} = [{' '.join(sorted(coverage))}];" for name, coverage in classes.items()),
        f"feature {REQUIRED} {{",
        *(f"pos @{group} {adjustment(delta, group, 1)};" for group, delta in lowering.items()),
        *contexts_for("Auto", 1),
        f"}} {REQUIRED};",
        "feature case {",
        *(f"pos @{group} {adjustment(delta, group, -1)};" for group, delta in raising.items()),
        # case levels the entire run. Cancel the inferred lift wherever the
        # always-on lookup already provided it.
        *contexts_for("Explicit", -1),
        "} case;",
    ])


def add_case_positioning(font, *, x_height=False, lining_figures=False, replace=False,
                         height_axis=None):
    if replace:
        current = features(font, "GPOS")
        for tag in (REQUIRED, "case"):
            set_lookups(current[tag], ())
    add_features(font, feature_text(font, x_height=x_height, lining_figures=lining_figures,
                                   height_axis=height_axis), variable=height_axis is not None)
    layout = font["GPOS"].table
    required = next(i for i, record in enumerate(layout.FeatureList.FeatureRecord)
                    if record.FeatureTag == REQUIRED)
    for script in layout.ScriptList.ScriptRecord:
        for lang in [script.Script.DefaultLangSys, *(r.LangSys for r in script.Script.LangSysRecord)]:
            if lang is None:
                continue
            if replace and lang.ReqFeatureIndex == required:
                continue
            if lang.ReqFeatureIndex != 0xFFFF:
                raise ValueError(f"Existing required GPOS feature in {script.ScriptTag}")
            lang.ReqFeatureIndex = required
            lang.FeatureIndex.remove(required)
            lang.FeatureCount = len(lang.FeatureIndex)


def align_x_height(font):
    """Center delimiters and text punctuation on half the lowercase height."""
    add_case_positioning(font, x_height=True, replace=True)
    height = font["OS/2"].sxHeight
    movement = otRound(height / 2) - midpoint(font, "colon")
    semicolon = font["glyf"]["semicolon"]
    upper, = (part for part in semicolon.components if part.glyphName == "diamond.punctuation")
    upper.y += movement
    refresh_bounds(font, "semicolon")


def verify_case_positioning(source, candidate):
    """Verify the release uses the approved position-only transform."""
    with TTFont(source) as prior, TTFont(candidate) as font:
        height, cap_height = prior["OS/2"].sxHeight, prior["OS/2"].sCapHeight
        mixed_operator = otRound(.53 * height) - midpoint(prior, "minus")
        mixed_delimiter = otRound(.565 * height) - midpoint(prior, "minus")
        caps = otRound(cap_height / 2) - midpoint(prior, "minus")
        add_case_positioning(prior)
        for tag in ("cmap", "glyf", "gvar", "hmtx", "HVAR", "fvar", "STAT", "GSUB", "GDEF", "GPOS"):
            assert prior.getTableData(tag) == font.getTableData(tag), (candidate, tag)
    engines = [hb.Font(hb.Face(path.read_bytes())) for path in (source, candidate)]
    samples = (
        ("a=b", (0, mixed_operator, 0), (0, caps, 0), {"calt": False, "kern": False, "liga": False}),
        ("A=B", (0, caps, 0), (0, caps, 0), {}),
        ("A===B", (0, caps, 0), (0, caps, 0), {}),
        ("2+2", (0, mixed_operator, 0), (0, caps, 0), {}),
        ("(a)", (mixed_delimiter, 0, mixed_delimiter), (caps, 0, caps), {}),
        ("(A)", (caps, 0, caps), (caps, 0, caps), {}),
        ("Vec<T>", (0, 0, 0, caps, 0, caps), (0, 0, 0, caps, 0, caps), {}),
        ("A+Bit", (0, mixed_operator, 0, 0, 0), (0, caps, 0, 0, 0), {}),
        ("aAB+B", (0, 0, 0, mixed_operator, 0), (0, 0, 0, caps, 0), {}),
        ("((A))", (mixed_delimiter, mixed_delimiter, 0, mixed_delimiter, mixed_delimiter),
         (caps, caps, 0, caps, caps), {}),
    )
    for weight, width in product((350, 400, 500), (94, 100, 108)):
        for engine in engines:
            engine.set_variations({"wght": weight, "wdth": width})
        for sample, automatic, explicit, flags in samples:
            baseline = shape(engines[0], sample, flags)
            for case, offsets in ((False, automatic), (True, explicit)):
                result = shape(engines[1], sample, flags | {"case": case})
                assert [row[:-1] for row in result] == [row[:-1] for row in baseline], (candidate, sample, flags)
                actual = tuple(new[-1] - old[-1] for old, new in zip(baseline, result, strict=True))
                assert actual == offsets, (candidate, sample, flags, case, actual)


def verify_x_height_alignment(source, candidate):
    """Check the release delta and shape centered punctuation at the axis limits."""
    with TTFont(source) as original, TTFont(candidate) as font:
        align_x_height(original)
        for tag in ("cmap", "glyf", "gvar", "hmtx", "HVAR", "fvar", "STAT", "GSUB", "GDEF", "GPOS"):
            assert original.getTableData(tag) == font.getTableData(tag), (candidate, tag)
        before, after = (hb.Font(hb.Face(path.read_bytes())) for path in (source, candidate))
        x_height = font["OS/2"].sxHeight / 2
        cap = font["OS/2"].sCapHeight / 2
        samples = (
            ("x:x  x::x  x·x  x ∷ x", {}, False),
            ("x :: y", {"ss09": False}, False),
            ("(x) [x] {x} |x|", {}, False),
            ("(x) [x] {x} |x|", {"ss07": True}, False),
            ("Vec::<T> Vec<Vec<T>>", {}, False),
            ("<> [] [<>] <[]> ◇ □", {"cv02": True}, False),
            ("MAX(A) Vec<T>", {}, True),
        )
        for weight, width in product((350, 400, 500), (94, 100, 108)):
            location = {"wght": weight, "wdth": width}
            glyphs = font.getGlyphSet(location=location)
            for engine in (before, after):
                engine.set_variations(location)
            for sample, settings, automatic_cap in samples:
                for explicit in (False, True):
                    flags = settings | {"case": explicit}
                    old, new = (shape(engine, sample, flags) for engine in (before, after))
                    assert [row[:-1] for row in old] == [row[:-1] for row in new], (candidate, sample, flags)
                    center = cap if explicit or automatic_cap else x_height
                    for name, cluster, _, _, _, y in new:
                        if not sample[cluster].isalnum() and (box := ink_bounds(glyphs, name)):
                            assert abs((box[1] + box[3]) / 2 + y - center) <= 1, (
                                candidate, sample, flags, location, name,
                            )
            colon_y = shape(after, ":", {})[0][-1]
            semi_box = ink_bounds(glyphs, "semicolon")
            assert abs(semi_box[3] - ink_bounds(glyphs, "colon")[3] - colon_y) <= 1
            assert semi_box[1] == ink_bounds(glyphs, "comma")[1]
            for control in ("string const", "a + b = c", "x := y", "x?.y"):
                assert shape(before, control, {}) == shape(after, control, {}), (candidate, control)


def align_lining_figures(font):
    """Let full-size digits trigger the cap-height GPOS contexts."""
    add_case_positioning(font, x_height=True, lining_figures=True, replace=True)


def build(font, *, x_height=False, lining_figures=False):
    if lining_figures:
        align_lining_figures(font)
        family = "Daikonic Transit Code Figure Alignment Review"
    elif x_height:
        align_x_height(font)
        family = "Daikonic Transit Code X Height Review"
    else:
        add_case_positioning(font)
        family = FAMILY
    prior = font["name"].getDebugName(16).replace(" ", "")
    replacement = family.replace(" ", "")
    for instance in font["fvar"].instances:
        for record in font["name"].names:
            if record.nameID == instance.postscriptNameID:
                record.string = record.toUnicode().replace(prior, replacement)
    return name_trial(font, family, variable=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--source-dir", type=Path, default=(ROOT / specimen_families()["code"]["font"]).parent)
    review = parser.add_mutually_exclusive_group()
    review.add_argument("--x-height", action="store_true",
                        help="center enclosures and text punctuation in a face with case positioning")
    review.add_argument("--lining-figures", action="store_true",
                        help="include full-size figures in cap-height contexts")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for suffix in ("-VF.ttf", "-Italic-VF.ttf"):
        font = TTFont(args.source_dir / ("DaikonicTransitCode" + suffix))
        name = build(font, x_height=args.x_height, lining_figures=args.lining_figures)
        font.save(args.output / (name + ".ttf"))


if __name__ == "__main__":
    main()
