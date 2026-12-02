"""Fit System's tabular figures to the approved, tighter digit grid."""

from argparse import ArgumentParser
from copy import deepcopy
from pathlib import Path
from string import digits

from fontTools.misc.roundTools import otRound
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

from audit import spans
from italic_returns import raw_outline
from system_accents import bounds, install_masters
from system_figures import tabular_substitutions
from system_italic import designspace
from system_metrics import set_advances
from system_width import stem_compensation


GRID_RATIO = 530 / 630
INK_MARGIN_RATIO = .033
SEPARATORS = ".,:"


def flattened(glyphs, name):
    drawing = DecomposingRecordingPen(glyphs)
    with glyphs.pushDepth():
        glyphs[name].draw(drawing)
    pen = TTGlyphPen(None)
    drawing.replay(pen)
    return pen.glyph()


def fit_points(glyph, box, advance, margin, stem):
    """Reduce only excess width, keeping the original vertical point coordinates."""
    left, _, right, _ = box
    limit = advance - 2 * margin
    points = glyph.coordinates
    if right - left > limit:
        correction = stem_compensation(glyph, stem)
        center = (left + right) / 2

        def scaled(factor):
            return GlyphCoordinates(
                (otRound(center + (x - center) * factor + (factor - 1) * dx), y)
                for (x, y), (dx, _) in zip(glyph.coordinates, correction, strict=True)
            )

        outline = deepcopy(glyph)

        def ink_bounds(candidate):
            outline.coordinates = candidate
            pen = BoundsPen(None)
            outline.draw(pen, None)
            return pen.bounds

        low, high = .5, 1.
        for _ in range(16):
            factor = (low + high) / 2
            trial = scaled(factor)
            x0, _, x1, _ = ink_bounds(trial)
            if x1 - x0 <= limit:
                low = factor
            else:
                high = factor
        points = scaled(low)
        left, _, right, _ = ink_bounds(points)
        if right - left > limit:
            raise ValueError(f"Tabular figure width {right - left} exceeds {limit} units")
    dx = otRound((advance - left - right) / 2)
    return GlyphCoordinates((x + dx, y) for x, y in points)


def fit_tabular_grid(font):
    cmap = font.getBestCmap()
    pairs = tabular_substitutions(font)
    names = {char: pairs[cmap[ord(char)]] for char in digits + SEPARATORS}
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=location) for location in locations]
    cells = [2 * otRound(gs[names["1"]].width * GRID_RATIO / 2) for gs in masters]
    ones = [bounds(gs, names["1"]) for gs in masters]
    margins = [otRound((top - bottom) * INK_MARGIN_RATIO) for _, bottom, _, top in ones]
    stems = [
        max(right - left for left, right in spans(raw_outline(gs, names["1"]), bottom + .4 * (top - bottom), 1))
        for gs, (_, bottom, _, top) in zip(masters, ones, strict=True)
    ]
    advances, drawings = {}, {}
    for char, name in names.items():
        widths = cells if char in digits else [cell // 2 for cell in cells]
        clearance = margins if char in digits else [margin // 2 for margin in margins]
        advances[name] = widths
        boxes = [bounds(gs, name) for gs in masters]
        reshape = any(r - l > width - 2 * margin
                      for (l, _, r, _), width, margin in zip(boxes, widths, clearance, strict=True))
        original = font["glyf"][name]
        if not reshape and original.isComposite():
            drawing = deepcopy(original)
            positions = []
            for gs, (left, _, right, _), width in zip(masters, boxes, widths, strict=True):
                instance, _ = gs[name]._getGlyphAndOffset()
                dx = otRound((width - left - right) / 2)
                positions.append(GlyphCoordinates((part.x + dx, part.y) for part in instance.components))
        else:
            glyphs = [flattened(gs, name) for gs in masters]
            drawing = glyphs[default]
            positions = [
                fit_points(glyph, box, width, margin, stem)
                for glyph, box, width, margin, stem in zip(glyphs, boxes, widths, clearance, stems, strict=True)
            ]
        drawings[name] = drawing, positions
    for name, (drawing, positions) in drawings.items():
        install_masters(font, font, name, drawing, positions, model, default)
    set_advances(font, advances, model, multiples={names[char]: 2 for char in digits})


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Folder containing the released System variable faces")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    filenames = ["DaikonicTransitSystem-VF.ttf", "DaikonicTransitSystem-Italic-VF.ttf"]
    sources = [args.source / filename for filename in filenames]
    for source in sources:
        if not source.is_file():
            parser.error(f"Missing System source face: {source}")
    args.output.mkdir(parents=True, exist_ok=True)
    for source in sources:
        with TTFont(source, recalcTimestamp=False) as font:
            fit_tabular_grid(font)
            for record in font["name"].names:
                text = record.toUnicode()
                renamed = text.replace("Daikonic Transit System", "Daikonic Transit System Tabular Review")
                renamed = renamed.replace("DaikonicTransitSystem", "DaikonicTransitSystemTabularReview")
                if renamed != text:
                    record.string = renamed.encode(record.getEncoding())
            font.save(args.output / source.name.replace("System", "SystemTabularReview"))


if __name__ == "__main__":
    main()
