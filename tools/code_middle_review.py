"""Compare Code spacing trials for exposed edges and interior pairs."""

from argparse import ArgumentParser
from collections import defaultdict
from pathlib import Path
from statistics import median

from code_boundary_spacing import add_inward_boundary_spacing
from code_optical_edges import edge_gaps, engine, shape
from rmx_height_trial import INK, Canvas, HexColor, Pen, TTFont, product


def apply_trial(font):
    gaps, _, _ = edge_gaps(font)
    typical = median(min(row) for row in gaps.values())
    groups = defaultdict(list)
    for pair, (low, mid, high) in gaps.items():
        # Test t as the receiver on either side, independently of the neighbor class.
        if "t" not in pair or pair == "tt":
            continue
        nearest = min(low, mid, high)
        credit = min(40, (mid - nearest) / 6, nearest - typical / 1.5)
        amount = round(credit / 4) * 4
        if amount > 0:
            groups[amount].append(([pair[0]], [pair[1]]))
    for amount, pairs in groups.items():
        add_inward_boundary_spacing(
            font, f"Middle{amount}", pairs, amount, contextual=True, feature="kern"
        )


def boundary_only(font):
    """Retain the optical lookups as guards, suppressing only interior moves."""
    from feature_routing import features

    # OpticalLeft and OpticalRight are the final two kern lookups in this
    # build. Interior pairs have a continuation on both sides. The lifetime
    # copy moves the target to the mark, keeping the same context length.
    indices = features(font, "GPOS")["kern"].LookupListIndex[-2:]
    for index, context in zip(indices, ({(1, 2), (0, 3)}, {(2, 1)}), strict=True):
        count = 0
        for wrapper in font["GPOS"].table.LookupList.Lookup[index].SubTable:
            sub = getattr(wrapper, "ExtSubTable", wrapper)
            if sub.BacktrackGlyphCount + sub.LookAheadGlyphCount == 3:
                assert (sub.BacktrackGlyphCount, sub.LookAheadGlyphCount) in context
                assert sub.InputGlyphCount == 1
                count += sub.PosCount
                sub.PosLookupRecord = []
                sub.PosCount = 0
        assert count


def proof(folder, target, *, edges=False, refit=None):
    edges = edges or bool(refit)
    pdf = Canvas(str(target), pagesize=(1000, 680))
    pdf.setTitle(
        "Transit Code / Boundary optics" if edges else "Transit Code / Middle clearance"
    )
    for suffix in ("", "-Italic"):
        f = TTFont(folder / f"DaikonicTransitCode{suffix}-VF.ttf")
        base = engine(f)
        if edges:
            boundary_only(f)
        else:
            apply_trial(f)
        trial = engine(f)
        if refit:
            base = trial
            trial = engine(TTFont(refit / Path(f.reader.file.name).name))
        elif edges:
            from string import ascii_lowercase

            for a, b in product(ascii_lowercase, repeat=2):
                for sample in (a + b, a + b + "_", "_" + a + b):
                    assert shape(base, sample, {}) == shape(trial, sample, {}), sample
            if not suffix:
                trial.set_variations({"wght": 400})
                assert [r[4] for r in shape(trial, "text", {})] == [16, 8, -4, 0]
        for weight, width, height in product(
            (400, 250, 300, 350, 500), (100, 94, 108), (506, 480, 540, 570)
        ):
            loc = {"wght": weight, "wdth": width, "XHGT": height}
            gs = f.getGlyphSet(location=loc)
            pdf.setFillColor(HexColor(INK))
            pdf.setFont("Helvetica", 16)
            pdf.drawString(
                35,
                643,
                f"Transit Code   /   {suffix[1:] or 'Upright'}    {weight}     ·     Width {width}%     ·     X-height {height}",
            )
            for col, face in enumerate((base, trial)):
                face.set_variations(loc)
                x = 35 + 480 * col
                pdf.setFont("Helvetica-Bold", 15)
                pdf.drawString(
                    x,
                    596,
                    (
                        "Previous boundary trial" if refit else "Current",
                        "Measured triplets and edges"
                        if refit
                        else "Boundary optics + width triplets"
                        if edges
                        else "Both sides of t  /  middle clearance",
                    )[col],
                )
                for y, size, s in [
                    (455, 124, "snake") if refit else (455, 142, "text"),
                    (339, 45, "text  exit  next" if refit else "test  exit  next"),
                    (
                        270,
                        36 if edges else 42,
                        "string  const  test"
                        if refit
                        else "string  const  snake"
                        if edges
                        else "type  toast  get",
                    ),
                    (
                        207,
                        34,
                        "snake_case  context" if refit else "texture  context  it",
                    ),
                    (143, 21, "const text = getText(input);"),
                    (103, 21, 'return text.trim().split(" ");'),
                    (54, 16, 'let text = format!("{}", context);'),
                ]:
                    run = shape(face, s, {})
                    factor = size / f["head"].unitsPerEm
                    origin = x
                    for name, _, advance, _, dx, dy in run:
                        pdf.saveState()
                        pdf.translate(origin + dx * factor, y + dy * factor)
                        pdf.scale(factor, factor)
                        path = pdf.beginPath()
                        gs[name].draw(Pen(path, gs))
                        pdf.drawPath(path, stroke=0, fill=1, fillMode=1)
                        pdf.restoreState()
                        origin += advance * factor
                    if y == 455:
                        offsets = [r[4] for r in run]
                        pdf.setFont("Helvetica", 13)
                        pdf.drawString(
                            x,
                            407,
                            "Pair gap changes      "
                            + "        ".join(
                                f"{s[i : i + 2]}  {offsets[i + 1] - offsets[i]:+}"
                                for i in range(len(s) - 1)
                            ),
                        )
                        if (weight, width, height) == (400, 100, 506):
                            print(suffix, col, offsets)
                    if col:
                        assert [r[:4] for r in run] == [
                            r[:4] for r in shape(base, s, {})
                        ]
                        assert shape(face, s, {"kern": False}) == shape(
                            base, s, {"kern": False}
                        )
            pdf.showPage()
    pdf.save()


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("--boundary-only", action="store_true")
    p.add_argument("--refit", type=Path)
    args = p.parse_args()
    proof(args.folder, args.target, edges=args.boundary_only, refit=args.refit)
