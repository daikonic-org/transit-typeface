"""Recreate Sans-specific shapes from Metropolitan Line before weight generation."""

from copy import deepcopy
from math import hypot, radians, tan

import pathops
from fontTools.misc.roundTools import otRound
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

from compatibility import compatible_masters
from dot_palette import indices
from font_feature_tools import (add_features, append_glyph, expanded_variations,
                                label_stylistic_set, sync_variable_advances)
from hook_ligature_study import op, rect
from italic_returns import raw_outline
from metropolitan_line_donor import replace_donor_outline
from sans_baseline_trial import DOT, build_variations, clear_hints, install, normalised_box, subset_contours
from sans_diamond_punctuation import CROWN_SIDES
from sans_weight_refinement import fitting_context


ARCHIVAL_ARTWORK = ("uni2619", "uni2766", "uni2767")
SENTENCE_MARKS = ("question", "questiondown", "exclam", "exclamdown",
                  "exclamdbl", "uni2047", "uni2048", "uni2049")
LETTER_PAIRS = (("p", "q"), ("d", "b"))
ARROWS = ("←↑→↓↔↕", "⇐⇑⇒⇓⇔⇕")

METROPOLITAN_ARROWS = {name + ".metropolitan": name for name in ("arrowleft", "arrowright")}
ARROW_FEATURE = "ss10"
ARROW_LABEL = "Metropolitan Line Arrows"


def add_arrow_alternates(font, donor):
    for alternate, base in METROPOLITAN_ARROWS.items():
        glyph = deepcopy(donor["glyf"][base])
        clear_hints(glyph)
        append_glyph(font, alternate, glyph, [], font["hmtx"][base][0], base)
    sync_variable_advances(font, METROPOLITAN_ARROWS)


def register_arrow_feature(font):
    records = font["GSUB"].table.FeatureList.FeatureRecord
    if any(record.FeatureTag == ARROW_FEATURE for record in records):
        raise ValueError(f"{ARROW_FEATURE} already exists")
    rules = " ".join(f"sub {base} by {alternate};" for alternate, base in METROPOLITAN_ARROWS.items())
    add_features(font, f"feature {ARROW_FEATURE} {{ {rules} }} {ARROW_FEATURE};")
    label_stylistic_set(font, ARROW_FEATURE, ARROW_LABEL)


def shared_diamond(donor):
    """Take the cardinal points from the donor's dot and normalize its proportions."""
    glyph = deepcopy(donor["glyf"]["uni0307"])
    (left, right), (bottom, top) = normalised_box(glyph.coordinates)
    middle_x = (left + right) / 2
    middle_y = next(y for x, y in glyph.coordinates if x == left)
    diameter = 140
    if len(glyph.coordinates) != 4 or not all(flag & 1 for flag in glyph.flags):
        raise ValueError("Expected the Metropolitan Line diamond to have four straight sides")
    points = []
    for x, y in glyph.coordinates:
        dx = (x - middle_x) * diameter / (right - left)
        dy = (y - middle_y) * (diameter - 1) / (top - bottom)
        points.append((otRound(dx), otRound(dy)))
    start = max(range(len(points)), key=lambda i: points[i][1])
    glyph.coordinates = GlyphCoordinates(points[start:] + points[:start])
    return glyph


def one_with_sharp_cap(donor):
    """Retain the straight stem and set the Sans 40° cap from the donor's top tip."""
    glyph = deepcopy(donor["glyf"]["one"])
    (left, right), (_, top) = normalised_box(glyph.coordinates)
    shoulder = max(i for i, (x, y) in enumerate(glyph.coordinates) if x == left and y > 0)
    glyph.coordinates[shoulder] = (left, otRound(top - (right - left) * tan(radians(40))))
    return glyph


def sentence_body(donor, name, dot_count):
    """Keep the native curves and remove exactly the detected dot contours."""
    glyph = donor["glyf"][name]
    dots = indices(donor, name)
    if len(dots) != dot_count:
        raise ValueError(f"Expected {dot_count} donor dots in {name}, found {len(dots)}")
    body, _ = subset_contours(glyph, {group[-1] for group in dots})
    return body


def curved_head(tip, half_height, stroke):
    """Use the approved concave skeleton and clip shafts at its front edge."""
    depth = half_height * .85
    wing = half_height * 1.16
    control_y = half_height * .40
    cap = stroke / 2 * (depth * .35) / hypot(depth * .35, wing - control_y)
    terminal_y = wing - cap
    centerline = pathops.Path()
    pen = centerline.getPen()
    pen.moveTo((-depth, terminal_y))
    pen.qCurveTo((-depth * .65, control_y), (0, 0))
    pen.qCurveTo((-depth * .65, -control_y), (-depth, -terminal_y))
    pen.endPath()
    head = pathops.Path(centerline)
    head.stroke(stroke, pathops.LineCap.BUTT_CAP, pathops.LineJoin.MITER_JOIN, 8)
    head = pathops.simplify(head, fix_winding=True, clockwise=True)
    front = pathops.Path()
    pen = front.getPen()
    pen.moveTo((-10000, wing))
    pen.lineTo((-depth, terminal_y))
    pen.qCurveTo((-depth * .65, control_y), (0, 0))
    pen.qCurveTo((-depth * .65, -control_y), (-depth, -terminal_y))
    pen.lineTo((-10000, -wing))
    pen.closePath()
    front = op(front, head)
    shift = tip - head.bounds[2]
    return head.transform(translateX=shift), front.transform(translateX=shift)


def arrow_outline(length, stroke, bands, *, both):
    half = 235
    if both:
        head, _ = curved_head(0, half, stroke)
        length = max(length, -2 * head.bounds[0] + 20)
    left, tip = -length / 2, length / 2
    head, front = curved_head(tip, half, stroke)
    if both:
        head = op(head, head.transform(-1, 0, 0, 1, 0, 0))
        front = op(front, front.transform(-1, 0, 0, 1, 0, 0), pathops.PathOp.INTERSECTION)
    for bottom, top in bands:
        rail = op(rect(left, bottom, tip, top), front, pathops.PathOp.INTERSECTION)
        head = op(head, rail)
    head.convertConicsToQuads()
    return head


def equal_strokes(glyphs):
    bars = sorted((path.bounds[1], path.bounds[3]) for path in raw_outline(glyphs, "equal").contours)
    (lower, first), (last, upper) = bars
    axis = (lower + upper) / 2
    stroke = ((first - lower) + (upper - last)) / 2
    return axis, stroke, [((-stroke / 2, stroke / 2),), tuple((lo - axis, hi - axis) for lo, hi in bars)]


def arrow_family(font, donor):
    """Use the current equals masters for the shaft weight, axis and double-rail gap."""
    _, _, _, _, model, masters, _ = fitting_context(font)
    measures = [equal_strokes(glyphs) for glyphs in masters]
    cmap = font.getBestCmap()
    source_cmap = donor.getBestCmap()
    names = []
    for index, family in enumerate(ARROWS):
        for char in family:
            name = cmap[ord(char)]
            vertical = char in "↑↓↕⇑⇓⇕"
            both = char in "↔↕⇔⇕"
            advance = font["hmtx"][name][0]
            source_name = source_cmap.get(ord(char), name)
            draft_advance = donor["hmtx"].metrics.get(source_name, (advance, 0))[0]
            length = 690 if vertical else draft_advance - 130
            paths = []
            for axis, stroke, bands in measures:
                path = arrow_outline(length, stroke, bands[index], both=both)
                if vertical:
                    sign = -1 if char in "↓⇓" else 1
                    path = path.transform(0, sign, -1, 0, 0, 0)
                elif char in "←⇐":
                    path = path.transform(-1, 0, 0, 1, 0, 0)
                if not path.clockwise:
                    path = pathops.simplify(path, fix_winding=True, clockwise=True)
                paths.append(path.transform(translateX=advance / 2, translateY=axis))
            glyphs, missing = compatible_masters(paths)
            if missing:
                raise ValueError(f"Arrow construction changed the contours of {name}")
            variations = build_variations(model, [glyph.coordinates for glyph in glyphs],
                                          expanded_variations(font, name))
            install(font, name, glyphs[0], variations)
            names.append(name)
    return names


def rebuild_sources(font, donor):
    """Replace legacy drawings while retaining advances and live attachments."""
    originals = ("l", "y", "zero", "at", "bullet", "p", "q", *ARCHIVAL_ARTWORK, *CROWN_SIDES)
    for name in originals:
        replace_donor_outline(font, name, deepcopy(donor["glyf"][name]), 0)
    replace_donor_outline(font, "one", one_with_sharp_cap(donor), 0)
    replace_donor_outline(font, DOT, shared_diamond(donor), 0)

    bodies = {}
    for name in SENTENCE_MARKS:
        body, *dots = font["glyf"][name].getComponentNames(font["glyf"])
        if any(dot != DOT for dot in dots):
            raise ValueError(f"Expected shared diamond components in {name}")
        replace_donor_outline(font, body, sentence_body(donor, name, len(dots)), 0)
        bodies[name] = body

    add_arrow_alternates(font, donor)

    return {
        "arrow_alternates": METROPOLITAN_ARROWS,
        "direct_sources": list(originals),
        "transformed_sources": {"one": "one", DOT: "uni0307"},
        "sentence_bodies": bodies,
        "mirror_pairs": LETTER_PAIRS,
    }
