"""Check released shaping against the feature review faces across both axes."""

from argparse import ArgumentParser
from itertools import combinations, product
import json
from pathlib import Path

from fontTools.ttLib import TTFont
import uharfbuzz as hb

from bundle_release import RECIPE, ROOT, release_families, sanitize
from check_code_rebuild import RECIPE_PATH, fixtures, shape
from code_binary_ligatures import GAP_RATIOS, LEADING_AMPERSAND, binary_ligature_names
from code_compact_build import LOOSE_NAMES
from code_extended_operators import (
    HASKELL_GREATER, PIPES, PIPE_BAR, PIPE_LEFT, PIPE_RIGHT, SINGLE_PIPES, WRAPPED,
    compact_ink_limit, compactable_drawings, extended_names,
)
from code_fractions import (
    ENCODED as FRACTION_SYMBOLS, FITTED_SLASH, MAX_OPTICAL_ROW_DIGITS, MIXED_WHOLE_PREFIX, PERMILLE_RING_SCALE,
)
from code_gpos_compaction import carets_at
from code_math import ARROWS, BIDIRECTIONAL_ARROWS, COMPARISONS
from code_syntax_build import syntax_names
from code_unicode_operators import SYMBOLS as UNICODE_OPERATORS
from feature_routing import (
    COMPACT_SUFFIX, COMPACTION, LOGIC, LOOSE_EQUALITY, POSITIONED_SYNTAX, RANGES, RELAXED_OPERATORS,
    SPACED_ASSIGNMENTS, SPACED_BINARY_OPERATORS, SPACED_SUFFIX, SYNTAX_PARTS,
    features, is_positioned_closer,
)
from font_feature_tools import TEMP_GLYPH_PREFIX
from glyph_proof import inventory
from italic_returns import raw_outline
from kern_clearance import ink_extents, overlaps


def normalize_closers(rows, *, plain=False):
    normalized = []
    for name, *data in rows:
        if is_positioned_closer(name):
            name = name.split(".positioned")[0]
            # The released opt-out missed the positioned hairline aliases.
            if plain:
                name = name.removesuffix(".hairline")
        normalized.append([name.removesuffix(COMPACT_SUFFIX), *data])
    return normalized


def check_nested_closers(baseline, engine, cell, flags, location):
    for depth in range(2, 17):
        text = "A<" * depth + "T" + ">" * depth
        rows = shape(engine, text, flags)
        expected = normalize_closers(shape(baseline, text, flags), plain=flags.get("ss07"))
        assert rows == expected, (location, flags, text, rows, expected)

    for text in ("Vec<Vec<[T]>>", "[Vec<Vec<T>>]"):
        spaced = shape(engine, text, flags)
        neutral = shape(engine, text, flags | {"kern": False})
        assert [row[:4] for row in spaced] == [row[:4] for row in neutral], (location, flags, text)
        assert [row[2] for row in spaced[-3:]] == [cell] * 3, (location, flags, text)
        left, middle, right = [row[4] for row in spaced[-3:]]
        assert left > 0 and middle == 0 and abs(right + left) <= 1, (location, flags, text, spaced[-3:])
        assert not any(row[4] for row in neutral[-3:]), (location, flags, text, neutral[-3:])


def check_two_cell_operators(engine, cell, glyphs, location):
    for liga, compact, kern in product((False, True), repeat=3):
        flags = {"liga": liga, COMPACTION: compact, "kern": kern}
        spaced = shape(engine, "::", flags)
        assert [(row[0], row[1], row[2]) for row in spaced] == [("colon", 0, cell), ("colon", 1, cell)]
        assert (spaced[0][4] > 0) == kern and abs(spaced[1][4] + spaced[0][4]) <= 1, (location, flags, spaced)
        for text, start in (("?.", 0), ("!.", 0), ("// comment", 0), ("a||b", 1)):
            pair = shape(engine, text, flags)[start:start + 2]
            assert [row[1] for row in pair] == list(range(start, start + 2)), (location, flags, text, pair)
            assert [row[2] for row in pair] == [cell, cell], (location, flags, text, pair)
            assert (pair[0][4] > 0) == (kern and liga), (location, flags, text, pair)
            assert abs(pair[1][4] + pair[0][4]) <= 1, (location, flags, text, pair)

    for text in (":::", "::::<T>", "https://example", "map(||x)"):
        rows = shape(engine, text, {})
        assert not any(".positioned" in row[0] for row in rows), (location, text, rows)
        assert not any(row[4] for row in rows if row[0] == "colon"), (location, text, rows)

    for flags in ({}, {"ss07": True}, {COMPACTION: True}):
        rows = shape(engine, "Vec::<T>", flags)[3:6]
        assert [row[0].removesuffix(".hairline") for row in rows] == ["colon", "colon", "less.generic"]
        assert [row[2] for row in rows] == [cell] * 3, (location, flags, rows)
        assert rows[0][4] > 0 and abs(rows[2][4] + rows[0][4]) <= 1, (location, flags, rows)
        bounds = [raw_outline(glyphs, row[0]).bounds for row in rows]
        gaps = [cell + second[0] + right[4] - first[2] - left[4]
                for first, second, left, right in zip(bounds[:-1], bounds[1:], rows[:-1], rows[1:], strict=True)]
        assert min(gaps) > 0 and abs(gaps[0] - gaps[1]) <= 2, (location, flags, gaps)
    assert not any(row[4] for row in shape(engine, "Vec::<T>", {"kern": False})[3:6])


def check_positioned_syntax(engine, cell, source, review, names, location, hairlining):
    for token in POSITIONED_SYNTAX:
        for liga, calt, flip, hairline_flip in product((False, True), repeat=4):
            flags = {"liga": liga, "calt": calt, COMPACTION: flip, "ss07": hairline_flip}
            rows = shape(engine, token, flags)
            assert [row[1:3] for row in rows] == [[i, cell] for i in range(len(token))]
            active = liga
            rails = hairlining and calt != hairline_flip
            name = names[token]
            if rails and name + ".hairline" in source:
                name += ".hairline"
            compound, origin = source[name]._getGlyphAndOffset()
            shifts = []
            for i, (row, part) in enumerate(zip(rows, compound.components, strict=True)):
                target = SYNTAX_PARTS.get(part.glyphName, part.glyphName) if active else part.glyphName
                assert row[0] == target, (location, token, flags, row, target)
                if active:
                    _, offset = review[target]._getGlyphAndOffset()
                    shifts.append(row[4] + offset + i * cell - part.x - origin)
                    assert abs(row[5] - part.y) <= 1, (location, flags, token, row)
                else:
                    assert row[4:] == [0, 0], (location, flags, token, row)
            if active and token == ".=":
                dot_right = raw_outline(review, rows[0][0]).bounds[2] + rows[0][4]
                equal_left = raw_outline(review, rows[1][0]).bounds[0] + cell + rows[1][4]
                assert shifts[0] > 0 and abs(sum(shifts)) <= 1, (location, flags, token, shifts)
                assert 64 < equal_left - dot_right < 160, (location, flags, token, dot_right, equal_left)
            elif active and token in RANGES:
                check_range_geometry(review, rows, 0.39 * cell, (location, flags, token))
            else:
                assert all(abs(shift) <= 1 for shift in shifts), (location, flags, token, shifts)
            assert rows == shape(engine, token, flags | {"kern": False}), (location, flags, token)


def check_colon_equal(engine, cell, source, review, name, location):
    original, original_origin = source[name]._getGlyphAndOffset()
    compound, origin = review[name]._getGlyphAndOffset()
    dots, equal = compound.components[:2], compound.components[2]
    equal_left = equal.x + raw_outline(review, equal.glyphName).bounds[0]
    dot_right = max(dot.x + raw_outline(review, dot.glyphName).bounds[2] for dot in dots)
    assert 60 < equal_left - dot_right < 130, (location, dot_right, equal_left)
    shifts = [origin + new.x - original_origin - old.x
              for old, new in zip(original.components, compound.components, strict=True)]
    assert shifts[0] == shifts[1] and shifts[0] > 0 and abs(shifts[0] + shifts[2]) <= 1, (location, shifts)
    assert [(part.glyphName, part.y) for part in original.components] == [
        (part.glyphName, part.y) for part in compound.components
    ], location

    for liga, compact, kern in product((False, True), repeat=3):
        flags = {"liga": liga, COMPACTION: compact, "kern": kern}
        expected = [[name, 0, 2 * cell, 0, 0, 0]] if liga else [
            ["colon", 0, cell, 0, 0, 0], ["equal", 1, cell, 0, 0, 0]
        ]
        assert shape(engine, ":=", flags) == expected, (location, flags)


def check_operator_widths(baseline, review, cell, location):
    for token, name in (*ARROWS.items(), *BIDIRECTIONAL_ARROWS.items(), *COMPARISONS.items(), *LOOSE_NAMES.items()):
        loose = token in LOOSE_NAMES and name == LOOSE_NAMES[token]
        compact_advance = shape(baseline, token, {"ss06": loose})[0][2]
        for liga, flip, calt in product((False, True), repeat=3):
            flags = {"liga": liga, COMPACTION: flip, "calt": calt, LOOSE_EQUALITY: loose, "kern": False}
            rows = shape(review, token, flags)
            if not liga:
                assert len(rows) == len(token) and all(row[2:] == [cell, 0, 0, 0] for row in rows), (
                    token, location, flags, rows)
                continue
            compact = calt != flip
            advance = compact_advance if compact else len(token) * cell
            offset = (advance - compact_advance + 1) // 2
            expected = name + COMPACT_SUFFIX if compact and compact_advance != len(token) * cell else name
            assert rows == [[expected, 0, advance, 0, offset, 0]], (token, location, flags, rows)

    for text in ("...rest", "f(a,...rest)", "f(a, ...rest)", "[...rest]", "f(... rest)", "wait... later"):
        expected = shape(baseline, text, {})
        reduced = sum(row[2] for row in expected)
        for liga, flip, calt in product((False, True), repeat=3):
            flags = {"liga": liga, COMPACTION: flip, "calt": calt}
            compact = calt != flip
            rows = shape(review, text, flags)
            assert sum(row[2] for row in rows) == (reduced if liga and compact else len(text) * cell), (
                text, location, flags, rows)
            if liga and compact and calt:
                assert rows == expected, (text, location, flags, rows, expected)


def check_range_geometry(glyphs, rows, gap, context):
    boxes = []
    cursor = 0
    for glyph, _, advance, _, dx, _ in rows:
        left, _, right, _ = raw_outline(glyphs, glyph).bounds
        boxes.append((cursor + dx + left, cursor + dx + right))
        cursor += advance
    assert abs(boxes[0][0] + boxes[-1][1] - cursor) <= 2, (context, boxes)
    assert all(abs(right[0] - left[1] - gap) <= 2
               for left, right in zip(boxes[:-1], boxes[1:], strict=True)), (context, boxes)


def check_spaced_range(engine, cell, glyphs, location):
    spaced = "1 ..= 5"
    for liga, calt, flip in product((False, True), repeat=3):
        flags = {"liga": liga, "calt": calt, COMPACTION: flip}
        rows = shape(engine, spaced, flags)
        compact = liga and calt != flip
        assert [row[1] for row in rows] == list(range(len(spaced))), (location, flags, rows)
        assert sum(row[2] for row in rows) == (len(spaced) - compact) * cell, (location, flags, rows)
        assert rows[1][2] == rows[-2][2] == cell, (location, flags, rows)
        if liga:
            check_range_geometry(glyphs, rows[2:5], cell * (0.15 if compact else 0.39), (location, flags, spaced))
    for control in ("1..=5", "1 ..=5", "1..= 5", "1  ..= 5", "1 ..=  5"):
        assert shape(engine, control, {}) == shape(engine, control, {COMPACTION: True}), (location, control)


def check_spaced_operators(engine, cell, location, *, extended=()):
    for token in (*SPACED_ASSIGNMENTS, *RELAXED_OPERATORS, *SPACED_BINARY_OPERATORS):
        if token in extended:
            continue
        spaced = f"x {token} y"
        controls = (f"x{token}y", f"x {token}y", f"x{token} y", f"x  {token} y", f"x {token}  y",
                    f"x\u00a0{token} y", f"x\t{token} y")
        for liga, calt, flip, kern in product((False, True), repeat=4):
            flags = {"liga": liga, "calt": calt, COMPACTION: flip, "kern": kern}
            full = shape(engine, spaced, flags | {COMPACTION: calt})
            rows = shape(engine, spaced, flags)
            compact = liga and calt != flip
            assert sum(row[2] for row in rows) == (len(spaced) - compact) * cell, (location, flags, spaced, rows)
            assert [row[1] for row in rows] == [row[1] for row in full], (location, flags, spaced, rows)
            expected_cursor = actual_cursor = 0
            for expected, actual in zip(full, rows, strict=True):
                name, cluster, advance, _, offset, vertical = actual
                if compact and 2 <= cluster < len(spaced) - 2:
                    assert name.partition(SPACED_SUFFIX)[0] == expected[0] and SPACED_SUFFIX in name, (
                        location, flags, spaced, actual)
                    assert abs(actual_cursor + offset - (expected_cursor + expected[4] - cell / 2)) <= 1, (
                        location, flags, spaced, actual, expected)
                    assert vertical == expected[5]
                else:
                    assert actual == expected, (location, flags, spaced, actual, expected)
                actual_cursor += advance
                expected_cursor += expected[2]

        for text in controls:
            assert shape(engine, text, {}) == shape(engine, text, {COMPACTION: True}), (location, text)
    for text, saved in (
        ("x := .= y", 1), ("x && ?? y", 1), ("x := y .= z", 2), ("x << y >> z", 2),
        ("x https://host y", 0), ("Vec<Vec<T>>", 0), ("x != y", 0), ("x => y", 0),
    ):
        rows = shape(engine, text, {})
        assert sum(SPACED_SUFFIX in row[0] and row[0].endswith(".0") for row in rows) == saved, (
            location, text, rows)
        assert sum(row[2] for row in rows) == (len(text) - saved) * cell, (location, text, rows)


def check_binary_ligatures(engine, cell, font, glyphs, location):
    names = binary_ligature_names(font)
    carets = carets_at(font, location, names.values())
    for token, name in names.items():
        compound, origin = glyphs[name]._getGlyphAndOffset()
        assert carets[name] == [cell * i for i in range(1, len(token))], (location, token)
        assert len(compound.components) == len(token), (location, token)
        left, _, right, _ = raw_outline(glyphs, name).bounds
        assert abs(left + right - len(token) * cell) <= 3, (location, token, left, right)
        paths = [raw_outline(glyphs, part.glyphName).transform(translateX=part.x + origin, translateY=part.y)
                 for part in compound.components]
        if token == "&&":
            assert compound.components[0].glyphName == LEADING_AMPERSAND
            first, second = map(ink_extents, paths)
            gap = min(second[row][0] - first[row][1] for row in first.keys() & second.keys())
            assert abs(gap - .13 * cell) < 7, (location, token, gap)
        else:
            for before, after, gap in zip(paths[:-1], paths[1:], GAP_RATIOS[token], strict=True):
                assert abs((after.bounds[0] - before.bounds[2]) - gap * cell) <= 4, (location, token)

        samples = [f"x {token} y", f"x  {token}  y"]
        if token != "||":
            samples.extend((token, f"x{token}y"))
        for text in samples:
            for liga, calt, flip in product((False, True), repeat=3):
                flags = {"liga": liga, "calt": calt, COMPACTION: flip}
                rows = shape(engine, text, flags)
                compact = liga and calt != flip and text == f"x {token} y"
                assert sum(row[2] for row in rows) == (len(text) - compact) * cell, (location, text, flags, rows)
                assert any(row[0].partition(SPACED_SUFFIX)[0] == name for row in rows) == liga, (
                    location, text, flags, rows)

    for text in ("||", "x||y", "x|| y", "x ||y", "map(|| x)", "a&&&b", "a???b",
                 "a<<<b", "a>>>b", "Vec<Vec<T>>", "Vec<Vec<Vec<T>>>", "x->>y", "x<<-y"):
        for calt in (False, True):
            rows = shape(engine, text, {"calt": calt})
            assert all(row[0].partition(SPACED_SUFFIX)[0] not in names.values() for row in rows), (
                location, text, calt, rows)


def check_extended_operators(engine, cell, font, glyphs, location, names, compactable):
    binary = binary_ligature_names(font)
    greater = raw_outline(glyphs, "greater")
    haskell_greater = raw_outline(glyphs, HASKELL_GREATER)
    assert haskell_greater.bounds == greater.bounds, location
    assert abs(haskell_greater.area - greater.area) < 1, location
    assert all(contour.clockwise for contour in haskell_greater.contours), location
    bar_left, bar_bottom, bar_right, bar_top = raw_outline(glyphs, PIPE_BAR).bounds
    for direction, donor in ((PIPE_LEFT, "less"), (PIPE_RIGHT, "greater")):
        triangle = raw_outline(glyphs, direction)
        contours = list(triangle.contours)
        assert len(contours) == 2 and contours[0].clockwise != contours[1].clockwise, (location, direction)
        left, bottom, right, top = triangle.bounds
        donor_left, donor_bottom, donor_right, donor_top = raw_outline(glyphs, donor).bounds
        assert (bottom, top, right - left) == (donor_bottom, donor_top, donor_right - donor_left), (location, direction)
        assert (bar_bottom, bar_top) == (bottom, top), (location, direction)
        inner_left, _, inner_right, _ = next(contour.bounds for contour in contours if contour.bounds != triangle.bounds)
        back_width = right - inner_right if direction == PIPE_LEFT else inner_left - left
        assert abs(back_width - (bar_right - bar_left)) <= 1, (location, direction, back_width)
    carets = carets_at(font, location, names.values())
    for token, name in names.items():
        assert carets[name] == [cell * i for i in range(1, len(token))], (location, token)
        left, _, right, _ = raw_outline(glyphs, name).bounds
        assert abs(left + right - len(token) * cell) <= 4, (location, token, left, right)
        drawing, _ = glyphs[name]._getGlyphAndOffset()
        if token in (*WRAPPED, ">=>"):
            donors = [part.glyphName for part in drawing.components]
            assert donors.count(HASKELL_GREATER) == token.count(">"), (location, token, donors)
        if token in PIPES:
            parts = [part.glyphName for part in drawing.components]
            assert parts.count(PIPE_BAR) == len(token) - 2, (location, token, parts)
            assert (parts[0] == PIPE_LEFT if token[0] == "<" else parts[-1] == PIPE_RIGHT), (location, token)
        for first, second in zip(drawing.components, drawing.components[1:]):
            if first.glyphName == second.glyphName and first.glyphName in {"less", "greater"}:
                reference, _ = glyphs[f"{first.glyphName}_{first.glyphName}.liga"]._getGlyphAndOffset()
                left_chevron, right_chevron = reference.components
                assert abs((second.x - first.x) - (right_chevron.x - left_chevron.x)) <= 2, (location, token)
        samples = (("", ""), (" ", " "), ("  ", "  "))
        asymmetric = (("", " "), (" ", ""), (" ", "  "), ("  ", " "))
        for before, after in samples + (asymmetric if token in SINGLE_PIPES else ()):
            text = f"x{before}{token}{after}y"
            for liga, calt, flip in product((False, True), repeat=3):
                flags = {"liga": liga, "calt": calt, COMPACTION: flip}
                rows = shape(engine, text, flags)
                compact = liga and calt != flip and token in compactable and (
                    token in SINGLE_PIPES or before == after == " "
                )
                drawn = name + (SPACED_SUFFIX + "1.0" if compact else "")
                assert sum(row[2] for row in rows) == (len(text) - compact) * cell, (location, text, flags, rows)
                assert (drawn in {row[0] for row in rows}) == liga, (location, text, flags, rows)
                if compact:
                    ligature, = [row for row in rows if row[0] == drawn]
                    assert ligature[2] == (len(token) - 1) * cell and abs(ligature[4] + cell / 2) <= 1
                    margin = (ligature[2] - compact_ink_limit(glyphs, token, binary)) / 2
                    assert left + ligature[4] >= margin - 2 and right + ligature[4] <= ligature[2] - margin + 2
        if token not in SINGLE_PIPES:
            for before, after in asymmetric:
                text = f"x{before}{token}{after}y"
                assert shape(engine, text, {}) == shape(engine, text, {COMPACTION: True}), (location, text)

    for text, tall_pairs in (
        ("Outer<List<*>>", 2), ("A<$>", 1), ("Foo<Bar<Baz<T>>>", 3),
        ("Foo<Bar<T>>=x", 2), ("Foo<Bar<Baz<T>>>=x", 3), ("(): Foo<T>=>x", 1),
        ("map(|| x)", 0), ("x <|||| y", 0), ("x ||||> y", 0), ("n>>>>2", 0),
    ):
        rows = shape(engine, text, {})
        assert sum(row[0].startswith("greater.generic") for row in rows) == tall_pairs, (location, text, rows)
        assert all(row[0].partition(SPACED_SUFFIX)[0] not in names.values() for row in rows), (location, text, rows)

    for text, saved in (("x &&= <<= y", 1), ("x <<= y >>= z", 2), ("x &&= y ||= z", 2)):
        rows = shape(engine, text, {})
        assert sum(row[2] for row in rows) == (len(text) - saved) * cell, (location, text, rows)


def check_unicode_operators(engine, cell, font, glyphs, location):
    cmap = font.getBestCmap()
    classes = font["GDEF"].table.GlyphClassDef.classDefs
    for char, name in UNICODE_OPERATORS.items():
        assert cmap[ord(char)] == name and classes[name] == 1, (char, name)
        left, _, right, _ = raw_outline(glyphs, name).bounds
        assert 0 < left < right < cell, (location, char, left, right)
        if char in "◇□":
            contours = list(raw_outline(glyphs, name).contours)
            assert len(contours) == 2 and contours[0].clockwise != contours[1].clockwise, (location, char)

    expected = list(UNICODE_OPERATORS.values())
    for flags in ({}, {"liga": False, "calt": False, COMPACTION: False},
                  {LOGIC: True, LOOSE_EQUALITY: True, COMPACTION: True}):
        rows = shape(engine, "".join(UNICODE_OPERATORS), flags)
        assert [row[0] for row in rows] == expected and all(row[2] == cell for row in rows), (location, flags, rows)


def check_fractions(engine, cell, font, glyphs, location):
    cmap = font.getBestCmap()
    equal_gaps = "zero.numr.compact" in glyphs
    if equal_gaps:
        from check_fraction_balance import check_spacing
        check_spacing(engine, glyphs, location)
    for char, name in FRACTION_SYMBOLS.items():
        assert cmap[ord(char)] == name, (char, name)
        left, _, right, _ = raw_outline(glyphs, name).bounds
        assert 0 < left < right < cell, (location, char, left, right)
        assert [(row[0], row[2]) for row in shape(engine, char, {})] == [(name, cell)], (location, char)
        drawing, _ = glyphs[name]._getGlyphAndOffset()
        parts = [raw_outline(glyphs, donor).transform(*matrix)
                 for donor, matrix in (component.getComponentInfo() for component in getattr(drawing, "components", ()))]
        assert not any(overlaps(first, second) for first, second in combinations(parts, 2)), (location, char)
        if char == "‰":
            percent, _ = glyphs["percent"]._getGlyphAndOffset()
            upper, lower, slash = (component.glyphName for component in percent.components)
            assert [part.glyphName for part in drawing.components] == [upper, lower, lower, slash]
            for part in drawing.components[:3]:
                _, (xx, xy, yx, yy, _, _) = part.getComponentInfo()
                assert xx == yy and xy == yx == 0 and abs(abs(xx) - PERMILLE_RING_SCALE) < .0001

    for numerator, denominator in (("1", "2"), ("12", "345"), ("123", "345"),
                                   ("1234567890", "9876543210"), ("12345678901", "98765432109"), ("1", "10")):
        text = numerator + "/" + denominator
        plain = shape(engine, text, {})
        assert [row[0] for row in plain] == [cmap[ord(char)] for char in text], (location, text, plain)
        assert all(row[2] == cell for row in plain), (location, text, plain)
        for slash in ("/", "⁄"):
            rows = shape(engine, numerator + slash + denominator, {"frac": True})
            expected = ([cmap[ord(char)] + ".numr" for char in numerator] + [FITTED_SLASH]
                        + [cmap[ord(char)] + ".dnom" for char in denominator])
            assert [row[0] for row in rows] == expected, (location, text, rows)
            assert [row[1] for row in rows] == list(range(len(text))), (location, text, rows)
            assert sum(row[2] for row in rows) == cell * (len(text) - 1), (location, text, rows)
            cuts = [cell - row[2] for row in rows]
            idx = len(numerator)
            assert all(cut > 0 for cut in cuts[idx - 1:idx + 2]), (location, text, rows)
            assert not any(cuts[:idx - 1] + cuts[idx + 2:]), (location, text, rows)
            for row in (rows[:idx], rows[idx + 1:]):
                if not equal_gaps and 1 < len(row) <= MAX_OPTICAL_ROW_DIGITS:
                    pitches = [first[2] + second[4] - first[4] for first, second in zip(row, row[1:])]
                    assert max(pitches) - min(pitches) <= 2, (location, text, row)
                    assert .79 * cell <= min(pitches) <= max(pitches) <= .97 * cell, (location, text, pitches)
    for tag in ("numr", "dnom"):
        glyph, = shape(engine, "1", {tag: True})
        assert glyph[0].endswith("." + tag) and glyph[2] == cell, (location, tag, glyph)
    for text, frac, matches in (("2 ⅜", False, True), ("2⅜", False, False), ("12 ½", True, True),
                                ("2 3/8", True, True),
                                ("2 3⁄8", True, True), ("2 3/8", False, False),
                                ("2  ⅜", True, False), ("2\u00a0⅜", True, False), ("a ⅜", True, False),
                                ("½ ⅜", True, False)):
        for calt, flip, liga in product((False, True), repeat=3):
            flags = {"frac": frac, "calt": calt, COMPACTION: flip, "liga": liga}
            rows = shape(engine, text + "Z", flags)
            expected = matches and calt != flip
            reference = shape(engine, text + "Z", flags | {COMPACTION: calt})
            assert [row[1] for row in rows] == list(range(len(text) + 1)), (location, text, rows)
            assert sum(row[2] for row in reference) - sum(row[2] for row in rows) == cell * expected
            assert sum(row[0].startswith(MIXED_WHOLE_PREFIX) and row[2] == 0 for row in rows) == expected, (
                flags, text, rows,
            )


def check_code_static(path):
    engine = hb.Font(hb.Face(path.read_bytes()))
    cell = shape(engine, " ", {})[0][2]
    for symbol in FRACTION_SYMBOLS:
        row, = shape(engine, symbol, {})
        assert row[2] == cell, (path, symbol, cell, row)
    for text, flags, cells in (
        ("123/345", {"frac": True}, 6), ("2 ⅜", {}, 2), ("2 ⅜", {COMPACTION: True}, 3),
        ("n <<= 2", {}, 6), ("n <<= 2", {COMPACTION: True}, 7), ("x &&= y", {}, 6),
        ("x >>= y", {}, 6), ("x ||> y", {}, 6), ("↞↠≡⅜‰", {}, 5),
    ):
        rows = shape(engine, text, flags)
        assert sum(row[2] for row in rows) == cells * cell, (path, text, flags, rows)
    if "cv04" in {record.FeatureTag for record in TTFont(path)["GSUB"].table.FeatureList.FeatureRecord}:
        for text, flags, cells in (
            ("&'static", {}, 8), ("&'static", {"cv04": True}, 7),
            ("<'i, 'j>", {"cv04": True}, 6), ("'a'", {"cv04": True}, 3),
            ("n <<< 2", {}, 6), ("n<<<2", {}, 5), ("n <<< 2", {COMPACTION: True}, 7),
        ):
            assert sum(row[2] for row in shape(engine, text, flags)) == cells * cell, (path, text, flags)


def check_code(source, candidate, *, require_extended=False):
    baseline = hb.Font(hb.Face(source.read_bytes()))
    engine = hb.Font(hb.Face(candidate.read_bytes()))
    with TTFont(source) as original, TTFont(candidate) as review:
        sanitize(review)
        tags = set(features(review, "GSUB")) | set(features(review, "GPOS"))
        assert not tags & {"ss02", "ss03", "ss05", "ss06", "ss08"}
        assert {LOGIC, LOOSE_EQUALITY, COMPACTION} <= tags
        syntax = syntax_names(original)
        retired = {syntax[token] + suffix for token in POSITIONED_SYNTAX for suffix in ("", ".hairline")}
        names = review.getGlyphOrder()
        assert retired.isdisjoint(names)
        assert "colon_colon.liga" not in names
        assert not any(is_positioned_closer(name) or name.startswith(("anglePair", "colon.positioned"))
                       for name in names)
        assert "temp.anglePair.0.tallRight" in names
        assert not any(name.startswith(TEMP_GLYPH_PREFIX) for _, rows in inventory(review) for name, _ in rows)
    recipe = json.loads(RECIPE_PATH.read_text())
    default_samples = {case["text"] for case in fixtures(tags, recipe)}
    default_samples.update(("namespace window", "HTTPServer ParseResponse", "f(a,...rest)", "Vec<T>::new()"))
    toggles = [("ss04", "IOI", lambda name: ".texture." in name)]
    if "ss07" in tags:
        toggles.append(("ss07", "([x])", lambda name: name.endswith(".hairline")))

    original, review = TTFont(source), TTFont(candidate)
    extended = extended_names(review)
    if require_extended or set(extended.values()) & set(review.getGlyphOrder()):
        assert set(extended.values()) <= set(review.getGlyphOrder())
        assert {"frac", "numr", "dnom"} <= tags
        compactable = compactable_drawings(review, extended)
        assert {"&&=", "<<=", ">>=", "||=", ">>>", ">>>=", "<|", "|>", "<||", "||>"} <= compactable.keys()
    else:
        extended = {}
    for weight, width in product((350, 400, 500), (94, 97, 100, 104, 108)):
        location = {"wght": weight, "wdth": width}
        baseline.set_variations(location)
        engine.set_variations(location)
        cell = shape(engine, " ", {})[0][2]
        source_glyphs = original.getGlyphSet(location=location)
        glyphs = review.getGlyphSet(location=location)
        check_two_cell_operators(engine, cell, glyphs, location)
        check_positioned_syntax(engine, cell, source_glyphs, glyphs, syntax, location, "ss07" in tags)
        check_colon_equal(engine, cell, source_glyphs, glyphs, syntax[":="], location)
        check_operator_widths(baseline, engine, cell, location)
        check_spaced_operators(engine, cell, location, extended=extended)
        check_spaced_range(engine, cell, glyphs, location)
        check_binary_ligatures(engine, cell, review, glyphs, location)
        if extended:
            check_extended_operators(engine, cell, review, glyphs, location, extended, compactable)
            check_unicode_operators(engine, cell, review, glyphs, location)
            check_fractions(engine, cell, review, glyphs, location)
        check_nested_closers(baseline, engine, cell, {}, location)
        if "ss07" in tags:
            check_nested_closers(baseline, engine, cell, {"ss07": True}, location)
        for text in sorted(default_samples):
            expected = normalize_closers(shape(baseline, text, {}))
            if not any(token in text for token in ("::", *RELAXED_OPERATORS)) and not any(
                row[0] in retired for row in expected
            ):
                actual = normalize_closers(shape(engine, text, {}))
                if not any(SPACED_SUFFIX in row[0] for row in actual):
                    assert actual == expected, (location, text)
        for tag, sample, has_style in toggles:
            for calt, flip, kern in product((False, True), repeat=3):
                settings = {"calt": calt, tag: flip, "kern": kern}
                rows = shape(engine, sample, settings)
                assert any(has_style(row[0]) for row in rows) == (calt != flip), (location, settings, rows)
                assert all(not row[0].startswith(TEMP_GLYPH_PREFIX) for row in rows), (location, settings, rows)
        for calt in (False, True):
            text = "namespace window"
            spaced = shape(engine, text, {"calt": calt, "kern": True})
            neutral = shape(engine, text, {"calt": calt, "kern": False})
            assert [row[:4] for row in spaced] == [row[:4] for row in neutral], (location, calt)
            assert any(row[4] for row in spaced), (location, calt, spaced)
            assert all(row[4] == 0 for row in neutral), (location, calt, neutral)
        for text, flag, form in (("x === y", LOOSE_EQUALITY, "equal_equal_equal.liga.loose"),
                                 ("a !p", LOGIC, "logicalnot")):
            for calt, enabled in product((False, True), repeat=2):
                rows = normalize_closers(shape(engine, text, {"calt": calt, flag: enabled}))
                assert any(row[0] == form for row in rows) == enabled, (location, text, form, calt, rows)


def check_sans(source, candidate, *, extend_light=False):
    with TTFont(source) as baseline, TTFont(candidate) as font:
        sanitize(font)
        if extend_light:
            from extend_light_weight import extend_light_weight

            extend_light_weight(baseline)
        for tag in ("glyf", "gvar", "hmtx", "cmap", "GPOS", "GDEF", "fvar"):
            assert font.getTableData(tag) == baseline.getTableData(tag), (candidate, tag)
        upright = not bool(font["OS/2"].fsSelection & 1)
    engine = hb.Font(hb.Face(candidate.read_bytes()))

    def names(text, flags):
        return [row[0] for row in shape(engine, text, flags)]

    for weight in (300, 400, 600):
        engine.set_variations({"wght": weight})
        assert names("ai li QU", {}) == "a i space l i space Q U".split()
        assert names("fi fl ff tt", {}) == "fi space fl space f_f space t_t".split()
        assert names("ai li QU", {"dlig": True, "liga": False}) == (
            ("a_i" if upright else "a i") + " space l_i space Q U"
        ).split()
        assert names("Q QU Qu", {"swsh": True}) == "Q space Q_U space Q u".split()
        assert names("a G g q", {"salt": True}) == "a space G.ss01 space g.ss01 space q.ss01".split()
        if upright:
            assert names("ai li", {"cv01": True, "dlig": True}) == "a.ss01 i space l_i".split()


def check_selected_code(source, candidate, settings):
    if settings.get("source_rebuild"):
        from bundle_release import check_source_rebuild
        from code_lifetime_accent import verify_lifetime_accent

        check_source_rebuild("code", candidate, settings)
        verify_lifetime_accent(candidate)
        return
    if settings.get("punctuation_release"):
        from code_punctuation_release import verify_punctuation_release

        label = "italic_font" if "-Italic" in candidate.name else "font"
        verify_punctuation_release(ROOT / settings[label], candidate)
        return
    if settings.get("case_positioning"):
        with TTFont(candidate) as font:
            case_positioned = "case" in features(font, "GPOS")
            operator_review = font["name"].getDebugName(16).endswith("Operator Review")
        if case_positioned:
            label = "italic_font" if "-Italic" in candidate.name else "font"
            reference = ROOT / settings[label]
            if settings.get("x_height_axis"):
                from code_lifetime_accent import verify_lifetime_accent
                from code_operator_review import SHIFT_SPACE, verify_operator_review
                from code_x_height_trial import verify

                if baseline := settings.get("x_height_reference"):
                    reference = ROOT / baseline / candidate.name
                with TTFont(candidate) as font:
                    operator_fixes = SHIFT_SPACE in font.getGlyphOrder()
                if operator_fixes:
                    release_source = settings.get("operator_review_source")
                    released = (ROOT / release_source / candidate.name if release_source else
                                (ROOT / release_families()["code"]["font"]).with_name(candidate.name))
                    verify(reference, released)
                    verify_operator_review(released, candidate)
                    verify_lifetime_accent(candidate)
                else:
                    verify(reference, candidate)
            elif settings.get("math_shape"):
                from code_math_shape_trial import verify_math_review

                verify_math_review(reference, candidate)
            elif settings.get("x_height_alignment"):
                from code_case_positioning import verify_x_height_alignment

                verify_x_height_alignment(reference, candidate)
            elif settings.get("boundary_spacing"):
                from code_boundary_trial import verify_boundary_spacing

                verify_boundary_spacing(reference, candidate)
            else:
                from code_case_positioning import verify_case_positioning

                verify_case_positioning(reference, candidate)
            return
        assert operator_review, candidate
    check_code(source, candidate, require_extended=settings.get("extended_operators", False))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("fonts", type=Path, help="review-fonts directory produced by the proof builder")
    args = parser.parse_args()
    families = release_families()
    for family in ("code", "sans", "system"):
        source = ROOT / families[family]["font"]
        settings = RECIPE["typography"][family]
        if family == "code" and (feature_source := settings.get("feature_source")):
            source = ROOT / feature_source / source.name
        elif settings.get("proportional_fractions"):
            source = ROOT / settings["font"]
        for path in (source, source.with_name(families[family]["stem"] + "-Italic-VF.ttf")):
            candidate = args.fonts / path.name
            if family == "code":
                check_selected_code(path, candidate, settings)
            else:
                from proportional_fractions import verify_proportional_fractions

                verify_proportional_fractions(path, candidate, family)
            print(f"{path.name} feature routing passed", flush=True)


if __name__ == "__main__":
    main()
