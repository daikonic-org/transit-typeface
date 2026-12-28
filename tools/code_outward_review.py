"""Test outward expansion into open run ends with the PlusFour review VFs."""

from argparse import ArgumentParser
from itertools import product
from pathlib import Path
from string import ascii_letters, digits

from code_texture_fit import STEMS, insert_texture_lookups
from code_unified_review import (
    INK,
    Canvas,
    HexColor,
    Pen,
    TTFont,
    add_features,
    designspace,
    engine,
    features,
    shape,
)


def projection(gs, n, leading, form="wide"):
    axis = 2 if leading else 0

    def edge(name):
        return gs[name]._getGlyphAndOffset()[0].coordinates.calcBounds()[axis]

    return round(edge(n) - edge(n + ".texture." + form))


def texture_slot(f):
    table = f["GSUB"].table
    start = len(table.LookupList.Lookup)
    (restore,) = [
        i
        for i in features(f, "GSUB")["ss04"].LookupListIndex
        if any(
            getattr(getattr(w, "ExtSubTable", w), "mapping", {}).get(
                "temp.route.m.blocked"
            )
            == "m"
            for w in table.LookupList.Lookup[i].SubTable
        )
    ]
    return table,start,restore


def expand(f, *, cap_m=False):
    table,start,restore=texture_slot(f)
    cmap = f.getBestCmap()
    inside = {cmap[ord(c)] for c in ascii_letters + digits if c not in STEMS}
    inside.update(n for n in f.getGlyphOrder() if n.partition(".texture.")[0] in inside)
    closed = set(f.getGlyphOrder()) - {cmap[c] for c in (32, 160) if c in cmap}
    locations = designspace(f)[0]
    # The outside diagonal of a final w clears low punctuation. Reuse
    # the open-end projection so its inner edge stays put at every width.
    w_closed = closed - {cmap[ord(c)] for c in ".,"}
    rules = [
        f"@WClosed=[{' '.join(sorted(w_closed))}];",
        f"@EdgeClosed=[{' '.join(sorted(closed))}];",
        f"@Body=[{' '.join(sorted(inside))}];",
    ]
    calls = []
    for leading in (False, True):

        def context(target, leading=leading):
            return target + " @Body" if leading else "@Body " + target

        def guard(target, letter, leading=leading, context=context):
            return (
                "@EdgeClosed " + context(target)
                if leading
                else context(target) + (" @WClosed" if letter == "w" else " @EdgeClosed")
            )

        for n in "mw":
            form = "middle" if cap_m and n == "m" else "wide"
            wide = n + ".texture." + form
            group = f"[{n} {n}.texture.middle]'"
            label = f"Open{n}{int(leading)}"
            rules.append(
                f"lookup {label} {{ignore sub {guard(group, n)}; sub {context(group)} by {wide};}} {label};"
            )
            values = []
            for loc in locations:
                if loc["XHGT"] != 506:
                    continue
                dx = projection(f.getGlyphSet(location=loc), n, leading, form)
                values.append(f"wght={int(loc['wght'])},wdth={int(loc['wdth'])}:{dx}")
            target = wide + "'"
            placed = target + " <(" + " ".join(values) + ") 0 0 0>"
            rules.append(
                f"lookup {label}Pos {{ignore pos {guard(target, n)}; pos {context(placed)};}} {label}Pos;"
            )
            calls.extend([f"lookup {label};", f"lookup {label}Pos;"])
    for tag in ("calt", "ss04"):
        rules.append(f"feature {tag} {{ {' '.join(calls)} }} {tag};")
    add_features(f, "\n".join(rules), variable=True)
    insert_texture_lookups(table, start, restore)


def line(pdf, gs, run, x, y, scale):
    pdf.setStrokeColor(HexColor("#c8d8d6"))
    pdf.setLineWidth(0.6)
    for name, _, advance, _, dx, dy in run:
        pdf.line(x, y - scale * 215, x, y + scale * 740)
        pdf.setFillColor(
            HexColor("#00756b" if name in ("m.texture.wide", "w.texture.wide") else INK)
        )
        pdf.saveState()
        pdf.translate(x + dx * scale, y + dy * scale)
        pdf.scale(scale, scale)
        path = pdf.beginPath()
        gs[name].draw(Pen(path, gs))
        pdf.drawPath(path, fill=1, stroke=0, fillMode=1)
        pdf.restoreState()
        x += advance * scale
    pdf.line(x, y - scale * 215, x, y + scale * 740)


def compare(before, after, pdf, punctuation=None, headings=None):
    faces = [engine(f) for f in (before, after)]
    samples = [
        ("maximum", 104, 604),
        ("window", 104, 481),
        ("maximum window", 53, 372),
        ("wow wow", 65, 269),
        ("slim  wi  win  trim", 37, 180),
        ("let maximum = window.width;", 26, 111),
        ("return maximum;", 26, 63),
    ]
    if punctuation:
        samples=punctuation
    for w, d, h in product(
        (400, 250, 300, 350, 500), (100, 94, 108), (506, 480, 540, 570)
    ):
        loc = {"wght": w, "wdth": d, "XHGT": h}
        for face in faces:
            face.set_variations(loc)
        gs = after.getGlyphSet(location=loc)
        style = "Italic" if after["post"].italicAngle else "Upright"
        pdf.setFillColor(HexColor(INK))
        pdf.setFont("Helvetica", 16)
        pdf.drawString(
            48,
            790,
            f"Transit Code   /   {style} {w}   /   Width {d}%   /   X-height {h}",
        )
        pdf.setFont("Helvetica", 13)
        pdf.drawString(
            735, 790, "Teal = full width     /     Vertical lines = cell boundaries"
        )
        pdf.setFont("Helvetica-Bold", 20)
        titles = headings or (("Outward expansion", "Punctuation fit") if punctuation else ("Previous trial", "Outward expansion"))
        for x, title in zip((48,658), titles, strict=True):
            pdf.drawString(x,739,title)
        for text, size, y in samples:
            a, b = (shape(face, text, {}) for face in faces)
            assert [r[1:4] for r in a] == [r[1:4] for r in b]
            for i, run in enumerate((a, b)):
                line(pdf, gs, run, 48 + i * 610, y, size / after["head"].unitsPerEm)
        for text in (
            "maximum",
            "window",
            "wow",
            "maximum ",
            "window ",
            " maximum window ",
        ):
            rows = shape(faces[1], text, {})
            for i, c in enumerate(text):
                if c in "mw" and (i + 1 == len(text) or text[i + 1] == " "):
                    assert rows[i][0] == c + ".texture.wide"
                    assert abs(rows[i][4] - projection(gs, c, False)) <= 1, (
                        text,
                        loc,
                        rows,
                    )
        for text in ("wi", "slim", "im", "xmx", "xwx", "(maximum)", "window;", "_wow_"):
            for flags in ({"calt": False}, {"ss04": True}, {}):
                if (text=="window;" or (punctuation and text=="(maximum)")) and not flags:
                    continue
                assert shape(faces[0], text, flags) == shape(faces[1], text, flags), (
                    text,
                    loc,
                )
        pdf.showPage()


def main(folder, out):
    out.mkdir(exist_ok=True, parents=True)
    pdf = Canvas(str(out / "Outward.pdf"), pagesize=(1220, 830))
    pdf.setTitle("Transit Code / Outward texture expansion")
    for name in ("DaikonicTransitCode-VF.ttf", "DaikonicTransitCode-Italic-VF.ttf"):
        with TTFont(folder / name) as f:
            expand(f)
            f.save(out / name)
        with TTFont(folder / name) as before, TTFont(out / name) as after:
            compare(before, after, pdf)
            print(name, flush=True)
    pdf.save()


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    main(args.folder, args.out)
