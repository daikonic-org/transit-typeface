"""Rebuild both donor versions through Transit and project their changes into the release."""

from collections import defaultdict
from copy import deepcopy
from functools import partial
import json

from fontTools.misc.fixedTools import floatToFixedToFloat
from fontTools.ttLib import TTFont

from build_sans_italic import build_fonts
from build_system import build as build_system
from code_comma import adopt_comma
from code_foundation import straighten_hash_stems
from code_gpos_compaction import add_code_width, layout_faces
from code_punctuation_ink import add_punctuation_ink
from code_syntax_build import align_hash_bridge
from code_x_height_trial import add_axis, add_outlines
from extend_light_weight import extend_light_weight, narrow_light_code
from font_feature_tools import append_glyph, append_variation_rows, expanded_variations, sync_variable_advances
from metropolitan_line_donor import donor_changes, outline_signature
from specimens import DATA, ROOT
from system_italic import keep_ligatures_joined, make_italic
from system_tabular_grid import fit_tabular_grid
from system_width import add_system_width
from kern_clearance import adjustment, lookup_rows

STYLES = ("", "-Italic")


def face_name(family, style):
    return DATA["families"][family]["stem"] + style + "-VF.ttf"


def system_faces(sans, *, fixed_ink=(), legacy_y=True, legacy_drawings=False):
    with TTFont(sans) as source:
        upright, _, _ = build_system(source, legacy_y=legacy_y, legacy_f_crown=legacy_drawings)
    italic = make_italic(upright, fixed_ink=fixed_ink, native_returns=not legacy_drawings)
    add_system_width(upright, fixed_ink=fixed_ink)
    for font, style in zip((upright, italic), STYLES, strict=True):
        fit_tabular_grid(font)
        extend_light_weight(font)
        if style and not legacy_drawings:
            keep_ligatures_joined(font)
        yield style, font


def code_faces(sans, *, released_drawings=False, italic_component_names=None, legacy_drawings=False):
    recipe = json.loads((ROOT / "recipes/code-rebuild.json").read_text())
    recipe["fonts"]["sans"] = str(sans).removesuffix("-VF.ttf")
    recipe["alphabet_review"]["legacy_hash_stems"] = legacy_drawings
    recipe["layout_review"]["legacy_italic_returns"] = legacy_drawings
    if legacy_drawings:
        recipe["alphabet_review"].pop("width_adjustments", None)
    if released_drawings:
        recipe["layout_review"]["delimiter_revision"] = True
    cell = recipe["alphabet_review"]["cell"]
    boundaries = recipe["layout_review"]["edge_spacing"]
    for style, suffix, font in layout_faces(recipe, spread_glyph=False):
        add_code_width(font, cell, boundaries=boundaries[style]["boundaries"], fixed_narrow_grid=True,
                       component_names=italic_component_names if suffix else None)
        if released_drawings:
            # Code 1.5 applies the punctuation ink pass before extending the
            # weight axis. Applying it afterward changes the blended deltas.
            add_punctuation_ink(font)
        extend_light_weight(font)
        narrow_light_code(font)
        add_outlines(font, add_axis(font))
        if not legacy_drawings:
            # Axis extension rounds the coordinates again after the master fit.
            straighten_hash_stems(font)
        align_hash_bridge(font)
        adopt_comma(font)
        yield suffix, font


def rebuild_families(output, donor=None):
    italic, report = build_fonts(output / "sans", version="1.3.2", donor=donor)
    sans = italic.parent / face_name("sans", "")
    # Downstream builders use the existing Sans 300–600 recipe. Thin is added to
    # each face only after its family-specific axes and outlines are constructed.
    # This comparison recreates the sources of the published Metropolitan update.
    builds = (("system", partial(system_faces, legacy_drawings=True)),
              ("code", partial(code_faces, legacy_drawings=True)))
    for family, build in builds:
        path = output / family
        path.mkdir(parents=True)
        for style, font in build(sans):
            font.save(path / face_name(family, style))
    for style in STYLES:
        path = sans.parent / face_name("sans", style)
        with TTFont(path, recalcTimestamp=False) as font:
            extend_light_weight(font)
            font.save(path)
    return report.get("donor", {})


def delta_rows(font, name):
    return {
        tuple((tag, tuple(floatToFixedToFloat(value, 14) for value in region))
              for tag, region in support): coordinates
        for support, coordinates in expanded_variations(font, name).items()
        if any(point != (0, 0) for point in coordinates)
    }


def axes(font):
    return [(axis.axisTag, axis.minValue, axis.defaultValue, axis.maxValue)
            for axis in font["fvar"].axes]


def copy_advances(target, source, names):
    """Reuse rebuilt HVAR rows without reindexing any current release rows."""
    if not names:
        return
    other = source["HVAR"].table
    original = target["HVAR"].table
    store = deepcopy(other.VarStore)
    offset = len(original.VarStore.VarData) << 16
    assert original.AdvWidthMap is not None
    assert all(getattr(other, field, None) is None and getattr(original, field, None) is None
               for field in ("LsbMap", "RsbMap"))
    for name in names:
        index = other.AdvWidthMap.mapping[name] if other.AdvWidthMap else source.getGlyphID(name)
        original.AdvWidthMap.mapping[name] = index if index == 0xFFFFFFFF else offset + index
    append_variation_rows(original.VarStore, store)
    sync_variable_advances(target, names)


def rebuild_changes(before, after):
    changes = set(donor_changes(before, after))
    changes.update(name for name in before.getGlyphOrder() if delta_rows(before, name) != delta_rows(after, name))
    return changes


def project_rebuild(target, before, after, family, *, regenerated_variations=(), additions=None, retired=()):
    assert axes(before) == axes(after) == axes(target)
    names = set(target.getGlyphOrder())
    changes = rebuild_changes(before, after)
    updated, retained, advances = [], [], []
    # Put constituents into the font before recomputing bounds for their composites.
    for name in retired:
        if name in names:
            raise ValueError(f"Retired {family} glyph {name} is in the release")
    for name in sorted(changes - set(retired), key=lambda name: (after["glyf"][name].isComposite(), name)):
        if name not in names:
            raise ValueError(f"Rebuilt {family} glyph {name} is missing from the release")
        regular = outline_signature(before["glyf"][name])
        if regular != outline_signature(target["glyf"][name]):
            if family != "code":
                raise ValueError(f"Release outline differs from the {family} rebuild for {name}")
            retained.append(name)
            continue
        if (name not in regenerated_variations and not name.endswith(".tnum")
                and delta_rows(before, name) != delta_rows(target, name)):
            raise ValueError(f"Release variation differs from the {family} rebuild for {name}")
        glyph = deepcopy(after["glyf"][name])
        if glyph.isComposite():
            assert all(part.glyphName in names for part in glyph.components)
        target["glyf"][name] = glyph
        target["gvar"].variations[name] = deepcopy(after["gvar"].variations[name])
        new_width, bearing = after["hmtx"][name]
        if family == "code":
            assert target["hmtx"][name][0] == new_width
        else:
            advances.append(name)
        target["hmtx"][name] = new_width, bearing
        updated.append(name)
    copy_advances(target, after, advances)
    if additions:
        for name, source in additions.items():
            if name in names or name not in after["glyf"] or source not in names:
                raise ValueError(f"Invalid donor alternate {name} for {source}")
            append_glyph(target, name, deepcopy(after["glyf"][name]), deepcopy(after["gvar"].variations[name]),
                         target["hmtx"][source][0], source)
        sync_variable_advances(target, additions)
    return {"updated_outlines_or_metrics": updated, "retained_code_drawings": retained}


def donor_kern(font):
    layout = font["GPOS"].table
    language = next(record.Script.DefaultLangSys for record in layout.ScriptList.ScriptRecord
                    if record.ScriptTag == "latn")
    features = [layout.FeatureList.FeatureRecord[index] for index in language.FeatureIndex]
    route = next(record.Feature.LookupListIndex for record in features if record.FeatureTag == "kern")
    result = defaultdict(list)
    for index in route:
        for name, rows in lookup_rows(layout.LookupList.Lookup[index], None).items():
            result[name].append(rows)
    return result


def kern_updates(donor):
    with TTFont(donor[0]) as before, TTFont(donor[1]) as after:
        old, new = map(donor_kern, (before, after))
        values = []
        for left in sorted(old.keys() | new.keys()):
            for right in before.getGlyphOrder():
                delta = sum(adjustment(rows, right) for rows in new.get(left, ()))
                delta -= sum(adjustment(rows, right) for rows in old.get(left, ()))
                if delta:
                    values.append((left, right, delta))
        return values
