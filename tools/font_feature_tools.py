"""Shared compatible glyph composition and additive OpenType feature construction."""

from copy import deepcopy
import itertools
from collections import deque
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.varLib.models import VariationModel, normalizeLocation
from fontTools.misc.roundTools import otRound
from fontTools.varLib.iup import iup_delta
from fontTools.varLib.varStore import NO_VARIATION_INDEX


TEMP_GLYPH_PREFIX = "temp."


def inherit_pair_positioning(font, aliases, *, replace=False, lookup_indices=None):
    """Copy both sides of an existing pair-positioning reference to other glyphs."""
    targets = {source: (names,) if isinstance(names, str) else tuple(names)
               for source, names in aliases.items()}
    receivers = {name for names in targets.values() for name in names}
    sort = font.getGlyphID
    lookups = font["GPOS"].table.LookupList.Lookup
    indices = range(len(lookups)) if lookup_indices is None else lookup_indices
    for index in indices:
        for wrapped in lookups[index].SubTable:
            table = getattr(wrapped, "ExtSubTable", wrapped)
            if not hasattr(table, "ValueFormat2"):
                continue
            if table.Format == 1:
                rows = dict(zip(table.Coverage.glyphs, table.PairSet))
                for row in rows.values():
                    pair_records = [record for record in row.PairValueRecord
                                    if not replace or record.SecondGlyph not in receivers]
                    for record in row.PairValueRecord:
                        for target in targets.get(record.SecondGlyph, ()):
                            added = deepcopy(record)
                            added.SecondGlyph = target
                            pair_records.append(added)
                    row.PairValueRecord = sorted(pair_records, key=lambda record: sort(record.SecondGlyph))
                    row.PairValueCount = len(pair_records)
                if replace:
                    rows = {left: row for left, row in rows.items()
                            if left not in receivers and row.PairValueCount}
                rows.update({name: rows[source] for source, names in targets.items()
                             if source in rows for name in names})
                table.Coverage.glyphs = sorted(rows, key=sort)
                table.PairSet = [rows[name] for name in table.Coverage.glyphs]
                table.PairSetCount = len(table.PairSet)
            elif table.Format == 2:
                for classes in (table.ClassDef1, table.ClassDef2):
                    definitions = classes.classDefs
                    if replace:
                        for name in receivers:
                            definitions.pop(name, None)
                    definitions.update({name: definitions[source] for source, names in targets.items()
                                        if source in definitions for name in names})
                coverage = set(table.Coverage.glyphs)
                if replace:
                    coverage.difference_update(receivers)
                table.Coverage.glyphs = sorted(
                    coverage | {name for source in coverage if source in targets for name in targets[source]},
                    key=sort,
                )


def layout_lookup_records(value):
    if isinstance(value, (otTables.SubstLookupRecord, otTables.PosLookupRecord)):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from layout_lookup_records(item)
    elif hasattr(value, "__dict__"):
        for item in vars(value).values():
            yield from layout_lookup_records(item)


def feature_subtables(font, *, contextual=False):
    if "GSUB" not in font:
        return
    table = font["GSUB"].table
    for record in table.FeatureList.FeatureRecord:
        pending = deque(record.Feature.LookupListIndex)
        visited = set()
        while pending:
            index = pending.popleft()
            if contextual and index in visited:
                continue
            visited.add(index)
            for subtable in table.LookupList.Lookup[index].SubTable:
                subtable = getattr(subtable, "ExtSubTable", subtable)
                yield record.FeatureTag, subtable
                if contextual:
                    pending.extend(item.LookupListIndex for item in layout_lookup_records(subtable))


def expanded_variations(font, name):
    coordinates = ends = None
    result = {}
    for v in font["gvar"].variations.get(name, []):
        key = tuple(sorted(v.axes.items()))
        values = v.coordinates
        if None in values:
            if coordinates is None:
                vmetrics = font["vmtx"].metrics if "vmtx" in font else None
                coordinates, controls = font["glyf"]._getCoordinatesAndControls(
                    name, font["hmtx"].metrics, vmetrics
                )
                # Each composite component is a separate point for IUP.
                ends = controls.endPts
                if controls.numberOfContours < 1:
                    ends = list(range(len(ends)))
            values = iup_delta(values, coordinates, ends)
        if key not in result:
            result[key] = [(0, 0)] * len(values)
        result[key] = [(a + c, b + d) for (a, b), (c, d) in zip(result[key], values)]
    return result


def append_glyph(font, name, glyph, variations, advance, metric_source=None):
    # Decode gvar against the original glyph count before extending the order.
    gvar = font["gvar"]
    order = font.getGlyphOrder()
    if name not in order:
        font.setGlyphOrder(order + [name])
    font["glyf"][name] = glyph
    if glyph.numberOfContours:
        glyph.recalcBounds(font["glyf"])
    font["hmtx"][name] = (round(advance), glyph.xMin if glyph.numberOfContours else 0)
    gvar.variations[name] = variations
    if "HVAR" in font:
        table = font["HVAR"].table
        if table.AdvWidthMap is None:
            table.AdvWidthMap = otTables.VarIdxMap()
            table.AdvWidthMap.mapping = {n: i for i, n in enumerate(order)}
        if metric_source:
            table.AdvWidthMap.mapping[name] = table.AdvWidthMap.mapping[metric_source]
        else:
            if not hasattr(font, "_constant_advance_index"):
                from fontTools.varLib.builder import buildVarData

                store = table.VarStore
                font._constant_advance_index = len(store.VarData) << 16
                store.VarData.append(buildVarData([], [[]], optimize=False))
                store.VarDataCount = len(store.VarData)
            table.AdvWidthMap.mapping[name] = font._constant_advance_index
        for attr in ["LsbMap", "RsbMap"]:
            mapping = getattr(table, attr, None)
            if mapping is not None:
                mapping.mapping[name] = mapping.mapping.get(metric_source or "space", 0)
    if "GDEF" in font and font["GDEF"].table.GlyphClassDef:
        font["GDEF"].table.GlyphClassDef.classDefs[name] = 1
    font["maxp"].numGlyphs = len(font.getGlyphOrder())


def sync_variable_advances(font, names):
    """Match gvar advance deltas to HVAR for the supplied TrueType glyphs."""
    hvar = font["HVAR"].table
    store = hvar.VarStore
    axis_tags = [axis.axisTag for axis in font["fvar"].axes]
    supports = [
        tuple(sorted((tag, (axis.StartCoord, axis.PeakCoord, axis.EndCoord))
                     for tag, axis in zip(axis_tags, region.VarRegionAxis, strict=True) if axis.PeakCoord))
        for region in store.VarRegionList.Region
    ]
    variations = font["gvar"].variations
    for name in sorted(names, key=font.getGlyphID):
        width_index = hvar.AdvWidthMap.mapping[name] if hvar.AdvWidthMap else font.getGlyphID(name)
        deltas = {}
        if width_index != NO_VARIATION_INDEX:
            data = store.VarData[width_index >> 16]
            for index, delta in zip(data.VarRegionIndex, data.Item[width_index & 0xFFFF], strict=True):
                key = supports[index]
                deltas[key] = deltas.get(key, 0) + delta
        for key, points in expanded_variations(font, name).items():
            deltas[key] = deltas.get(key, 0) - (points[-3][0] - points[-4][0])
        if any(deltas.values()):
            glyph = font["glyf"][name]
            count = len(glyph.components) if glyph.isComposite() else len(getattr(glyph, "coordinates", ()))
            variations[name].extend(
                TupleVariation(dict(key), [(0, 0)] * (count + 1) + [(delta, 0), (0, 0), (0, 0)])
                for key, delta in sorted(deltas.items()) if delta
            )


def compose(font, name, parts, advance, metric_source=None, sum_metrics=False):
    """Compose affine copies, retaining the sources' complete variation functions."""
    glyph = Glyph()
    glyph.numberOfContours = 0
    glyph.coordinates = GlyphCoordinates()
    glyph.flags = bytearray()
    glyph.endPtsOfContours = []
    sources = []
    supports = {}
    for source, sx, sy, tx, ty in parts:
        old = font["glyf"][source]
        offset = len(glyph.coordinates)
        glyph.coordinates.extend(
            [(otRound(x * sx + tx), otRound(y * sy + ty)) for x, y in old.coordinates]
        )
        glyph.flags.extend(old.flags)
        glyph.endPtsOfContours.extend(end + offset for end in old.endPtsOfContours)
        glyph.numberOfContours += old.numberOfContours
        variations = {
            key: TupleVariation(dict(key), values)
            for key, values in expanded_variations(font, source).items()
        }
        supports.update({key: dict(key) for key in variations})
        sources.append((old, sx, sy, variations))
    # OVERLAP_SIMPLE is legal only on the first point of a simple glyph.
    # A later composed component can carry it on its own first point.
    overlap = any(flag & 0x40 for flag in glyph.flags)
    glyph.flags = bytearray(flag & ~0x40 for flag in glyph.flags)
    if overlap and glyph.flags:
        glyph.flags[0] |= 0x40
    from fontTools.ttLib.tables.ttProgram import Program

    glyph.program = Program()
    glyph.program.fromBytecode(b"")
    output = []
    for key, axes in supports.items():
        coordinates = []
        prefix = 0
        for old, sx, sy, variations in sources:
            values = (
                variations[key].coordinates[:-4]
                if key in variations
                else [(0, 0)] * len(old.coordinates)
            )
            coordinates.extend(
                None if v is None else (otRound(v[0] * sx + prefix), otRound(v[1] * sy))
                for v in values
            )
            if sum_metrics and key in variations:
                phantom = variations[key].coordinates[-4:]
                prefix += phantom[1][0] - phantom[0][0]
        coordinates += [(0, 0), (otRound(prefix), 0), (0, 0), (0, 0)]
        if metric_source and key in sources[0][3]:
            coordinates[-4:] = deepcopy(sources[0][3][key].coordinates[-4:])
        output.append(TupleVariation(axes, coordinates))
    append_glyph(font, name, glyph, output, advance, metric_source)
    if sum_metrics:
        from fontTools.varLib.builder import buildVarRegion, buildVarData

        store = font["HVAR"].table.VarStore
        indices = []
        values = []
        for variation in output:
            delta = variation.coordinates[-3][0]
            if delta:
                indices.append(len(store.VarRegionList.Region))
                store.VarRegionList.Region.append(
                    buildVarRegion(
                        variation.axes, [a.axisTag for a in font["fvar"].axes]
                    )
                )
                values.append(delta)
        if indices:
            outer = len(store.VarData)
            store.VarData.append(buildVarData(indices, [values], optimize=False))
            store.VarRegionList.RegionCount = len(store.VarRegionList.Region)
            store.VarDataCount = len(store.VarData)
            font["HVAR"].table.AdvWidthMap.mapping[name] = outer << 16


def variation_value(locations, values):
    rounded = tuple(map(otRound, values))
    if len(set(rounded)) == 1:
        return str(rounded[0])
    entries = []
    for location, value in zip(locations, rounded, strict=True):
        axes = ",".join(f"{tag}={coordinate:g}" for tag, coordinate in location.items())
        entries.append(f"{axes}:{value}")
    return "(" + " ".join(entries) + ")"


def master_locations(font):
    triples = {
        a.axisTag: (a.minValue, a.defaultValue, a.maxValue) for a in font["fvar"].axes
    }
    values = []
    for a in font["fvar"].axes:
        # A hidden, derived coordinate is supplied by avar2. Sweeping it as
        # an independent input can produce duplicate normalized locations.
        if a.flags & 1 and "avar" in font and font["avar"].majorVersion == 2:
            values.append([a.defaultValue])
            continue
        values.append(
            sorted(
                {a.minValue, a.defaultValue, a.maxValue}
                | {i.coordinates[a.axisTag] for i in font["fvar"].instances}
            )
        )
    locations = [dict(zip(triples, v)) for v in itertools.product(*values)]
    return triples, locations


def from_paths(font, name, locations, paths, advance):
    from compatibility import compatible_masters

    glyphs, missing = compatible_masters(paths)
    assert not missing, (name, missing)
    triples = {
        a.axisTag: (a.minValue, a.defaultValue, a.maxValue) for a in font["fvar"].axes
    }
    normalized = [
        {k: v for k, v in normalizeLocation(loc, triples).items() if v}
        for loc in locations
    ]
    model = VariationModel(normalized, axisOrder=list(triples))
    default = normalized.index({})
    coords = [GlyphCoordinates(list(g.coordinates) + [(0, 0)] * 4) for g in glyphs]
    deltas = model.getDeltas(coords)
    variations = [
        TupleVariation(support, [(otRound(x), otRound(y)) for x, y in delta])
        for delta, support in zip(deltas, model.supports)
        if support
    ]
    append_glyph(font, name, glyphs[default], variations, advance)


def remap_lookup_records(value, offset, start=0):
    """Shift nested lookup references when a layout lookup is moved or inserted."""
    for record in layout_lookup_records(value):
        if record.LookupListIndex >= start:
            record.LookupListIndex += offset


def append_layout_variations(font, appended):
    """Append GDEF variation rows while preserving the existing device indices."""
    if not appended.VarData:
        return
    gdef = font["GDEF"].table
    original = getattr(gdef, "VarStore", None)
    if not original:
        gdef.Version = max(gdef.Version, 0x00010003)
        gdef.VarStore = appended
        return
    append_variation_rows(original, appended)


def append_variation_rows(original, appended):
    """Append an item variation store while keeping existing outer indices live."""
    regions = original.VarRegionList.Region
    offset = len(regions)
    regions.extend(appended.VarRegionList.Region)
    original.VarRegionList.RegionCount = len(regions)
    for data in appended.VarData:
        data.VarRegionIndex = [value + offset for value in data.VarRegionIndex]
    original.VarData.extend(appended.VarData)
    original.VarDataCount = len(original.VarData)


def add_features(font, fea, prepend=False, *, variable=False):
    scratch = TTFont()
    scratch.setGlyphOrder(font.getGlyphOrder())
    if variable:
        for tag in ("fvar", "avar"):
            if tag in font:
                scratch[tag] = deepcopy(font[tag])
    addOpenTypeFeaturesFromString(scratch, fea)
    if variable and "GDEF" in scratch:
        store = getattr(scratch["GDEF"].table, "VarStore", None)
        if store is not None:
            previous = getattr(font["GDEF"].table, "VarStore", None)
            offset = (len(previous.VarData) << 16) if previous is not None else 0
            tables = [scratch[tag].table for tag in ("GDEF", "GPOS") if tag in scratch]
            indices = set()
            for table in tables:
                table.collect_device_varidxes(indices)
            mapping = {index: index + offset for index in indices if index != NO_VARIATION_INDEX}
            mapping[NO_VARIATION_INDEX] = NO_VARIATION_INDEX
            visited = set()
            for table in tables:
                table.remap_device_varidxes(mapping, done=visited)
            append_layout_variations(font, store)
    for tag in ("GSUB", "GPOS"):
        if tag not in scratch:
            continue
        source = scratch[tag].table
        target = font[tag].table
        offset = len(target.LookupList.Lookup)

        for lookup in source.LookupList.Lookup:
            remap_lookup_records(lookup, offset)
        target.LookupList.Lookup.extend(source.LookupList.Lookup)
        target.LookupList.LookupCount = len(target.LookupList.Lookup)
        added = []
        for record in source.FeatureList.FeatureRecord:
            indices = [i + offset for i in record.Feature.LookupListIndex]
            existing = [
                r
                for r in target.FeatureList.FeatureRecord
                if r.FeatureTag == record.FeatureTag
            ]
            if existing:
                for r in existing:
                    r.Feature.LookupListIndex = (
                        (indices + r.Feature.LookupListIndex)
                        if prepend
                        else (r.Feature.LookupListIndex + indices)
                    )
                    r.Feature.LookupCount = len(r.Feature.LookupListIndex)
            else:
                r = deepcopy(record)
                r.Feature.LookupListIndex = indices
                added.append(len(target.FeatureList.FeatureRecord))
                target.FeatureList.FeatureRecord.append(r)
        for script in target.ScriptList.ScriptRecord:
            for lang in [script.Script.DefaultLangSys] + [
                l.LangSys for l in script.Script.LangSysRecord
            ]:
                if lang is not None:
                    lang.FeatureIndex.extend(added)
                    lang.FeatureCount = len(lang.FeatureIndex)
        records = target.FeatureList.FeatureRecord
        order = sorted(range(len(records)), key=lambda i: records[i].FeatureTag)
        mapping = {old: new for new, old in enumerate(order)}
        target.FeatureList.FeatureRecord = [records[i] for i in order]
        target.FeatureList.FeatureCount = len(records)
        for script in target.ScriptList.ScriptRecord:
            for lang in [script.Script.DefaultLangSys] + [
                l.LangSys for l in script.Script.LangSysRecord
            ]:
                if lang is not None:
                    lang.FeatureIndex = sorted(mapping[i] for i in lang.FeatureIndex)
                    if lang.ReqFeatureIndex != 65535:
                        lang.ReqFeatureIndex = mapping[lang.ReqFeatureIndex]
    if "GDEF" in scratch:
        new = scratch["GDEF"].table
        old = font["GDEF"].table
        if new.GlyphClassDef:
            old.GlyphClassDef.classDefs.update(new.GlyphClassDef.classDefs)
        if new.LigCaretList:
            records = (
                {
                    n: deepcopy(v)
                    for n, v in zip(
                        old.LigCaretList.Coverage.glyphs, old.LigCaretList.LigGlyph
                    )
                }
                if old.LigCaretList
                else {}
            )
            records.update(
                zip(new.LigCaretList.Coverage.glyphs, new.LigCaretList.LigGlyph)
            )
            names = sorted(records, key=font.getGlyphID)
            old.LigCaretList = otTables.LigCaretList()
            old.LigCaretList.Coverage = otTables.Coverage()
            old.LigCaretList.Coverage.glyphs = names
            old.LigCaretList.LigGlyph = [records[n] for n in names]
            old.LigCaretList.LigGlyphCount = len(names)


def label_stylistic_set(font, tag, label):
    """Attach a readable UI label to an existing stylistic-set feature."""
    record = next(
        r for r in font["GSUB"].table.FeatureList.FeatureRecord if r.FeatureTag == tag
    )
    params = otTables.FeatureParamsStylisticSet()
    params.Version = 0
    params.UINameID = font["name"].addName(label)
    record.Feature.FeatureParams = params
