"""Serve the published outlines bundled with local Code Fontra exports."""

from argparse import ArgumentParser
from functools import lru_cache
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
import json
import math
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont


TOOLS = Path(__file__).resolve().parent
PROJECTS = TOOLS.parent / ".build/fontra"
REFERENCE_FILE = "published-reference.ttf"
REFERENCE_KEY = "org.daikonic.transit.referenceSHA256"
ASSETS = {"/plugin.json": "application/json", "/overlay.js": "text/javascript"}


class References:
    def __init__(self, projects):
        self.projects = projects
        self.loaded = {}

    def get(self, digest):
        if not re.fullmatch("[a-f0-9]{64}", digest):
            return None
        if digest not in self.loaded:
            managed = PROJECTS.glob(f"*-{digest[:12]}/*.fontra")
            for project in (*self.projects, *managed):
                path = project / REFERENCE_FILE
                if path.is_file():
                    data = path.read_bytes()
                    if sha256(data).hexdigest() == digest:
                        self.loaded[digest] = TTFont(BytesIO(data))
                        break
        return self.loaded.get(digest)


@lru_cache(maxsize=256)
def outline(font, name, location):
    glyphs = font.getGlyphSet(location=dict(location))
    pen = SVGPathPen(glyphs)
    glyphs[name].draw(pen)
    return json.dumps({"path": pen.getCommands()}).encode()


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, payload, mime="text/plain"):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Vary", "Origin")
        origin = self.headers.get("Origin")
        if origin in {"http://localhost:8000", "http://127.0.0.1:8000"}:
            self.send_header("Access-Control-Allow-Origin", origin)
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        request = urlsplit(self.path)
        if request.path in ASSETS:
            asset = TOOLS / "fontra-reference-overlay" / request.path[1:]
            self.reply(200, asset.read_bytes(), ASSETS[request.path])
            return
        if request.path != "/outline":
            self.reply(404, b"Not found")
            return

        args = {key: values[0] for key, values in parse_qs(request.query).items()}
        font = self.server.references.get(args.get("reference", ""))
        name = args.get("glyph", "")
        if font is None or name not in font.getReverseGlyphMap():
            self.reply(404, b"Reference or glyph not found")
            return
        try:
            axes = [axis for axis in font["fvar"].axes if axis.axisTag in args] if "fvar" in font else []
            location = tuple((axis.axisTag, float(args[axis.axisTag])) for axis in axes)
            if any(not math.isfinite(value) or not axis.minValue <= value <= axis.maxValue
                   for axis, (_, value) in zip(axes, location, strict=True)):
                raise ValueError
        except ValueError:
            self.reply(400, b"Invalid axis coordinates")
            return
        self.reply(200, outline(font, name, location), "application/json")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--project", action="append", type=Path, default=[],
                        help="also serve an exported .fontra project outside .build/fontra")
    args = parser.parse_args()
    with HTTPServer(("127.0.0.1", 5247), Handler) as server:
        server.references = References(args.project)
        print("Fontra overlay plug-in at http://127.0.0.1:5247", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
