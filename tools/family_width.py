"""Finish all six faces after the shared donor and feature passes."""

from copy import deepcopy
from math import radians, tan
from string import ascii_letters

from audit import shape_from_glyphs
from component_trial import LETTERS, assemble
from family_height import code_height, proportional_joins, unjoin_code_letters
from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont
from g_quote_trial import adjust_spacing
from rmx_width_trial import donors, remix
from sans_rmx_trial import width_axis
from system_accents import install_masters
from system_italic import designspace
from terminal_preservation import preserve
from transit_hinting import add_hinting, clear_hinting


def lean_tittles(font, family):
    """Lean the shared dot about its center without moving the stem or punctuation."""
    locations, model, default = designspace(font)
    sets = [font.getGlyphSet(location=loc) for loc in locations]
    glyf = font["glyf"]
    shear = tan(radians(-font["post"].italicAngle))
    for name in font.getGlyphOrder():
        glyph = glyf[name]
        if not glyph.isComposite():
            continue
        for index, part in enumerate(glyph.components):
            donor, (xx, xy, yx, yy, _, _) = part.getComponentInfo()
            if family == "Code":
                if not donor.startswith("uni0307.axisTransform") or name == "dotaccent":
                    continue
                change = shear
            elif donor in ("uni0307", "diamond.dot.system") and yx:
                change = -yx
            else:
                continue
            updated = deepcopy(glyph)
            if yx + change:
                updated.components[index].transform = [[xx, xy], [yx + change, yy]]
            else:
                del updated.components[index].transform
            rows = []
            for gs in sets:
                components = gs[name]._getGlyphAndOffset()[0].components
                coords = [(c.x, c.y) for c in components]
                _, bottom, _, top = shape_from_glyphs(gs, donor).bounds
                x, y = coords[index]
                coords[index] = (otRound(x - change * (bottom + top) / 2), y)
                rows.append(coords)
            install_masters(font, font, name, updated, rows, model, default)
            break


def preserve_return(font, italic):
    """Keep the two shoulders parallel after independent horizontal transforms."""
    from upright_g import ALTERNATE, TERMINAL, component_users, refresh_bounds

    name = "g" if italic else ALTERNATE
    locations, model, default = designspace(font)
    rows = []
    top, bottom = TERMINAL
    for loc in locations:
        pts = (
            font.getGlyphSet(location=loc)[name]
            ._getGlyphAndOffset()[0]
            .coordinates.copy()
        )
        x, y = pts[top]
        u, v = pts[top - 1]
        low = pts[bottom][1]
        floor = pts[bottom + 1][1]
        slope = tan(radians(-font["post"].italicAngle)) * loc["wdth"] / 100
        cut = otRound(x - slope * (y - low))
        pts[bottom] = cut, low
        pts[bottom + 1] = otRound(cut + (u - x) * (floor - low) / (v - y)), floor
        pts.toInt()
        rows.append(pts)
    install_masters(
        font, font, name, deepcopy(font["glyf"][name]), rows, model, default
    )
    for user in component_users(font, {name}):
        refresh_bounds(font, user)


def finish_family(path, *, code_maximum=None, balance_fractions=True):
    family = path.parent.name.title()
    with TTFont(path, recalcTimestamp=False) as font:
        clear_hinting(font)
        italic = bool(font["post"].italicAngle)
        if family == "Sans":
            from proportional_fractions import add_per_mille

            width_axis(font)
            # The extra ring follows the scaled percent, with a constant gap.
            add_per_mille(font)
        if family == "Code" and code_maximum:
            from code_heavy import extend
            extend(font, code_maximum, defer_clearance=True)
        if family in ("System", "Code"):
            from regular_weights import apply_weights
            apply_weights(font, family)
        remix(font, LETTERS + ascii_letters)
        assemble(font, family)
        preserve(font, donors(font, ascii_letters))
        if family == "Code":
            code_height(font)
        else:
            proportional_joins(font)
            preserve_return(font, italic)
            adjust_spacing(font, family, italic)
        if italic:
            lean_tittles(font, family)
        if family == "Code":
            from code_lifetime_accent import rebuild_lifetime_positioning

            rebuild_lifetime_positioning(font)
            unjoin_code_letters(font)
        else:
            from proportional_unicode import extend_coverage

            extend_coverage(font)
        if balance_fractions:
            from fraction_balance import balance
            balance(font, family)
            from fraction_spacing import fit_fractions
            if family != "Code":
                fit_fractions(font, family)
        add_hinting(font, horizontal=not italic)
        font.save(path)
    if family == "Code":
        finish_code_spacing(path, neighbor_trial=bool(code_maximum))
        if code_maximum:
            from release_metadata import stamp_release
            from code_heavy import heavy_clearance
            from code_optical_size import optical_spacing

            with TTFont(path, recalcTimestamp=False) as font:
                version = font["name"].getDebugName(5).removeprefix("Version ").split(" Code ")[0]
                clear_hinting(font)
                preserve_return(font, italic)
                add_hinting(font, horizontal=not italic)
                optical_spacing(font)
                heavy_clearance(font, code_maximum)
                stamp_release(font, "code", version)
                font.save(path)
        if balance_fractions:
            # Append frac after the reviewed GPOS sequence and measure all weights.
            with TTFont(path, recalcTimestamp=False) as font:
                fit_fractions(font, family)
                font.save(path)
    from check_weight_direction import check as check_weight_direction
    check_weight_direction(path)
    print("Finished", path, flush=True)


def finish_code_spacing(path, *, neighbor_trial=False):
    """Use the reviewed lookup order, including compiled extension lookups."""
    from code_context_balance import balance_contexts
    from code_outward_review import expand
    from code_punctuation_texture_review import fit
    from code_unified_review import apply_measured_edges, measure, review_ids

    with TTFont(path, recalcTimestamp=False) as font:
        ids = review_ids(font, bool(font["post"].italicAngle))
        moves = measure(font)
        if neighbor_trial:
            from code_neighbor_trial import cap_texture, lighter_trims, measured_triplets, pack_contexts, remove_triplets
            cap_texture(font)
        expand(font, cap_m=neighbor_trial)
        font.save(path)
    with TTFont(path, recalcTimestamp=False) as font:
        fit(font)
        apply_measured_edges(font, ids, moves, respect_interior=True)
        if neighbor_trial:
            # Freeze the reviewed boundary guards before swapping interior spacing.
            remove_triplets(font, ids)
        # Retire unreachable spacing lookups before adding contextual rules.
        import fontTools.subset  # Registers prune_lookups on OpenType tables.
        font["GPOS"].prune_lookups()
        if neighbor_trial:
            lighter_trims(font)
            from regular_weights import align_code_returns
            align_code_returns(font)
        balance_contexts(font)
        if neighbor_trial:
            measured_triplets(font)
        if not font["post"].italicAngle:
            # cv01 was built before the final boundary lookups existed.
            from code_receiver_texture import inherited_positions
            from upright_g import ALTERNATE

            inherited_positions(font, {"a": ["a.ss01"], "g": [ALTERNATE]})
        if neighbor_trial:
            pack_contexts(font)
        font.save(path)
