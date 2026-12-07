"""Align the colon dots to the equal bars in the Code assignment ligature."""

from argparse import ArgumentParser
from pathlib import Path

from fontTools.misc.roundTools import otRound
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

from audit import shape_from_glyphs
from code_outlines import component_users, refresh_bounds
from code_syntax_build import syntax_names
from code_weight_width_trial import name_trial, sanitize
from font_feature_tools import expanded_variations
from specimens import ROOT, TTFont, specimen_families
from system_italic import designspace


def center_y(outline):
    _, low, _, high = outline.bounds
    return (low + high) / 2


def align_assignment(font):
    name = syntax_names(font)[":="]
    glyph = font["glyf"][name]
    parts = glyph.components
    assert [part.glyphName for part in parts] == ["period", "period", "equal"], name

    locations, model, default = designspace(font)
    masters = []
    for location in locations:
        glyphs = font.getGlyphSet(location=location)
        instance, _ = glyphs[name]._getGlyphAndOffset()
        lower, upper, equal = instance.components
        assert lower.y < upper.y
        bars = shape_from_glyphs(glyphs, equal.glyphName)
        low_y, high_y = sorted(center_y(bar) for bar in bars.contours)
        dot_y = center_y(shape_from_glyphs(glyphs, lower.glyphName))
        masters.append(GlyphCoordinates([
            (0, otRound(low_y + equal.y - dot_y)),
            (0, otRound(high_y + equal.y - dot_y)),
        ]))

    previous = expanded_variations(font, name)
    for part, (_, y) in zip(parts[:2], masters[default], strict=True):
        part.y = y
    deltas = {tuple(sorted(support.items())): points
              for support, points in zip(model.supports, model.getDeltas(masters), strict=True)
              if support}
    zeroes = [(0, 0)] * (len(parts) + 4)
    tuples = []
    for region in sorted(previous.keys() | deltas.keys()):
        coordinates = list(previous.get(region, zeroes))
        for i, (_, y) in enumerate(deltas.get(region, zeroes)[:2]):
            coordinates[i] = coordinates[i][0], otRound(y)
        if any(x or y for x, y in coordinates):
            tuples.append(TupleVariation(dict(region), coordinates))
    font["gvar"].variations[name] = tuples

    changed = {name}
    pending = changed
    while pending:
        for glyph_name in sorted(pending):
            refresh_bounds(font, glyph_name)
        pending = set(component_users(font, pending)) - changed
        changed.update(pending)
    return changed


def build(output):
    output.mkdir(parents=True, exist_ok=True)
    selection = specimen_families()["code"]
    upright = ROOT / selection["font"]
    family = selection["name"] + " Assignment Trial"
    for source in (upright, upright.with_name(upright.name.replace("-VF", "-Italic-VF"))):
        with TTFont(source, recalcTimestamp=False) as font:
            align_assignment(font)
            for instance in font["fvar"].instances:
                style = font["name"].getDebugName(instance.subfamilyNameID)
                instance.postscriptNameID = font["name"].addName(
                    family.replace(" ", "") + "-" + style.replace(" ", "")
                )
            output_file = output / (name_trial(font, family, variable=True) + ".ttf")
            font.save(output_file)
        sanitize(output_file)
        print(output_file)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
