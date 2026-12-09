"""Review space absorption at Code comment delimiters."""

from argparse import ArgumentParser
from itertools import product
from pathlib import Path
from shutil import copyfile

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import Glyph
import uharfbuzz as hb

from build_code import write_comparison
from bundle_release import sanitize
from check_code_rebuild import shape
from code_backtick import SOURCE
from code_boundary_spacing import identifier_glyphs
from code_operator_review import inherit_space
from feature_routing import COMPACTION, LANGUAGES, features, glyph_state, relaxed_operator_parts
from font_feature_tools import add_features, append_glyph
from metropolitan_line_rebase import STYLES, face_name
from render_svg import render
from sans_donor_review import name_review_face, preset_locations
from specimens import Panel, ROOT


FAMILY = "Daikonic Transit Code Comment Review"
COMMENT_SPACE = "temp.commentSpace"
SAMPLES = (
    "// A short note",
    "next(); // An inline comment",
    "/* Block comment */",
    "/*left*/",
    "/** A doc comment */",
    "/*  aligned    text  */",
)


def position_comment_spaces(font):
    """Absorb the single space toward comment text without changing the marks."""
    left, right = relaxed_operator_parts(font)["//"]
    spaced_left, spaced_right = left + ".spaced.2.0", right + ".spaced.2.1"
    cmap = font.getBestCmap()
    body = {name for cp, name in cmap.items() if chr(cp).isprintable() and not chr(cp).isspace()}
    body.update(identifier_glyphs(font, contextual=True))
    body.difference_update({".notdef", "space", "slash", "asterisk"})
    append_glyph(font, COMMENT_SPACE, Glyph(), [], 0)
    inherit_space(font, COMMENT_SPACE)

    gsub = font["GSUB"].table
    first_new_lookup = len(gsub.LookupList.Lookup)
    add_features(font, f"""
        {LANGUAGES}
        @CommentText = [{' '.join(sorted(body))}];
        lookup AbsorbCommentSpace {{ sub space by {COMMENT_SPACE}; }} AbsorbCommentSpace;
        lookup RestoreCommentLeft {{ sub {spaced_left} by {left}; }} RestoreCommentLeft;
        lookup RestoreCommentRight {{ sub {spaced_right} by {right}; }} RestoreCommentRight;
        feature {COMPACTION} {{
            lookup FitCommentSpaces {{
                sub {left} {right} space' lookup AbsorbCommentSpace @CommentText;
                sub {spaced_left}' lookup RestoreCommentLeft
                    {spaced_right}' lookup RestoreCommentRight
                    space' lookup AbsorbCommentSpace @CommentText;
                sub slash asterisk space' lookup AbsorbCommentSpace @CommentText;
                sub slash asterisk asterisk space' lookup AbsorbCommentSpace @CommentText;
                sub @CommentText space' lookup AbsorbCommentSpace asterisk slash;
            }} FitCommentSpaces;
        }} {COMPACTION};
    """)
    indices = [i for i in features(font, "GSUB")[COMPACTION].LookupListIndex if i >= first_new_lookup]
    glyph_state(font, gsub, dict.fromkeys(indices, (COMPACTION, ("calt", COMPACTION), "liga")))


def verify(source, path):
    original, candidate = (hb.Font(hb.Face(font.read_bytes())) for font in (source, path))
    with TTFont(path) as font:
        locations = [*preset_locations(font), {"wght": 400, "wdth": 100, "XHGT": 540}]
    cases = {
        "// note": 1,
        "  // note": 1,
        "next(); // note": 1,
        "x// note": 1,
        "/* note */": 2,
        "/* note*/": 1,
        "/*note */": 1,
        "a /* note */ b": 2,
        "/** doc */": 2,
        "//  aligned": 0,
        "/*  aligned  */": 0,
        "/* */": 0,
        "/*note*/": 0,
        "//": 0,
        "https:// host": 0,
        "/// docs": 0,
        "x / * y": 0,
        "x := y": 0,
    }
    for location in locations:
        for engine in (original, candidate):
            engine.set_variations(location)
        cell = shape(original, " ", {})[0][2]
        for (text, markers), (liga, calt, flip) in product(cases.items(), product((False, True), repeat=3)):
            flags = {"liga": liga, "calt": calt, COMPACTION: flip}
            before, after = (shape(engine, text, flags) for engine in (original, candidate))
            if not (liga and calt != flip and markers):
                assert after == before, (location, text, flags, after)
                continue
            assert sum(row[0] == COMMENT_SPACE and row[2] == 0 for row in after) == markers
            assert [row[1] for row in after] == [row[1] for row in before], (location, text, flags)
            assert sum(row[2] for row in after) == (len(text) - markers) * cell, (
                location, text, flags, after,
            )
            assert len([row for row in after if row[0] == "space"]) == text.count(" ") - markers


def proof(destination, faces):
    width, height = 1160, 592
    rows = [
        f'<rect width="{width}" height="{height}" fill="#eaf1f0"/>',
        '<text x="32" y="42" font-size="29" font-weight="700">Transit Code comment spacing</text>',
        '<text x="32" y="79" font-size="15" font-weight="700">Self-aligning off</text>',
        '<text x="592" y="79" font-size="15" font-weight="700">Self-aligning on</text>',
    ]
    panels = []
    for variant, path in zip(("Upright", "Italic"), faces, strict=True):
        start = 114 if variant == "Upright" else 355
        rows.append(f'<text x="32" y="{start}" font-size="13" font-weight="700">{variant} · Book 350</text>')
        panel = Panel(f"comments-{variant.lower()}", {"font": str(path.resolve())})
        for i, text in enumerate(SAMPLES):
            for x, enabled in ((32, False), (592, True)):
                panel.text(text, x, start + 34 + 30 * i, 22, 350, "#153b40",
                           features={COMPACTION: not enabled})
        panels.append(panel)
    path = destination / "Code Comment Spacing Proof.svg"
    write_comparison(path, width, height, rows, panels)
    render(path, scale=2)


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
            position_comment_spaces(font)
            name_review_face(font, FAMILY)
            sanitize(font)
            font.save(path)
        verify(source, path)
        faces.append(path)
        print("Verified", path.name, flush=True)
    proof(args.output, faces)
    for name in ("OFL.txt", "NOTICE.txt"):
        copyfile(ROOT / name, args.output / name)


if __name__ == "__main__":
    main()
