"""Apply and verify the approved Code punctuation and comment refinements."""

from pathlib import Path
from tempfile import TemporaryDirectory

from fontTools.ttLib import TTFont

from code_backtick import add_backtick_ink, position_backticks, verify as verify_backticks
from code_comma import adopt_comma
from code_comma_review import verify as verify_comma
from code_comment_spacing import position_comment_spaces, verify as verify_comments
from code_hash_review import verify as verify_hashes
from code_syntax_build import align_hash_bridge


def update_drawings(font):
    adopt_comma(font)
    align_hash_bridge(font)


def update_backticks(font):
    tick = add_backtick_ink(font)
    position_backticks(font, tick)
    return tick


def apply_punctuation_release(font):
    update_drawings(font)
    update_backticks(font)
    position_comment_spaces(font)


def verify_punctuation_release(source, released):
    with TemporaryDirectory(prefix="transit-code-punctuation-") as temporary:
        root = Path(temporary)
        drawings = root / "drawings.ttf"
        backticks = root / "backticks.ttf"
        with TTFont(source, recalcTimestamp=False) as expected:
            update_drawings(expected)
            expected.save(drawings)
            tick = update_backticks(expected)
            expected.save(backticks)
            position_comment_spaces(expected)
            with TTFont(released) as font:
                assert expected.getGlyphOrder() == font.getGlyphOrder()
                for tag in ("cmap", "glyf", "gvar", "hmtx", "GSUB", "GPOS", "GDEF", "fvar", "STAT", "HVAR", "MVAR"):
                    assert expected.getTableData(tag) == font.getTableData(tag), (released, tag)
        verify_comma(source, drawings)
        verify_hashes(source, drawings)
        verify_backticks(drawings, backticks, tick)
        verify_comments(backticks, released)
