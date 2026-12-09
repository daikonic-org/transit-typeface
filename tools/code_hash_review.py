"""Review Code hash connectors against the final punctuation outlines."""

from argparse import ArgumentParser
from itertools import product
from pathlib import Path
from shutil import copyfile

from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont
import uharfbuzz as hb

from audit import spans, shape_from_glyphs
from build_code import write_comparison
from bundle_release import sanitize
from check_code_rebuild import shape
from code_backtick import SOURCE
from code_syntax_build import HASH_BRIDGE, align_hash_bridge, syntax_names
from glyph_proof import outline
from metropolitan_line_rebase import STYLES, face_name
from render_svg import render
from sans_donor_review import name_review_face, preset_locations
from specimens import ROOT


FAMILY = "Daikonic Transit Code Hash Review"
WEIGHTS = {250: "Thin", 300: "Light", 350: "Book", 400: "Regular", 500: "Medium"}


def verify(before, after):
    engines = [hb.Font(hb.Face(path.read_bytes())) for path in (before, after)]
    with TTFont(after) as font:
        names = {token: name for token, name in syntax_names(font).items() if token.startswith("#")}
        locations = preset_locations(font)
        locations.extend({"wght": weight, "wdth": width, "XHGT": 540}
                         for weight, width in product((275, 325, 375, 450), (97, 104)))
        for loc in locations:
            for engine in engines:
                engine.set_variations(loc)
            glyphs = font.getGlyphSet(location=loc)
            donor = shape_from_glyphs(glyphs, "numbersign")
            bridge = shape_from_glyphs(glyphs, HASH_BRIDGE)
            actual = spans(bridge, 0, 0)
            assert len(actual) == 2, (loc, actual)
            left, _, right, _ = donor.bounds
            third = (right - left) / 3
            for start in (left, right - third):
                # Skip diagonals and sample the flat sections on each side.
                sections = [band for i in range(1, 16)
                            for band in spans(donor, start + i * third / 16, 0)]
                for lo, hi in actual:
                    assert any(abs(a - lo) < .01 and abs(b - hi) < .01
                               for a, b in sections), (loc, lo, hi, start)
            for token, name in names.items():
                for flags in ({}, {"liga": False}, {"calt": False}):
                    probe = token + " heading"
                    assert shape(engines[0], probe, flags) == shape(engines[1], probe, flags), (loc, probe, flags)

                shape_path = shape_from_glyphs(glyphs, name)
                pen = RecordingPen()
                glyphs[name].draw(pen)
                positions = [transform[4] for _, (part, transform) in pen.value if part == "numbersign"]
                assert len(positions) == len(token), (token, positions)
                for shift_left, shift_right in zip(positions, positions[1:]):
                    for lo, hi in actual:
                        for y in (lo + 1, (lo + hi) / 2, hi - 1):
                            sections = spans(donor, y, 1)
                            anchor_left = shift_left + sections[-1][1] - 2
                            anchor_right = shift_right + sections[0][0] + 2
                            assert any(left <= anchor_left and right >= anchor_right
                                       for left, right in spans(shape_path, y, 1)), (loc, token, y)


def proof(destination, candidates):
    width, height = 840, 490
    rows = [
        f'<rect width="{width}" height="{height}" fill="#eaf1f0"/>',
        '<text x="26" y="41" font-size="28" font-weight="700">Transit Code · Hash groups</text>',
        '<text x="136" y="79" font-size="16" font-weight="700">Released</text>',
        '<text x="489" y="79" font-size="16" font-weight="700">Matched connectors</text>',
    ]
    upright, italic = candidates
    with TTFont(SOURCE / face_name("code", "")) as source, TTFont(upright) as fixed:
        names = syntax_names(fixed)
        for i, (weight, label) in enumerate(WEIGHTS.items()):
            baseline = 126 + i * 70
            rows.append(f'<text x="26" y="{baseline}" font-size="13">{label} {weight}</text>')
            for x, font in ((136, source), (489, fixed)):
                glyphs = font.getGlyphSet(location={"wght": weight})
                upm = font["head"].unitsPerEm
                for name, dx in (("numbersign", 0), (names["##"], 57), (names["####"], 163)):
                    rows.append(outline(glyphs, name, x + dx, baseline, 0, 42 / upm))
                dx = 0
                for name in ("numbersign", *(names["#" * count] for count in range(2, 7))):
                    rows.append(outline(glyphs, name, x + dx, baseline + 22, 0, 16 / upm))
                    dx += glyphs[name].width * 16 / upm + 10
    rows.append('<text x="26" y="477" font-size="13">Italic Book</text>')
    for x, font in ((136, SOURCE / face_name("code", "-Italic")), (489, italic)):
        with TTFont(font) as slanted:
            glyphs = slanted.getGlyphSet(location={"wght": 350})
            rows.append(outline(glyphs, names["######"], x, 477, 0, 32 / slanted["head"].unitsPerEm))
    path = destination / "Code Hash Ligature Proof.svg"
    write_comparison(path, width, height, rows, [])
    render(path, scale=2)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    candidates = []
    for style in STYLES:
        source = SOURCE / face_name("code", style)
        candidate = args.output / f"{FAMILY.replace(' ', '')}{style}-VF.ttf"
        with TTFont(source, recalcTimestamp=False) as font:
            align_hash_bridge(font)
            name_review_face(font, FAMILY)
            sanitize(font)
            font.save(candidate)
        verify(source, candidate)
        candidates.append(candidate)
        print("Verified", candidate.name, flush=True)
    proof(args.output, candidates)
    for name in ("OFL.txt", "NOTICE.txt"):
        copyfile(ROOT / name, args.output / name)


if __name__ == "__main__":
    main()
