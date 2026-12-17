"""Build and proof the donor-based Sans and System faces."""

import argparse
from itertools import pairwise, product
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from fontTools.ttLib import TTFont
import uharfbuzz as hb

from audit import shape_from_glyphs
from build_sans_italic import build_fonts
from build_system import finalize_shared_features
from bundle_release import sanitize
from code_weight_width_trial import name_trial
from derive_weights import topology
from extend_light_weight import extend_light_weight
from font_feature_tools import expanded_variations
from glyph_proof import proof_instances, sheet
from kern_clearance import repair_kerning
from metropolitan_line_donor import build_donor, outline_signature
from metropolitan_line_rebase import STYLES, face_name, project_rebuild, system_faces
from render_svg import render_pdf
from sans_donor_constructions import (ARCHIVAL_ARTWORK, ARROWS, ARROW_FEATURE, ARROW_LABEL, METROPOLITAN_ARROWS,
                                       SENTENCE_MARKS, register_arrow_feature)
from specimens import ROOT
from upright_g import ACCENTS, ALTERNATE, FEATURE as G_FEATURE, add_upright_g

FAMILIES = {name: f"Daikonic Transit {name.title()} Donor Review" for name in ("sans", "system")}
RELEASE = ROOT / "releases/1.5.3"
FOCUS = {
    "Letters, figures and ligatures": ("l", "y", "p", "q", "zero", "one", "at", "f", "g",
                                      "fi", "fl", "Q_U", "a_i", "l_i", "lcaron", "ydieresis"),
    "Punctuation and archival artwork": (*SENTENCE_MARKS, "comma", "semicolon", "period",
                                        "quotedblright", "quotedblbase", "uni2619", "uni2766", "uni2767"),
    "Arrow construction": (
        *ARROWS[0], "arrowleft.metropolitan", *ARROWS[1], "arrowright.metropolitan",
    ),
}


def with_dependents(font, names):
    names = set(names)
    glyphs = font["glyf"]
    pending = {name for name in font.getGlyphOrder() if glyphs[name].isComposite()}
    while True:
        found = {name for name in pending if any(part.glyphName in names for part in glyphs[name].components)}
        if not found:
            return names
        pending -= found
        names |= found


def glyph_name(cmap, query):
    return cmap[ord(query)] if len(query) == 1 else query


def shape(engine, text, features=None):
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    hb.shape(engine, buffer, features or {})
    return [(info.codepoint, pos.x_advance, pos.x_offset, pos.y_offset)
            for info, pos in zip(buffer.glyph_infos, buffer.glyph_positions, strict=True)]


def preset_locations(font):
    values = {"wght": sorted({axis.minValue for axis in font["fvar"].axes if axis.axisTag == "wght"}
                            | {instance.coordinates["wght"] for instance in font["fvar"].instances})}
    for axis in font["fvar"].axes:
        if axis.axisTag != "wght":
            values[axis.axisTag] = (axis.minValue, axis.defaultValue, axis.maxValue)
    return [dict(zip(values, coordinate, strict=True)) for coordinate in product(*values.values())]


def check_arrows(font, engine, location):
    engine.set_variations(location)
    for char in "".join(ARROWS):
        before, = shape(engine, char)
        after, = shape(engine, char, {ARROW_FEATURE: True})
        name = font.getBestCmap()[ord(char)]
        alternate = next((alt for alt, base in METROPOLITAN_ARROWS.items() if base == name), name)
        if before[0] != font.getGlyphID(name) or after != (font.getGlyphID(alternate), *before[1:]):
            raise ValueError(f"{ARROW_FEATURE} changed the advance or wrong glyph for {char} at {location}")
    for feature in ("ss01", "ss02", "ss03", "ss04"):
        if [font.getGlyphName(row[0]) for row in shape(engine, "←→", {feature: True})] != [
            f"arrowleft.{feature}", f"arrowright.{feature}"
        ]:
            raise ValueError(f"Original arrow setting {feature} failed at {location}")


def check_review(reference, font, path, donor=None, *, family, italic, affected, reference_path=None):
    names = reference.getGlyphOrder()
    additions = list(METROPOLITAN_ARROWS)
    if not italic:
        additions += [ALTERNATE, *(name + ".singleStorey" for name in ACCENTS)]
    if font.getGlyphOrder() != names + additions:
        raise ValueError(f"Review changed the original glyph order in {path.name}")
    if font.getTableData("cmap") != reference.getTableData("cmap"):
        raise ValueError(f"Review changed cmap in {path.name}")
    records = font["GSUB"].table.FeatureList.FeatureRecord
    arrow_set = next(record.Feature for record in records if record.FeatureTag == ARROW_FEATURE)
    if font["name"].getDebugName(arrow_set.FeatureParams.UINameID) != ARROW_LABEL:
        raise ValueError("Missing stylistic-set label")
    cmap = font.getBestCmap()
    arrows = {glyph_name(cmap, char) for char in "".join(ARROWS)} | METROPOLITAN_ARROWS.keys()
    verify = affected | arrows | {"f", "g", "fi", "fl"}
    if donor is not None and family == "sans" and not italic:
        sources = ("l", "y", "p", "q", "zero", "at", "bullet", "uni2619", "uni2766", "uni2767")
        aliases = {name: name for name in sources} | METROPOLITAN_ARROWS
        for target, original in aliases.items():
            if outline_signature(font["glyf"][target]) != outline_signature(donor["glyf"][original]):
                raise ValueError(f"Donor outline fidelity failed for {target}")
    if family == "system":
        for name in ARCHIVAL_ARTWORK:
            for support, points in expanded_variations(font, name).items():
                if "wdth" in dict(support) and len(set(points[:-4])) > 1:
                    raise ValueError(f"The width axis deforms archival artwork {name}")
    anchors = {name: topology(shape_from_glyphs(font.getGlyphSet(), name)) for name in verify}
    reference_path = reference_path or RELEASE / family / "VF" / face_name(family, "-Italic" if italic else "")
    engine, prior = (hb.Font(hb.Face(source.read_bytes())) for source in (path, reference_path))
    samples = [{"wght": weight} for weight in range(250, 601, 5)]
    grid = preset_locations(font)
    maximum_advances = {}
    previously_varying = {}
    for location in grid if family == "system" else samples:
        old, new = (item.getGlyphSet(location=location) for item in (reference, font))
        for name in names:
            change = abs(old[name].width - new[name].width)
            if change > .01:
                if family == "sans" or name not in affected:
                    raise ValueError(f"Unexpected advance change for {name} at {location}")
                maximum_advances[name] = max(maximum_advances.get(name, 0), round(change, 3))
        for name in verify:
            actual = topology(shape_from_glyphs(new, name))
            if actual != anchors[name]:
                original = topology(shape_from_glyphs(old, name)) if name in names else None
                if actual != original:
                    raise ValueError(f"Contour structure changed for {name} at {location}")
                previously_varying[name] = previously_varying.get(name, 0) + 1
        check_arrows(font, engine, location)
        if not italic:
            for text, name in zip("gğĝġģ", ("g", *ACCENTS), strict=True):
                actual = [font.getGlyphName(row[0]) for row in shape(engine, text, {G_FEATURE: True})]
                if actual != [name + ".singleStorey"]:
                    raise ValueError(f"{G_FEATURE} did not select single-storey {text} at {location}")
        prior.set_variations(location)
        for sample, settings in (("ai li fi fl", {"dlig": True}), ("3/8 ⅜ 14‰", {"frac": True})):
            if [row[0] for row in shape(engine, sample, settings)] != [
                row[0] for row in shape(prior, sample, settings)
            ]:
                raise ValueError(f"Existing substitutions changed for {sample} at {location}")
        if family == "system":
            figures = shape(engine, "0123456789", {"tnum": True, "kern": False})
            if len(figures) != 10 or len({row[1] for row in figures}) != 1:
                raise ValueError(f"System tabular grid changed at {location}")
            for tabular in (False, True):
                for typed, encoded in (("3/8", "⅜"), ("1⁄10", "⅒"), ("1/2", "½")):
                    if shape(engine, typed, {"frac": True, "tnum": tabular}) != shape(
                        engine, encoded, {"tnum": tabular}
                    ):
                        raise ValueError(f"System fraction parity failed for {typed} at {location}")

    arrow_ink = {name: [] for name in arrows}
    for location in samples:
        glyphs = font.getGlyphSet(location=location)
        for name in arrows:
            outline = shape_from_glyphs(glyphs, name)
            if topology(outline) != anchors[name]:
                raise ValueError(f"Arrow contour structure changed for {name} at {location}")
            arrow_ink[name].append(outline.area)
    for name, areas in arrow_ink.items():
        if any(b < a - .05 for a, b in pairwise(areas)):
            raise ValueError(f"{name} lost ink as weight increased")
    return {"locations": len(grid if family == "system" else samples), "arrow_weight_samples": len(samples),
            "outline_checks_per_location": len(verify), "advance_checks_per_location": len(names),
            "system_advance_changes": maximum_advances, "preexisting_topology_changes": previously_varying}


def name_review_face(font, label, *, weight_style="Regular"):
    stem = label.replace(" ", "")
    name_trial(font, label, weight_style=weight_style, variable=True)
    for instance in font["fvar"].instances:
        style = font["name"].getDebugName(instance.subfamilyNameID)
        instance.postscriptNameID = font["name"].addName(f"{stem}-{style.replace(' ', '')}")


def arrow_proof_labels():
    directions = ("left", "up", "right", "down", "left–right", "up–down")
    # Match rows by direction and make the identity independent of the
    # fallback font used for labels.
    return {
        char: f"{(prefix + direction).capitalize()} · U+{ord(char):04X}"
        for prefix, group in zip(("", "double "), ARROWS, strict=True)
        for direction, char in zip(directions, group, strict=True)
    }


def review_proof(font, output, family, style):
    cmap = font.getBestCmap()
    location, weights = proof_instances(font, {})
    labels = arrow_proof_labels()
    labels.update({
        "arrowleft.metropolitan": f"U+2190 · {ARROW_FEATURE}",
        "arrowright.metropolitan": f"U+2192 · {ARROW_FEATURE}",
    })
    pages = []
    for index, (title, entries) in enumerate(FOCUS.items(), 1):
        if family == "system" and index == 1:
            entries = tuple(name for name in entries if name not in ("a_i", "l_i"))
        if style == "Upright" and index == 1:
            entries = (*entries, ALTERNATE)
            labels[ALTERNATE] = f"g · {G_FEATURE}"
        page = output / f"{family}-{style.lower()}-{index:02d}.svg"
        sheet(font, title, [(glyph_name(cmap, name), labels.get(name, name)) for name in entries],
              weights, page, family=f"{FAMILIES[family]} {style}", location=location)
        pages.append(page)
    return pages


def build_review(output, donors, *, render_proofs=True):
    output.mkdir(parents=True, exist_ok=True)
    proof = output / "Proof"
    if render_proofs:
        proof.mkdir(exist_ok=True)
    results = {}
    with TemporaryDirectory(prefix="transit-donor-review-") as scratch:
        root = Path(scratch)
        control, rebuilt = root / "control", root / "rebuilt"
        _, source_report = build_fonts(rebuilt / "sans", version="1.3.3", donor=donors, rebuild_constructions=True)
        build_fonts(control / "sans", version="1.3.3", donor=donors)
        for directory in (control, rebuilt):
            (directory / "system").mkdir()
            historical = directory == control
            fixed_ink = () if historical else ARCHIVAL_ARTWORK
            for style, font in system_faces(directory / "sans" / face_name("sans", ""), fixed_ink=fixed_ink,
                                            legacy_y=historical, legacy_drawings=historical):
                font.save(directory / "system" / face_name("system", style))
        with TTFont(donors[1]) as upstream:
            for family, label in FAMILIES.items():
                pages = []
                stem = label.replace(" ", "")
                for style in STYLES:
                    name = face_name(family, style)
                    source = RELEASE / family / "VF" / name
                    path = output / f"{stem}{style}-VF.ttf"
                    with (TTFont(source, recalcTimestamp=False) as font, TTFont(source) as reference,
                          TTFont(control / family / name) as before, TTFont(rebuilt / family / name) as after):
                        if family == "sans":
                            for origin in (before, after):
                                extend_light_weight(origin)
                        returns = ("f", "fi", "fl") if family == "sans" and style else ()
                        report = project_rebuild(font, before, after, family, regenerated_variations=returns,
                                                 additions=METROPOLITAN_ARROWS)
                        if font.getTableData("GSUB") != reference.getTableData("GSUB"):
                            raise ValueError(f"Projection changed the existing substitutions in {name}")
                        shared = finalize_shared_features(font) if family == "system" else set()
                        g_alternates = add_upright_g(font, family) if not style else []
                        affected = with_dependents(font, set(report["updated_outlines_or_metrics"]) | shared
                                                   | METROPOLITAN_ARROWS.keys() | set(g_alternates))
                        locations = preset_locations(font) if family == "system" else None
                        report["kerning"] = repair_kerning(font, locations=locations, involving=affected, reference=reference)
                        register_arrow_feature(font)
                        name_review_face(font, label, weight_style="Book" if family == "system" else "Regular")
                        sanitize(font)
                        font.save(path)
                        with TTFont(path) as saved:
                            report["validation"] = check_review(
                                reference, saved, path, upstream, family=family, italic=bool(style), affected=affected)
                            if render_proofs:
                                pages.extend(review_proof(saved, proof, family, "Italic" if style else "Upright"))
                        results[path.name] = report
                        print(f"Verified {path.name}", flush=True)
                if pages:
                    render_pdf(pages, output / f"{family.title()} Donor Rebuild Proof.pdf")
    for name in ("OFL.txt", "NOTICE.txt"):
        copyfile(ROOT / name, output / name)
    report = {"source_build": source_report, "fonts": results}
    (output / "Transit Donor Rebuild.json").write_text(json.dumps(report, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    donors = build_donor(args.output / "Donor")
    build_review(args.output, donors)


if __name__ == "__main__":
    main()
