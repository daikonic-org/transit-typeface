# Metropolitan Line 1.004 donor update

Transit 1.5.2 uses the Metropolitan Line 1.003 sources. Cyreal’s 1.004 work is in the Glyphs source, and its checked-in TTF contains the older outlines. Google Fonts’ branch has a newer build with an older internal version string. The review uses commit IDs to identify both sources. [Cyreal source](https://github.com/cyrealtype/metropolitan-line/tree/de00e9bbdcb1b6f86eebca6e43aecd9277b6f8f3) · [Google Fonts source](https://github.com/googlefonts/metropolitan-line/tree/56a7f60903363c035b480d2bbc16ecd2bf4e1cf3)

| Change | Review fonts |
| --- | --- |
| Accented stylistic forms | Sans and System each gain all 40 upstream forms, including accented `a`, `g`, `G`, `H`, `K`, and `W` forms. They use Transit’s own base alternates and marks. The existing stylistic sets select them, and the accented forms follow `salt` or `cv01` wherever the corresponding base letter already does. |
| Inherited outlines | The 1.004 donor supplies the revised `Æ`, `f`, `Ł/ł`, `œ`, low double quote, and the compatible figure and symbol cleanup. Sans rebuilds its weights and italic from the donor. System and Code derive their family-specific forms from Sans. |
| En and em dashes | Sans and System gain 35 units of space on each side. The original dash strokes keep their length and thickness. |
| `ť` spacing | Sans and System use Cyreal’s wider advance and measure the Google pair positions in that coordinate system. When both branches define a pair, the donor uses the greater clearance. The variable-font check adds any further clearance the adapted drawing needs. |
| Miniature five | Superscript `⁵` uses the same drawing and width as subscript `₅` in all three families. Code keeps its grid. |
| Vertical metrics | Sans and System inherit the +1000/−300 typographic metrics. Their Windows and `hhea` bounds cover the expanded metrics and any larger existing bounds. Code uses its established terminal metrics. |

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

Transit’s own punctuation, arrows, delimiters, and other original drawings remain the authority wherever a family has replaced the upstream form. The build records inherited changes and Code-specific drawings in `review.json`. [Cyreal changes since 1.003](https://github.com/cyrealtype/metropolitan-line/compare/v1.003...main) · [Google Fonts fixes](https://github.com/googlefonts/metropolitan-line/pull/4) · [Google Fonts outline cleanup](https://github.com/googlefonts/metropolitan-line/commit/6bba7a0)

Build the review fonts with `python tools/metropolitan_line_update.py OUTPUT`. The pinned source snapshots and compiler produce an editable combined Glyphs donor under `OUTPUT/donor`. Transit rebuilds each family with both donors and identifies the changed drawings and advances. The review fonts carry those rebuilt glyphs in the 1.5.2 layout and feature tables. OpenType Sanitizer and HarfBuzz check the resulting upright and italic variable fonts. The review family names allow side-by-side installation. [Review recipe](../recipes/metropolitan-line-update.json)

## Sans and System construction review

Run `python tools/sans_donor_review.py OUTPUT` to build upright and italic Sans and System review fonts from the pinned merged donor. The build uses Metropolitan Line’s native curves for the base letters, figures, at sign, and fixed-weight ornaments. It cuts dot contours out of the donor’s sentence punctuation and recombines the bodies with the shared Transit diamond. The quotation crowns follow the donor’s flat terminals. The arrow construction uses the live equals strokes at each weight, and the hook ligatures and italic returns take their curves from the rebuilt letters.

System takes the rebuilt Sans as its input, then applies its existing lowercase proportions, optical sizes, width axis and tabular grid. Its spacing pass recalculates advances for the affected letters. The width axis changes the space around archival artwork while preserving the outlines. In both families, **Metropolitan Line Arrows** (`ss10`) substitutes the original `←` and `→` drawings without changing their advances. The existing `ss01`–`ss04` arrow styles remain available.

The review carries over the 1.5.3 character map, existing substitutions and named styles. The script checks affected outlines and advances, tests the stylistic set on every supported arrow, and checks System’s tabular grid across preset weight, width and optical-size combinations. It runs the existing kerning clearance pass and writes a vector proof alongside each family’s review fonts.

The System builder regenerates the low-fork `y` from the scaled Sans outline and builds the shared accented alternates, fractions, and per mille at its final axis settings. Upright Sans and System offer **Single-storey g** (`ss11`), built from the current `q` bowl and reflected `l` return before the italic slant. The stylistic set also covers precomposed and decomposed `ğ ĝ ġ ģ`.

## Code construction review

Run `python tools/code_donor_review.py OUTPUT` to build the upright and italic Code review from the same Sans donor. The Code builder applies its width classes, fixed cells and custom constructions, then reapplies the released punctuation weight and dot clearance. It rebuilds arrowheads and shafts for the Unicode arrows and Code ligatures from the same donor geometry.

The review preserves Code’s character map, feature tables, advances, ligature carets and named presets, including Regular Tall. It checks the glyph advances and shaping across weight, width and x-height, and writes a syntax specimen, an interactive glyph proof for each style, and a report of the regenerated outlines.
