"""Install donor-native italic returns in the staged Sans and Code faces."""

from copy import deepcopy
from math import radians, tan

from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib.models import VariationModel, normalizeLocation
import pathops

from code_outlines import component_users, refresh_bounds
from code_weight_width_trial import WEIGHTS
from code_x_height_trial import height_factor, outline_height_variations
from extend_light_weight import code_light_support, extend_gvar, extension, narrow_light_outlines
from font_feature_tools import expanded_variations
from italic_letterforms import donor_f, donor_g
from italic_returns import native_master_drawings
from repeated_stems import crossbar_extensions
from sans_baseline_trial import build_variations, install
from system_italic import designspace
from transit_width_trial import extend_outlines


def italic_drawings(source, locations, names, xheight, shear, *, balance_return=False):
    masters = [source.getGlyphSet(location=location) for location in locations]
    drawings = {}
    for name in names:
        paths = [
            (donor_g(master, reach=.69, extension=.18, preserve_join_points=True, balance_return=balance_return)
             if name == "g" else donor_f(master, name, xheight))
            for master in masters
        ]
        paths = [path.transform(1, 0, shear, 1, -shear * xheight / 2, 0) for path in paths]
        drawings[name] = native_master_drawings(paths, name)
    return drawings


def repeated_f(drawings, default, advance, xheight, shear):
    regular = drawings[default]
    outline = pathops.Path()
    regular.draw(outline.getPen(), None)
    extensions = crossbar_extensions(outline, regular.coordinates, xheight, shear)
    pair = []
    for drawing in drawings:
        glyph = deepcopy(drawing)
        coordinates = [(x + extensions.get(i, 0), y) for i, (x, y) in enumerate(drawing.coordinates)]
        glyph.coordinates[:] = coordinates
        glyph.coordinates.extend((x + advance, y) for x, y in coordinates)
        glyph.endPtsOfContours.extend(end + len(coordinates) for end in drawing.endPtsOfContours)
        glyph.flags *= 2
        glyph.numberOfContours *= 2
        pair.append(glyph)
    return pair


def rebuild_code_variations(font, names, metrics, weight, xheight):
    cell = font["hmtx"]["f"][0]
    grids = {name: font["hmtx"][name][0] // cell for name in names}
    extend_outlines(font, grids, fixed_narrow_grid=True, names=names)
    split, added = extension(weight)
    extend_gvar(font, split, added, names=names)
    narrow_light_outlines(font, code_light_support(font), names=names)
    factors = [height_factor(y, xheight, 0) for _, y in font["glyf"]["g"].coordinates]
    font["gvar"].variations["g"].extend(outline_height_variations(factors, xheight))

    for name in names:
        variations = expanded_variations(font, name)
        zeros = [(0, 0)] * (len(font["glyf"][name].coordinates) + 4)
        for key in sorted(variations.keys() | metrics[name].keys()):
            variations.setdefault(key, list(zeros))[-4:] = metrics[name].get(key, zeros)[-4:]
        font["gvar"].variations[name] = [
            TupleVariation(dict(key), values)
            for key, values in sorted(variations.items()) if any(x or y for x, y in values)
        ]


def rebuild_italic_returns(font, upright, *, code=False):
    xheight = font["OS/2"].sxHeight
    shear = tan(radians(-font["post"].italicAngle))
    if code:
        weight = deepcopy(next(axis for axis in font["fvar"].axes if axis.axisTag == "wght"))
        weight.minValue = min(WEIGHTS)
        bounds = (weight.minValue, weight.defaultValue, weight.maxValue)
        locations = [{"wght": w} for w in WEIGHTS]
        model = VariationModel([normalizeLocation(loc, {"wght": bounds}) for loc in locations])
        default = locations.index({"wght": weight.defaultValue})
        drawings = italic_drawings(upright, locations, ("f", "g"), xheight, shear, balance_return=True)
        drawings["f_f"] = repeated_f(drawings["f"], default, font["hmtx"]["f"][0], xheight, shear)
    else:
        locations, model, default = designspace(font)
        drawings = italic_drawings(upright, locations, ("f", "g", "fi", "fl"), xheight, shear)
    metrics = {name: expanded_variations(font, name) for name in drawings}
    for name, forms in drawings.items():
        points = [glyph.coordinates for glyph in forms]
        install(font, name, forms[default], build_variations(model, points, None if code else metrics[name]))
    if code:
        rebuild_code_variations(font, tuple(drawings), metrics, weight, xheight)
    changed = set(drawings)
    pending = set(component_users(font, changed))
    while pending:
        for name in sorted(pending):
            refresh_bounds(font, name)
        changed.update(pending)
        pending = set(component_users(font, pending)) - changed
