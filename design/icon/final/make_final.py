"""Writes the shipped "The falls" icon files from ../falls. Run: python make_final.py REPO FINAL_DIR WORK_DIR

Needs Pillow, and node with playwright for the rendering. 32 px and below come from small.svg,
its own drawing; never a shrunk tile.svg."""
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

REPO, FINAL, WORK = map(Path, sys.argv[1:4])
SOURCE = Path(__file__).resolve().parent.parent / "falls"
SVG = "{http://www.w3.org/2000/svg}"
ET.register_namespace("", SVG[1:-1])


def drawing(name):  # the source without its metadata
    return re.sub(r"<metadata>.*?</metadata>", "", (SOURCE / f"{name}.svg").read_text("utf-8"), flags=re.S)


tile, small = drawing("tile"), drawing("small")
square = tile.replace('rx="16"', 'rx="0"')

jobs = []


def png(name, source, px):
    jobs.append((str(WORK / f"{name}.png"), source, px))


for px in (16, 24, 32):
    png(f"s{px}", small, px)
for px in (48, 64, 96, 128, 256, 512, 1024):
    png(f"b{px}", tile, px)
png("apple", square, 180)
WORK.mkdir(parents=True, exist_ok=True)
(WORK / "jobs.json").write_text(json.dumps(jobs))
(WORK / "render.js").write_text("""const {chromium}=require('playwright');(async()=>{const b=await chromium.launch(),p=await b.newPage();
for(const [out,s,px] of require('./jobs.json')){await p.setViewportSize({width:px,height:px});
await p.setContent('<style>body{margin:0}svg{display:block;width:'+px+'px;height:'+px+'px}</style>'+s);
await p.screenshot({path:out,omitBackground:true})}await b.close()})();""")
subprocess.run(["node", str(WORK / "render.js")], check=True)


def load(name):
    return Image.open(WORK / f"{name}.png").convert("RGBA")


app = REPO / "grabbit/app"
load("b256").save(app / "icon.png")
for px in (16, 24, 32):
    load(f"s{px}").save(app / f"icons/app-{px}.png")


def ico(path, names):
    images = [load(n) for n in names]
    images[-1].save(path, sizes=[i.size for i in images], append_images=images[:-1])


ico(REPO / "packaging/grabbit.ico", ["s16", "s24", "s32", "b48", "b64", "b128", "b256"])
for name, px in (("s16", 16), ("s32", 32), ("b48", 48), ("b96", 96), ("b128", 128)):
    load(name).save(REPO / f"extension/icons/icon-{px}.png")


def vector(name):
    """One source SVG as an Android vector drawable, on the same 108 grid."""
    paths = []
    for path in ET.fromstring(drawing(name)).iter(f"{SVG}path"):
        a = path.attrib
        color = lambda value: "#FF000000" if value in (None, "currentColor") else value
        lines = []
        if a.get("fill") != "none":
            lines.append(f'android:fillColor="{color(a.get("fill"))}"')
        if "stroke" in a:
            lines += [
                f'android:strokeColor="{color(a["stroke"])}"',
                f'android:strokeWidth="{float(a["stroke-width"]):g}"',
                f'android:strokeLineCap="{a["stroke-linecap"]}"',
                f'android:strokeLineJoin="{a["stroke-linejoin"]}"',
            ]
        lines.append(f'android:pathData="{a["d"]}"')
        paths.append("    <path\n" + "\n".join(f"        {line}" for line in lines) + " />")
    return (
        '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
        '    android:width="108dp"\n    android:height="108dp"\n'
        '    android:viewportWidth="108"\n    android:viewportHeight="108">\n'
        + "\n".join(paths)
        + "\n</vector>\n"
    )


res = REPO / "android/app/src/main/res"
(res / "drawable/ic_launcher_foreground.xml").write_text(vector("foreground"))
(res / "drawable/ic_launcher_monochrome.xml").write_text(vector("mono"))
ground = ET.fromstring(drawing("background")).find(f"{SVG}rect").get("fill")
assert ground == "#fff"
colors = res / "values/colors.xml"
colors.write_text(
    re.sub(r'(name="ic_launcher_background">)[^<]*', r"\g<1>#FFFFFF", colors.read_text("utf-8"))
)


def glyph(name):  # without the ground, seen as the desktop tile sees it
    return drawing(name).replace('viewBox="0 0 108 108"', 'viewBox="18 18 72 72"')


FINAL.mkdir(parents=True, exist_ok=True)
(FINAL / "icon.svg").write_text(tile)
(FINAL / "icon-square.svg").write_text(square)
(FINAL / "favicon.svg").write_text(small)
(FINAL / "glyph.svg").write_text(glyph("foreground"))
(FINAL / "glyph-mono.svg").write_text(glyph("mono"))
for px in (48, 96, 128, 256, 512, 1024):
    load(f"b{px}").save(FINAL / f"icon-{px}.png")
for px in (16, 32):
    load(f"s{px}").save(FINAL / f"favicon-{px}.png")
load("apple").save(FINAL / "apple-touch-icon.png")
ico(FINAL / "favicon.ico", ["s16", "s32", "b48"])
