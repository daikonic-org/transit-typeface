"""Extend the Code optical trial to SemiBold, optionally including a Bold proof."""

from argparse import ArgumentParser
from copy import deepcopy
from pathlib import Path

from fontTools.ttLib import TTFont

from extend_light_weight import extend_store


WEIGHTS = {600: "SemiBold", 700: "Bold"}


def extend(font, maximum=600, *, defer_clearance=False):
    font.ensureDecompiled()
    fvar = font["fvar"]
    index, axis = next((i, a) for i, a in enumerate(fvar.axes) if a.axisTag == "wght")
    if (axis.defaultValue, axis.maxValue) != (400, 500) or maximum not in WEIGHTS:
        raise ValueError("Expected the Regular–Medium Code source")
    factor = (maximum - 400) // 100
    knot = 1 / factor
    # Continue the positive slope, including width and height interactions.
    # The negative half of the normalized axis is unchanged.
    for variations in [*font["gvar"].variations.values(), font["cvar"].variations if "cvar" in font else []]:
        for variation in list(variations):
            support = variation.axes.get("wght")
            if support and support[1] > 0:
                if support != (0, 1, 1):
                    raise ValueError(f"Unexpected positive support {support}")
                # One third is inexact in F2Dot14. Keep Medium as an explicit
                # knot in the Bold preview, including at half-unit coordinates.
                if maximum == 700:
                    endpoint = deepcopy(variation)
                    variation.axes["wght"] = (0, knot, 1)
                    endpoint.axes["wght"] = (knot, 1, 1)
                    variations.append(endpoint)
                else:
                    endpoint = variation
                endpoint.scaleDeltas(factor)

    # Positioning and metrics reach Medium at 500 and stay there.
    def hold(tent):
        if tent[1] <= 0:
            return tent, 0
        if tent != (0, 1, 1):
            raise ValueError(f"Unexpected store support {tent}")
        return (0, knot, 1), 1

    for tag in ("GDEF", "HVAR", "MVAR", "avar"):
        store = getattr(font[tag].table, "VarStore", None) if tag in font else None
        if store and any(r.VarRegionAxis[index].PeakCoord > 0 for r in store.VarRegionList.Region):
            extend_store(store, index, hold, (knot, 1, 1))

    axis.maxValue = maximum
    names = font["name"]
    medium = next(i for i in fvar.instances if i.coordinates["wght"] == 500)
    stat = font["STAT"].table
    values = stat.AxisValueArray.AxisValue
    base = next(v for v in values if v.Format == 1 and v.AxisIndex == index and v.Value == 500)
    for weight, label in WEIGHTS.items():
        if weight > maximum:
            break
        instance = deepcopy(medium)
        instance.coordinates["wght"] = weight
        for field in ("subfamilyNameID", "postscriptNameID"):
            name = names.getDebugName(getattr(medium, field))
            setattr(instance, field, names.addName(name.replace("Medium", label)))
        fvar.instances.append(instance)
        value = deepcopy(base)
        value.Value, value.ValueNameID = weight, names.addName(label)
        values.append(value)
    stat.AxisValueCount = len(values)
    for record in names.names:
        if record.nameID in (3, 5):
            version = record.toUnicode().split(" Optical Trial")[0]
            record.string = f"{version} Code {maximum} trial".encode(record.getEncoding())

    if not defer_clearance:
        heavy_clearance(font, maximum)


def heavy_clearance(font, maximum):
    """Limit texture expansion and preserve opposing hook alignment above Medium."""
    from math import radians, tan
    from fontTools.misc.roundTools import otRound
    from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
    from fontTools.ttLib.tables.TupleVariation import TupleVariation
    from fontTools.varLib.models import VariationModel
    from code_texture_fit import hook_geometry
    from font_feature_tools import master_locations
    from sans_baseline_trial import build_variations

    _, locations = master_locations(font)
    default_size = next(a.defaultValue for a in font["fvar"].axes if a.axisTag == "opsz")
    locations = [loc for loc in locations if loc["wght"] == maximum and loc["opsz"] == default_size]
    tags = ("wdth", "XHGT")
    model = VariationModel([{k: v for k, v in font.normalizeLocation(loc).items()
                             if k in tags and v} for loc in locations], axisOrder=list(tags))
    steps = (maximum - 500) / 100
    angle = tan(radians(-font["post"].italicAngle))
    support = (100 / (maximum - 400), 1, 1)
    hooks = {n+s for n in ("uni0237", "dotlessi") for s in ("", ".trim", ".trim.light")}
    masters = [(loc, font.getGlyphSet(location=loc)) for loc in locations]
    for name in font.getGlyphOrder():
        base = name.partition(".")[0]
        if ".texture.wide" not in name and name not in hooks:
            continue
        offsets = []
        for loc, gs in masters:
            points = gs[name]._getGlyphAndOffset()[0].coordinates
            shear = angle * loc["wdth"] / 100
            xs = [x - shear * y for x, y in points]
            dx = [0] * len(xs)
            if ".texture." in name:
                center = (min(xs) + max(xs)) / 2
                half = (max(xs) - min(xs)) / 2
                mid = gs[name.replace(".wide", ".middle")]._getGlyphAndOffset()[0].coordinates
                mid_x = [x - shear*y for x, y in mid]
                available = half - (max(mid_x) - min(mid_x)) / 2
                # Reserve 22 units per side per step, retaining at least a third
                # of the extra reach of wide forms at Bold.
                reduction = min(22 * loc["wdth"] / 100, available / 3) * steps
                dx = [reduction * max(-1, min(1, (center-x) / (.7*half))) for x in xs]
            else:
                hook, tip, target, stem = hook_geometry(xs, base, angle)
                for i in hook:
                    t = min(1, max(0, (stem-xs[i]) / (stem-xs[tip])))
                    dx[i] = (target-xs[tip]) * t**3
            offsets.append(GlyphCoordinates((otRound(d), 0) for d in dx))
        # The default of this submodel is the new heaviest master.
        changes = build_variations(model, offsets)
        changes.append(TupleVariation({}, list(offsets[model.reverseMapping[0]]) + [(0, 0)]*4))
        for change in changes:
            change.axes["wght"] = support
            font["gvar"].variations[name].append(change)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--maximum", type=int, default=600, choices=WEIGHTS)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-Italic"):
        filename = f"DaikonicTransitCode{suffix}-VF.ttf"
        if (args.source / filename).resolve() == (args.output / filename).resolve():
            parser.error("Use a separate output directory")
        with TTFont(args.source / filename, recalcTimestamp=False) as font:
            extend(font, args.maximum)
            font.save(args.output / filename)


if __name__ == "__main__":
    main()
