"""Build Transit Code review faces from the reconstructed Sans donor."""

from argparse import ArgumentParser
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from fontTools.ttLib import TTFont
import uharfbuzz as hb

from audit import shape_from_glyphs
from build_code import code_review_proof
from build_sans_italic import build_fonts
from bundle_release import digest, sanitize
from check_code_rebuild import RECIPE_PATH, fixtures, shape
from code_math import ARROWS as ARROW_LIGATURES, BIDIRECTIONAL_ARROWS
from code_outlines import refresh_bounds
from code_rebuild_proof import RUST, TYPESCRIPT
from derive_weights import topology
from glyph_proof import build_proof, proof_instances, sheet
from metropolitan_line_donor import build_donor
from metropolitan_line_rebase import STYLES, axes, code_faces, face_name, project_rebuild
from render_svg import render, render_pdf
from sans_donor_constructions import ARROWS
from sans_donor_review import (
    RELEASE, arrow_proof_labels, glyph_name, name_review_face, preset_locations, with_dependents,
)
from specimens import ROOT


FAMILY = "Daikonic Transit Code Donor Review"
# The reflection now takes its geometry from p. Preserve the old internal
# component slot so the release glyph IDs and layout tables stay intact.
ITALIC_COMPONENT_NAMES = {"p.axisTransform3": "q.axisTransform3"}
# Optional chaining uses GPOS in the release.
RETIRED = ("question_period.liga",)
LETTERS_AND_PUNCTUATION = ("l", "i", "j", "p", "q", "y", "fl", "f_f", "g", "0",
                           "!", "?", "¡", "¿", "‼", "⁇", "⁈", "⁉", "question.compound")
LIGATURES = ARROW_LIGATURES | BIDIRECTIONAL_ARROWS


def build_sources(output, donors):
    for label, rebuilt in (("control", False), ("rebuilt", True)):
        folder = output / label
        italic, _ = build_fonts(folder / "sans", version="1.3.3",
                                donor=donors, rebuild_constructions=rebuilt)
        sans = italic.with_name(face_name("sans", ""))
        folder = folder / "code"
        folder.mkdir()
        names = ITALIC_COMPONENT_NAMES if rebuilt else None
        for style, font in code_faces(sans, released_drawings=True, italic_component_names=names,
                                      legacy_drawings=not rebuilt):
            font.save(folder / face_name("code", style))


def instance_names(font):
    return [(font["name"].getDebugName(row.subfamilyNameID), row.coordinates)
            for row in font["fvar"].instances]


def verify(reference, font, source, candidate, recipe):
    names = reference.getGlyphOrder()
    if (font.getGlyphOrder() != names or axes(font) != axes(reference)
            or instance_names(font) != instance_names(reference)):
        raise ValueError(f"{candidate.name} changed glyph order, axes, or named instances")
    for tag in ("cmap", "GSUB", "GPOS", "GDEF", "HVAR", "MVAR", "STAT"):
        if reference.getTableData(tag) != font.getTableData(tag):
            raise ValueError(f"{candidate.name} changed {tag}")
    if font["post"].italicAngle != reference["post"].italicAngle:
        raise ValueError(f"{candidate.name} changed its italic angle")

    tags = {row.FeatureTag for table in ("GSUB", "GPOS") for row in font[table].table.FeatureList.FeatureRecord}
    checks = {(case["text"], tuple(sorted(flags.items()))) for case in fixtures(tags, recipe)
              for flags in case["states"].values()}
    checks.update((text, tuple(sorted(flags.items()))) for text, flags in (
        ("&'a <'_> &'static 'node:child_process' 'a'", {"cv04": True}),
        ("&'a <'_> &'static 'node:child_process' 'a'", {"cv04": False}),
        ("[<>] <[]> !p", {"cv02": True}),
        ("x == y && x !== z", {"cv03": True}),
        ("scope::<Vec<Vec<T>>>() ->> f(...rest)", {"ss09": False}),
        ("a -> b <- c ->> d <<- e <-> f => g <=> h", {}),
        ("(x) {y} [z]", {"ss07": True}),
        ("string namespace VOID window", {"ss04": True}),
        ("?! ?? ?. !. a ->> b <= c", {}),
        ("3/8 ⅜ 123/345 14‰", {"frac": True}),
    ))
    checks = sorted(checks)
    engines = [hb.Font(hb.Face(path.read_bytes())) for path in (source, candidate)]
    arrows = [font.getBestCmap()[ord(char)] for char in "".join(ARROWS)] + list(LIGATURES.values())
    locations = preset_locations(font)
    locations.append({"wght": 375, "wdth": 97, "XHGT": 540})
    for location in locations:
        old, new = (face.getGlyphSet(location=location) for face in (reference, font))
        for name in names:
            if old[name].width != new[name].width:
                raise ValueError(f"{candidate.name} changed the {name} advance at {location}")
        for name in arrows:
            before, after = (topology(shape_from_glyphs(glyphs, name)) for glyphs in (old, new))
            if before != after:
                raise ValueError(f"{candidate.name} changed the {name} arrow joins at {location}")
        for engine in engines:
            engine.set_variations(location)
        for text, flags in checks:
            left, right = (shape(engine, text, dict(flags)) for engine in engines)
            if left != right:
                raise ValueError(f"{candidate.name} changed shaping for {text!r} with {flags} at {location}")
    return {"glyphs": len(names), "axis_locations": len(locations), "shaped_runs": len(locations) * len(checks),
            "instances": instance_names(font)}


def proof_face(font, output, style):
    location, weights = proof_instances(font, {})
    cmap = font.getBestCmap()
    rows = (
        ("Letters and punctuation", [(name, name.replace("_", "")) for name in LETTERS_AND_PUNCTUATION]),
        ("Unicode arrows", list(arrow_proof_labels().items())),
        ("Arrow ligatures", [(name, token) for token, name in LIGATURES.items()]),
    )
    pages = []
    for title, names in rows:
        entries = [(glyph_name(cmap, name), label) for name, label in names]
        path = output / f"{style} — {title}.svg"
        sheet(font, title, entries, weights, path, family=f"{FAMILY} {style}", location=location)
        render(path, scale=2, pdf=False)
        pages.append(path)
    return pages


def build_review(output, donors, sources, *, render_proofs=True):
    output.mkdir(parents=True, exist_ok=True)
    proof = output / "Proof"
    if render_proofs:
        proof.mkdir(exist_ok=True)
    results, faces, pages = {}, {}, []
    recipe = json.loads(RECIPE_PATH.read_text())
    reference = RELEASE / "code" / "VF"
    for style in STYLES:
        name = face_name("code", style)
        source = reference / name
        destination = output / f"{FAMILY.replace(' ', '')}{style}-VF.ttf"
        label = "Italic" if style else "Upright"
        with (TTFont(source, recalcTimestamp=False) as font,
              TTFont(sources / "control" / "code" / name) as before,
              TTFont(sources / "rebuilt" / "code" / name) as after):
            report = project_rebuild(font, before, after, "code", retired=RETIRED)
            # The released lifetime mark has an independent accent drawing.
            if set(report["retained_code_drawings"]) - {"quotesingle.lifetime"}:
                raise ValueError(f"Unreconciled release drawings in {name}: {report['retained_code_drawings']}")
            changed = report["updated_outlines_or_metrics"]
            affected = with_dependents(font, changed)
            for glyph in sorted(affected):
                refresh_bounds(font, glyph)
            name_review_face(font, FAMILY)
            sanitize(font)
            font.save(destination)
        with TTFont(source) as original, TTFont(destination) as saved:
            report["validation"] = verify(original, saved, source, destination, recipe)
            report["affected_glyphs"] = sorted(affected)
            if render_proofs:
                pages.extend(proof_face(saved, proof, label))
        if render_proofs:
            build_proof(destination, proof / label, flagged=changed, svg_only=True, interactive_axes=True,
                        sample="let label = path::<Vec<T>>()?.first();")
        results[label] = report
        faces[label] = destination
        print(f"Verified {destination.name} ({len(changed)} rebuilt glyphs)", flush=True)

    if render_proofs:
        render_pdf(pages, output / "Code Donor Rebuild Proof.pdf")
        specimen = output / "Code Syntax Specimen.svg"
        code_review_proof(specimen, recipe["alphabet_review"], "Daikonic Transit Code",
                          "Regular 400 · Default features and opt-in lifetime marks",
                          (*RUST, "", *TYPESCRIPT),
                          (("Upright", faces["Upright"], {}),
                           ("Italic · Rust lifetimes on", faces["Italic"], {"cv04": True})),
                          extra_keywords=("fn", "function", "let", "const", "if", "return"))
        render(specimen, scale=2)
    for name in ("OFL.txt", "NOTICE.txt"):
        copyfile(ROOT / name, output / name)
    (output / "Code Donor Rebuild.json").write_text(json.dumps({
        "donors": {path.name: digest(path) for path in donors},
        "fonts": results,
    }, indent=2) + "\n")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    donors = build_donor(args.output / "Donor")
    with TemporaryDirectory(prefix="transit-code-donor-review-") as directory:
        sources = Path(directory)
        build_sources(sources, donors)
        build_review(args.output, donors, sources)


if __name__ == "__main__":
    main()
