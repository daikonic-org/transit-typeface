"""Install the Code height masters and align joined stems after width fitting."""

from copy import deepcopy
from string import ascii_lowercase

from audit import shape_from_glyphs, spans
from code_gpos_lateral import retire_lateral_drawings
from code_outlines import component_users, refresh_bounds
from code_x_height_trial import lowercase_parts
from font_feature_tools import append_glyph
from fontTools.misc.roundTools import otRound
from fontTools.ttLib.tables._g_l_y_f import OVERLAP_COMPOUND
from hybrid_height_trial import PAIRS, Hybrid, doubled, split_bar
from sans_baseline_trial import build_variations, components
from system_accents import install_masters
from system_italic import designspace
from terminal_preservation import preserve


def code_height(font):
    locations, model, default = designspace(font)
    glyf = font["glyf"]
    names = sorted(
        n
        for n in lowercase_parts(font) | {"f"}
        if not glyf[n].isComposite()
        and (
            n.partition(".")[0] in ascii_lowercase
            or n in {"dotlessi", "dotlessi.trim", "uni0237", "uni0237.trim"}
        )
        and not n.endswith(".joined")
    )
    cases = {w: Hybrid(font, w) for w in sorted({l["wdth"] for l in locations})}
    rows = {n: [] for n in (*names, *PAIRS, "i", "j")}
    for loc in locations:
        case = cases[loc["wdth"]]
        case.select(loc["wght"], loc["XHGT"])
        # Resolve all donors before installing any of the new outlines.
        for n in names:
            g = case.forms(n)[-1]
            assert g.endPtsOfContours == glyf[n].endPtsOfContours, n
            rows[n].append(g.coordinates)
        for n in PAIRS:
            rows[n].append([(p.x, p.y) for p in case.forms(n)[-1].components])
        for n in ("i", "j"):
            parts = case.shipped[n]._getGlyphAndOffset()[0].components
            rows[n].append(
                [
                    (otRound(p.x + case.slant * case.delta) if i else p.x, p.y)
                    for i, p in enumerate(parts)
                ]
            )
    for n, points in rows.items():
        g = doubled(PAIRS[n], 0) if n in PAIRS else deepcopy(glyf[n])
        install_masters(font, font, n, g, points, model, default)
    preserve(font, names, margin=1)
    for n in component_users(font, rows):
        refresh_bounds(font, n)


def unjoin_code_letters(font):
    """Keep Unicode compatibility inputs readable even with ccmp disabled."""
    # Reuse the two-cell metrics and component placements of ff at every master.
    # The existing ccmp lookup expands these inputs to ordinary letters.
    names = {"fi": "uniFB01", "fl": "uniFB02"}
    source = "f_f"
    for name in names:
        pair = deepcopy(font["glyf"][source])
        pair.components[1].glyphName = name[1]
        append_glyph(
            font,
            name,
            pair,
            deepcopy(font["gvar"].variations[source]),
            font["hmtx"][source][0],
            source,
        )
    # dotlessi.joined and l.joined are still donors for ij and ldot.
    # FontTools otherwise drops unreferenced custom names above ID 255.
    records = font["name"].names[:]
    retire_lateral_drawings(font, {*names, "f.joined"}, keep=names)
    font["name"].names = records
    font["post"].mapping.update(names)


def fit_join(gs, second, hook):
    f = gs["f"]._getGlyphAndOffset()[0]
    _, top, bottom, _ = split_bar(f)
    head = shape_from_glyphs(gs, "f")
    stem = shape_from_glyphs(gs, second)

    def fit(y):
        left, right = spans(stem, y, 1)[0]
        reach = spans(head, y, 1)[-1][1]
        return reach - left - max(4, (right - left) / 20)

    x = fit((top + bottom) / 2)
    if hook:
        roof = min(stem.bounds[3], head.bounds[3])
        x = min(
            x,
            max(
                fit(y)
                for y in range(int(top) + 1, int(roof), 2)
                if len(spans(head, y, 1)) > 1
            ),
        )
    return otRound(x)


def proportional_joins(font):
    """Fit the i top to the crossbar and attach l at both bar and hook."""
    locations, model, default = designspace(font)
    glyf = font["glyf"]
    stem = "dotlessi.crossbar"
    tips = []
    offsets = {"fi": [], "fl": []}
    for loc in locations:
        gs = font.getGlyphSet(location=loc)
        with gs.pushDepth():
            f = gs["f"]._getGlyphAndOffset()[0]
            _, top, _, _ = split_bar(f)

            coords = gs["dotlessi"]._getGlyphAndOffset()[0].coordinates.copy()
            high = max(y for _, y in coords)
            for i, (x, y) in enumerate(coords):
                if y == high:
                    coords[i] = x, top
            tips.append(coords)
            for n, donor in (("fi", "dotlessi"), ("fl", "l")):
                offsets[n].append([(0, 0), (fit_join(gs, donor, n == "fl"), 0)])
    tip = deepcopy(glyf["dotlessi"])
    tip.coordinates = tips[default]
    append_glyph(
        font,
        stem,
        tip,
        build_variations(model, tips),
        font["hmtx"]["dotlessi"][0],
        "dotlessi",
    )
    for n, donor in (("fi", stem), ("fl", "l")):
        g = components([("f", (0, 0)), (donor, (0, 0))])
        g.components[0].flags |= OVERLAP_COMPOUND
        install_masters(font, font, n, g, offsets[n], model, default)
