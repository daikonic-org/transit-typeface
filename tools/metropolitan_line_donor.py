"""Compile an editable Metropolitan Line donor from the two pinned upstreams."""

from argparse import ArgumentParser
from copy import deepcopy
from hashlib import file_digest
import json
from pathlib import Path
from subprocess import run
import sys

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from openstep_plist import dumps, loads

from font_feature_tools import expanded_variations
from sans_baseline_trial import clear_hints, install

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = ROOT / "upstream"
RECIPE = ROOT / "recipes/metropolitan-line-update.json"
MISSING = object()


def read_source(path, expected):
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Source checksum mismatch for {path}")
    return loads(path.read_text(), use_numbers=True)


def merge_value(base, cyreal, google, path):
    if google == base or google == cyreal:
        return cyreal
    if cyreal == base:
        return google
    if all(isinstance(value, dict) for value in (base, cyreal, google)):
        return merge_dict(base, cyreal, google, path)
    if path[-1] == "layers" and len(base) == len(cyreal) == len(google) == 1:
        indices = [layer[0]["layerId"] for layer in (base, cyreal, google)]
        if len(set(indices)) == 1:
            return [merge_dict(base[0], cyreal[0], google[0], (*path, indices[0]))]
    if path[-1] == "lastChange":
        return max(cyreal, google)
    if path == ("Lslash", "layers", "m001", "shapes"):
        # The same slash redraw, with Google's extra five units on the left of L.
        return google
    raise ValueError(f"Resolve upstream conflict at {'/'.join(path)}")


def merge_dict(base, cyreal, google, path):
    result = {}
    for key in dict.fromkeys((*cyreal, *google)):
        value = merge_value(base.get(key, MISSING), cyreal.get(key, MISSING),
                            google.get(key, MISSING), (*path, key))
        if value is not MISSING:
            result[key] = value
    return result


def glyph_map(source):
    return {glyph["glyphname"]: glyph for glyph in source["glyphs"]}


def tcaron_pairs(base, cyreal, google, widths):
    for right, value in google.items():
        if value == base.get(right, MISSING):
            continue
        # Convert to the next glyph's origin before combining the two spacing designs.
        google_origin = widths["google"] + value
        cyreal_origin = widths["cyreal"] + cyreal[right] if right in cyreal else google_origin
        cyreal[right] = max(google_origin, cyreal_origin) - widths["cyreal"]
    return cyreal


def merge_kerning(base, cyreal, google, widths, master):
    pairs = []
    for kern in (base, cyreal, google):
        table = kern.get("kerningLTR", {})[master].copy()
        pairs.append((table, table.pop("tcaron")))
    result = merge_dict(*(table for table, _ in pairs), ("kern", master))
    result["tcaron"] = tcaron_pairs(*(pair.copy() for _, pair in pairs), widths)
    return {master: result}


def merge_sources(base, cyreal, google):
    original, official, alternate = map(glyph_map, (base, cyreal, google))
    joined = merge_dict(original, official, alternate, ())
    source = cyreal.copy()
    source["glyphs"] = list(joined.values())
    for field in ("classes", "features", "featurePrefixes"):
        source[field] = merge_value(base[field], cyreal[field], google[field], (field,))
    master = cyreal["fontMaster"][0]["id"]
    widths = {key: glyphs["tcaron"]["layers"][0]["width"]
              for key, glyphs in (("cyreal", official), ("google", alternate))}
    source["kerningLTR"] = merge_kerning(base, cyreal, google, widths, master)
    original_properties, official_properties, alternate_properties = (
        {record["key"]: record for record in item["properties"]} for item in (base, cyreal, google)
    )
    source["properties"] = list(merge_dict(
        original_properties, official_properties, alternate_properties, ("properties",)
    ).values())
    return source


def compile_source(source, font):
    run([sys.executable, "-m", "fontmake", "-g", str(source), "-o", "ttf",
         "--production-names", "--output-path", str(font)], check=True)
    with TTFont(font, recalcTimestamp=False) as compiled:
        # Keep the pinned source date instead of the compiler's wall clock.
        compiled["head"].modified = compiled["head"].created
        compiled.save(font)


def outline_signature(glyph):
    if glyph.isComposite():
        return tuple(part.getComponentInfo() for part in glyph.components)
    if glyph.numberOfContours:
        return tuple(glyph.coordinates), tuple(glyph.endPtsOfContours), tuple(f & 1 for f in glyph.flags)
    return ()


def donor_changes(before, after):
    return [name for name in before.getGlyphOrder()
            if outline_signature(before["glyf"][name]) != outline_signature(after["glyf"][name])
            or before["hmtx"][name] != after["hmtx"][name]]


def replace_donor_outline(font, name, new, advance_change):
    previous = font["glyf"][name]
    existing = expanded_variations(font, name)
    if new.isComposite():
        for part in new.components:
            # Transit owns the parent advance and its variation.
            part.flags &= ~0x0200
        count = len(new.components)
    else:
        count = len(new.coordinates)
    keep_component_deltas = (
        new.isComposite() and previous.isComposite()
        and [part.glyphName for part in new.components] == [part.glyphName for part in previous.components]
    )
    variations = [
        TupleVariation(dict(support), coordinates if keep_component_deltas
                       else [(0, 0)] * count + coordinates[-4:])
        for support, coordinates in existing.items()
    ]
    clear_hints(new)
    advance, lsb = font["hmtx"][name]
    font["hmtx"][name] = advance + advance_change, lsb
    install(font, name, new, variations)


def rebase_sans(font, donor, inherited):
    """Refresh the Regular outlines before Sans constructs its weights and italics."""
    with TTFont(donor[0]) as before, TTFont(donor[1]) as after:
        inherited = set(inherited)
        updated, local = [], []
        for name in donor_changes(before, after):
            if name not in inherited:
                local.append(name)
                continue
            replacement = deepcopy(after["glyf"][name])
            advance = after["hmtx"][name][0] - before["hmtx"][name][0]
            replace_donor_outline(font, name, replacement, advance)
            updated.append(name)
        for tag, fields in (
            ("hhea", ("ascent", "descent", "lineGap")),
            ("OS/2", ("sTypoAscender", "sTypoDescender", "sTypoLineGap", "usWinAscent", "usWinDescent")),
        ):
            for field in fields:
                setattr(font[tag], field, getattr(after[tag], field))
    return {"inherited_updates": updated, "transit_specific_drawings": local}


def build_donor(output):
    output.mkdir(parents=True, exist_ok=True)
    recipe = json.loads(RECIPE.read_text())
    baseline = UPSTREAM / "MetropolitanLine.glyphs"
    base, cyreal, google = (
        read_source(UPSTREAM / settings["glyphs"], settings["glyphs_sha256"])
        for settings in (recipe["baseline"], recipe["cyreal"], recipe["googlefonts"])
    )
    merged = merge_sources(base, cyreal, google)
    source = output / "MetropolitanLine-1.004-Combined.glyphs"
    source.write_text(dumps(merged, indent="\t", sort_keys=False, unicode_escape=False) + "\n")

    previous = output / "MetropolitanLine-1.003-Reference.ttf"
    candidate = output / "MetropolitanLine-1.004-Combined.ttf"
    compile_source(baseline, previous)
    compile_source(source, candidate)
    with TTFont(previous) as before, TTFont(candidate) as after:
        assert before.getBestCmap() == after.getBestCmap()
        added = set(after.getGlyphOrder()) - set(before.getGlyphOrder())
        expected = set(glyph_map(google)) - set(glyph_map(base))
        assert len(added) == len(expected) == 40
        assert (after["hhea"].ascent, after["hhea"].descent) == (1000, -300)
        assert (after["OS/2"].usWinAscent, after["OS/2"].usWinDescent) == (1000, 300)

    (output / "donor.json").write_text(json.dumps({
        "sources": {key: recipe[key] for key in ("baseline", "cyreal", "googlefonts")},
        "added_stylistic_glyphs": sorted(added),
        "tcaron_pairs": merged["kerningLTR"][cyreal["fontMaster"][0]["id"]]["tcaron"],
    }, indent=2) + "\n")
    return previous, candidate


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    print(build_donor(parser.parse_args().output)[1])
