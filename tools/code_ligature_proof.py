"""Check and render Transit Code's standard programming ligatures."""

from argparse import ArgumentParser
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont
import uharfbuzz as hb

from build_code import write_comparison
from check_code_rebuild import shape
from code_standard_ligatures import (
    ARROWS, COMMENT_TOKENS, COMPOUND_INPUTS, DELIMITER_TOKENS, LOGIC_BOTTOM,
    OPERATOR_TOKENS, READER_TOKENS, STAR_CONTEXTS, STAR_RISE_EM, WRAPPED, arrow_cells, star_rises,
)
from render_svg import render, render_pdf
from sans_donor_review import name_review_face
from specimens import Panel, ROOT


REFERENCE = ROOT / "releases/1.5.7/code/VF"
FAMILY = "Daikonic Transit Code Ligature Review"
EDGE_SAMPLES = (
    ("Boolean conjunction", "&&    a&&b    a && b"),
    ("Compound assignment and triple ampersand", "a &&= b    a&&&b    a &&&& b"),
    ("Powers and emphasis", "**    ***    a***b    ***bold***"),
    ("Parentheses and comments", "(***)    (***x    x***)    /***doc***/"),
    ("Literal spacing and longer runs", "* * *    (****)    /****/"),
)
SAMPLES = (
    ("Rust attributes and comments", "#![allow(dead_code)]  #[test]"),
    ("Documentation comments", "/// Describe this  //! Module"),
    ("Block comments", "/*inline*/  /** doc */  (* note *)"),
    ("Markup and fragments", "<!-- note -->  <Box/>  </Box>  </>"),
    ("Functional operators", "f <$> xs <+> ys  x <~> y  x <* y"),
    ("Pipes and delimiters", "let a = [|1; 2|]  a ||| b  a |||> f"),
    ("Powers and assignments", "x++  --n  2**8  x //= y  n %= 2"),
    ("Option and exception operators", "x?:fallback  x!!.length  !:  ;;"),
    ("Long arrows", "a --> b <== c  a <--> b <==> c"),
    ("Single and double heads", "-> ->> =>  ==> =>> ==>>"),
    ("Nested generics and turbofish", "Vec<Vec<T>>  Vec::<T>()  n<<=2"),
    ("Logic and comparisons", "x != y  x === y  a || b  p |-> _|_"),
    *EDGE_SAMPLES,
)
CONTROLS = (
    "Vec<Vec<T>>", "Vec::<T>()", "fn f<T>() -> T", "a < b", "a > b", "x | y",
    "x & y", "x + y", "x?.name", "x!.name", "x := y", "a || b", "||> f",
    "n<<=2", "n>>=2", "x === y", "x !== y", "r'hello' '\\n'", "x .... y",
)


def engine(path):
    return hb.Font(hb.Face(path.read_bytes()))


def advance(result):
    return sum(glyph[2] for glyph in result)


def verify_repeated_operators(font, cell, flags, rise):
    contexts = (
        ("", ""), ("a", "b"), ("a ", " b"), ("a ", "b"), ("a", " b"),
        ("a  ", "  b"), ("(", ")"), (" ", " "), (" ", ""), ("", " "),
    )
    for token, name in (("&&", "ampersand_ampersand"), ("&&=", "ampersand_ampersand_equal")):
        for left, right in contexts:
            sample = left + token + right
            rows = shape(font, sample, flags)
            assert sum(row[0].startswith(name + ".liga") for row in rows) == 1, (sample, flags, rows)
            spaced = (left.endswith(" ") and not left.endswith("  ")
                      and right.startswith(" ") and not right.startswith("  "))
            compact = spaced and flags["calt"] != flags["ss09"]
            assert advance(rows) == (len(sample) - compact) * cell, (sample, flags, rows)

    star_runs = {
        "***": (0,), "a***b": (1,), "a *** b": (2,), "***bold***": (0, 7),
        "(***)": (1,), "(***x": (1,), "x***)": (1,),
        "/*** note */": (1,), "/***doc***/": (1, 7),
    }
    for sample, starts in star_runs.items():
        rows = shape(font, sample, flags)
        for start in starts:
            run = [row for row in rows if start <= row[1] < start + 3]
            assert [(row[0], row[2]) for row in run] == [("asterisk", cell)] * 3, (sample, flags, run)
            a, b, c = (row[4] for row in run)
            assert a > b > c and abs((a - b) - (b - c)) <= 1, (sample, flags, run)
            low, high, other = (row[5] for row in run)
            assert low == other and high - low == rise, (sample, flags, run)

    for sample in ("* * *", "(****)", "/****/", "a &&&& b"):
        rows = shape(font, sample, flags)
        names = {"*": "asterisk", "&": "ampersand"}
        expected = [names[char] for char in sample if char in names]
        actual = [row[0] for row in rows if sample[row[1]] in names]
        assert actual == expected, (sample, flags, rows)
        assert all(row[4] == 0 for row in rows if row[0] == "asterisk"), (sample, flags, rows)


def verify(reference, candidate):
    before, after = engine(reference), engine(candidate)
    with TTFont(candidate) as font:
        assert font["cvar"].variations and font["glyf"]["H"].program.getBytecode()
        rise = otRound(STAR_RISE_EM * font["head"].unitsPerEm)
        limits = [(axis.minValue, axis.maxValue) for axis in font["fvar"].axes]
        tags = [axis.axisTag for axis in font["fvar"].axes]
        locations = [{}, {"wght": 350}, {"wght": 400, "wdth": 100, "XHGT": 540}]
        locations.extend(dict(zip(tags, values)) for values in product(*limits))
        axes = font["fvar"].axes
        defaults = {axis.axisTag: axis.defaultValue for axis in axes}
        carets = font["GDEF"].table.LigCaretList
        counts = dict(zip(carets.Coverage.glyphs, (g.CaretCount for g in carets.LigGlyph), strict=True))
        drawn = {token: shape(after, token, {"liga": True, "kern": False})[0][0]
                 for token in (*ARROWS, *WRAPPED, LOGIC_BOTTOM)}
        assert all(counts[name] == len(token) - 1 for token, name in drawn.items()), drawn

    virtual = (*COMMENT_TOKENS, *STAR_CONTEXTS, *READER_TOKENS, *DELIMITER_TOKENS, *OPERATOR_TOKENS)
    compounds = tuple(dict.fromkeys(token for token, _ in COMPOUND_INPUTS))
    base_flags = {"liga": True, "kern": False}
    for location in locations:
        for font in (before, after):
            font.set_variations(defaults | location)
        cell = advance(shape(after, " ", base_flags))
        for token in dict.fromkeys((*virtual, *compounds)):
            old = shape(before, token, base_flags)
            new = shape(after, token, base_flags)
            assert [row[:4] for row in new] == [row[:4] for row in old], (location, token, old, new)
            rises = star_rises(tuple(row[0] for row in old), rise)
            assert [row[5] for row in new] == [row[5] + y for row, y in zip(old, rises, strict=True)], (location, token, old, new)
            if token in virtual:
                assert advance(new) == len(token) * cell, (location, token, new)
            if not location:
                assert old != new, (token, new)
        for token, glyph in drawn.items():
            for calt, flip in product((False, True), repeat=2):
                rows = shape(after, token, base_flags | {"calt": calt, "ss09": flip})
                aligned = arrow_cells(token) if token in ARROWS else len(token)
                compact = calt != flip and aligned < len(token)
                full = glyph.removesuffix(".compact")
                expected = full + ".compact" if compact else full
                assert len(rows) == 1 and rows[0][0] == expected, (location, token, rows)
                assert advance(rows) == (aligned if compact else len(token)) * cell, (location, token, rows)
        for calt, flip, kern in product((False, True), repeat=3):
            flags = {"calt": calt, "ss09": flip, "kern": kern}
            verify_repeated_operators(after, cell, flags, rise)
            for text in CONTROLS:
                assert shape(after, text, flags) == shape(before, text, flags), (location, text, flags)
            samples = (*[text for _, text in SAMPLES], *virtual, *compounds, *drawn)
            for sample in samples:
                disabled = flags | {"liga": False}
                assert shape(after, sample, disabled) == shape(before, sample, disabled), (location, sample, disabled)
            for sample in ("/* note */", "/*  align  */", "/** docs */", "x // note", "https://example.com"):
                assert advance(shape(after, sample, flags)) == advance(shape(before, sample, flags)), (location, sample, flags)


def proof(path, source, style, *, samples=SAMPLES, size=21):
    width, height = 1240, 168 + 56 * len(samples)
    panel = Panel(style, {"font": str(source.resolve())})
    rows = [
        f'<rect width="{width}" height="{height}" fill="#eff3f2"/>',
        '<text x="32" y="45" font-size="31" font-weight="700">Daikonic Transit Code</text>',
        f'<text x="33" y="74" font-size="16">Programming ligatures · {style} Book · {size} px</text>',
        '<text x="32" y="113" font-size="15" font-weight="700">Ligatures off</text>',
        '<text x="632" y="113" font-size="15" font-weight="700">Ligatures on</text>',
    ]
    for index, (label, text) in enumerate(samples):
        y = 145 + 56 * index
        rows.append(f'<text x="33" y="{y}" font-size="13" fill="#42585b">{label}</text>')
        for j, enabled in enumerate((False, True)):
            x = 32 + j * 600
            rows.append(f'<rect x="{x}" y="{y+7}" width="574" height="34" rx="3" fill="#172629"/>')
            panel.text(text, x + 12, y + 31, size, 350, "#f5f4ed", max_width=550,
                       features={"liga": enabled})
    write_comparison(path, width, height, rows, [panel])


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path, help="Code face directory from the full source build")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    pages = []
    details = []
    for style, suffix in (("Upright", ""), ("Italic", "-Italic")):
        filename = f"DaikonicTransitCode{suffix}-VF.ttf"
        source = args.candidate / filename
        verify(REFERENCE / filename, source)
        with TTFont(source, recalcTimestamp=False) as font:
            name_review_face(font, FAMILY)
            font.save(args.output / f"DaikonicTransitCodeLigatureReview{suffix}-VF.ttf")
        page = args.output / f"Transit-Code-Ligatures-{style}.svg"
        proof(page, source, style)
        render(page, scale=2, pdf=False)
        pages.append(page)
        detail = args.output / f"Transit-Code-Ligature-Contexts-{style}.svg"
        proof(detail, source, style, samples=EDGE_SAMPLES, size=14)
        render(detail, scale=2, pdf=False)
        details.append(detail)
        print(f"{style} coverage, feature toggles, advances, carets and hinting verified", flush=True)
    render_pdf(pages, args.output / "Transit-Code-Ligatures.pdf")
    render_pdf(details, args.output / "Transit-Code-Ligature-Contexts.pdf")


if __name__ == "__main__":
    main()
