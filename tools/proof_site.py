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
EXAMPLES = {
    "sans": "Wayfinding\nG H K W X a q g  ai li  fi fl  QU  ← →",
    "system": "Legend\nfi fl    111   248   888\nWag  ← →",
    "code": "fn trim_width<'a>(input: &'a str) -> Vec<&'a str> {\n"
            "    input.split_whitespace().collect::<Vec<_>>()\n}"
            "\n\nexit  hexit  window  windows  sweep"
            "\nstring  other  last  clash  fall  staffing"
            "\nimi  imx  xmi  xmx  iwi  .w.  minimum"
            "\n\nHTTPServer  ParseResponse  Read  Key  Index  fileI"
            "\nFMF  JWF  WiW  MMM  WWW"
            "\nDAIKONIC  IOI  KON  NOON  ItemID"
            "\nobj?.field  ref!.value"
            "\n\nVec<>T  a <> b  Vec<Vec<>>  f((x))"
            "\n([{x}])  [[...items]]  f(x,...rest)  f(x, ...rest)"
            "\n->  <-  <->  =>  <=>  ==  !=  ===  !=="
            "\n<>  []  [<>]  !p  ff  tt  ll",
}
EXTENDED_OPERATOR_EXAMPLE = """n << 2     n >> 2
n<<2
n>>2
n <<= 2    n >>= 2    n >>> 2    n >>>= 2
x &&= y    x ||= y    x ??= y
Foo<Bar<Baz<T>>>=x
n<<=2      n>>=2      n>>>2      n>>>=2

length <$> Just "abc"
(,) <$> ma <*> mb
parseA <|> parseB
ma <&> f    k =<< ma    f >=> g

value |> normalize    f <| value
value|>normalize      f<|value
(x, y) ||> f          f <|| (x, y)
(x, y, z) |||> f      f <||| (x, y, z)
List<*>    A<$>    Vec<Vec<Vec<T>>>    map(|| x)

↞ ↠    x ≡ y    x ≢ y    x ≔ f y
f ∷ a → b    P ⊢ Q    P ⊨ Q    ◇p    □p

1/2    12/345    123/345    123/456
2 ⅜    2⅜    12 ½    2 3/8
¼ ½ ¾ ⅓ ⅔ ⅛ ⅜ ⅝ ⅞ ⅒    14%    14‰"""

# CSS and the Latin shaping engines used by the supported editors enable these by default.
DEFAULT_FEATURES = {"calt", "ccmp", "clig", "kern", "liga", "locl", "mark", "mkmk", "rlig", "rvrn"}
FEATURE_LABELS = {
    "aalt": "Access alternates",
    "calt": "Contextual alternates",
    "case": "Case-sensitive forms",
    "ccmp": "Glyph composition",
    "clig": "Contextual ligatures",
    "cv01": "Single-storey a",
    "dlig": "Discretionary ligatures",
    "dnom": "Denominators",
    "frac": "Fractions",
    "kern": "Kerning",
    "liga": "Standard ligatures",
    "locl": "Localized forms",
    "mark": "Mark positioning",
    "mkmk": "Mark-to-mark positioning",
    "numr": "Numerators",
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
        for record in font[table].table.FeatureList.FeatureRecord:
            if not record.Feature.LookupListIndex:
                continue
            tag = record.FeatureTag
            params = record.Feature.FeatureParams
            name_id = getattr(params, "UINameID", None) or getattr(params, "FeatUILabelNameID", None)
            name = font["name"].getDebugName(name_id) if name_id is not None else None
            if name or tag not in features:
                features[tag] = name or FEATURE_LABELS.get(tag, f"OpenType {tag}")
    return [
        {"tag": tag, "label": label, "default": tag in DEFAULT_FEATURES}
        for tag, label in sorted(features.items())
    ]


def name_operator_review(font, version):
    family = "Daikonic Transit Code Operator Review"
    for record in font["name"].names:
        text = record.toUnicode()
        renamed = text.replace("Daikonic Transit Code", family)
        renamed = renamed.replace("DaikonicTransitCode", family.replace(" ", ""))
        if renamed != text:
            record.string = renamed.encode(record.getEncoding())
    stamp_release(font, "code", version)


def build_site(output, *, include_current_code=False, feature_review=False, related_proof=None,
               extended_operators=False):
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
        for variant, source in (("upright", upright), ("italic", italic)):
            directory = output / key / variant
            directory.mkdir(parents=True, exist_ok=True)
            operator_review = key == "code" and extended_operators
            settings = RECIPE["typography"][key]
            operator_samples = operator_review or (key == "code" and settings.get("extended_operators"))
            origin = ROOT / settings["feature_source"] / source.name if operator_review else source
            with TTFont(origin, recalcTimestamp=False) as font:
                if feature_review and key in {"sans", "code"}:
                    from feature_routing import route_code, route_features

                    if operator_review:
                        route_code(font, extended_operators=True)
                        name_operator_review(font, config["version"])
                    elif not settings.get("feature_source"):
                        route_features(font, key)
                    font_dir = output / "review-fonts"
                    font_dir.mkdir(exist_ok=True)
                    font.save(font_dir / source.name)
                if key == "system" and variant == "upright":
                    font.flavor = "woff2"
                    font.save(assets / (source.stem + ".woff2"))
                features = proof_features(font)
                groups, comparison = collect_inline_proof(font)
            (directory / "proof.json").write_text(json.dumps({
                "groups": groups,
                "comparison": comparison,
                "features": features,
                "example": (EXTENDED_OPERATOR_EXAMPLE + "\n\n" if operator_samples else "")
                + EXAMPLES[key] + (
                    "\n\npath::value  Vec::<T>  let x = a || b  // comment"
                    "\n1..5|   1..=5|   1 ..= 5|"
                    "\nx ?? y|   x ??= y|   x ?= y|   x && y|   x || y|   x << y|   x >> y|"
                    "\nx??y   x??=y   x?=y   x&&y"
                    "\nn<<2"
                    "\nn>>2   Vec<Vec<T>>"
                    "\n${name}  $[index]"
                    "\nx .= y|   x := y|   x:=y|   x  :=  y|"
                    "\n->>|  <<-|  ==|  ===|  <=|  >=|"
                    if key == "code" and (feature_review or RECIPE["typography"][key].get("feature_source")) else ""
                ),
                "reviewFont": f"review-fonts/{source.name}" if feature_review and key in {"sans", "code"} else None,
            }, separators=(",", ":")) + "\n")
    choices = []
    for key, config in families.items():
        label = key.title()
        if key == "code" and include_current_code:
            label += " " + config["version"]
        if extended_operators and key == "code":
            label += " · Operator review"
        elif feature_review and key in {"sans", "code"}:
            label += " · Feature review"
        selected = " selected" if key == "system" else ""
        choices.append(f'<option value="{key}"{selected}>{escape(label)}</option>')
    (output / "README.txt").write_text(
        "Daikonic Transit interactive proof\n\n"
        "To open the downloaded proof, run python3 -m http.server 8000 from "
        "this folder, then open http://localhost:8000 in your browser.\n"
    )
    template = Template((TOOLS / "proof_site.html").read_text())
    proof_link = ""
    if related_proof:
        href, label = related_proof
        proof_link = f'<a href="{escape(href)}">{escape(label)}</a>'
    (output / "index.html").write_text(template.substitute(
        choices="".join(choices), version=escape(RECIPE["version"]), tag=escape(RECIPE["tag"]),
        proof_link=proof_link,
        **viewer_sections(proof_controls=(TOOLS / "proof_site_controls.html").read_text().rstrip()),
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
    args = parser.parse_args()
    build_site(
        args.output, include_current_code=args.include_current_code,
        feature_review=args.feature_review or args.extended_operators,
        extended_operators=args.extended_operators,
        related_proof=("feature-review/", "Feature review") if args.with_feature_review else None,
    )
    if args.with_feature_review:
        build_site(args.output / "feature-review", feature_review=True,
                   related_proof=("../", "Released proof"))
