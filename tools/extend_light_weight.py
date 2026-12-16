"""Extend the released TrueType weight axes below their lightest design."""

from collections import defaultdict
from copy import deepcopy
from functools import partial
from math import floor

from fontTools.misc.fixedTools import fixedToFloat
from fontTools.misc.roundTools import otRound
from fontTools.pens.areaPen import AreaPen
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib.builder import buildVarRegion
from fontTools.varLib.models import normalizeValue, supportScalar

from font_feature_tools import expanded_variations
from system_width import scale_layout
from transit_width_trial import scaled_row


MIN_WEIGHT = 250
CODE_MIN_CELL = 582
CODE_CELL = 600


def extension(axis):
    # Limit extrapolation to 35 existing weight units. The new 250 point
    # trades some slope for keeping thin counters, joins, and dots legible.
    ratio = (axis.defaultValue - axis.minValue) / (axis.defaultValue - MIN_WEIGHT)
    length = min(35, axis.minValue - MIN_WEIGHT) / (axis.defaultValue - axis.minValue)

    def split(tent):
        if tent[1] >= 0:
            return tent, 0
        start, peak, end = tent
        mapped = (-1 if peak == -1 else start * ratio, peak * ratio, end * ratio)
        knot = min(point for point in tent if point > -1)
        edge = supportScalar({"wght": -1}, {"wght": tent})
        inward = supportScalar({"wght": knot}, {"wght": tent})
        return mapped, edge + (edge - inward) * length / (knot + 1)

    return split, (-1, -1, -ratio)


def extend_gvar(font, split, added_support, *, names=None):
    for name in font["gvar"].variations if names is None else names:
        original = expanded_variations(font, name)
        extended = {}
        for region, points in original.items():
            axes = dict(region)
            if "wght" in axes:
                axes["wght"], lower = split(axes["wght"])
            else:
                lower = 0
            extended[tuple(sorted(axes.items()))] = points
            if not lower:
                continue
            axes["wght"] = added_support
            key = tuple(sorted(axes.items()))
            old = extended.get(key, [(0, 0)] * len(points))
            extended[key] = [(a + x * lower, b + y * lower)
                             for (a, b), (x, y) in zip(old, points, strict=True)]
        font["gvar"].variations[name] = [
            TupleVariation(dict(region), [(otRound(x), otRound(y)) for x, y in points])
            for region, points in extended.items()
        ]


def extend_store(store, weight_index, split, added_support):
    regions = store.VarRegionList.Region
    projections = {}
    copies = {}
    for index, region in enumerate(list(regions)):
        weight = region.VarRegionAxis[weight_index]
        tent = (weight.StartCoord, weight.PeakCoord, weight.EndCoord)
        mapped, amount = split(tent)
        weight.StartCoord, weight.PeakCoord, weight.EndCoord = mapped
        if not amount:
            continue
        key = tuple((a.StartCoord, a.PeakCoord, a.EndCoord)
                    for i, a in enumerate(region.VarRegionAxis) if i != weight_index)
        if key not in copies:
            new = deepcopy(region)
            w = new.VarRegionAxis[weight_index]
            w.StartCoord, w.PeakCoord, w.EndCoord = added_support
            copies[key] = len(regions)
            regions.append(new)
        projections[index] = (copies[key], amount)
    store.VarRegionList.RegionCount = len(regions)

    for data in store.VarData:
        columns = defaultdict(list)
        for column, original_index in enumerate(data.VarRegionIndex):
            if original_index in projections:
                region, scalar = projections[original_index]
                columns[region].append((column, scalar))
        data.VarRegionIndex.extend(columns)
        data.VarRegionCount = len(data.VarRegionIndex)
        for row in data.Item:
            row.extend(otRound(sum(row[i] * scalar for i, scalar in terms))
                       for terms in columns.values())
        data.calculateNumShorts(optimize=True)


def extend_light_weight(font):
    font.ensureDecompiled()
    axes = font["fvar"].axes
    weight_index, axis = next((i, axis) for i, axis in enumerate(axes) if axis.axisTag == "wght")
    if axis.minValue == MIN_WEIGHT:
        return
    if "avar" in font and font["avar"].segments["wght"] != {-1: -1, 0: 0, 1: 1}:
        raise ValueError("Expected a linear released weight axis")
    split, added_support = extension(axis)
    extend_gvar(font, split, added_support)
    for tag in ("GDEF", "HVAR", "VVAR", "MVAR"):
        store = getattr(font[tag].table, "VarStore", None) if tag in font else None
        if store is not None:
            extend_store(store, weight_index, split, added_support)
    axis.minValue = MIN_WEIGHT


def code_grid_basis(store, tags, support, *, cross_width=True):
    regions = store.VarRegionList.Region
    original = len(regions)
    base = len(regions)
    regions.append(buildVarRegion({"wght": support}, tags))
    crossed = {}
    by_support = {(): base}
    for index in range(original if cross_width else 0):
        region = regions[index]
        axes = {tag: (a.StartCoord, a.PeakCoord, a.EndCoord)
                for tag, a in zip(tags, region.VarRegionAxis, strict=True) if a.PeakCoord}
        if "wght" in axes:
            continue
        key = tuple(axes.items())
        if key not in by_support:
            by_support[key] = len(regions)
            regions.append(buildVarRegion(axes | {"wght": support}, tags))
        crossed[index] = by_support[key]
    store.VarRegionList.RegionCount = len(regions)
    return [((CODE_MIN_CELL - CODE_CELL) / CODE_CELL, base, crossed)]


def code_light_support(font):
    weight = next(axis for axis in font["fvar"].axes if axis.axisTag == "wght")
    book = normalizeValue(350, (weight.minValue, weight.defaultValue, weight.maxValue))
    book = fixedToFloat(floor(book * (1 << 14)), 14)
    return -1, -1, book


def narrow_light_outlines(font, support, *, names=None):
    ratio = (CODE_MIN_CELL - CODE_CELL) / CODE_CELL
    hmtx = font["hmtx"].metrics
    glyf = font["glyf"]
    for name in font.getGlyphOrder() if names is None else names:
        points, _ = glyf._getCoordinatesAndControls(name, hmtx)
        variations = {key: delta for key, delta in expanded_variations(font, name).items()
                      if "wght" not in dict(key)}
        variations[()] = points
        for region, coords in variations.items():
            # HVAR owns advances, so only add movements to outline points.
            deltas = [(otRound(x * ratio), 0) for x, _ in coords[:-4]] + [(0, 0)] * 4
            if any(dx for dx, _ in deltas):
                font["gvar"].variations.setdefault(name, []).append(
                    TupleVariation(dict(region) | {"wght": support}, deltas))


def narrow_light_code(font):
    support = code_light_support(font)
    tags = [axis.axisTag for axis in font["fvar"].axes]
    basis = partial(code_grid_basis, tags=tags, support=support)
    narrow_light_outlines(font, support)
    hvar = font["HVAR"].table
    rows = basis(hvar.VarStore, cross_width=False)
    cache = {}
    for name, index in hvar.AdvWidthMap.mapping.items():
        advance = font["hmtx"][name][0]
        cells = advance // CODE_CELL if advance % CODE_CELL == 0 else 1
        hvar.AdvWidthMap.mapping[name] = scaled_row(hvar.VarStore, rows, index, advance,
                                                   cache, multiple=max(1, cells))
    scale_layout(font, basis=basis, constant_advance=True)


def verify_light_weight(font, path, *, code=False):
    weight = next(axis for axis in font["fvar"].axes if axis.axisTag == "wght")
    assert weight.minValue == MIN_WEIGHT
    glyph_sets = [font.getGlyphSet(location={"wght": value}) for value in (250, 300, 350)]
    for name in ("a", "e", "I", "m", "n", "o"):
        areas = []
        for glyphs in glyph_sets:
            pen = AreaPen(glyphs)
            glyphs[name].draw(pen)
            areas.append(abs(pen.value))
        assert 0 < areas[0] < areas[1] < areas[2], (path, name, areas)
    if code:
        import uharfbuzz as hb

        from check_code_rebuild import shape

        engine = hb.Font(hb.Face(path.read_bytes()))
        for wght, cell in ((250, 582), (300, 591), (350, 600)):
            for width in (94, 100, 108):
                advance = cell + (48 if width == 108 else 0)
                engine.set_variations({"wght": wght, "wdth": width})
                for text, cells in ((" ", 1), ("abc", 3), ("tt", 2), ("->>", 2),
                                    ("!==", 2), ("Vec<T>", 6), ("...x", 3)):
                    run = shape(engine, text, {})
                    assert sum(row[2] for row in run) == cells * advance, (path, wght, width, text, run)
