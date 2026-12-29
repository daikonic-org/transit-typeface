"""Derive Code texture drawings and route the original W and texture switches."""

from collections import defaultdict
from copy import deepcopy
from math import radians, tan

from code_receiver_texture import inherited_positions, widen_m
from code_trim_spacing import balance, engine, measure_rooms
from font_feature_tools import (
    add_features,
    append_glyph,
    expanded_variations,
    label_stylistic_set,
    layout_lookup_records,
)
from fontTools.misc.roundTools import otRound
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from sans_baseline_trial import build_variations, install
from system_italic import designspace

RECEIVERS = "MWmw"
STEMS = "Iijl"
CLEARANCE = 12


def donor(sans, config, n, weight):

    def get(w):
        return (
            sans.getGlyphSet(location={"wght": w})[n]
            ._getGlyphAndOffset()[0]
            .coordinates
        )

    weights = config["weights"]
    if weight == 250:
        w = weights["350"] - 2 * (weights["400"] - weights["350"])
    else:
        w = weights[str(int(weight))]
    a = get(max(300, w))
    if w < 300:
        a = [(x + (x - u) * (300 - w) / 50, y) for (x, y), (u, v) in zip(a, get(350))]
    xs = [x for x, y in a]
    k = config["lowercase_x_scale"] if n.islower() else 1
    return [(x - (min(xs) + max(xs)) / 2) * k for x in xs]


def native(width, pp, l, italic):
    ratio = l["wdth"] / 100
    shear = tan(radians(9)) * ratio if italic else 0
    xs = [x - y * shear for x, y in pp]
    mid = (max(xs) + min(xs)) / 2
    return GlyphCoordinates(
        (otRound(mid + v * ratio + shear * y), otRound(y))
        for v, (x, y) in zip(width, pp, strict=True)
    )


def m_expansion(points, location, xs):
    """Expand the two spaces, retaining the already varied strokes and slant."""
    ratio = location["wdth"] / 100
    shear = (points[1][0] - points[0][0]) / (points[1][1] - points[0][1])
    neutral = [(x - y * shear, y) for x, y in points]
    edges = [x for x, y in neutral if y == 0]
    if xs:
        gain = otRound(((max(xs) - min(xs)) * ratio - (max(edges) - min(edges))) / 2)
    else:
        gain = otRound(20 * ratio)
    dx = [
        otRound(new - old)
        for (old, y), (new, _) in zip(neutral, widen_m(neutral, gain), strict=True)
    ]
    # Carry each straight stem edge intact up to its first shoulder point.
    for i, (_, y) in enumerate(points):
        if y == 0:
            for j in ((i - 1) % len(points), (i + 1) % len(points)):
                if points[j][1] > 0:
                    dx[j] = dx[i]
    return [(x, 0) for x in dx]


def pts(gs, n):
    return gs[n]._getGlyphAndOffset()[0].coordinates


def trim(gs, n, italic, scale):
    pp = pts(gs, n)
    shear = tan(radians(9)) * scale if italic else 0
    xs = [x - shear * y for x, y in pp]
    lo, hi = min(xs), max(xs)
    cut = (
        min(xs[2] - xs[1], xs[6] - xs[8]) * 0.36
        if n == "I"
        else (58 if n == "dotlessi" else 38) * 0.75 * scale
    )

    def adjust(i, x):
        if n == "I":
            return cut if i in (0, 1, 4, 5) else -cut if i in (6, 7, 10, 11) else 0
        # Move paired end points together, fading toward the straight stem.
        if n == "dotlessi" and not italic:
            if i in (0, 1):
                return cut
            if i in (24, 25):
                return -cut
            return cut * max(0, min(1, (xs[2] - x) / (xs[2] - xs[10])))
        if n == "uni0237":
            if i in (8, 9, 32, 33):
                return cut
            return cut * max(0, min(1, (xs[0] - x) / (xs[0] - lo)))
        if n == "l":
            if i in (8, 9):
                return cut
            if i in (28, 29):
                return -cut
            return cut * (
                max(0, (xs[0] - x) / (xs[0] - lo))
                - max(0, (x - xs[21]) / (hi - xs[21]))
            )
        return cut * (
            max(0, 1 - (x - lo) / (100 * scale)) - max(0, 1 - (hi - x) / (145 * scale))
        )

    return GlyphCoordinates(
        (otRound(x + adjust(i, xs[i])), otRound(y)) for i, (x, y) in enumerate(pp)
    )


W_FORMS = ("W", "W.texture.middle", "W.texture.wide")


def band(n, i):
    """Translate the two outer stroke groups without widening the center."""
    if n in "Ww":
        left, right = (0, 1, 2, 3, 12), (6, 7, 8, 9, 10)
    elif n == "M":
        left, right = (0, 1, 2, 10, 11), (4, 5, 6, 7, 8)
    else:
        raise ValueError(n)
    return -1 if i in left else 1 if i in right else 0


def low_center(upper, actual, base):
    w = pts(upper, "W")
    alt = pts(upper, "W.ss03")
    slant = pts(actual, "W")
    tex = pts(upper, base)
    slope = (slant[1][0] - w[1][0] - slant[0][0] + w[0][0]) / w[1][1]
    extra = pts(upper, "W.texture.middle")[8][0] - w[8][0]
    result = []
    for j, (x, y) in enumerate(alt):
        sign = band("W", j)
        x += slant[0][0] - w[0][0] + slope * y + tex[j][0] - w[j][0] + sign * extra
        result.append((otRound(x), otRound(y)))
    return GlyphCoordinates(result)


def hook_geometry(xs, name, italic):
    if name == "uni0237":
        hook, tip, target, stem = range(2, 20), 8, xs[32], xs[2]
    elif italic:
        # The italic foot only projects to the right. Reflect its reach
        # across the stem to recover the missing left terminal.
        hook, tip, target, stem = (*range(33), *range(47, len(xs))), 9, xs[35] + xs[44] - xs[38], xs[35]
    else:
        hook, tip, target, stem = range(4, 22), 10, xs[0], xs[4]
    return hook, tip, target, stem


def align_hook(gs, name, italic, width):
    """Extend the terminal and tighten the turn in unslanted coordinates."""
    points = pts(gs, name)
    shear = tan(radians(9)) * width / 100 if italic else 0
    xs = [x - shear * y for x, y in points]
    hook, tip, target, stem = hook_geometry(xs, name, italic)
    result = GlyphCoordinates(points)
    for i in hook:
        t = min(1, max(0, (stem - xs[i]) / (stem - xs[tip])))
        # Keep the tangent at the stem and bring the bend a little closer
        # to it. The extra reach goes into the near-horizontal terminal.
        shift = (target - xs[tip]) * t ** 3 + (stem - xs[tip]) * .3 * t * (1 - t)
        result[i] = otRound(points[i][0] + shift), points[i][1]
    return result


def apply_texture(f, upright, sans, config, *, measured_spacing=False, revised_forms=True):
    old = deepcopy(f)
    locs, model, d = designspace(f)
    masters = [
        (upright.getGlyphSet(location=l), old.getGlyphSet(location=l)) for l in locs
    ]
    aliases = defaultdict(list)
    restore = {}

    def copy(base, new, g=None, vs=None):
        append_glyph(
            f,
            new,
            deepcopy(old["glyf"][base]) if g is None else g,
            deepcopy(old["gvar"].variations[base]) if vs is None else vs,
            old["hmtx"][base][0],
            base,
        )
        aliases[base].append(new)

    for base in W_FORMS:
        original = base + ".original"
        copy(base, original)
        restore[base] = original
    for name in old.getGlyphOrder():
        g = old["glyf"][name]
        if g.isComposite() and any(c.glyphName == "W" for c in g.components):
            g = deepcopy(g)
            for c in g.components:
                if c.glyphName == "W":
                    c.glyphName = restore["W"]
            copy(name, name + ".original", g)
            restore[name] = name + ".original"
    for base in W_FORMS:
        points = [low_center(u, v, base) for u, v in masters]
        g = deepcopy(old["glyf"][base])
        g.coordinates = points[d]
        vs = build_variations(model, points, expanded_variations(old, base))
        install(f, base, g, vs)
    for n in f.getGlyphOrder():
        g = f["glyf"][n]
        if g.isComposite():
            g.recalcBounds(f["glyf"])
            f["hmtx"][n] = f["hmtx"][n][0], getattr(g, "xMin", 0)
    alt = [f.getGlyphSet(location=l) for l in locs]

    def widths(n, l):
        return donor(sans, config, n, l.get("wght", f["OS/2"].usWeightClass))

    def make(n, target, points):
        g = deepcopy(f["glyf"][n])
        g.coordinates = points[d]
        vs = build_variations(model, points, expanded_variations(f, n))
        if target in f["glyf"]:
            install(f, target, g, vs)
        else:
            copy(n, target, g, vs)

    if revised_forms:
        for n in ("dotlessi", "uni0237"):
            make(n, n, [align_hook(gs, n, bool(f["post"].italicAngle), loc["wdth"])
                        for gs, loc in zip(alt, locs, strict=True)])
        from code_outlines import component_users, refresh_bounds
        for name in component_users(f, {"dotlessi", "uni0237"}):
            refresh_bounds(f, name)
        alt = [f.getGlyphSet(location=l) for l in locs]

    for n in ("I", "dotlessi", "uni0237", "l"):
        make(
            n,
            n + ".trim",
            [
                trim(gs, n, f["post"].italicAngle != 0, l["wdth"] / 100)
                for gs, l in zip(alt, locs)
            ],
        )
    for n in "ij":
        g = deepcopy(f["glyf"][n])
        g.components[0].glyphName += ".trim"
        copy(n, n + ".trim", g)
    for n in RECEIVERS:
        for mode in ("middle", "wide"):
            if n == "m":
                target = n + ".texture." + mode
                offsets = [
                    m_expansion(pts(gs, n), l, widths(n, l) if mode == "wide" else None)
                    for gs, l in zip(alt, locs)
                ]
                g = deepcopy(f["glyf"][n])
                for i, (dx, _) in enumerate(offsets[d]):
                    x, y = g.coordinates[i]
                    g.coordinates[i] = (x + dx, y)
                # Resolve omitted deltas on the original outline before moving its points.
                vs = deepcopy(f["gvar"].variations[n])
                coords, controls = f["glyf"]._getCoordinatesAndControls(
                    n, f["hmtx"].metrics
                )
                for variation in vs:
                    if None in variation.coordinates:
                        variation.calcInferredDeltas(coords, controls.endPts)
                        variation.coordinates = [
                            (otRound(x), otRound(y)) for x, y in variation.coordinates
                        ]
                vs += build_variations(model, offsets)
                if target in f["glyf"]:
                    install(f, target, g, vs)
                else:
                    copy(n, target, g, vs)
                continue
            points = []
            for gs, l in zip(alt, locs):
                pp = pts(gs, n)
                if mode == "wide" and n != "W":
                    points.append(
                        native(widths(n, l), pp, l, bool(f["post"].italicAngle))
                    )
                    continue

                size = (50 if mode == "wide" else 20) * l["wdth"] / 100
                points.append(
                    GlyphCoordinates(
                        (otRound(x + size * band(n, i)), otRound(y))
                        for i, (x, y) in enumerate(pp)
                    )
                )
            target = n + ".texture." + mode
            make(n, target, points)

    if measured_spacing:
        from code_optical_edges import refresh_classes

        refresh_classes(f, config)
    inherited_positions(f, aliases)

    probe = deepcopy(f)
    w_tag = "ss03" if revised_forms else "ss10"
    route(probe, restore, None, w_tag)
    rooms = measure_rooms(probe, RECEIVERS, STEMS)
    route(f, restore, rooms, w_tag)
    label_stylistic_set(f, w_tag, "Original high-center W")
    balance(f, engine(f), RECEIVERS, STEMS)


def insert_texture_lookups(table, start, insert):
    """Run newly appended rules while disabled texture forms are still masked."""
    end = len(table.LookupList.Lookup)
    indices = list(range(start))
    indices[insert:insert] = range(start, end)
    perm = {old: new for new, old in enumerate(indices)}
    ll = table.LookupList
    ll.Lookup = [ll.Lookup[i] for i in indices]
    for r in layout_lookup_records(ll):
        r.LookupListIndex = perm[r.LookupListIndex]
    for entry in table.FeatureList.FeatureRecord:
        feature = entry.Feature
        feature.LookupListIndex = sorted(perm[i] for i in feature.LookupListIndex)


def route(f, restore, rooms, w_tag):
    table = f["GSUB"].table
    flags = {r.FeatureTag: r.Feature for r in table.FeatureList.FeatureRecord}
    insert = flags["ss04"].LookupListIndex[-1]
    if "temp.route.m.pending" not in f["glyf"]:
        from fontTools.ttLib.tables._g_l_y_f import Glyph

        for lower in "mw":
            for state in ["blocked", "pending"]:
                append_glyph(
                    f,
                    f"temp.route.{lower}.{state}",
                    Glyph(),
                    [],
                    f["hmtx"][lower][0],
                    lower,
                )
        for lookup in table.LookupList.Lookup:
            for t in lookup.SubTable:
                mp = getattr(t, "mapping", {})
                for source, target in list(mp.items()):
                    if "temp.route.M." in source or "temp.route.M." in target:
                        for lower in "mw":
                            mp[source.replace("M", lower)] = target.replace("M", lower)
    start = len(table.LookupList.Lookup)
    marks = " ".join(
        n for n, k in f["GDEF"].table.GlyphClassDef.classDefs.items() if k == 3
    )
    rules = []
    stems = " ".join(STEMS)
    trimmed = " ".join(n + ".trim" for n in STEMS)

    def safe(letter, k):
        if rooms is None:
            return "@room"
        return (
            "["
            + " ".join(
                f.getBestCmap()[ord(c)]
                for c in STEMS + "._ "
                if rooms[letter, k, c] >= CLEARANCE
            )
            + "]"
        )

    for n in RECEIVERS:
        names = " ".join(
            a for a in [n, n + ".texture.middle", n + ".texture.wide"] if a in f["glyf"]
        )
        rules.append(f"""ignore sub @marks [{names}]', [{names}]' @marks, [{names}]' @stems @marks;
        sub {safe(n, 0)} [{names}]' {safe(n, 1)} by {n}.texture.wide;
        sub underscore [{names}]' by {n};
        sub [{names}]' underscore by {n};
        sub @stems [{names}]' by {n}.texture.middle;
        sub [{names}]' @stems by {n}.texture.middle;
        sub @low [{names}]' by {n}.texture.middle;
        sub [{names}]' @low by {n}.texture.middle;
        sub {n}.texture.wide' by {n}.texture.middle;""")
    receivers = " ".join(
        n + ".texture." + m for n in RECEIVERS for m in ("middle", "wide")
    )
    # A negative guard matches both an actual run edge and an explicit
    # open boundary. Never assume a missing character is a space glyph.
    closed = " ".join(n for n in f.getGlyphOrder() if n not in ("space", "period"))
    edges = []
    positions = []
    for side in range(2):

        def context(stem, target):
            return f"{stem} {target}" if side == 0 else f"{target} {stem}"

        guards = []
        promote = []
        for n in RECEIVERS:
            name = f"{n}.texture.wide"
            match = context("@stems", f"[{n} {n}.texture.middle {name}]'")
            blocked = f"{match} @closed" if side == 0 else f"@closed {match}"
            guards.append(f"ignore sub {blocked};")
            promote.append(f"sub {match} by {name};")
            if rooms is None:
                continue
            if w_tag == "ss03" and name in restore:
                name = f"[{name} {restore[name]}]"
            for c in STEMS:
                # Move only as far as needed for the worst master. The opposite
                # side is open, so no extra drawing or advance is needed.
                shift = max(0, CLEARANCE + 1 - rooms[n, side, c])
                if shift:
                    dx = shift if side == 0 else -shift
                    pair = context(c + ".trim", f"{name}'")
                    blocked = f"{pair} @closed" if side == 0 else f"@closed {pair}"
                    placed = context(c + ".trim", f"{name}' <{dx} 0 0 0>")
                    positions.append(f"ignore pos {blocked}; pos {placed};")
        edges.append(
            f"lookup Edge{side} {{ {' '.join(guards + promote)} }} Edge{side};"
        )
    # Run the expansions while disabled receivers are still masked.
    add_features(
        f,
        f"""@marks=[{marks}]; @stems=[{stems}]; @low=[period underscore space]; @room=[@stems @low];
    @closed=[{closed}]; lookup Room {{ {" ".join(rules)} }} Room; {" ".join(edges)}
    feature calt {{lookup Room; lookup Edge0; lookup Edge1;}} calt;
    feature ss04 {{lookup Room; lookup Edge0; lookup Edge1;}} ss04;
    """,
    )
    insert_texture_lookups(table, start, insert)
    add_features(
        f,
        f"feature {w_tag} {{"
        + " ".join(f"sub {a} by {b};" for a, b in restore.items())
        + f"}} {w_tag};",
    )
    ones = " ".join(n + ".texture.middle" for n in RECEIVERS)
    if w_tag == "ss03":
        # The W substitution runs before Crop and Place. Include the
        # substituted texture forms in the same receiver classes.
        receivers += " " + " ".join(restore[n] for n in W_FORMS[1:])
        ones += " " + restore["W.texture.middle"]
    add_features(
        f,
        f"""@trimmed=[{trimmed}];
    @stems=[{stems}]; @rec=[{receivers}]; @one=[{ones}];
    lookup Crop {{sub @rec @stems' by @trimmed; sub @stems' @rec by @trimmed;}} Crop;
    lookup Place {{ignore pos @trimmed @one' @trimmed; pos @trimmed @one' <-20 0 0 0>; pos @one' <20 0 0 0> @trimmed;}} Place;
    feature calt {{lookup Crop;lookup Place;}} calt;
    feature ss04 {{lookup Crop;lookup Place;}} ss04;""",
    )

    if positions:
        add_features(
            f,
            f"""@closed=[{closed}];
        lookup EdgePlace {{ {" ".join(positions)} }} EdgePlace;
        feature calt {{lookup EdgePlace;}} calt;
        feature ss04 {{lookup EdgePlace;}} ss04;""",
        )
    if f["post"].italicAngle:
        add_features(f, "feature kern {pos underscore m' <28 0 0 0>;} kern;")
