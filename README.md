# Daikonic Transit

Three typefaces adapted from [Metropolitan Line](https://github.com/cyrealtype/metropolitan-line) - an open-source implementation of Johnston (the original London Underground font); for text, interfaces, and code.

[**Download 1.6.1**](https://github.com/daikonic-org/transit-typeface/releases/tag/Transit-1.6.1) · [Interactive proof](https://daikonic-org.github.io/transit-typeface/) · [Editor setup](docs/editor-setup.md)

![Daikonic Transit Sans, System, and Code](specimens/Transit-Family.png)

| Typeface | Designed for | 
| --- | --- |
| **Sans** | A proportional face for headings, signage, and text, with optional hooked `ai` and `li` ligatures. _Original adaptation of Metropolitan Line with multiple weights and an italic variant_.
| **System** | A UI face with taller lowercase, adjustable width and optical size, and optional tabular figures. | 
| **Code** | A monospaced face with coding ligatures, contextual spacing, and adjustable width and x-height. 'Regular Tall' uses weight 400 and x-height 540. |

All three families have upright and italic styles and variable weights starting at 250.

Use `cv01` for single-storey `a` and `g` in all three upright faces. Italics use them by default. Sans and System offer the original Metropolitan Line arrows (`ss10`). In Code, `ss03` restores the high-center `W`.

## Variation axes

Each animation shows the upright families that support the axis at a fixed text size. [Interactive width review](https://daikonic-org.github.io/transit-typeface/width-review/)

<!-- axis-animations -->
<img src="specimens/features/motion-axis-wght.gif" width="720" alt="Weight sweeps through these ranges at a fixed text size: Sans 250–600, System 250–600, Code 250–500. Sample: Notify, file, and sign">

All three families share a weight scale. Presets are provided for Extra Light (250), Light (300), Book (350), Regular (400), Medium (500) and Semibold (600); Code stops at 500 (Medium). 

<img src="specimens/features/motion-axis-wdth.gif" width="720" alt="Width sweeps through these ranges at a fixed text size: Sans 94–108, System 94–108, Code 94–108. Sample: finish  shift  signal">

The width axis changes the horizontal fit of all three families, _without changing the weight_. Narrow and Wide presets are set at 94% and 108%, respectively.

<img src="specimens/features/motion-axis-opsz.gif" width="720" alt="Optical size sweeps through these ranges at a fixed text size: System 10.9–39.3. Sample: Open the settings menu.">

The System font includes an optical axis to maintain legibility across compact and magnified usages. System uses more open spacing at caption sizes.

<img src="specimens/features/motion-axis-xhgt.gif" width="720" alt="X-height sweeps through these ranges at a fixed text size: Code 480–570. Sample: fn ok&lt;T&gt;(x: T) -&gt; bool { ops::get::&lt;T&gt;(x) &lt;= 1 }">

The x-height axis increases/decreases height of lowercase letters while adjusting for vertical weight distortion. Punctuation and delimiters colons, the return arrow, and the comparison rise with x-height. The two generic pairs show how angle placement depends on context. A preset, Tall, is shipped with height increased to 540 units. 
<!-- /axis-animations -->

## Feature Toggles

<!-- feature-animations -->
<img src="specimens/features/motion-sans-hooks.gif" width="720" alt="Sans · Hooked ligatures, alternating between off and on. Samples: ai li">

The hook in `a` or `l` tucks under the `i`.

<img src="specimens/features/motion-system-tabular.gif" width="720" alt="System · Tabular figures, alternating between off and on. Samples: 11:11  08:48  248">

Equal-width digits keep clocks and numeric columns aligned.

<img src="specimens/features/motion-system-fractions.gif" width="720" alt="System · Fractions, alternating between off and on. Samples: 3/8   1/10   0/3   123/345">

With `frac` on, all three families set typed fractions like `3/8` and `0/3` to match ⅜ and ↉.

<img src="specimens/features/motion-code-coding-ligatures.gif" width="720" alt="Code · Coding ligatures, alternating between off and on. Samples: -&gt;  -&gt;&gt;  =&gt;  &lt;-  &lt;&lt;-  &lt;-&gt;  &lt;=&gt;, ==  !=  ===  !==  &lt;=  &gt;=">

Arrows and comparisons use dedicated drawings for familiar operator sequences.

<img src="specimens/features/motion-code-optical.gif" width="720" alt="Code · Contextual spacing, alternating between off and on. Samples: string  const  text  snake_case">

Small shifts balance the gaps between letters in identifiers while keeping each advance on the grid.

<img src="specimens/features/motion-code-texture-healing.gif" width="720" alt="Code · Texture healing, alternating between off and on. Samples: emit   window   VOID, maximum;   maximum,  window.">

Wide letters can borrow space from narrow neighbors. The letters `m` and `w` can expand to an intermediate width next to punctuation and to their full width next to a space.

<img src="specimens/features/motion-code-spaced-reductions.gif" width="720" alt="Code · Self-aligning ligatures, alternating between off and on. Samples: x == y, x === y / x != y, x !== y / x = y, x := y, x &lt;= y / x ??= y, n &gt;&gt;&gt; 2. Arrow samples are -&gt;, -&gt;&gt;, =&gt;, &lt;-, &lt;&lt;-, &lt;-&gt;, &lt;=&gt;. Off shows Equality at 2 or 3 cells, Inequality at 2 or 3 cells, Assignment / ≤ at 1 or 2 cells, Coalescing / shift at 3 cells each, Arrows at 2 or 3 cells. On shows Equality at 2 cells each, Inequality at 2 cells each, Assignment / ≤ at 1 cell each, Coalescing / shift at 2 cells each, Arrows at 2 cells each.">

Cell-advance of combinations (ligatures) of certain operators is reduced to permit consistent alignment of operands. 

With self-alignment on, arrows with one typed hyphen or equals sign advance two cells, including `=>>` and `<=>`. Arrows with two advance three cells, including `==>>` and `<==>`. With the toggle off, each typed character takes one cell.

<img src="specimens/features/motion-code-hairline-delimiters.gif" width="720" alt="Code · Hairlining, alternating between off and on. Samples: |w| (x) [x] {x}  a | b">

A fine echo marks delimiters. The pipe in `a | b` shows the ordinary operator. (Off by default)
<!-- /feature-animations -->

[Static comparisons and OpenType features](docs/features.md) · [More specimens](specimens/)

## Install

Use **VF** for adjustable axes or **TTC** for the named desktop styles in one file per family. The release also includes individual **TTF** and **OTF** styles, **WOFF2** webfonts, editable sources, and proofs. [Release formats](docs/releases.md)

## License and credits

Released under the [SIL Open Font License 1.1](OFL.txt). Daikonic Transit is based on Metropolitan Line and traces its design to Edward Johnston’s lettering. [Attribution and notices](NOTICE.txt) · [Source, tools, and build instructions](docs/build.md)

### Metropolitan Line copyright

- Copyright 1994 Justin Howes. An Unpublished work from Justin Howes.
- Copyright 2012 Greg Fleming, with Reserved Font Name "Railway".
- Copyright 2026 The Metropolitan Line Authors (<https://github.com/cyrealtype/metropolitan-line>).
