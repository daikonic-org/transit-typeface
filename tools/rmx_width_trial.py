"""Trial Ahrens-style horizontal master interpolation before component assembly."""

import shutil
from argparse import ArgumentParser
from bisect import bisect_left
from itertools import pairwise, product
from math import radians, tan
from pathlib import Path
from string import ascii_letters

from audit import shape_from_glyphs
from code_weight_width_trial import name_trial
from component_trial import LETTERS, assemble, verify
from component_trial_proof import proof
from font_feature_tools import expanded_variations
from fontTools.misc.roundTools import otRound
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from render_svg import render
from sans_baseline_trial import build_variations
from scaling_study import vertical_stem
from system_italic import designspace
from transit_hinting import clear_hinting
from weight_junction_proof import face


def bracket(stems, target):
    """Extrapolate on the nearest segment when an endpoint needs compensation."""
    if any(b <= a for a, b in pairwise(stems)):
        raise ValueError(f"Stem widths must increase: {stems}")
    hi = min(len(stems) - 1, max(1, bisect_left(stems, target)))
    return hi - 1, hi, (target - stems[hi - 1]) / (stems[hi] - stems[hi - 1])


def donors(font, letters):
    """Follow the default alphabet to its full-cell drawings, once per part."""
    cmap, glyf = font.getBestCmap(), font["glyf"]
    parts = {}
    for char in letters:
        name = cmap[ord(char)]
        glyph = glyf[name]
        if glyph.isComposite():
            for component in glyph.components:
                part = component.glyphName
                # Dots retain their own width behavior and placement.
                if part.startswith(("diamond.dot", "uni0307")):
                    continue
                assert not glyf[part].isComposite(), part
                parts.setdefault(part, char.islower())
        else:
            parts[name] = char.islower()
    return parts


def remix(font, letters):
    locations, model, default = designspace(font)
    assert locations[default]["wdth"] == 100
    weights = sorted({loc["wght"] for loc in locations})
    masters = [font.getGlyphSet(location=loc) for loc in locations]
    normal = [locations.index(loc | {"wdth": 100}) for loc in locations]
    slope = tan(radians(-font["post"].italicAngle))
    parts = donors(font, letters)
    for lower in (False, True):
        stem = "n" if lower else "H"
        thickness = {
            i: vertical_stem(shape_from_glyphs(masters[i], stem)) for i in set(normal)
        }
        plans = {}
        for j, loc in enumerate(locations):
            scale = loc["wdth"] / 100
            if scale == 1:
                continue
            indices = [locations.index(loc | {"wdth": 100, "wght": w}) for w in weights]
            lo, hi, ratio = bracket(
                [thickness[i] for i in indices], thickness[normal[j]] / scale
            )
            plans[j] = (indices[lo], indices[hi], ratio, scale)
        for name, is_lower in parts.items():
            if is_lower != lower:
                continue
            rows = [gs[name]._getGlyphAndOffset()[0].coordinates for gs in masters]
            trial = []
            for j, base in enumerate(rows):
                if j not in plans:
                    trial.append(base)
                    continue
                lo, hi, mix, scale = plans[j]

                # Interpolate about the cell center. Unslant each donor with
                # its own y before putting back the target drawing's lean.
                def centered(i, name=name, rows=rows):
                    half = masters[i][name].width / 2
                    return [x - half - slope * y for x, y in rows[i]]

                center = masters[j][name].width / 2
                trial.append(
                    GlyphCoordinates(
                        (otRound(center + scale * (x + mix * (u - x) + slope * y)), y)
                        for x, u, (_, y) in zip(
                            centered(lo), centered(hi), base, strict=True
                        )
                    )
                )
            # Keep y, metrics and every normal-width delta byte-for-byte.
            old = expanded_variations(font, name)
            rebuilt = {
                tuple(sorted(d.axes.items())): d.coordinates
                for d in build_variations(model, trial)
            }
            for key, deltas in rebuilt.items():
                if "wdth" in dict(key):
                    old.setdefault(key, [(0, 0)] * len(deltas))
            for key, values in old.items():
                if "wdth" not in dict(key):
                    continue
                changed = rebuilt.get(key, [(0, 0)] * len(values))
                old[key] = [
                    (x, y)
                    for (x, _), (_, y) in zip(changed[:-4], values[:-4], strict=True)
                ] + values[-4:]
            font["gvar"].variations[name] = [
                TupleVariation(dict(key), row) for key, row in old.items()
            ]


def build(root, baseline, output, alphabet=False):
    letters = LETTERS + (ascii_letters if alphabet else "Oo")
    if output.resolve() in (root.resolve(), baseline.resolve()):
        raise ValueError("Use a separate trial folder")
    for family, style in product(("Sans", "System", "Code"), ("", "-Italic")):
        file = Path(family.lower()) / f"DaikonicTransit{family}{style}-VF.ttf"
        target = output / file
        target.parent.mkdir(parents=True, exist_ok=True)
        if family == "Sans":
            shutil.copyfile(baseline / file, target)
            continue
        with TTFont(root / file) as font:
            clear_hinting(font)
            remix(font, letters)
            assemble(font, family)
            name_trial(font, f"Transit {family} RMX Trial", variable=True)
            font.save(target)
        verify(
            target,
            baseline / file if alphabet else root / file,
            family,
            compare_letters=ascii_letters if alphabet else "",
        )
        with TTFont(target) as candidate, TTFont(baseline / file) as original:
            for tag in ("GSUB", "GPOS", "HVAR", "fvar"):
                assert candidate.getTableData(tag) == original.getTableData(tag), tag
            for loc in designspace(candidate)[0]:
                if loc["wdth"] != 100:
                    continue
                old, new = [f.getGlyphSet(location=loc) for f in (original, candidate)]
                for char in letters:
                    n = candidate.getBestCmap()[ord(char)]
                    assert list(shape_from_glyphs(old, n)) == list(
                        shape_from_glyphs(new, n)
                    ), (n, loc)
    proof(baseline, output, output / "proof", rmx=True, alphabet=alphabet)
    overview(baseline, output)


def overview(before, after):
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1300" height="845"><rect width="1300" height="845" fill="#fafbf8"/>'
    ]

    def label(x, y, s, size=18, color="#164b50"):
        out.append(
            f'<text x="{x}" y="{y}" font-family="Helvetica" font-size="{size}" fill="{color}">{s}</text>'
        )

    label(36, 48, "Transit    /    Regular    /    Width compensation", 29)
    label(37, 81, "Upright K stem in design units    ·    Same scale across widths", 17)
    for col, (width, title) in enumerate(
        ((94, "Narrow"), (100, "Normal"), (108, "Wide"))
    ):
        x = 210 + col * 365
        label(x, 127, f"{title}   {width}%", 21)
        for row, family in enumerate(("Code", "System")):
            y = 156 + row * 330
            if not col:
                label(36, y + 28, family, 23)
                label(36, y + 111, "Current")
                label(36, y + 250, "RMX")
            out.append(f'<path d="M{x - 19} {y - 10}v305" stroke="#d1dddd"/>')
            for index, root in enumerate((before, after)):
                font = face(root, family, False)
                gs = font.getGlyphSet(location={"wght": 400, "wdth": width})
                stem = vertical_stem(shape_from_glyphs(gs, "K"), 0.2)
                base = y + 118 + index * 143
                for j, n in enumerate(("Q", "K", "x")):
                    p = shape_from_glyphs(gs, n)
                    pen = SVGPathPen(None)
                    p.draw(pen)
                    sc = 0.154 if family == "Code" else 0.131
                    cx = (p.bounds[0] + p.bounds[2]) / 2
                    out.append(
                        f'<path d="{pen.getCommands()}" transform="translate({x + 51 + 108 * j - sc * cx} {base}) scale({sc} {-sc})" fill="#102c33"/>'
                    )
                label(
                    x + 144,
                    base + 24,
                    f"{stem:.0f} u",
                    15,
                    "#087e72" if index else "#994422",
                )
    path = after / "proof" / "Width comparison.svg"
    path.write_text("".join(out) + "</svg>")
    render(path, scale=1)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for arg in ("root", "baseline", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--alphabet", action="store_true")
    build(**vars(parser.parse_args()))
