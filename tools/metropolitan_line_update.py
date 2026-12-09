"""Build and verify Transit review fonts from the combined Metropolitan Line 1.004 donor."""

from argparse import ArgumentParser
from collections import defaultdict
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
import unicodedata

from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
import uharfbuzz as hb

from check_code_rebuild import shape
from code_weight_width_trial import sanitize
from font_feature_tools import (
    add_features, append_glyph, feature_subtables, inherit_pair_positioning, master_locations,
    sync_variable_advances,
)
from kern_clearance import repair_kerning
from metropolitan_line_donor import RECIPE, build_donor
from metropolitan_line_rebase import STYLES, face_name, kern_updates, project_rebuild, rebuild_families
from sans_baseline_trial import build_variations, clear_hints, components
from sans_complete_rebuild import box_center
from specimens import DATA, ROOT
from system_accents import bounds
from system_italic import designspace
from system_metrics import set_advances


LANGUAGES = "languagesystem DFLT dflt; languagesystem latn dflt;"
UPSTREAM_NOTICE = "Copyright 2026 The Metropolitan Line Project Authors (https://github.com/googlefonts/metropolitan-line)"


def accented_alternate(font, rule, masters, model, default):
    body = rule["body"]
    source = rule["source"]
    original = font["glyf"][source].components[0].glyphName
    original_glyph = font["glyf"][original]
    same_body = original_glyph.isComposite() and [part.glyphName for part in original_glyph.components] == [body]
    positions = []
    for master in masters:
        glyph = master[source]._getGlyphInstance()
        first, mark = glyph.components
        factor = master[body].width / rule["donor_width"] if not same_body else 0
        dx, dy = rule["mark_delta"]
        shift_x = dx * factor
        if rule.get("center_on_body"):
            shift_x += box_center(bounds(master, body), 0) - box_center(bounds(master, original), 0)
        positions.append([(first.x, first.y), (otRound(mark.x + shift_x), otRound(mark.y + dy * factor))])
    mark = font["glyf"][source].components[1].glyphName
    glyph = components(list(zip((body, mark), positions[default], strict=True)))
    append_glyph(font, rule["target"], glyph, build_variations(model, positions), font["hmtx"][body][0], body)
    original_mark = font["glyf"][source].components[1]
    x, y = positions[default][1]
    return x - original_mark.x, y - original_mark.y


def barred_alternate(font, rule, masters, model, default):
    # Upstream widens H by moving the right stem and the rail's right end together.
    body = rule["body"]
    source = rule["source"]
    glyph = deepcopy(font["glyf"][source])
    right_half = [x > font["hmtx"][source][0] / 2 for x, _ in glyph.coordinates]
    coordinates = []
    for master in masters:
        extra = master[body].width - master["H"].width
        points = master[source]._getGlyphInstance().coordinates
        coordinates.append(GlyphCoordinates((otRound(x + extra * right), y)
                                            for (x, y), right in zip(points, right_half, strict=True)))
    glyph.coordinates = coordinates[default]
    clear_hints(glyph)
    append_glyph(font, rule["target"], glyph, build_variations(model, coordinates), font["hmtx"][body][0], body)
    return otRound((masters[default][body].width - masters[default]["H"].width) / 2), 0


def inherit_mark_anchors(font, aliases):
    for lookup in font["GPOS"].table.LookupList.Lookup:
        for wrapped in lookup.SubTable:
            table = getattr(wrapped, "ExtSubTable", wrapped)
            if not hasattr(table, "BaseArray"):
                continue
            records = dict(zip(table.BaseCoverage.glyphs, table.BaseArray.BaseRecord, strict=True))
            for source, target, (dx, dy) in aliases:
                if source in records:
                    record = deepcopy(records[source])
                    for anchor in record.BaseAnchor:
                        if anchor is not None:
                            anchor.XCoordinate += dx
                            anchor.YCoordinate += dy
                    records[target] = record
            names = sorted(records, key=font.getGlyphID)
            table.BaseCoverage.glyphs = names
            table.BaseArray.BaseRecord = [records[name] for name in names]
            table.BaseArray.BaseCount = len(names)


def add_alternates(font, rules, masters, model, default, *, include_aalt=True):
    mapping = defaultdict(list)
    kern_aliases = defaultdict(list)
    mark_aliases = []
    alternate_access = defaultdict(list)
    current = defaultdict(dict)
    for tag, table in feature_subtables(font):
        if not (tag.startswith("ss") or tag in {"salt", "cv01", "aalt"}):
            continue
        for name, target in getattr(table, "mapping", {}).items():
            if isinstance(target, str):
                current[tag].setdefault(name, set()).add(target)
        for name, targets in getattr(table, "alternates", {}).items():
            current[tag].setdefault(name, set()).update(targets)
    replacing = any(rule["target"] in font["glyf"] for rule in rules)
    for rule in rules:
        tag, source, target, body = (rule[key] for key in ("feature", "source", "target", "body"))
        build = barred_alternate if rule.get("method") == "bar" else accented_alternate
        mark_aliases.append((source, target, build(font, rule, masters, model, default)))
        if target not in current[tag].get(source, ()):
            mapping[tag].append((source, target))
        for tag in ("salt", "cv01"):
            if any(body in values for values in current[tag].values()) and target not in current[tag].get(source, ()):
                mapping[tag].append((source, target))
        kern_aliases[body].append(target)
        if include_aalt and target not in current["aalt"].get(source, ()):
            alternate_access[source].append(target)
    sync_variable_advances(font, [rule["target"] for rule in rules])
    inherit_pair_positioning(font, kern_aliases, replace=replacing)
    inherit_mark_anchors(font, mark_aliases)
    fea = [LANGUAGES]
    for tag, entries in mapping.items():
        subs = " ".join(f"sub {source} by {target};" for source, target in entries)
        fea.append(f"feature {tag} {{ {subs} }} {tag};")
    alternates = " ".join(f"sub {source} from [{' '.join(targets)}];" for source, targets in alternate_access.items())
    if alternates:
        fea.append(f"feature aalt {{ {alternates} }} aalt;")
    if len(fea) > 1:
        add_features(font, "\n".join(fea))


def match_miniature_fives(font):
    cmap = font.getBestCmap()
    upper, lower = (cmap[ord(letter)] for letter in "⁵₅")
    glyphs = font.getGlyphSet()
    upper_left, upper_bottom, _, _ = bounds(glyphs, upper)
    lower_left, lower_bottom, _, _ = bounds(glyphs, lower)
    proportional = font["name"].getDebugName(16) != "Daikonic Transit Code"
    offset = (otRound(upper_left - lower_left) if proportional else 0, otRound(upper_bottom - lower_bottom))
    append_glyph(font, upper, components([(lower, offset)]), [], font["hmtx"][lower][0], lower)
    sync_variable_advances(font, [upper])


def apply_update(font, family, recipe, before, after, donor_kerning, reference):
    report = project_rebuild(font, before, after, family)
    match_miniature_fives(font)
    if family == "code":
        return report
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=location) for location in locations]
    tcaron = font.getBestCmap()[ord("ť")]
    # The widest master can put the mark past the expanded Regular advance.
    widths = [max(otRound(glyphs[tcaron].width), otRound(bounds(glyphs, tcaron)[2] + .5)) for glyphs in masters]
    set_advances(font, {tcaron: widths}, model)
    pairs = [(left, right, delta) for left, right, delta in donor_kerning
             if left in font["glyf"] and right in font["glyf"]]
    if pairs:
        feature = " ".join(f"pos {left} {right} {delta};" for left, right, delta in pairs)
        add_features(font, f"{LANGUAGES} feature kern {{ {feature} }} kern;")
    font["hhea"].ascent = font["OS/2"].usWinAscent = max(font["hhea"].ascent, after["hhea"].ascent, 1000)
    font["hhea"].descent = min(font["hhea"].descent, after["hhea"].descent, -300)
    font["OS/2"].usWinDescent = -font["hhea"].descent
    font["OS/2"].sTypoAscender, font["OS/2"].sTypoDescender = 1000, -300
    changed = set(report["updated_outlines_or_metrics"]) | {tcaron}
    changed.update(left for left, _, _ in pairs)
    report["kern"] = repair_kerning(font, locations=master_locations(font)[1], involving=changed, reference=reference)
    # The alternate inherits the repaired kerning of its plain body.
    add_alternates(font, recipe["accented_alternates"], masters, model, default)
    report["donor_pair_updates"] = len(pairs)
    return report


def verify(source, path, family, recipe=None):
    if recipe is None:
        recipe = json.loads(RECIPE.read_text())
    sanitize(path)
    before, after = (hb.Font(hb.Face(file.read_bytes())) for file in (source, path))
    with TTFont(source) as original, TTFont(path) as candidate:
        axis_values = [(axis.minValue, axis.defaultValue, axis.maxValue) for axis in candidate["fvar"].axes]
        tags = [axis.axisTag for axis in candidate["fvar"].axes]
        cmap = candidate.getBestCmap()
        assert cmap == original.getBestCmap()
        codepoints = {name: chr(cp) for cp, name in cmap.items()}
        assert candidate.getGlyphOrder()[:len(original.getGlyphOrder())] == original.getGlyphOrder()
        if family == "code":
            for tag in ("GSUB", "GPOS"):
                assert candidate.getTableData(tag) == original.getTableData(tag), (path, tag)
        span = ("Junction • Press Ctrl+F", "3/8 ⅜ 14‰", "fn trim<'a>(x: &'a str) -> Vec<&'a str>")
        for values in product(*axis_values):
            location = dict(zip(tags, values, strict=True))
            before.set_variations(location)
            after.set_variations(location)
            old, new = (font.getGlyphSet(location=location) for font in (original, candidate))
            for sample in span:
                rows = [shape(engine, sample, {}) for engine in (before, after)]
                if family == "code":
                    assert rows[0] == rows[1], (path, location, sample)
                else:
                    assert [row[:2] for row in rows[0]] == [row[:2] for row in rows[1]], (path, location, sample)
            for sample in ("5/8", "⅝", "123/345"):
                assert shape(before, sample, {"frac": True}) == shape(after, sample, {"frac": True}), (
                    path, location, sample,
                )
            upper, lower = (cmap[ord(letter)] for letter in "⁵₅")
            assert abs(new[upper].width - new[lower].width) < 1.5
            if family == "code":
                assert old[upper].width == new[upper].width
                continue
            for name, change in recipe["dash_spacing"].items():
                width = location.get("wdth", 100) / 100
                assert abs(new[name].width - old[name].width - change["advance"] * width) < 2.5
            name = cmap[ord("ť")]
            assert new[name].width >= bounds(new, name)[2] - 1.5, (path, location, name)
            for rule in recipe["accented_alternates"]:
                cp, target, tag, body = (rule[field] for field in ("source", "target", "feature", "body"))
                char = codepoints[cp]
                assert shape(after, char, {})[0][0] == cp, (path, char)
                for sample in (char, unicodedata.normalize("NFD", char)):
                    rows = shape(after, sample, {tag: True})
                    assert len(rows) == 1 and rows[0][0] == target, (path, location, sample, tag, rows)
                assert abs(new[target].width - new[body].width) < 1.5, (path, location, target)


def review_license():
    license_text = (ROOT / "OFL.txt").read_text()
    if UPSTREAM_NOTICE in license_text.splitlines():
        return license_text
    header, text = license_text.split("\n\n", 1)
    return header + "\n" + UPSTREAM_NOTICE + "\n\n" + text


def name_review(font, license_text):
    family = font["name"].getDebugName(16)
    for record in font["name"].names:
        if record.nameID in (1, 3, 4, 6, 16, 20, 21, 25) or record.nameID >= 256:
            value = record.toUnicode()
            value = value.replace(family, family + " 1.004 Review")
            stem = family.replace(" ", "")
            value = value.replace(stem, stem + "Upstream1004Review")
            record.string = value.encode(record.getEncoding())
        elif record.nameID in (0, 13):
            value = license_text.split("\n\n", 1)[0] if record.nameID == 0 else license_text.strip()
            record.string = value.encode(record.getEncoding())


def build_review(output, scratch, donor):
    recipe = json.loads(RECIPE.read_text())
    license_text = review_license()
    kerning = kern_updates(donor)
    report = {}
    for family in DATA["families"]:
        directory = ROOT / recipe["transit_reference"] / family / "VF"
        stem = DATA["families"][family]["stem"]
        for style in STYLES:
            name = face_name(family, style)
            source = directory / name
            path = output / name.replace(stem, stem + "Upstream1004Review", 1)
            with (TTFont(source, recalcTimestamp=False) as font, TTFont(source) as reference,
                  TTFont(scratch / "control" / family / name) as before,
                  TTFont(scratch / "rebased" / family / name) as after):
                report[path.name] = apply_update(font, family, recipe, before, after, kerning, reference)
                name_review(font, license_text)
                font.save(path)
            verify(source, path, family, recipe)
            print(path.name, "verified", flush=True)
    (output / "review.json").write_text(json.dumps(report, indent=2) + "\n")
    (output / "OFL.txt").write_text(license_text)
    copyfile(ROOT / "NOTICE.txt", output / "NOTICE.txt")
    copyfile(RECIPE, output / RECIPE.name)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    donor = build_donor(args.output / "donor")
    with TemporaryDirectory(prefix="metropolitan-line-build-") as folder:
        scratch = Path(folder)
        rebuild_families(scratch / "control")
        report = rebuild_families(scratch / "rebased", donor=donor)
        build_review(args.output, scratch, donor)
    (args.output / "sans-donor.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
