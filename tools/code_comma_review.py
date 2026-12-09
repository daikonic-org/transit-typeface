"""Build and verify the approved comma in upright and italic Transit Code."""

from argparse import ArgumentParser
from itertools import product
from pathlib import Path
from shutil import copyfile

from fontTools.ttLib import TTFont
import uharfbuzz as hb

from audit import shape_from_glyphs
from bundle_release import sanitize
from check_code_rebuild import shape
from code_backtick import SOURCE
from code_comma import adopt_comma
from glyph_proof import proof_instances, sheet
from metropolitan_line_rebase import STYLES, face_name
from render_svg import render, render_pdf
from sans_donor_review import name_review_face, preset_locations
from specimens import ROOT


FAMILY = "Daikonic Transit Code Comma Review"
MARKS = {
    "period": "Period",
    "comma": "Comma",
    "colon": "Colon",
    "semicolon": "Semicolon",
    "quotesingle": "Apostrophe",
    "quoteleft": "Opening single",
    "quoteright": "Closing single",
    "quotedblleft": "Opening double",
    "quotedblright": "Closing double",
    "quotesinglbase": "Low single",
    "quotedblbase": "Low double",
}
SAMPLES = ('items.map((x, y) => x + y);', '‘one’, ‘two’; “yes”, “no”.', "‚one‘, „two“")
UPDATES = set(MARKS) - {"period", "colon", "quotesingle"}


def verify(source, target):
    engines = [hb.Font(hb.Face(path.read_bytes())) for path in (source, target)]
    with TTFont(source) as before, TTFont(target) as after:
        for tag in ("cmap", "GSUB", "GPOS", "GDEF", "HVAR", "STAT"):
            assert before.getTableData(tag) == after.getTableData(tag), tag
        assert before.getGlyphOrder() == after.getGlyphOrder()
        assert [i.coordinates for i in before["fvar"].instances] == [
            i.coordinates for i in after["fvar"].instances]
        assert after["glyf"]["comma"].numberOfContours == 1
        assert after["glyf"]["comma"].endPtsOfContours == [len(after["glyf"]["comma"].coordinates) - 1]
        for tag in ("wght", "wdth", "XHGT"):
            old, = (axis for axis in before["fvar"].axes if axis.axisTag == tag)
            new, = (axis for axis in after["fvar"].axes if axis.axisTag == tag)
            assert (old.minValue, old.defaultValue, old.maxValue) == (new.minValue, new.defaultValue, new.maxValue)
        locations = preset_locations(after)
        locations.extend({"wght": weight, "wdth": width, "XHGT": 540}
                         for weight, width in product((275, 325, 375, 450), (97, 100, 104)))
        for location in locations:
            for engine in engines:
                engine.set_variations(location)
            for sample in SAMPLES:
                for features in ({}, {"calt": False}, {"kern": False}):
                    assert shape(engines[0], sample, features) == shape(engines[1], sample, features), location
            old, new = (font.getGlyphSet(location=location) for font in (before, after))
            for name in MARKS:
                assert old[name].width == new[name].width, (location, name)
                a, b = (shape_from_glyphs(gs, name) for gs in (old, new))
                if name in UPDATES:
                    assert a.area != b.area, (location, name)
                    assert abs(a.bounds[1] - b.bounds[1]) <= 1.1, (location, name, a.bounds, b.bounds)
                    assert abs(a.bounds[3] - b.bounds[3]) <= 1.1, (location, name, a.bounds, b.bounds)
                else:
                    assert a == b, (location, name)
            comma = shape_from_glyphs(new, "comma")
            assert len(list(comma.contours)) == 1, location
        return len(locations)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    pages = []
    for style in STYLES:
        label = "Italic" if style else "Upright"
        source = SOURCE / face_name("code", style)
        target = args.output / f"{FAMILY.replace(' ', '')}{style}-VF.ttf"
        with TTFont(source, recalcTimestamp=False) as font:
            assert adopt_comma(font) == UPDATES
            name_review_face(font, FAMILY)
            sanitize(font)
            font.save(target)
        count = verify(source, target)
        print(f"Verified {label} at {count} locations", flush=True)
        with TTFont(target) as font:
            location, weights = proof_instances(font, {"wdth": 100})
            if not any(weight == 300 for _, _, weight in weights):
                weights.append(("Weight 300", font.getGlyphSet(location=location | {"wght": 300}), 300))
                weights.sort(key=lambda row: row[2])
            page = args.output / f"Code Comma Proof {label}.svg"
            sheet(font, "Component 85 · 8-unit cutback", list(MARKS.items()), weights, page,
                  family=f"Daikonic Transit Code · {label}", location=location)
        render(page, scale=2, pdf=False)
        pages.append(page)
    render_pdf(pages, args.output / "Code Comma Proof.pdf")
    for name in ("OFL.txt", "NOTICE.txt"):
        copyfile(ROOT / name, args.output / name)


if __name__ == "__main__":
    main()
