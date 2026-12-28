"""Add optical spacing to a finished Code variable font without changing advances."""

from argparse import ArgumentParser
from collections import OrderedDict
from pathlib import Path

from fontTools.designspaceLib import AxisDescriptor, AxisMappingDescriptor
from fontTools.ttLib import TTFont
from fontTools.varLib import _add_avar

from code_x_height_trial import append_design_axis
from font_feature_tools import add_features

# Optical sizes in points and additional outward placement in design units.
PROFILE = ((10, 20), (14, 20), (16, 16), (20, 8), (24, 0), (36, 0))


def optical_spacing(font):
    if "avar" in font or any(a.axisTag in ("opsz", "WSPC") for a in font["fvar"].axes):
        raise ValueError("Expected Code before optical sizing")
    # Tuple headers encode the number of axes implicitly. Decode in the old space.
    font["gvar"].ensureDecompiled()
    if "cvar" in font:
        _ = font["cvar"].variations
    append_design_axis(font, "opsz", "Optical Size", PROFILE[0][0], 14, PROFILE[-1][0])
    maximum = PROFILE[0][1]
    append_design_axis(font, "WSPC", "Wide edge spacing", 0, maximum, maximum, hidden=True)
    names = set(font.getGlyphOrder())
    cmap = font.getBestCmap()
    closed = names - {cmap[c] for c in (32, 160) if c in cmap}
    right = closed - {cmap[ord(c)] for c in ".,"}
    # Texture routing already gates the receiving glyph. An absent neighbor
    # counts as an open edge, but a word-internal stem does not.
    rules = [
        f"@LeftClosed = [{' '.join(sorted(closed))}];",
        f"@RightClosed = [{' '.join(sorted(right))}];",
    ]
    for name, sign in (("Left", -1), ("Right", 1)):
        guard = "@LeftClosed w.texture.wide'" if sign < 0 else "w.texture.wide' @RightClosed"
        rules.append(f"""lookup Optical{name} useExtension {{
            ignore pos {guard};
            pos w.texture.wide' <(WSPC={maximum}:{sign * maximum} WSPC=0:0) 0 0 0>;
        }} Optical{name};""")
    rules.append("feature kern { lookup OpticalLeft; lookup OpticalRight; } kern;")
    add_features(font, "\n".join(rules), variable=True)
    axes = OrderedDict((a.axisTag, AxisDescriptor(
        tag=a.axisTag, name=a.axisTag, minimum=a.minValue, default=a.defaultValue,
        maximum=a.maxValue, hidden=bool(a.flags & 1),
    )) for a in font["fvar"].axes)
    mappings = [AxisMappingDescriptor(inputLocation={"opsz": size},
                                      outputLocation={"WSPC": shift})
                for size, shift in PROFILE]
    _add_avar(font, axes, mappings, list(axes))


def build(source, target):
    with TTFont(source, recalcTimestamp=False) as font:
        optical_spacing(font)
        font.save(target)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-Italic"):
        name = f"DaikonicTransitCode{suffix}-VF.ttf"
        build(args.source / name, args.output / name)


if __name__ == "__main__":
    main()
