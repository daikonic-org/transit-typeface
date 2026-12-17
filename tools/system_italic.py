"""Construct System’s italic from the rebuilt upright and its shared components."""

from copy import deepcopy
from math import ceil, radians, tan
from statistics import median

from fontTools.misc.roundTools import otRound
from fontTools.misc.transform import Transform
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates, OVERLAP_COMPOUND, flagOnCurve
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib.models import VariationModel

from audit import shape_from_glyphs
from build_sans_italic import apply_slant, reuse_single_storey_a
from font_feature_tools import expanded_variations, inherit_pair_positioning, master_locations
from italic_companions import apply_shape, set_style
from italic_letterforms import donor_g
from italic_returns import native_master_drawings, raw_outline, splice_return
from kern_clearance import ink_extents, kern_features
from sans_aperture import apertures_for
from sans_baseline_trial import build_variations, components, install
from sans_complete_rebuild import box_center
from sans_direct_weight import direct_points
from sans_ligature_construction import JOINED, REPEATED, placements
from scaling_study import vertical_stem
from system_accents import bounds, install_masters
from system_figures import tabular_substitutions
from system_width import add_system_width


def designspace(font):
    _, locations = master_locations(font)
    normalized = [{tag: value for tag, value in font.normalizeLocation(loc).items() if value}
                  for loc in locations]
    tags = [axis.axisTag for axis in font["fvar"].axes]
    return locations, VariationModel(normalized, axisOrder=tags), normalized.index({})


def rebuild_ligatures(font, source, locations, model, default):
    glyphs = [font.getGlyphSet(location=loc) for loc in locations]
    height = font["OS/2"].sxHeight
    for name in (*JOINED, *REPEATED):
        parts = JOINED[name] if name in JOINED else (REPEATED[name],) * 2
        points = [placements(master, name, master[name].width, height) for master in glyphs]
        glyph = components(list(zip(parts, points[default])))
        glyph.components[0].flags |= OVERLAP_COMPOUND
        install_masters(font, source, name, glyph, points, model, default)


def keep_ligatures_joined(font):
    """Keep the crossbar and any ascender join connected after axis expansion."""
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=location) for location in locations]
    xheight = font["OS/2"].sxHeight
    for name in JOINED:
        positions = []
        for master in masters:
            first, second = raw_outline(master, name).contours
            left, right = ink_extents(first, step=1), ink_extents(second, step=1)
            gaps = {y: right[y][0] - left[y][1] for y in left.keys() & right.keys()}
            crossbar = min(gap for y, gap in gaps.items() if y < xheight)
            upper = min((gap for y, gap in gaps.items() if y >= xheight), default=crossbar)
            shift = max(0, ceil(max(crossbar, upper) + 3))
            glyph = master[name]._getGlyphAndOffset()[0]
            first, second = glyph.components
            positions.append(GlyphCoordinates([(first.x, first.y), (second.x - shift, second.y)]))
        glyph = deepcopy(font["glyf"][name])
        install_masters(font, font, name, glyph, positions, model, default)


def cursive_f(font, regular):
    """Cut the established reflected l return into the current f."""
    donor_cut = 210
    height = font["OS/2"].sxHeight
    donor = raw_outline(regular, "l")
    floor = -.34 * height
    return splice_return(
        raw_outline(regular, "f"), donor, cut=donor_cut + floor - donor.bounds[1],
        donor_cut=donor_cut, floor=floor, reflect=True, reach_factor=.8,
    )


def shape_italic_core(font, source, locations, model, default, *, native_returns):
    anchor = {"wght": 400}
    regular = source.getGlyphSet(location=anchor)
    originals = [source.getGlyphSet(location=loc) for loc in locations]
    regular_stem = vertical_stem(shape_from_glyphs(regular, "n"), .4)
    stems = {loc["wght"]: vertical_stem(shape_from_glyphs(instance, "n"), .4)
             for loc, instance in zip(locations, originals)}
    height = font["OS/2"].sxHeight
    paths = {"f": cursive_f(source, regular)}
    if not native_returns:
        paths["g"] = donor_g(regular, reach=.84)
    for name, path in paths.items():
        pen = TTGlyphPen(None)
        path.draw(pen)
        drawing = pen.glyph()
        origin = box_center(bounds(regular, name), 0)
        coordinates = []
        for loc, instance in zip(locations, originals, strict=True):
            delta = stems[loc["wght"]] - regular_stem
            shift = box_center(bounds(instance, name), 0) - origin
            coordinates.append(direct_points(
                drawing, delta, .72, 3, shift,
                apertures=apertures_for(drawing, abs(delta) * 3), x_height=height,
            ))
        install_masters(font, source, name, drawing, coordinates, model, default)


def crown_span(glyph):
    lines = [index for index, (first, second) in enumerate(zip(glyph.flags, glyph.flags[1:]))
             if first & second & flagOnCurve]
    cap = max(lines, key=lambda index: min(glyph.coordinates[index][1], glyph.coordinates[index + 1][1]))
    terminal = lines.index(cap)
    return lines[terminal - 1] + 1, lines[terminal + 1] + 1


def stem_x_at(start, end, y):
    x0, y0 = start
    x1, y1 = end
    return x0 + (x1 - x0) * (y - y0) / (y1 - y0)


def transfer_f_crown(crown, host, entry, end, slant, unslant):
    left_x, left_y = crown[0]
    right_x, right_y = crown[-1]
    left = stem_x_at(*map(unslant.transformPoint, host[entry - 1:entry + 1]), left_y)
    right = stem_x_at(*map(unslant.transformPoint, host[end - 1:end + 1]), right_y)
    scale = (right - left) / (right_x - left_x)
    return GlyphCoordinates(tuple(map(otRound, slant.transformPoint((left + (x - left_x) * scale, y))))
                            for x, y in crown)


def rebuild_f_crown(font, upright, locations, model, default):
    shear = tan(radians(-font["post"].italicAngle))
    slant = Transform(1, 0, shear, 1, -shear * font["OS/2"].sxHeight / 2, 0)
    unslant = slant.inverse()
    glyph = deepcopy(font["glyf"]["f"])
    donor = upright["glyf"]["f"]
    first, stop = crown_span(donor)
    entry, end = crown_span(glyph)
    if [flag & flagOnCurve for flag in donor.flags[first:stop]] != [flag & flagOnCurve for flag in glyph.flags[entry:end]]:
        raise ValueError("The upright and italic f crowns have different point structures")
    crowns = []
    for location in locations:
        donor_points = upright.getGlyphSet(location=location)["f"]._getGlyphInstance().coordinates
        host_points = font.getGlyphSet(location=location)["f"]._getGlyphInstance().coordinates
        crowns.append(transfer_f_crown(donor_points[first:stop], host_points, entry, end, slant, unslant))

    # Keep the original coordinates and variation function below the crown,
    # including the straight portions adjoining it and the metrics points.
    glyph.coordinates[entry:end] = crowns[default]
    original = expanded_variations(font, "f")
    changes = {tuple(sorted(row.axes.items())): row.coordinates[:-4] for row in build_variations(model, crowns)}
    variations = []
    for support in sorted(original.keys() | changes.keys()):
        values = list(original.get(support, [(0, 0)] * (len(glyph.coordinates) + 4)))
        values[entry:end] = changes.get(support, [(0, 0)] * (end - entry))
        if any(x or y for x, y in values):
            variations.append(TupleVariation(dict(support), values))
    install(font, "f", glyph, variations)


def center_tabular_ink(font):
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=loc) for loc in locations]
    for tabular in tabular_substitutions(font).values():
        points = []
        for glyphs in masters:
            item = glyphs[tabular]
            part, = item._getGlyphAndOffset()[0].components
            shift = otRound(item.width / 2 - box_center(bounds(glyphs, tabular), 0))
            points.append(GlyphCoordinates([(part.x + shift, part.y)]))
        glyph = deepcopy(font["glyf"][tabular])
        install_masters(font, font, tabular, glyph, points, model, default)


def cursive_g_shift(g, q, height):
    g, q = ink_extents(g, step=1), ink_extents(q, step=1)
    return otRound(median(q[y][0] - g[y][0] for y in g.keys() & q.keys()
                          if .15 * height <= y + .5 <= .85 * height))


def rebuild_italic_g(font, upright, locations, model, default, *, align_to_q=False):
    height = font["OS/2"].sxHeight
    shear = tan(radians(-font["post"].italicAngle))
    slant = Transform(1, 0, shear, 1, -shear * height / 2, 0)
    paths = []
    for location in locations:
        master = upright.getGlyphSet(location=location)
        path = donor_g(master, reach=.84, preserve_join_points=True, balance_return=True).transform(*slant)
        if align_to_q:
            q = raw_outline(font.getGlyphSet(location=location), "q")
            path = path.transform(translateX=cursive_g_shift(path, q, height))
        paths.append(path)
    drawings = native_master_drawings(paths, "System italic g")
    install_masters(font, font, "g", drawings[default], [g.coordinates for g in drawings], model, default)


def fit_cursive_g(font):
    """Fit the cursive g and its live accents to the spacing of the donor q bowl."""
    glyphs = font.getGlyphSet()
    g, q = (shape_from_glyphs(glyphs, name) for name in ("g", "q"))
    shift = cursive_g_shift(g, q, font["OS/2"].sxHeight)
    donor = expanded_variations(font, "q")
    widths = font["HVAR"].table.AdvWidthMap.mapping
    advance = font["hmtx"]["q"][0]
    glyf = font["glyf"]
    accents = [name for name in font.getGlyphOrder() if glyf[name].isComposite()
               and any(part.glyphName == "g" for part in glyf[name].components)]
    fitted = {"g", *accents}
    for name in ("g", *accents):
        glyph = deepcopy(glyf[name])
        if name == "g":
            glyph.coordinates.translate((shift, 0))
            count = len(glyph.coordinates)
        else:
            for part in glyph.components:
                if part.glyphName != "g":
                    part.x += shift
            count = len(glyph.components)
        variations = expanded_variations(font, name)
        for key in donor.keys() | variations.keys():
            points = variations.setdefault(key, [(0, 0)] * (count + 4))
            metrics = donor.get(key)
            width_delta = metrics[-3][0] - metrics[-4][0] if metrics else 0
            points[-3] = points[-4][0] + width_delta, points[-3][1]
        font["hmtx"][name] = advance, font["hmtx"][name][1]
        widths[name] = widths["q"]
        apply_shape(font, name, glyph, variations)

    for lookup in font["GPOS"].table.LookupList.Lookup:
        for wrapped in lookup.SubTable:
            table = getattr(wrapped, "ExtSubTable", wrapped)
            if not hasattr(table, "BaseArray"):
                continue
            for name, record in zip(table.BaseCoverage.glyphs, table.BaseArray.BaseRecord):
                if name in fitted:
                    record.BaseAnchor = deepcopy(record.BaseAnchor)
                    for anchor in record.BaseAnchor:
                        if anchor is not None:
                            anchor.XCoordinate += shift
    indices = sorted({index for feature in kern_features(font) for index in feature.LookupListIndex})
    inherit_pair_positioning(font, {"q": ("g", *accents)}, replace=True, lookup_indices=indices)


def make_italic(upright, *, fixed_ink=(), native_returns=True):
    font = deepcopy(upright)
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=loc) for loc in locations]
    metrics = reuse_single_storey_a(font, designspace=(model, masters, default))
    shape_italic_core(font, upright, locations, model, default, native_returns=native_returns)
    if native_returns:
        rebuild_f_crown(font, upright, locations, model, default)
        rebuild_italic_g(font, upright, locations, model, default)
    rebuild_ligatures(font, upright, locations, model, default)
    add_system_width(font, fixed_ink=fixed_ink)
    apply_slant(font, metrics, dotted=("i", "j"), variable_anchors=True)
    fit_cursive_g(font)
    center_tabular_ink(font)
    name = font["name"].getBestFamilyName()
    set_style(font, {"name": name, "stem": name.replace(" ", ""),
                     "version": font["name"].getDebugName(5).removeprefix("Version ")})
    return font
