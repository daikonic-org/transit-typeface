"""Build the upright and italic Transit Code x-height review fonts."""

from argparse import ArgumentParser
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from unicodedata import category, name as unicode_name, normalize

from fontTools.misc.roundTools import otRound
from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.ttLib.tables._f_v_a_r import Axis
from fontTools.varLib.builder import buildVarDevTable
from fontTools.varLib.models import normalizeValue
from fontTools.varLib.varStore import OnlineVarStoreBuilder, VarStoreInstancer
import uharfbuzz as hb

from check_code_rebuild import shape
from code_case_positioning import add_case_positioning, ink_bounds
from code_outlines import refresh_bounds
from code_punctuation_ink import add_punctuation_ink
from code_weight_width_trial import name_trial, sanitize
from feature_routing import features, first_glyphs, set_lookups, substitution_outputs
from font_feature_tools import TEMP_GLYPH_PREFIX, append_layout_variations, label_stylistic_set
from optical_study import append_axis_to_store


ROOT = Path(__file__).resolve().parents[1]
FAMILY = "Daikonic Transit Code X Height Trial"
AXIS_TAG = "XHGT"
ENDPOINTS = ((480, (-1, -1, 0)), (570, (0, 1, 1)))
TALL_HEIGHT = 540
SUPPORTS = [{AXIS_TAG: support} for _, support in ENDPOINTS]
STEM = "DaikonicTransitCode"
STATIC_LETTERS = "fl"
STRAIGHT_QUOTE_EXTRA_GAP = 40


def add_axis(font):
    low, high = [height for height, _ in ENDPOINTS]
    return append_design_axis(font, AXIS_TAG, "X-height", low, font["OS/2"].sxHeight, high)


def append_design_axis(font, tag, name, low, default, high, *, hidden=False):
    axis = Axis()
    axis.axisTag = tag
    axis.minValue, axis.defaultValue, axis.maxValue = low, default, high
    axis.axisNameID = font["name"].addName(name)
    axis.flags = int(hidden)
    font["fvar"].axes.append(axis)
    for instance in font["fvar"].instances:
        instance.coordinates[axis.axisTag] = axis.defaultValue
    if "avar" in font:
        font["avar"].segments[axis.axisTag] = {-1: -1, 0: 0, 1: 1}

    stat = font["STAT"].table
    record = otTables.AxisRecord()
    record.AxisTag, record.AxisNameID = axis.axisTag, axis.axisNameID
    record.AxisOrdering = max(item.AxisOrdering for item in stat.DesignAxisRecord.Axis) + 1
    stat.DesignAxisRecord.Axis.append(record)
    stat.DesignAxisCount = len(stat.DesignAxisRecord.Axis)
    for tag in ("GDEF", "HVAR", "VVAR", "MVAR"):
        store = getattr(font[tag].table, "VarStore", None) if tag in font else None
        if store:
            append_axis_to_store(store)
    return axis


def add_tall_instance(font):
    fvar = font["fvar"]
    defaults = {axis.axisTag: axis.defaultValue for axis in fvar.axes}
    regular = next(instance for instance in fvar.instances if instance.coordinates == defaults)
    tall = deepcopy(regular)
    tall.coordinates[AXIS_TAG] = TALL_HEIGHT
    italic = " Italic" if font["head"].macStyle & 2 else ""
    style = "Regular Tall" + italic
    family = font["name"].getDebugName(16).replace(" ", "")
    tall.subfamilyNameID = font["name"].addName(style)
    tall.postscriptNameID = font["name"].addName(family + "-" + style.replace(" ", ""))
    fvar.instances.append(tall)

    stat = font["STAT"].table
    for height, label, flags in ((defaults[AXIS_TAG], "Normal", 2), (TALL_HEIGHT, "Tall", 0)):
        value = otTables.AxisValue()
        value.Format = 1
        value.AxisIndex = stat.DesignAxisCount - 1
        value.Value = height
        value.Flags = flags
        value.ValueNameID = font["name"].addName(label)
        stat.AxisValueArray.AxisValue.append(value)
    stat.AxisValueCount = len(stat.AxisValueArray.AxisValue)


def lowercase_parts(font):
    cmap = font.getBestCmap()
    lower = {glyph for cp, glyph in cmap.items() if chr(cp).islower()
             and unicode_name(chr(cp), "").startswith("LATIN")
             and not normalize("NFD", chr(cp)).startswith(tuple(STATIC_LETTERS))}
    marks = {glyph for cp, glyph in cmap.items() if category(chr(cp)).startswith("M")}
    glyf = font["glyf"]
    roots = {name for name in glyf.glyphs if name.split(".")[0] in lower
             and (not name.endswith(".joined") or name == "t.joined")}
    roots.update({"t_t"} & glyf.glyphs.keys())

    def visit(glyph):
        if glyf[glyph].isComposite():
            for component in glyf[glyph].components:
                donor = component.glyphName
                if donor not in parts and donor.split(".")[0] not in marks:
                    parts.add(donor)
                    visit(donor)

    parts = set(roots)
    for glyph in roots:
        visit(glyph)
    return parts


def t_forms(font):
    return {glyph for cp, glyph in font.getBestCmap().items()
            if normalize("NFD", chr(cp)).startswith("t") and chr(cp).islower()
            } | {"t.joined", "t_t"}


def height_factor(y, x_height, ascender_top):
    # Keep the base and the top stroke zones intact. Absorb the change in
    # the body, then fade back to zero at the top of a true ascender.
    if ascender_top >= x_height + 90 and y > x_height:
        return max(0, (ascender_top - y) / (ascender_top - x_height))
    return min(1, max(0, (y - 100) / (x_height - 200)))


def outline_height_variations(factors, x_height):
    return [
        TupleVariation(support, [(0, otRound(factor * (height - x_height))) for factor in factors]
                       + [(0, 0)] * 4)
        for (height, _), support in zip(ENDPOINTS, SUPPORTS, strict=True)
    ]


def add_outlines(font, axis):
    selected = lowercase_parts(font)
    glyphs = font.getGlyphSet()
    glyf = font["glyf"]
    bounds = {name: ink_bounds(glyphs, name) for name in selected}
    movable_tops = t_forms(font)
    ascenders = {name: ink[3] for name, ink in bounds.items() if ink and name not in movable_tops}
    x_height = axis.defaultValue
    composites_with_raised_marks = set()
    for name in sorted(selected):
        glyph = glyf[name]
        if bounds[name] is None:
            continue
        if glyph.isComposite():
            base_top = max((bounds[part.glyphName][3] + part.y for part in glyph.components
                            if bounds.get(part.glyphName)), default=x_height)
            factors = []
            for part in glyph.components:
                donor, matrix = part.getComponentInfo()
                factor = 0
                if donor not in selected:
                    mark = ink_bounds(glyphs, donor)
                    if mark and mark[1] * matrix[3] + part.y > x_height / 2:
                        base_ascender = (0 if name in movable_tops else base_top)
                        factor = height_factor(base_top, x_height, base_ascender)
                factors.append(factor)
            if any(factors):
                composites_with_raised_marks.add(name)
        else:
            factors = [height_factor(y, x_height, ascenders.get(name, 0)) for _, y in glyph.coordinates]
        if any(factors):
            font["gvar"].variations.setdefault(name, []).extend(outline_height_variations(factors, x_height))
    return bounds, ascenders, composites_with_raised_marks


def new_store(font):
    builder = OnlineVarStoreBuilder([axis.axisTag for axis in font["fvar"].axes])
    builder.setSupports(SUPPORTS)
    return builder


def add_mark_positions(font, axis, bounds, ascenders, composites_with_raised_marks):
    gdef = font["GDEF"].table
    offset = len(gdef.VarStore.VarData) << 16
    builder = new_store(font)
    visited = set()
    for lookup in font["GPOS"].table.LookupList.Lookup:
        for wrapped in lookup.SubTable:
            table = getattr(wrapped, "ExtSubTable", wrapped)
            if not hasattr(table, "BaseArray"):
                continue
            for name, record in zip(table.BaseCoverage.glyphs, table.BaseArray.BaseRecord):
                if not bounds.get(name):
                    continue
                for anchor in record.BaseAnchor:
                    if anchor is None or id(anchor) in visited:
                        continue
                    factor = (1 if name in composites_with_raised_marks and anchor.YCoordinate >= axis.defaultValue
                              else height_factor(anchor.YCoordinate, axis.defaultValue, ascenders.get(name, 0)))
                    deltas = [otRound(factor * (height - axis.defaultValue)) for height, _ in ENDPOINTS]
                    if any(deltas):
                        if getattr(anchor, "YDeviceTable", None) is not None:
                            raise ValueError(f"Existing vertical mark variation for {name}")
                        anchor.Format = 3
                        anchor.XDeviceTable = getattr(anchor, "XDeviceTable", None)
                        anchor.YDeviceTable = buildVarDevTable(offset + builder.storeDeltas(deltas))
                        visited.add(id(anchor))
    append_layout_variations(font, builder.finish())


def add_x_height_metric(font, axis):
    builder = new_store(font)
    record = otTables.MetricsValueRecord()
    record.ValueTag = "xhgt"
    record.VarIdx = builder.storeDeltas([height - axis.defaultValue for height, _ in ENDPOINTS])
    table = otTables.MVAR()
    table.Version = 0x00010000
    table.Reserved = 0
    table.ValueRecordSize = 8
    table.ValueRecordCount = 1
    table.ValueRecord = [record]
    table.VarStore = builder.finish()
    font["MVAR"] = newTable("MVAR")
    font["MVAR"].table = table


def make_hairlining_opt_in(font):
    face = features(font, "GSUB")
    if "ss07" not in face:
        return
    lookups = font["GSUB"].table.LookupList.Lookup
    toggle = set(face["ss07"].LookupListIndex)
    route_prefix = TEMP_GLYPH_PREFIX + "route."
    aliases = {name for index in toggle for name in first_glyphs(lookups[index])
               if name.startswith(route_prefix)}
    drawing = {index for index in toggle if not first_glyphs(lookups[index]) & aliases}
    if not aliases or not drawing or not any(
        name.endswith(".hairline") for index in drawing for name in substitution_outputs(lookups, index)
    ):
        raise ValueError("Expected the released hairlining flip lookups")
    contextual = set(face["calt"].LookupListIndex)
    starters = {index for index in contextual - toggle
                if set(substitution_outputs(lookups, index)) & aliases}
    if not starters:
        raise ValueError("Expected contextual hairlining routing")
    set_lookups(face["calt"], contextual - toggle - starters)
    set_lookups(face["ss07"], drawing)
    label_stylistic_set(font, "ss07", "Hairlining")
    positions = features(font, "GPOS")
    if "ss07" in positions:
        set_lookups(positions["calt"], set(positions["calt"].LookupListIndex)
                    - set(positions["ss07"].LookupListIndex))


def widen_straight_quote(font):
    halves = sorted(font["glyf"]["quotedbl"].components, key=lambda part: part.x)
    if [part.glyphName for part in halves] != ["quotesingle", "quotesingle"]:
        raise ValueError("Expected the straight double quote to reuse two single quotes")
    half_gap = STRAIGHT_QUOTE_EXTRA_GAP // 2
    halves[0].x -= half_gap
    halves[1].x += half_gap
    refresh_bounds(font, "quotedbl")


def drawing(glyph_set, name):
    pen = RecordingPen()
    glyph_set[name].draw(pen)
    return pen.value


def verify(source, result):
    before, after = TTFont(source), TTFont(result)
    punctuated = TTFont(source)
    punctuated.ensureDecompiled()
    add_punctuation_ink(punctuated)
    if next(axis for axis in after["fvar"].axes if axis.axisTag == "wght").minValue == 250:
        from extend_light_weight import extend_light_weight

        references = []
        for reference in (before, punctuated):
            extend_light_weight(reference)
            buffer = BytesIO()
            reference.save(buffer)
            buffer.seek(0)
            references.append(TTFont(buffer))
        before, punctuated = references
    before_hb, after_hb = [hb.Font(hb.Face(path.read_bytes())) for path in (source, result)]
    cmap = before.getBestCmap()
    invariant = {glyph for cp, glyph in cmap.items() if chr(cp).isupper()
                 or normalize("NFD", chr(cp)).startswith(tuple(STATIC_LETTERS))}
    invariant.update({"f_f", "l_l", "fi", "fl"})
    axis = next(axis for axis in after["fvar"].axes if axis.axisTag == AXIS_TAG)
    tall, = [instance for instance in after["fvar"].instances
             if instance.coordinates[AXIS_TAG] == TALL_HEIGHT]
    assert tall.coordinates == {"wght": 400, "wdth": 100, AXIS_TAG: TALL_HEIGHT}
    assert after["name"].getDebugName(tall.subfamilyNameID).startswith("Regular Tall")
    metric, = after["MVAR"].table.ValueRecord
    has_hairlining = "ss07" in features(before, "GSUB")
    for weight in (350, 400, 500):
        for width in (94, 100, 108):
            location = {"wght": weight, "wdth": width}
            original = before.getGlyphSet(location=location)
            with_punctuation = punctuated.getGlyphSet(location=location)
            before_hb.set_variations(location)
            samples = ("fn filter<'a>(value: i32) -> Vec<&'a str>", "let x = (a + b)::d;",
                       "A + B [ABC] (123) 1 × 2", "a: b::c ∷ x · y", "é e\u0301 ĺ l\u0301")
            default_before = {"ss07": has_hairlining}
            reference = {sample: shape(before_hb, sample, default_before) for sample in samples}
            for height in (480, 506, TALL_HEIGHT, ENDPOINTS[-1][0]):
                adjusted = location | {AXIS_TAG: height}
                glyphs = after.getGlyphSet(location=adjusted)
                after_hb.set_variations(adjusted)
                assert ink_bounds(glyphs, "x")[1::2] == (0, height), adjusted
                for name in ("t", "t_t", "t.joined", "tcaron"):
                    bottom, top = ink_bounds(glyphs, name)[1::2]
                    old_bottom, old_top = ink_bounds(original, name)[1::2]
                    assert (bottom, top) == (old_bottom, old_top + height - axis.defaultValue), (name, adjusted)
                normalized = normalizeValue(height, (axis.minValue, axis.defaultValue, axis.maxValue))
                metrics = VarStoreInstancer(after["MVAR"].table.VarStore, after["fvar"].axes,
                                            {AXIS_TAG: normalized})
                assert after["OS/2"].sxHeight + metrics[metric.VarIdx] == height
                for name in before.getGlyphOrder():
                    assert glyphs[name].width == original[name].width, (name, adjusted)
                    if name == "quotedbl":
                        left, bottom, right, top = ink_bounds(original, name)
                        half_gap = STRAIGHT_QUOTE_EXTRA_GAP // 2
                        assert ink_bounds(glyphs, name) == (left - half_gap, bottom, right + half_gap, top)
                    elif name in invariant:
                        assert drawing(glyphs, name) == drawing(original, name), (name, adjusted)
                    elif height == 506:
                        assert drawing(glyphs, name) == drawing(with_punctuation, name), (name, adjusted)
                for sample, original_run in reference.items():
                    trial = shape(after_hb, sample, {})
                    for record, old in zip(trial, original_run, strict=True):
                        assert record[:5] == old[:5], (sample, adjusted)
                    if height == 506 or sample.startswith("A +"):
                        assert trial == original_run, (sample, adjusted, trial, original_run)
                for sample, glyph in (("a:b", "colon"), ("a::b", "colon"), ("(abc)", "parenleft")):
                    original_run = shape(before_hb, sample, default_before)
                    trial = shape(after_hb, sample, {})
                    for record, old in zip(trial, original_run, strict=True):
                        if record[0].split(".")[0] == glyph:
                            assert record[-1] - old[-1] == otRound(height / 2) - 253, (sample, adjusted)
                for sample in ("(ABC)", "a + b", "a::b", "A + B"):
                    assert shape(after_hb, sample, {"case": 1}) == shape(
                        before_hb, sample, default_before | {"case": 1})
                original_run = shape(before_hb, "x\u0301 l\u0301", {})
                trial = shape(after_hb, "x\u0301 l\u0301", {})
                assert trial[1][-1] - original_run[1][-1] == height - axis.defaultValue
                assert trial[2:] == original_run[2:]
            if has_hairlining:
                after_hb.set_variations(location)
                for calt in (True, False):
                    for enabled in (True, False):
                        for sample in ("(x) [x] {x}", "let f = |x| (x)", "path::<Vec<&'a str>>()"):
                            old = shape(before_hb, sample, {"calt": calt, "ss07": enabled != calt})
                            new = shape(after_hb, sample, {"calt": calt, "ss07": enabled})
                            assert new == old, (sample, calt, enabled, new, old)


def apply_x_height_review(font):
    font.ensureDecompiled()
    add_punctuation_ink(font)
    axis = add_axis(font)
    add_tall_instance(font)
    bounds, ascenders, composites = add_outlines(font, axis)
    add_mark_positions(font, axis, bounds, ascenders, composites)
    add_case_positioning(font, x_height=True, lining_figures=True, replace=True, height_axis=axis)
    make_hairlining_opt_in(font)
    widen_straight_quote(font)
    add_x_height_metric(font, axis)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--source", type=Path, default=ROOT / "releases/1.4.3/code/VF")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for suffix in ("-VF.ttf", "-Italic-VF.ttf"):
        source = args.source / (STEM + suffix)
        font = TTFont(source)
        apply_x_height_review(font)
        ps_name = name_trial(font, FAMILY, variable=True)
        for instance in font["fvar"].instances:
            style = font["name"].getDebugName(instance.subfamilyNameID)
            instance.postscriptNameID = font["name"].addName(
                f"{FAMILY.replace(' ', '')}-{style.replace(' ', '')}")
        output = args.output / (ps_name + ".ttf")
        font.save(output)
        sanitize(output)
        verify(source, output)
        print(output, flush=True)


if __name__ == "__main__":
    main()
