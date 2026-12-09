"""Build and proof the donor-based upright and italic Sans constructions."""

import argparse
from itertools import pairwise
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from fontTools.ttLib import TTFont
import uharfbuzz as hb

from audit import shape_from_glyphs
from build_sans_italic import build_fonts
from bundle_release import sanitize
from code_weight_width_trial import name_trial
from derive_weights import topology
from extend_light_weight import extend_light_weight
from glyph_proof import proof_instances, sheet
from kern_clearance import repair_kerning
from metropolitan_line_donor import build_donor, outline_signature
from metropolitan_line_rebase import STYLES, face_name, project_rebuild
from render_svg import render_pdf
from sans_donor_constructions import ARROWS, SENTENCE_MARKS
from specimens import ROOT

FAMILY = "Daikonic Transit Sans Donor Review"
STEM = FAMILY.replace(" ", "")
RELEASE = ROOT / "releases/1.5.3/sans/VF"
FOCUS = {
    "Letters, figures and ligatures": ("l", "y", "p", "q", "zero", "one", "at", "f", "g",
                                      "fi", "fl", "Q_U", "a_i", "l_i", "lcaron", "ydieresis"),
    "Punctuation and archival artwork": (*SENTENCE_MARKS, "comma", "semicolon", "period",
                                        "quotedblright", "quotedblbase", "uni2619", "uni2766", "uni2767"),
    "Arrow construction": tuple("".join(ARROWS)),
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


def check_review(reference, font, path, donor, *, italic, affected):
    for tag in ("GSUB", "cmap"):
        if font.getTableData(tag) != reference.getTableData(tag):
            raise ValueError(f"Review changed {tag} in {path.name}")
    names = font.getGlyphOrder()
    if names != reference.getGlyphOrder():
        raise ValueError(f"Review changed the glyph order in {path.name}")
    cmap = font.getBestCmap()
    samples = range(250, 601, 5)
    arrows = {glyph_name(cmap, char) for char in "".join(ARROWS)}
    verify = affected | arrows | {"a_i", "l_i", "f", "g", "fi", "fl"}
    if not italic:
        for name in ("l", "y", "p", "q", "zero", "at", "bullet", "uni2619", "uni2766", "uni2767"):
            if outline_signature(font["glyf"][name]) != outline_signature(donor["glyf"][name]):
                raise ValueError(f"Donor outline fidelity failed for {name}")
    anchors = {name: topology(shape_from_glyphs(font.getGlyphSet(), name)) for name in verify}
    arrow_ink = {name: [] for name in arrows}
    engine = hb.Font(hb.Face(path.read_bytes()))
    ligature_routes = {
        "ai": ["a", "i"] if italic else ["a_i"],
        "li": ["l_i"],
        "fi": ["fi"],
        "fl": ["fl"],
    }
    for weight in samples:
        location = {"wght": weight}
        old, new = (item.getGlyphSet(location=location) for item in (reference, font))
        for name in names:
            if abs(old[name].width - new[name].width) > .01:
                raise ValueError(f"Advance changed for {name} at {weight}")
        for name in verify:
            outline = shape_from_glyphs(new, name)
            if topology(outline) != anchors[name]:
                old_topology = topology(shape_from_glyphs(old, name))
                if topology(outline) != old_topology:
                    raise ValueError(f"Contour structure changed for {name} at {weight}")
            if name in arrows:
                arrow_ink[name].append(outline.area)
        engine.set_variations(location)
        for pair, route in ligature_routes.items():
            text = hb.Buffer()
            text.add_str(pair)
            text.guess_segment_properties()
            hb.shape(engine, text, {"dlig": True})
            if [font.getGlyphName(info.codepoint) for info in text.glyph_infos] != route:
                raise ValueError(f"{pair} did not select {route} at {weight}")

    for name, areas in arrow_ink.items():
        if any(b < a - .05 for a, b in pairwise(areas)):
            raise ValueError(f"{name} lost ink as weight increased")
    return {"weight_samples": len(samples), "outline_checks_per_weight": len(verify),
            "advance_checks_per_weight": len(names), "shaped_ligatures": ligature_routes}


def rename(font):
    name_trial(font, FAMILY, variable=True)
    for instance in font["fvar"].instances:
        style = font["name"].getDebugName(instance.subfamilyNameID)
        instance.postscriptNameID = font["name"].addName(f"{STEM}-{style.replace(' ', '')}")


def review_proof(font, output, style):
    cmap = font.getBestCmap()
    location, weights = proof_instances(font, {})
    pages = []
    for index, (title, entries) in enumerate(FOCUS.items(), 1):
        page = output / f"{style}-{index:02d}.svg"
        sheet(font, title, [(glyph_name(cmap, name), name) for name in entries],
              weights, page, family=f"{FAMILY} {style}", location=location)
        pages.append(page)
    return pages


def build_review(output, donors, *, release=RELEASE):
    output.mkdir(parents=True, exist_ok=True)
    proof = output / "Proof"
    proof.mkdir(exist_ok=True)
    results, pages = {}, []
    with TemporaryDirectory(prefix="sans-donor-review-") as scratch:
        root = Path(scratch)
        control, rebuilt = root / "control", root / "rebuilt"
        build_fonts(control, version="1.3.3", donor=donors)
        _, source_report = build_fonts(rebuilt, version="1.3.3", donor=donors, rebuild_constructions=True)
        with TTFont(donors[1]) as upstream:
            for style in STYLES:
                name = face_name("sans", style)
                path = output / name.replace("DaikonicTransitSans", STEM)
                with (TTFont(release / name, recalcTimestamp=False) as font, TTFont(release / name) as reference,
                      TTFont(control / name) as before, TTFont(rebuilt / name) as after):
                    for source in (before, after):
                        extend_light_weight(source)
                    # These italic returns are explicitly regenerated from l.
                    returns = ("f", "fi", "fl") if style else ()
                    report = project_rebuild(font, before, after, "sans", regenerated_variations=returns)
                    affected = with_dependents(font, report["updated_outlines_or_metrics"])
                    report["kerning"] = repair_kerning(font, involving=affected, reference=reference)
                    rename(font)
                    sanitize(font)
                    font.save(path)
                    with TTFont(path) as saved:
                        report["validation"] = check_review(
                            reference, saved, path, upstream, italic=bool(style), affected=affected)
                        pages.extend(review_proof(saved, proof, "Italic" if style else "Upright"))
                    results[path.name] = report
                    print(f"Verified {path.name}", flush=True)
    render_pdf(pages, output / "Sans Donor Rebuild Proof.pdf")
    for name in ("OFL.txt", "NOTICE.txt"):
        copyfile(ROOT / name, output / name)
    report = {"source_build": source_report, "fonts": results}
    (output / "Sans Donor Rebuild.json").write_text(json.dumps(report, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    donors = build_donor(args.output / "Donor")
    build_review(args.output, donors)


if __name__ == "__main__":
    main()
