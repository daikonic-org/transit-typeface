"""Compare a width-first boundary fit with the released Transit Code spacing."""

from argparse import ArgumentParser
from collections import defaultdict
from itertools import product
import json
from pathlib import Path
from string import ascii_lowercase

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables
import uharfbuzz as hb

from code_boundary_spacing import add_inward_boundary_spacing
from code_capital_spacing import minimum_pair_clearances
from code_weight_width_trial import name_trial, sanitize
from code_working_spacing import SPACING_PATH, glyph_class
from feature_routing import features, set_lookups
from font_feature_tools import layout_lookup_records
from specimens import ROOT
from check_code_rebuild import RECIPE_PATH, shape as shape_text


APPROVED_SOURCE = ROOT / "releases/1.4.0/code/VF"

WIDTH_SHIFT = 26
STEM_SHIFT = 36
CLEARANCE_WITH_EXISTING_FIT = 76


def remove_released_passes(font, refinement, *, strengths=None):
    """Recognize the released edge-lookup pairs by their structure and shifts."""
    layout = font["GPOS"].table
    lookups = layout.LookupList.Lookup
    kern = features(font, "GPOS")["kern"]

    def tables(index):
        return [getattr(t, "ExtSubTable", t) for t in lookups[index].SubTable]

    def is_edge_lookup(index, direction, amounts):
        subs = tables(index)
        if any(not isinstance(sub, otTables.ChainContextPos) or sub.Format != 3 for sub in subs):
            return False
        refs = {item.LookupListIndex for item in layout_lookup_records(subs)}
        if len(refs) < 2:
            return False
        shifts = set()
        for ref in refs:
            for sub in tables(ref):
                if not isinstance(sub, otTables.SinglePos) or sub.Format != 1 or sub.ValueFormat not in (1, 17):
                    return False
                shifts.add(sub.Value.XPlacement * direction)
        return shifts == amounts and any(
            not sub.PosCount and (sub.BacktrackGlyphCount, sub.LookAheadGlyphCount) == (1, 1)
            for sub in subs
        )

    old = set()
    strengths = strengths or (refinement["narrow_boundary_shift"], refinement["directional_boundaries"]["shift"])
    for sign, amount in product((-1, 1), set(strengths)):
        matches = {index for index in kern.LookupListIndex
                   if is_edge_lookup(index, sign, {amount, amount // 2})}
        if len(matches) != strengths.count(amount):
            raise ValueError(f"Could not identify the released Code boundary lookups: {sorted(matches)}")
        old.update(matches)
    set_lookups(kern, set(kern.LookupListIndex) - old)


def add_boundary_pass(font, label, shifts):
    """Use the existing exposed-edge fitter with one glyph class per shift."""
    by_shift = defaultdict(lambda: defaultdict(set))
    for (left, right), shift in shifts.items():
        by_shift[shift][left].add(right)
    for shift, neighbors in sorted(by_shift.items()):
        left_groups = defaultdict(list)
        for left, right in neighbors.items():
            left_groups[tuple(sorted(right))].append(left)
        groups = [(sorted(left), right) for right, left in sorted(left_groups.items())]
        add_inward_boundary_spacing(font, f"{label}{shift}", groups, shift, contextual=True, feature="kern")


def spacing_passes(font, width_classes, refinement):
    letters = glyph_class(font, ascii_lowercase).split()
    stems = set(glyph_class(font, width_classes["WidthStem"]).split())
    narrow = set(glyph_class(font, width_classes["WidthNarrow"]).split())
    directions = refinement["directional_boundaries"]
    shape_pairs = {
        pair for first, second in (("convex_right", "concave_left"), ("concave_right", "convex_left"))
        for pair in product(glyph_class(font, directions[first]).split(), glyph_class(font, directions[second]).split())
    }
    candidates = {
        pair: STEM_SHIFT if stems.intersection(pair) else WIDTH_SHIFT
        for pair in product(letters, repeat=2) if (stems | narrow).intersection(pair)
    }
    minimum = minimum_pair_clearances(font, candidates.keys() | shape_pairs)
    width, shape = {}, {}
    for pair, gap in minimum.items():
        width_shift = candidates.get(pair, 0)
        shape_shift = directions["shift"] if pair in shape_pairs else 0
        if width_shift and gap >= CLEARANCE_WITH_EXISTING_FIT + width_shift + shape_shift:
            width[pair] = width_shift
        if shape_shift and gap >= CLEARANCE_WITH_EXISTING_FIT + width.get(pair, 0) + shape_shift:
            shape[pair] = shape_shift
    return width, shape


def apply_boundary_spacing(font, *, with_shape=True):
    """Fit the first and last identifier pairs using width followed by shape."""
    refinement = json.loads(SPACING_PATH.read_text())
    layout = json.loads(RECIPE_PATH.read_text())["layout_review"]["edge_spacing"]
    style = "italic" if font["head"].macStyle & 2 else "upright"
    remove_released_passes(font, refinement)
    width, shape = spacing_passes(font, layout[style]["classes"], refinement)
    add_boundary_pass(font, "EdgeWidth", width)
    if with_shape:
        add_boundary_pass(font, "EdgeShape", shape)


def verify_boundary_spacing(source, candidate):
    with TTFont(source) as baseline, TTFont(candidate) as font:
        apply_boundary_spacing(baseline)
        for tag in ("cmap", "glyf", "gvar", "hmtx", "HVAR", "fvar", "STAT", "GSUB", "GDEF", "GPOS"):
            assert baseline.getTableData(tag) == font.getTableData(tag), (candidate, tag)

    before, after = (hb.Font(hb.Face(path.read_bytes())) for path in (source, candidate))
    gaps = (("string", 0, 18), ("const", 3, 18), ("exit", 2, 36), ("item", 0, 36), ("write", 2, 0))
    for weight, width in product((350, 400, 500), (94, 100, 108)):
        for engine in (before, after):
            engine.set_variations({"wght": weight, "wdth": width})
        for text, index, closure in gaps:
            old, new = (shape_text(engine, text, {}) for engine in (before, after))
            assert [row[:4] + row[5:] for row in old] == [row[:4] + row[5:] for row in new], (text, weight, width)
            actual = new[index][4] - new[index + 1][4] - old[index][4] + old[index + 1][4]
            assert actual == closure, (text, weight, width, actual)
            assert shape_text(before, text, {"kern": False}) == shape_text(after, text, {"kern": False})
        for flags in ({}, {"case": True}):
            assert shape_text(before, "A == B; MAX(A)", flags) == shape_text(after, "A == B; MAX(A)", flags)


def build(source, output):
    output.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-Italic"):
        path = source / f"DaikonicTransitCode{suffix}-VF.ttf"
        for variant, with_shape in (("Width Review", False), ("Boundary Review", True)):
            with TTFont(path, recalcTimestamp=False) as cut:
                apply_boundary_spacing(cut, with_shape=with_shape)
                family = f"Daikonic Transit Code {variant}"
                ps_name = name_trial(cut, family, variable=True)
                for instance in cut["fvar"].instances:
                    for record in cut["name"].names:
                        if record.nameID == instance.postscriptNameID:
                            record.string = record.toUnicode().replace("DaikonicTransitCode", family.replace(" ", ""), 1)
                target = output / (ps_name + ".ttf")
                cut.save(target)
                sanitize(target)
                print(target, flush=True)

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--source", type=Path, default=APPROVED_SOURCE)
    args = parser.parse_args()
    build(args.source, args.output)
