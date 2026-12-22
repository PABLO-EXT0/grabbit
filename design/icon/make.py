"""Builds the five Grabbit icon concepts (SVG) and the comparison page. Run: python make.py OUT_DIR CURRENT_ICON_PNG"""
import base64, math, sys
from pathlib import Path

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
INK, PINK, WHITE, DEEP, SOFT = "#0B090E", "#FF4A8D", "#FFFFFF", "#23000F", "#FFB3D0"

def path(d, fill, op=1, extra=""):
    o = f' fill-opacity="{op}"' if op != 1 else ""
    return f'<path d="{d}" fill="{fill}"{o}{extra}/>'
def rect(x, y, w, h, fill, rx=0, op=1):
    o = f' fill-opacity="{op}"' if op != 1 else ""
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}"{o}/>'
def line(d, color, w, cap="round"):
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{w}" stroke-linecap="{cap}" stroke-linejoin="round"/>'

# Every glyph is drawn twice: `big` on the 108 grid of an Android adaptive icon (safe circle r=33),
# and `tiny` on a 16 px grid, snapped to whole pixels. mono=True is the one-color version.

def focus(c, mono=False):
    a, b1, b2 = (c, c, c) if mono else (PINK, SOFT, WHITE)
    s = path("M31 27.5 Q31 24 34.5 25.8 L52 36 L52 72 L34.5 82.2 Q31 84 31 80.5 Z", a)
    s += rect(54, 37.5, 11, 10.5, a) + rect(54, 49, 11, 10.5, b1) + rect(54, 60, 11, 10.5, a)
    s += rect(67, 43.5, 10, 10, b1) + rect(67, 55, 10, 10, a) + rect(79, 49.5, 8, 8, b2)
    return s
def focus_tiny(c, mono=False):
    a, b = (c, c) if mono else (PINK, SOFT)
    return (path("M2 1 L8 4.5 L8 11.5 L2 15 Z", a) + rect(9, 5, 3, 3, b) + rect(9, 9, 3, 3, a)
            + rect(13, 7, 2, 2, b))

RABBIT_HEAD = "M54 47 C68 47 79 54 79 65 C79 76 68 83 54 83 C40 83 29 76 29 65 C29 54 40 47 54 47 Z"
def rabbit(c, mono=False, bg=PINK):
    fg = c if mono else WHITE
    ears = (f'<g transform="rotate(-11 43 40)">{rect(36, 19, 14, 42, fg, 7)}</g>'
            f'<g transform="rotate(14 65 40)">{rect(58, 22, 14, 40, fg, 7)}</g>')
    inner = "" if mono else (f'<g transform="rotate(-11 43 40)">{rect(40.5, 25, 5, 22, SOFT, 2.5)}</g>'
                             f'<g transform="rotate(14 65 40)">{rect(62.5, 28, 5, 20, SOFT, 2.5)}</g>')
    ears += inner
    tri = "M47.5 56.5 Q47.5 54 49.8 55.3 L65.5 63.8 Q67.5 65 65.5 66.2 L49.8 74.7 Q47.5 76 47.5 73.5 Z"
    if mono:  # the play shape is a real hole, so one color is enough
        return ears + path(RABBIT_HEAD + " " + tri, fg, extra=' fill-rule="evenodd"')
    return ears + path(RABBIT_HEAD, fg) + path(tri, bg)
def rabbit_tiny(c, mono=False, bg=PINK):
    fg = c if mono else WHITE
    head = "M4 7 H12 Q15 7 15 11 Q15 16 8 16 Q1 16 1 11 Q1 7 4 7 Z"
    tri = "M6 9 L11 11.5 L6 14 Z"
    s = rect(3, 0, 3, 9, fg, 1.5) + rect(10, 0, 3, 9, fg, 1.5)
    if mono: return s + path(head + " " + tri, fg, extra=' fill-rule="evenodd"')
    return s + path(head, fg) + path(tri, bg)

def drop(c, mono=False):
    a, t, off = (c, c, .35) if mono else (PINK, WHITE, .26)
    s = path("M29 28 Q26 28 27.6 31 L51.4 63.5 Q54 66.5 56.6 63.5 L80.4 31 Q82 28 79 28 Z", t)
    for i in range(4):
        x = 29 + i * 13
        s += rect(x, 71, 11, 9, a if i < 3 else t, 1.5, 1 if i < 3 else off)
    return s
def drop_tiny(c, mono=False):
    a, t, off = (c, c, .4) if mono else (PINK, WHITE, .3)
    return (path("M1 1 H15 L8 10 Z", t) + rect(1, 12, 4, 3, a) + rect(6, 12, 4, 3, a)
            + rect(11, 12, 4, 3, a if mono else t, 0, off))

def arc(cx, cy, r, a0, a1):
    p = lambda a: (round(cx + r * math.cos(math.radians(a)), 2), round(cy + r * math.sin(math.radians(a)), 2))
    (x0, y0), (x1, y1) = p(a0), p(a1)
    return f"M{x0} {y0} A{r} {r} 0 {int(a1 - a0 > 180)} 1 {x1} {y1}"
def gee(c, mono=False):
    ring, bar = (c, c) if mono else (WHITE, PINK)
    return line(arc(54, 54, 24.5, 0, 318), ring, 13, "butt") + rect(54, 49, 31, 13, bar)
def gee_tiny(c, mono=False):
    ring, bar = (c, c) if mono else (WHITE, PINK)
    return line(arc(8, 8, 5.5, 0, 312), ring, 3, "butt") + rect(8, 7, 7, 3, bar)

def grab(c, mono=False):
    a, t = (c, c) if mono else (PINK, WHITE)
    s = "".join(line(d, a, 8) for d in (
        "M31 43 V31 H43", "M65 31 H77 V43", "M77 65 V77 H65", "M43 77 H31 V65"))
    return s + path("M45 42 Q45 38.5 48 40.3 L68 52.2 Q71 54 68 55.8 L48 67.7 Q45 69.5 45 66 Z", t)
def grab_tiny(c, mono=False):
    a, t = (c, c) if mono else (PINK, WHITE)
    s = "".join(path(d, a) for d in (
        "M0 0 H6 V2 H2 V6 H0 Z", "M16 0 V6 H14 V2 H10 V0 Z",
        "M16 16 H10 V14 H14 V10 H16 Z", "M0 16 V10 H2 V14 H6 V16 Z"))
    return s + path("M5 4 L12 8 L5 12 Z", t)

C = [
    ("focus", "A", "Into focus", INK, focus, focus_tiny,
     "A play button that is still arriving: sharp on the left, blocks at the tip. It is what the Now page does to a picture."),
    ("rabbit", "B", "Rabbit", PINK, rabbit, rabbit_tiny,
     "The name, as a face. Two ears and a play button. The only one you could pick out by shape alone."),
    ("drop", "C", "Drop", INK, drop, drop_tiny,
     "A play button turned to point down, over the connection bars. The closest to today's arrow and line."),
    ("gee", "D", "Big G", INK, gee, gee_tiny,
     "A heavy G that is also a progress ring, with the pink bar running into it."),
    ("grab", "E", "Grab", INK, grab, grab_tiny,
     "Four corners closing on a video, like picking it off a page."),
]

def svg(body, view, size=None):
    s = f' width="{size}" height="{size}"' if size else ""
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}"{s}>{body}</svg>'
def uri(s): return "data:image/svg+xml;base64," + base64.b64encode(s.encode()).decode()

def assets(key, bg, big, tiny):
    tile = svg(rect(14, 14, 80, 80, bg, 18) + big(WHITE), "14 14 80 80", 256)
    small = svg(rect(0, 0, 16, 16, bg, 3.5)
                + f'<g transform="translate(1.5 1.5) scale(.8125)">{tiny(WHITE)}</g>', "0 0 16 16", 16)
    bare = svg(tiny(WHITE), "0 0 16 16", 16)  # the toolbar/tray cut used on dark bars
    d = {"tile": tile, "small": small, "bare": bare,
         "adaptive": svg(rect(0, 0, 108, 108, bg) + big(WHITE), "18 18 72 72", 192),
         "foreground": svg(big(WHITE), "0 0 108 108", 432),
         "mono": svg(big("#000000", mono=True), "0 0 108 108", 432),
         "mono16-white": svg(tiny(WHITE, mono=True), "0 0 16 16", 16),
         "mono16-black": svg(tiny("#111111", mono=True), "0 0 16 16", 16)}
    (OUT / key).mkdir(exist_ok=True)
    for n, s in d.items(): (OUT / key / f"{n}.svg").write_text(s)
    return d

cur_png = "data:image/png;base64," + base64.b64encode(Path(sys.argv[2]).read_bytes()).decode()
ARROW = line("M54 26 L54 62 M54 62 L40 48 M54 62 L68 48 M34 74 L74 74", "#16130E", 6)
cur_android = uri(svg(rect(0, 0, 108, 108, PINK) + ARROW, "18 18 72 72", 192))
CUR_MONO = ARROW.replace("#16130E", "#000000")

def themed(body, fg, bg, cls):
    body = body.replace("#000000", fg)
    return f'<img class="{cls}" src="{uri(svg(rect(0, 0, 108, 108, bg) + body, "18 18 72 72", 192))}">'
def img(src, px, cls=""): return f'<img class="{cls}" src="{src}" width="{px}" height="{px}" alt="">'

def bars(newsrc, newtiny, newmono):
    """Taskbars, trays and toolbar, current icon and new icon side by side."""
    out = ""
    for mode in ("dark", "light"):
        ink = "#fff" if mode == "dark" else "#111"
        other = lambda n, s: "".join(f'<i class="other" style="width:{s}px;height:{s}px"></i>' for _ in range(n))
        tag = lambda i, t: f'<span class="slot">{i}<small>{t}</small></span>'
        pair = lambda px: tag(img(cur_png, px), "now") + tag(img(newsrc, px), "new")
        mono = newmono["mono16-white" if mode == "dark" else "mono16-black"]
        out += f'''<div class="desk {mode}">
<div><h4>Windows taskbar, 24 px</h4><div class="bar win">{other(2,24)}{pair(24)}{other(1,24)}</div></div>
<div><h4>Windows tray, 16 px</h4><div class="bar tray">{other(2,16)}{pair(16)}<b>9:41</b></div></div>
<div><h4>Linux dock, 48 px</h4><div class="bar dock">{other(1,48)}{pair(48)}{other(1,48)}</div></div>
<div><h4>Linux panel and tray, 22 px</h4><div class="bar tray">{other(2,22)}{pair(22)}<b>9:41</b></div></div>
<div><h4>Browser toolbar, 16 px</h4><div class="bar tool"><em>lumen.example/watch</em>{pair(16)}{other(2,16)}</div></div>
<div><h4>One-color tray, 16 px</h4><div class="bar tray">{other(2,16)}{tag(img(uri(mono),16),"new")}<b>9:41</b></div></div>
</div>'''
    return out

def android(adaptive, monobody, label):
    out = ""
    for mode, wall, fg, chip in (("dark", "#15131a", "#FFD1E2", "#4A3540"), ("light", "#ece6ee", "#3C1D2B", "#FFD9E6")):
        def app(i, name): return f'<span class="app">{i}<small>{name}</small></span>'
        cells = ""
        for m in ("circle", "squircle"):
            cells += app(f'<img class="{m}" src="{cur_android}">', "now") + app(f'<img class="{m}" src="{adaptive}">', label)
        for m in ("circle", "squircle"):
            cells += app(themed(CUR_MONO, fg, chip, m), "now") + app(themed(monobody, fg, chip, m), "themed")
        out += f'<div class="phone {mode}" style="background:{wall}">{cells}</div>'
    return out

sections = ""
overview = ""
for key, letter, name, bg, big, tiny, why in C:
    d = assets(key, bg, big, tiny)
    tile, small, ad = uri(d["tile"]), uri(d["small"]), uri(d["adaptive"])
    # below 32 px the pixel-snapped drawing is used, as the shipped files would
    class Sized(str): pass
    html = bars("__NEW__", None, d)
    for px in (16, 22, 24):
        html = html.replace(f'src="__NEW__" width="{px}"', f'src="{small}" width="{px}"')
    html = html.replace('src="__NEW__"', f'src="{tile}"')
    mono = big("#000000", mono=True)
    overview += f'<a href="#{key}">{img(tile, 112)}<span>{letter}. {name}</span></a>'
    sections += f'''<section id="{key}"><header><h2>{letter}. {name}</h2><p>{why}</p></header>
<div class="hero"><figure>{img(cur_png,128)}<figcaption>Now</figcaption></figure>
<figure>{img(tile,128)}<figcaption>New</figcaption></figure>
<figure class="sizes">{img(tile,64)}{img(tile,48)}{img(tile,32)}{img(small,24)}{img(small,16)}<figcaption>64, 48, 32, 24, 16 px</figcaption></figure>
<figure><canvas class="zoom" width="16" height="16" data-src="{small}"></canvas><figcaption>The 16 px pixels, enlarged</figcaption></figure></div>
{html}<h3>Android launcher: round, squircle, and themed one-color</h3><div class="phones">{android(ad, mono, name)}</div></section>'''

page = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Grabbit icon mockups</title><meta name="claude:search" content="Five app icon concepts for Grabbit shown next to the current icon, in taskbars, trays, a browser toolbar and Android launcher masks on dark and light backgrounds. Read it and pick a letter."><style>
*{{box-sizing:border-box}}body{{margin:0;background:#0B090E;color:#fff;font:15px/1.5 system-ui,sans-serif}}
main{{max-width:1040px;margin:auto;padding:28px 16px 80px}}h1{{font-size:34px;margin:0 0 6px}}h2{{margin:0;font-size:26px}}h3,h4{{margin:18px 0 6px;font-size:13px;color:#B9B3C2;font-weight:600}}p{{margin:4px 0 0;color:#B9B3C2}}
img{{display:block}}.overview{{display:flex;flex-wrap:wrap;gap:24px;margin:24px 0}}.overview a{{color:#fff;text-decoration:none;display:flex;flex-direction:column;align-items:center;gap:8px}}
.pick{{border-left:4px solid #FF4A8D;background:#1A171F;padding:14px 18px}}.pick p{{color:#fff}}
section{{margin-top:48px;border-top:1px solid #4A4454;padding-top:20px}}
.hero{{display:flex;flex-wrap:wrap;gap:28px;align-items:flex-end;margin-top:16px}}figure{{margin:0}}figcaption{{font-size:12px;color:#B9B3C2;margin-top:8px}}
.sizes{{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end}}.sizes figcaption{{width:100%;margin:0}}canvas.zoom{{width:128px;height:128px;image-rendering:pixelated;display:block}}
.desk{{display:flex;flex-wrap:wrap;gap:4px 20px;padding:4px 16px 16px;margin-top:12px;border-radius:12px}}.desk.dark{{background:#2b2d31}}.desk.light{{background:#dfe3e8;color:#111}}.desk.light h4{{color:#444}}
.bar{{display:flex;align-items:flex-start;gap:12px;padding:8px 12px 4px;border-radius:8px;min-height:46px}}.dark .bar{{background:#1c1c1f}}.light .bar{{background:#f4f5f7}}
.dock{{border-radius:18px;min-height:76px}}.tool em{{font-style:normal;font-size:12px;opacity:.6;border:1px solid #8886;border-radius:20px;padding:0 12px;min-width:150px}}
.bar b{{font-size:12px;font-weight:500}}.other{{border-radius:5px;background:#8885;display:block;flex:none}}
.slot{{display:flex;flex-direction:column;align-items:center;gap:2px}}.slot small,.app small{{font-size:10px;opacity:.65}}
.phones{{display:flex;flex-wrap:wrap;gap:12px}}.phone{{display:grid;grid-template-columns:repeat(4,64px);gap:14px 10px;padding:18px;border-radius:24px}}.phone.light{{color:#111}}
.overview img,.hero figure:nth-child(2) img{{border-radius:22.5%;box-shadow:0 0 0 1px #4A4454}}.app{{display:flex;flex-direction:column;align-items:center;gap:4px}}.app img{{width:56px;height:56px}}.circle{{border-radius:50%}}.squircle{{border-radius:34%}}
</style></head><body><main><h1>Grabbit icon mockups</h1><p>Five directions, each next to the current icon. Tell me a letter, or what to mix.</p>
<div class="overview">{overview}</div>__PICK__{sections}</main><script>
for (const c of document.querySelectorAll('canvas.zoom')) {{ const i = new Image(); i.onload = () => c.getContext('2d').drawImage(i, 0, 0, 16, 16); i.src = c.dataset.src; }}
</script></body></html>'''
(OUT / "index.html").write_text(page.replace("__PICK__", '<div class="pick"><h2>I would pick B, the rabbit</h2><p>It is the only one you can name from its outline, at 16 px in the toolbar and in one color on Android. It carries the Big screen pink, and it does not look like every other download or video app. A is the closest to the new screens, but its blocks turn to crumbs at 16 px.</p></div>'))
