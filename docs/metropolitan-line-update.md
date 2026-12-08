# Metropolitan Line upstream review

Transit 1.5.2 uses the Metropolitan Line 1.003 sources. Cyreal’s 1.004 work is in the Glyphs source, and its checked-in TTF contains the older outlines. Google Fonts’ branch has a newer build with an older internal version string. The review uses commit IDs to identify both sources. [Cyreal source](https://github.com/cyrealtype/metropolitan-line/tree/de00e9bbdcb1b6f86eebca6e43aecd9277b6f8f3) · [Google Fonts source](https://github.com/googlefonts/metropolitan-line/tree/56a7f60903363c035b480d2bbc16ecd2bf4e1cf3)

| Change | Review fonts |
| --- | --- |
| Accented stylistic forms | Sans and System each gain all 40 upstream forms, including accented `a`, `g`, `G`, `H`, `K`, and `W` forms. They use Transit’s own base alternates and marks. The existing stylistic sets select them, and the accented forms follow `salt` or `cv01` wherever the corresponding base letter already does. |
| En and em dashes | Sans and System gain 35 units of space on each side. The original dash strokes keep their length and thickness. |
| `ť` spacing | Sans and System give `ť` enough space for the full glyph in isolation. The upstream lowercase pairs draw the next letter closer where the shapes have room. |
| Miniature five | Superscript `⁵` uses the same drawing and width as subscript `₅` in all three families. Code keeps its grid. |

The revisions to `Æ`, `f`, `Ł` and `ł`, the lower double quote, and the general outline cleanup are separate drawing comparisons. The Code `ď` overhang also needs its own fixed-grid fitting review.

Build the review fonts with `python tools/metropolitan_line_update.py OUTPUT`. The recipe records both upstream commits and the inputs used to measure the changes. The build starts from the tagged Transit 1.5.2 variable faces and checks the resulting fonts with OpenType Sanitizer and HarfBuzz. The upright and italic review faces use separate family names for side-by-side installation. [Review recipe](../recipes/metropolitan-line-update.json)
