"""Classify the space between facing lowercase outlines for Code's kern feature."""

import json
from collections import defaultdict
from itertools import product
from statistics import median
from string import ascii_lowercase

from code_boundary_spacing import facing_gap, identifier_glyphs
from code_crossbar_alignment import profile
from code_trim_spacing import engine
from code_working_spacing import SPACING_PATH
from check_code_rebuild import RECIPE_PATH, shape
from font_feature_tools import add_features, layout_lookup_records


def regular_profiles(font, alternates=()):
    glyphs = font.getGlyphSet(location={"wght": 400})
    height = font["OS/2"].sxHeight
    for char in (*ascii_lowercase, *alternates):
        name = font.getBestCmap()[ord(char)] if len(char) == 1 else char
        rows = {y: row for y, row in profile(glyphs, name).items() if 0 <= y < height}
        spans = {y: r - l for y, (l, r) in rows.items()}
        yield char, name, glyphs[name].width, height, rows, spans


def edge_gaps(font, alternates=()):
    """Use the Regular outline of each style, measuring italic edges at equal y."""
    advances = {}
    bodies = {}
    bands = {}
    optical = {}
    for char, _, advance, height, rows, spans in regular_profiles(font, alternates):
        advances[char] = advance
        bodies[char] = median(spans.values())
        bands[char] = [
            {y: row for y, row in rows.items() if height * i <= 3 * y < height * (i + 1)}
            for i in range(3)
        ]
    gaps = {}
    for a, b in product(bands, repeat=2):
        advance = advances[a]
        widths = [facing_gap(left, right, advance, height)
                  for left, right in zip(bands[a], bands[b]) if left.keys() & right.keys()]
        if len(widths) == 3:
            key = (a, b) if alternates else a + b
            gaps[key] = widths
            # Measure the visible channel too. Closest approaches miss the
            # space left by a bowl receding from a neighboring vertical.
            optical[key] = median(
                advance + right[y][0] - left[y][1]
                for left, right in zip(bands[a], bands[b])
                for y in left.keys() & right.keys()
            )
    return gaps, bodies, optical


def gap_stats(gaps):
    nearest = [min(row) for row in gaps.values()]
    typical = median(nearest)
    return typical, median(abs(width - typical) for width in nearest)


def triplet_rules(groups, gaps, limit):
    """Balance differences larger than ordinary variation in the fitted alphabet."""
    _, spread = gap_stats(gaps)
    # Use both sides so reversing the two neighbors reverses the movement.
    clearance = {
        name: median(min(row) for pair, row in gaps.items() for c in pair if c in members)
        for name, members in groups.items() if members and name != "WidthMovable"
    }
    for left, right in product(clearance, repeat=2):
        if left == right:
            continue
        difference = clearance[right] - clearance[left]
        # Move halfway toward the roomier side, using the existing GPOS step
        # and maximum to retain the variable-width placement adjustments.
        shift = min(limit, 4 * round(max(0, abs(difference) - spread) / 8))
        if shift:
            yield [left, "WidthMovable", right, shift if difference > 0 else -shift]


def corrections(font):
    gaps, bodies, optical = edge_gaps(font)
    groups = measured_classes(font, json.loads(RECIPE_PATH.read_text())["alphabet_review"])
    directions = json.loads(SPACING_PATH.read_text())["directional_boundaries"]
    typical, spread = gap_stats(gaps)
    hb = engine(font)
    hb.set_variations({"wght": 400})
    result = {}
    cmap = font.getBestCmap()
    for pair, widths in gaps.items():
        if any(c in groups["WidthStem"] for c in pair):
            continue
        # Crossbars and open sides can leave a large void in one band. Use
        # only the closest band there, so the open space cannot pull the pair
        # together beyond the clearance at its projecting terminal.
        recessed = max(widths) - min(widths) > typical / 2
        facing = pair[0] in directions["convex_right"] and pair[1] in directions["concave_left"]
        if min(bodies[c] for c in pair) < typical or recessed:
            gap = min(widths)
        else:
            gap = min(optical[pair], min(widths) + typical / 4)
        for before, after in product(("", "_"), repeat=2):
            if before and after:
                continue
            run = shape(hb, before + pair + after, {})
            if len(run) != len(before + pair + after):
                continue
            a, b = run[len(before):len(before) + 2]
            if [a[0], b[0]] != [cmap[ord(c)] for c in pair]:
                continue
            # Probe the existing boundary moves separately from the inside of
            # an identifier. Close half the excess in 8-unit steps.
            # On a normal, non-recessed edge, undo the inherited uniform
            # boundary nudge when the nearest gap is already typical.
            if not recessed and abs(min(widths) - typical) <= spread:
                if before != after and a[4] - b[4] == directions["shift"]:
                    result[(a[0], b[0]), bool(before), bool(after)] = b[4] - a[4]
                continue
            excess = gap + b[4] - a[4] - typical
            shift = min(40, round(excess / 16) * 8)
            # At an exposed convex-to-concave join, a deep opening can
            # absorb more of the excess. Still measure at the closest band.
            if facing and recessed and not (before and after):
                shift = max(shift, min(36, round(excess * 0.8 / 4) * 4))
            if shift > 0:
                result[(a[0], b[0]), bool(before), bool(after)] = shift
    return result


def apply_optical_edges(font):
    install_optical_moves(font, corrections(font))


def install_optical_moves(font, moves, *, visual_boundaries=(), guards=None):
    pairs = sorted({key[0] for key in moves})
    continued = " ".join(sorted(identifier_glyphs(font, contextual=True) - set(visual_boundaries)))
    rules = [f"@OpticalContinue = [{continued}];"]
    for side in (0, 1):
        label = ("OpticalLeft", "OpticalRight")[side]
        rules.append(f"lookup {label} {{")
        if guards:
            rules.extend(guards[side])
        # Most specific contexts go first, including zero corrections. Otherwise
        # a word-end rule would also apply in the middle of an identifier.
        for before, after in ((True, True), (True, False), (False, True), (False, False)):
            groups = defaultdict(list)
            for pair in pairs:
                shift = moves.get((pair, before, after), 0)
                if before == after:
                    shift //= 2
                elif (before, after)[side]:
                    shift = 0
                groups[pair[side], shift].append(pair[1 - side])
            for (target, shift), neighbors in groups.items():
                context = [target + "'", "[" + " ".join(neighbors) + "]"]
                if shift:
                    context[0] += f" <{shift if not side else -shift} 0 0 0>"
                if side:
                    context.reverse()
                if before:
                    context.insert(0, "@OpticalContinue")
                if after:
                    context.append("@OpticalContinue")
                rules.append(("pos " if shift else "ignore pos ") + " ".join(context) + ";")
        rules.append(f"}} {label};")
    if moves:
        from code_lifetime_accent import follow_initial_kerning

        start = len(font["GPOS"].table.LookupList.Lookup)
        add_features(font, "feature kern {\n" + "\n".join(rules) + "\n} kern;")
        follow_initial_kerning(font, {a for a, _ in pairs}, first_lookup=start)


def measured_classes(font, config):
    """Measure the finished face using the foundation's width bands."""
    rows = {row["name"]: row for row in config["width_classes"]}
    groups = {"Width" + name: "" for name in rows}
    for char, name, _, height, _, spans in regular_profiles(font):
        # Same-height measurements cancel the italic shear. A foot can span
        # almost a whole cell without making the stem above it any wider.
        body, width = median(spans.values()), max(spans.values())
        upper = max(w for y, w in spans.items() if y >= height / 4)
        if body < rows["Stem"]["below"] and upper < rows["Narrow"]["below"]:
            group = "Stem"
        elif width < rows["Narrow"]["below"]:
            group = "Narrow"
        elif body >= rows["Standard"]["below"]:
            group = "Wide"
        elif (width >= rows["Round"]["at_least"] and body >= rows["Narrow"]["below"]
              and any(not flag & 1 for flag in font["glyf"][name].getCoordinates(font["glyf"])[2])):
            group = "Round"
        elif width < rows["Compact"]["below"] or (
            width >= rows["Round"]["at_least"] and body < rows["Compact"]["below"]
        ):
            group = "Compact"
        else:
            group = "Standard"
        groups["Width" + group] += char
    groups["WidthMovable"] = "".join(c for c in ascii_lowercase if c not in groups["WidthWide"])
    return groups


def refresh_classes(font, config):
    """Rebuild the class lookups and any affected exposed-edge passes."""
    from code_boundary_trial import (STEM_SHIFT, WIDTH_SHIFT, add_boundary_pass,
                                     remove_released_passes, spacing_passes)
    from code_working_spacing import add_wide_spacing
    from feature_routing import features, set_lookups

    groups = measured_classes(font, config)
    recipe = json.loads(RECIPE_PATH.read_text())
    settings = json.loads(SPACING_PATH.read_text())
    style = "italic" if font["post"].italicAngle else "upright"
    face = recipe["layout_review"]["edge_spacing"][style]

    # Both class-based and coverage-based chaining may occur in the donor.
    # Identify the signed position matrices, independent of lookup numbers.
    kern = features(font, "GPOS")["kern"]
    lookups = font["GPOS"].table.LookupList.Lookup
    matrix = {row[-1] for row in face["rules"]}
    move = settings["wide_neighbor_shift"]
    neighbor = {move, -move, move // 2, -(move // 2)}
    replace = []
    devices = {}
    for index in kern.LookupListIndex:
        refs = {r.LookupListIndex for r in layout_lookup_records(lookups[index].SubTable)}
        values = [getattr(t, "ExtSubTable", t) for ref in refs for t in lookups[ref].SubTable]
        shifts = {getattr(getattr(t, "Value", None), "XPlacement", None) for t in values}
        if shifts == matrix or shifts == neighbor:
            replace.append(index)
            for table in values:
                value = table.Value
                if hasattr(value, "XPlaDevice"):
                    devices[value.XPlacement] = value.XPlaDevice
    if len(replace) != 3:
        raise ValueError(f"Expected three Code width lookups, matched {replace}")
    set_lookups(kern, set(kern.LookupListIndex) - set(replace))
    start = len(lookups)
    rules = list(triplet_rules(groups, edge_gaps(font)[0], move))
    add_wide_spacing(font, {"rules": rules, "classes": groups}, move, rebuild_classes=True)
    # Keep the variable placement deltas on the replacement class rules.
    for lookup in lookups[start:]:
        if lookup.LookupType == 1:
            for table in lookup.SubTable:
                value = table.Value
                if value.XPlacement in devices:
                    value.XPlaDevice = devices[value.XPlacement]
                    table.ValueFormat |= 0x10

    # Retain the original directional pass and unchanged edge classes. Some
    # include lifetime-specific positioning in addition to ordinary letters.
    limits = {"WidthNarrow": WIDTH_SHIFT, "WidthStem": STEM_SHIFT}
    changed = {v for k, v in limits.items() if groups[k] != face["classes"][k]}
    if changed:
        remove_released_passes(font, settings, strengths=tuple(changed))
    if any(groups[k] for k, v in limits.items() if v in changed):
        width, _ = spacing_passes(font, groups, settings)
        add_boundary_pass(font, "MeasuredWidth", {k: v for k, v in width.items() if v in changed})
    return groups
