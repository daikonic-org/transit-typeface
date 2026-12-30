"""Apply the Regular-anchored weight recipe before the RMX and height passes."""
import json
from copy import deepcopy
from string import ascii_letters, digits

from fontTools.misc.roundTools import otRound
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from regular_weight_trial import deltas, protect_joins
from sans_aperture import apertures_for
from sans_direct_weight import direct_points, straight_runs
from specimens import ROOT
from system_accents import install_masters
from system_italic import designspace
from system_metrics import set_advances


def drawing_names(font):
    """Follow letters, digits and their alternates to individual outline parts."""
    cmap = font.getBestCmap()
    roots = {cmap[ord(c)] for c in ascii_letters + digits + "ıȷÆæØøŒœß"}
    todo = [n for n in font.getGlyphOrder() if n.partition(".")[0] in roots
            and not n.endswith((".numr", ".dnom", ".sups", ".subs"))]
    todo.extend(n for n in ("fi", "fl", "f_f", "t_t", "a_i", "l_i") if n in font["glyf"])
    parts = set()
    while todo:
        name = todo.pop()
        if name in parts or name.startswith(("diamond.", "uni0307")):
            continue
        glyph = font["glyf"][name]
        if glyph.isComposite():
            todo.extend(c.glyphName for c in glyph.components)
        elif glyph.numberOfContours:
            parts.add(name)
    return sorted(parts)


def apply_weights(font, family):
    recipe = json.loads((ROOT / "recipes/weights.json").read_text())
    settings = recipe["defaults"]
    steps = deltas(recipe)
    steps[700] = 2 * steps[600] - steps[500]
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=loc) for loc in locations]
    refs = [locations.index(loc | {"wght": 400}) for loc in locations]
    changes = [steps[l["wght"]] * font["head"].unitsPerEm / 1000 for l in locations]
    reach = 2 * max(map(abs, changes))
    glyf = font["glyf"]
    widths = {}
    for name in drawing_names(font):
        anchors = {i: masters[i][name]._getGlyphAndOffset()[0] for i in sorted(set(refs))}
        tips = {i: apertures_for(g, reach) for i, g in anchors.items()}
        # Identify interrupted stems at normal dimensions. At other widths
        # and heights rounding alone can make collinear edges look unrelated.
        regular = anchors[locations.index(locations[default] | {"wght": 400})]
        runs = list(straight_runs(regular, [complex(*p) for p in regular.coordinates]))
        rows, advances = [], []
        for j, i in enumerate(refs):
            base = anchors[i]
            change = changes[j]
            points = direct_points(base, change, settings["horizontal_growth_ratio"],
                                   settings["miter_limit"], 0, regular_runs=runs, apertures=tips[i],
                                   x_height=locations[j].get("XHGT", font["OS/2"].sxHeight))
            protect_joins(base, points, change, runs=runs)
            if family == "Code":
                # Keep the established lighter weights' reduced cell centered.
                shift = otRound((masters[j][name].width - masters[i][name].width) / 2)
                if shift:
                    points = GlyphCoordinates((x + shift, y) for x, y in points)
            # Preserve sidebearings, including each width and optical-size
            # master's spacing. Code's cell and tabular figures stay fixed.
            if family == "System" and masters[i][name].width and ".tnum" not in name:
                left, _, right, _ = base.coordinates.calcBounds()
                low, _, high, _ = points.calcBounds()
                shift = otRound(left - low)
                if shift:
                    points = GlyphCoordinates((x + shift, y) for x, y in points)
                advances.append(otRound(masters[i][name].width + (high-low) - (right-left)))
            rows.append(points)
        if advances:
            widths[name] = advances
        glyph = deepcopy(glyf[name])
        glyph.coordinates = rows[default]
        install_masters(font, font, name, glyph, rows, model, default)
    if widths:
        # A composite with a base and accents inherits the base's advance
        # change. Retain the original offsets for mirrored and repeated parts.
        for name in font.getGlyphOrder():
            glyph = glyf[name]
            if not glyph.isComposite():
                continue
            base = glyph.components[0].glyphName
            if base in widths and all(m[name].width == m[base].width for m in masters):
                widths[name] = widths[base]
        set_advances(font, widths, model)
    for name in font.getGlyphOrder():
        glyph = glyf[name]
        if glyph.isComposite():
            glyph.recalcBounds(glyf)
            font["hmtx"][name] = font["hmtx"][name][0], glyph.xMin


def align_code_returns(font):
    """Keep projected returns aligned after height and texture interpolation."""
    from math import radians, tan
    from code_texture_fit import hook_geometry
    from code_outlines import component_users, refresh_bounds

    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=loc) for loc in locations]
    slope = tan(radians(-font["post"].italicAngle))
    edited = set()
    for name in font.getGlyphOrder():
        base = name.partition(".")[0]
        hook = base in ("uni0237", "dotlessi") and name in (base, base+".trim", base+".trim.light")
        if not hook and ".texture.wide" not in name:
            continue
        glyph = font["glyf"][name]
        if glyph.isComposite():
            continue
        rows = []
        for gs, loc in zip(masters, locations, strict=True):
            pts = gs[name]._getGlyphAndOffset()[0].coordinates.copy()
            xs = [x - slope * y * loc["wdth"]/100 for x, y in pts]
            if hook:
                indices, tip, target, stem = hook_geometry(xs, base, slope)
                for i in indices:
                    t = min(1, max(0, (stem-xs[i]) / (stem-xs[tip])))
                    x, y = pts[i]
                    pts[i] = otRound(x + (target-xs[tip]) * t**3), y
            elif loc["wght"] > 400:
                # Reserve half the added stem on the outside of expanded forms.
                center = (max(xs) + min(xs))/2
                reach = (max(xs) - min(xs))/2
                reserve = (loc["wght"] - 400) / 100 * 8 * loc["wdth"]/100
                for i, (x, y) in enumerate(pts):
                    t = min(1, max(-1, (center-xs[i]) / (.7*reach)))
                    pts[i] = otRound(x + reserve*t), y
            rows.append(pts)
        updated = deepcopy(glyph)
        updated.coordinates = rows[default]
        install_masters(font, font, name, updated, rows, model, default)
        edited.add(name)
    for name in component_users(font, edited):
        refresh_bounds(font, name)
