"""Shared measurements for the fraction builders."""

from math import hypot

from audit import spans
from code_outlines import polygon
from italic_returns import raw_outline


TYPED_SCALE = 1.10


def stem(gs, name):
    path = raw_outline(gs, name)
    _, bottom, _, top = path.bounds
    left, right = spans(path, (bottom + top) / 2, 1)[0]
    return right - left


def centered_slash(advance, height, run, thickness):
    """Match the digit stroke perpendicular to the diagonal."""
    half = thickness * hypot(height, run) / (2 * height)
    left, right = (advance - run) / 2, (advance + run) / 2
    return polygon(((left - half, 0), (right - half, height),
                    (right + half, height), (left + half, 0)))
