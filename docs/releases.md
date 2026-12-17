# Release layout

The 1.5.8 bundle includes Sans 1.3.6, System 1.4.6 and Code 1.5.7, all in upright and italic. All three families carry the approved native TrueType hinting in VF, TTF, TTC and WOFF2. Code Regular Tall includes the hints in both styles. The CFF OTF exports carry the same outlines and layout. [Release downloads](https://github.com/daikonic-org/transit-typeface/releases/tag/Transit-1.5.8)

Run `python tools/stage_typography.py` to rebuild and stamp the selected variable faces in `releases/1.5.8/`. To stage the outputs of an already verified source build, pass its output folder with `--source-build`. The release recipe records the expected checksums of all six source builds. Run `python tools/bundle_release.py build` to derive the distribution formats and `python tools/bundle_release.py package` to write the archives and checksums. The **Publish type proofs** workflow serves the interactive proof on GitHub Pages. [Interactive proof](https://daikonic-org.github.io/transit-typeface/)

## Package formats

| Package | Contents | Use |
| --- | --- | --- |
| **VF** | Variable TrueType fonts | Adjustable weights in applications that support variable fonts. System adds width and optical size. Code adds width and x-height. |
| **TTC** | One TrueType collection per family, containing all named static styles | Install all weights together, including System and Code width presets and System optical-size presets. |
| **OTF** | Static CFF OpenType fonts with the same glyphs, spacing and layout features | Desktop applications and publishing workflows that prefer CFF outlines. |
| **TTF** | Individual static TrueType fonts | Applications that use separate font styles. |
| **WOFF2** | Variable webfont and a CSS example | Websites and web applications. |
| **SOURCE** | Editable TTX snapshots, portable rebuild scripts and six Fontra projects | Rebuilding the released fonts from TTX or editing the variable outlines and components in Fontra Pak. |
| **SPECIMEN** | Matching PNG, PDF and SVG specimens, with full glyph proof PDFs | Previewing and comparing the designs. |
| **PROOF** | Interactive proof for all three typefaces in upright and italic | Typing samples, inspecting glyphs and comparing axes in a browser. |
| **SHA256SUMS** | Download checksums | Checking that an archive downloaded intact. |

The specimen package includes a four-font ligature atlas and a comparison of arrow advances with self-alignment on and off.

The release contains 10 Sans, 90 System and 20 Code static styles, including upright and italic. Code includes Regular Tall at normal width.

## Earlier release layout

Following [Adobe Source Sans releases](https://github.com/adobe-fonts/source-sans/releases), downloads are separated by format. We include formats actually built, rather than listing unsupported OTF or legacy WOFF files.

| Release | Tag |
| --- | --- |
| Fonts version 0.108 — Daikonic Transit Sans (TTF, VF, WOFF2) | `Sans-0.108R` |
| Fonts version 0.117 — Daikonic Transit System (TTF, VF, WOFF2) | `System-0.117R` |
| Fonts version 1.017 — Daikonic Transit Code (TTF, VF, WOFF2) | `Code-1.017R` |

Example assets for Code:

```text
TTF-daikonic-transit-code-1.017R.zip
VF-daikonic-transit-code-1.017R.zip
WOFF2-daikonic-transit-code-1.017R.zip
SOURCE-daikonic-transit-code-1.017R.zip
SPECIMEN-daikonic-transit-code-1.017R.zip
SHA256SUMS-daikonic-transit-code-1.017R.txt
```

Static TTFs are named-weight snapshots of the corresponding VF. System static files cover Caption10, Text14 and Display36 at five weights. Each archive includes license/notice records and a short description; WOFF2 includes an `@font-face` stylesheet. SOURCE includes compatible binary masters, metadata and editor sources. SPECIMEN includes PNG/PDF/outlined SVG.

`tools/release.py` writes these assets and ready-to-publish Markdown notes to `.dist/<family>/<version>/`. Tags for the first three family releases point to the same reviewed initial repository snapshot. This repository's first commit packages the current accepted fonts; it does not pretend the older local studies were public releases.
