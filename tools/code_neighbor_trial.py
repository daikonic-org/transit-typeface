"""Build Code's measured interior spacing candidate from the pre-spacing masters."""

from argparse import ArgumentParser
from collections import defaultdict
from copy import deepcopy
from functools import lru_cache
from itertools import product
from pathlib import Path
from shutil import copyfile
from string import ascii_lowercase

from fontTools.misc.roundTools import otRound
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

from code_boundary_spacing import identifier_glyphs
from code_outward_review import texture_slot
from code_receiver_texture import inherited_positions
from code_texture_fit import STEMS, insert_texture_lookups, pts
from code_trim_spacing import engine, gap_function, shape
from feature_routing import features, set_lookups
from font_feature_tools import add_features, append_glyph, expanded_variations
from sans_baseline_trial import build_variations
from system_italic import designspace


def remove_triplets(font, ids):
    # Preserve the wide-neighbor protection and remove only the two class matrices.
    kern = features(font, "GPOS")["kern"]
    remove = {i for i, name in ids.items() if name == "Triplet"}
    assert len(remove) == 2 and remove <= set(kern.LookupListIndex)
    set_lookups(kern, set(kern.LookupListIndex) - remove)


def cap_texture(font):
    table, start, restore = texture_slot(font)
    # The original GSUB routing can promote m at either a stem or a space.
    # Collapse both paths before the disabled forms are unmasked.
    add_features(font, """
        lookup CapReceiver { sub m.texture.wide by m.texture.middle; } CapReceiver;
        feature calt { lookup CapReceiver; } calt;
        feature ss04 { lookup CapReceiver; } ss04;
    """)
    insert_texture_lookups(table, start, restore)


def lighter_trims(font):
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=l) for l in locations]
    aliases = {}
    for base in ("I", "l", "dotlessi", "uni0237", "i", "j"):
        source = base + ".trim"
        target = source + ".light"
        glyph = deepcopy(font["glyf"][source])
        if glyph.isComposite():
            glyph.components[0].glyphName += ".light"
            variations = deepcopy(font["gvar"].variations[source])
        else:
            # Interpolate the two existing drawings, including the italic hook.
            points = [GlyphCoordinates(
                (otRound((x + u) / 2), y)
                for (x, y), (u, v) in zip(pts(gs, base), pts(gs, source), strict=True)
            ) for gs in masters]
            glyph.coordinates = points[default]
            variations = build_variations(model, points, expanded_variations(font, source))
        append_glyph(font, target, glyph, variations, font["hmtx"][source][0], source)
        aliases[source] = [target]
    inherited_positions(font, aliases)
    # Run after the existing crop lookup, which only emits trims when enabled.
    shared = " ".join(n for n in font.getGlyphOrder() if n.startswith(("w.texture.", "W.texture.", "M.texture.")))
    trimmed = " ".join(c + ".trim" for c in STEMS)
    lighter = " ".join(c + ".trim.light" for c in STEMS)
    add_features(font, f"""
        @OtherReceiver = [{shared}];
        @Crop = [{trimmed}];
        @LightCrop = [{lighter}];
        lookup LightCropM {{
            ignore sub @OtherReceiver @Crop', @Crop' @OtherReceiver;
            sub m.texture.middle @Crop' by @LightCrop;
            sub @Crop' m.texture.middle by @LightCrop;
        }} LightCropM;
        feature calt {{ lookup LightCropM; }} calt;
        feature ss04 {{ lookup LightCropM; }} ss04;
    """)


def measured_triplets(font):
    """Precompute the gap guard with each possible combination of exposed ends."""
    face = engine(font)
    location = {"wght": 400}
    face.set_variations(location)
    gs = font.getGlyphSet(location=location)
    gap = gap_function(gs)

    @lru_cache(None)
    def width(name):
        pen = BoundsPen(gs)
        gs[name].draw(pen)
        x0, _, x1, _ = pen.bounds
        return x1 - x0

    # Use an uppercase continuation to avoid donating texture at the probe ends.
    # Leave texture-specific stem/receiver balance to the dedicated passes.
    continued = identifier_glyphs(font, contextual=True) - {"underscore"}
    rows = ["@Continuation = [" + " ".join(sorted(continued)) + "];"]
    contexts = ((True, True), (True, False), (False, True), (False, False))
    groups = defaultdict(list)
    for letters in product(ascii_lowercase, repeat=3):
        text = "".join(letters)
        choices = {}
        for left, right in contexts:
            probe = "H" * left + text + "H" * right
            run = shape(face, probe, {})[int(left):int(left)+3]
            if tuple(r[0] for r in run) != letters:
                continue
            a, b, c = run
            move = otRound((width(a[0]) - width(c[0])) / 4)
            if not move:
                continue
            before = gap(a[0], b[0]) + b[4] - a[4]
            after = gap(b[0], c[0]) + c[4] - b[4]
            diff = after - before
            choices[left, right] = move if abs(diff - 2 * move) < abs(diff) else 0
        if not any(choices.values()):
            continue
        # Most triplets can share one rule regardless of surrounding text.
        emitted = []
        for (left, right), value in reversed(choices.items()):
            fallback = next((v for l, r, v in reversed(emitted)
                             if l <= left and r <= right), 0)
            if value != fallback:
                emitted.append((left, right, value))
                groups[letters[0], left, right, letters[2], value].append(letters[1])
    # Share each signed displacement across all contexts.
    targets = defaultdict(set)
    for (_, _, _, _, shift), targets_here in groups.items():
        if shift:
            targets[shift].update(targets_here)
    references = {}
    for shift, names in sorted(targets.items()):
        name = f"Shift{shift + 1000}"
        references[shift] = " lookup " + name
        rows.append(f"lookup {name} useExtension {{ pos [{' '.join(sorted(names))}] <{shift} 0 0 0>; }} {name};")
    calls = []
    for first in ascii_lowercase:
        rules = []
        for l, r in contexts:
            for (a, left, right, c, shift), names in groups.items():
                if (a, left, right) != (first, l, r):
                    continue
                prefix = "@Continuation " if l else ""
                suffix = " @Continuation" if r else ""
                value = references.get(shift, "")
                action = "pos" if shift else "ignore pos"
                rules.append(f"{action} {prefix}{a} [{' '.join(names)}]'{value} {c}{suffix};")
        if rules:
            label = "Balance_" + first
            rows.append(f"lookup {label} useExtension {{ {' '.join(rules)} }} {label};")
            calls.append(f"lookup {label};")
    add_features(font, "\n".join(rows + ["feature kern {", *calls, "} kern;"]))


def pack_contexts(font):
    """Pack short, ordered coverage rules into equivalent glyph-index subtables.

    Each extension wrapper still costs a short offset. Keep large classes intact
    and cap the expansion of each format 1 subtable well below 64 KiB.
    """
    from math import prod
    from fontTools.ttLib.tables import otTables as ot

    def pack(batch):
        if len(batch) < 3:
            yield from batch
            return
        groups = defaultdict(list)
        for wrapped in batch:
            table = wrapped.ExtSubTable
            n = table.BacktrackGlyphCount
            contexts = table.BacktrackCoverage + table.InputCoverage + table.LookAheadCoverage
            for row in product(*(c.glyphs for c in contexts)):
                rule = ot.ChainPosRule()
                rule.Backtrack, rule.BacktrackGlyphCount = list(row[:n]), n
                rule.Input, rule.InputGlyphCount = [], 1
                rule.LookAhead, rule.LookAheadGlyphCount = list(row[n + 1:]), table.LookAheadGlyphCount
                rule.PosLookupRecord, rule.PosCount = table.PosLookupRecord, table.PosCount
                groups[row[n]].append(rule)
        result = ot.ChainContextPos()
        result.Format = 1
        result.Coverage = ot.Coverage()
        result.Coverage.glyphs = sorted(groups, key=font.getGlyphID)
        result.ChainPosRuleSet = []
        for name in result.Coverage.glyphs:
            rules = ot.ChainPosRuleSet()
            rules.ChainPosRule = groups[name]
            rules.ChainPosRuleCount = len(rules.ChainPosRule)
            result.ChainPosRuleSet.append(rules)
        result.ChainPosRuleSetCount = len(groups)
        wrapper = ot.ExtensionPos()
        wrapper.Format, wrapper.ExtensionLookupType, wrapper.ExtSubTable = 1, 8, result
        yield wrapper

    max_expansion = 12
    for lookup in font["GPOS"].table.LookupList.Lookup:
        if lookup.LookupType not in (8, 9) or len(lookup.SubTable) < 20:
            continue
        if lookup.LookupType == 8:
            lookup.LookupType = 9
            for index, subtable in enumerate(lookup.SubTable):
                extension = ot.ExtensionPos()
                extension.Format, extension.ExtensionLookupType, extension.ExtSubTable = 1, 8, subtable
                lookup.SubTable[index] = extension
        output, batch, size = [], [], 0
        for wrapper in lookup.SubTable:
            t = wrapper.ExtSubTable
            count = 1000
            if isinstance(t, ot.ChainContextPos) and t.Format == 3 and t.InputGlyphCount == 1:
                count = prod(len(c.glyphs) for c in t.BacktrackCoverage + t.InputCoverage + t.LookAheadCoverage)
            if count > max_expansion or size + count > 1500:
                output.extend(pack(batch))
                batch, size = [], 0
            if count > max_expansion:
                output.append(wrapper)
            else:
                batch.append(wrapper)
                size += count
        output.extend(pack(batch))
        lookup.SubTable, lookup.SubTableCount = output, len(output)


def main():
    from family_width import finish_code_spacing

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--optical-size", action="store_true", help="vary wide w edge spacing with opsz")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    sources = sorted(args.source.glob("DaikonicTransitCode*VF.ttf"), reverse=True)
    if not sources:
        parser.error("No Code masters found in source directory")
    for source in sources:
        target = args.output / source.name
        if source.resolve() == target.resolve():
            parser.error("Use a separate trial directory")
        copyfile(source, target)
        finish_code_spacing(target, neighbor_trial=True)
        if args.optical_size:
            from code_optical_size import build
            build(target, target)
        print(target, flush=True)


if __name__ == "__main__":
    main()
