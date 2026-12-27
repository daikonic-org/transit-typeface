"""Place a trimmed donor between a texture receiver and ordinary text."""

from collections import defaultdict
from functools import lru_cache
from io import BytesIO
from itertools import product
from statistics import median
from string import ascii_letters, digits

import uharfbuzz as hb
from check_code_rebuild import shape
from code_crossbar_alignment import profile
from font_feature_tools import add_features
from system_italic import designspace


def balance(f, h, receivers, stems):
    gs = f.getGlyphSet()

    clearance = gap_function(gs)

    def run(text):
        return [(row[0], row[4]) for row in shape(h, text, {})]

    groups = defaultdict(set)
    for backwards in (False, True):
        for stem in stems:
            for receiver in receivers:
                for flank in ("H", " "):
                    for letter in ascii_letters + digits:
                        if letter in receivers:
                            continue
                        offsets = []
                        # Estimate the existing positioning at a word end and inside text.
                        for end in ("", "H", "n"):
                            text = flank + receiver + stem + letter + end
                            shaped = run(text[::-1] if backwards else text)
                            if len(shaped) != len(text):
                                break
                            if backwards:
                                shaped.reverse()
                            (a, x), (b, y), (c, z) = shaped[len(flank) : len(flank) + 3]
                            if ".texture." not in a or not b.endswith(".trim"):
                                break
                            near, far = (
                                (clearance(c, b), clearance(b, a))
                                if backwards
                                else (clearance(a, b), clearance(b, c))
                            )
                            offsets.append((far - near + x + z - 2 * y) / 2)
                        else:
                            # Move only into spare text-side space. Reserve a little optical air.
                            amount = min(
                                48,
                                max(
                                    0,
                                    round(median(offsets) * 0.8 / 8)
                                    * 8
                                    * (-1 if backwards else 1),
                                ),
                            )
                            if amount:
                                groups[
                                    backwards, a, b, -amount if backwards else amount
                                ].add(c)
    rules = []
    for (reverse, a, b, dx), names in sorted(groups.items()):
        other = "[" + " ".join(sorted(names)) + "]"
        left, right = (other, a) if reverse else (a, other)
        rules.append(f"pos {left} {b}' <{dx} 0 0 0> {right};")
    add_features(
        f,
        "feature kern { lookup TrimBalance {\n"
        + "\n".join(rules)
        + "\n} TrimBalance; } kern;",
    )


def engine(f):
    buf = BytesIO()
    f.save(buf)
    return hb.Font(hb.Face(buf.getvalue()))


def gap_function(gs):
    @lru_cache(None)
    def rows(name):
        return profile(gs, name)

    @lru_cache(None)
    def clearance(a, b):
        left, right = rows(a), rows(b)
        return gs[a].width + min(
            (right[y][0] - left[y][1] for y in left.keys() & right.keys()), default=1000
        )

    return clearance


def measure_rooms(f, targets, stems):
    """Probe both ordinary donors and shared stems at exposed run edges."""
    h = engine(f)
    neighbors = stems + "._ "
    cases = [(a + n + b, 1) for n in targets for a, b in product(neighbors, repeat=2)]
    for a, b, c in product(targets, stems, targets):
        cases.extend(((a + b + c, 0), (a + b + c, 2)))
    stats = {}
    for loc in designspace(f)[0]:
        h.set_variations(loc)
        gap = gap_function(f.getGlyphSet(location=loc))
        for text, index in cases:
            for flags in ({}, {"kern": False}):
                run = shape(h, text, flags)
                for side in (0, 1):
                    i = index + side - 1
                    if not 0 <= i < len(run) - 1:
                        continue
                    left, right = run[i : i + 2]
                    key = (text[index], side, text[i + side])
                    value = gap(left[0], right[0]) + right[4] - left[4]
                    stats[key] = min(value, stats.get(key, value))
    return {k: round(v) for k, v in stats.items()}
