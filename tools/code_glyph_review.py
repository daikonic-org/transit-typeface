"""Build Code with the glyph review edits and native curves for optional forms."""

from argparse import ArgumentParser
from copy import deepcopy
from pathlib import Path

from fontTools.ttLib import TTFont

from code_arrowhead_bevel import bevel_arrows
from code_at_simplification import simplify_at_masters
from code_binary_ligatures import LEADING_AMPERSAND, fit_question_assignment, trim_leading_ampersand
from code_comparison_alignment import align_comparison_rule
from code_foundation import straighten_hash_stems
from code_hairlining import rebuild_rails
from code_outlines import component_users, refresh_bounds
from code_receiver_texture import rebuild_receiver_drawings
from code_weight_width_trial import sanitize
from font_feature_tools import expanded_variations
from fontra_source import export_local_projects
from italic_native_review import rebuild_italic_returns
from sans_baseline_trial import build_variations, clear_hints, install
from specimens import ROOT, specimen_families
from system_italic import designspace


def apply_glyph_review(font):
    align_comparison_rule(font)
    # This review also accepts already-compiled releases that predate the foundation fix.
    straighten_hash_stems(font)
    refresh_bounds(font, "numbersign")
    locations, model, default = designspace(font)
    masters = [font.getGlyphSet(location=location) for location in locations]
    at_masters = [deepcopy(master["at"]._getGlyphAndOffset()[0]) for master in masters]
    glyph, points = simplify_at_masters(at_masters, default)
    clear_hints(glyph)
    install(font, "at", glyph, build_variations(model, points, expanded_variations(font, "at")))
    changed = {"at", "numbersign"} | bevel_arrows(font, masters, model, default)
    changed.update(fit_question_assignment(font, locations, model, default))
    changed.update(rebuild_rails(font))
    changed.update(name for aliases in rebuild_receiver_drawings(font).values() for name in aliases)
    if trim_leading_ampersand(font):
        changed.add(LEADING_AMPERSAND)
    pending = set(component_users(font, changed))
    while pending:
        for name in sorted(pending):
            refresh_bounds(font, name)
        changed.update(pending)
        pending = set(component_users(font, pending)) - changed


def build_face(source, output):
    from transit_hinting import clear_hinting

    if output.resolve() == source.resolve():
        raise ValueError("Choose a separate output directory.")
    with TTFont(source, recalcTimestamp=False) as font:
        clear_hinting(font)
        apply_glyph_review(font)
        if font["post"].italicAngle:
            with TTFont(source.with_name(source.name.replace("-Italic-VF", "-VF"))) as upright:
                rebuild_italic_returns(font, upright, code=True)
        font.save(output)
    sanitize(output)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--no-fontra", action="store_true", help="build font binaries only")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    upright = ROOT / specimen_families()["code"]["font"]
    italic = upright.with_name(upright.name.replace("-VF", "-Italic-VF"))
    outputs = []
    for source in (upright, italic):
        output = args.output / source.name
        build_face(source, output)
        print(output)
        outputs.append(output)
    if not args.no_fontra:
        export_local_projects(outputs)


if __name__ == "__main__":
    main()
