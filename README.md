# Daikonic Transit

Three companion typefaces for text, interfaces and code. Daikonic Transit brings the humanist proportions and diamond details of Johnston-inspired lettering into a shared family: **Daikonic Transit Sans**, **Daikonic Transit System** and **Daikonic Transit Code**.

![Daikonic Transit Sans, System and Code](specimens/Transit-Family.png)

[Download Daikonic Transit 1.5.0](https://github.com/daikonic-org/transit-typeface/releases/tag/Transit-1.5.0) · [Open interactive proofs](https://daikonic-org.github.io/transit-typeface/) · [Browse specimens](specimens/)

All three typefaces come in upright and italic.

The 9° italics use a single-storey `a`, a descending `f` and an open, single-storey `g`. Upright and italic include fitted `ff` and `tt` ligatures through `liga`. See the [italic letterforms](releases/2026.11.22/specimens/Italic-Letterforms.svg) and [paired stems](releases/2026.11.22/specimens/Paired-Stems.svg).

## Daikonic Transit Sans

A proportional font for identity, headings, signage and editorial text, and the foundation of the Transit family. Based on [Metropolitan Line](https://github.com/cyrealtype/metropolitan-line), an open-source interpretation of Edward Johnston’s London Underground lettering, Sans retains its humanist character, rounded forms and distinctive diamond details while extending it into a range of weights.

- Five named weights: **Light, Book, Regular, Medium and SemiBold**, available individually or through a variable weight range of 250–600.
- Proportional spacing, kerning and accented-character positioning.
- Standard `fi` and `fl` ligatures under `liga`, with optional hooked `ai` and `li` under `dlig`. The long `Q` uses `swsh`, letter alternates use `salt`, and upright single-storey `a` uses `cv01`. A curved hook beneath the `i` and a separating band of whitespace connect the forms optically. The `ai` keeps ordinary spacing; `li` uses a matching stem gap.
- Shared diamond details and the Transit arrow family.

[Upright glyph proof](releases/1.5.0/specimens/Sans-Upright-Glyph-Proof.pdf) · [Italic glyph proof](releases/1.5.0/specimens/Sans-Italic-Glyph-Proof.pdf)

The samples below use the actual Book font, with the listed feature enabled or disabled.

<!-- sans-features -->
| Feature / input | On | Off |
| --- | --- | --- |
| Standard ligatures<br><code>fi fl</code> | <img src="specimens/features/sans-standard-on.svg" width="460" alt="Standard ligatures on: fi fl"> | <img src="specimens/features/sans-standard-off.svg" width="460" alt="Standard ligatures off: fi fl"> |
| Hooked combinations / dlig<br><code>ai li</code> | <img src="specimens/features/sans-hooks-on.svg" width="460" alt="Hooked combinations / dlig on: ai li"> | <img src="specimens/features/sans-hooks-off.svg" width="460" alt="Hooked combinations / dlig off: ai li"> |
<!-- /sans-features -->

## Daikonic Transit System

An interface font for application navigation, controls, dashboards and short passages of screen text. Developed from Daikonic Transit Sans, System combines a taller lowercase relative to its capitals, adjusted spacing and an optical-size range for smaller interface text.

- Five named weights: **Light, Book, Regular, Medium and SemiBold**, with a variable weight range of 250–600.
- An independent **optical-size axis** with Caption, Text and Display presets for small labels, running text and larger interface type.
- A **width axis from 94% to 108%** with Narrow, standard and Wide presets. Width compensation keeps stroke weights close as the letters change width.
- Proportional figures for running text and optional **tabular figures** for aligned values, tables and clocks (`pnum` / `tnum`). Tabular digits share a tighter grid, with narrower separators for clocks. The tabular `1` uses Sans’s original drawing, centered in its cell.
- `fi` and `fl` ligatures. `ai` and `li` remain separate letters for interface text.
- The shared diamond details and arrow family, with lowercase proportions and spacing tailored to the System design.

[Upright glyph proof](releases/1.5.0/specimens/System-Upright-Glyph-Proof.pdf) · [Italic glyph proof](releases/1.5.0/specimens/System-Italic-Glyph-Proof.pdf)

<!-- system-features -->
| Feature / input | On | Off |
| --- | --- | --- |
| Standard ligatures<br><code>fi fl</code> | <img src="specimens/features/system-standard-on.svg" width="460" alt="Standard ligatures on: fi fl"> | <img src="specimens/features/system-standard-off.svg" width="460" alt="Standard ligatures off: fi fl"> |
| Tabular figures<br><code>11:11  08:48  248</code> | <img src="specimens/features/system-tabular-on.svg" width="460" alt="Tabular figures on: 11:11  08:48  248"> | <img src="specimens/features/system-tabular-off.svg" width="460" alt="Tabular figures off: 11:11  08:48  248"> |
<!-- /system-features -->

## Daikonic Transit Code

A monospace font with coding-friendly glyphs, ligatures and optically adjusted proportions and spacing for source editors, terminals and code examples. Derived from Daikonic Transit Sans, Code carries its Johnston-inspired character into a fixed-width design with reworked letters, numerals, punctuation and operators for programming and aligned text.

- Three named weights: **Book, Regular and Medium**, with a variable weight range of 250–500. **Regular** is the default. The variable width range is 94–108%. The independent x-height axis (`XHGT`) runs from 480 to 570 and defaults to 506. **Regular Tall** presets weight 400, normal width and x-height 540, in upright and italic.
- Fixed-width characters with [self-aligning ligatures](#self-aligning-ligatures) in upright and italic Code.
- Distinct `I`, `l` and `1` forms, a diamond-dotted zero, enlarged lowercase and diamond punctuation.
- Heavier, inward-set parentheses, brackets and braces for legibility, using one weight step above the surrounding text. Contextual pipe delimiters receive the same treatment. Extended brace pinches help distinguish `{}` from `()`.
- Class-based optical spacing within identifiers. At the first and last pair, the width pass draws exposed narrow or stem pairs inward, followed by a smaller adjustment for matching convex and concave contours. Try `string`, `const`, or `exit` in the interactive proof. Ordinary characters stay on the same grid, with 600 units per cell at standard width.
- Variable accent attachment and stacking (`mark` / `mkmk`), zero-width combining marks, and consistent precomposed and decomposed accented forms.
- A raised, full-width inline `_` aligned with the lowercase baseline for clearer `snake_case`, with a heavier stroke and gapless repeated underscores.
- A wider hyphen and contextual vertical alignment for operators and delimiters. Text punctuation and delimiters center on the x-height midpoint by default. Operators between full-size digits or capitals and simple enclosures around them rise to the cap midpoint. In mixed-case expressions, math operators sit slightly above the x-height midpoint. Enable `case` to use cap alignment across a run.
- Rounder parentheses and more prominent `+`, `×`, and `÷` for arithmetic.
- A distinct two-storey `@` with an open, rounded wrap and contextual fitting for repeated `@` symbols.
- Code ligatures (`liga`) include arrows, comparisons, access operators, interpolation, ranges, assignments, hash groups and binary operators such as `??=`, `&&` and shifts. Optical spacing uses `kern`. Contextual features (`calt`) include matched generic delimiters and Rust lifetimes.
- Haskell operators such as `<$>`, `<*>` and `>=>`, and F# pipelines such as `|>`, `||>` and `|||>`, have dedicated ligatures. Code also includes directly encoded `↞ ↠ ≡ ≢ ≔ ∷ ⊢ ⊨ ◇ □`.
- Optional fractions (`frac`) use miniature numerals. A typed fraction such as `123/345` uses one fewer cell. Precomposed fractions such as `⅜` and the permille sign `‰` each occupy one cell.
- A left-hook bar for Rust lifetimes and labels (`&'a`, `<'a>`, `'static`). It extends over the next character and rises for taller letters and accents. The `&` moves slightly toward the marker. Contextual matching preserves character literals such as `'a'` and `'_'`.
- **Paired stems** (`liga`) for `ff`, `tt` and `ll` in upright and italic. The stems stay on the grid, with longer crossbars or hooks to balance the gaps. The foot of `i` aligns with the lowercase baseline.
- Optional **Logic (`cv02`)** enclosure ligatures for `<>` and `[]`. Matched mixed enclosures such as `<[T]>` and `[<T>]` use separate, tightly fitted glyphs with tall angles. Empty nested `[<>]` renders as box then diamond (`[]<>`). The reverse order applies to `<[]>`. Logic renders prefix `!` as `¬`, with the usual forms for inequality, optional access, postfix operators, macros and quoted bangs. Unicode `∀`, `∃` and `¬` are available directly. Off by default.
- Rust inference forms `<'_>`, `<_>` and `<[_]>` use matched generic delimiters. Turbofish `::<...>` also establishes generic context; its colon pair is optically fitted and centered beside the tall opening angle. Incomplete `::<` keeps a short angle. The scope pair and the generic delimiters keep their ordinary advances.
- Glyphs drawn as ligatures provide caret positions where supported. Spacing-only sequences keep their separate characters, so editors can use the original text positions.

Matched angle delimiters are tall, including empty and nested pairs such as `Vec<>T` and `Vec<Vec<>>`. An empty pair with a space on both sides, as in `a <> b`, uses short angles. Unmatched angles also stay short. Contextual matching supports up to 16 nesting levels and 60 non-mark glyphs per pair.

Adjacent opening or closing delimiters fit closer together in nested expressions such as `(({x}))` and `([{x}])`. Each delimiter keeps its cell advance.

The three dots in rest and spread expressions advance two cells. After a comma or opening delimiter, their spacing balances the gaps from the punctuation to the operand. A leading space lets the dots use a wider rhythm while keeping the space's advance.

[Upright glyph proof](releases/1.5.0/specimens/Code-Upright-Glyph-Proof.pdf) · [Italic glyph proof](releases/1.5.0/specimens/Code-Italic-Glyph-Proof.pdf)

Earlier Code studies include [identifier spacing](releases/1.1.5/specimens/Code-Identifier-Spacing.pdf) · [Capital spacing proof](releases/1.1.5/specimens/Code-Capital-Spacing.pdf) · [Delimiter, arrow and lifetime proof](releases/1.1.5/specimens/Code-Delimiters.pdf) · [Rest and spread proof](releases/1.1.5/specimens/Code-Spread.pdf) · [Code width proof](releases/1.1.5/specimens/Code-Width.pdf)

### Symbol shortcuts

Complete backslash commands use `calt` independently of Logic. They retain their input cell widths and internal caret positions, with the symbol at the right edge. Direct Unicode glyphs occupy one cell; longer identifiers and doubled backslashes remain literal.

<!-- code-shortcuts -->
| Input | Rendered form |
| --- | --- |
| <code>\forall</code> | <img src="specimens/features/code-command-forall.svg" width="460" alt="\forall"> |
| <code>\exists</code> | <img src="specimens/features/code-command-exists.svg" width="460" alt="\exists"> |
| <code>\not</code> | <img src="specimens/features/code-command-not.svg" width="460" alt="\not"> |
| <code>\box</code> | <img src="specimens/features/code-command-box.svg" width="460" alt="\box"> |
| <code>\diamond</code> | <img src="specimens/features/code-command-diamond.svg" width="460" alt="\diamond"> |
<!-- /code-shortcuts -->

### Ligatures and contextual features

On and Off show the same text rendered in Code Book, with contextual/ligature features enabled or disabled. Generic-angle fitting uses capitalized or mixed-case type names and type arguments, with up to 32 adjacent identifier glyphs for the type-name decision. Individual angles remain ordinary operators; tall forms require matched pairs. Lifetime matching uses nearby characters and protects quoted identifiers up to 32 characters; it does not parse Rust strings or comments.

<!-- code-features -->
| Feature / input | On | Off |
| --- | --- | --- |
| Cap-height alignment / case<br><code>a + b  A + B  (a)  (A)</code> | <img src="specimens/features/code-case-on.svg" width="460" alt="Cap-height alignment / case on: a + b  A + B  (a)  (A)"> | <img src="specimens/features/code-case-off.svg" width="460" alt="Cap-height alignment / case off: a + b  A + B  (a)  (A)"> |
| Paired stems / liga<br><code>coffee letter bell</code> | <img src="specimens/features/code-paired-stems-on.svg" width="460" alt="Paired stems / liga on: coffee letter bell"> | <img src="specimens/features/code-paired-stems-off.svg" width="460" alt="Paired stems / liga off: coffee letter bell"> |
| Rust inference placeholders<br><code>&lt;&#x27;_&gt; &lt;_&gt; &lt;[_]&gt;</code> | <img src="specimens/features/code-rust-inference-on.svg" width="460" alt="Rust inference placeholders on: &lt;&#x27;_&gt; &lt;_&gt; &lt;[_]&gt;"> | <img src="specimens/features/code-rust-inference-off.svg" width="460" alt="Rust inference placeholders off: &lt;&#x27;_&gt; &lt;_&gt; &lt;[_]&gt;"> |
| Rust turbofish<br><code>::&lt;T&gt; ::&lt;_&gt; ::&lt;[_]&gt;</code> | <img src="specimens/features/code-rust-turbofish-on.svg" width="460" alt="Rust turbofish on: ::&lt;T&gt; ::&lt;_&gt; ::&lt;[_]&gt;"> | <img src="specimens/features/code-rust-turbofish-off.svg" width="460" alt="Rust turbofish off: ::&lt;T&gt; ::&lt;_&gt; ::&lt;[_]&gt;"> |
| Logical negation / cv02<br><code>!p !!p != !== !.</code> | <img src="specimens/features/code-logic-not-on.svg" width="460" alt="Logical negation / cv02 on: !p !!p != !== !."> | <img src="specimens/features/code-logic-not-off.svg" width="460" alt="Logical negation / cv02 off: !p !!p != !== !."> |
| Arrows<br><code>-&gt; -&gt;&gt; =&gt; &lt;- &lt;&lt;- &lt;-&gt; &lt;=&gt;</code> | <img src="specimens/features/code-arrows-on.svg" width="460" alt="Arrows on: -&gt; -&gt;&gt; =&gt; &lt;- &lt;&lt;- &lt;-&gt; &lt;=&gt;"> | <img src="specimens/features/code-arrows-off.svg" width="460" alt="Arrows off: -&gt; -&gt;&gt; =&gt; &lt;- &lt;&lt;- &lt;-&gt; &lt;=&gt;"> |
| Comparisons<br><code>== === != !== &lt;= &gt;=</code> | <img src="specimens/features/code-comparisons-on.svg" width="460" alt="Comparisons on: == === != !== &lt;= &gt;="> | <img src="specimens/features/code-comparisons-off.svg" width="460" alt="Comparisons off: == === != !== &lt;= &gt;="> |
| Binary operators / liga<br><code>?? ??= ?= &amp;&amp;  x &#124;&#124; y</code> | <img src="specimens/features/code-binary-on.svg" width="460" alt="Binary operators / liga on: ?? ??= ?= &amp;&amp;  x &#124;&#124; y"> | <img src="specimens/features/code-binary-off.svg" width="460" alt="Binary operators / liga off: ?? ??= ?= &amp;&amp;  x &#124;&#124; y"> |
| Bit shifts / liga<br><code>n &lt;&lt; 2   n &gt;&gt; 2</code> | <img src="specimens/features/code-shifts-on.svg" width="460" alt="Bit shifts / liga on: n &lt;&lt; 2   n &gt;&gt; 2"> | <img src="specimens/features/code-shifts-off.svg" width="460" alt="Bit shifts / liga off: n &lt;&lt; 2   n &gt;&gt; 2"> |
| Compound assignments / ss09<br><code>x &amp;&amp;= y  n &lt;&lt;= 2  n &gt;&gt;= 2</code> | <img src="specimens/features/code-shift-assignment-on.svg" width="460" alt="Compound assignments / ss09 on: x &amp;&amp;= y  n &lt;&lt;= 2  n &gt;&gt;= 2"> | <img src="specimens/features/code-shift-assignment-off.svg" width="460" alt="Compound assignments / ss09 off: x &amp;&amp;= y  n &lt;&lt;= 2  n &gt;&gt;= 2"> |
| Haskell operators / liga<br><code>f &lt;$&gt; x   f &gt;=&gt; g   k =&lt;&lt; m</code> | <img src="specimens/features/code-haskell-on.svg" width="460" alt="Haskell operators / liga on: f &lt;$&gt; x   f &gt;=&gt; g   k =&lt;&lt; m"> | <img src="specimens/features/code-haskell-off.svg" width="460" alt="Haskell operators / liga off: f &lt;$&gt; x   f &gt;=&gt; g   k =&lt;&lt; m"> |
| F# pipelines / liga<br><code>x &#124;&gt; f   f &lt;&#124; x   (x,y) &#124;&#124;&gt; f</code> | <img src="specimens/features/code-fsharp-on.svg" width="460" alt="F# pipelines / liga on: x &#124;&gt; f   f &lt;&#124; x   (x,y) &#124;&#124;&gt; f"> | <img src="specimens/features/code-fsharp-off.svg" width="460" alt="F# pipelines / liga off: x &#124;&gt; f   f &lt;&#124; x   (x,y) &#124;&#124;&gt; f"> |
| Fractions / frac<br><code>1/2    123/345    14‰</code> | <img src="specimens/features/code-fractions-on.svg" width="460" alt="Fractions / frac on: 1/2    123/345    14‰"> | <img src="specimens/features/code-fractions-off.svg" width="460" alt="Fractions / frac off: 1/2    123/345    14‰"> |
| Mixed numbers / ss09<br><code>2 ⅜   12 ½</code> | <img src="specimens/features/code-mixed-fractions-on.svg" width="460" alt="Mixed numbers / ss09 on: 2 ⅜   12 ½"> | <img src="specimens/features/code-mixed-fractions-off.svg" width="460" alt="Mixed numbers / ss09 off: 2 ⅜   12 ½"> |
| Spaced cell reductions / ss09<br><code>x := y  x ??= y  1 ..= 5</code> | <img src="specimens/features/code-spaced-reductions-on.svg" width="460" alt="Spaced cell reductions / ss09 on: x := y  x ??= y  1 ..= 5"> | <img src="specimens/features/code-spaced-reductions-off.svg" width="460" alt="Spaced cell reductions / ss09 off: x := y  x ??= y  1 ..= 5"> |
| Scope separator<br><code>::</code> | <img src="specimens/features/code-scope-on.svg" width="460" alt="Scope separator on: ::"> | <img src="specimens/features/code-scope-off.svg" width="460" alt="Scope separator off: ::"> |
| Optional / non-null access<br><code>?. !.</code> | <img src="specimens/features/code-access-on.svg" width="460" alt="Optional / non-null access on: ?. !."> | <img src="specimens/features/code-access-off.svg" width="460" alt="Optional / non-null access off: ?. !."> |
| Interpolation / expansion<br><code>${ $[ $(</code> | <img src="specimens/features/code-interpolation-on.svg" width="460" alt="Interpolation / expansion on: ${ $[ $("> | <img src="specimens/features/code-interpolation-off.svg" width="460" alt="Interpolation / expansion off: ${ $[ $("> |
| Nested delimiters<br><code>((x)) [[x]] {{x}} ([{x}])</code> | <img src="specimens/features/code-nested-delimiters-on.svg" width="460" alt="Nested delimiters on: ((x)) [[x]] {{x}} ([{x}])"> | <img src="specimens/features/code-nested-delimiters-off.svg" width="460" alt="Nested delimiters off: ((x)) [[x]] {{x}} ([{x}])"> |
| Ranges and dot assignment<br><code>.. .= ..=</code> | <img src="specimens/features/code-ranges-on.svg" width="460" alt="Ranges and dot assignment on: .. .= ..="> | <img src="specimens/features/code-ranges-off.svg" width="460" alt="Ranges and dot assignment off: .. .= ..="> |
| Three-character ellipsis<br><code>...</code> | <img src="specimens/features/code-ellipsis-on.svg" width="460" alt="Three-character ellipsis on: ..."> | <img src="specimens/features/code-ellipsis-off.svg" width="460" alt="Three-character ellipsis off: ..."> |
| Rest and spread<br><code>[...items]  f(x,...rest)  f(x, ...rest)</code> | <img src="specimens/features/code-spread-on.svg" width="460" alt="Rest and spread on: [...items]  f(x,...rest)  f(x, ...rest)"> | <img src="specimens/features/code-spread-off.svg" width="460" alt="Rest and spread off: [...items]  f(x,...rest)  f(x, ...rest)"> |
| Assignment / turnstiles<br><code>:= &#124;= &#124;-</code> | <img src="specimens/features/code-assignment-on.svg" width="460" alt="Assignment / turnstiles on: := &#124;= &#124;-"> | <img src="specimens/features/code-assignment-off.svg" width="460" alt="Assignment / turnstiles off: := &#124;= &#124;-"> |
| Hash groups<br><code>## ### #### ##### ######</code> | <img src="specimens/features/code-hashes-on.svg" width="460" alt="Hash groups on: ## ### #### ##### ######"> | <img src="specimens/features/code-hashes-off.svg" width="460" alt="Hash groups off: ## ### #### ##### ######"> |
| Rust lifetime marker<br><code>&amp;&#x27;a &lt;&#x27;a&gt; &#x27;static</code> | <img src="specimens/features/code-lifetimes-on.svg" width="460" alt="Rust lifetime marker on: &amp;&#x27;a &lt;&#x27;a&gt; &#x27;static"> | <img src="specimens/features/code-lifetimes-off.svg" width="460" alt="Rust lifetime marker off: &amp;&#x27;a &lt;&#x27;a&gt; &#x27;static"> |
| Lifetimes / character literals<br><code>&amp;&#x27;a &#x27;a&#x27; &#x27;_&#x27;</code> | <img src="specimens/features/code-lifetime-literals-on.svg" width="460" alt="Lifetimes / character literals on: &amp;&#x27;a &#x27;a&#x27; &#x27;_&#x27;"> | <img src="specimens/features/code-lifetime-literals-off.svg" width="460" alt="Lifetimes / character literals off: &amp;&#x27;a &#x27;a&#x27; &#x27;_&#x27;"> |
| Logic / cv02<br><code>&lt;&gt; []</code> | <img src="specimens/features/code-logic-on.svg" width="460" alt="Logic / cv02 on: &lt;&gt; []"> | <img src="specimens/features/code-logic-off.svg" width="460" alt="Logic / cv02 off: &lt;&gt; []"> |
| Empty nested Logic order / cv02<br><code>[&lt;&gt;] &lt;[]&gt;</code> | <img src="specimens/features/code-logic-order-on.svg" width="460" alt="Empty nested Logic order / cv02 on: [&lt;&gt;] &lt;[]&gt;"> | <img src="specimens/features/code-logic-order-off.svg" width="460" alt="Empty nested Logic order / cv02 off: [&lt;&gt;] &lt;[]&gt;"> |
| Contextual pipe delimiters<br><code>&#124;x&#124; map(&#124;x&#124; x) a &#124; b</code> | <img src="specimens/features/code-pipe-delimiters-on.svg" width="460" alt="Contextual pipe delimiters on: &#124;x&#124; map(&#124;x&#124; x) a &#124; b"> | <img src="specimens/features/code-pipe-delimiters-off.svg" width="460" alt="Contextual pipe delimiters off: &#124;x&#124; map(&#124;x&#124; x) a &#124; b"> |
| Comparison / generic context<br><code>a &lt;&gt; b Vec&lt;&gt;T Vec&lt;Vec&lt;T&gt;&gt;</code> | <img src="specimens/features/code-generics-on.svg" width="460" alt="Comparison / generic context on: a &lt;&gt; b Vec&lt;&gt;T Vec&lt;Vec&lt;T&gt;&gt;"> | <img src="specimens/features/code-generics-off.svg" width="460" alt="Comparison / generic context off: a &lt;&gt; b Vec&lt;&gt;T Vec&lt;Vec&lt;T&gt;&gt;"> |
| Contextual optical placement<br><code>string extra text</code> | <img src="specimens/features/code-optical-on.svg" width="460" alt="Contextual optical placement on: string extra text"> | <img src="specimens/features/code-optical-off.svg" width="460" alt="Contextual optical placement off: string extra text"> |
| Repeated at-symbol fitting<br><code>@@ @@@</code> | <img src="specimens/features/code-at-repeat-on.svg" width="460" alt="Repeated at-symbol fitting on: @@ @@@"> | <img src="specimens/features/code-at-repeat-off.svg" width="460" alt="Repeated at-symbol fitting off: @@ @@@"> |
<!-- /code-features -->

### Capital spacing

Interior capitals anchor positioning in mixed-case identifiers like `HTTPServer` and `ParseResponse`. At identifier edges, `R` and `K` fit rounded lowercase, and `I` can tuck in where there is room. Code keeps a fixed cell advance across these adjustments.

Round capitals fit into open shapes, and eligible pairs at identifier edges can draw closer together. For example, `s` moves into `string`, and `h` moves toward `s` in `clash`. The wider bars on `I` make it easier to spot in `ItemID`.

### Texture healing

Code uses standard, intermediate and wide forms of `M`, `O`, and `W` in upright and italic. Upright also has texture alternates for lowercase `m` and `w`. A wide `O` uses the space on both sides in `IOI`. All forms preserve the cell advance. `ss04` flips texture healing relative to `calt`.

<!-- code-texture-healing -->
| Feature / input | On | Off |
| --- | --- | --- |
| Texture healing<br><code>imi imx xmi .w. FMF IOI JWF</code> | <img src="specimens/features/code-texture-healing-on.svg" width="460" alt="Texture healing on: imi imx xmi .w. FMF IOI JWF"> | <img src="specimens/features/code-texture-healing-off.svg" width="460" alt="Texture healing off: imi imx xmi .w. FMF IOI JWF"> |
<!-- /code-texture-healing -->

### Hairlining

Upright Code adds 22-unit outer echoes to parentheses, brackets, braces, paired pipes and tall generic angles at normal width. Enable `ss07` to turn on hairlining. Rust lifetime hooks are part of contextual alternates (`calt`).

<!-- code-hairlining -->
| Feature / input | On | Off |
| --- | --- | --- |
| Delimiters<br><code>&#124;w&#124; (x) [x] {x}  a &#124; b</code> | <img src="specimens/features/code-hairline-delimiters-on.svg" width="460" alt="Delimiters on: &#124;w&#124; (x) [x] {x}  a &#124; b"> | <img src="specimens/features/code-hairline-delimiters-off.svg" width="460" alt="Delimiters off: &#124;w&#124; (x) [x] {x}  a &#124; b"> |
| Scope and generics<br><code>path::item::&lt;T&gt;</code> | <img src="specimens/features/code-hairline-scope-on.svg" width="460" alt="Scope and generics on: path::item::&lt;T&gt;"> | <img src="specimens/features/code-hairline-scope-off.svg" width="460" alt="Scope and generics off: path::item::&lt;T&gt;"> |
<!-- /code-hairlining -->

### Self-aligning ligatures

Self-aligning ligatures move following text inward in the same shaped run. They follow `calt` by default, and `ss09` flips their state while `liga` controls the drawings. Fixed-grid editors and terminals can retain the original source columns.

| Context | Advance |
| --- | --- |
| `->>`, `<<-`, `<->`, `<=>`, `===` and `!==` | Two cells |
| `<=` and `>=` | One cell |
| Rest and spread dots in `[...items]` or `f(x, ...rest)` | Two cells for the three dots |
| `1 ..= 5` | Two cells for `..=` |
| `x := y`, `x ??= y`, `x && y`, <code>x &#124;&#124; y</code> and other eligible spaced operators | One cell saved across the operator and its flanking spaces |

Spaced reductions require exactly one ASCII space on either side. Padded forms and `1..=5` keep their full source advances. The `||` ligature itself requires a space on each side.

**Loose Equality** (`cv03`, off by default) selects alternate equality drawings. With Self-aligning ligatures active, `==`, `!=`, `===` and `!==` each use one cell. The first two draw with a tilde above the bars.

### Code example

Compare the same upright Code Book examples with features on and off. The on pane uses ligatures, contextual alternates, Texture healing, and Hairlining throughout. It enables Loose Equality only for TypeScript and Logic only for the logic example. The logic example shows how the angles and brackets in `<[p]>` and `[<q>]` sit closer together as separate glyphs. With Logic on, `[<>]` draws a box then a diamond (`[]<>`), and `<[]>` draws them in reverse order.

<!-- code-characters -->
[![Rust, TypeScript, and logic in Code Book with features on and off](specimens/features/Code-Characters.svg)](specimens/features/Code-Characters.svg)
<!-- /code-characters -->



Optical-size trials for Sans and Code add `opsz` 10–36 while preserving the existing drawings at 14. They remain separate review fonts; see [positioning, OTF and optical-size notes](docs/layout-optical.md). System retains its existing optical-size axis.

## Downloads and release packages

Release 1.5.0 includes Sans, System and Code. Choose your format from the [release page](https://github.com/daikonic-org/transit-typeface/releases/tag/Transit-1.5.0).

| Package | Contents | Use |
| --- | --- | --- |
| **VF** | Variable TrueType fonts | Adjustable weights in applications that support variable fonts. System and Code also include width. System adds optical size. |
| **TTC** | One TrueType collection per family, containing all named static styles | Install all weights together, including System and Code width presets and System optical-size presets. |
| **OTF** | Static CFF OpenType fonts with the same glyphs, spacing and layout features | Desktop applications and publishing workflows that prefer CFF outlines. |
| **TTF** | Individual static TrueType fonts | Applications that use separate font styles. |
| **WOFF2** | Variable webfont and a CSS example | Websites and web applications. |
| **SOURCE** | Complete editable TTX snapshots and portable rebuild scripts | Editing or building the typefaces. Historical native Glyphs/UFO/designspace sources remain in the repository at their documented versions; current TTX snapshots include every outline and layout feature. |
| **SPECIMEN** | Matching PNG, PDF and SVG specimens, with full glyph proof PDFs | Previewing and comparing the designs. |
| **PROOF** | Interactive proof for all three typefaces in upright and italic | Typing samples, inspecting glyphs and comparing axes in a browser. |
| **SHA256SUMS** | Download checksums | Checking that an archive downloaded intact. |

The collections contain 10 Sans, 90 System and 18 Code styles. All three include upright and italic. System covers five weights, three widths and three optical sizes. Code covers three weights and three widths. Archives that ship several typefaces use a separate folder for each family. The font-menu names are **Daikonic Transit Sans**, **Daikonic Transit System** and **Daikonic Transit Code**.

Choose the variable font, the TTC collection or the individual static styles when installing a family. [Editor setup](docs/editor-setup.md) · [Source and build instructions](docs/build.md)

## Credits and tools

Daikonic Transit is a Daikonic typeface project, based on the open-source work of the **Metropolitan Line authors**. Its lineage includes **Justin Howes, Greg Fleming, Alexei Vanyashin and Michael Voronin**, and ultimately Edward Johnston’s original lettering. Original author records are preserved in [AUTHORS.txt](upstream/AUTHORS.txt) and [NOTICE.txt](NOTICE.txt).

The project uses:

- [Glyphs Mini](https://glyphsapp.com/glyphs-mini) for font editing.
- [Python](https://www.python.org/), [FontTools](https://github.com/fonttools/fonttools), [fontmake](https://github.com/googlefonts/fontmake), [glyphsLib](https://github.com/googlefonts/glyphsLib) and [ufoLib2](https://github.com/fonttools/ufoLib2) for scripted transformations, editable-source conversion and font builds.
- [Skia PathOps](https://github.com/fonttools/skia-pathops) for outline geometry, [HarfBuzz](https://github.com/harfbuzz/harfbuzz) for text shaping, and [OpenType Sanitizer](https://github.com/khaledhosny/ots) for font-file validation.
- [FreeType](https://freetype.org/), [Pillow](https://python-pillow.org/), [ReportLab](https://www.reportlab.com/), [Chromium](https://www.chromium.org/) and [Playwright](https://playwright.dev/) for proofs, comparisons and specimen exports.

The format-based release layout follows [Adobe Source Sans](https://github.com/adobe-fonts/source-sans/releases).

## License

The fonts are distributed under the [SIL Open Font License 1.1](OFL.txt). The release archives and embedded font metadata include the OFL. See [NOTICE.txt](NOTICE.txt) and [source provenance](upstream/PROVENANCE.json) for the original copyright and reserved-name notices.

## Code editor setup

Install **Daikonic Transit Code** from the VF or TTC package. In VS Code, open **Preferences: Open User Settings (JSON)** from the Command Palette and merge these settings for Book with coding ligatures enabled.

```json
{
  "editor.fontFamily": "'Daikonic Transit Code', monospace",
  "editor.fontWeight": "350",
  "editor.fontVariations": true,
  "editor.fontLigatures": true
}
```

### Width on macOS

Install the Code variable TTFs in Font Book to choose any width from 94% to 108%. In VS Code, set `editor.fontVariations` to `"'wght' 350, 'wdth' 94"` for Narrow Book. Use `400` for Regular or `500` for Medium. [Font Book installation](https://support.apple.com/guide/font-book/welcome/mac) · [VS Code variation settings](https://code.visualstudio.com/updates/v1_74#_new-font-setting-for-opentype-fonts)

The Code TTC includes Book, Regular, and Medium in Narrow (94%), Normal (100%), and Wide (108%), with matching italics, plus **Regular Tall** at normal width. At Book 350 and heavier, widths from 94% through 100% share a 600-unit cell, growing to 648 at Wide. The variable font tapers the normal cell to 591 units at weight 300 and 582 at weight 250. Choose **Daikonic Transit Code** in a font picker and select a style such as **Book Narrow** or **Regular Wide**. [WezTerm and Zed setup](docs/editor-setup.md)

Choose the System variable TTFs to adjust width continuously, or use the TTC for named Narrow and Wide styles at each weight and optical size. [System width downloads](https://github.com/daikonic-org/transit-typeface/releases/tag/Transit-1.5.0)
