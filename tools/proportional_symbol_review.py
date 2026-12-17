"""Build the Sans and System symbol and single-storey g revisions."""

from argparse import ArgumentParser
from copy import deepcopy
from math import radians, tan
from pathlib import Path

import pathops
from fontTools.misc.roundTools import otRound
from fontTools.misc.transform import Identity, Transform
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

from audit import spans
from code_arrowhead_bevel import horizontal_terminals
from code_comma import DEPTH, approved_comma, place_points
from code_math import arrow_head_drawing, arrow_shaft, arrow_slopes, chevron
from code_outlines import component_users, refresh_bounds
from code_weight_width_trial import sanitize
from font_feature_tools import append_glyph, expanded_variations
from fontra_source import export_local_projects
from italic_returns import raw_outline
from italic_native_review import rebuild_italic_returns
from kern_clearance import ink_extents
from oldstyle_figures import add_oldstyle_figures
from sans_baseline_trial import build_variations, clear_hints, components, install
from sans_donor_constructions import ARROWS
from sans_ligature_construction import rebuild_hook_ligatures
from specimens import ROOT, specimen_families
from system_italic import designspace, keep_ligatures_joined, rebuild_f_crown, rebuild_italic_g
from upright_g import rebuild_upright_g


COMMA_FORMS = {"comma": (5, 1), "quoteright": (4, 1), "quoteleft": (4, -1),
               "quotedblright": (4, 1), "quotedblleft": (4, -1)}


def arrow_frame(char):
    if char in "↑↕⇑⇕":
        return Transform(0, 1, -1, 0, 0, 0)
    if char in "↓⇓":
        return Transform(0, -1, -1, 0, 0, 0)
    if char in "←⇐":
        return Transform(-1, 0, 0, 1, 0, 0)
    return Identity


def shaft_geometry(old, band_count):
    left, _, right, _ = old.bounds
    center = (left + right) / 2
    for fraction in (0, -.025, .025, -.05, .05, -.1, .1):
        bands = spans(old, center + fraction * (right - left), 0)
        if len(bands) == band_count:
            axis = (bands[0][0] + bands[-1][1]) / 2
            return left, right, axis, [(bottom - axis, top - axis) for bottom, top in bands]
    raise ValueError("Unexpected arrow shaft geometry")


def bevel_arrows(font, masters, model, default, slant):
    cmap = font.getBestCmap()
    donor = raw_outline(masters[default], cmap[ord("→")]).transform(*slant.inverse())
    slopes = arrow_slopes(donor)
    head_names = {}
    rows = {}
    for vertical, representative in ((False, "→"), (True, "↑")):
        frame = slant.transform(arrow_frame(representative))
        originals = [raw_outline(glyphs, cmap[ord(representative)]).transform(*frame.inverse()) for glyphs in masters]
        for short in (False, True):
            key = vertical, short
            name = "operator.arrowHead" + (".vertical" if vertical else "") + (".short" if short else "")
            head_names[key] = name
            rows[key] = []
            heads = []
            for old in originals:
                _, _, _, [(bottom, top)] = shaft_geometry(old, 1)
                rise = (old.bounds[3] - old.bounds[1]) / 2
                head = arrow_head_drawing(slopes, rise * (.76 if short else 1), top - bottom)
                head.coordinates = horizontal_terminals(head.coordinates)
                path = pathops.Path()
                head.draw(path.getPen(), None)
                rows[key].append(ink_extents(path, step=1))
                heads.append(head)
            append_glyph(font, name, heads[default],
                         build_variations(model, [head.coordinates for head in heads]), 0)

    for family in ARROWS:
        for char in family:
            name = cmap[ord(char)]
            shaft_name = name + ".shaft"
            vertical = char in "↑↓↕⇑⇓⇕"
            paired = char in "↔↕⇔⇕"
            key = vertical, paired
            frame = slant.transform(arrow_frame(char))
            shafts, transforms = [], []
            for i, glyphs in enumerate(masters):
                old = raw_outline(glyphs, name).transform(*frame.inverse())
                left, right, axis, bands = shaft_geometry(old, 2 if char in ARROWS[1] else 1)
                shaft = arrow_shaft(rows[key][i], bands, left, right, paired=paired)
                pen = TTGlyphPen(None)
                shaft.draw(TransformPen(pen, frame.translate(0, axis)))
                shafts.append(pen.glyph())
                parts = [Identity, frame.translate(right, axis)]
                if paired:
                    parts.append(frame.transform((-1, 0, 0, -1, left, axis)))
                transforms.append(parts)
            append_glyph(font, shaft_name, shafts[default],
                         build_variations(model, [shaft.coordinates for shaft in shafts]), 0)
            pen = TTGlyphPen(font.getGlyphSet())
            donors = [shaft_name] + [head_names[key]] * (2 if paired else 1)
            for donor, transform in zip(donors, transforms[default], strict=True):
                pen.addComponent(donor, transform)
            points = [GlyphCoordinates(tuple(map(otRound, part[4:])) for part in parts) for parts in transforms]
            install(font, name, pen.glyph(), build_variations(model, points, expanded_variations(font, name)))


def add_comparisons(font, masters, model, default, slant):
    glyf = font["glyf"]
    head_name = "operator.comparisonHead"
    rule_name = "operator.comparisonRule"
    heads, rules, reflected = [], [], []
    for glyphs in masters:
        angle, _ = glyphs["less"]._getGlyphAndOffset()
        greater, _ = glyphs["greater"]._getGlyphAndOffset()
        mirror, = greater.components
        upright_points = [slant.inverse().transformPoint(p) for p in angle.coordinates]
        left, right = (fn(x for x, _ in upright_points) for fn in (min, max))
        bottom, top = (fn(y for _, y in upright_points) for fn in (min, max))
        lower, upper = sorted((p.bounds[1], p.bounds[3]) for p in raw_outline(glyphs, "equal").contours)
        pitch = (sum(upper) - sum(lower)) / 2
        thickness = (lower[1] - lower[0] + upper[1] - upper[0]) / 2
        center = (bottom + top + pitch) / 2
        rise = (top - bottom) / 2
        head, bevel, depth = chevron(left, right, center, rise, thickness)
        pen = TTGlyphPen(None)
        head.draw(TransformPen(pen, slant))
        heads.append(pen.glyph())
        left_y, right_y = center - bevel - pitch, center - rise - pitch
        rule = [(left, left_y), (left, left_y + depth),
                (right, right_y + depth), (right, right_y)]
        pen = TTGlyphPen(None)
        first, *remaining = map(slant.transformPoint, rule)
        pen.moveTo(first)
        for point in remaining:
            pen.lineTo(point)
        pen.closePath()
        rules.append(pen.glyph())
        reflected.append(GlyphCoordinates([(otRound(mirror.x), otRound(mirror.y))]))

    for name, forms in ((head_name, heads), (rule_name, rules)):
        append_glyph(font, name, forms[default], build_variations(model, [g.coordinates for g in forms]), 0)

    less = components([(head_name, (0, 0)), (rule_name, (0, 0))])
    origins = [GlyphCoordinates([(0, 0), (0, 0)])] * len(masters)
    mirror = deepcopy(glyf["greater"])
    mirror.components[0].glyphName = "lessequal"
    for char, name, donor, glyph, points in (
        ("≤", "lessequal", "less", less, origins),
        ("≥", "greaterequal", "greater", mirror, reflected),
    ):
        variations = build_variations(model, points, expanded_variations(font, donor))
        append_glyph(font, name, glyph, variations, font["hmtx"][donor][0], metric_source=donor)
        for table in font["cmap"].tables:
            if table.isUnicode() and table.format in (4, 12):
                table.cmap[ord(char)] = name


def rounded_commas_and_quotes(font, masters, model, default, slant):
    approved = approved_comma()
    for name, (start, direction) in COMMA_FORMS.items():
        variations = expanded_variations(font, name)
        positions = []
        for glyphs in masters:
            mark, _ = glyphs[name]._getGlyphAndOffset()
            points = []
            offset = 0
            for end in mark.endPtsOfContours:
                contour = [(direction * x, direction * y) for x, y in
                           map(slant.inverse().transformPoint, mark.coordinates[offset:end + 1])]
                crown = contour[start:start + 3]
                toe_y, toe_x = min((y, x) for x, y in contour)
                fitted = place_points(approved.coordinates, crown, toe_y)
                old_toe = next(x for (x, _), (_, v) in zip(fitted, approved.coordinates, strict=True) if v == -DEPTH)
                # Preserve the original toe position while the crown stays on its
                # own bearings. The shift falls to zero at the diamond's shoulders.
                for (x, y), (_, v) in zip(fitted, approved.coordinates, strict=True):
                    x += (toe_x - old_toe) * max(0, -v) / DEPTH
                    points.append(tuple(map(otRound, slant.transformPoint((direction * x, direction * y)))))
                offset = end + 1
            positions.append(GlyphCoordinates(points))

        glyph = deepcopy(approved)
        count = len(approved.coordinates)
        contours = len(positions[default]) // count
        glyph.numberOfContours = contours
        glyph.endPtsOfContours = [count * i - 1 for i in range(1, contours + 1)]
        glyph.flags = approved.flags * contours
        glyph.coordinates = positions[default]
        clear_hints(glyph)
        install(font, name, glyph, build_variations(model, positions, variations))
    for name in ("semicolon", "quotesinglbase", "quotedblbase"):
        refresh_bounds(font, name)


def apply_review(font):
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=location) for location in locations]
    slant = Transform(1, 0, tan(radians(-font["post"].italicAngle)), 1, 0, 0)
    bevel_arrows(font, masters, model, default, slant)
    add_comparisons(font, masters, model, default, slant)
    rounded_commas_and_quotes(font, masters, model, default, slant)
    if slant == Identity:
        family = "system" if font["name"].getBestFamilyName().startswith("Daikonic Transit System") else "sans"
        rebuild_upright_g(font, family, masters, model, default)


def build_face(source, output):
    from transit_hinting import clear_hinting

    if output.resolve() == source.resolve():
        raise ValueError("Choose a separate output directory.")
    with TTFont(source, recalcTimestamp=False) as font:
        clear_hinting(font)
        apply_review(font)
        sans = font["name"].getBestFamilyName().startswith("Daikonic Transit Sans")
        if font["post"].italicAngle:
            with TTFont(source.with_name(source.name.replace("-Italic-VF", "-VF"))) as upright:
                if sans:
                    rebuild_italic_returns(font, upright)
                    rebuild_hook_ligatures(font, upright)
                else:
                    space = designspace(font)
                    rebuild_f_crown(font, upright, *space)
                    rebuild_italic_g(font, upright, *space, align_to_q=True)
                    keep_ligatures_joined(font)
                    for name in component_users(font, {"f", "g"}):
                        refresh_bounds(font, name)
        elif sans:
            rebuild_hook_ligatures(font, font)
        add_oldstyle_figures(font)
        font.save(output)
    sanitize(output)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--no-fontra", action="store_true", help="build font binaries only")
    args = parser.parse_args()
    outputs = []
    for key in ("sans", "system"):
        upright = ROOT / specimen_families()[key]["font"]
        italic = upright.with_name(upright.name.replace("-VF", "-Italic-VF"))
        directory = args.output / key
        directory.mkdir(parents=True, exist_ok=True)
        for source in (upright, italic):
            output = directory / source.name
            build_face(source, output)
            print(output, flush=True)
            outputs.append(output)
    if not args.no_fontra:
        export_local_projects(outputs)


if __name__ == "__main__":
    main()
