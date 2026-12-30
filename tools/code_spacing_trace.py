"""Account for horizontal placement in the 88139d2f Code review binaries."""

import csv
import json
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
from string import ascii_lowercase

import uharfbuzz as hb
from check_code_rebuild import shape
from fontTools.ttLib import TTFont

WORDS = [
    "snake",
    "text",
    "exit",
    "next",
    "string",
    "const",
    "test",
    "snake_case",
    "context",
    "texture",
    "it",
    "type",
    "toast",
    "get",
    "getText",
    "input",
    "return",
    "trim",
    "split",
    "let",
    "format",
    "slim",
    "window",
    "sweep",
    "namespace",
    "WIDTH",
    "IWI",
]
# Lookup numbers are local to this build. Verify the matrix/edge fingerprints
# before using the labels, and retain any other lookup under its numeric ID.
LABELS = [
    "Base",
    "Stem",
    "Directional",
    "Triplet",
    "Wide",
    "Texture",
    "Caps",
    "Optical",
]
IDS = [
    [
        (169, 170, 171),
        (317, 320),
        (323, 326),
        (417, 427),
        (422,),
        (435, 438),
        (185, 187, 189, 192, 204),
        (451, 463),
    ],
    [
        (171, 172, 173),
        (318, 321),
        (324, 327),
        (418, 428),
        (423,),
        (436, 441),
        (187, 189, 191, 194, 206),
        (454, 466),
    ],
]


def trace(font, words, ids):
    for word in words:
        buf = hb.Buffer()
        buf.add_str(word)
        buf.guess_segment_properties()
        prev = [0] * len(word)
        moves = [{} for _ in word]

        def callback(msg, buf=buf, prev=prev, moves=moves):
            if msg.startswith("end lookup ") and buf.glyph_positions:
                index = int(msg.split()[2])
                for i, pos in enumerate(buf.glyph_positions):
                    delta = pos.x_offset - prev[i]
                    if delta:
                        moves[i][index] = delta
                        prev[i] = pos.x_offset
            return True

        buf.set_message_func(callback)
        hb.shape(font, buf, {})
        run = shape(font, word, {})
        rows = []
        for i, glyph in enumerate(run):
            letter = word[glyph[1] : run[i + 1][1] if i + 1 < len(run) else len(word)]
            raw = moves[i]
            values = Counter()
            for index, value in raw.items():
                values[ids.get(index, "Other")] += value
            assert sum(values.values()) == glyph[4], (word, glyph, raw)
            rows.append(
                [letter, *[values[k] for k in LABELS], values["Other"], glyph[4], raw]
            )
        yield word, rows


def review_ids(source, italic):
    # The Regular-based rebuild only changes the later lifetime positions.
    # Lookups through 488 upright and 490 italic match the earlier review.
    assert (
        sha256(source.getTableData("GPOS")).hexdigest()
        in (
            ("d9c99506372f1cce9910741b7cfb793943af72a3fd8cf3548774d87e02cfaf3c",
             "1bfd6e4c615d9d0f67bf03435e66855f0ddc85b999ba91d34891fc555bf3653c"),
            ("f511057e92e6b4abe764c5417746c1c1cd6e85dfd05716f1c906cc141ab28bd9",
             "4e292b47f7f99e707c7786d29def87a60af8731a8494ca99699e1bc951b2e77a",
             "5026132d42f88d5660c8254667755e8887522f8c1583eb1ce3948ff2e2beac60"),
        )[italic]
    ), "Recheck lookup labels against this build before tracing"
    return {
        n: label for label, nums in zip(LABELS, IDS[italic], strict=True) for n in nums
    }


def report(folder, out):
    data = {}
    with (out / "Boundary-pairs.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "Style",
                "Context",
                "Pair",
                "Position",
                "Letter",
                *LABELS,
                "Other",
                "Net",
                "Lookup deltas",
            ]
        )
        for italic, style in enumerate(("Upright", "Italic")):
            path = folder / (
                "DaikonicTransitCode" + ("-Italic" if italic else "") + "-VF.ttf"
            )
            with TTFont(path) as source:
                ids = review_ids(source, italic)
            font = hb.Font(hb.Face(path.read_bytes()))
            for w, d, h in product(
                (400, 250, 300, 350, 500), (100, 94, 108), (506, 480, 540, 570)
            ):
                font.set_variations({"wght": w, "wdth": d, "XHGT": h})
                data[f"{style} · {w} · {d}% · {h}"] = dict(trace(font, WORDS, ids))
            font.set_variations({"wght": 400, "wdth": 100, "XHGT": 506})
            for context, start, end in [
                ("Start", "", "_"),
                ("End", "_", ""),
                ("Alone", "", ""),
                ("Interior", "_", "_"),
            ]:
                words = [
                    start + a + b + end for a, b in product(ascii_lowercase, repeat=2)
                ]
                counts = Counter()
                for word, rows in trace(font, words, ids):
                    pair = word[len(start) : len(start) + 2]
                    for i, row in enumerate(rows[len(start) : len(rows) - len(end)]):
                        writer.writerow(
                            [
                                style,
                                context,
                                pair,
                                i + 1,
                                *row[:-1],
                                json.dumps(row[-1]),
                            ]
                        )
                        if (
                            context in ("Start", "End")
                            and i == len(start)
                            or (context == "End" and len(row[0]) == 2)
                        ):
                            (
                                _,
                                _base,
                                _stem,
                                direct,
                                _trip,
                                _wide,
                                _texture,
                                _caps,
                                opt,
                                other,
                                _net,
                                _raw,
                            ) = row
                            counts[
                                "both"
                                if direct and opt
                                else "directional"
                                if direct
                                else "optical"
                                if opt
                                else "neither"
                            ] += 1
                            counts["other"] += bool(other)
                if counts:
                    print(style, context, counts, flush=True)
    (out / "Placement.html").write_text(
        PAGE.replace("DATASET", json.dumps(data, separators=(",", ":")))
    )


PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Transit Code · Placement</title>
<style>
body{margin:3vw auto;padding:0 3vw;max-width:1150px;font:16px/1.5 system-ui;color:#143339;background:#f6f9f7}
h1{letter-spacing:-.04em;margin:0}p{max-width:85ch}select,input{font:inherit;padding:7px;background:white;color:inherit;border:1px solid #adc2bf;border-radius:5px;margin:4px}
section{overflow:auto}table{border-collapse:collapse;width:100%;background:white;font:15px monospace;text-align:right}
td,th{padding:6px 9px;border-bottom:1px solid #dae6e4}td:first-child,th:first-child{text-align:left}
th{background:#17383e;color:white}tr.start{border-top:3px solid #95b2b0}small{color:#47636c}b{color:#00765d}i{color:#ac421c;font-style:normal}
td:nth-child(12){background:#eff4ef;font-weight:bold}td:last-child{font-size:12px;color:#466268}label{display:inline-block}
</style>
<h1>Transit Code · Placement</h1><p>Each row shows one letter. Positive moves right, negative moves left. Values are font units within the original cell. The final column gives the lookup number and signed movement.</p>
<p><strong>Base</strong> is the inherited boundary table. <strong>Stem</strong> fits edges beside narrow stems. <strong>Directional</strong> matches opposing shapes. <strong>Optical</strong> adjusts the remaining space. Triplet and Wide respond to neighboring widths. Texture and Caps include their own positioning.</p>
<label>Style · Weight · Width · X-height <select id="loc"></select></label>
<label>Word <input id="filter" placeholder="All examples"></label>
<section><table><thead><tr><th>Word<th>Letter<th>Base<th>Stem<th>Directional<th>Triplet<th>Wide<th>Texture<th>Caps<th>Optical<th>Other<th>Net<th>Lookups</thead><tbody id="rows"></tbody></table></section>
<script>
const data=DATASET, sel=document.querySelector('#loc'),query=document.querySelector('#filter');
for(const name in data)sel.add(new Option(name,name));
const fmt=n=>n>0?'+'+n:String(n);
function show(){let html='';for(const [word,letters] of Object.entries(data[sel.value])){
 if(!word.toLowerCase().includes(query.value.toLowerCase()))continue;
 letters.forEach(([c,...nums],i)=>{const raw=nums.pop();
 html+='<tr class="'+(i?'':'start')+'"><td>'+(i?'':word)+'<td>'+c+' · '+(i+1)+nums.map(n=>'<td>'+(n>0?'<b>'+fmt(n)+'</b>':n<0?'<i>'+n+'</i>':'·')).join('')+'<td>'+Object.entries(raw).map(([k,v])=>k+' ('+fmt(v)+')').join(' ')})}
 document.querySelector('#rows').innerHTML=html}
sel.onchange=query.oninput=show;show()</script>
<small>Words are shaped as individual runs. A dot means zero. Build 88139d2f.</small>"""

if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    report(args.folder, args.output)
