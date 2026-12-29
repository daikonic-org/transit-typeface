"""Generate the public proof site from the coordinated release fonts."""

from argparse import ArgumentParser
from html import escape
import json
from pathlib import Path
from shutil import copyfile
from string import Template

from fontTools.ttLib import TTFont

from bundle_release import LICENSE_FILES, RECIPE, ROOT, release_families, specimen_families
from glyph_proof import collect_inline_proof, viewer_sections
from release_metadata import stamp_release


TOOLS = Path(__file__).resolve().parent
SAMPLE_SCENARIOS = {
    "sans": (
        ("wayfinding", "Wayfinding", "Northbound platform →\nMarket Street · Exit 2\n← Tickets and information"),
        ("headlines", "Headlines", "RUNE STUDIO\nA Field Guide to the City\nThe Long Way Home"),
        ("editorial", "Editorial text", "At first light, the market opens onto the square. "
         "By noon the cafés are full, and the quickest way across town is still on foot."),
        ("alternates", "Ligatures and alternates", "rail link · mail line · office floor\nQUAY · quiet · wagon\nG H K W X a g q"),
    ),
    "system": (
        ("controls", "Interface controls", "Context Menu\nOpen in New Window\nRename…\nMove to Trash"),
        ("dashboard", "Dashboard and tabular figures", "Departures\n08:11    111\n12:48    248\n18:00    888"),
        ("settings", "Settings and helper text", "Display\nText size · 14 px\n"
         "Adjust the size of labels and messages throughout the app."),
        ("notifications", "Notifications", "Upload complete\n3 files are ready to share.\nOpen folder"),
    ),
    "code": (
        ("rust", "Rust", "fn trim_width<'a>(input: &'a str) -> Vec<&'a str> {\n"
         "    input.split_whitespace().collect::<Vec<_>>()\n}"),
        ("typescript", "TypeScript", "function first<T>(items: readonly T[]): T | undefined {\n"
         "    const [head, ...rest] = items;\n    return head ?? rest.at(0);\n}\n"
         'const title = entry?.name ?? "Untitled";'),
        ("operators", "Operators and assignments", "a -> b   a ->> b   a => b   a <-> b\n"
         "x == y   x === y   x != y   x !== y   x <= y   x >= y\n"
         "x := y   x .= y   x ??= y   x && y   x || y\n"
         "n << 2   n >> 2   n >>> 2\nn<<2   n>>2   n>>>2\n1..5"),
        ("delimiters", "Generics and delimiters", "Vec<>T   a <> b   Vec<Vec<T>>   Vec::<T>::new()\n"
         "Foo<Bar<Baz<T>>>=x   fn trim_width<'a>(input: &'a str)\n"
         "([{x}])   [[...items]]   f(x,...rest)   f(x, ...rest)\n"
         "path::value   ${name}   $[index]   map(|x| x)"),
        ("wide-forms", "Wide letters and trimmed stems", "slim\nslim  slim.  slim_  slime\n"
         "WIDTH  MAX_WIDTH  WIDE  WINDOW\nIWI  IMI  mim  wim  lml  jwj\n"
         "minimum  swim  milk  window.innerWidth"),
        ("identifiers", "Identifiers and texture healing", "exit  hexit  window  windows  sweep\n"
         "string  other  last  clash  staffing\nimi  imx  xmi  xmx  iwi  .w.  minimum\n"
         "HTTPServer  ParseResponse  Read  Key  Index  fileI\nFMF  JWF  WiW  MMM  WWW\n"
         "DAIKONIC  IOI  KON  NOON  ItemID\nobj?.field  ref!.value"),
        ("logic", "Logic and symbol shortcuts", "!p   !q   p != q   p !== q\n<>   []   [<>]   <[]>\n"
         "∀x   ∃y   ¬p\n\\forall   \\exists   \\not   \\box   \\diamond"),
    ),
}
UNICODE_OPERATORS = (
    "↞ ↠    x ≡ y    x ≢ y    x ≔ f y    x ≠ y\n"
    "f ∷ a → b    P ⊢ Q    P ⊨ Q    ◇p    □p\n"
    "∀x   ∃y   ¬p"
)
FRACTIONS_SCENARIO = (
    "fractions", "Fractions and rates",
    "Typed: 2 3/8 kg    1/10 L    0/3\n"
    "Pasted: 2 ⅜ kg    ⅒ L    ↉\n"
    "Longer fractions: 11/17    123/345    88/88\n"
    "Rates: 14%    14‰\n"
    "Times and quantities: 02:43    34 kg",
)
ITALIC_JOINS_SCENARIO = {
    "id": "italic-joins",
    "label": "Italic stem joins and round letters",
    "text": "b h n   d p q   m r u   c e o\n"
            "Behind the northern arch.\n"
            "Cocoa · edge · legend · écriture",
}
SINGLE_STOREY_G_SCENARIO = {
    "id": "single-storey-g",
    "label": "Single-storey g",
    "text": "going again · growing · gill\ng ğ ĝ ġ ģ · a q l",
}
SYSTEM_CROWN_SCENARIO = {
    "id": "system-f",
    "label": "System f and its ligatures",
    "text": "f · fi · fl · ff\nOffice · filing · waffle\nb d h k l t",
}
OLDSTYLE_SCENARIO = {
    "id": "oldstyle-figures",
    "label": "Oldstyle figures",
    "text": "0123456789\nPrinted in 1928. Revised in 2026.\nChapter 6 · 34 pages\n08:48    24:16    33:59\n2 3/8 kg    2 ⅜ kg",
}
LIFETIME_ACCENT_SCENARIO = (
    "lifetime-accents", "Rust lifetime accents and quoted strings",
    "fn borrow<'a, 'b>(input: &'a str) -> &'a str { input }\n"
    "type Compare<'A> = (&'A str, &'static str, &'_ str);\n"
    "type Pair<'i, 'j> = (&'i str, &'j str);\n"
    "let initial = 'a';\n"
    "import { spawn } from 'node:child_process';",
)
OPERATOR_FIXES_SCENARIO = (
    "operator-fixes", "Triple shifts and assignment",
    "n <<< 2   n >>> 2\nn<<<2    n>>>2\nx := y    x:=y\nVec<Vec<Vec<T>>>",
)
OPERATOR_SCENARIOS = (
    ("arrow-advances", "Arrow advances", "a => b    a =>> b    a <=> b\n"
     "a ==> b   a ==>> b   a <==> b\nx ?= y    x ??= y   x ?? y"),
    ("assignments", "Compound assignments", "x &&= y    x ||= y    x ??= y\n"
     "n <<= 2    n >>= 2    n >>> 2    n >>>= 2\nx&&=y      n<<=2      n>>=2      n>>>=2"),
    ("haskell", "Haskell operators", 'length <$> Just "abc"\n(,) <$> ma <*> mb\n'
     "parseA <|> parseB\nma <&> f    k =<< ma    f >=> g"),
    ("fsharp", "F# pipelines", "value |> normalize    f <| value\nvalue|>normalize      f<|value\n"
     "(x, y) ||> f          f <|| (x, y)\n(x, y, z) |||> f      f <||| (x, y, z)"),
    ("fractions", "Fractions and Unicode symbols", "2 ⅜    2⅜    12 ½    2 3/8\n"
     "1/2    1/10    11/17    123/345    88/88\n¼ ½ ¾ ⅓ ⅔ ⅛ ⅜ ⅝ ⅞ ⅒ ↉    14%    14‰\n"
     + UNICODE_OPERATORS),
)
CASE_SCENARIO = (
    "case", "Vertical alignment",
    "a + b = c    A + B = C\na == b       A == B\n2 + 2 = 4    MAX + Buffer\n"
    "foo(a)       MAX(A)\nVec<T>       Vec<Vec<T>>\nVec::<T>     Vec<&'a str>",
)
BOUNDARY_SCENARIO = (
    "boundary-spacing", "Identifier boundaries",
    "string  const  stencil  list\nitem  exit  visit  transit\nst  it  (st)  [it]\n"
    "snake  snakes  snake_case  make  key\n"
    "write  listen  assist  mistake\nconst item = list[i];\nreturn string?.trim();",
)
X_HEIGHT_SCENARIO = (
    "x-height-alignment", "Punctuation and delimiters",
    "x:x  x::x  x·x  x ∷ x  x;x\n(item) [item] {item} |item|\n"
    "Vec::<T>  Vec<Vec<T>>\nMAX(A)  Vec<T>\nitem: string;\na + b = c",
)
MATH_SCENARIO = (
    "arithmetic-alignment", "Arithmetic and parentheses",
    "2 + 2 = 4   N <= 64\n6 × 4 ÷ 2   8 − 3 = 5\n"
    "(1.5)  [0]  ((a))\n(n + 1) × 4\nx × x   a + b   u8 + 2",
)
WIDTH_REVIEW_SCENARIOS = {
    "sans": ("width-review", "Proportions", "Finding the right fit.\nGoing wide again."),
    "system": ("width-review", "Ligature joins", "Finish the fitting.\nNotify the office."),
    "code": ("width-review", "Stems and diamonds", "sign   fishing   signal\nemit   window   profile"),
}
REVIEW_WIDTHS = (94, 97, 100, 104, 108)
SAMPLE_PICKER = """      <div class="control sample-scenario" hidden>
        <label for="sample-scenario">Scenario</label>
        <select id="sample-scenario"></select>
      </div>"""

# CSS and the Latin shaping engines used by the supported editors enable these by default.
DEFAULT_FEATURES = {"calt", "ccmp", "clig", "kern", "liga", "locl", "mark", "mkmk", "rlig", "rvrn"}
FEATURE_LABELS = {
    "aalt": "Access alternates",
    "calt": "Contextual alternates",
    "case": "Cap-height alignment",
    "ccmp": "Glyph composition",
    "clig": "Contextual ligatures",
    "cv01": "Single-storey a and g",
    "dlig": "Discretionary ligatures",
    "dnom": "Denominators",
    "frac": "Fractions",
    "kern": "Kerning",
    "liga": "Standard ligatures",
    "lnum": "Lining figures",
    "locl": "Localized forms",
    "mark": "Mark positioning",
    "mkmk": "Mark-to-mark positioning",
    "numr": "Numerators",
    "onum": "Oldstyle figures",
    "ordn": "Ordinals",
    "pnum": "Proportional figures",
    "rlig": "Required ligatures",
    "rvrn": "Required variation alternates",
    "salt": "Stylistic alternates",
    "sinf": "Scientific inferiors",
    "subs": "Subscript",
    "sups": "Superscript",
    "swsh": "Long Q swash",
    "tnum": "Tabular figures",
}


def proof_features(font):
    features = {}
    for table in ("GSUB", "GPOS"):
        if table not in font or font[table].table.FeatureList is None:
            continue
        layout = font[table].table
        optional = {
            index for script in layout.ScriptList.ScriptRecord
            for lang in (script.Script.DefaultLangSys, *(record.LangSys for record in script.Script.LangSysRecord))
            if lang is not None for index in lang.FeatureIndex
        }
        for index, record in enumerate(layout.FeatureList.FeatureRecord):
            if index not in optional or not record.Feature.LookupListIndex:
                continue
            tag = record.FeatureTag
            params = record.Feature.FeatureParams
            name_id = getattr(params, "UINameID", None) or getattr(params, "FeatUILabelNameID", None)
            name = font["name"].getDebugName(name_id) if name_id is not None else None
            if name or tag not in features:
                features[tag] = name or FEATURE_LABELS.get(tag, f"OpenType {tag}")
    return [
        {"tag": tag, "label": label, "default": tag in DEFAULT_FEATURES,
         **({"direct": True} if tag == "ss07" and label == "Hairlining" else {})}
        for tag, label in sorted(features.items())
    ]


def name_review(font, key, version, label):
    original = "Daikonic Transit " + key.title()
    family = f"{original} {label}"
    for record in font["name"].names:
        text = record.toUnicode()
        renamed = text.replace(original, family)
        renamed = renamed.replace(original.replace(" ", ""), family.replace(" ", ""))
        if renamed != text:
            record.string = renamed.encode(record.getEncoding())
    stamp_release(font, key, version)


def build_site(output, *, include_current_code=False, feature_review=False, related_proofs=(),
               extended_operators=False, width_review=False):
    assets = output / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    copyfile(TOOLS / "proof_site.css", assets / "proof-site.css")
    copyfile(TOOLS / "proof_site.js", assets / "proof-site.js")
    copyfile(TOOLS / "glyph_proof_compare.js", assets / "glyph-proof-compare.js")
    for name in LICENSE_FILES:
        license_file = output / name
        license_file.parent.mkdir(parents=True, exist_ok=True)
        copyfile(ROOT / name, license_file)
    families = release_families()
    if include_current_code:
        families["code"] = specimen_families()["code"]
    for key, config in families.items():
        upright = ROOT / config["font"]
        italic = upright.with_name(config["stem"] + "-Italic-VF.ttf")
        operator_review = key == "code" and extended_operators
        settings = RECIPE["typography"][key]
        reviewed_code = key == "code" and bool(settings.get("operator_review_source"))
        operator_fixes = key == "code" and feature_review and not (operator_review or reviewed_code)
        proportional = key in {"sans", "system"}
        fractions_review = feature_review and proportional
        released_fractions = False
        if proportional:
            with TTFont(upright, lazy=True) as released:
                released_fractions = ord("‰") in released.getBestCmap() and any(
                    feature.FeatureTag == "frac" for feature in released["GSUB"].table.FeatureList.FeatureRecord
                )
        downloadable_review = feature_review and (key == "code" or fractions_review)
        scenarios = SAMPLE_SCENARIOS[key]
        if fractions_review:
            scenarios = (FRACTIONS_SCENARIO, *scenarios)
        elif released_fractions and not width_review:
            scenarios = (*scenarios, FRACTIONS_SCENARIO)
        if released_fractions:
            scenarios += (("unicode-operators", "Unicode operators", UNICODE_OPERATORS),)
        if operator_fixes or (reviewed_code and not operator_review):
            scenarios = (LIFETIME_ACCENT_SCENARIO, OPERATOR_FIXES_SCENARIO, *scenarios)
        if width_review:
            scenarios = (WIDTH_REVIEW_SCENARIOS[key], *scenarios)
        if operator_review or (key == "code" and settings.get("extended_operators")):
            scenarios += OPERATOR_SCENARIOS
        if key == "code" and settings.get("case_positioning") and not operator_review:
            scenarios += (CASE_SCENARIO,)
        if key == "code" and settings.get("boundary_spacing") and not operator_review:
            scenarios += (BOUNDARY_SCENARIO,)
        if key == "code" and settings.get("code_maximum") and not (feature_review or width_review):
            scenarios += (("optical-spacing", "Optical spacing",
                           "const width = window.innerWidth;\n"
                           "emit(maximum, width);\n"
                           "fn window(name: &str) -> String"),)
        if key == "code" and (settings.get("x_height_alignment") or settings.get("x_height_axis")) and not operator_review:
            scenarios += (X_HEIGHT_SCENARIO,)
        if key == "code" and (settings.get("math_shape") or settings.get("x_height_axis")) and not operator_review:
            scenarios += (MATH_SCENARIO,)
        samples = [{"id": name, "label": label, "text": text} for name, label, text in scenarios]
        variants = (("upright", upright), ("italic", italic))
        for variant, source in variants:
            directory = output / key / variant
            directory.mkdir(parents=True, exist_ok=True)
            origin = ROOT / settings["feature_source"] / source.name if operator_review else source
            with TTFont(origin, recalcTimestamp=False) as font:
                if downloadable_review:
                    if fractions_review and not released_fractions:
                        from proportional_fractions import add_proportional_fractions

                        add_proportional_fractions(font, key)
                        name_review(font, key, config["version"], "Fractions Review")
                    from feature_routing import route_code, route_features

                    if operator_review:
                        route_code(font, extended_operators=True)
                        name_review(font, key, config["version"], "Operator Review")
                    elif not (fractions_review or settings.get("feature_source") or settings.get("reuse")):
                        route_features(font, key)
                    if operator_fixes:
                        from code_operator_review import apply_code_review

                        apply_code_review(font)
                        name_review(font, key, config["version"], "Operator Review")
                    font_dir = output / "review-fonts"
                    font_dir.mkdir(exist_ok=True)
                    font.save(font_dir / source.name)
                if key == "system" and variant == "upright":
                    font.flavor = "woff2"
                    font.save(assets / (source.stem + ".woff2"))
                features = proof_features(font)
                groups, comparison = collect_inline_proof(font)
            face_samples = samples.copy()
            if variant == "italic":
                face_samples.append(ITALIC_JOINS_SCENARIO)
            face_samples.append(SINGLE_STOREY_G_SCENARIO)
            if key == "system":
                face_samples.append(SYSTEM_CROWN_SCENARIO)
            if any(f["tag"] == "onum" for f in features):
                face_samples.append(OLDSTYLE_SCENARIO)
            if width_review:
                comparison["defaultAxis"] = "wdth"
                width_stops = comparison["axes"]["wdth"]["stops"]
                labels = dict(width_stops)
                comparison["axes"]["wdth"]["stops"] = [
                    [value, labels.get(value, str(value))] for value in REVIEW_WIDTHS
                ]
            (directory / "proof.json").write_text(json.dumps({
                "groups": groups,
                "comparison": comparison,
                "features": features,
                "samples": face_samples,
                "example": samples[0]["text"],
                "reviewFont": f"review-fonts/{source.name}" if downloadable_review else None,
            }, separators=(",", ":")) + "\n")
    choices = []
    for key, config in families.items():
        label = key.title()
        if key == "code" and include_current_code:
            label += " " + config["version"]
        if feature_review and key == "code" and (
            extended_operators or not RECIPE["typography"][key].get("operator_review_source")
        ):
            label += " · Operator review"
        elif feature_review and key in {"sans", "system"}:
            label += " · Fractions review"
        elif feature_review and key == "code":
            label += " · Feature review"
        selected = " selected" if key == "system" else ""
        choices.append(f'<option value="{key}"{selected}>{escape(label)}</option>')
    (output / "README.txt").write_text(
        "Daikonic Transit interactive proof\n\n"
        "To open the downloaded proof, run python3 -m http.server 8000 from "
        "this folder, then open http://localhost:8000 in your browser.\n"
    )
    template = Template((TOOLS / "proof_site.html").read_text())
    proof_links = " ".join(f'<a href="{escape(href)}">{escape(label)}</a>' for href, label in related_proofs)
    page_title = "Width review" if width_review else "Try Daikonic Transit"
    page_note = (
        "<p>Compare all three families at five widths, from Narrow to Wide.</p>"
        if width_review else
        "<p>Choose Sans or System and turn on <strong>Fractions</strong> to compare typed and pasted fractions. "
        "The same sample shows <code>14%</code> beside <code>14‰</code>.</p>"
        if feature_review else ""
    )
    (output / "index.html").write_text(template.substitute(
        choices="".join(choices), version=escape(RECIPE["version"]), tag=escape(RECIPE["tag"]),
        proof_links=proof_links, page_title=page_title, page_note=page_note,
        **viewer_sections(sample_picker=SAMPLE_PICKER, sample_size=14, toolbar_sample_controls=True,
                          proof_controls=(TOOLS / "proof_site_controls.html").read_text().rstrip()),
    ))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--include-current-code", action="store_true",
                        help="also include the current Code release in a local review")
    reviews = parser.add_mutually_exclusive_group()
    reviews.add_argument("--feature-review", action="store_true",
                         help="build the Sans and Code feature review proof")
    reviews.add_argument("--with-feature-review", action="store_true",
                         help="add the feature review beside the released proof")
    reviews.add_argument("--extended-operators", action="store_true",
                         help="build an interactive proof of the extended Code operators")
    parser.add_argument("--with-width-review", action="store_true",
                        help="add the System and Code width review beside the released proof")
    args = parser.parse_args()
    links = []
    if args.with_feature_review:
        links.append(("feature-review/", "Feature review"))
    if args.with_width_review:
        links.append(("width-review/", "Width review"))
    build_site(
        args.output, include_current_code=args.include_current_code,
        feature_review=args.feature_review or args.extended_operators,
        extended_operators=args.extended_operators,
        related_proofs=links,
    )
    if args.with_feature_review:
        build_site(args.output / "feature-review", feature_review=True,
                   related_proofs=(("../", "Released proof"),))
    if args.with_width_review:
        build_site(args.output / "width-review", width_review=True,
                   related_proofs=(("../", "Released proof"),))
