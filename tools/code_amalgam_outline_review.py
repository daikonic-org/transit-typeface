"""Build an upright Code outline review with the shipped OpenType layout."""

from argparse import ArgumentParser
from copy import deepcopy
from itertools import product
from math import hypot
from pathlib import Path
from string import ascii_letters, digits

from fontTools.misc.roundTools import otRound
from fontTools.pens.recordingPen import DecomposingRecordingPointPen
from fontTools.pens.ttGlyphPen import TTGlyphPointPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
import pathops

from audit import shape_from_glyphs
from code_outlines import refresh_bounds
from derive_weights import topology
from font_feature_tools import expanded_variations, sync_variable_advances
from sans_baseline_trial import build_variations, install
from system_italic import designspace
from transit_hinting import add_hinting, clear_hinting


def points_at(glyphs, name):
    recorded = DecomposingRecordingPointPen(glyphs)
    glyphs[name].drawPoints(recorded)
    pen = TTGlyphPointPen(None)
    recorded.replay(pen)
    return pen.glyph(round=lambda x: x)


def normal_box(points):
    left, bottom, right, top = points.calcBounds()
    return left, bottom, max(1, right - left), max(1, top - bottom)


def spread(points, box):
    x, y, dx, dy = box
    return [((px - x) / dx, (py - y) / dy) for px, py in points]


def motion_weights(donor, selected):
    """Interpolate nearby master motion in normalized glyph coordinates."""
    base = spread(donor.coordinates, normal_box(donor.coordinates))
    approved = spread(selected.coordinates, normal_box(selected.coordinates))
    weights = []
    for x, y in approved:
        near = sorted((hypot(a - x, (b - y) * 1.25), i)
                      for i, (a, b) in enumerate(base))[:4]
        values = [(i, 1 / (.025 + distance) ** 3) for distance, i in near]
        total = sum(value for _, value in values)
        weights.append([(i, value / total) for i, value in values])
    return weights


def carry_motion(reference, approved, name, masters, model, default, *, regular_width):
    selected = deepcopy(approved[name])
    drawings = [points_at(glyphs, name) for glyphs in masters]
    donor = drawings[default]
    assert all(g.endPtsOfContours == donor.endPtsOfContours and g.flags == donor.flags for g in drawings)
    weights = motion_weights(donor, selected)
    result = []
    for drawing in drawings:
        changes = [(x - a, y - b)
                   for (x, y), (a, b) in zip(drawing.coordinates, donor.coordinates, strict=True)]
        # Include the part of the master displacement proportional to the width
        # change so an extended terminal stays attached to its letter.
        ref_width = normal_box(donor.coordinates)[2]
        ink_scale = normal_box(drawing.coordinates)[2] / ref_width
        coords = []
        box = normal_box(donor.coordinates)
        left, _, span, _ = normal_box(selected.coordinates)
        for (x, y), nearby in zip(selected.coordinates, weights, strict=True):
            donor_x = box[0] + (x - left) / span * box[2]
            extra = (x - regular_width / 2) - (donor_x - regular_width / 2)
            dx = sum(changes[i][0] * w for i, w in nearby) + extra * (ink_scale - 1)
            dy = sum(changes[i][1] * w for i, w in nearby)
            coords.append((otRound(x + dx), otRound(y + dy)))
        result.append(GlyphCoordinates(coords))
    assert result[default] == selected.coordinates
    variations = build_variations(model, result, expanded_variations(reference, name))
    install(reference, name, selected, variations)


def validate(reference, trial, chars, locations, defaults, selected):
    cmap = reference.getBestCmap()
    old_axes = [(a.axisTag, a.minValue, a.defaultValue, a.maxValue) for a in reference["fvar"].axes]
    assert old_axes == [(a.axisTag, a.minValue, a.defaultValue, a.maxValue) for a in trial["fvar"].axes]
    after = trial.getGlyphSet(location=defaults)
    signatures = {}
    for ch in chars:
        name = cmap[ord(ch)]
        baseline = shape_from_glyphs(after, name)
        signatures[ch] = topology(pathops.simplify(baseline))
    findings = []
    for loc in locations:
        old, new = reference.getGlyphSet(location=loc), trial.getGlyphSet(location=loc)
        for ch in chars:
            name = cmap[ord(ch)]
            assert new[name].width == old[name].width, (loc, ch)
            outline = shape_from_glyphs(new, name)
            try:
                actual = topology(pathops.simplify(outline))
            except pathops.PathOpsError:
                actual = None
            if actual != signatures[ch]:
                inherited = ch not in selected and topology(pathops.simplify(
                    shape_from_glyphs(old, name))) == actual
                findings.append((ch, loc, signatures[ch], actual, "inherited" if inherited else "new"))
            if ch not in selected:
                assert list(outline) == list(shape_from_glyphs(old, name)), (ch, loc)
    return findings


ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "releases/1.5.11/code/VF/DaikonicTransitCode-VF.ttf"
OUTLINES = ROOT / "sources/code/amalgamated-regular.ttx"
FIXED_TABLES = ("cmap", "fvar", "GDEF", "GPOS", "GSUB", "HVAR")


def build(source, output):
    approved = TTFont()
    approved.importXML(OUTLINES)
    with TTFont(source, recalcTimestamp=False) as trial, TTFont(source) as published:
        positions = {axis.axisTag: axis.defaultValue for axis in trial["fvar"].axes}
        assert "ital" not in positions and trial["post"].italicAngle == 0
        clear_hinting(trial)
        locations, model, default = designspace(trial)
        defaults = locations[default]
        masters = [published.getGlyphSet(location=location) for location in locations]
        selected = set(approved.getGlyphOrder())
        cmap = trial.getBestCmap()
        chars = ascii_letters + digits + "ıȷ"
        assert selected <= {cmap[ord(char)] for char in chars}
        for name in sorted(selected):
            carry_motion(trial, approved["glyf"], name, masters, model, default,
                         regular_width=masters[default][name].width)
        sync_variable_advances(trial, selected)
        affected = set(selected)
        for name in trial.getGlyphOrder():
            drawing = trial["glyf"][name]
            if drawing.isComposite() and any(part.glyphName in affected for part in drawing.components):
                refresh_bounds(trial, name)
                affected.add(name)
        add_hinting(trial, horizontal=True)
        output.parent.mkdir(parents=True, exist_ok=True)
        trial.save(output)

        axes = trial["fvar"].axes
        midpoints = [dict(zip((axis.axisTag for axis in axes), values, strict=True))
                     for values in product(*[((axis.minValue + axis.defaultValue) / 2,
                                               (axis.maxValue + axis.defaultValue) / 2) for axis in axes])]
        # Compare the selected drawings directly at Regular, then check the variable face.
        for name in selected:
            glyph = trial["glyf"][name]
            assert glyph.coordinates == approved["glyf"][name].coordinates, name
            assert glyph.endPtsOfContours == approved["glyf"][name].endPtsOfContours, name
            assert glyph.flags == approved["glyf"][name].flags, name
        selected_chars = {char for char in chars if cmap[ord(char)] in selected}
        with TTFont(output) as saved:
            for tag in FIXED_TABLES:
                assert saved.getTableData(tag) == published.getTableData(tag), tag
            assert all(saved["hmtx"][name][0] == published["hmtx"][name][0]
                       for name in saved.getGlyphOrder())
            findings = validate(published, saved, chars, locations + midpoints, defaults, selected_chars)
        print(f"{len(selected)} drawings checked at {len(locations) + len(midpoints)} axis locations")
        for finding in findings:
            print("Contour topology:", finding)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Path to the upright review TTF")
    parser.add_argument("--reference", default=BASELINE, type=Path, help="Shipped upright Code variable font")
    args = parser.parse_args()
    if args.output.resolve() == args.reference.resolve():
        parser.error("The output must be separate from the reference")
    build(args.reference, args.output)


if __name__ == "__main__":
    main()
