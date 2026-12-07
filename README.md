# Daikonic Transit

Three Johnston-inspired typefaces for text, interfaces, and code.

[**Download 1.5.0**](https://github.com/daikonic-org/transit-typeface/releases/tag/Transit-1.5.0) · [Interactive proof](https://daikonic-org.github.io/transit-typeface/) · [Editor setup](docs/editor-setup.md)

![Daikonic Transit Sans, System, and Code](specimens/Transit-Family.png)

| Typeface | Designed for |
| --- | --- |
| **Sans** | A proportional face for headings, signage, and text, with optional hooked `ai` and `li` ligatures. |
| **System** | A UI face with taller lowercase, adjustable width and optical size, and optional tabular figures. |
| **Code** | A monospaced face with coding ligatures, contextual spacing, and adjustable width and x-height. Regular Tall uses weight 400 and x-height 540. |

All three families have upright and italic styles and variable weights starting at 250.

## Features in motion

<!-- feature-animations -->
<img src="specimens/features/motion-sans-hooks.gif" width="720" alt="Sans · Hooked ligatures, alternating between off and on. Samples: ai li">

<img src="specimens/features/motion-system-tabular.gif" width="720" alt="System · Tabular figures, alternating between off and on. Samples: 11:11  08:48  248">

<img src="specimens/features/motion-code-coding-ligatures.gif" width="720" alt="Code · Coding ligatures, alternating between off and on. Samples: -&gt;  -&gt;&gt;  =&gt;  &lt;-  &lt;&lt;-  &lt;-&gt;  &lt;=&gt; / ==  !=  ===  !==  !===  &lt;=  &gt;=">

<img src="specimens/features/motion-code-optical.gif" width="720" alt="Code · Contextual spacing, alternating between off and on. Samples: string extra text">

<img src="specimens/features/motion-code-texture-healing.gif" width="720" alt="Code · Texture healing, alternating between off and on. Samples: imi imx xmi .w. FMF IOI JWF">

<img src="specimens/features/motion-code-hairline-delimiters.gif" width="720" alt="Code · Hairlining, alternating between off and on. Samples: |w| (x) [x] {x}  a | b">

<img src="specimens/features/motion-code-spaced-reductions.gif" width="720" alt="Code · Self-aligning ligatures, alternating between off and on. Samples: x == y   x === y   x !== y / x != y   x !=== y   x &lt;= y / x := y   x ??= y   1 ..= 5">
<!-- /feature-animations -->

With default equality drawings, `==` and `!=` keep two cells. In `!===`, the released Code font shapes `!==` followed by `=`.

[Static comparisons and OpenType features](docs/features.md) · [More specimens](specimens/)

## Variation axes

Each animation shows every face that supports the axis at a fixed text size. Code reaches the end of its weight range at 500, while Sans and System continue to 600.

<!-- axis-animations -->
<img src="specimens/features/motion-axis-wght.gif" width="720" alt="Weight sweeps through these ranges at a fixed text size: Sans 250–600, System 250–600, Code 250–500. Sample: Wayfinding and signs">

<img src="specimens/features/motion-axis-wdth.gif" width="720" alt="Width sweeps through these ranges at a fixed text size: System 94–108, Code 94–108. Sample: i   fi   finish   Signal">

<img src="specimens/features/motion-axis-opsz.gif" width="720" alt="Optical size sweeps through these ranges at a fixed text size: System 10.9–39.3. Sample: Open the settings menu.">

<img src="specimens/features/motion-axis-xhgt.gif" width="720" alt="X-height sweeps through these ranges at a fixed text size: Code 480–570. Sample: H   n o p   f l   type">
<!-- /axis-animations -->

## Install

Use **VF** for adjustable axes or **TTC** for the named desktop styles in one file per family. The release also includes individual **TTF** and **OTF** styles, **WOFF2** webfonts, editable sources, and proofs. [Release formats](docs/releases.md)

## License and credits

Released under the [SIL Open Font License 1.1](OFL.txt). Daikonic Transit is based on Metropolitan Line and traces its design to Edward Johnston’s lettering. [Attribution and notices](NOTICE.txt) · [Source, tools, and build instructions](docs/build.md)
