# Daikonic Transit Code in Fontra

Open the `Daikonic Transit Code.fontra` folder in [Fontra Pak](https://github.com/fontra/fontra-pak). Keep the whole folder together when moving or extracting the project.

In a checkout, run `python tools/fontra_source.py` to apply the working glyph edits to the Code font selected for proofs on that branch. The release archive contains a fresh export of its upright Code variable font. The Fontra project includes that font’s glyphs, components, and axes.

Search for `operator.arrowHead` and `operator.arrowHead.short` to inspect the shared arrowheads, or `at.simple` for the simplified `@` study at Regular. The standard `@` follows the font’s axes.

For shaping and hinting, use the release TTF or rebuild it with the adjacent `.ttx.gz` files and `rebuild.py`. In the Fontra glyph overview, search for a ligature by its glyph name, such as `numbersign_numbersign.liga`.
