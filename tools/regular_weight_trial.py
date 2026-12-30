"""Compare independent upright families from one Regular each, at normal width."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from string import ascii_letters, digits

from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

from audit import shape_from_glyphs, spans
from derive_weights import topology
from build_system import build
from code_weight_width_trial import name_trial, sanitize
from italic_returns import raw_outline
from sans_aperture import apertures_for
from sans_baseline_trial import clear_hints
from sans_complete_rebuild import geometry_exclusions, miniature_scales
from sans_direct_weight import direct_points, straight_runs
from terminal_preservation import cuts, inward, repair
from specimens import ROOT

STYLES = {250: "ExtraLight", 300: "Light", 350: "Book", 400: "Regular",
          500: "Medium", 600: "SemiBold"}


def baseline(directory, family, system_anchor=None):
    # Code Regular already has the required Sans donor and custom constructions.
    recipe = json.loads((ROOT / "recipes/code-rebuild.json").read_text())
    anchor = system_anchor or recipe["alphabet_review"]["weights"]["400"]
    source = "Sans" if family == "System" else family
    font = TTFont(directory / f"DaikonicTransit{source}DonorReview-VF.ttf", recalcTimestamp=False)
    weight = 400
    if family == "System":
        # Include the exact donor in the System builder's master grid.
        if not any(i.coordinates["wght"] == anchor for i in font["fvar"].instances):
            item = deepcopy(font["fvar"].instances[0])
            item.coordinates["wght"] = anchor
            item.subfamilyNameID = font["name"].addName("Trial anchor")
            item.postscriptNameID = 0xffff
            font["fvar"].instances.append(item)
        font, _, _ = build(font)
        weight = anchor
        assert any(i.coordinates["wght"] == weight for i in font["fvar"].instances)
    return instantiateVariableFont(font, {"wght": weight}, static=True)


def deltas(recipe):
    stems = {int(k): v for k, v in recipe["families"]["sans"]["target_H_stems"].items()}
    stems[250] = 2 * stems[300] - stems[350]
    return {w: stems[w] - stems[400] for w in STYLES}


def protect_joins(base, points, change, *, runs=None):
    """Keep interrupted stems in order and carry short terminal returns intact."""
    if not change:
        return
    old = [complex(*p) for p in base.coordinates]
    new = [complex(*p) for p in points]

    def put(index, value):
        points[index] = otRound(value.real), otRound(value.imag)

    for run in (straight_runs(base, old) if runs is None else runs):
        a, *inside, b = run
        axis = new[b] - new[a]
        if any(((new[j] - new[i]) * axis.conjugate()).real <= 0 for i, j in zip(run, run[1:])):
            for i in inside:
                put(i, new[a] + axis * ((old[i] - old[a]) / (old[b] - old[a])).real)
    for sides in cuts(base):
        (a, _, _), (b, _, _) = sides
        edge = old[b] - old[a]
        sign = inward(base.coordinates, sides)
        if not sign:
            # A handle can already overshoot the cut in the donor. Use the
            # two return endpoints if they agree on the ink side.
            depths = [(edge.conjugate() * (old[end] - old[tip])).imag
                      for tip, _, end in sides]
            if depths[0] * depths[1] <= 0:
                continue
            sign = 1 if depths[0] > 0 else -1
        # A return shorter than the offset can fold back over the terminal.
        for tip, controls, end in sides:
            if abs(old[end] - old[tip]) > abs(change):
                continue
            shift = new[tip] - old[tip]
            shift += edge * (((new[end] - old[end]) - shift) / edge).real
            for i in (tip, *controls, end):
                put(i, old[i] + shift)
        repair(points, sides, sign)


def alphabet(font):
    cmap = font.getBestCmap()
    gs = font.getGlyphSet()
    return {c: (topology(shape_from_glyphs(gs, cmap[ord(c)])), gs[cmap[ord(c)]].width)
            for c in ascii_letters + digits}


def trial(directory, output, family, system_anchor=None):
    font = baseline(directory, family, system_anchor)
    recipe = json.loads((ROOT / "recipes/weights.json").read_text())
    settings = recipe["defaults"]
    upm = font["head"].unitsPerEm
    changes = {w: delta * upm / 1000 for w, delta in deltas(recipe).items()}
    exclusions = geometry_exclusions(font, recipe["families"]["sans"])
    scales = miniature_scales(font, font.getGlyphSet())
    for table in ("prep", "fpgm", "cvt ", "hdmx", "VDMX", "LTSH", "DSIG"):
        if table in font:
            del font[table]
    glyf = font["glyf"]
    sources = {}
    for name in font.getGlyphOrder():
        glyph = glyf[name]
        if glyph.numberOfContours > 0:
            clear_hints(glyph)
            if "wght" not in exclusions[name]:
                scale = scales.get(name, (1, None))[0]
                apertures = apertures_for(glyph, 2 * max(map(abs, changes.values())) * scale)
                sources[name] = deepcopy(glyph), scale, apertures
    reference = alphabet(font)
    for weight, change in changes.items():
        for name, (base, scale, apertures) in sources.items():
            runs = list(straight_runs(base, [complex(*p) for p in base.coordinates]))
            glyf[name].coordinates = direct_points(
                base, change * scale, settings["horizontal_growth_ratio"],
                settings["miter_limit"], 0, regular_runs=runs,
                apertures=apertures, x_height=font["OS/2"].sxHeight)
            protect_joins(base, glyf[name].coordinates, change * scale, runs=runs)
        for name in font.getGlyphOrder():
            glyph = glyf[name]
            if glyph.numberOfContours:
                glyph.recalcBounds(glyf)
                font["hmtx"][name] = font["hmtx"][name][0], glyph.xMin
        font["OS/2"].usWeightClass = weight
        name_trial(font, f"Transit {family} Anchor Trial", STYLES[weight])
        path = output / f"{family}-{weight}.ttf"
        font.save(path)
        sanitize(path)
        with TTFont(path) as result:
            for c, metrics in alphabet(result).items():
                if metrics != reference[c]:
                    raise ValueError((family, weight, c, metrics, reference[c]))
            gs = result.getGlyphSet()
            stems = {}
            for letter in "Hnil":
                left, right = spans(raw_outline(gs, letter), 160, 1)[0]
                stems[letter] = round(14 * (right - left) / upm, 3)
            print(family, weight, stems, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("donors", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--system-anchor", type=int, choices=range(300, 601), metavar="WEIGHT",
                        help="Sans donor for System Regular (defaults to Code's donor)")
    parser.add_argument("--family", choices=("Code", "System"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for family in ([args.family] if args.family else ("Code", "System")):
        trial(args.donors, args.output, family, args.system_anchor)
