"""Compare printable code sequences in Transit and three reference releases."""

from argparse import ArgumentParser
import csv
from pathlib import Path
from string import punctuation

import uharfbuzz as hb
from fontTools.agl import toUnicode
from fontTools.ttLib import TTFont

from check_code_rebuild import shape
from italic_returns import raw_outline
from code_standard_ligatures import (
    ARROWS, COMMENT_TOKENS, DELIMITER_TOKENS, OPERATOR_TOKENS, READER_TOKENS, STAR_CONTEXTS, WRAPPED,
)


def named_sequences(path):
    with TTFont(path) as font:
        cmap = {name: chr(cp) for cp, name in font.getBestCmap().items() if 32 < cp < 127}
        for name in font.getGlyphOrder():
            base, _, _ = name.partition(".")
            parts = base.split("_")
            if len(parts) < 2 or ".liga" not in name:
                continue
            chars = [cmap.get(part, toUnicode(part)) for part in parts]
            if all(len(char) == 1 and char in punctuation for char in chars):
                yield "".join(chars)


def translated(rows, offset):
    return [[name, cluster + offset, *position] for name, cluster, *position in rows]


def coverage(engine, token, flags, disabled):
    rows = shape(engine, token, flags)
    if rows != shape(engine, token, disabled):
        for i in range(1, len(token)):
            left = shape(engine, token[:i], flags)
            right = translated(shape(engine, token[i:], flags), i)
            if rows == left + right:
                return "Partial"
        return "Full"

    for before, after in (("x ", " y"), ("x", "y"), ("Vec", "<T>")):
        text = before + token + after
        start, end = len(before), len(before) + len(token)

        def observed(features):
            return [row for row in shape(engine, text, features) if start <= row[1] < end]

        if observed(flags) != observed(disabled):
            return "Contextual"
    return "—"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    parser.add_argument("output", type=Path)
    for peer in ("jetbrains", "fira", "cascadia"):
        parser.add_argument(f"--{peer}", type=Path, required=True)
    args = parser.parse_args()
    peers = {key: getattr(args, key) for key in ("jetbrains", "fira", "cascadia")}
    tokens = set().union(*(set(named_sequences(path)) for path in peers.values()))
    tokens.update((*COMMENT_TOKENS, *STAR_CONTEXTS, *READER_TOKENS, *DELIMITER_TOKENS, *OPERATOR_TOKENS, *ARROWS, *WRAPPED))
    tokens.update(("**", "&&", "||", "//", "__", "::", "::=", "==", "===", "!=", "!==", "->", "->>", "=>", "<-", "<<-",
                   "/==", "//=", ">>>=", "<<=", ">>=", "||=", "&&=", "<&>", "[<>]", "<[]>", "::<", "<[_]>"))
    engines = {key: hb.Font(hb.Face(path.read_bytes())) for key, path in peers.items()}
    transit = hb.Font(hb.Face(args.font.read_bytes()))
    with TTFont(args.font) as binary:
        glyphs = binary.getGlyphSet()
        gapless = raw_outline(glyphs, "underscore").bounds[::2] == (0, glyphs["space"].width)
    with args.output.open("w", newline="") as stream:
        output = csv.writer(stream, delimiter="\t")
        output.writerow(("Sequence", "JetBrains Mono", "Fira Code", "Cascadia Code", "Transit Code"))
        for token in sorted(tokens):
            entries = [coverage(engine, token, {"kern": False}, {"kern": False, "calt": False, "liga": False})
                       for engine in engines.values()]
            current = "Gapless drawing" if token == "__" and gapless else coverage(
                transit, token, {}, {"liga": False, "kern": False},
            )
            output.writerow((token, *entries, current))


if __name__ == "__main__":
    main()
