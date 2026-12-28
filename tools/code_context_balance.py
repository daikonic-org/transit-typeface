"""Balance one-sided texture expansion after the other Code positioning passes."""

from collections import defaultdict
from itertools import product
from statistics import median
from string import ascii_letters, ascii_lowercase, digits

from code_texture_fit import RECEIVERS, STEMS
from code_trim_spacing import engine, gap_function, shape
from font_feature_tools import add_features


def balance_contexts(font):
    """Factor the correction into two overlapping, guarded triplets."""
    face = engine(font)
    location = {"wght": 400}
    face.set_variations(location)
    gap = gap_function(font.getGlyphSet(location=location))
    cmap = font.getBestCmap()
    flank = {c: cmap[ord(c)] for c in ascii_letters + digits if c not in STEMS + RECEIVERS}
    ordinary = "[" + " ".join(flank.values()) + "]"
    rules = [[], []]
    for receiver, stem, reverse in product(RECEIVERS, STEMS, (False, True)):
        middle = receiver + ".texture.middle"
        trimmed = stem + ".trim"
        if receiver == "m" and trimmed + ".light" in font["glyf"]:
            trimmed += ".light"
        base = defaultdict(list)
        samples = []
        for outer, far in product(flank, repeat=2):
            text = outer + receiver + stem + far
            run = shape(face, text[::-1] if reverse else text, {})
            if reverse:
                run.reverse()
            # Leave interacting texture groups and ligatures to their own rules.
            if [r[0] for r in run] != [flank[outer], middle, trimmed, flank[far]]:
                continue
            left, target, right = run[:3]
            if reverse:
                left, right = right, left
            before = gap(left[0], middle) + target[4] - left[4]
            after = gap(middle, right[0]) + right[4] - target[4]
            shift = round((after - before) / 2)
            base[outer].append(shift)
            samples.append((outer, far, shift))

        # The far letter affects the trimmed stem's placement. Its contribution
        # can be shared across all ordinary outer neighbors.
        first = {key: round(median(values)) for key, values in base.items()}
        residuals = defaultdict(list)
        for outer, far, shift in samples:
            residuals[far].append(shift - first[outer])
        second = {key: round(median(values)) for key, values in residuals.items()}
        for index, amounts in enumerate((first, second)):
            groups = defaultdict(list)
            for key, amount in amounts.items():
                if amount:
                    groups[amount].append(flank[key])
            for amount, names in sorted(groups.items()):
                context = [ordinary, f"{middle}' <{amount} 0 0 0>", trimmed, ordinary]
                context[3 if index else 0] = "[" + " ".join(names) + "]"
                if reverse:
                    context.reverse()
                rules[index].append("pos " + " ".join(context) + ";")
    lookups = []
    for name, rows in zip(("ReceiverBalance", "TrimFollow"), rules, strict=True):
        if rows:
            lookups.extend([f"lookup {name} {{", *rows, f"}} {name};"])
    if lookups:
        add_features(font, "feature kern {\n" + "\n".join(lookups) + "\n} kern;")


def boundary_guards(font, moves):
    """Skip a boundary move when interior spacing has already closed the gap."""
    from code_optical_edges import edge_gaps, gap_stats

    variants = sorted({n for pair in moves for n in pair if "." in n})
    gaps, _, _ = edge_gaps(font, variants)
    typical, spread = gap_stats({p: v for p, v in gaps.items() if all(len(n) == 1 for n in p)})
    face = engine(font)
    face.set_variations({"wght": 400})
    groups = defaultdict(set)
    # Probe ordinary, expanded and punctuation-adjacent outer forms.
    for letters in product(ascii_lowercase, repeat=3):
        word = "".join(letters)
        for fmt in ("{}", "({})", "_{}_"):
            text = fmt.format(word)
            run = shape(face, text, {})
            if len(run) != len(text):
                continue
            trio = run if fmt == "{}" else run[1:-1]
            for side in (0, 1):
                left, right = trio[side : side + 2]
                pair = left[0], right[0]
                if pair not in moves:
                    continue
                delta = right[4] - left[4]
                if delta < 0 and min(gaps[pair]) + delta <= typical + spread:
                    groups[side, pair].add(trio[0 if side else 2][0])
    guards = [[], []]
    for (side, (a, b)), names in sorted(groups.items()):
        flank = "[" + " ".join(sorted(names)) + "]"
        context = f"{flank} {a} {b}'" if side else f"{a}' {b} {flank}"
        guards[side].append(f"ignore pos {context};")
    return guards
