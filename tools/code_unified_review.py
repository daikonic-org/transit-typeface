"""Compare single-pass boundary positioning on the verified 88139d2f review."""

import csv
import json
from argparse import ArgumentParser
from itertools import pairwise, product
from pathlib import Path
from string import ascii_lowercase

from code_optical_edges import (
    RECIPE_PATH,
    SPACING_PATH,
    edge_gaps,
    engine,
    gap_stats,
    install_optical_moves,
    measured_classes,
    shape,
)
from code_spacing_trace import WORDS, review_ids
from code_trim_spacing import gap_function
from feature_routing import features, set_lookups
from rmx_height_trial import INK, Canvas, HexColor, Pen, TTFont, designspace

LABELS = ("Current", "One measured pass", "Separate stem rule")
LINES = [
    (94, "snake"),
    (43, "text  exit  next"),
    (35, "string  const  test"),
    (32, "snake_case  context"),
    (37, "it  slim  window"),
    (31, "trim  split  input"),
    (19, "const text = getText(input);"),
    (19, 'return text.trim().split(" ");'),
    (17, 'let text = format!("{}", context);'),
]


def measure(font):
    variants = [
        name
        for name in font.getGlyphOrder()
        if name[0] in ascii_lowercase
        and name[1:] in (".trim", ".texture.middle", ".texture.wide")
    ]
    gaps, bodies, optical = edge_gaps(font, variants)
    typical, spread = gap_stats(
        {k: v for k, v in gaps.items() if all(len(c) == 1 for c in k)}
    )
    groups = measured_classes(
        font, json.loads(RECIPE_PATH.read_text())["alphabet_review"]
    )
    dirs = json.loads(SPACING_PATH.read_text())["directional_boundaries"]
    moves = {}
    for pair, widths in gaps.items():
        a, b = (name.split(".")[0] for name in pair)
        nearest = min(widths)
        recessed = max(widths) - nearest > typical / 2
        stem = any(c in groups["WidthStem"] for c in (a, b))
        facing = any(
            a in dirs[first + "_right"] and b in dirs[second + "_left"]
            for first, second in (("convex", "concave"), ("concave", "convex"))
        )
        if not recessed and abs(nearest - typical) <= spread:
            continue
        gap = (
            nearest
            if recessed or min(bodies[a], bodies[b]) < typical
            else min(optical[pair], nearest + typical / 4)
        )
        # One target. Stems with recessed bodies and complementary shapes
        # can use the stronger fraction, without adding a second adjustment.
        strength = 0.8 if recessed and (stem or facing) else 0.5
        shift = min(52, 4 * round((gap - typical) * strength / 4))
        if shift > 0:
            moves[pair] = (stem, shift)
    return moves


def candidate(path, ids, moves, separate):
    with TTFont(path) as f:
        kern = features(f, "GPOS")["kern"]
        drop = {"Base", "Optical", "Directional"}
        if not separate:
            drop.add("Stem")
        remove = {i for i, label in ids.items() if label in drop}
        assert remove <= set(kern.LookupListIndex)
        set_lookups(kern, set(kern.LookupListIndex) - remove)
        rules = {
            (pair, before, after): shift
            for pair, (stem, shift) in moves.items()
            if not (separate and stem)
            for before, after in ((True, False), (False, True), (False, False))
        }
        install_optical_moves(f, rules)
        assert not remove.intersection(kern.LookupListIndex)
        return engine(f)


def verify(f, faces):
    samples = WORDS + [
        "".join(chars) for n in (2, 3) for chars in product(ascii_lowercase, repeat=n)
    ]
    samples += ["_" + a + b + "_" for a, b in product(ascii_lowercase, repeat=2)]
    shifts = {}
    for word in samples:
        old = shape(faces[0], word, {})
        for h in faces[1:]:
            run = shape(h, word, {})
            assert [r[:4] for r in old] == [r[:4] for r in run]
            assert [r[4:] for r in old[1:-1]] == [r[4:] for r in run[1:-1]], word
            if old != run:
                assert shape(faces[0], word, {"kern": False}) == shape(
                    h, word, {"kern": False}
                )
                for i, (a, b) in enumerate(pairwise(run)):
                    dx = b[4] - a[4]
                    if dx < old[i + 1][4] - old[i][4]:
                        pair = a[0], b[0]
                        shifts[pair] = min(dx, shifts.get(pair, dx))
    worst = (float("inf"),)
    for loc in designspace(f)[0]:
        gap = gap_function(f.getGlyphSet(location=loc))
        for pair, dx in shifts.items():
            v = gap(*pair) + dx
            if v < worst[0]:
                worst = v, pair, loc
    print(len(samples), worst, flush=True)
    assert worst[0] >= 12, worst


def review(folder, out):
    out.mkdir(exist_ok=True, parents=True)
    pdf = Canvas(str(out / "Edges.pdf"), pagesize=(1410, 840))
    pdf.setTitle("Transit Code / Boundary spacing")
    with (out / "Offsets.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            [
                "Style",
                "Weight",
                "Width",
                "X-height",
                "Word",
                "Position",
                "Letter",
                *LABELS,
            ]
        )
        for italic, style in enumerate(("Upright", "Italic")):
            path = folder / (
                "DaikonicTransitCode" + ("-Italic" if italic else "") + "-VF.ttf"
            )
            f = TTFont(path)
            ids = review_ids(f, italic)
            moves = measure(f)
            faces = [
                engine(f),
                *[candidate(path, ids, moves, s) for s in (False, True)],
            ]
            verify(f, faces)
            for w, d, h in product(
                (400, 250, 300, 350, 500), (100, 94, 108), (506, 480, 540, 570)
            ):
                loc = {"wght": w, "wdth": d, "XHGT": h}
                gs = f.getGlyphSet(location=loc)
                pdf.setFillColor(HexColor(INK))
                pdf.setFont("Helvetica", 16)
                pdf.drawString(
                    36,
                    797,
                    f"Transit Code    /    {style} {w}    /    Width {d}%    /    X-height {h}",
                )
                for col, face in enumerate(faces):
                    face.set_variations(loc)
                    origin = 36 + col * 460
                    pdf.setFont("Helvetica-Bold", 21)
                    pdf.drawString(origin, 740, LABELS[col])
                    for (size, text), y in zip(
                        LINES, (622, 525, 448, 378, 294, 232, 152, 102, 52), strict=True
                    ):
                        x = origin
                        factor = size / f["head"].unitsPerEm
                        for name, _, advance, _, dx, dy in shape(face, text, {}):
                            pdf.saveState()
                            pdf.translate(x + factor * dx, y + factor * dy)
                            pdf.scale(factor, factor)
                            p = pdf.beginPath()
                            gs[name].draw(Pen(p, gs))
                            pdf.drawPath(p, fill=1, stroke=0, fillMode=1)
                            pdf.restoreState()
                            x += factor * advance
                        assert x - origin < 449, (text, x - origin)
                for word in WORDS:
                    runs = [shape(face, word, {}) for face in faces]
                    for i, rows in enumerate(zip(*runs, strict=True)):
                        assert all(r[:4] == rows[0][:4] for r in rows)
                        writer.writerow(
                            [
                                style,
                                w,
                                d,
                                h,
                                word,
                                i + 1,
                                word[i],
                                *(r[4] for r in rows),
                            ]
                        )
                pdf.showPage()
            f.close()
    pdf.save()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    review(args.folder, args.out)
