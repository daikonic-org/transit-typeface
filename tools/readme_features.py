"""Generate real-font comparisons for the README and feature reference."""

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
from PIL import Image
import uharfbuzz as hb
from specimens import ROOT, DATA, Panel, specimen_families, weight_location
from code_logic_shortcuts import COMMANDS, glyph_name
from code_glyph_names import sequence_name
from code_binary_ligatures import binary_ligature_names
from code_compact_build import CONTEXT_PAIRS, DIRECT, LOOSE_NAMES
from code_gpos_lateral import split_advance
from code_hairline_study import MARKER
from code_math import ARROWS, BIDIRECTIONAL_ARROWS, COMPARISONS
from code_compact_operators import CELL, LOOSE_GLYPHS, SAVED_CELL_GLYPHS
from feature_routing import COMPACT_SUFFIX, COMPACTION, LOGIC, LOOSE_EQUALITY, SPACED_SUFFIX
from code_fractions import FITTED_SLASH, MIXED_WHOLE_PREFIX

OUT = ROOT / "specimens/features"
REFERENCE = ROOT / "docs/features.md"
ASSET_LINK = "../specimens/features"
ANIMATION_SIZE = (720, 112)
FEATURE_DURATIONS = (1700, 2400)
AXIS_FRAME_COUNT = 31
AXIS_SWEEP = (40,) * (AXIS_FRAME_COUNT - 2)
AXIS_DURATIONS = (850, *AXIS_SWEEP, 1000, *AXIS_SWEEP)
FEATURE_DEMOS = (
    ("sans", "hooks", "Hooked ligatures"),
    ("system", "tabular", "Tabular figures"),
    ("code", "arrows", "Arrow ligatures"),
    ("code", "optical", "Contextual spacing"),
    ("code", "texture-healing", "Texture healing"),
    ("code", "hairline-delimiters", "Hairlining"),
    ("code", "spaced-reductions", "Self-aligning ligatures"),
)
AXIS_DEMOS = (
    ("sans", "wght", "Weight", "Wayfinding and signs"),
    ("system", "wdth", "Width", "Search and preferences"),
    ("system", "opsz", "Optical size", "Open the settings menu."),
    ("code", "XHGT", "X-height", "let data = read(path)"),
)
# Details can be opened after the image loads, so keep the comparison cycling.
ANIMATION_LOOP = 0
ON = {"calt": True, "liga": True, "clig": True}
OFF = {"calt": False, "liga": False, "clig": False, "kern": False}
# Each row defines its sample and actual feature switch once for both rendering
# and README generation. Permanent designs use one Book-weight sample.
FEATURES = {
    "sans": [
        ("standard", "Standard ligatures", "fi fl", {"liga": True}, {"liga": False}),
        ("hooks", "Hooked combinations / dlig", "ai li", {"dlig": True}, {"dlig": False}),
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
        ("shifts", "Bit shifts / liga", "n << 2   n >> 2",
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
        ("spaced-reductions", "Spaced cell reductions / ss09", "x := y  x ??= y  1 ..= 5",
         {COMPACTION: False}, {COMPACTION: True}),
        ("scope", "Scope separator", "::", ON, OFF),
        ("access", "Optional / non-null access", "?. !.", ON, OFF),
        ("interpolation", "Interpolation / expansion", "${ $[ $(", ON, OFF),
        ("nested-delimiters", "Nested delimiters", "((x)) [[x]] {{x}} ([{x}])", ON, OFF),
        ("ranges", "Ranges and dot assignment", ".. .= ..=", ON, OFF),
        ("ellipsis", "Three-character ellipsis", "...", ON, OFF),
        ("spread", "Rest and spread", "[...items]  f(x,...rest)  f(x, ...rest)", ON, OFF),
        ("assignment", "Assignment / turnstiles", ":= |= |-", ON, OFF),
        ("hashes", "Hash groups", "## ### #### ##### ######", ON, OFF),
        ("lifetimes", "Rust lifetime marker", "&'a <'a> 'static", ON, OFF),
        ("lifetime-literals", "Lifetimes / character literals", "&'a 'a' '_'", ON, OFF),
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


def animation_frame(key, label, state, font, sample, *, features=None, location=None, step=0):
    width, height = ANIMATION_SIZE
    config = DATA["families"][key]
    panel = Panel(f"motion-{step}", config, location=location)
    bind(panel, font)
    panel.text(sample, 24, 90, 40, 400, "#101712", features=features)
    body = [
        '<rect width="100%" height="44" fill="#194454"/>',
        f'<rect width="6" height="44" fill="{config["color"]}"/>',
        f'<text x="24" y="28" fill="#fff" font-family="sans-serif" font-size="17">{html.escape(label)}</text>',
        f'<text x="{width - 24}" y="28" text-anchor="end" fill="#fff" '
        f'font-family="sans-serif" font-size="17">{html.escape(state)}</text>',
        panel.body(),
    ]
    return svg("".join(body), f"{label}, {state}: {sample}", width, height)


def animations(cfg, fonts):
    for key, slug, title in FEATURE_DEMOS:
        _, _, sample, on, off = next(row for row in FEATURES[key] if row[0] == slug)
        if slug == "arrows":
            on, off = {"liga": True}, {"liga": False}
        if slug == "optical":
            on, off = {"kern": True}, {"kern": False}
        assert shaped(fonts[key], sample, on) != shaped(fonts[key], sample, off), slug
        label = f"{key.title()} · {title}"
        frames = [
            animation_frame(key, label, state, fonts[key], sample, features=flags, step=step)
            for step, (state, flags) in enumerate((("Off", off), ("On", on)))
        ]
        alt = f"{title} off and on in {key.title()} Book. Sample: {sample}"
        yield "feature-animations", f"motion-{key}-{slug}", label, alt, frames, FEATURE_DURATIONS

    for key, tag, title, sample in AXIS_DEMOS:
        with TTFont(ROOT / cfg[key]["font"]) as font:
            axis = next(a for a in font["fvar"].axes if a.axisTag == tag)
            low, high = axis.minValue, axis.maxValue
            location = weight_location(font, 350)
            label = f"{title} · {key.title()}"
            frames = []
            for step in range(AXIS_FRAME_COUNT):
                value = low + (high - low) * step / (AXIS_FRAME_COUNT - 1)
                state = f"{tag} {value:.1f}".removesuffix(".0")
                frames.append(animation_frame(
                    key, label, state, font, sample, location={**location, tag: value}, step=step,
                ))
        frames.extend(frames[-2:0:-1])
        alt = f"{title} in {key.title()} from {low:g} to {high:g} and back. Sample: {sample}"
        if tag == "opsz":
            alt = (
                f"System optical size from {low:.1f} to {high:.1f} and back at a fixed display size. "
                f"Sample: {sample}"
            )
        yield "axis-animations", f"motion-axis-{tag.lower()}", label, alt, frames, AXIS_DURATIONS


def animation_details(name, title, alt):
    return (
        f"<details>\n<summary>{html.escape(title)}</summary>\n\n"
        f'<img src="specimens/features/{name}.gif" width="{ANIMATION_SIZE[0]}" '
        f'alt="{html.escape(alt, quote=True)}">\n\n</details>'
    )


def build_animation(path, frames, durations):
    from render_svg import render

    width, height = ANIMATION_SIZE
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


def check_animation(path, durations):
    with Image.open(path) as animation:
        assert animation.format == "GIF" and animation.n_frames == len(durations), path
        assert animation.info["loop"] == ANIMATION_LOOP, path
        assert animation.size == tuple(2 * dimension for dimension in ANIMATION_SIZE), path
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
    assert MARKER in glyphs[True, "Rust"] and MARKER not in glyphs[False, "Rust"]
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
        if name == FITTED_SLASH or name.startswith(MIXED_WHOLE_PREFIX):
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
    sections = {"feature-animations": [], "axis-animations": []}
    qa_path = ROOT / "qa/readme-feature-rendering.json"
    rendered = json.loads(qa_path.read_text())
    animation_sources = {}
    for section, name, title, alt, frames, durations in animations(cfg, fonts):
        sections[section].append(animation_details(name, title, alt))
        path = OUT / (name + ".gif")
        relative = path.relative_to(ROOT).as_posix()
        source_hash = hashlib.sha256(json.dumps((frames, durations, ANIMATION_LOOP)).encode()).hexdigest()
        animation_sources[relative] = source_hash
        if render_animation:
            build_animation(path, frames, durations)
            rendered["files"][relative] = hashlib.sha256(path.read_bytes()).hexdigest()
        if check or render_animation:
            check_animation(path, durations)
    for marker, blocks in sections.items():
        overview = update_table(overview, marker, "\n\n".join(blocks))
    emit(overview_path, overview)
    if render_animation:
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
