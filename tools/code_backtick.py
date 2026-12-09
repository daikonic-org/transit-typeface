"""Review the spacing backtick's ink and its fit in inline code and templates."""

from argparse import ArgumentParser
from copy import deepcopy
from pathlib import Path
from shutil import copyfile

from fontTools.misc.roundTools import otRound
from fontTools.pens.areaPen import AreaPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.TupleVariation import TupleVariation
import uharfbuzz as hb

from build_code import write_comparison
from bundle_release import sanitize
from check_code_rebuild import shape
from code_boundary_spacing import identifier_glyphs
from code_outlines import refresh_bounds
from code_punctuation_ink import blend_medium
from feature_routing import LANGUAGES
from font_feature_tools import add_features, append_glyph, expanded_variations, sync_variable_advances
from metropolitan_line_rebase import STYLES, face_name
from render_svg import render
from sans_donor_review import name_review_face, preset_locations
from specimens import Panel, ROOT
from system_accents import bounds


FAMILY = "Daikonic Transit Code Backtick Review"
SOURCE = ROOT / "releases/1.5.4/code/VF"
INSET = 90
MAX_SPAN = 32


def add_backtick_ink(font):
    """Use the punctuation blend on a copy of the mark and center it in its cell."""
    name = font.getBestCmap()[ord("`")]
    glyf = font["glyf"]
    part, = glyf[name].components
    donor, matrix = part.getComponentInfo()
    if matrix[:4] != (1, 0, 0, 1) or glyf[donor].numberOfContours != 1:
        raise ValueError("Expected a translated, single-contour backtick donor")
    sync_variable_advances(font, [name])
    spacing = expanded_variations(font, name)
    ink = name + ".ink"
    glyph = deepcopy(glyf[donor])
    append_glyph(font, ink, glyph, deepcopy(font["gvar"].variations[donor]), 0)
    if not blend_medium(font, ink):
        raise ValueError("Expected the backtick donor to vary in weight")
    refresh_bounds(font, ink)
    moves = expanded_variations(font, ink)

    xs = [x for x, _ in glyph.coordinates]
    left, right = min(range(len(xs)), key=xs.__getitem__), max(range(len(xs)), key=xs.__getitem__)
    cell = font["hmtx"][name][0]
    part.glyphName = ink
    part.x = otRound((cell - xs[left] - xs[right]) / 2)
    variations = []
    # Center the existing outline over its variable advance in every region.
    for support in sorted(spacing.keys() | moves.keys()):
        placement, *phantoms = spacing.get(support, [(0, 0)] * 5)
        advance = phantoms[1][0] - phantoms[0][0]
        points = moves.get(support, [(0, 0)] * len(xs))
        dx = otRound((advance - points[left][0] - points[right][0]) / 2)
        variations.append(TupleVariation(dict(support), [(dx, placement[1]), *phantoms]))
    font["gvar"].variations[name] = variations
    refresh_bounds(font, name)
    return name


def position_backticks(font, tick):
    """Fit paired single backticks around short spans of inline text."""
    names = set(font.getGlyphOrder())
    edges = identifier_glyphs(font, contextual=True) - {".notdef"}
    edges |= names & {"dollar", "parenleft", "parenright", "bracketleft", "bracketright",
                      "braceleft", "braceright", "quotesingle", "quotedbl"}
    content = names - {tick, ".notdef", ".null", "nonmarkingreturn", "uni000D", "uni000A"}
    rules = [
        LANGUAGES,
        f"@BacktickEdge = [{' '.join(sorted(edges))}];",
        f"@BacktickContent = [{' '.join(sorted(content))}];",
        "feature kern {",
        "lookup BacktickFit useExtension {",
        f"ignore pos {tick} {tick}', {tick}' {tick};",
    ]
    for length in range(1, MAX_SPAN + 1):
        inside = " ".join(["@BacktickEdge"] if length == 1 else
                          ["@BacktickEdge", *["@BacktickContent"] * (length - 2), "@BacktickEdge"])
        rules.append(f"pos {tick} {inside} {tick}' <-{INSET} 0 0 0>;")
        rules.append(f"pos {tick}' <{INSET} 0 0 0> {inside} {tick};")
    add_features(font, "\n".join([*rules, "} BacktickFit;", "} kern;"]))


def verify(source, candidate, tick):
    engine = hb.Font(hb.Face(candidate.read_bytes()))
    with TTFont(source) as original, TTFont(candidate) as review:
        for tag in ("cmap", "GSUB"):
            assert original.getTableData(tag) == review.getTableData(tag), tag
        locations = [*preset_locations(review), {"wght": 400, "wdth": 100, "XHGT": 540}]
        for location in locations:
            engine.set_variations(location)
            before, after = (font.getGlyphSet(location=location) for font in (original, review))
            assert all(before[name].width == after[name].width for name in original.getGlyphOrder()), location
            left, _, right, _ = bounds(after, tick)
            assert abs(left + right - after[tick].width) <= 3, location
            for name in ("gravecomb", "agrave", "egrave"):
                assert bounds(before, name) == bounds(after, name), (name, location)
            areas = []
            for glyphs in (before, after):
                pen = AreaPen(glyphs)
                glyphs[tick].draw(pen)
                areas.append(abs(pen.value))
            if location["wght"] < 500:
                assert areas[0] < areas[1], (location, areas)
            else:
                assert abs(areas[1] - areas[0]) < .01 * areas[0], (location, areas)
            for sample, offsets in (
                ("`abc`", [INSET, -INSET]), ("tag`hello world`", [INSET, -INSET]),
                ("`hello, ${name}`", [INSET, -INSET]), ("`a`+`b`", [INSET, -INSET] * 2),
                ("`", [0]), ("`abc", [0]), ("abc`", [0]), ("``abc``", [0] * 4),
            ):
                current, plain = (shape(engine, sample, {"kern": enabled}) for enabled in (True, False))
                assert [row[:4] for row in current] == [row[:4] for row in plain], (location, sample)
                actual = [a[4] - b[4] for a, b in zip(current, plain, strict=True) if a[0] == tick]
                assert actual == offsets, (location, sample, actual, offsets)


def proof(output, faces):
    width, height = 1080, 590
    rows = [
        f'<rect width="{width}" height="{height}" fill="#eaf1f0"/>',
        '<text x="32" y="44" font-size="29" font-weight="700">Transit Code backtick</text>',
        '<text x="175" y="86" font-size="15" font-weight="700">Centered · kerning off</text>',
        '<text x="615" y="86" font-size="15" font-weight="700">Paired · kerning on</text>',
    ]
    panels = []
    for variant, path in enumerate(faces):
        panel = Panel(f"backtick-{variant}", {"font": str(path.resolve())})
        for row, (weight, label) in enumerate(((250, "Thin 250"), (350, "Book 350"),
                                                (400, "Regular 400"), (500, "Medium 500"))):
            baseline = 126 + variant * 216 + row * 44
            rows.append(f'<text x="32" y="{baseline}" font-size="13">{label}{" Italic" if variant else ""}</text>')
            for x, enabled in ((175, False), (615, True)):
                panel.text("`abc`    `hello world`    `x`", x, baseline, 23, weight,
                           "#153b40", features={"kern": enabled})
        panels.append(panel)
    panels[0].text("const label = `hello, ${name}`;", 175, 528, 14, 350, "#153b40", features={"kern": False})
    panels[0].text("const label = `hello, ${name}`;", 615, 528, 14, 350, "#153b40", features={"kern": True})
    result = output / "Code Backtick Proof.svg"
    write_comparison(result, width, height, rows, panels)
    render(result, scale=2)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    faces = []
    for style in STYLES:
        source = SOURCE / face_name("code", style)
        path = args.output / f"{FAMILY.replace(' ', '')}{style}-VF.ttf"
        with TTFont(source, recalcTimestamp=False) as font:
            tick = add_backtick_ink(font)
            position_backticks(font, tick)
            name_review_face(font, FAMILY)
            sanitize(font)
            font.save(path)
        verify(source, path, tick)
        faces.append(path)
    proof(args.output, faces)
    for name in ("OFL.txt", "NOTICE.txt"):
        copyfile(ROOT / name, args.output / name)


if __name__ == "__main__":
    main()
