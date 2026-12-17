# Programming ligature coverage

The audit uses the regular TTFs from three published reference releases. It checks named punctuation sequences and common contextual forms with HarfBuzz. [JetBrains Mono 2.304](https://github.com/JetBrains/JetBrainsMono/releases/tag/v2.304) · [Fira Code 6.2](https://github.com/tonsky/FiraCode/releases/tag/6.2) · [Cascadia Code 2407.24](https://github.com/microsoft/cascadia-code/releases/tag/v2407.24)

The comparison measures both substituted glyphs and their positions. **Full** indicates that the font shapes the sequence as a unit. **Contextual** indicates that the result depends on adjacent text or spaces. **Partial** indicates that a shorter form accounts for the result. Code's existing full-cell underscores meet directly in runs such as `__`. These classifications measure formation. The outline review checks the actual component drawings and positions separately.

## Code treatment

- **Comments and markup** fit line and block markers, attributes, and tag delimiters. Examples include `///`, `//!`, `/*`, `*/`, `(*`, `*)`, `#!`, `#[`, `</`, and `/>`.
- **Operators and ranges** fit repeated marks, assignments, and functional forms. Examples include `++`, `**`, `:::`, `..<`, `//=`, `=:=`, `<~`, and `|->`. GPOS raises the middle star in `***` by 0.15 em, matching the three references' component layout while preserving one caret position per input character.
- **Drawn ligatures** use Code's own components for long arrows, `<+>`, `<~>`, and `_|_`. The long arrows extend the shared shaft and keep their full input advance. Their caret positions follow the width axis.
- **Existing contextual behavior** still distinguishes comparisons from generic delimiters, protects nested angle brackets and turbofish, and applies self-alignment to its existing operator and comment-space rules. Logical `||` continues to require spaces on both sides.

The inventory focuses on programming tokens. Cascadia also includes patterns for drawing continuous lines and decorative runs. [Cascadia coding ligature coverage](https://github.com/microsoft/cascadia-code/wiki/Coding-ligature-coverage)

## Reproduce the review

```sh
python tools/stage_typography.py --review-output .build/standard-ligatures
python tools/code_ligature_proof.py .build/standard-ligatures/code .build/ligature-proof
python tools/code_ligature_coverage.py .build/standard-ligatures/code/DaikonicTransitCode-VF.ttf \
  .build/ligature-proof/Coverage.tsv \
  --jetbrains /path/to/JetBrainsMono-Regular.ttf \
  --fira /path/to/FiraCode-Regular.ttf \
  --cascadia /path/to/CascadiaCode-Regular.ttf
```

The proof uses upright and italic Book with `liga` off and on. A 14 px sheet shows `&&` and `&&=` with and without spaces, plus `***` in emphasis, parentheses, and comments. The checks also cover one-sided spaces, longer literal runs, advances, carets, and feature toggles at Book, Regular Tall, and the extrema of the weight, width, and x-height axes.
