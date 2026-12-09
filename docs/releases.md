# Release layout

The 1.5.4 bundle includes Sans 1.3.4, System 1.4.4 and Code 1.5.3, all in upright and italic. The three faces use rebuilt Metropolitan Line outlines and shared Transit components. Sans and System offer the original Metropolitan Line horizontal arrows and a single-storey upright `g` as stylistic sets. The release includes variable TTF and WOFF2, named TTF and CFF OTF styles, a TTC for each family and complete editable TTX. The specimen archive includes PNG, PDF and SVG along with full glyph proof PDFs. The separate proof archive contains the interactive site and instructions for serving it locally. [Release downloads](https://github.com/daikonic-org/transit-typeface/releases/tag/Transit-1.5.4) · [Metropolitan Line source notes](metropolitan-line-update.md)

The release recipe selects the fonts in `releases/1.5.4/`. Run `python tools/stage_typography.py` to build and stamp the selected variable faces. Run `python tools/bundle_release.py build` to derive the distribution formats and `python tools/bundle_release.py package` to write the archives and checksums. The **Publish type proofs** workflow builds the same interactive proof for GitHub Pages. Select a family and style, type a sample at different axis settings, or filter the inline glyph rows. [Interactive proof](https://daikonic-org.github.io/transit-typeface/)

## Package formats

| Package | Contents | Use |
| --- | --- | --- |
| **VF** | Variable TrueType fonts | Adjustable weights in applications that support variable fonts. System adds width and optical size. Code adds width and x-height. |
| **TTC** | One TrueType collection per family, containing all named static styles | Install all weights together, including System and Code width presets and System optical-size presets. |
| **OTF** | Static CFF OpenType fonts with the same glyphs, spacing and layout features | Desktop applications and publishing workflows that prefer CFF outlines. |
| **TTF** | Individual static TrueType fonts | Applications that use separate font styles. |
| **WOFF2** | Variable webfont and a CSS example | Websites and web applications. |
| **SOURCE** | Complete editable TTX snapshots and portable rebuild scripts | Editing or building the typefaces. Historical native Glyphs/UFO/designspace sources remain in the repository at their documented versions; current TTX snapshots include every outline and layout feature. |
| **SPECIMEN** | Matching PNG, PDF and SVG specimens, with full glyph proof PDFs | Previewing and comparing the designs. |
| **PROOF** | Interactive proof for all three typefaces in upright and italic | Typing samples, inspecting glyphs and comparing axes in a browser. |
| **SHA256SUMS** | Download checksums | Checking that an archive downloaded intact. |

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
