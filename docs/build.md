# Build and validation

Use Python 3.12 or newer. The checked production environment used Python 3.14, fontTools 4.68.0, skia-pathops 0.9.2, glyphsLib 6.17.2 and fontmake 3.12.2. Exact dependencies are in `requirements.lock`. Installing the pinned Fontra release requires Node.js 24 or later.

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.lock
python -m pip install 'fontra @ git+https://github.com/fontra/fontra.git@2026.10.2'
python tools/build.py
python tools/validate.py --rebuilt
python tools/audit.py
python tools/specimens.py
python tools/release.py
```

`build.py` rebuilds each VF from the compatible TTF masters/designspace and `VariableMetadata.ttx` into `.build/` and exports its editable [Fontra project](#editing-in-fontra). Validation compares its outline, variation, metric, cmap and layout tables to the checked exports; sanitizes distributed TTF/WOFF2 files; verifies named static snapshots; and tests Code ligature widths, carets and System tabular figures. It does not overwrite released fonts.

The binary masters are the direct reproducible inputs for the current approved drawings. The preserved upstream Regular alone does not reproduce all subsequent manual letter, spacing, numeral, punctuation and arrow decisions.

Sans 0.109 adopts the selected hook ligatures with two explicit metric exceptions;
see [Sans hook sources and validation](sans-hooks.md). Its SOURCE archive includes
the same exceptions in the portable rebuild script.

## Transit Sans component baseline trial

Run from the repository root with the locked dependencies installed.

```sh
python tools/sans_baseline_trial.py .build/sans-component-baseline
```

The command rebuilds the reviewed upright variable font from the pinned Metropolitan Line Regular and [the Transit drawing and variation recipe](../sources/sans-component-baseline/TransitSans.ttx.gz). It verifies the variable font against the reviewed checksum and emits a Regular snapshot, the upstream reference, a component report and an outlined SVG specimen.

The recipe references upstream outlines and composites directly where their construction matches. It stores Transit-specific outlines, component definitions, weight deltas, metrics and shaping tables. The shared four-point `diamond.dot` supplies the dots in punctuation and accents. The `ai` and `li` construction starts with the `a`, `l` and `i` primitives, including the lower `l` hook that shapes the clearance under the `i`. [The ligature drawing script](../tools/hook_ligature_study.py) shows the joins and cuts. The recipe preserves the final outlines of those ligatures.

To refresh the recipe after approving a new component baseline, run `python tools/sans_baseline_trial.py --capture path/to/reviewed-VF.ttf`.

## Building the upright Sans candidate

```sh
python tools/build_sans.py .build/sans-upright
```

The builder starts from the Regular component baseline and moves its existing control points to generate the weight axis. It preserves square proportions, shared junctions and clearance. Subscript, superscript and other miniature forms use the same weighting rule with the weight change scaled by their Regular height relative to the full-size form. Relationships come from Unicode and OpenType substitutions. Pointed terminals retain their clearance where weighting would close an existing opening. When thinning breaks a terminal away, the builder restores its local taper. Archival artwork uses the Regular outline throughout the weight axis and follows the existing advance widths. Sans geometry classes live in `recipes/weights.json`. A class can select encoded characters with `codepoints` or source glyphs with `glyphs`. Standalone drawings can exclude the `wght` axis with `exclude_axes`. Use `exclude_transforms` to skip a shared pass, such as `aperture_clearance`, `contour_clearance` or `component_placement`.

Composites follow the weighted shapes they assemble. Facing edges guide component placement. Repeated components keep even spacing and the assembly retains its intended alignment. The comma and semicolon share their punctuation construction, approved mirror pairs share outlines, and minus, equals and division share a bar. The builder regenerates ligatures from current letters. Its outline audit compares structure across weights and reports changes for review.

The output includes the upright VF, static TTFs and OTFs, a TTC, WOFF2, rebuildable TTX source, a specimen and the glyph proof under `Proof/`. The italic and coordinated release have separate build steps.

## Glyph proofs

Sans, System, and Code use the same glyph-proof template. To generate a proof from any family’s TTF, run the shared proof builder.

```sh
python tools/glyph_proof.py path/to/Family-VF.ttf .build/glyph-proof
```

Pages compare the font’s named weights side by side, with guidelines for cap height, x-height, operator axis, baseline, descender, and advance or ink center. Categories cover uppercase, lowercase, numerals, applicable alternates, components, and composites of those components. Additional pages show ligatures and other punctuation, symbols, and numeral forms. The builder exports SVG and PNG pages and one vector PDF. Use `--review-glyph tcaron` to get a separate focused proof for a glyph under review.

Open `index.html` in the output folder to choose a page and zoom in the browser. Double-click a glyph row or choose a glyph from the **Glyph** menu to inspect it on its own. For the browser version and its SVG pages alone, use `--svg-only`. PNG and PDF exports use Chrome or the headless Chromium executable selected by `TRANSIT_CHROME`.

Add `--interactive-axes` to compare a variable font along any of its axes in the browser while choosing preset values or entering custom coordinates for the others. Choose **Type sample** to compare your own words with live OpenType shaping. **Show all presets** displays every combination of the proof’s axis stops. System builds enable this for both upright and italic. The PDF keeps its original coordinates.

The proof starts at the default optical size and width. Use `--axis opsz=12` for a different System optical size or `--axis wdth=94` for Code Narrow. Keep separate output folders for different styles or axis coordinates.

## Reviewing the upright Sans outlines

To review the complete outline pipeline without packaging a font, generate the proof and structural report:

```sh
python tools/build_sans.py .build/sans-direct-proof --direct-proof
```

## Building the upright-derived Sans Italic

```sh
python tools/build_sans_italic.py .build/sans-italic
```

The italic builder starts with the complete upright reconstruction, then applies the established 9° shear. Default and stylistic-set single-storey `a` share the same outline, with live accents. The cursive `g` joins the `q` bowl to a reflected `l` return whose tip continues along the curve approximately to the left edge of the slanted bowl. The descending `f` uses the reflected hook with its reach shortened by a fifth in `f`, `fi` and `fl`. The builder measures extra pair spacing around the longer return across the weight axis. The upright weight build pins authored x-height crossbar shoulders so the `fi` join stays level through interpolation. Live components retain their references through the shear. The output contains the variable TTF, a guided proof across the five weights, a text specimen and an audit of the components and advances.

## Checking pair clearance after outline construction

The local Sans builders run a shared kerning pass after the outlines, advances and existing positioning are ready. The same pass can run on the rebuilt System font.

```sh
python tools/kern_clearance.py input-vf.ttf review-vf.ttf
```

The pass checks all ordered pairs of spacing glyphs with ink, including alternates and ligatures. It honors each existing kerning route. It checks named instances and intervening weight and optical-size locations, adds positive clearance where outlines collide, and writes a JSON report beside the font. The changes use variable OpenType pair positioning. Outlines, advances, substitutions and mark positioning stay intact. The scan samples the continuous axes at the locations reported in JSON.

## Editing in Glyphs or UFO tools

Each `sources/<family>/` includes a `.glyphs` file, UFO masters and a native designspace. Open the Glyphs file directly, or independently compile it:

For the accepted weighting update, System's full Glyphs file is compressed as
`DaikonicTransitSystem.glyphs.zip`; extract it before opening. Its UFO/designspace
files are uncompressed. See [weighting-adoption.md](weighting-adoption.md) for
the frozen baseline and layout/metric preservation used by production rebuilds.

```sh
fontmake -g sources/sans/DaikonicTransitSans.glyphs -o variable \
  --production-names --overlaps-backend pathops \
  --master-dir .build/sans/native-masters \
  --instance-dir .build/sans/native-instances \
  --output-path .build/sans/Native-VF.ttf
```

Equivalent inputs exist for System and Code. System’s source is large because it preserves compatible outlines across twelve weight/optical-size masters. Code's font-file stem is `DaikonicTransitCode`; its editable Glyphs file is `DaikonicTransitCode.glyphs`.

The existing `qa/<family>/native-source-rebuild.json` records the prior independent Glyphs/fontmake comparisons. `qa/repository-validation.json` records the portable master rebuild check in this repository. Native rebuilds can change point ordering or curve approximations slightly; do not require binary identity with an editor/compiler that uses a different conversion path.

## Editing in Fontra

The full local build compiles Metropolitan Line, rebuilds each Transit family, applies the current drawing and feature edits, and exports upright and italic Fontra projects.

```sh
python tools/stage_typography.py --review-output .build/current
python tools/check_unicode_aliases.py .build/current
python tools/check_fraction_balance.py .build/current
```

Review builds share Unicode mappings across all three families. The coordinated release includes the same Unicode aliases and fraction adjustments.

The release recipe sets the Code maximum to SemiBold (600). Use `--code-maximum 700` in a separate review directory for an experimental Bold proof. The upper weights continue the Regular-to-Medium outline deltas. Layout adjustments plateau at Medium, and the wide texture forms give up some expansion to preserve clearance.

```sh
python tools/stage_typography.py --review-output .build/heavy --code-maximum 700 --no-fontra
python tools/check_code_texture.py .build/heavy/code/*.ttf
python tools/code_heavy_proof.py .build/heavy/code .build/weight-review
```

The operator study on pages 3 and 4 holds the right-hand operators at Medium for comparison. The trial fonts use the left-hand treatment. To compare with a matching optical trial built through 500, run `python tools/check_code_heavy.py PATH_TO_OPTICAL_VFS .build/heavy/code`.

The `width_review` release step adds the Sans width axis, adjusts the alphabet across all three families and assembles the shared strokes before hinting. It preserves terminal cuts and the advance of paired stems, then applies the proportional spacing corrections and italic diamond lean. The width review on the proof site uses these same release fonts.

Code builds its `XHGT` masters after width fitting. The hybrid scaler preserves the strokes around the baseline and x-height, interpolates interior curves between compatible weight masters, and moves slanted outlines along their original lean. A final terminal check protects the handles at cut edges from rounding. The crossbar of `f` travels independently of its hook. The separate `ff` and `tt` pairs reuse the base glyph twice, with the second component placed at the current cell advance.

Sans and System fit the `fi` and `fl` joins at each master. The stem of `fi` ends at the bar, and the `l` in `fl` meets both the bar and the hook. Code always uses separate letters for `fi` and `fl`. The Unicode compatibility characters `ﬁ` and `ﬂ` decompose into the same letters through `ccmp`. With composition disabled, each uses two ordinary letter components at the current cell width.

Run `python tools/check_family_height.py .build/current .build/height-proof` on the finished variable fonts to verify these joins, pair advances and terminal contours at the masters and intermediate settings. The command also generates a short comparison and a proof of every master against 1.6.0.

System and Code derive letter and numeral weights from their own Regular outlines before width and x-height adjustments. System starts at Sans 400 and Code at Sans 343. Both use the stem increments in `recipes/weights.json`. System adjusts proportional advances by the change in ink width to retain Regular’s sidebearings. Code keeps the grid and measures contextual spacing after aligning the hooks on trimmed stems.

Code measures the full lowercase cohort, then applies the width adjustments to the roots in `recipes/code-rebuild.json`. The `a` follows `s`, and the builder cuts the `r` shoulder from the fitted `n`. Both styles share the upright capital adjustments. The review build keeps the low-center W as default and selects the high-center W with `ss03`. Both forms share the texture rules. The upper hooks on i and j align with the lower terminals before slanting. Italic i uses the reflected reach of the right foot. The italic g maps the Sans return to the bowl width and keeps the stem edges fixed.

Texture healing selects from three widths of M, W, m and w and two widths of I, i, j and l. At the start or end of a shaping run, or beside a space or period, a wide letter next to a stem can expand into the opening. The build measures clearance at every master, including shared stems in words like `mim`. It writes any required movement into the texture positioning rules. Optical spacing (`kern`) independently balances the trimmed stems. A shaping run can also end at a change of style or syntax highlighting.

The single-storey `g` uses a vertical cut in the upright Sans donor. The outside of its hook repeats the inside curve from the cut to the lowest point. Implied quadratic joins keep the return smooth as it rises into the stem. System and Code scale the return to the bowl span. The italic cut follows the normal shear. All three families expose single-storey `a` and `g` together with their accented forms through `cv01` in upright styles. Set `aligned_g` in the release recipe for this construction. Check the finished fonts with `python tools/check_single_storey_g.py .build/current/{sans,system,code}/*.ttf`.

After width scaling, Sans and System assemble the Unicode operators from their own letters, bars, dots and arrowheads. All three families use the full-size zero as the stroke reference for fractions. At each master, the miniature zero and the centered slash target 75% of its stem thickness. The same stroke adjustment carries through the remaining fraction digits. Sans and System substitute the Unicode fractions directly for matching typed fractions. Code keeps compact components for one-cell fractions. Its typed fractions enlarge the numerals by 10% with stroke compensation. For rows of up to ten digits, the build measures the horizontal clearance between digits and the perpendicular clearance beside the slash. GPOS equalizes those gaps while preserving the cell count. Run `python tools/check_proportional_unicode.py .build/current` to check Code coverage, separation of the three bars in ≡ and shaped fraction parity at every proportional master.

Run `python tools/check_code_texture.py .build/current/code/*.ttf` to verify the feature switches, cell advances and edge clearances.

The Code review build recalculates the six lowercase spacing classes from the finished Regular outlines in each style, using the width bands from the alphabet recipe. A short foot is distinguished from a crossbar by measuring the upper three quarters of the lowercase body. Empty classes contribute no triplet or boundary rules.

Code measures the space between lowercase outlines in three horizontal bands. Interior triplets use the width classes. At a word boundary, including an underscore, a single measured adjustment accounts for stems, recessed sides and facing curves. Only the exposed letter moves, except in two-letter words where both letters share the adjustment. Texture healing can expand m and w into whitespace or an open run end. Beside punctuation it uses the intermediate form where clearance permits.

Before hinting, Sans, System and Code use the Regular drawing at each combination of width, optical size and x-height to identify interrupted strokes and smooth quadratic joins. The build corrects the other weights at those same settings, including the final custom drawings. It leaves the Regular reference and the advance widths in place. A change that splits a contour or closes a counter is skipped for that glyph across the family member's weight range.

To compare two full builds with the same layout settings, keep the earlier output under `.build/before` and run

```sh
python tools/check_weight_junctions.py .build/before .build/current
python tools/weight_junction_proof.py .build/before .build/current .build/weight-proof
```

The PDF starts with four enlarged details and the original scaling review cases. The remaining pages compare the same glyphs across weights and widths in both styles.

The final TrueType build generates hinting from the finished outlines and variation deltas. Vertical hints apply from 8 through 28 pixels per em in both styles. Centered horizontal stem hints apply through 16 pixels per em on upright faces. Variable TrueType and WOFF2 retain the control-value variations. Static TrueType files and collections carry the resolved values for each preset.

Use `--donor-reviews PATH` with the six donor review fonts from a checked rebuild to rerun the final edits. To apply the same edits directly to the fonts selected for published specimens, use the family review builds.

```sh
python tools/proportional_symbol_review.py .build/proportional-symbols
python tools/code_glyph_review.py .build/glyph-review
```

Open the printed `.fontra` paths in Fontra Pak. Projects live in `.build/fontra/` under a hash of the source font. A changed font gets a new project and existing editing copies remain available. Pass `--no-fontra` for a binary-only build.

To export a specific variable font, run `python tools/fontra_source.py --font path/to/Font-VF.ttf`. Add `--output path/to/fresh.fontra` to make a separate editing copy. The projects carry outlines, components and axes. Use the TTF to test compiled shaping and hinting.

Local Code exports include the corresponding published variable font. To compare contours in Fontra, run `python tools/fontra_reference_overlay.py` and add `http://127.0.0.1:5247` once in **Application Settings → Plugins**. Keep the helper running while you review. Double-click a glyph to see the published outline in orange at the current axis settings. New exports under `.build/fontra/` are picked up automatically. For a project exported elsewhere, pass `--project path/to/fresh.fontra` to the helper.

## Panel exports

`specimens.py` uses HarfBuzz shaping and paths extracted from the actual distributed variable TTFs; no fallback fonts or synthetic styles are used. It creates editable outlined SVGs and a family board. The PNG exports are1500×1860 per panel; the PDF exports preserve vector paths. The board is4500×1860. SVG/PDF and PNG show the same composition.

To reproduce PNG/PDF, serve `specimens/` locally and render each SVG with Chromium at a500×620 viewport, device scale factor3. Export PDF at500×620CSS pixels with zero margins and backgrounds enabled. The board uses1500×620. Review the resulting images after rendering.

## Configurable source-design studies

See [scaling-lineage.md](scaling-lineage.md) and `recipes/weights.json` for the separate Regular-anchored weight-generation lane. `python tools/pipeline.py study --family all` generates sanitized experimental static weights for all three families from their declared Regular sources. It retains selected design overrides, records topology backoffs and never overwrites current releases. Geometry sizing/fitting probes are executable in `tools/scaling_study.py`.

### Current specimen font selection

`specimens/font-selections.json` selects the coordinated release fonts for the panels and feature samples. The specimen packager resolves the same selection and verifies its font hashes.

```sh
python tools/specimens.py
python tools/code_detail_specimen.py
python tools/render_svg.py --scale 3 specimens/TransitSans.svg specimens/TransitSystem.svg specimens/TransitCode.svg specimens/Transit-Family.svg specimens/TransitCode-Details.svg
```

Review the rendered images before updating qa/specimen-rendering.json and
packaging a dated specimen revision with tools/specimen_release.py.

### Code preview packages

`recipes/code-previews.json` selects the working Code cut and preserves earlier selections. `python tools/package_code_preview.py` builds the canonical named preview and snapshots; `--check` verifies source fidelity, checksums, shaping and the vertical at-symbol terminal cut across eleven weights. `--install` backs up and replaces the local user font.

`python tools/package_code_preview_assets.py` creates format-separated preview archives in `.dist/code-preview/`. Its SOURCE archive contains the complete editable TTX font and a portable rebuild script. The XML roundtrip is verified against outline, variation, metric and layout tables and sanitized. The design recipe for 1.022 is `python tools/code_at_c_taper_study.py --upturn`. Native released Glyphs/UFO sources retain their separately documented versions.

See [positioning, OTF exports and optical-size trials](layout-optical.md) for the new shared layout and CFF pipelines and the separate default-preserving optical review fonts.

### Feature tables and Code 1.032

`python tools/readme_features.py` renders the On and Off cells from the selected fonts and updates the [feature reference](features.md). Add `--render-animation` to generate the README feature and axis GIFs from outlined font specimens using Chrome and Pillow. `--check` verifies source hashes, shaping differences, generated SVGs, the feature reference, and the animations.

The initial dot and syntax stage uses `dot_palette.py` then `syntax_numeral_study.py --family code`; frozen inputs and the final per-token positions are in `recipes/syntax-numeral-trial.json`. `check_dot_palette.py` and `check_syntax_numerals.py` verify the variable shapes, preserved metrics, glyph bodies, fixed-cell ligatures and optional proportional-family numeral studies. Sans/System numeral and dot studies remain review fonts; only the Code study is selected for the current preview.

`export_otf.py --family code` exports the selected Code cut, and `package_code_preview_assets.py` includes OTF with VF/TTF/WOFF2, editable TTX and specimens. Native released Glyphs/UFO sources retain their separately documented versions.

The lifetime and pipe stage is generated by `syntax_numeral_study.py --family code`; the selected source additionally includes the delimiter-weight and enclosure stages below. Joined hash rails are checked geometrically; `check_rust_lifetimes.py` checks paired marks, protected literals and fixed advances across weights. Each preview keeps frozen source inputs. README samples show current-font On/Off features and Book/Regular permanent designs; SVG is the primary format.

The selected 1.032 preview freezes the opening-quote lifetime and contextual pipe work, applies the delimiter-only weight step with `code_delimiter_weight_study.py`, then builds joined enclosures with `code_enclosure_ligatures.py`. The latter verifies exact enclosure outlines and variation data against the selected frozen source. `ss01` and `ss02` are independently labeled and disabled by default. Native Code sources remain at 1.017; preview SOURCE packages provide editable TTX and a portable rebuild.

## Coordinated releases

`recipes/bundle-release.json` selects the families, source cuts, versions and tag for a stable release. `python tools/stage_typography.py` builds the selected variable fonts and updates the specimen selection.

Regenerate the panels with `python tools/specimens.py` and `python tools/code_detail_specimen.py`, then update the feature comparisons with `python tools/readme_features.py --render-animation`. Use `python tools/glyph_proof.py FONT OUTPUT` to generate printable glyph proofs. Run `python tools/bundle_release.py build` to generate and validate the named TTF and OTF styles, TTC collections, WOFF2 and editable source. `python tools/bundle_release.py package` assembles the archives and checksums in `.dist/bundle/<version>/`, including the interactive site used by the Pages workflow.

The Fonts workflow runs `python tools/bundle_release.py check` against the committed artifacts. The SOURCE archive contains complete editable TTX for the current release. The native Code Glyphs and UFO sources capture Code 1.017.

Release packaging generates a fresh Fontra project from the staged upright Code VF.

Code 1.040 derives upright Code from the frozen 1.039 font with `tools/code_compact_operators.py`. The bundle check verifies the intended changes against that source and confirms that other glyphs retain their outlines and metrics. Run `python tools/code_compact_operators.py releases/<version>/specimens --proof` to regenerate the self-aligning ligature and Loose Equality specimens from the selected release.

Code angle matching resolves innermost pairs first, preserving nesting depth in temporary glyph forms, then propagates a generic parent’s style only inside its matched closing boundary. Cleanup restores ordinary glyphs for unmatched angles. The finite font lookup system supports 16 levels and 60 non-mark glyphs per pair. The normal and compact lifetime opener preserve their existing positioning; unmatched compact openers use an ordinary short angle in the shifted cell.

`code_logic_sequences.py` gives `[<>]` and `<[]>` priority over shorter Logic tokens, using four-cell ligatures with three internal caret positions. It reuses the existing closed box and diamond. The angle-pair stage then derives the current Code font from that source, so enclosing generic pairs recognize these Logic forms as content. Coordinated patch release 2026.11.18.1 contains Code 1.035 with unchanged Sans/System.

`code_logic_symbols.py` adds Unicode logical-not (U+00AC), universal (U+2200) and existential (U+2203) glyphs before the paired-angle stage. Quantifiers derive from the existing capital A/E; negation uses the equals sign’s bounds and horizontal stroke. Logic maps prefix bang to logical-not, preserving !=, !==, !., postfix/macros and simple quoted bangs.

`code_logic_shortcuts.py` derives Code 1.036 from the frozen 1.035 release. It adds complete-command calt substitutions independently of ss02: \forall, \exists, \not, \box, \diamond. Commands retain 600 units per input character, all internal caret positions and unchanged symbol outlines, right-aligned within their original advances. Longer command-like identifiers and doubled backslashes stay literal. Release 2026.11.18.2 packages all three families together.

The Rust generic base is generated by `code_angle_pairs.py` into `sources/code-rust-generics/`; `code_lifetime_hook.py` derives left-hook lifetime marks, `code_structural_fit.py` fits mixed enclosures and nested closers, and `code_logic_shortcuts.py` adds standard commands to the selected Code release. Inference `_` and `[_]` and scope/turbofish intent are classified before paired matching. Turbofish GPOS moves the scope +18/+50 and the tall opener -18/0 with zero advance adjustment; the vertical centers meet at350 units. Unfinished angles remain short.

Lifetime hooks use the selected small horizontal-l silhouette, redrawn with a rounded corner and full-size `l` stem thickness at each master. Geometry size and stroke weight are controlled separately. The normal form remains in its own cell. The retired `ss01` study extended the straight stroke to x680 while retaining the left hook. An opt-in GPOS adjustment moves the marker and preceding `&`/`<` +40x/+45y toward the letter. Contextual vertical clearance protects taller letters; all advances remain600. Rebuild with `python tools/code_lifetime_hook.py` then `python tools/code_structural_fit.py` and `python tools/code_logic_shortcuts.py`. The glyph proof and review sources are in `trials/2026-11-18-lifetime-designs/`.

`system_tabular_one.py` derives System0.118 from the preserved System0.117 VF and current Sans VF. Only `one.tnum` changes: Sans geometry is reused unscaled and centered in each existing variable tabular cell; original HVAR width functions are retained. Checks cover91 weight/optical locations and all ten tabular advances. Named TTFs and TTC faces are snapshots of the selected VF.

The final Code stage is `code_structural_fit.py`, between lifetime hooks and shortcuts. It removes only mixed-pair substitutions, forces separate tall mixed angles and applies symmetric30-unit inward offsets, preserves four-character empty Logic ordering, composes tighter generic closer runs with600-unit carets, and centers interpolation dollars by50units. Structural checks cover all11Codeweights and feature toggles. The `\diamond` shortcut retains its eight input cells.

## Credits and tools

Daikonic Transit is a Daikonic typeface project, based on the open-source work of the **Metropolitan Line authors**. Its lineage includes **Justin Howes, Greg Fleming, Alexei Vanyashin and Michael Voronin**, and ultimately Edward Johnston’s original lettering. Original author records are preserved in [AUTHORS.txt](../upstream/AUTHORS.txt) and [NOTICE.txt](../NOTICE.txt).

The project uses:

- [Glyphs Mini](https://glyphsapp.com/glyphs-mini) for font editing.
- [Python](https://www.python.org/), [FontTools](https://github.com/fonttools/fonttools), [fontmake](https://github.com/googlefonts/fontmake), [glyphsLib](https://github.com/googlefonts/glyphsLib) and [ufoLib2](https://github.com/fonttools/ufoLib2) for scripted transformations, editable-source conversion and font builds.
- [Skia PathOps](https://github.com/fonttools/skia-pathops) for outline geometry, [HarfBuzz](https://github.com/harfbuzz/harfbuzz) for text shaping, and [OpenType Sanitizer](https://github.com/khaledhosny/ots) for font-file validation.
- [FreeType](https://freetype.org/), [Pillow](https://python-pillow.org/), [ReportLab](https://www.reportlab.com/), [Chromium](https://www.chromium.org/) and [Playwright](https://playwright.dev/) for proofs, comparisons and specimen exports.

The format-based release layout follows [Adobe Source Sans](https://github.com/adobe-fonts/source-sans/releases).
