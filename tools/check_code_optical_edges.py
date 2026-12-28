"""Check the optical fit against the previous Code release at every master."""

from argparse import ArgumentParser
import json
from itertools import product
from pathlib import Path
from string import ascii_lowercase

from fontTools.ttLib import TTFont
import uharfbuzz as hb

from check_code_rebuild import RECIPE_PATH, shape
from code_optical_edges import measured_classes
from feature_routing import features
from code_texture_fit import CLEARANCE
from code_trim_spacing import gap_function
from system_italic import designspace
from upright_g import ACCENTS, ALTERNATE, SINGLE_STOREY


def check_classes(font):
    """Read the active class matrices back from the compiled GPOS table."""
    groups = measured_classes(font, json.loads(RECIPE_PATH.read_text())["alphabet_review"])
    print({k: v for k, v in groups.items() if k != "WidthMovable"})
    bases = {frozenset(v) for k, v in groups.items() if v and k != "WidthMovable"}
    assert sorted(c for group in bases for c in group) == list(ascii_lowercase)
    expected = {(a, b) for a, b in product(bases, repeat=2) if a != b}
    matrices = []
    for index in features(font, "GPOS")["kern"].LookupListIndex:
        lookup = font["GPOS"].table.LookupList.Lookup[index]
        rules = set()
        for wrapped in lookup.SubTable:
            sub = getattr(wrapped, "ExtSubTable", wrapped)
            if not hasattr(sub, "InputCoverage") or len(sub.BacktrackCoverage) != 1 or len(sub.LookAheadCoverage) != 1:
                break
            left, right = sub.BacktrackCoverage[0], sub.LookAheadCoverage[0]
            rules.add(tuple(frozenset(c.glyphs).intersection(ascii_lowercase) for c in (left, right)))
        else:
            if rules == expected:
                matrices.append(index)
    assert len(matrices) == 2, matrices


def check(reference, candidate):
    before, after = (hb.Font(hb.Face(p.read_bytes())) for p in (reference, candidate))
    font = TTFont(candidate)
    check_classes(font)
    with TTFont(reference) as old:
        revised_forms = "ss03" in features(font, "GSUB") and "ss03" not in features(old, "GSUB")
        if revised_forms:
            extra = []
            if SINGLE_STOREY in features(font, "GSUB"):
                extra = [ALTERNATE, *(c + ".singleStorey" for c in ACCENTS)]
                extra.extend(n + ".ss01" for n in old.getGlyphOrder()
                             if old["glyf"][n].isComposite() and len(old["glyf"][n].components) == 2
                             and old["glyf"][n].components[0].glyphName == "a")
            # Separate stroke components are appended by the width pass.
            strokes = [n for n in font.getGlyphOrder() if ".stroke" in n and n not in old.getGlyphOrder()]
            # Code's Unicode-only fallbacks use two normal cells and no joined f.
            aliases = {"fi": "uniFB01", "fl": "uniFB02"} if "uniFB01" in font["glyf"] else {}
            retired = {"f.joined"} if aliases else set()
            retained = [n for n in old.getGlyphOrder() if n not in retired]
            assert [aliases.get(n, n) for n in retained] + extra + strokes == font.getGlyphOrder()
            for stroke in strokes:
                parent = stroke.split(".stroke")[0]
                assert stroke in font["glyf"][parent].getComponentNames(font["glyf"]), stroke
            assert {cp: aliases.get(n, n) for cp, n in old.getBestCmap().items()} == font.getBestCmap()
            assert set(features(old, "GSUB")) - {"ss10"} == set(features(font, "GSUB")) - {"ss03", SINGLE_STOREY}
            changed = {"dotlessi", "uni0237", "dotlessi.trim", "uni0237.trim"}
            if font["post"].italicAngle:
                changed.add("g")
            for name in retained:
                if name in aliases:
                    fallback = aliases[name]
                    assert font["glyf"][fallback].getComponentNames(font["glyf"]) == list(name)
                    assert font["hmtx"][fallback][0] == sum(font["hmtx"][c][0] for c in name)
                    continue
                assert old["hmtx"][name][0] == font["hmtx"][name][0], name
                if not strokes and name not in changed:
                    assert old["gvar"].variations[name] == font["gvar"].variations[name], name
                    a, b = old["glyf"][name], font["glyf"][name]
                    if a.isComposite():
                        assert a.components == b.components, name
                    elif a.numberOfContours:
                        assert a.coordinates == b.coordinates and a.flags == b.flags, name
        else:
            for tag in ("glyf", "gvar", "hmtx", "GSUB", "HVAR"):
                assert font.getTableData(tag) == old.getTableData(tag), tag

    # Separate runs keep both boundaries real. Check every overlapping triplet,
    # then probe internal pairs with identifier characters on each side.
    cases = ["".join(s) for n in (2, 3) for s in product(ascii_lowercase, repeat=n)]
    cases += ["_" + pair + "_" for pair in cases if len(pair) == 2]
    cases += ["snake", "snake_case", "snakes", "string", "const", "slim", "WIDTH", "IWI"]
    tightened = {}
    for text in cases:
        # Texture clearance is regenerated for the longer hooks. Isolate
        # optical positioning there and exercise texture in check_code_texture.
        flags = {"ss04": True} if revised_forms and any(c in text for c in "ij") and any(c in text for c in "mwMW") else {}
        original, revised = (shape(h, text, flags) for h in (before, after))
        assert len(original) == len(revised), text
        for a, b in zip(original, revised):
            assert a[:4] == b[:4] and a[5:] == b[5:], text
        if original == revised:
            continue
        disabled = dict(flags, kern=False)
        assert shape(before, text, disabled) == shape(after, text, disabled), text
        for i, (a, b) in enumerate(zip(revised, revised[1:])):
            shift = b[4] - a[4]
            if shift < original[i + 1][4] - original[i][4]:
                key = a[0], b[0]
                tightened[key] = min(shift, tightened.get(key, shift))

    locations = designspace(font)[0]
    worst = (float("inf"),)
    for loc in locations:
        gap = gap_function(font.getGlyphSet(location=loc))
        for pair, shift in tightened.items():
            clearance = gap(*pair) + shift
            if clearance < worst[0]:
                worst = clearance, pair, loc
        for h in (before, after):
            h.set_variations(loc)
        for text in ("snake", "snake_case", "string", "const", "slim", "WIDTH", "IWI"):
            old_run, new_run = (shape(h, text, {}) for h in (before, after))
            assert [r[2] for r in new_run] == [r[2] for r in old_run], (text, loc)
            if text.startswith("snake"):
                # At the boundary only e moves. An underscore continues the
                # identifier, so the same correction is shared by k and e.
                k, e = (new_run[i][4] - old_run[i][4] for i in (3, 4))
                assert e - k <= -20, (text, loc)
                assert new_run[2][4] - new_run[1][4] < old_run[2][4] - old_run[1][4]
                assert new_run[0][4] > 0
            elif text in ("slim", "WIDTH", "IWI"):
                assert [r[0] for r in new_run] == [r[0] for r in old_run]
            else:
                # Both letters can move after reclassification. Check the
                # resulting gap, including the variable placement deltas.
                i = text.index("st")
                previous = old_run[i + 1][4] - old_run[i][4]
                current = new_run[i + 1][4] - new_run[i][4]
                assert abs(current - previous) <= 4, (text, loc, previous, current)
    print(candidate, len(cases), "cases,", len(locations), "masters, smallest tightened gap", worst)
    assert worst[0] >= CLEARANCE, worst


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("fonts", nargs="+", type=Path)
    args = parser.parse_args()
    for path in args.fonts:
        check(args.reference / path.name, path)
