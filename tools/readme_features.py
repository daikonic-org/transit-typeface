"""Generate real-font comparisons for the README and feature reference."""

from contextlib import ExitStack
from copy import deepcopy
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import html
import json
import re
import xml.etree.ElementTree as ET
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from PIL import Image, ImageChops
import uharfbuzz as hb
from specimens import ROOT, DATA, Panel, specimen_families, weight_location
from code_logic_shortcuts import COMMANDS, glyph_name
from code_glyph_names import sequence_name
from code_binary_ligatures import binary_ligature_names
from code_compact_build import CONTEXT_PAIRS, DIRECT, LOOSE_NAMES
from code_gpos_lateral import split_advance
from code_lifetime_accent import ACCENT, FEATURE as LIFETIME_FEATURE
from code_operator_review import COMMENT_SPACE, SHIFT_SPACE
from code_math import ARROWS, BIDIRECTIONAL_ARROWS, COMPARISONS
from code_compact_operators import CELL, LOOSE_GLYPHS, SAVED_CELL_GLYPHS
from feature_routing import COMPACT_SUFFIX, COMPACTION, LOGIC, LOOSE_EQUALITY, SPACED_SUFFIX
from code_fractions import FITTED_SLASH, MIXED_WHOLE_PREFIX

OUT = ROOT / "specimens/features"
REFERENCE = ROOT / "docs/features.md"
ASSET_LINK = "../specimens/features"
ANIMATION_WIDTH = 720
HEADER_HEIGHT = 44
FEATURE_ROW_HEIGHT = 52
AXIS_ROW_HEIGHT = 68
AXIS_LINE_HEIGHT = 40
FEATURE_DURATIONS = (1700, 2400)
AXIS_FRAME_COUNT = 31
AXIS_SWEEP = (40,) * (AXIS_FRAME_COUNT - 2)
AXIS_DURATIONS = (850, *AXIS_SWEEP, 1000, *AXIS_SWEEP)
FEATURE_DEMOS = (
    ("sans", "hooks", "Hooked ligatures"),
    ("system", "tabular", "Tabular figures"),
    ("system", "fractions", "Fractions"),
    ("code", "coding-ligatures", "Coding ligatures"),
    ("code", "optical", "Contextual spacing"),
    ("code", "texture-healing", "Texture healing"),
    ("code", "spaced-reductions", "Self-aligning ligatures"),
    ("code", "hairline-delimiters", "Hairlining"),
)
SELF_ALIGNING_GROUPS = (
    ("Equality", 2, ("x == y", "x === y")),
    ("Inequality", 2, ("x != y", "x !== y")),
    ("Assignment / ≤", 1, ("x = y", "x := y", "x <= y")),
    ("Coalescing / shift", 2, ("x ??= y", "n >>> 2")),
)
ARROW_DEMO_TOKENS = ("->", "->>", "=>", "<-", "<<-", "<->", "<=>")
DEMO_COLUMNS = {
    "coding-ligatures": (("  ".join(ARROW_DEMO_TOKENS), "==  !=  ===  !==  <=  >="),),
    "texture-healing": (("emit   window   VOID", "maximum;   maximum,  window."),),
    "fractions": (("3/8   1/10   0/3   123/345",),),
    "optical": (("string  const  text  snake_case",),),
    "spaced-reductions": tuple(samples for _, _, samples in SELF_ALIGNING_GROUPS),
}
DEMO_FLAGS = {
    "coding-ligatures": (
        {"liga": True, COMPACTION: True}, {"liga": False, COMPACTION: True},
    ),
    "optical": ({"kern": True}, {"kern": False}),
}
AXIS_DEMOS = (
    ("wght", "Weight", "Notify, file, and sign"),
    ("wdth", "Width", "finish  shift  signal"),
    ("opsz", "Optical size", "window.innerWidth   window"),
    (
        "XHGT", "X-height",
        "fn ok<T>(x: T) -> bool {\n  ops::get::<T>(x) <= 1\n}",
    ),
)
# GitHub provides pause and replay controls for these looping GIFs.
ANIMATION_LOOP = 0
ON = {"calt": True, "liga": True, "clig": True}
OFF = {"calt": False, "liga": False, "clig": False, "kern": False}
PROPORTIONAL_FRACTIONS = ("fractions", "Fractions / frac", "3/8  ⅜  1/10  ⅒  14‰", {"frac": True}, {"frac": False})
# Each row defines its sample and actual feature switch once for both rendering
# and README generation. Permanent designs use one Book-weight sample.
FEATURES = {
    "sans": [
        ("standard", "Standard ligatures", "fi fl", {"liga": True}, {"liga": False}),
        ("hooks", "Hooked combinations / dlig", "ai li", {"dlig": True}, {"dlig": False}),
        PROPORTIONAL_FRACTIONS,
    ],
    "system": [
        ("standard", "Standard ligatures", "fi fl", {"liga": True}, {"liga": False}),
        (
            "tabular",
            "Tabular figures",
            "11:11  08:48  248",
            {"tnum": True},
            {"tnum": False},
        ),
        PROPORTIONAL_FRACTIONS,
    ],
    "code": [
        (
            "case", "Cap-height alignment / case", "a + b  A + B  (a)  (A)",
            {"case": True}, {"case": False},
        ),
        (
            "paired-stems", "Paired stems / liga", "coffee letter bell",
            {"liga": True}, {"liga": False},
        ),
        (
            "texture-healing", "Texture healing", "imi imx xmi .w. FMF IOI JWF",
            {"ss04": False}, {"ss04": True},
        ),
        (
            "hairline-delimiters", "Delimiters", "|w| (x) [x] {x}  a | b",
            {"ss07": True}, {"ss07": False},
        ),
        (
            "hairline-scope", "Scope and generics", "path::item::<T>",
            {"ss07": True}, {"ss07": False},
        ),
        ("rust-inference", "Rust inference placeholders", "<'_> <_> <[_]>", ON, OFF),
        ("rust-turbofish", "Rust turbofish", "::<T> ::<_> ::<[_]>", ON, OFF),
        (
            "logic-not",
            "Logical negation / cv02",
            "!p !!p != !== !.",
            {**ON, LOGIC: True},
            {**ON, LOGIC: False},
        ),
        ("arrows", "Arrows", "-> ->> => <- <<- <-> <=>", ON, OFF),
        ("comparisons", "Comparisons", "== === != !== <= >=", ON, OFF),
        ("binary", "Binary operators / liga", "?? ??= ?= &&  x || y",
         {"liga": True, COMPACTION: True}, {"liga": False, COMPACTION: True}),
        ("shifts", "Bit shifts / liga", "n << 2  n >> 2  n <<< 2  n >>> 2",
         {"liga": True, COMPACTION: True}, {"liga": False, COMPACTION: True}),
        ("shift-assignment", "Compound assignments / ss09", "x &&= y  n <<= 2  n >>= 2",
         {COMPACTION: False}, {COMPACTION: True}),
        ("haskell", "Haskell operators / liga", "f <$> x   f >=> g   k =<< m",
         {"liga": True}, {"liga": False}),
        ("fsharp", "F# pipelines / liga", "x |> f   f <| x   (x,y) ||> f",
         {"liga": True}, {"liga": False}),
        ("fractions", "Fractions / frac", "1/2    123/345    14‰",
         {"frac": True}, {"frac": False}),
        ("mixed-fractions", "Mixed numbers / ss09", "2 ⅜   12 ½",
         {COMPACTION: False}, {COMPACTION: True}),
        ("spaced-reductions", "Spaced cell reductions / ss09", "x := y  x ??= y  n >>> 2",
         {COMPACTION: False}, {COMPACTION: True}),
        ("scope", "Scope separator", "::", ON, OFF),
        ("access", "Optional / non-null access", "?. !.", ON, OFF),
        ("interpolation", "Interpolation / expansion", "${ $[ $(", ON, OFF),
        ("nested-delimiters", "Nested delimiters", "((x)) [[x]] {{x}} ([{x}])", ON, OFF),
        ("ranges", "Ranges and dot assignment", "1..5  x .= y", ON, OFF),
        ("ellipsis", "Three-character ellipsis", "...", ON, OFF),
        ("spread", "Rest and spread", "[...items]  f(x,...rest)  f(x, ...rest)", ON, OFF),
        ("assignment", "Assignment / turnstiles", ":= |= |-", ON, OFF),
        ("hashes", "Hash groups", "## ### #### ##### ######", ON, OFF),
        ("lifetimes", "Rust lifetime accents / cv04", "&'a <'i, 'j> 'static",
         {LIFETIME_FEATURE: True}, {LIFETIME_FEATURE: False}),
        ("lifetime-literals", "Lifetimes / character literals", "&'a 'a' '_'",
         {LIFETIME_FEATURE: True}, {LIFETIME_FEATURE: False}),
        ("logic", "Logic / cv02", "<> []", {**ON, LOGIC: True}, {**ON, LOGIC: False}),
        (
            "logic-order",
            "Empty nested Logic order / cv02",
            "[<>] <[]>",
            {**ON, LOGIC: True},
            {**ON, LOGIC: False},
        ),
        (
            "pipe-delimiters",
            "Contextual pipe delimiters",
            "|x| map(|x| x) a | b",
            ON,
            OFF,
        ),
        ("generics", "Comparison / generic context", "a <> b Vec<>T Vec<Vec<T>>", ON, OFF),
        ("optical", "Contextual optical placement", "string extra text", ON, OFF),
        ("at-repeat", "Repeated at-symbol fitting", "@@ @@@", ON, OFF),
    ],
}


@lru_cache(maxsize=3)
def proof_engine(font):
    data = BytesIO()
    font.save(data)
    h = hb.Font(hb.Face(data.getvalue()))
    h.scale = (font["head"].unitsPerEm,) * 2
    return h


def bind(panel, font):
    panel.instances[400] = (font, proof_engine(font))


def shaped(font, text, features):
    h = proof_engine(font)
    b = hb.Buffer()
    b.add_str(text)
    b.guess_segment_properties()
    hb.shape(h, b, features)
    return [
        (font.getGlyphName(g.codepoint), p.x_advance, p.x_offset, p.y_offset)
        for g, p in zip(b.glyph_infos, b.glyph_positions)
    ]


def cell(key, font, text, features):
    p = Panel(key, DATA["families"]["code"])
    bind(p, font)
    p.text(text, 14, 37, 31, 400, "#101712", features=features, max_width=430)
    return p.body()


def svg(body, title, width=460, height=58):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img"><title>{html.escape(title)}</title><rect width="100%" height="100%" fill="#EEECD9"/>{body}</svg>'


def image(name, alt):
    return f'<img src="{ASSET_LINK}/{name}.svg" width="460" alt="{html.escape(alt,quote=True).replace(chr(124),"&#124;")}">'


def animation_label(value, x, y, *, fill="#194454", size=17, align="start", bold=False):
    weight = "700" if bold else "400"
    return (
        f'<text x="{x}" y="{y}" fill="{fill}" font-family="sans-serif" '
        f'font-size="{size}" text-anchor="{align}" font-weight="{weight}">{html.escape(value)}</text>'
    )


def animation_header(label, state, *, accent=None):
    elements = [
        f'<rect width="{ANIMATION_WIDTH}" height="{HEADER_HEIGHT}" fill="#194454"/>',
        animation_label(label, 24, 28, fill="#fff", bold=True),
    ]
    if accent is not None:
        elements.append(f'<rect width="6" height="{HEADER_HEIGHT}" fill="{accent}"/>')
        badge = "#236343" if state == "ON" else "#9b332b"
        elements.append(
            f'<rect x="{ANIMATION_WIDTH - 88}" y="7" width="64" height="30" rx="4" fill="{badge}"/>'
        )
        elements.append(animation_label(state, ANIMATION_WIDTH - 56, 28, fill="#fff", align="middle", bold=True))
    else:
        elements.append(animation_label(state, ANIMATION_WIDTH - 24, 28, fill="#fff", align="end"))
    return "".join(elements)


def self_aligning_advance_label(font, samples, flags, target_cells):
    counts = set()
    for sample in samples:
        cells = len(sample.split()[1]) if target_cells is None else target_cells
        advance = sum(width for _, width, *_ in shaped(font, sample, flags))
        assert advance == CELL * (cells + 4), (sample, flags)  # Two operands and two spaces.
        counts.add(cells)
    sizes = " or ".join(map(str, sorted(counts)))
    unit = "cell" if counts == {1} else "cells"
    return f"{sizes} {unit}" + (" each" if len(counts) == 1 else "")


def feature_animation(key, slug, title, font):
    row = next((row for row in FEATURES[key] if row[0] == slug), None)
    columns = DEMO_COLUMNS[slug] if slug in DEMO_COLUMNS else ((row[2],),)
    on, off = DEMO_FLAGS[slug] if slug in DEMO_FLAGS else row[3:5]
    assert any(shaped(font, sample, on) != shaped(font, sample, off)
               for samples in columns for sample in samples), slug
    show_arrow_advances = slug == "spaced-reductions"
    groups = (
        *SELF_ALIGNING_GROUPS,
        ("Arrows", 2, tuple(f"x {token} y" for token in ARROW_DEMO_TOKENS)),
    ) if show_arrow_advances else ()
    label_height = 46 if groups else 0
    groups_bottom = HEADER_HEIGHT + label_height + FEATURE_ROW_HEIGHT * max(map(len, columns)) + 8
    arrow_row_height = 30
    arrow_baseline = HEADER_HEIGHT + label_height + 38
    height = (arrow_baseline + (len(ARROW_DEMO_TOKENS) - 1) * arrow_row_height + 20
              if show_arrow_advances else groups_bottom)
    config = DATA["families"][key]
    label = f"{key.title()} · {title}"
    frames = []
    advance_examples = []
    for step, (state, flags) in enumerate((("OFF", off), ("ON", on))):
        group_labels = [
            (name, self_aligning_advance_label(font, samples, flags, cells if state == "ON" else None))
            for name, cells, samples in groups
        ]
        if group_labels:
            advance_examples.append(f"{state.title()} shows " + ", ".join(f"{name} at {cells}" for name, cells in group_labels))
        panel = Panel(f"motion-{step}", config)
        bind(panel, font)
        body = [animation_header(label, state, accent=config["color"])]
        column_width = (ANIMATION_WIDTH - 48) / (len(columns) + int(show_arrow_advances))
        for column, samples in enumerate(columns):
            x = 24 + column * column_width
            if group_labels:
                name, cells = group_labels[column]
                body.append(animation_label(name, x, HEADER_HEIGHT + 23, size=13, bold=True))
                body.append(animation_label(cells, x, HEADER_HEIGHT + 41, size=13))
                if column:
                    body.append(f'<path d="M{x - 12} {HEADER_HEIGHT + 12}V{groups_bottom - 12}" stroke="#d8d5bd"/>')
            for index, sample in enumerate(samples):
                panel.text(sample, x, HEADER_HEIGHT + label_height + 38 + index * FEATURE_ROW_HEIGHT,
                           27 if group_labels else 37, 400, "#101712", features=flags)
        if show_arrow_advances:
            arrow_x = 24 + len(columns) * column_width
            body.append(f'<path d="M{arrow_x - 12} {HEADER_HEIGHT + 12}V{height - 12}" stroke="#d8d5bd"/>')
            arrow_name, arrow_advances = group_labels[-1]
            body.append(animation_label(arrow_name, arrow_x, HEADER_HEIGHT + 23, size=13, bold=True))
            body.append(animation_label(arrow_advances, arrow_x, HEADER_HEIGHT + 41, size=13))
            for index, (token, sample) in enumerate(zip(ARROW_DEMO_TOKENS, groups[-1][2], strict=True)):
                y = arrow_baseline + index * arrow_row_height
                body.append(animation_label(token, arrow_x, y, size=13))
                panel.text(sample, arrow_x + 32, y, 21, 400, "#101712", features=flags)
        body.append(panel.body())
        frames.append(svg("".join(body), f"{label} {state}", ANIMATION_WIDTH, height))
    examples = " / ".join(", ".join(samples) for samples in columns)
    alt = f"{label}, alternating between off and on. Samples: {examples}"
    if show_arrow_advances:
        alt += ". Arrow samples are " + ", ".join(ARROW_DEMO_TOKENS) + ". " + ". ".join(advance_examples) + "."
    return frames, height, alt


def axis_number(value):
    return f"{value:.1f}".removesuffix(".0")


def axis_animation(tag, title, sample, fonts):
    rows = [
        (key, font, axis)
        for key, font in fonts.items()
        for axis in font["fvar"].axes
        if axis.axisTag == tag
    ]
    low = min(axis.minValue for _, _, axis in rows)
    high = max(axis.maxValue for _, _, axis in rows)
    lines = sample.splitlines()
    row_height = AXIS_ROW_HEIGHT + AXIS_LINE_HEIGHT * (len(lines) - 1)
    height = HEADER_HEIGHT + row_height * len(rows)
    frames = []
    for step in range(AXIS_FRAME_COUNT):
        value = low + (high - low) * step / (AXIS_FRAME_COUNT - 1)
        body = [animation_header(title, tag)]
        for index, (key, font, axis) in enumerate(rows):
            cursor = HEADER_HEIGHT + index * row_height
            state = min(axis.maxValue, max(axis.minValue, value))
            location = weight_location(font, 350) | {tag: state}
            config = DATA["families"][key]
            body.extend((
                f'<path d="M0 {cursor}h{ANIMATION_WIDTH}" stroke="#d8d5bd"/>',
                f'<rect x="24" y="{cursor + 16}" width="4" height="36" fill="{config["color"]}"/>',
                animation_label(key.title(), 38, cursor + 28, bold=True),
                animation_label(axis_number(state), 38, cursor + 48, size=15),
            ))
            panel = Panel(f"motion-{step}-{key}", config, location=location)
            bind(panel, font)
            for line_number, line in enumerate(lines):
                baseline = cursor + 45 + line_number * AXIS_LINE_HEIGHT
                if tag == "XHGT":
                    body.append(f'<path d="M140 {baseline}H{ANIMATION_WIDTH - 24}" stroke="#d8d5bd"/>')
                panel.text(line, 144, baseline, 36, 400, "#101712")
            body.append(panel.body())
        frames.append(svg("".join(body), f"{title} · {axis_number(value)}", ANIMATION_WIDTH, height))
    frames.extend(frames[-2:0:-1])
    ranges = ", ".join(
        f"{key.title()} {axis_number(axis.minValue)}–{axis_number(axis.maxValue)}"
        for key, _, axis in rows
    )
    plain_sample = " ".join(line.strip() for line in lines)
    alt = f"{title} sweeps through these ranges at a fixed text size: {ranges}. Sample: {plain_sample}"
    return frames, height, alt


def animations(cfg, fonts):
    for key, slug, title in FEATURE_DEMOS:
        frames, height, alt = feature_animation(key, slug, title, fonts[key])
        yield f"motion-{key}-{slug}", frames, height, alt, FEATURE_DURATIONS

    with ExitStack() as stack:
        variable = {key: stack.enter_context(TTFont(ROOT / cfg[key]["font"]))
                    for key in ("sans", "system", "code")}
        assert {tag for tag, _, _ in AXIS_DEMOS} == {
            axis.axisTag for font in variable.values() for axis in font["fvar"].axes if not axis.flags & 1
        }
        for tag, title, sample in AXIS_DEMOS:
            frames, height, alt = axis_animation(tag, title, sample, variable)
            yield f"motion-axis-{tag.lower()}", frames, height, alt, AXIS_DURATIONS


def animation_image(name, alt):
    return (f'<img src="specimens/features/{name}.gif" width="{ANIMATION_WIDTH}" '
            f'alt="{html.escape(alt, quote=True)}">')


def update_animation_image(readme, name, alt):
    # The README is the source for the authored captions and their order.
    pattern = rf'^<img src="specimens/features/{re.escape(name)}\.gif"[^\n]*>$'
    updated, count = re.subn(pattern, lambda _: animation_image(name, alt), readme, flags=re.M)
    assert count == 1, (name, "Expected one animation image in README.md")
    return updated


def build_animation(path, frames, height, durations):
    from render_svg import render

    width = ANIMATION_WIDTH
    unique_frames = list(dict.fromkeys(frames))
    # Rasterize all unique frames in one browser render and reuse them on the return sweep.
    strip = "".join(f'<g transform="translate(0 {height * index})">{frame}</g>'
                    for index, frame in enumerate(unique_frames))
    with TemporaryDirectory(prefix="transit-readme-") as tmp:
        source = Path(tmp) / "frames.svg"
        source.write_text(svg(strip, "Animation frames", width, height * len(unique_frames)))
        render(source, scale=2, pdf=False)
        with Image.open(source.with_suffix(".png")) as image:
            assert image.size == (width * 2, height * 2 * len(unique_frames))
            # A shared palette lets GIF store only the parts that change between frames.
            palette = image.convert("RGB").quantize(colors=64, dither=Image.Dither.NONE)
            images = {
                frame: palette.crop((0, height * 2 * index, width * 2, height * 2 * (index + 1)))
                for index, frame in enumerate(unique_frames)
            }
    images[frames[0]].save(path, save_all=True, append_images=[images[frame] for frame in frames[1:]],
                           duration=durations, loop=ANIMATION_LOOP, disposal=1)
    # Confirm that GIF compositing leaves no pixels from an earlier frame behind.
    with Image.open(path) as animation:
        for index, frame in enumerate(frames):
            animation.seek(index)
            difference = ImageChops.difference(animation.convert("RGB"), images[frame].convert("RGB"))
            assert difference.getbbox() is None, (path, index)


def check_animation(path, height, durations):
    with Image.open(path) as animation:
        assert animation.format == "GIF" and animation.n_frames == len(durations), path
        assert animation.info["loop"] == ANIMATION_LOOP, path
        assert animation.size == (ANIMATION_WIDTH * 2, height * 2), path
        for index, duration in enumerate(durations):
            animation.seek(index)
            assert animation.info["duration"] == duration, (path, index)


def update_table(readme, marker, table):
    pattern = re.compile(r"<!-- " + marker + r" -->.*?<!-- /" + marker + r" -->", re.S)
    replacement = "<!-- " + marker + " -->\n" + table + "\n<!-- /" + marker + " -->"
    assert pattern.search(readme), marker
    return pattern.sub(lambda _: replacement, readme)


def highlight_code_line(panel, text, features, *, extra_keywords=(), extra_types=(), expected_advance=None):
    """Color the already-shaped glyphs; lexical runs never split font context."""
    assert text.isascii(), "The specimen uses ASCII source offsets."
    colors = ["#eeeddb"] * len(text)
    tokens = re.compile(
        r'"(?:[^"\\]|\\.)*"|\'[A-Za-z_][A-Za-z_0-9]*|\b[0-9]+\b|\b[A-Za-z_][A-Za-z_0-9]*\b'
    )
    keywords = {"const", "struct", "fn", "let", "mut", "pub", "impl", "return", "self", *extra_keywords}
    types = {"usize", "str", "u8", "u64", "bool", *extra_types}
    for match in tokens.finditer(text):
        token = match.group()
        color = None
        if token.startswith('"'):
            color = "#c3e88d"
        elif token.startswith("'"):
            colors[match.start() + 1 : match.end()] = ["#c3a6ff"] * (len(token) - 1)
            continue
        elif token in keywords:
            color = "#c792ea"
        elif token[0].isdigit():
            color = "#f78c6c"
        elif token in types or token[0].isupper():
            color = "#ffcb6b"
        elif re.match(r"\s*(?:\(|!(?!=))", text[match.end() :]) or text[
            : match.start()
        ].rstrip().endswith("fn"):
            color = "#82aaff"
        if color:
            colors[match.start() : match.end()] = [color] * len(token)
    instance, font = panel.font(400)
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    hb.shape(font, buffer, {**features, "tnum": False})
    names = [font.get_glyph_name(info.codepoint) for info in buffer.glyph_infos]
    actual = sum(pos.x_advance for pos in buffer.glyph_positions)
    expected = expected_code_advance(instance, text, names) if expected_advance is None else expected_advance
    assert actual == expected, (text, features, actual, expected, names)
    element = ET.fromstring(panel.elements[-1])
    uses = list(element)
    assert len(uses) == len(buffer.glyph_infos)
    for use, info in zip(uses, buffer.glyph_infos):
        use.set("fill", colors[info.cluster])
    panel.elements[-1] = ET.tostring(element, encoding="unicode")
    return names


def code_comparison(font):
    examples = (
        ("Rust", (
            "struct IoRecord<'a> {",
            "    user_id: usize,",
            "    label: &'a str,",
            "    active: bool,",
            "}",
            "",
            "fn collect_labels<'a>(",
            "    rows: &'a [IoRecord<'a>],",
            ") -> Vec<Vec<&'a str>> {",
            "    // Collect matching labels.",
            "    rows.iter()",
            "        .filter(|row| {",
            "            row.user_id != 0 || !row.active",
            "        })",
            '        .map(|r| vec![r.label, "film@host"])',
            "        .collect::<Vec<_>>()",
            "}",
        )),
        ("TypeScript", (
            "const key = row?.id ?? row!.id;",
            "const all = [...items, ...tail];",
            "const enabled = left && right;",
            "const check = (x: number) =>",
            "    x === 0 || x != 1;",
        )),
        ("Logic", (
            r"[]p -> <>q    \forall x    \exists y",
            "<[p]>   [<q>]   [<>]   <[]>",
        )),
    )
    pane_width, padding, size, leading = 525, 20, 18, 25
    width = 2 * pane_width
    height = 52 + sum(50 + leading * len(lines) for _, lines in examples)
    assert max(len(line) for _, lines in examples for line in lines) * CELL * size / font["head"].unitsPerEm <= (
        pane_width - 2 * padding
    )
    body = [
        f'<rect width="{width}" height="{height}" fill="#0d1218"/>',
        f'<path d="M{pane_width} 0V{height}" stroke="#2c3945"/>',
    ]
    panel = Panel("code-example", DATA["families"]["code"])
    bind(panel, font)
    glyphs = {}
    for column, enabled in enumerate((True, False)):
        x = column * pane_width + padding
        features = {
            **(ON if enabled else OFF),
            "kern": enabled,
        }
        state = "Features on" if enabled else "Features off"
        body.append(
            f'<text x="{x}" y="35" font-family="Arial,sans-serif" font-size="16" '
            f'font-weight="700" fill="#aebbc6">{state}</text>'
        )
        y = 72
        for language, lines in examples:
            language_features = {
                **features,
                LOGIC: enabled and language == "Logic",
                LIFETIME_FEATURE: enabled and language == "Rust",
                LOOSE_EQUALITY: enabled and language == "TypeScript",
            }
            names = set()
            body.append(
                f'<text x="{x}" y="{y}" font-family="Arial,sans-serif" '
                f'font-size="13" fill="#aebbc6">{language}</text>'
            )
            y += 22
            for line in lines:
                if line:
                    panel.text(line, x, y, size, 400, "#eeeddb", features=language_features)
                    names.update(highlight_code_line(panel, line, language_features))
                y += leading
            y += 28
            glyphs[enabled, language] = names

    binary = binary_ligature_names(font)
    required = {
        "Rust": (
            COMPARISONS["!="], binary["||"], "slash.positioned",
            "less.generic", "bar.delimiterOpen", "l_l", "m.texture.",
        ),
        "TypeScript": (
            LOOSE_NAMES["!="], LOOSE_NAMES["==="], "question.positioned",
            "exclam.positioned", ARROWS["=>"], "period.spread", binary["??"], binary["&&"],
        ),
        "Logic": (
            glyph_name(r"\forall"), glyph_name(r"\exists"),
            "code.enclosureBox", "code.enclosureDiamond",
            "less.generic",
            "code.logicBoxDiamond", "code.logicDiamondBox",
        ),
    }
    for language, expected in required.items():
        shown = glyphs[True, language] - glyphs[False, language]
        shown = {name.partition(SPACED_SUFFIX)[0].removesuffix(COMPACT_SUFFIX) for name in shown}
        for name in expected:
            if name.endswith(("positioned", ".", "spread")):
                assert any(glyph.startswith(name) for glyph in shown), (language, name)
            else:
                assert current_name(font, name) in shown, (language, name, shown)
    for language in ("Rust", "TypeScript"):
        assert "logicalnot" not in glyphs[True, language]
    assert not any(name.endswith(".loose") for name in glyphs[True, "Rust"])
    assert all(".texture." not in name for name in glyphs[False, "Rust"])
    assert ACCENT in glyphs[True, "Rust"] and ACCENT not in glyphs[False, "Rust"]
    body.append(panel.body())
    return svg(
        "".join(body),
        "Rust, TypeScript, and logic in Daikonic Transit Code Book with features on and off",
        width,
        height,
    )


def current_name(font, name):
    return name if name in font.getGlyphOrder() else sequence_name(font.getBestCmap(), name)


def routed_code_savings(names, compact_glyphs, loose_savings):
    saved = 0
    for name in names:
        base, spaced, index = name.partition(SPACED_SUFFIX)
        if name in {FITTED_SLASH, ACCENT, SHIFT_SPACE, COMMENT_SPACE} or name.startswith(MIXED_WHOLE_PREFIX):
            saved += CELL
        elif spaced:
            count, part = map(int, index.split("."))
            saved += split_advance(CELL, count)[part]
        elif base.startswith("period.spread") or base in ("period.range.compact", "equal.compact"):
            saved += CELL // 3
        elif (normal := base.removesuffix(COMPACT_SUFFIX)) != base:
            saved += CELL * loose_savings.get(normal, int(normal in compact_glyphs))
    return saved


def expected_code_advance(font, text, names):
    loose_savings = {current_name(font, name): len(token) - 1
                     for token, name in LOOSE_GLYPHS.items()}
    for token, name in LOOSE_NAMES.items():
        loose_savings[current_name(font, name)] = len(token) - 1
    compact_glyphs = {COMPARISONS[t] for t in ("<=", ">=", "===", "!==")}
    compact_glyphs.update(name for token, name in (ARROWS | BIDIRECTIONAL_ARROWS).items() if len(token) == 3)
    if any(record.FeatureTag == COMPACTION for record in font["GSUB"].table.FeatureList.FeatureRecord):
        return CELL * len(text) - routed_code_savings(names, compact_glyphs, loose_savings)
    saved_glyphs = compact_glyphs | {current_name(font, name) for name in SAVED_CELL_GLYPHS}
    saved_glyphs.update(CONTEXT_PAIRS.values())
    saved_glyphs.add("period_period_period.liga.spread")
    # A compact pair remains two glyphs, each with a half-cell advance.
    # A contextual spread remains three glyphs, together saving one cell.
    half_cells = ("colon.positioned", "question.positioned", "exclam.positioned",
                  "slash.positioned", "bar.positioned")
    saved = 0
    previous = ""
    for name in names:
        if name.startswith(half_cells) or name == DIRECT["::"]:
            saved += CELL // 2
        elif name.startswith("period.spread"):
            saved += CELL // 3
        elif name.startswith("period.positioned"):
            # Access periods use the same adjustment as their preceding mark.
            if previous.startswith(("question.positioned", "exclam.positioned")):
                saved += CELL // 2
        else:
            saved += CELL * loose_savings.get(name, int(name in saved_glyphs))
        previous = name
    return CELL * len(text) - saved


def main(check=False, render_animation=False):
    OUT.mkdir(exist_ok=True)
    prior_files = (
        set(json.loads((OUT / "manifest.json").read_text()).get("files", {}))
        if (OUT / "manifest.json").exists()
        else set()
    )
    documents = {}

    def emit(path, content):
        documents[path] = content
        if check:
            assert path.read_text() == content, str(path.relative_to(ROOT))
        else:
            path.write_text(content)

    cfg = specimen_families()
    fonts = {}
    manifest = {"sources": {}, "rows": {}}
    readme = REFERENCE.read_text()
    for key, c in cfg.items():
        source = ROOT / c["font"]
        f = TTFont(source)
        loc = weight_location(f, 350)
        fonts[key] = instantiateVariableFont(f, loc, inplace=True)
        manifest["sources"][key] = {
            "font": c["font"],
            "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "location": loc,
        }
    for key, rows in FEATURES.items():
        header = ["| Feature / input | On | Off |", "| --- | --- | --- |"]
        table, hairlining, healing = header.copy(), header.copy(), header.copy()
        board = []
        for row, (slug, label, text, on, off) in enumerate(rows):
            samples = []
            for col, (state, settings) in enumerate([("on", on), ("off", off)]):
                name = key + "-" + slug + "-" + state
                body = cell(name, fonts[key], text, settings)
                emit(
                    OUT / (name + ".svg"),
                    svg(body, f'{cfg[key]["name"]}: {label}, {state}; input {text}'),
                )
                board.append(
                    f'<g transform="translate({310+460*col} {58+72*row})">{body}</g>'
                )
                samples.append(image(name, label + " " + state + ": " + text))
            on_shape = shaped(fonts[key], text, on)
            off_shape = shaped(fonts[key], text, off)
            assert on_shape != off_shape, (
                key,
                slug,
                "feature has no visible shaping change",
            )
            if key == "code":
                for result in (on_shape, off_shape):
                    assert sum(advance for _, advance, *_ in result) == expected_code_advance(
                        fonts[key], text, (name for name, *_ in result)
                    ), (slug, result)
            manifest["rows"][key + "-" + slug] = {
                "text": text,
                "on_features": on,
                "off_features": off,
                "on_shaping": on_shape,
                "off_shaping": off_shape,
            }
            escaped = html.escape(text).replace("|", "&#124;")
            section = hairlining if slug.startswith("hairline-") else (
                healing if slug == "texture-healing" else table
            )
            section.append(
                f"| {label}<br><code>{escaped}</code> | {samples[0]} | {samples[1]} |"
            )
            p = Panel("label-" + key + slug, DATA["families"][key])
            bind(p, fonts[key])
            p.text(label, 14, 100 + 72 * row, 17, 400, "#194454", max_width=285)
            board.append(p.body())
        p = Panel("head-" + key, DATA["families"][key])
        bind(p, fonts[key])
        p.text(cfg[key]["name"] + " / Book", 14, 29, 23, 400, "#194454")
        p.text("On", 325, 55, 17, 400, "#194454")
        p.text("Off", 785, 55, 17, 400, "#194454")
        board.append(p.body())
        emit(
            OUT / (key + "-Features.svg"),
            svg(
                "".join(board),
                cfg[key]["name"] + " feature on/off comparison",
                1230,
                85 + 72 * len(rows),
            ),
        )
        readme = update_table(readme, key + "-features", "\n".join(table))
        if key == "code":
            readme = update_table(readme, "code-hairlining", "\n".join(hairlining))
            readme = update_table(readme, "code-texture-healing", "\n".join(healing))
    manifest["shortcuts"] = {}
    shortcuts = ["| Input | Rendered form |", "| --- | --- |"]
    for command in COMMANDS:
        rendered = shaped(fonts["code"], command, ON)
        assert len(rendered) == 1 and rendered[0][0] == current_name(fonts["code"], glyph_name(command))
        manifest["shortcuts"][command] = {"shaping": rendered, "features": ON}
        slug = "code-command-" + command[1:]
        body = cell(slug, fonts["code"], command, ON)
        emit(OUT / (slug + ".svg"), svg(body, "Code shortcut " + command))
        shortcuts.append(
            f"| <code>{html.escape(command)}</code> | {image(slug,command)} |"
        )
    readme = update_table(readme, "code-shortcuts", "\n".join(shortcuts))
    emit(OUT / "Code-Characters.svg", code_comparison(fonts["code"]))
    readme = update_table(
        readme,
        "code-characters",
        f"[![Rust, TypeScript, and logic in Code Book with features on and off]"
        f"({ASSET_LINK}/Code-Characters.svg)]({ASSET_LINK}/Code-Characters.svg)",
    )
    emit(REFERENCE, readme)
    overview_path = ROOT / "README.md"
    overview = overview_path.read_text()
    qa_path = ROOT / "qa/readme-feature-rendering.json"
    rendered = json.loads(qa_path.read_text())
    animation_sources = {}
    for name, frames, height, alt, durations in animations(cfg, fonts):
        overview = update_animation_image(overview, name, alt)
        path = OUT / (name + ".gif")
        relative = path.relative_to(ROOT).as_posix()
        source_hash = hashlib.sha256(json.dumps((frames, durations, ANIMATION_LOOP)).encode()).hexdigest()
        animation_sources[relative] = source_hash
        if render_animation and (
            rendered.get("animation_sources", {}).get(relative) != source_hash
            or not path.is_file()
            or rendered["files"].get(relative) != hashlib.sha256(path.read_bytes()).hexdigest()
        ):
            build_animation(path, frames, height, durations)
            rendered["files"][relative] = hashlib.sha256(path.read_bytes()).hexdigest()
        if check or render_animation:
            check_animation(path, height, durations)
    emit(overview_path, overview)
    if render_animation:
        for stale in set(rendered.get("animation_sources", {})) - animation_sources.keys():
            (ROOT / stale).unlink(missing_ok=True)
            rendered["files"].pop(stale, None)
        rendered["animation_sources"] = animation_sources
        qa_path.write_text(json.dumps(rendered, indent=2) + "\n")
    manifest["files"] = {
        p.name: hashlib.sha256(content.encode()).hexdigest()
        for p, content in sorted(documents.items())
        if p.suffix == ".svg"
    }
    if not check:
        for stale in prior_files - set(manifest["files"]):
            for suffix in (".svg", ".png", ".pdf"):
                path = (OUT / stale).with_suffix(suffix)
                if path.exists():
                    path.unlink()
    emit(OUT / "manifest.json", json.dumps(manifest, indent=2) + "\n")
    if check:
        assert rendered["animation_sources"] == animation_sources, "Run with --render-animation"
        for rel, expected in rendered["files"].items():
            assert (
                hashlib.sha256((ROOT / rel).read_bytes()).hexdigest() == expected
            ), rel
    print("Verified font-rendered feature comparisons, axis animations, and Code advances")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--render-animation", action="store_true")
    args = parser.parse_args()
    main(check=args.check, render_animation=args.render_animation)
