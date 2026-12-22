"""Writes the shipped Into focus icon files. Run: python final.py REPO FINAL_DIR WORK_DIR"""
import json, subprocess, sys
from pathlib import Path
from PIL import Image

REPO, FINAL, WORK = map(Path, sys.argv[1:4])
INK, PINK, SOFT, WHITE = "#0B090E", "#FF4A8D", "#FFB3D0", "#FFFFFF"
TRI = "M31 27.5 Q31 24 34.5 25.8 L52 36 L52 72 L34.5 82.2 Q31 84 31 80.5 Z"
BLOCKS = [(54, 37.5, 11, 10.5, 0), (54, 49, 11, 10.5, 1), (54, 60, 11, 10.5, 0),
          (67, 43.5, 10, 10, 1), (67, 55, 10, 10, 0), (79, 49.5, 8, 8, 2)]
def box(x, y, w, h): return f"M{x} {y} h{w} v{h} h-{w} Z"
def shapes(colors):  # (path, color) on the 108 grid
    return [(TRI, colors[0])] + [(box(x, y, w, h), colors[c]) for x, y, w, h, c in BLOCKS]
COLOR, ONE = (PINK, SOFT, WHITE), lambda c: (c, c, c)
def paths(items): return "".join(f'<path d="{d}" fill="{c}"/>' for d, c in items)
def svg(body, view): return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}">{body}</svg>'
def tile(rounded=True):
    return svg(f'<rect x="14" y="14" width="80" height="80" rx="{18 if rounded else 0}" fill="{INK}"/>'
               f'<g transform="translate(-3 0)">{paths(shapes(COLOR))}</g>', "14 14 80 80")
def tiny(c):  # the 16 px drawing, on whole pixels
    a, b = (c[0], c[1])
    return paths([("M2 1 L8 4.5 L8 11.5 L2 15 Z", a), (box(9, 5, 3, 3), b), (box(9, 9, 3, 3), a), (box(13, 7, 2, 2), b)])
def small(): return svg(f'<rect width="16" height="16" rx="3.5" fill="{INK}"/>' + tiny((PINK, SOFT)), "0 0 16 16")

jobs = []
def png(name, source, px): jobs.append((str(WORK / f"{name}.png"), source, px))
for px in (16, 24, 32): png(f"s{px}", small(), px)
for px in (48, 64, 96, 128, 256, 512, 1024): png(f"b{px}", tile(), px)
png("apple", tile(False), 180)
(WORK / "jobs.json").write_text(json.dumps(jobs))
(WORK / "render.js").write_text("""const {chromium}=require('playwright');(async()=>{const b=await chromium.launch(),p=await b.newPage();
for(const [out,s,px] of require('./jobs.json')){await p.setViewportSize({width:px,height:px});
await p.setContent('<style>body{margin:0}svg{display:block;width:'+px+'px;height:'+px+'px}</style>'+s);
await p.screenshot({path:out,omitBackground:true})}await b.close()})();""")
subprocess.run(["node", str(WORK / "render.js")], check=True)
def load(n): return Image.open(WORK / f"{n}.png").convert("RGBA")

app = REPO / "grabbit/app"
load("b256").save(app / "icon.png")
for px in (16, 24, 32): load(f"s{px}").save(app / f"icons/app-{px}.png")
def ico(path, names):
    imgs = [load(n) for n in names]
    imgs[-1].save(path, sizes=[i.size for i in imgs], append_images=imgs[:-1])
ico(REPO / "packaging/grabbit.ico", ["s16", "s24", "s32", "b48", "b64", "b128", "b256"])
ext = REPO / "extension/icons"
for name, px in (("s16", 16), ("s32", 32), ("b48", 48), ("b96", 96), ("b128", 128)):
    load(name).save(ext / f"icon-{px}.png")

def vector(colors):  # Android: a little smaller and centred, so no launcher mask cuts a corner
    body = "\n".join(f'        <path\n            android:fillColor="{c}"\n            android:pathData="{d}" />'
                     for d, c in shapes(colors))
    return ('<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
            '    android:width="108dp"\n    android:height="108dp"\n'
            '    android:viewportWidth="108"\n    android:viewportHeight="108">\n'
            '    <group\n        android:pivotX="57"\n        android:pivotY="54"\n'
            '        android:scaleX="0.88"\n        android:scaleY="0.88"\n        android:translateX="-3">\n'
            f'{body}\n    </group>\n</vector>\n')
res = REPO / "android/app/src/main/res"
(res / "drawable/ic_launcher_foreground.xml").write_text(vector(COLOR))
(res / "drawable/ic_launcher_monochrome.xml").write_text(vector(ONE("#FF000000")))

FINAL.mkdir(parents=True, exist_ok=True)
(FINAL / "icon.svg").write_text(tile())
(FINAL / "icon-square.svg").write_text(tile(False))
(FINAL / "favicon.svg").write_text(small())
(FINAL / "glyph.svg").write_text(svg(paths(shapes(COLOR)), "28 14 62 80"))
(FINAL / "glyph-mono.svg").write_text(svg(paths(shapes(ONE("currentColor"))), "28 14 62 80"))
for px in (48, 96, 128, 256, 512, 1024): load(f"b{px}").save(FINAL / f"icon-{px}.png")
for px in (16, 32): load(f"s{px}").save(FINAL / f"favicon-{px}.png")
load("apple").save(FINAL / "apple-touch-icon.png")
ico(FINAL / "favicon.ico", ["s16", "s32", "b48"])
