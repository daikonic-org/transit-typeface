"""Line up the ends of Code's comparison rule with the chevron above it."""

from argparse import ArgumentParser
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.TupleVariation import TupleVariation

from code_outlines import component_users, refresh_bounds
from font_feature_tools import expanded_variations


def align_comparison_rule(font):
    glyf = font["glyf"]
    comparison = "lessequal"
    chevron_part, rule_part = glyf[comparison].components
    chevron_name, chevron_transform = chevron_part.getComponentInfo()
    rule_name, rule_transform = rule_part.getComponentInfo()
    assert (chevron_name, rule_name) == ("less", "operator.comparisonRule")
    assert chevron_transform[:4] == rule_transform[:4] == (1, 0, 0, 1)

    chevron = glyf[chevron_name].coordinates
    rule = glyf[rule_name].coordinates
    columns = [x for x, _ in chevron]
    left = columns.index(min(columns))
    right = columns.index(max(columns))
    left_rule = min(x for x, _ in rule)
    right_rule = max(x for x, _ in rule)
    assert all(x in (left_rule, right_rule) for x, _ in rule)
    terminals = [left if x == left_rule else right for x, _ in rule]

    chevron_deltas = expanded_variations(font, chevron_name)
    rule_deltas = expanded_variations(font, rule_name)
    placement_deltas = expanded_variations(font, comparison)
    shift = chevron_transform[4] - rule_transform[4]
    for index, terminal in enumerate(terminals):
        rule[index] = chevron[terminal][0] + shift, rule[index][1]

    # Give each terminal the same horizontal variation as its chevron edge
    # in the assembled glyph, including the relative component translation.
    zeros = [(0, 0)] * (len(rule) + 4)
    variations = []
    for support in sorted(chevron_deltas.keys() | rule_deltas.keys() | placement_deltas.keys()):
        points = list(rule_deltas.get(support, zeros))
        chevron_points = chevron_deltas.get(support)
        chevron_offset, rule_offset = placement_deltas.get(support, zeros)[:2]
        for index, terminal in enumerate(terminals):
            dx = chevron_points[terminal][0] if chevron_points else 0
            points[index] = dx + chevron_offset[0] - rule_offset[0], points[index][1]
        if any(x or y for x, y in points):
            variations.append(TupleVariation(dict(support), points))
    font["gvar"].variations[rule_name] = variations

    changed = set()
    pending = {rule_name}
    while pending:
        for name in sorted(pending):
            refresh_bounds(font, name)
        changed.update(pending)
        pending = set(component_users(font, pending)) - changed


def main():
    from code_weight_width_trial import sanitize
    from specimens import ROOT, specimen_families

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="directory for the adjusted variable fonts")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    upright = ROOT / specimen_families()["code"]["font"]
    italic = upright.with_name(upright.name.replace("-VF", "-Italic-VF"))
    for source in (upright, italic):
        output = args.output / source.name
        if output.resolve() == source.resolve():
            parser.error("choose a separate output directory")
        with TTFont(source, recalcTimestamp=False) as font:
            align_comparison_rule(font)
            font.save(output)
        sanitize(output)
        print(output)


if __name__ == "__main__":
    main()
