"""Generate an editable Fontra project from this checkout's Transit fonts."""

import argparse
import asyncio
from contextlib import aclosing
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from fontTools.ttLib import TTFont

from specimens import ROOT, specimen_families
from fontra_reference_overlay import PROJECTS, REFERENCE_FILE, REFERENCE_KEY

EDIT_SOURCE = ROOT / "sources/code/fontra-review"
PROJECT_NAME = "Daikonic Transit Code.fontra"


async def copy_outlines(font_path, project, custom_data):
    try:
        from fontra.backends import newFileSystemBackend
        from fontra.backends.copy import copyFont
        from fontra.backends.opentype import OTFBackend
        from fontra.core.classes import GlyphSource, Layer, OpenTypeFeatures, StaticGlyph, VariableGlyph, structure
    except ModuleNotFoundError as error:
        raise SystemExit("Install Fontra in the build environment. See docs/build.md.") from error

    class OutlineSource(OTFBackend):
        # Decompiling Transit Code's contextual GPOS expands it to hundreds of MB.
        # The release TTF and TTX retain the exact layout and hinting tables.
        async def getFeatures(self):
            return OpenTypeFeatures()

        async def getKerning(self):
            return {}

    async with (
        aclosing(OutlineSource.fromPath(font_path)) as source,
        aclosing(newFileSystemBackend(project)) as target,
    ):
        await copyFont(source, target)
        with TTFont(font_path) as font:
            names = font["name"]
            info = replace(
                await target.getFontInfo(),
                familyName=names.getBestFamilyName(),
                copyright=names.getDebugName(0),
                description=names.getDebugName(5),
                licenseDescription=names.getDebugName(13),
                licenseInfoURL=names.getDebugName(14),
            )
        await target.putFontInfo(info)
        await target.putCustomData(custom_data)

        code_family = (info.familyName or "").startswith("Daikonic Transit Code")
        if code_family and "at.simple" not in await source.getGlyphMap():
            alternate = structure(json.loads((EDIT_SOURCE / "at.simple.json").read_text()), StaticGlyph)
            regular_id, = [key for key, master in (await target.getSources()).items() if not master.location]
            await target.putGlyph(
                "at.simple",
                VariableGlyph(
                    name="at.simple",
                    sources=[GlyphSource(name="Regular", layerName=regular_id, locationBase=regular_id)],
                    layers={regular_id: Layer(glyph=alternate)},
                ),
                [],
            )


def content_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export_project(font, output, *, reference=None):
    if output.exists():
        raise FileExistsError(output)
    font = font.resolve(strict=True)
    source_hash = content_hash(font)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as work:
        staged = Path(work) / output.name
        data = {"org.daikonic.transit.sourceSHA256": source_hash}
        if reference is not None:
            data[REFERENCE_KEY] = content_hash(reference)
        asyncio.run(copy_outlines(font, staged, data))
        if reference is not None:
            bundled = staged / REFERENCE_FILE
            copyfile(reference, bundled)
            if content_hash(bundled) != data[REFERENCE_KEY]:
                raise RuntimeError(f"Reference font changed during export: {reference}")
        if content_hash(font) != source_hash:
            raise RuntimeError(f"Font changed during export: {font}")
        staged.rename(output)
    return output


def local_project(font, output):
    reference = None
    with TTFont(font) as binary:
        family = binary["name"].getBestFamilyName() or font.stem
        if family.startswith("Daikonic Transit Code"):
            cfg = specimen_families()["code"]
            reference = ROOT / cfg["font"]
            if binary["post"].italicAngle:
                reference = reference.with_name(cfg["stem"] + "-Italic-VF.ttf")
    if output is None:
        key = content_hash(font)[:12]
        if reference is not None:
            key += "-" + content_hash(reference)[:12]
        output = PROJECTS / key / f"{family}.fontra"
        if output.is_dir():
            return output
    return export_project(font, output, reference=reference)


def export_local_projects(fonts):
    for font in fonts:
        project = local_project(font, None)
        print(f"Fontra: {project}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--family", choices=("sans", "system", "code"), default="code")
    parser.add_argument("--font", type=Path, help="use a specific Transit variable TTF as built")
    parser.add_argument("--output", type=Path, help="destination .fontra folder")
    args = parser.parse_args()
    if args.font:
        print(local_project(args.font, args.output))
        return

    if args.family == "code":
        from code_glyph_review import build_face
    else:
        from proportional_symbol_review import build_face

    source = ROOT / specimen_families()[args.family]["font"]
    with TemporaryDirectory() as temporary:
        font = Path(temporary) / source.name
        build_face(source, font)
        print(local_project(font, args.output))


if __name__ == "__main__":
    main()
