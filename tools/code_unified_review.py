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

SAMPLES = WORDS + [
    "wi",
    "win",
    "get_text",
    "snake.case",
    "snake__case",
    "snake_",
    "_snake",
]
from code_trim_spacing import gap_function
from feature_routing import features, set_lookups
from font_feature_tools import add_features
from rmx_height_trial import INK, Canvas, HexColor, Pen, TTFont, designspace

LABELS = ("Current", "Unified", "Unified +4 / texture recovery")
LINES = [
    (94, "snake"),
    (43, "text  exit  next"),
    (35, "string  const  test"),
    (30, "snake_case  get_text"),
    (37, "it  slim  window"),
    (30, "wi  win  trim  split"),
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


def recover_texture(f, ids):
    """Reclaim only the room a trimmed stem frees in this exact context."""
    lookups = f["GPOS"].table.LookupList.Lookup
    edge, balance = [lookups[i] for i, label in ids.items() if label == "Texture"]

    def placements(lookup):
        for wrapper in lookup.SubTable:
            sub = wrapper.ExtSubTable
            if not sub.PosCount:
                continue
            selector = (
                lookups[sub.PosLookupRecord[0].LookupListIndex].SubTable[0].ExtSubTable
            )
            for target in sub.InputCoverage[0].glyphs:
                value = (
                    selector.Value
                    if selector.Format == 1
                    else selector.Value[selector.Coverage.glyphs.index(target)]
                )
                yield sub, target, value.XPlacement

    outward = {}
    for sub, receiver, dx in placements(edge):
        right = bool(sub.BacktrackGlyphCount)
        for stem in (sub.BacktrackCoverage if right else sub.LookAheadCoverage)[
            0
        ].glyphs:
            outward[right, receiver, stem] = dx
    closed = " ".join(n for n in f.getGlyphOrder() if n not in ("space", "period"))
    rules = []
    for sub, stem, dx in placements(balance):
        right = dx < 0
        left, ahead = sub.BacktrackCoverage[0].glyphs, sub.LookAheadCoverage[0].glyphs
        for receiver in ahead if right else left:
            previous = outward.get((right, receiver, stem), 0)
            if previous * dx >= 0:
                continue
            amount = min(abs(previous), abs(dx)) * (-1 if right else 1)
            third = "[" + " ".join(left if right else ahead) + "]"
            target = receiver + "'"
            triple = f"{third} {stem} {target}" if right else f"{target} {stem} {third}"
            guard = triple + " @ClosedTexture" if right else "@ClosedTexture " + triple
            rules.append(f"ignore pos {guard};")
            rules.append(
                "pos " + triple.replace(target, f"{target} <{amount} 0 0 0>") + ";"
            )
    assert rules
    add_features(
        f,
        f"@ClosedTexture=[{closed}]; feature kern {{ lookup RecoverTexture {{ "
        + " ".join(rules)
        + " } RecoverTexture; } kern;",
    )


def apply_measured_edges(f, ids, moves, *, enhanced=True, recovery=False, respect_interior=False):
    kern = features(f, "GPOS")["kern"]
    drop = {"Base", "Optical", "Directional", "Stem"}
    remove = {i for i, label in ids.items() if label in drop}
    assert remove <= set(kern.LookupListIndex)
    set_lookups(kern, set(kern.LookupListIndex) - remove)
    rules = {
        (pair, before, after): shift + (4 if enhanced else 0)
        for pair, (_, shift) in moves.items()
        for before, after in ((True, False), (False, True), (False, False))
    }
    if recovery:
        recover_texture(f, ids)
    guards = None
    if respect_interior:
        from code_context_balance import boundary_guards

        guards = boundary_guards(f, moves)
    install_optical_moves(
        f, rules, visual_boundaries=("underscore",) if enhanced else (), guards=guards
    )
    assert not remove.intersection(kern.LookupListIndex)


def candidate(path, ids, moves, target=None):
    with TTFont(path) as f:
        apply_measured_edges(f, ids, moves, enhanced=bool(target), recovery=bool(target))
        if target:
            f.save(target)
        return engine(f)


def verify(f, faces):
    samples = SAMPLES + [
        "".join(chars) for n in (2, 3) for chars in product(ascii_lowercase, repeat=n)
    ]
    samples += ["_" + a + b + "_" for a, b in product(ascii_lowercase, repeat=2)]
    shifts = {}
    for word in samples:
        old = shape(faces[0], word, {})
        for h in faces[1:]:
            run = shape(h, word, {})
            assert [r[:4] for r in old] == [r[:4] for r in run]
            for i in range(1, len(old) - 1):
                if not {"underscore", "period"}.intersection(
                    (old[i - 1][0], old[i + 1][0])
                ):
                    assert old[i][4:] == run[i][4:], word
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
                candidate(path, ids, moves),
                candidate(path, ids, moves, out / path.name),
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
                for word in SAMPLES:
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
