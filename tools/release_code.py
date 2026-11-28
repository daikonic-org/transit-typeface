"""Enable the reviewed Code layout and stamp the release faces."""

from itertools import product
from math import radians, tan

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables
import uharfbuzz as hb

from check_code_rebuild import shape
from code_receiver_texture import FEATURE as TEXTURE_FEATURE, HALF_WIDTH, add_texture
from code_weight_width_trial import WEIGHTS, name_trial
from code_width import code_cell_width, verify_width
from italic_returns import raw_outline
from release_metadata import stamp_release


def share_feature(font, table_name, source_tag, dest_tag):
    """Share the same lookup indices so either feature enables each lookup once."""
    table = font[table_name].table
    records = table.FeatureList.FeatureRecord
    source_index = next(i for i, entry in enumerate(records) if entry.FeatureTag == source_tag)
    source = records[source_index].Feature.LookupListIndex
    dest_index = next((i for i, entry in enumerate(records) if entry.FeatureTag == dest_tag), None)
    if dest_index is None:
        entry = otTables.FeatureRecord()
        entry.FeatureTag = dest_tag
        entry.Feature = otTables.Feature()
        entry.Feature.FeatureParams = None
        entry.Feature.LookupListIndex = []
        dest_index = len(records)
        records.append(entry)
    feature = records[dest_index].Feature
    feature.LookupListIndex = sorted(set(feature.LookupListIndex) | set(source))
    feature.LookupCount = len(feature.LookupListIndex)

    order = sorted(range(len(records)), key=lambda index: records[index].FeatureTag)
    indexes = {old: new for new, old in enumerate(order)}
    table.FeatureList.FeatureRecord = [records[i] for i in order]
    table.FeatureList.FeatureCount = len(records)
    for entry in table.ScriptList.ScriptRecord:
        languages = [entry.Script.DefaultLangSys, *(row.LangSys for row in entry.Script.LangSysRecord)]
        for language in filter(None, languages):
            active = set(language.FeatureIndex)
            if source_index in active:
                active.add(dest_index)
            language.FeatureIndex = sorted(indexes[index] for index in active)
            language.FeatureCount = len(active)
            if language.ReqFeatureIndex != 0xFFFF:
                language.ReqFeatureIndex = indexes[language.ReqFeatureIndex]


def release_font(source, version, *, italic, shift_intermediate_texture=False,
                 family="Daikonic Transit Code"):
    font = TTFont(source, recalcTimestamp=False)
    share_feature(font, "GSUB", "ss08", "calt")
    share_feature(font, "GPOS", "ss08", "kern")
    if not italic:
        add_texture(font, shift_intermediate=shift_intermediate_texture)
    name_trial(font, family, variable=True)
    stem = family.replace(" ", "")
    for instance in font["fvar"].instances:
        style = WEIGHTS[instance.coordinates["wght"]]
        if italic:
            style = "Italic" if style == "Regular" else f"{style} Italic"
        instance.subfamilyNameID = font["name"].addName(style)
        instance.postscriptNameID = font["name"].addName(f"{stem}-{style.replace(' ', '')}")
    stamp_release(font, "code", version)
    return font


def verify_release(font, path, prior, *, shift_intermediate_texture=False,
                   working_spacing=False, fixed_narrow_grid=False):
    verify_width(font, 600, fixed_narrow_grid=fixed_narrow_grid)
    with TTFont(prior) as baseline:
        assert set(baseline.getBestCmap()) <= set(font.getBestCmap())
        for table in ("GSUB", "GPOS"):
            tags = lambda face: {r.FeatureTag for r in face[table].table.FeatureList.FeatureRecord}
            retained = tags(baseline)
            if table == "GPOS" and not shift_intermediate_texture:
                retained.discard(TEXTURE_FEATURE)
            assert retained <= tags(font), (path, table)
    engine = hb.Font(hb.Face(path.read_bytes()))
    italic = bool(font["OS/2"].fsSelection & 1)
    shift = HALF_WIDTH // 2 if shift_intermediate_texture else 0
    textures = {
        "im": ("m.texture.wide", 0), "mi": ("m.texture.wide", 0),
        "imi": ("m.texture.wide", 0), "imx": ("m.texture.middle", -shift),
        "xmi": ("m.texture.middle", shift), "xmx": ("m", 0),
        "iwi": ("w.texture.wide", 0), ".w.": ("w.texture.wide", 0),
        "namespace": ("m.texture.middle", -shift), "window": ("w.texture.middle", shift),
    }
    expected = {
        "::": 1, "?.": 1, "!.": 1, "//": 1, "<=": 1, ">=": 1,
        "===": 2, "!==": 2, "->>": 2, "<<-": 2, "=>": 2, "...items": 7,
    }
    for weight, width in product((350, 375, 400, 450, 500), (94, 97, 100, 104, 108)):
        engine.set_variations({"wght": weight, "wdth": width})
        cell = code_cell_width(width, fixed_narrow_grid=fixed_narrow_grid)
        for sample, cells in expected.items():
            actual = shape(engine, sample, {})
            assert sum(row[2] for row in actual) == cells * cell, (path, sample, actual)
            assert actual == shape(engine, sample, {"ss08": True}), (path, sample)
        for sample, (glyph, offset) in textures.items():
            on, off = (shape(engine, sample, flags) for flags in ({}, {"ss04": True}))
            assert [row[2] for row in on] == [row[2] for row in off] == [cell] * len(sample)
            index = next(i for i, row in enumerate(off) if row[0] in {"m", "w"})
            if working_spacing:
                assert [row[4:] for row in on] == [row[4:] for row in off], (path, sample)
                offset = off[index][4]
            else:
                assert off[index][4] == 0, (path, sample, off)
            if italic:
                assert on == off
            else:
                assert on[index][0] == glyph and on[index][4] == offset, (path, sample)
                assert shape(engine, sample, {"ss03": True, "ss04": True}) == off
                assert all(".texture." not in row[0] for row in off)
        if working_spacing:
            offsets = lambda sample: [row[4] for row in shape(engine, sample, {})]
            assert offsets("exit")[0] - offsets("hexit")[1] == 8
            assert offsets("window")[-1] == -8 and offsets("window_width")[5] == 0
            if width == 100:
                assert offsets("windows")[-2] == 8 and offsets("sweep")[1] == -8
            assert offsets("ex") == [8, -8]
            assert offsets("command")[2:4] == [-8, 8 if italic else 12]
            for letter in "vwy":
                assert offsets("ni" + letter + "an")[1:4] == offsets("nixan")[1:4]


def verify_spacing_release(font, path, prior):
    from code_gpos_compaction import carets_at

    baseline, current = (hb.Font(hb.Face(source.read_bytes())) for source in (prior, path))
    angle = -tan(radians(font["post"].italicAngle))
    carets = font["GDEF"].table.LigCaretList.Coverage.glyphs
    with TTFont(prior) as reference:
        for weight, width in product((350, 375, 400, 450, 500), (94, 97, 100, 104, 108)):
            location = {"wght": weight, "wdth": width}
            for engine in (baseline, current):
                engine.set_variations(location)
            old, new = (face.getGlyphSet(location=location) for face in (reference, font))
            sizes = []
            for glyphs in (old, new):
                pen = BoundsPen(glyphs)
                glyphs["I"].draw(TransformPen(pen, (1, 0, -angle * width / 100, 1, 0, 0)))
                sizes.append(pen.bounds[2] - pen.bounds[0])
            assert abs(sizes[1] - sizes[0] - 32 * width / 100) <= 2, (location, sizes)
            for name in ("one", "n", "eacute"):
                shift = (new[name].width - old[name].width) / 2
                source = raw_outline(old, name).transform(translateX=shift)
                target = raw_outline(new, name)
                assert all(abs(a - b) <= 1 for a, b in zip(source.bounds, target.bounds, strict=True)), (
                    location, name
                )
            if width < 100:
                assert carets_at(font, location, carets) == carets_at(font, location | {"wdth": 100}, carets), location
            for token in ("?.", "!."):
                rows = shape(current, token, {})
                diamonds = [min((c.bounds for c in raw_outline(new, row[0]).contours), key=lambda b: b[1])
                            for row in rows]
                assert diamonds[0][1::2] == diamonds[1][1::2], (location, token, diamonds)
            for sample, glyph in (("IOI", "O.texture.wide"), ("KON", "O.texture.middle"), ("NON", "O"),
                                  ("FMF", "M.texture.wide"), ("JWF", "W.texture.wide")):
                assert shape(current, sample, {})[1][0] == glyph, (location, sample)
                assert shape(current, sample, {"ss04": True})[1][0] == sample[1], (location, sample)
            for sample, pair, expected in (("string", (0, 1), 16), ("other", (0, 1), 8),
                                           ("clash", (3, 4), 8), ("rotate", (1, 2), 0)):
                before, after = (shape(engine, sample, {}) for engine in (baseline, current))
                assert [row[:2] for row in before] == [row[:2] for row in after], (location, sample)
                left, right = pair
                effect = (before[right][4] - before[left][4]) - (after[right][4] - after[left][4])
                assert effect == expected, (location, sample, effect)
