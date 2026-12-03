"""Proof rounder parentheses and larger arithmetic signs in Transit Code."""

from argparse import ArgumentParser
from copy import deepcopy
from itertools import pairwise, product
from math import hypot
from pathlib import Path

from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

from code_case_positioning import align_lining_figures, ink_bounds
from check_code_rebuild import shape
import uharfbuzz as hb
from code_delimiter_revision import draw
from code_outlines import component_users, refresh_bounds
from code_weight_width_trial import name_trial, sanitize
from font_feature_tools import expanded_variations
from sans_baseline_trial import build_variations, install
from specimens import ROOT
from system_italic import designspace


FAMILY = "Daikonic Transit Code Math Shape Review"
SOURCE = ROOT / "releases/1.4.2/code/VF"
PAREN_CURL = 58
PLUS_REACH = 16
PLUS_RISE = 8
MULTIPLY_REACH = 13
MULTIPLY_WEIGHT_GAIN = .16
DIVISION_DOT_SPREAD = 24


def round_parenthesis(points, width_scale, direction):
    _, bottom, _, top = points.calcBounds()
    center = (bottom + top) / 2
    radius = (top - bottom) / 2
    # Apply the same horizontal displacement to both edges at a given height.
    # Keep the spine in place with progressively more curl toward the tips.
    curl = direction * PAREN_CURL * width_scale
    return ((x + curl * ((y - center) / radius) ** 2, y) for x, y in points)


def extend_plus(points, width_scale):
    left, bottom, right, top = points.calcBounds()
    return (
        (x + ((x == right) - (x == left)) * PLUS_REACH * width_scale,
         y + ((y == top) - (y == bottom)) * PLUS_RISE)
        for x, y in points
    )


def extend_multiply(points, width_scale):
    left, bottom, right, top = points.calcBounds()
    center = (left + right) / 2
    reach = MULTIPLY_REACH
    # Move both ends of each terminal together along the diagonal.
    return (
        (x + (reach if x > center else -reach) * width_scale,
         y + (reach if y == top else -reach)) if y in (bottom, top) else (x, y)
        for x, y in points
    )


def expand_multiply(points, amount):
    """Move the diagonal edges outward while leaving the terminal cuts horizontal."""
    points = tuple(points)

    def cross(ax, ay, bx, by):
        return ax * by - ay * bx

    edges = list(pairwise((*points, points[0])))
    area = sum(cross(*start, *end) for start, end in edges)
    outward = amount / 2 if area < 0 else -amount / 2
    lines = []
    for (x, y), (next_x, next_y) in edges:
        dx, dy = next_x - x, next_y - y
        offset = outward / hypot(dx, dy) if dy else 0
        lines.append((x - dy * offset, y + dx * offset, dx, dy))
    for (x, y, dx, dy), (x2, y2, dx2, dy2) in pairwise((lines[-1], *lines)):
        ratio = cross(x2 - x, y2 - y, dx2, dy2) / cross(dx, dy, dx2, dy2)
        yield x + dx * ratio, y + dy * ratio


def edit_drawings(font, *, heavier_multiply=False):
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=location) for location in locations]
    edits = {"plus": extend_plus, "multiply": extend_multiply,
             "parenleft": lambda points, width: round_parenthesis(points, width, 1)}
    # The right primary arc is a mirrored component of the left.
    if "parenleft.rail" in font["glyf"]:
        edits.update({
            "parenleft.rail": lambda points, width: round_parenthesis(points, width, 1),
            "parenright.rail": lambda points, width: round_parenthesis(points, width, -1),
        })
    for name, transform in edits.items():
        coordinates = []
        for gs in masters:
            points = transform(draw(gs, name).coordinates, gs["space"].width / 600)
            if heavier_multiply and name == "multiply":
                _, bottom, _, top = ink_bounds(gs, "minus")
                points = expand_multiply(points, MULTIPLY_WEIGHT_GAIN * (top - bottom))
            coordinates.append(GlyphCoordinates((otRound(x), otRound(y)) for x, y in points))
        glyph = deepcopy(font["glyf"][name])
        glyph.coordinates = coordinates[default]
        metrics = expanded_variations(font, name)
        install(font, name, glyph, build_variations(model, coordinates, metrics))

    divide = font["glyf"]["divide"]
    low, high = sorted((part for part in divide.components if part.glyphName == "diamond.punctuation"),
                       key=lambda part: part.y)
    low.y -= DIVISION_DOT_SPREAD
    high.y += DIVISION_DOT_SPREAD
    refresh_bounds(font, "divide")

    updated = set(edits) | {"divide"}
    dependents = set(component_users(font, updated)) - updated
    while dependents:
        for name in sorted(dependents):
            refresh_bounds(font, name)
        updated.update(dependents)
        dependents = set(component_users(font, dependents)) - updated


def apply_math_review(font, *, heavier_multiply=False):
    align_lining_figures(font)
    edit_drawings(font, heavier_multiply=heavier_multiply)


def verify_math_review(source, candidate):
    """Verify release geometry and that figure contexts only move positioned ink."""
    with TTFont(source) as prior, TTFont(candidate) as font:
        apply_math_review(prior, heavier_multiply=True)
        for tag in ("cmap", "glyf", "gvar", "hmtx", "HVAR", "fvar", "STAT", "GSUB", "GDEF", "GPOS"):
            assert prior.getTableData(tag) == font.getTableData(tag), (candidate, tag)

    before, after = (hb.Font(hb.Face(p.read_bytes())) for p in (source, candidate))
    raised = {"2 + 2 = 4": 2, "N <= 64": 1, "6 × 4 ÷ 2": 2, "a[0]": 2,
              "(1.5)": 2, "Vec<4>": 2, "[0]": 2}
    controls = ("a + b", "[x1]", "2 + u8", "x4.5 + 2", "Vec::<4>", "x::x", "string const")
    for weight, width in product((350, 400, 500), (94, 100, 108)):
        for engine in (before, after):
            engine.set_variations({"wght": weight, "wdth": width})
        for text, count in raised.items():
            old, new = (shape(engine, text, {}) for engine in (before, after))
            assert [r[:-1] for r in old] == [r[:-1] for r in new], (candidate, text)
            changes = [(a[-1], b[-1]) for a, b in zip(old, new, strict=True) if a[-1] != b[-1]]
            assert len(changes) == count and all(y == 38 and x in (-32, -47) for x, y in changes), (
                candidate, text, changes,
            )
        for text in controls:
            assert shape(before, text, {}) == shape(after, text, {}), (candidate, text)
        for text in (*raised, *controls):
            flags = {"case": True}
            assert shape(before, text, flags) == shape(after, text, flags), (candidate, text, flags)


def build(source, output, *, heavier_multiply=False):
    family = "Daikonic Transit Code Multiply Review" if heavier_multiply else FAMILY
    output.mkdir(parents=True, exist_ok=True)
    for suffix in ("-VF.ttf", "-Italic-VF.ttf"):
        path = source / ("DaikonicTransitCode" + suffix)
        with TTFont(path, recalcTimestamp=False) as font:
            apply_math_review(font, heavier_multiply=heavier_multiply)
            stem = family.replace(" ", "")
            for instance in font["fvar"].instances:
                for record in font["name"].names:
                    if record.nameID == instance.postscriptNameID:
                        record.string = record.toUnicode().replace("DaikonicTransitCode", stem, 1)
            target = output / (name_trial(font, family, variable=True) + ".ttf")
            font.save(target)
            sanitize(target)
            print(target, flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--heavier-multiply", action="store_true", help="add weight to the diagonal strokes of ×")
    args = parser.parse_args()
    build(args.source, args.output, heavier_multiply=args.heavier_multiply)
