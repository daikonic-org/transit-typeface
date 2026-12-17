"""Normalized designspace knots for rebuilding variable italic drawings."""

from itertools import product

from fontTools.varLib.models import VariationModel


def variation_grid(font, name, expanded):
    """Include all support knots of the glyph and its component outlines."""
    knots = {axis.axisTag: {0.0} for axis in font["fvar"].axes}
    pending = [name]
    visited = set()
    while pending:
        glyph = pending.pop()
        if glyph in visited:
            continue
        visited.add(glyph)
        for support in expanded(glyph):
            for tag, values in support:
                knots[tag].update(values)
        source = font["glyf"][glyph]
        if source.isComposite():
            pending.extend(source.getComponentNames(font["glyf"]))
    locations = [
        {tag: value for tag, value in zip(knots, values, strict=True) if value}
        for values in product(*(sorted(values) for values in knots.values()))
    ]
    return locations, VariationModel(locations, axisOrder=list(knots))
