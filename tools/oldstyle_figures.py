"""Add proportional and tabular oldstyle figures from the current font."""

from copy import deepcopy
from math import floor, radians, tan
from string import digits

from fontTools.misc.roundTools import otRound
from fontTools.misc.transform import Transform
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates, UNSCALED_COMPONENT_OFFSET

from font_feature_tools import add_features, append_glyph, feature_subtables, inherit_pair_positioning, sync_variable_advances
from italic_returns import raw_outline
from sans_aperture import apertures_for
from sans_baseline_trial import build_variations, components
from sans_direct_weight import direct_points
from scaling_study import vertical_stem
from system_accents import bounds
from system_figures import tabular_substitutions
from system_italic import designspace
from system_metrics import set_advances


def resized_figure(glyphset, name, bottom, top, stem, slant):
    """Reduce the figure's height with point-based stroke compensation."""
    donor, offset = glyphset[name]._getGlyphAndOffset()
    glyph = deepcopy(donor)
    unslant = slant.inverse()
    glyph.coordinates = GlyphCoordinates(unslant.transformPoint((x + offset, y)) for x, y in glyph.coordinates)
    glyph.removeHinting()
    box = BoundsPen(None)
    glyph.draw(box, None)
    left, low, right, high = box.bounds
    scale = (top - bottom) / (high - low)
    change = stem * (1 / scale - 1)
    weighted = direct_points(glyph, change, .72, 3, 0, apertures=apertures_for(glyph, abs(change) * 3))
    glyph.coordinates = weighted
    box = BoundsPen(None)
    glyph.draw(box, None)
    x0, y0, x1, y1 = box.bounds
    scale_y = (top - bottom) / (y1 - y0)
    glyph.coordinates = GlyphCoordinates(
        tuple(map(otRound, slant.transformPoint((left + (x - x0) * scale, bottom + (y - y0) * scale_y))))
        for x, y in weighted
    )
    advance = otRound(glyphset[name].width + (x1 - x0) * scale - (right - left))
    return glyph, advance


def proportional_figures(font, figures, masters, model, default):
    shear = tan(radians(-font["post"].italicAngle))
    slant = Transform(1, 0, shear, 1, -shear * font["OS/2"].sxHeight / 2, 0)
    profiles = []
    for glyphset in masters:
        xheight = bounds(glyphset, "x")[3]
        overshoot = bounds(glyphset, "o")[3] - xheight
        stem = vertical_stem(raw_outline(glyphset, "n").transform(*slant.inverse()))
        profiles.append((xheight, overshoot, stem))

    fig_advances = {}
    aliases = []
    for char, lining in figures.items():
        name = lining + ".onum"
        if char in "068":
            base = "o" if char == "0" else lining
            append_glyph(font, name, components([(base, (0, 0))]), [], font["hmtx"][base][0], base)
            aliases.append(name)
            continue
        drawings = []
        for (height, overshoot, stem), glyphset in zip(profiles, masters, strict=True):
            bottom = -155 * height / 475 if char in "34579" else 0
            top = height + (overshoot if char in "2359" else 0)
            drawings.append(resized_figure(glyphset, lining, bottom, top, stem, slant))
        shapes, advances = zip(*drawings, strict=True)
        variations = build_variations(model, [glyph.coordinates for glyph in shapes])
        append_glyph(font, name, shapes[default], variations, advances[default])
        fig_advances[name] = advances

    set_advances(font, fig_advances, model)
    sync_variable_advances(font, aliases)
    return {lining: lining + ".onum" for lining in figures.values()}


def tabular_figures(font, regular, tabular, masters, model, default):
    aliases = {}
    for lining, oldstyle in regular.items():
        grid = tabular[lining]
        name = oldstyle + ".tnum"
        boxes = [bounds(master, oldstyle) for master in masters]
        widths = [master[grid].width for master in masters]
        # Keep the oldstyle drawing live in every width preset. A fixed
        # horizontal scale is needed only if the figure exceeds the cell.
        scale = min(1, *[(width - 12) / (right - left)
                         for width, (left, _, right, _) in zip(widths, boxes, strict=True)])
        scale = floor(scale * 16384) / 16384
        positions = [[(otRound((width - scale * (left + right)) / 2), 0)]
                     for width, (left, _, right, _) in zip(widths, boxes, strict=True)]
        x, y = positions[default][0]
        pen = TTGlyphPen(font.getGlyphSet())
        pen.addComponent(oldstyle, (scale, 0, 0, 1, x, y))
        glyph = pen.glyph()
        glyph.components[0].flags |= UNSCALED_COMPONENT_OFFSET
        append_glyph(font, name, glyph, build_variations(model, positions), widths[default], grid)
        aliases[grid] = name
    sync_variable_advances(font, aliases.values())
    return aliases


def register_figure_styles(font, regular, tabular):
    lookups = {
        "onum": regular | tabular,
        "lnum": {right: left for left, right in (regular | tabular).items()},
    }
    if tabular:
        old_tabs = {name.removesuffix(".tnum"): name for name in tabular.values()}
        lookups["tnum"] = old_tabs
        lookups["pnum"] = {right: left for left, right in old_tabs.items()}
    rules = ["languagesystem DFLT dflt;", "languagesystem latn dflt;"]
    for tag, mapping in lookups.items():
        rules.append(f"feature {tag} {{")
        rules.extend(f"sub {left} by {right};" for left, right in mapping.items())
        rules.append(f"}} {tag};")
    add_features(font, "\n".join(rules))


def add_oldstyle_figures(font):
    cmap = font.getBestCmap()
    figures = {char: cmap[ord(char)] for char in digits}
    existing = {name: target for tag, table in feature_subtables(font) if tag == "onum"
                for name, target in getattr(table, "mapping", {}).items()}
    if all(existing.get(name) == name + ".onum" for name in figures.values()):
        return
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=location) for location in locations]
    regular = proportional_figures(font, figures, masters, model, default)
    grids = tabular_substitutions(font)
    tabular = {}
    if all(name in grids for name in regular):
        masters = [font.getGlyphSet(location=location) for location in locations]
        tabular = tabular_figures(font, regular, grids, masters, model, default)
    register_figure_styles(font, regular, tabular)
    inherit_pair_positioning(font, regular | tabular)
