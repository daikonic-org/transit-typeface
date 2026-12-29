"""Stage the coordinated release's selected variable fonts."""

from argparse import ArgumentParser
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from fontTools.ttLib import TTFont

from adopt_weighting import stamp
import code_compact_operators as operators
from bundle_release import OUT, RECIPE, digest
import code_hairline_study as hairlines
from code_hairline_toggle import build, default_hairlining, position_lifetime_ampersand, remove_lifetime_toggle, verify, verify_default
from release_metadata import restore_family_names, stamp_release
from specimens import DATA, ROOT, specimen_families


def stage(key, settings, scratch, code_build=None, metropolitan_build=None, donor_reviews=None, source_build=None):
    config = DATA["families"][key]
    stem = config["stem"]
    folder = OUT / key
    destination = folder / "VF"
    source = ROOT / settings["font"]
    if settings.get("source_rebuild") and not settings.get("reuse"):
        destination.mkdir(parents=True, exist_ok=True)
        for filename, expected in settings["source_rebuild"].items():
            input_path = source_build / key / filename
            if digest(input_path) != expected:
                raise ValueError(f"Source rebuild checksum differs for {input_path}")
            with TTFont(input_path, recalcTimestamp=False) as font:
                stamp_release(font, key, settings["version"])
                font.save(destination / filename)
    elif settings.get("donor_outline_review"):
        destination.mkdir(parents=True, exist_ok=True)
        for label in ("font", "italic_font"):
            reference = ROOT / settings[label]
            name = reference.name.replace(stem, stem + "DonorReview", 1)
            with TTFont(donor_reviews / name, recalcTimestamp=False) as font, TTFont(reference) as previous:
                assert font["name"].getDebugName(16) == config["name"] + " Donor Review"
                restore_family_names(font, previous)
                stamp_release(font, key, settings["version"])
                font.save(destination / reference.name)
    elif settings.get("metropolitan_line_update"):
        from metropolitan_line_update import verify

        destination.mkdir(parents=True, exist_ok=True)
        for label in ("font", "italic_font"):
            reference = ROOT / settings[label]
            name = reference.name.replace(stem, stem + "Upstream1004Review", 1)
            candidate = metropolitan_build / name
            result = destination / reference.name
            verify(reference, candidate, key)
            with TTFont(candidate, recalcTimestamp=False) as font, TTFont(reference) as previous:
                # The review build gives the same names new strings for parallel installation.
                font["name"] = previous["name"]
                stamp_release(font, key, settings["version"])
                font.save(result)
    elif settings.get("working_spacing"):
        from code_working_spacing import build_fonts

        build_fonts(destination, settings["version"], config["name"], source=code_build,
                    capital_spacing=bool(settings.get("capital_spacing_source")),
                    capital_shape_spacing=settings.get("capital_shape_spacing", False),
                    narrow_boundary_spacing=settings.get("narrow_boundary_spacing", False),
                    fixed_narrow_grid=settings.get("fixed_narrow_grid", False),
                    delimiter_revision=settings.get("delimiter_revision", False),
                    even_spread=settings.get("even_spread", False))
    elif settings.get("rebuild_code"):
        from code_gpos_compaction import FAMILY
        from release_code import release_font

        destination.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-Italic"):
            input_path = code_build / f"{FAMILY.replace(' ', '')}{suffix}-VF.ttf"
            with release_font(
                input_path, settings["version"], italic=bool(suffix),
                shift_intermediate_texture=settings.get("shift_intermediate_texture", False),
            ) as font:
                font.save(destination / f"{stem}{suffix}-VF.ttf")
    elif settings.get("reuse"):
        assert settings["previous"] == settings["version"]
        shutil.copytree(source.parent.parent, folder, dirs_exist_ok=True)
    elif settings.get("punctuation_release"):
        from code_punctuation_release import apply_punctuation_release

        destination.mkdir(parents=True, exist_ok=True)
        for label in ("font", "italic_font"):
            input_path = ROOT / settings[label]
            with TTFont(input_path, recalcTimestamp=False) as font:
                apply_punctuation_release(font)
                stamp_release(font, key, settings["version"])
                font.save(destination / input_path.name)
    elif settings.get("proportional_fractions"):
        from proportional_fractions import add_proportional_fractions

        destination.mkdir(parents=True, exist_ok=True)
        for label in ("font", "italic_font"):
            input_path = ROOT / settings[label]
            with TTFont(input_path, recalcTimestamp=False) as font:
                add_proportional_fractions(font, key)
                stamp_release(font, key, settings["version"])
                font.save(destination / input_path.name)
    elif operator_source := settings.get("operator_review_source"):
        from code_operator_review import apply_code_review

        destination.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-Italic"):
            filename = f"{stem}{suffix}-VF.ttf"
            with TTFont(ROOT / operator_source / filename, recalcTimestamp=False) as font:
                apply_code_review(font)
                stamp_release(font, key, settings["version"])
                font.save(destination / filename)
    elif source_dir := (source.parent if any(settings.get(mode) for mode in
                                              ("math_shape", "x_height_alignment", "x_height_axis",
                                               "extend_light_weight")) else
                        settings.get("boundary_spacing") or settings.get("feature_source")
                        or settings.get("metadata_source")):
        destination.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-Italic"):
            input_path = ROOT / source_dir / f"{stem}{suffix}-VF.ttf"
            with TTFont(input_path, recalcTimestamp=False) as font:
                if settings.get("x_height_axis"):
                    from code_x_height_trial import apply_x_height_review

                    apply_x_height_review(font)
                elif settings.get("math_shape"):
                    from code_math_shape_trial import apply_math_review

                    apply_math_review(font, heavier_multiply=True)
                elif settings.get("x_height_alignment"):
                    from code_case_positioning import align_x_height

                    align_x_height(font)
                elif settings.get("boundary_spacing"):
                    from code_boundary_trial import apply_boundary_spacing

                    apply_boundary_spacing(font)
                elif settings.get("feature_source") and not settings.get("extend_light_weight"):
                    from feature_routing import route_features

                    route_features(font, key, extended_operators=settings.get("extended_operators", False))
                    if settings.get("case_positioning"):
                        from code_case_positioning import add_case_positioning

                        add_case_positioning(font)
                if settings.get("tabular_grid"):
                    from system_tabular_grid import fit_tabular_grid

                    fit_tabular_grid(font)
                if settings.get("extend_light_weight"):
                    from extend_light_weight import extend_light_weight, narrow_light_code

                    extend_light_weight(font)
                    if key == "code":
                        narrow_light_code(font)
                stamp_release(font, key, settings["version"])
                font.save(destination / f"{stem}{suffix}-VF.ttf")
    elif settings.get("approved_binary"):
        for label, suffix in (("font", "-VF.ttf"), ("italic_font", "-Italic-VF.ttf")):
            path = destination / (stem + suffix)
            assert path == ROOT / settings[label]
            with TTFont(path) as font:
                assert font["name"].getDebugName(16) == config["name"]
                assert font["name"].getDebugName(5) == "Version " + settings["version"]
    elif settings.get("sans_rebuild"):
        from build_sans_italic import build_fonts

        assert key == "sans"
        build_fonts(destination, version=settings["version"])
    elif settings.get("punctuation"):
        from code_punctuation_size import release_font

        destination.mkdir(parents=True, exist_ok=True)
        for variant, suffix in (("font", "-VF.ttf"), ("italic_font", "-Italic-VF.ttf")):
            font = release_font(ROOT / settings[variant], config["name"], settings["version"])
            font.save(destination / (stem + suffix))
    elif settings.get("self_aligning"):
        assert key == "code"
        destination.mkdir(parents=True, exist_ok=True)
        operator_source = ROOT / settings.get("operator_source", settings["font"])
        upright = operators.build(operator_source)
        plain = scratch / "Plain-Operators.ttf"
        upright.save(plain)
        operators.verify(operator_source, plain)
        if settings.get("default_hairlining"):
            default_hairlining(upright)
        italic = TTFont(ROOT / settings["italic_font"], recalcTimestamp=False)
        for font, suffix in ((upright, "-VF.ttf"), (italic, "-Italic-VF.ttf")):
            original_version = font["name"].getDebugName(5).removeprefix("Version ")
            stamp(font, original_version, settings["version"])
            font.save(destination / (stem + suffix))
        if settings.get("default_hairlining"):
            verify_default(plain, destination / (stem + "-VF.ttf"))
    else:
        assert key == "code"
        destination.mkdir(parents=True, exist_ok=True)
        candidate, targets = hairlines.build(source, scratch, shifted=True)
        hairlines.verify(source, candidate, targets, shifted=True)
        upright, aliases = build(source, candidate, scratch, release=True)
        italic = TTFont(ROOT / settings["italic_font"], recalcTimestamp=False)
        remove_lifetime_toggle(italic)
        position_lifetime_ampersand(italic)
        for font, suffix in ((upright, "-VF.ttf"), (italic, "-Italic-VF.ttf")):
            previous = settings["previous"]
            assert font["name"].getDebugName(5) == "Version " + previous
            stamp(font, previous, settings["version"])
            font.save(destination / (stem + suffix))
        verify(source, candidate, destination / (stem + "-VF.ttf"), aliases, release=True)

    selection = folder / "selection.json"
    with TTFont(destination / f"{stem}-VF.ttf") as font:
        weight_axis = next(axis for axis in font["fvar"].axes if axis.axisTag == "wght")
        weight_range = [int(weight_axis.minValue), int(weight_axis.maxValue)]
    selection.write_text(json.dumps({
        "family": config["name"],
        "version": settings["version"],
        "status": "release",
        "weight_range": weight_range,
    }, indent=2) + "\n")
    return str(selection.relative_to(ROOT))


def build_donor_reviews(output, scratch):
    from code_donor_review import build_review as build_code_review, build_sources
    from metropolitan_line_donor import build_donor
    from sans_donor_review import build_review as build_sans_system_review

    donors = build_donor(scratch / "donor")
    build_sans_system_review(output, donors, render_proofs=False)
    sources = scratch / "code-sources"
    build_sources(sources, donors)
    build_code_review(output, donors, sources, render_proofs=False)


# Single-character canonical equivalents already drawn in Transit. The micro
# sign is the sole compatibility alias. Broader NFKC folding loses typography.
UNICODE_ALIASES = {
    0x00B5: 0x03BC,  # micro sign
    0x0340: 0x0300,  # combining grave tone mark
    0x0341: 0x0301,  # combining acute tone mark
    0x037E: 0x003B,  # Greek question mark
    0x0387: 0x00B7,  # Greek ano teleia
    0x1FEF: 0x0060,  # Greek varia
    0x212A: 0x004B,  # Kelvin sign
    0x212B: 0x00C5,  # angstrom sign
}


def add_unicode_aliases(font):
    from code_unicode_operators import encode_operators

    cmap = font.getBestCmap()
    aliases = {chr(cp): cmap[source] for cp, source in UNICODE_ALIASES.items()
               if cp not in cmap and source in cmap}
    if aliases:
        encode_operators(font, aliases)


def build_current_review(reviews, output, scratch, *, fontra=True, families=None,
                         sans_fontra_return=True, downstream_fontra_return=True, optical_edges=True, revised_forms=True,
                         aligned_g=True, width_review=True, code_maximum=None, unicode_aliases=True,
                         balance_fractions=True):
    from scaled_junctions import preserve_scaled_junctions
    from code_capital_fit import fit_capitals
    from code_texture_fit import apply_texture
    from code_optical_edges import apply_optical_edges
    from copy import deepcopy
    from code_glyph_review import build_face as review_code
    from code_lifetime_accent import rebuild_lifetime_positioning
    from code_punctuation_release import apply_punctuation_release
    from code_standard_ligatures import add_standard_ligatures
    from fontra_source import export_local_projects
    from italic_rounds import apply_rounds
    from italic_stem_joins import apply_stem_joins
    from proportional_symbol_review import build_face as review_proportional
    from transit_hinting import add_hinting
    from upright_g import (ALTERNATE, add_upright_g, apply_sans_fontra_return,
                           apply_italic_fontra_g, carry_fontra_return, pair_single_storeys)

    binaries = []
    configs = families or specimen_families()
    for key in ("sans", "system", "code"):
        if key not in configs:
            continue
        config = configs[key]
        stem = config["stem"]
        inputs = scratch / "review-inputs" / key
        inputs.mkdir(parents=True)
        destination = output / key
        destination.mkdir(parents=True, exist_ok=True)
        for style in ("", "-Italic"):
            filename = f"{stem}{style}-VF.ttf"
            donor = reviews / f"{stem}DonorReview{style}-VF.ttf"
            reference = (ROOT / config["font"]).with_name(filename)
            source = inputs / filename
            with TTFont(donor, recalcTimestamp=False) as font, TTFont(reference) as published:
                restore_family_names(font, published)
                stamp_release(font, key, config["version"])
                if key == "code":
                    apply_punctuation_release(font)
                font.save(source)
            path = destination / filename
            build_face = review_code if key == "code" else review_proportional
            build_face(source, path)
            # Hint the finished topology and its variation deltas.
            with TTFont(path, recalcTimestamp=False) as font:
                if style:
                    with TTFont(destination / f"{stem}-VF.ttf") as upright:
                        apply_rounds(font, upright)
                    apply_stem_joins(font)
                    if (key == "sans" and sans_fontra_return) or (key == "system" and downstream_fontra_return):
                        with TTFont(destination / f"{stem}-VF.ttf") as upright:
                            apply_italic_fontra_g(font, upright)
                if key == "sans" and not style and sans_fontra_return:
                    apply_sans_fontra_return(font, aligned_g=aligned_g)
                if downstream_fontra_return and ((key == "system" and not style) or (key == "code" and style)):
                    sans_path = output / "sans" / f'{DATA["families"]["sans"]["stem"]}-VF.ttf'
                    with TTFont(sans_path) as sans:
                        carry_fontra_return(font, sans, ALTERNATE if key == "system" else "g",
                                            follow_bowl=aligned_g or (key == "code" and revised_forms))
                if key == "code":
                    add_standard_ligatures(font)
                    if style:
                        rebuild_lifetime_positioning(font)
                    # Both styles take horizontal deltas from the same upright.
                    # Preserve its pre-edit geometry for the italic pass.
                    if not style:
                        upright_base = deepcopy(font)
                    config_code = json.loads((ROOT / "recipes/code-rebuild.json").read_text())["alphabet_review"]
                    fit_capitals(font, upright_base, config_code["capital_reductions"])
                    if not style:
                        upright_caps = deepcopy(font)
                    with TTFont(output / "sans" / f'{DATA["families"]["sans"]["stem"]}-VF.ttf') as sans:
                        apply_texture(font, upright_caps, sans, config_code, measured_spacing=optical_edges,
                                      revised_forms=revised_forms)
                    if optical_edges:
                        apply_optical_edges(font)
                if aligned_g and not style and key != "code":
                    pair_single_storeys(font, key)
                if key == "code" and aligned_g and style:
                    upright_path = destination / f"{stem}-VF.ttf"
                    with TTFont(upright_path, recalcTimestamp=False) as upright:
                        add_upright_g(upright, "code", italic=font)
                        pair_single_storeys(upright, key)
                        preserve_scaled_junctions(upright)
                        add_hinting(upright, horizontal=True)
                        upright.save(upright_path)
                if not (key == "code" and aligned_g and not style):
                    preserve_scaled_junctions(font)
                    add_hinting(font, horizontal=not style)
                font.save(path)
            binaries.append(path)
            print(path, flush=True)
    if width_review:
        from family_width import finish_family
        for path in binaries:
            finish_family(path, code_maximum=code_maximum, balance_fractions=balance_fractions)
    # Apply after layout generation so aliases cannot affect spacing classes.
    if unicode_aliases:
        for path in binaries:
            with TTFont(path, recalcTimestamp=False) as font:
                add_unicode_aliases(font)
                font.save(path)
    if fontra:
        export_local_projects(binaries)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--code-build", type=Path, help="Use an already verified Code rebuild")
    parser.add_argument("--metropolitan-build", type=Path, help="Use an already verified donor review build")
    parser.add_argument("--donor-reviews", type=Path, help="Use a directory containing the six reviewed variable faces")
    parser.add_argument("--review-output", type=Path, help="Rebuild the current faces locally from Metropolitan Line")
    parser.add_argument("--source-build", type=Path, help="Stage a verified full source rebuild")
    parser.add_argument("--no-fontra", action="store_true", help="build local review binaries only")
    from code_heavy import WEIGHTS
    parser.add_argument("--code-maximum", type=int, choices=WEIGHTS,
                        help="Use the optical Code trial with SemiBold or preview Bold")
    args = parser.parse_args()
    if args.code_maximum and not args.review_output:
        parser.error("--code-maximum requires --review-output")
    code_maximum = args.code_maximum or RECIPE["typography"].get("code", {}).get("code_maximum")
    with TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        code_build = args.code_build
        metropolitan_build = args.metropolitan_build
        donor_reviews = args.donor_reviews
        source_build = args.source_build
        source_families = {
            key: DATA["families"][key] | {"font": settings["font"], "version": settings["previous"]}
            for key, settings in RECIPE["typography"].items() if settings.get("source_rebuild")
        }
        if args.review_output:
            if donor_reviews is None:
                donor_reviews = args.review_output / "donor-reviews"
                build_donor_reviews(donor_reviews, scratch)
            build_current_review(donor_reviews, args.review_output, scratch, fontra=not args.no_fontra, code_maximum=code_maximum,
                                 families=source_families if RECIPE.get("width_review") else None)
            return
        if source_build is None and any(settings.get("source_rebuild")
                                        for settings in RECIPE["typography"].values()):
            source_build = scratch / "source-build"
            if donor_reviews is None:
                donor_reviews = scratch / "donor-reviews"
                build_donor_reviews(donor_reviews, scratch)
            build_current_review(donor_reviews, source_build, scratch, fontra=False, families=source_families,
                                 sans_fontra_return=RECIPE["typography"].get("sans", {}).get("fontra_return", False),
                                 downstream_fontra_return=RECIPE.get("downstream_fontra_return", False),
                                 optical_edges=RECIPE["typography"].get("code", {}).get("optical_edges", False),
                                 revised_forms=RECIPE["typography"].get("code", {}).get("revised_forms", False),
                                 aligned_g=RECIPE.get("aligned_g", False),
                                 code_maximum=code_maximum,
                                 unicode_aliases=RECIPE.get("unicode_aliases", True),
                                 balance_fractions=RECIPE.get("balance_fractions", True),
                                 width_review=RECIPE.get("width_review", False))
        if not donor_reviews and any(settings.get("donor_outline_review")
                                     for settings in RECIPE["typography"].values()):
            donor_reviews = scratch / "donor-reviews"
            build_donor_reviews(donor_reviews, scratch)
        if not metropolitan_build and any(settings.get("metropolitan_line_update")
                                          for settings in RECIPE["typography"].values()):
            from metropolitan_line_donor import build_donor
            from metropolitan_line_rebase import rebuild_families
            from metropolitan_line_update import build_review

            metropolitan_build = scratch / "review"
            metropolitan_build.mkdir()
            donor = build_donor(scratch / "donor")
            rebuild_families(scratch / "control")
            rebuild_families(scratch / "rebased", donor=donor)
            build_review(metropolitan_build, scratch, donor)
        code_settings = RECIPE["typography"].get("code", {})
        if not code_build and (code_settings.get("rebuild_code") or code_settings.get("working_spacing")):
            from code_gpos_compaction import build as build_code

            code_build = scratch / "code"
            code_build.mkdir()
            recipe = json.loads((ROOT / "recipes/code-rebuild.json").read_text())
            for option in ("delimiter_revision", "even_spread", "fixed_narrow_grid"):
                if code_settings.get(option):
                    recipe["layout_review"][option] = True
            if code_settings.get("working_spacing"):
                from code_working_spacing import SPACING_PATH, apply_compact_classes

                apply_compact_classes(recipe, json.loads(SPACING_PATH.read_text()))
            build_code(recipe, None, code_build)
        selections = {
            key: stage(key, RECIPE["typography"][key], scratch, code_build, metropolitan_build, donor_reviews, source_build)
            for key in RECIPE["families"]
        }
    selection_path = ROOT / "specimens/font-selections.json"
    existing = json.loads(selection_path.read_text()) if selection_path.exists() else {}
    selection_path.write_text(json.dumps(existing | selections, indent=2) + "\n")


if __name__ == "__main__":
    main()
