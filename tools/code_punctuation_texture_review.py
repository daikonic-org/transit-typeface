"""Fit wide m/w between an ordinary letter and a punctuation donor."""

from argparse import ArgumentParser
from collections import defaultdict
from itertools import pairwise, product
from pathlib import Path
from string import ascii_letters, digits

from code_outward_review import (
    STEMS,
    Canvas,
    TTFont,
    add_features,
    compare,
    designspace,
    engine,
    insert_texture_lookups,
    shape,
    texture_slot,
)
from code_trim_spacing import gap_function

MARKS = "‘’“”;:,.|()[]{}!\"'`"
LINES = [
    ("maximum;", 86, 622),
    ("maximum:  window;", 44, 527),
    ("(maximum)  [window]", 38, 441),
    ("{maximum}  |maximum|", 36, 360),
    ("maximum|  window:  wow!", 32, 283),
    ('“maximum”  "window"  max.', 29, 218),
    ("let maximum: number = window;", 24, 146),
    ("maximum::get()  maximum || window", 22, 84),
]


def fit(f, mixed=False):
    table, start, restore = texture_slot(f)
    cmap = f.getBestCmap()
    bodies = [cmap[ord(c)] for c in ascii_letters + digits if c not in STEMS + "MWmw"]
    marks = [cmap[ord(c)] for c in MARKS]

    forms = {
        mark: [n for n in (mark, mark + ".hairline") if n in f["glyf"]]
        for mark in bodies + marks
    }
    forms["bar"].extend(
        n
        for n in f.getGlyphOrder()
        if n.startswith("bar.delimiter") and not n.endswith("rail")
    )

    # Measure both side bearings at every master, retaining the least
    # available space on each side. Context shifts are in fixed font units.
    full = {cmap[ord(c)] for c in ",."} if mixed else set(marks)

    def variant(n, mark):
        return n + (".texture.wide" if mark in full else ".texture.middle")

    rooms = {}
    for loc in designspace(f)[0]:
        gap = gap_function(f.getGlyphSet(location=loc))
        for n, other, lead, width in product(
            "mw",
            bodies + marks,
            [False, True],
            ("wide", "middle") if mixed else ("wide",),
        ):
            drawing = n + ".texture." + width
            key = drawing, other, lead
            rooms[key] = min(
                rooms.get(key, 1000),
                *(gap(o, drawing) if lead else gap(drawing, o) for o in forms[other]),
            )
    # Keep operator strings under their own existing substitutions.
    operators = " ".join(cmap[ord(c)] for c in ":.|=><!?+-&/*'\"`")
    rules = [f"@OpMarks=[{operators}];"]
    calls = []
    for lead, n in product((False, True), "mw"):
        subs = []
        positions = []
        label = f"Punct{n}{int(lead)}"
        for mark in marks:
            drawing = variant(n, mark)
            groups = defaultdict(list)
            for body in bodies:
                inner = rooms[drawing, body, not lead]
                outer = rooms[drawing, mark, lead]
                shift = round((outer - inner) / 8) * 4
                if shift <= 0 or min(inner + shift, outer - shift) < 32:
                    continue
                groups[shift].append(body)
            for shift, letters in groups.items():
                body = "[" + " ".join(letters) + "]"
                names = forms[mark]
                outer = "[" + " ".join(names) + "]"
                group = f"[{n} {n}.texture.middle]'"
                ctx = f"{outer} {group} {body}" if lead else f"{body} {group} {outer}"
                if mark in operators.split():
                    guard = "@OpMarks " + ctx if lead else ctx + " @OpMarks"
                    subs.append("ignore sub " + guard + ";")
                    positions.append(
                        "ignore pos " + guard.replace(group, drawing + "'") + ";"
                    )
                subs.append(f"sub {ctx} by {drawing};")
                value = -shift if lead else shift
                positions.append(
                    "pos " + ctx.replace(group, f"{drawing}' <{value} 0 0 0>") + ";"
                )
        for suffix, rows in [("", subs), ("Place", positions)]:
            name = label + suffix
            rules.append(f"lookup {name} {{ " + " ".join(rows) + f" }} {name};")
            calls.append(f"lookup {name};")
    for tag in ("calt", "ss04"):
        rules.append(f"feature {tag} {{ {' '.join(calls)} }} {tag};")
    add_features(f, "\n".join(rules))
    insert_texture_lookups(table, start, restore)


def verify(before, f):
    h, old = engine(f), engine(before)
    cases = [
        a + n + c if not lead else c + n + a
        for c, n, a, lead in product(MARKS, "mw", ascii_letters + digits, (False, True))
    ]
    cases += [
        p + t + q
        for t in ["maximum", "window", "wow", "mum"]
        for p, q in [
            ("(", ")"),
            ("{", "}"),
            ("[", "]"),
            ("|", "|"),
            ("", ";"),
            ("", "!"),
            ("", ":"),
            ("", "|"),
            ("", "."),
            ("((", "))"),
            ("", "()"),
        ]
    ]
    for op in ("::", "||", "|>", "||=", ":=", "!=", "..", "...", "!!"):
        for text in ("maximum" + op, op + "maximum"):
            assert shape(h, text, {}) == shape(old, text, {}), text
    depths = {}
    for t in cases:
        a, b = shape(old, t, {}), shape(h, t, {})
        assert [r[1:4] for r in a] == [r[1:4] for r in b], t
        if a == b:
            continue
        for flags in ({"ss04": True}, {"calt": False}):
            assert shape(old, t, flags) == shape(h, t, flags), t
        for i, (x, y) in enumerate(pairwise(b)):
            if [x, y] == a[i : i + 2]:
                continue
            k = (x[0], y[0])
            d = y[4] - x[4]
            if k not in depths or d < depths[k][0]:
                depths[k] = d, t
    worst = {}
    for loc in designspace(f)[0]:
        gap = gap_function(f.getGlyphSet(location=loc))
        for k, (d, t) in depths.items():
            val = gap(*k) + d
            if val < 12:
                worst[t] = min(val, worst.get(t, 999))
    assert not worst, worst
    print(len(cases), "punctuation cases passed")


def main(source, out, reference=None):
    out.mkdir(parents=True, exist_ok=True)
    pdf = Canvas(str(out / "Punctuation.pdf"), pagesize=(1220, 830))
    for file in sorted(source.glob("*.ttf"), reverse=True):
        with TTFont(file) as f:
            fit(f, mixed=bool(reference))
            f.save(out / file.name)
        with TTFont(file) as old, TTFont(out / file.name) as new:
            verify(old, new)
            if reference:
                with TTFont(reference / file.name) as wide:
                    a, b = engine(wide), engine(new)
                    for word in [
                        "maximum,",
                        "maximum.",
                        "window,",
                        "window.",
                        "maximum",
                        "window",
                        "maximum window",
                    ]:
                        assert shape(a, word, {}) == shape(b, word, {}), word
                    for mark in ";:|":
                        assert (
                            shape(b, "maximum" + mark, {})[-2][0] == "m.texture.middle"
                        )
                    samples = [*LINES[:5], ("maximum,  window.", 40, 213), *LINES[6:]]
                    compare(
                        wide,
                        new,
                        pdf,
                        samples,
                        ("Full width", "Intermediate except comma and period"),
                    )
            else:
                compare(old, new, pdf, LINES)
    pdf.save()


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--compare-wide", type=Path)
    args = p.parse_args()
    main(args.source, args.out, args.compare_wide)
