# Metropolitan Line upstream review

Transit 1.5.2 uses the Metropolitan Line 1.003 sources. Cyreal’s 1.004 work is in the Glyphs source, and its checked-in TTF contains the older outlines. Google Fonts’ branch has a newer build with an older internal version string. The review uses commit IDs to identify both sources. [Cyreal source](https://github.com/cyrealtype/metropolitan-line/tree/de00e9bbdcb1b6f86eebca6e43aecd9277b6f8f3) · [Google Fonts source](https://github.com/googlefonts/metropolitan-line/tree/56a7f60903363c035b480d2bbc16ecd2bf4e1cf3)

| Change | Review fonts |
| --- | --- |
| Accented stylistic forms | Sans and System each gain all 40 upstream forms, including accented `a`, `g`, `G`, `H`, `K`, and `W` forms. They use Transit’s own base alternates and marks. The existing stylistic sets select them, and the accented forms follow `salt` or `cv01` wherever the corresponding base letter already does. |
| En and em dashes | Sans and System gain 35 units of space on each side. The original dash strokes keep their length and thickness. |
| `ť` spacing | Sans and System give `ť` enough space for the full glyph in isolation. The upstream lowercase pairs draw the next letter closer where the shapes have room. |
| Miniature five | Superscript `⁵` uses the same drawing and width as subscript `₅` in all three families. Code keeps its grid. |

## Other upstream changes

The two branches share several fixes but differ in their handling of Czech and Slovak carons. The figures in the table compare the Glyphs source and rebuilt or checked-in TTFs with the Transit 1.003 donor.

| Change | Cyreal 1.004 source | Google Fonts branch |
| --- | --- | --- |
| Letterforms | Reworks the joins in `Æ`, adjusts `f`, and redraws the strokes in `Ł` and `ł`. | Carries related `Æ`, `f`, and `Ł`/`ł` edits. The `Ł` advance is five units wider than Cyreal’s. This branch also changes `œ` and reorders the geometry of `Œ`. |
| Carons and kerning | Changes `Ď`’s top anchor and makes the side marks in `ď` and `ľ` auto-aligned. `ť` grows from 430 to 520 units before kerning. Most new `ť` pairs tighten against lowercase, and ordinary `ty` gets a negative kern. | Also makes `ď` and `ľ` auto-aligned. `ť` keeps its 430-unit advance and gains positive clearance for selected followers, including an uppercase group and several ascenders. |
| Quotes and currency | The lower double quote `„` uses the closing double quote’s spacing and goes from 457 to 358 units. The high closing double quote also gets explicit sidebearing references. | Carries the low-quote and sidebearing changes, plus geometry edits to double quotes, the alternate dollar sign and several other currency symbols. |
| Line metrics and spacing | Typographic and `hhea` ascender/descender values change from +950/−250 to +1000/−300. Windows clipping bounds expand too. | Uses the same typographic and `hhea` values, with the prior Windows clipping bounds. The nonbreaking space tracks the regular space in the source. Both still compile to 250 units at Regular. |
| Outline cleanup | The targeted fixes above account for the visible edits in the current source. | The cleanup commit touches 79 existing glyphs. After ignoring contour order and start points, 76 still have node-sequence changes. Examples include miniature numerals, `@`, `#`, `^`, braces, comparison signs, currency symbols, and several arrows. Percent, `g.ss02`, and `Q_U` change only in contour order or starting point in that commit. |
| Additional material | Adds the Metropolitan Line Delta project plan and proposed optical contrast axes. The source still contains one Regular master. | Adds the 40 unencoded stylistic variants used in the Transit review. The encoded character map is the same as 1.003. |

The remaining drawing comparisons for Transit include `Æ`, `f`, `Ł/ł`, `œ`, the low double quote, and the cleanup of symbols and miniature figures. The divergent `ť` kerning and the Code `ď` overhang each need a family-specific spacing check. [Cyreal changes since 1.003](https://github.com/cyrealtype/metropolitan-line/compare/v1.003...main) · [Google Fonts fixes](https://github.com/googlefonts/metropolitan-line/pull/4) · [Google Fonts outline cleanup](https://github.com/googlefonts/metropolitan-line/commit/6bba7a0)

Build the review fonts with `python tools/metropolitan_line_update.py OUTPUT`. The recipe records both upstream commits and the inputs used to measure the changes. The build starts from the tagged Transit 1.5.2 variable faces and checks the resulting fonts with OpenType Sanitizer and HarfBuzz. The upright and italic review faces use separate family names for side-by-side installation. [Review recipe](../recipes/metropolitan-line-update.json)
