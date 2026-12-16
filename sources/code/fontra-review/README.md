# Daikonic Transit Code in Fontra

Open the `Daikonic Transit Code Review.fontra` folder in [Fontra Pak](https://github.com/fontra/fontra-pak). Keep the whole folder together when moving or extracting the project.

The upright review varies from Book 350 to Medium 500, with Regular 400 as the default. For the horizontal arrow bevels, edit `operator.arrowHead`. The shorter `operator.arrowHead.short` is used by the paired vertical forms. Unicode arrows and coding ligatures link to these components across the weight range.

Search for `at.simple` to edit the simplified `@`. Its inner bowl and counter each use a single cubic curve. It is an unencoded Regular drawing. The regular `@` remains available across the weight range.

The project comes from the operator review built at `ad10983d` and the saved Glyphr edit for `at.simple`. The source archive’s adjacent `.ttx.gz` files and `rebuild.py` reproduce the released Code fonts, including OpenType shaping and TrueType hints.
